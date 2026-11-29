"""Piezas compartidas de la interfaz: contexto, escritura segura con mensajes, formularios y utilidades."""
from dataclasses import dataclass, field
from datetime import date, datetime

import pandas as pd
import streamlit as st

from sava_app import auth
from sava_app.data import COT, DataError, new_id
from sava_app.github_store import StoreError
from sava_app.schema import text, to_number, truthy


@dataclass
class Context:
    store: object
    user: dict
    data: dict          # workbook YA filtrado por scope_workbook para este usuario
    config: object
    invalidate: callable
    warnings: list = field(default_factory=list)   # avisos calculados sobre datos SIN filtrar (solo Líderes)
    live: dict = field(default_factory=dict)       # liquidación/metas/rachas calculadas sobre datos completos


def today():
    return datetime.now(COT).date()


def cop(value):
    number = to_number(value)
    if number is None:
        return "—"
    return "$ " + f"{number:,.0f}".replace(",", ".")


MONTHS_SHORT_ES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def date_short(value):
    if isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, date):
        day = value
    else:
        try:
            day = date.fromisoformat(text(value)[:10])
        except ValueError:
            return "—"
    return f"{day.day} {MONTHS_SHORT_ES[day.month - 1]} {day.year}"


def percentage(value, decimals=0):
    number = to_number(value)
    if number is None:
        return "—"
    shown = f"{number:.{decimals}f}".replace(".", ",") if decimals else f"{number:.0f}"
    return f"{shown} %"


def plural(count, singular, plural_form=None):
    word = singular
    if count != 1:
        if plural_form:
            word = plural_form
        elif singular.endswith("z"):
            word = singular[:-1] + "ces"
        elif singular[-1:].lower() in "aeiouáéó":
            word = singular + "s"
        else:
            word = singular + "es"
    return f"{count} {word}"


def attempt(ctx, operation, clear=None, ok=None):
    """Ejecuta una escritura mostrando errores legibles; invalida la caché si tuvo éxito."""
    try:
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
        if ok:
            st.toast(ok, icon=":material/check_circle:")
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


def show_table(frame, columns, rename=None):
    view = frame[columns].copy()
    for column in view.columns:
        view[column] = view[column].map(text)
    if rename:
        view = view.rename(columns=rename)
    st.dataframe(view, hide_index=True)


def active_users(users):
    return users[users["activo"].map(truthy)]


def kpi_row(items):
    for column, (label, value, delta) in zip(st.columns(len(items), gap="small"), items):
        column.metric(label, value, delta)


def empty_frame(columns):
    return pd.DataFrame(columns=columns)
