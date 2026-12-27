"""Ventas y tareas: una sola sección donde cada actividad es la tarea, el pronóstico de venta y el prospecto.

La lógica (qué se muestra, qué se enlaza y cómo se guarda) vive en ``unified``; aquí solo está la interfaz. Las vistas que ya
existían (calendario, embudo, clientes, WhatsApp, metas, dinero y precios) se reutilizan tal cual, dentro de esta sección.
"""
import re
from datetime import date, datetime, timedelta

import streamlit as st

from sava_app import auth, dialogs, tables, theme, unified, views_agenda, views_sales
from sava_app.data import DataError
from sava_app.schema import SALE_PRODUCTS, text
from sava_app.ui import active_users, attempt, cop, form_key, kpi_row, page_actions, pending_id, today, view_switch
from sava_app.views_outreach import outreach_view

VIEWS = ("Por hacer", "Calendario", "Embudo", "Clientes", "WhatsApp", "Metas")
LEADER_VIEWS = ("Dinero",)
TAIL_VIEWS = ("Precios",)
NO_BUSINESS, NEW_BUSINESS = "__none__", "__new__"
NO_PRODUCT = "— Producto del pronóstico —"
PROSPECT_TONE = "violet"


def work_view(ctx):
    leader = auth.is_leader(ctx.user)
    specs = [(":material/add_task: Nueva actividad", "vt_new", "primary")] + ([(":material/point_of_sale: Nueva venta", "vt_sale", "secondary")] if leader else [])
    clicks = dict(zip([key for _, key, _ in specs], page_actions(ctx, specs)))
    if clicks.get("vt_new"):
        activity_dialog(ctx)
    if clicks.get("vt_sale"):
        dialogs.sale_dialog(ctx)
    options = list(VIEWS) + (list(LEADER_VIEWS) if leader else []) + list(TAIL_VIEWS)
    view = view_switch(options, "vt_view")
    sales = _visible_sales(ctx)
    if view == "Por hacer":
        _todo(ctx)
    elif view == "Calendario":
        views_agenda._calendar(ctx)
    elif view == "Embudo":
        views_sales._board(ctx, sales)
    elif view == "Clientes":
        views_sales._clients(ctx, sales)
    elif view == "WhatsApp":
        outreach_view(ctx)
    elif view == "Metas":
        views_agenda._goals(ctx)
    elif view == "Dinero":
        views_sales.money_view(ctx)
    else:
        views_sales.catalog_view(ctx)
    if view in ("Embudo", "Clientes"):
        with st.container(horizontal=True, horizontal_alignment="center"):
            if st.button(":material/person_add: Nuevo prospecto con calificación", key="vt_prospect",
                         help="Registra un prospecto con sus 4 preguntas y, si quieres, el diagnóstico agendado."):
                dialogs.prospect_wizard(ctx)
    if view in ("Embudo", "Clientes", "Dinero", "Precios"):
        st.caption("SAVA complementa el facturador del cliente (Alegra, Siigo u otro): no emite factura electrónica ante la DIAN. "
                   "Para que una comisión cuente, la venta debe estar a nombre del vendedor antes del cierre.")


def _visible_sales(ctx):
    sales = ctx.data["2_Clientes_Ventas"]
    if auth.is_leader(ctx.user) or not len(sales):
        return sales
    me = ctx.user["id"]  # perfil personal: solo SUS ventas
    return sales[[me in (text(r["vendedor_id"]), text(r["covendedor_id"])) for _, r in sales.iterrows()]]


def _people(ctx):
    return {text(r["user_id"]): text(r["nombre_completo"]) for _, r in active_users(ctx.data["1_Usuarios"]).iterrows()}


# --- Filas: tareas, reuniones, prospectos y pronósticos juntos ---------------------------------------------------------

def unified_rows(ctx, today_):
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in ctx.data["1_Usuarios"].iterrows()}
    rows = unified.enrich(views_agenda.item_rows(ctx.data, today_), ctx.data)
    rows += unified.business_items(ctx.data, today_, people)
    for row in rows:
        row["cuando"] = views_agenda.when_text(row["dia"], row["hora"], today_)
        row["etapa_pill"] = row.get("etapa_full") or (row["etapa"] if row["clase"] == unified.PROSPECT else "")
        if row["clase"] in (unified.PROSPECT, unified.SALE):
            row.setdefault("vence", "")
            row["producto"] = ""
        if row["negocio"] and row["clase"] in (unified.TASK, unified.EVENT):
            row["detalle"] = row["detalle"] if row["negocio"] in row["detalle"] else " · ".join(p for p in (row["negocio"], row["detalle"]) if p)[:110]
    return sorted(rows, key=lambda r: (r["dia"] or date.max, r["hora"] or "99:99", r["titulo"].lower()))


