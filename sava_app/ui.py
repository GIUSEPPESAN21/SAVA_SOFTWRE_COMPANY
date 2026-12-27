"""Piezas compartidas de la interfaz: contexto, escritura segura con mensajes, formularios y utilidades."""
from dataclasses import dataclass, field
from datetime import datetime

import streamlit as st

from sava_app import auth
from sava_app.data import COT, DataError, new_id
from sava_app.github_store import StoreError
from sava_app.schema import text, truthy


@dataclass
class Context:
    store: object
    user: dict
    data: dict          # workbook YA filtrado por scope_workbook para este usuario
    config: object
    invalidate: callable
    warnings: list = field(default_factory=list)   # avisos calculados sobre datos SIN filtrar (solo Líderes)
    live: dict = field(default_factory=dict)       # liquidación/metas/rachas calculadas sobre datos completos
    actions: object = None                        # zona de botones principales del encabezado de la página


def page_actions(ctx, specs):
    """Botones principales arriba a la derecha del encabezado de la página (mismo lugar en todas las secciones).

    ``specs``: [(etiqueta, key, tipo)]. Devuelve [bool] en el mismo orden.
    """
    target = ctx.actions if ctx.actions is not None else st.container()
    slots = target.columns(len(specs), gap="small") if len(specs) > 1 else [target]
    return [slot.button(label, key=key, type=kind, use_container_width=True) for slot, (label, key, kind) in zip(slots, specs)]


def view_switch(options, key):
    """Selector de vista: solo se ejecuta y se envía la vista elegida (st.tabs calcula todas en cada clic)."""
    options = list(options)
    choice = st.segmented_control("Vista", options, default=options[0], key=key, label_visibility="collapsed")
    return choice if choice in options else options[0]


def today():
    return datetime.now(COT).date()


MONTHS = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def cop(value):
    """Moneda en toda la app: «$ 1.234.567» (pesos colombianos), igual que en las tablas."""
    return f"$ {value:,.0f}".replace(",", ".")


def long_date(day):
    return f"{day.day} de {MONTHS[day.month - 1]} de {day.year}"


def period_label(period):
    """«2026-11» -> «Noviembre 2026»; si no es un periodo válido lo deja igual."""
    try:
        year, month = str(period)[:7].split("-")
        return f"{MONTHS[int(month) - 1].capitalize()} {int(year)}"
    except (ValueError, IndexError):
        return str(period)


SAVED = "Cambio guardado"


def saved_message(ok=None, result=None):
    """Texto del aviso tras guardar: siempre empieza por «Cambio guardado» para que se reconozca de un vistazo."""
    if getattr(result, "status", "") == "unchanged":
        return "Sin cambios: ya estaba guardado"
    detail = text(ok)
    if not detail or detail.lower() in ("guardado", "hecho", SAVED.lower()):
        return SAVED
    return f"{SAVED} · {detail}"


def attempt(ctx, operation, clear=None, ok=None, quiet=False):
    """Ejecuta una escritura mostrando errores legibles; invalida la caché si tuvo éxito.

    Todo guardado exitoso muestra el aviso «Cambio guardado» (con el detalle de ``ok``). ``quiet`` lo omite en operaciones que
    solo dejan constancia en la bitácora (ver datos confidenciales, descargar un respaldo): ahí no cambió nada del trabajo.
    """
    try:
        with st.spinner("Guardando…"):  # la escritura va a GitHub: se ve que está en curso y no se pulsa dos veces
            result = operation()
    except auth.AccessError as exc:
        st.error(str(exc))
    except (StoreError, DataError) as exc:
        st.error(f"No se pudo guardar: {exc}")
    except Exception as exc:  # errores de negocio (PayrollError, CryptoError…) sin traza ni datos
        st.error(f"No se pudo completar: {exc}")
    else:
        ctx.invalidate()
        if clear:
            st.session_state.pop(f"_pending_{clear}", None)
            st.session_state[f"_gen_{clear}"] = st.session_state.get(f"_gen_{clear}", 0) + 1  # reinicia el formulario
        if not quiet:
            st.toast(saved_message(ok, result), icon=":material/check_circle:")
        return result if result is not None else True
    return False


def authorize_fresh(ctx, check):
    """Relee el workbook y re-autoriza ANTES de operar fuera del workbook (archivos de documentos)."""
    fresh_sheets = ctx.store.load()
    fresh_user = auth.require_active_user(fresh_sheets["1_Usuarios"], ctx.user)
    check(fresh_sheets, fresh_user)


def form_key(name):
    """Clave de formulario con contador: el formulario se vacía solo tras un guardado exitoso,
    no cuando la validación falla (clear_on_submit borraría lo escrito)."""
    return f"{name}-form-{st.session_state.get(f'_gen_{name}', 0)}"


def pending_id(name, prefix):
    """ID fijado por formulario: si el reintento ocurre tras un fallo de red, no se duplica."""
    return st.session_state.setdefault(f"_pending_{name}", new_id(prefix))


def person_name(users, user_id):
    match = users[users["user_id"].map(text) == text(user_id)]
    return text(match.iloc[0]["nombre_completo"]) if not match.empty else "Sin asignar"


def sale_label(sales, sale_id):
    if not text(sale_id):
        return "Sin venta"
    match = sales[sales["venta_id"].map(text) == text(sale_id)]
    return f"{text(match.iloc[0]['empresa_nombre'])} · {sale_id}" if not match.empty else text(sale_id)


def active_users(users):
    return users[users["activo"].map(truthy)]


def kpi_row(items):
    for column, (label, value, delta) in zip(st.columns(len(items), gap="small"), items):
        column.metric(label, value, delta)