def editable(row, user):
    """Qué puede cambiar esa persona en la fila: lo de la tarea, más el pronóstico (dirección) o el próximo paso de un negocio."""
    leader = auth.is_leader(user)
    if row["clase"] in (unified.TASK, unified.EVENT):
        keys = views_agenda.editable_keys(row, user)
        if leader and row.get("venta_id") and row.get("abierta"):
            keys = keys | {"valor"}
        return keys
    if not leader and row["resp_id"] != user["id"]:
        return set()
    keys = {"titulo", "vence", "hora"} | ({"resp_id"} if leader else set())
    if row["clase"] == unified.PROSPECT:
        keys |= {"producto"} | ({"valor"} if leader else set())
    elif leader:
        keys |= {"valor"}
    return keys


def _columns(ctx):
    base = {c["key"]: c for c in views_agenda._columns(ctx)}
    tones = dict(tables.STAGE_TONES) | {r: PROSPECT_TONE for r in (f"Prospecto · {s}" for s in unified.PROSPECT_STEP)}
    shown = [
        base["titulo"] | {"label": "Actividad", "w": 4.2},
        base["resp_id"] | {"w": 2.2},
        base["cuando"] | {"w": 1.4},
        {"key": "etapa_pill", "label": "Etapa", "kind": "pill", "tones": tones, "strip_prefix": True, "w": 1.9},
        {"key": "valor", "label": "Pronóstico", "form_label": "Pronóstico de venta (COP)", "kind": "money", "w": 1.3, "edit": "money"},
    ]
    hidden = [base[k] for k in ("estado_t", "prioridad", "vence", "horas", "descripcion", "comentarios", "extra", "inicio", "hora", "tipo",
                                "estado_e", "modalidad", "lugar", "notas")]
    product = {"key": "producto", "label": "Producto del pronóstico", "edit": "select", "options": [""] + list(SALE_PRODUCTS), "hidden": True,
               "format": lambda v: v or NO_PRODUCT}
    return shown + hidden + [product, base["_del"]]


def _hour(value):
    value = text(value)
    if not value:
        return None
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value):
        raise DataError("La hora debe tener el formato HH:MM (por ejemplo 14:30).")
    return datetime.strptime(value, "%H:%M").time()


def _save(ctx, rows, changes):
    """Guarda lo que devolvió la lista: tareas y reuniones como siempre, pronósticos en su venta y próximos pasos de negocios."""
    if not changes:
        return
    by_id = {r["id"]: r for r in rows}
    agenda_changes, done = {}, False
    for row_id, cols in changes.items():
        row = by_id.get(row_id)
        if row is None:
            continue
        value = cols.get("valor")
        if "valor" in cols and row.get("venta_id") and value is not None:
            done |= bool(attempt(ctx, lambda: unified.set_forecast(ctx.store, ctx.user, row["venta_id"], value), ok="Pronóstico actualizado"))  # noqa: B023
        rest = {k: v for k, v in cols.items() if k != "valor"}
        if row["clase"] in (unified.TASK, unified.EVENT):
            if rest:
                agenda_changes[row_id] = rest
            continue
        if not rest or rest.get("__check__") or rest.get("__delete__"):
            continue
        try:
            hour = _hour(rest.get("hora"))
        except DataError as exc:
            st.error(str(exc))
            continue
        due = tables.to_date(rest.get("vence")) if rest.get("vence") else None
        fields = {
            "id": pending_id(f"vt-{row_id}", "EVT" if hour else "TASK"), "titulo": rest.get("titulo") or row["titulo"],
            "resp_id": rest.get("resp_id") or row["resp_id"] or ctx.user["id"], "dia": due, "hora": hour,
            "negocio": {"kind": row["clase"], "id": row["id"]}, "producto": rest.get("producto") or "",
            "valor": value if row["clase"] == unified.PROSPECT else None,
        }
        done |= bool(attempt(ctx, lambda: unified.create_activity(ctx.store, ctx.user, fields), clear=f"vt-{row_id}",  # noqa: B023
                             ok="Próximo paso programado"))
    if agenda_changes:
        views_agenda._apply(ctx, rows, agenda_changes)  # vuelve a cargar la página si guardó
    if done:
        st.rerun()


# --- Por hacer ---------------------------------------------------------------------------------------------------------

def _kpis(ctx, rows, today_):
    summary = unified.forecast(ctx.data, today_)
    late = sum(1 for r in rows if r["late"] and not r["hecho"])
    kpi_row([
        ("Pronóstico abierto", cop(summary["valor_abierto"]) if summary["valor_abierto"] else "—", f"{summary['abiertas']} ventas abiertas"),
        ("Con paso este mes", cop(summary["valor_mes"]) if summary["valor_mes"] else "—", f"{summary['ventas_mes']} ventas"),
        ("Prospectos", summary["prospectos"], f"{summary['por_escribir']} por escribir hoy" if summary["por_escribir"] else None),
        ("Atrasadas", late, None),
    ])


def _business_choices(ctx, new=True):
    options = unified.business_options(ctx.data, ctx.user)
    labels = {NO_BUSINESS: "Sin negocio (tarea interna)"} | ({NEW_BUSINESS: "+ Negocio nuevo"} if new else {}) | {k: label for k, (label, _) in options.items()}
    return labels, {k: ref for k, (_, ref) in options.items()}


def _quick_add(ctx):
    """Una línea para crear: tarea (o reunión, con hora), enlazada a un negocio, con su pronóstico en el mismo guardado."""
    leader, people = auth.is_leader(ctx.user), _people(ctx)
    labels, refs = _business_choices(ctx, new=False)
    with st.container(key="quickadd"), st.form(form_key("vtquick"), border=False):
        widths = [3.2, 2.4, 2, 1.8, 1.3, 1.1, 1.3] if leader else [3.6, 2.6, 2.1, 1.4, 1.1, 1.3]
        slots = st.columns(widths, vertical_alignment="bottom", gap="small")
        title = slots[0].text_input("¿Qué hay que hacer?", placeholder="Ej. Llamar a la ferretería para agendar la visita", max_chars=200)
        business = slots[1].selectbox("Negocio", list(labels), format_func=labels.get)
        product = slots[2].selectbox("Producto", [""] + list(SALE_PRODUCTS), format_func=lambda v: v or "Sin pronóstico",
                                     help="Para un negocio nuevo o un prospecto: el pronóstico sale de la lista de precios.")
        who = ctx.user["id"]
        if leader:
            who = slots[3].selectbox("Responsable", list(people), format_func=people.get, index=list(people).index(who) if who in people else 0)
        day = slots[-3].date_input("Fecha", value=today(), format="DD/MM/YYYY")
        hour = slots[-2].time_input("Hora", value=None, help="Déjala vacía si es una tarea.", step=timedelta(minutes=15))
        if slots[-1].form_submit_button("Agregar", type="primary", icon=":material/add:", use_container_width=True):
            negocio = refs.get(business, {})
            fields = {"id": pending_id("vtquick", "EVT" if hour else "TASK"), "titulo": title, "resp_id": who, "dia": day, "hora": hour,
                      "negocio": negocio, "producto": product}
            if attempt(ctx, lambda: unified.create_activity(ctx.store, ctx.user, fields), clear="vtquick",
                       ok="Reunión agendada" if hour else "Actividad creada"):
                st.rerun()
    st.caption("Con hora queda como reunión; sin hora, como tarea. Si eliges un negocio, la actividad también es su pronóstico de venta "
               "y aparece en el calendario y en el embudo. Para un negocio nuevo usa «Nueva actividad».")


def _todo(ctx):
    today_, user = today(), ctx.user
    rows = unified_rows(ctx, today_)
    _kpis(ctx, rows, today_)
    _quick_add(ctx)
    leader = auth.is_leader(user)
    with st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", key="todo-filters"):
        scope = st.segmented_control("Ver", ["Todo el equipo", "Lo mío"], default="Todo el equipo", key="vt_scope", label_visibility="collapsed") if leader else "Lo mío"
        kind = st.segmented_control("Tipo", ["Todo", "Ventas", "Internas"], default="Todo", key="vt_kind", label_visibility="collapsed")
        needle = st.text_input("Buscar", placeholder="Buscar negocio o actividad…", key="vt_search", label_visibility="collapsed", width=260).strip().lower()
        finished = st.toggle("Ver terminadas", key="vt_done")
    if leader and scope == "Lo mío":
        rows = [r for r in rows if r["resp_id"] == user["id"]]
    if kind == "Ventas":
        rows = [r for r in rows if r["venta_id"] or r["clase"] == unified.PROSPECT]
    elif kind == "Internas":
        rows = [r for r in rows if not r["venta_id"] and r["clase"] != unified.PROSPECT]
    if needle:
        rows = [r for r in rows if needle in f"{r['titulo']} {r['detalle']} {r['resp']} {r['negocio']}".lower()]
    pending = [r for r in rows if not r["hecho"]]
    columns = _columns(ctx)
    shared = {"can_edit": lambda r: editable(r, user), "title_key": "titulo", "head": False}

    def check(row):
        if row["clase"] not in (unified.TASK, unified.EVENT) or not views_agenda.editable_keys(row, user):
            return None
        return "Marcar como hecha" if row["clase"] == unified.TASK else "Marcar como realizada"

    if not pending:
        theme.empty_state("Nada pendiente", "Agrega la siguiente actividad en la línea de arriba.", "task_alt")
    changes = {}
    for label, tone in views_agenda.GROUPS:
        group = [r for r in pending if views_agenda.group_of(r, today_) == label]
        if group:
            theme.group_title(label, len(group), tone)
            changes |= tables.data_list(group, columns, f"vt-{views_agenda.GROUPS.index((label, tone))}", **shared, check=check)
    if finished:
        done = sorted((r for r in rows if r["hecho"]), key=lambda r: r["dia"] or date.min, reverse=True)
        theme.group_title("Terminadas", len(done), "success")
        changes |= tables.data_list(done, columns, "vt-done", **shared, empty=("Aún no hay actividades terminadas", ""), icon="task_alt")
    st.caption("Los prospectos de WhatsApp y las ventas abiertas sin nada pendiente salen aquí con su próximo paso. "
               "Ponles fecha con el lápiz y quedan como tarea en el calendario, enlazadas a su pronóstico.")
    _save(ctx, rows, changes)


# --- Nueva actividad con detalle -----------------------------------------------------------------------------------------

@st.dialog("Nueva actividad", width="large")
def activity_dialog(ctx):
    leader, people = auth.is_leader(ctx.user), _people(ctx)
    labels, refs = _business_choices(ctx)
    with st.form(form_key("vtnew"), border=False):
        title = st.text_input("¿Qué hay que hacer?", max_chars=200, placeholder="Ej. Visitar la ferretería y mostrar la demo de SAVA Basic")
        left, right = st.columns(2)
        business = left.selectbox("Negocio", list(labels), format_func=labels.get)
        name = right.text_input("Nombre del negocio (si es nuevo)", max_chars=150)
        left, right = st.columns(2)
        product = left.selectbox("Producto del pronóstico", [""] + list(SALE_PRODUCTS), format_func=lambda v: v or "Sin pronóstico")
        value = right.number_input("Pronóstico (COP)", min_value=0, step=10_000, value=None, disabled=not leader,
                                   help="Vacío: se usa la lista de precios. Solo la dirección cambia el valor.")
        left, mid, right = st.columns(3)
        who = ctx.user["id"]
        if leader:
            who = left.selectbox("Responsable", list(people), format_func=people.get, index=list(people).index(who) if who in people else 0)
        else:
            left.text_input("Responsable", value=people.get(who, ctx.user["nombre"]), disabled=True)
        day = mid.date_input("Fecha", value=today(), format="DD/MM/YYYY")
        hour = right.time_input("Hora (si es reunión)", value=None, step=timedelta(minutes=15))
        st.markdown("**Contacto del negocio nuevo** (opcional)")
        left, right = st.columns(2)
        contact = left.text_input("Persona de contacto", max_chars=120)
        phone = right.text_input("Teléfono / WhatsApp", max_chars=40)
        consent = st.checkbox("El negocio autorizó el tratamiento de sus datos (Ley 1581 de 2012)",
                              help="Sin autorización no se guardan el teléfono ni el nombre del contacto.")
        notes = st.text_area("Detalle", max_chars=2000, height=80)
        if st.form_submit_button("Guardar", type="primary", icon=":material/save:", use_container_width=True):
            negocio = {"kind": "nuevo", "nombre": name} if business == NEW_BUSINESS or (business == NO_BUSINESS and name.strip()) else refs.get(business, {})
            fields = {"id": pending_id("vtnew", "EVT" if hour else "TASK"), "titulo": title, "resp_id": who, "dia": day, "hora": hour,
                      "negocio": negocio, "producto": product, "valor": value if leader else None, "contacto": contact, "telefono": phone,
                      "consentimiento": consent, "descripcion": notes}
            if attempt(ctx, lambda: unified.create_activity(ctx.store, ctx.user, fields), clear="vtnew",
                       ok="Reunión agendada" if hour else "Actividad creada"):
                st.rerun()
