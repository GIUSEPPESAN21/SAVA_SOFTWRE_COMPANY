"""Shell de la aplicación: navegación por rol, tareas, calendario, documentos y datos propios.

Las secciones grandes viven en ``views_home`` (inicio y buscador), ``views_sales`` (ventas) y
``views_master`` (perfil maestro: auditoría, equipo, liquidación, administración).
"""
import re
from datetime import datetime, timedelta
from html import escape
from math import ceil

import pandas as pd
import streamlit as st

from sava_app import actions, agenda, auth, dialogs, editors, integrations, personal, rules, tables, theme
from sava_app.crypto import PERSONAL_FIELDS, CryptoError
from sava_app.data import COT, DataError, append_unique, cot_now, replace_values, write_audit, write_change
from sava_app.github_store import StoreError
from sava_app.google_workspace import GoogleWorkspace
from sava_app.schema import (
    DOC_TEMPLATE,
    INSTITUTIONAL_DOC_TYPES, EVENT_STATES, EVENT_TYPES, PRIORITIES, TASK_STATES, text, to_number, truthy,
)
from sava_app.ui import (
    Context, attempt, authorize_fresh, cop, form_key, kpi_row, page_actions, pending_id, view_switch, person_name, sale_label, today,
)
from sava_app.views_goal import company_goal_view
from sava_app.views_home import command_center, my_day, render_search
from sava_app.views_master import admin_view, audit_view, payroll_view, team_view
from sava_app.views_sales import sales_view

__all__ = ["Context", "render_app", "events_frame"]

SECTIONS_EMPLOYEE = ["Mi día", "Ventas y clientes", "Tareas y metas", "Calendario", "Documentos", "Mi cuenta"]
SECTIONS_LEADER = ["Centro de mando", "Ventas y clientes", "Tareas y metas", "Calendario", "Documentos", "Liquidación", "Equipo", "Administración"]
# nombre corto en el menú y en el encabezado (la clave interna no cambia)
SHORT = {"Centro de mando": "Inicio", "Mi día": "Inicio", "Tareas y metas": "Tareas", "Ventas y clientes": "Ventas", "Calendario": "Agenda",
         "Liquidación": "Finanzas", "Administración": "Ajustes"}
DOCUMENT_TYPES = ("Contrato", "Propuesta", "Cotización", "Autorización de datos", "Otro")
INSTITUTIONAL_LABEL = "— Sin venta (documento de la empresa) —"
UPLOAD_EXTENSIONS = ("docx", "xlsx")
EDITABLE_EXTENSIONS = (".txt", ".md")
CALENDAR_NOTICE = (
    "Las reuniones se guardan en el calendario de SAVA (hora de Colombia). Si Google Workspace está conectado, puedes "
    "crearlas también en Google Calendar con invitados, recordatorios y enlace de Meet (Google envía las invitaciones; "
    "la app no envía correos). Una reunión «Privada Interna» solo la ven su responsable, sus invitados y las personas líderes."
)
# sección -> (icono del menú, emoji del encabezado, etiqueta superior, subtítulo)
NAV = {
    "Centro de mando": ("space_dashboard", "🧭", "Dirección", "Todo el negocio de un vistazo"),
    "Mi día": ("today", "☀️", "Mi espacio", "Lo que importa hoy"),
    "Tareas y metas": ("task_alt", "✅", "Trabajo", "Lista, tablero y metas del mes"),
    "Ventas y clientes": ("storefront", "🤝", "Comercial", "Caja, productos, embudo, pagos y propuestas"),
    "Calendario": ("calendar_month", "📅", "Agenda", "Reuniones del equipo y de clientes"),
    "Documentos": ("folder_open", "📁", "Archivos", "Word y Excel con editor dentro de la app"),
    "Liquidación": ("payments", "💰", "Finanzas", "Honorarios, comisiones, reparto y cierre mensual"),
    "Mi liquidación": ("payments", "💰", "Finanzas", "Tu pago del mes, claro y detallado"),
    "Equipo": ("groups", "👥", "Personas", "Altas, bajas y datos confidenciales cifrados"),
    "Auditoría": ("fact_check", "🛡️", "Seguridad", "Quién hizo qué, con cadena de verificación"),
    "Administración": ("tune", "⚙️", "Sistema", "Parámetros, metas, diagnóstico y respaldo"),
    "Mis datos": ("badge", "🔐", "Mi perfil", "Tus datos confidenciales, cifrados"),
    "Mi cuenta": ("account_circle", "👤", "Personal", "Tu pago del mes y tus datos confidenciales"),
}


def _nav_label(section):
    return f":material/{NAV[section][0]}:  {SHORT.get(section, section)}"


def render_app(ctx, refresh):
    theme.inject()
    user = ctx.user
    sections = SECTIONS_LEADER if auth.is_leader(user) else SECTIONS_EMPLOYEE
    with st.sidebar:
        theme.sidebar_brand(user["nombre"], "Perfil maestro · Líder" if auth.is_leader(user) else f"Equipo · {user.get('area') or 'Colaborador'}")
        if auth.is_leader(user) and st.button(":material/point_of_sale: Nueva venta", key="nav_sale", use_container_width=True,
                                              help="Registra una venta y el dinero recibido, con o sin datos del cliente"):
            dialogs.sale_dialog(ctx)
        query = st.text_input("Buscar", placeholder="Buscar en todo…", label_visibility="collapsed")
        with st.container(key="nav-leader" if auth.is_leader(user) else "nav-employee"):
            section = st.radio("Navegación", sections, label_visibility="collapsed", format_func=_nav_label)
        st.markdown("<div style='height:.8rem'></div>", unsafe_allow_html=True)
        with st.container(key="sidefoot"):
            foot = st.columns(2, gap="small")
            if foot[0].button(":material/refresh: Actualizar", key="nav_refresh", use_container_width=True, help="Vuelve a leer los datos del repositorio"):
                refresh()
                st.rerun()
            if foot[1].button(":material/logout: Salir", key="nav_logout", use_container_width=True):
                st.logout()
    icon, _emoji, kicker, subtitle = NAV[section]
    if section not in ("Centro de mando", "Mi día"):
        with st.container(key="pagehead"):
            head = st.columns([2.5, 2.6, 2.5], vertical_alignment="center")
            head[0].markdown(theme.page_side_html(icon, kicker), unsafe_allow_html=True)
            head[1].markdown(theme.page_title_html(icon, kicker, SHORT.get(section, section), subtitle), unsafe_allow_html=True)
            ctx.actions = head[2].container(key="pageactions")
    if query.strip():
        render_search(ctx, query)
    {
        "Centro de mando": command_center, "Mi día": my_day, "Tareas y metas": tasks_view,
        "Ventas y clientes": sales_view, "Calendario": calendar_view, "Documentos": documents_view,
        "Liquidación": payroll_view, "Mi liquidación": my_payroll_view, "Equipo": team_view,
        "Auditoría": audit_view, "Administración": admin_view, "Mis datos": my_data_view, "Mi cuenta": my_account_view,
    }[section](ctx)
    theme.footer()


# --- Tareas, Kanban y metas ---------------------------------------------------------------------

TASK_INLINE = {"Tarea": "titulo", "Estado": "estado", "Prioridad": "prioridad", "Vence": "fecha_limite", "Horas reales": "horas_reales"}
TASK_COLUMNS = [
    {"key": "titulo", "label": "Tarea", "kind": "stack", "extra": "detalle", "width": "25%"},
    {"key": "resp", "label": "Responsable", "kind": "person", "width": "17%"},
    {"key": "estado", "label": "Estado", "kind": "pill", "tones": theme.STATE_TONES, "width": "12%"},
    {"key": "prioridad", "label": "Prioridad", "kind": "pill", "tones": theme.PRIORITY_TONES, "width": "11%"},
    {"key": "vence", "label": "Vence", "kind": "due", "width": "12%"},
    {"key": "horas", "label": "Horas", "kind": "number", "suffix": " h", "width": "9%"},
    {"key": "avance", "label": "Avance", "kind": "progress", "width": "14%"},
]


def tasks_view(ctx):
    data, user = ctx.data, ctx.user
    tasks, users, sales = data["3_Tareas"], data["1_Usuarios"], data["2_Clientes_Ventas"]
    if page_actions(ctx, [(":material/add: Nueva tarea", "tk_new", "primary")])[0]:
        dialogs.task_dialog(ctx)
    if auth.is_leader(user):
        scope = st.segmented_control("Alcance", ["Todas", "Mis tareas"], default="Todas", key="tk_scope", label_visibility="collapsed")
        if scope == "Mis tareas":
            tasks = tasks[tasks["asignado_a_id"].map(text) == user["id"]]
    else:
        st.caption("Tus tareas y las que creaste")
    _task_stats(tasks)
    view_tk_view = view_switch(["Lista de trabajo", "Tablero", "Metas"], "tk_view")
    if view_tk_view == "Lista de trabajo":
        _task_list(ctx, tasks, users)
    if view_tk_view == "Tablero":
        for column, state in zip(st.columns(len(TASK_STATES), gap="small"), TASK_STATES):
            with column:
                in_state = tasks[tasks["estado"].map(text) == state]
                theme.kanban_header(state, len(in_state))
                for _, task in in_state.iterrows():
                    _task_card(ctx, task, state, users, sales)
    if view_tk_view == "Metas":
        company_goal_view(ctx)
        theme.section("Metas del mes", "«Cierres» y «Ventas (COP)» se calculan solas")
        _monthly_goals(ctx)
        theme.section("Mis objetivos personales", "texto libre, solo tú y la dirección")
        _personal_goals(ctx)


def _task_stats(tasks):
    today_ = today().isoformat()
    states = tasks["estado"].map(text) if not tasks.empty else pd.Series(dtype=object)
    dues = tasks["fecha_limite"].map(text) if not tasks.empty else pd.Series(dtype=object)
    open_mask = states.ne("Completada") if not tasks.empty else pd.Series(dtype=bool)
    overdue = int((open_mask & dues.str[:10].lt(today_) & dues.ne("")).sum()) if not tasks.empty else 0
    due_today = int((open_mask & dues.str[:10].eq(today_)).sum()) if not tasks.empty else 0
    theme.stat_strip([
        ("Abiertas", int(open_mask.sum()) if not tasks.empty else 0, ""),
        ("Vencidas", overdue, "danger" if overdue else ""),
        ("Vencen hoy", due_today, "warn" if due_today else ""),
        ("Completadas", int(states.eq("Completada").sum()) if not tasks.empty else 0, "ok"),
    ])


def _task_rows(view, users, today_):
    rows = []
    for _, r in view.iterrows():
        due = text(r["fecha_limite"])
        state = text(r["estado"])
        rows.append({
            "id": text(r["tarea_id"]), "titulo": text(r["titulo"]),
            "detalle": (text(r.get("descripcion", "")) or text(r.get("comentarios", "")))[:80],
            "resp": person_name(users, r["asignado_a_id"]), "estado": state, "prioridad": text(r["prioridad"]),
            "vence": due, "horas": to_number(r["horas_reales"]), "avance": rules.task_progress(state),
            "late": bool(due) and due[:10] < today_ and state != "Completada",
            "due_today": bool(due) and due[:10] == today_ and state != "Completada",
            "done": state == "Completada",
        })
    return rows


def _task_list(ctx, tasks, users):
    """Lista de trabajo que se edita en la misma tabla: cada persona cambia lo que creó; en lo que le asignaron, estado y horas."""
    if tasks.empty:
        theme.empty_state("No hay tareas todavía", "Crea la primera con «Nueva tarea».", "task_alt")
        return
    today_ = today().isoformat()
    toolbar = st.columns([4, 1], vertical_alignment="center")
    needle = toolbar[0].text_input("Buscar", placeholder="Buscar por título, responsable o detalle…", key="tk_search", label_visibility="collapsed")
    with toolbar[1].popover("Filtros", icon=":material/filter_list:", use_container_width=True):
        states = tables.pill_filter("Estado", list(TASK_STATES), key="tk_filter")
        priorities = tables.pill_filter("Prioridad", list(PRIORITIES), key="tk_prio_filter")
    view = tasks
    if states:
        view = view[view["estado"].map(text).isin(set(states))]
    if priorities:
        view = view[view["prioridad"].map(text).isin(set(priorities))]
    needle = (needle or "").strip().lower()
    if needle and len(view):
        names = {text(r["user_id"]): text(r["nombre_completo"]).lower() for _, r in users.iterrows()}
        view = view[[needle in " ".join([text(r["titulo"]), text(r["descripcion"]), text(r["comentarios"]), names.get(text(r["asignado_a_id"]), "")]).lower()
                     for _, r in view.iterrows()]]
    if len(view):
        view = view.assign(_due=view["fecha_limite"].map(lambda v: text(v)[:10] or "9999"), _pri=view["prioridad"].map(text)).sort_values(["_due", "_pri"])
    rows = _task_rows(view, users, today_)
    owners = {text(r["tarea_id"]): (text(r["creado_por_id"]), text(r["asignado_a_id"])) for _, r in view.iterrows()}
    leader, me = auth.is_leader(ctx.user), ctx.user["id"]

    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows() if truthy(r.get("activo", True))}
    for row in rows:
        row["resp_id"] = owners.get(row["id"], ("", ""))[1]

    def can_edit(row):
        creator, assignee = owners.get(row["id"], ("", ""))
        if leader:
            return True
        return {"titulo", "estado", "prioridad", "vence", "horas", "_del"} if me in (creator, assignee) else False

    columns = [
        {"key": "titulo", "label": "Tarea", "kind": "stack", "extra": "detalle", "w": 3.6, "edit": "text", "max_chars": 200},
        {"key": "resp_id", "display": "resp", "label": "Responsable", "kind": "person", "w": 2.4, "edit": "select",
         "options": list(people), "format": lambda uid: people.get(uid, uid)},
        {"key": "estado", "label": "Estado", "kind": "pill", "tones": theme.STATE_TONES, "w": 2.1, "edit": "select", "options": TASK_STATES},
        {"key": "prioridad", "label": "Prioridad", "kind": "pill", "tones": theme.PRIORITY_TONES, "w": 1.6, "edit": "select", "options": PRIORITIES},
        {"key": "vence", "label": "Vence", "kind": "due", "w": 2, "edit": "date"},
        {"key": "horas", "label": "Horas", "kind": "number", "suffix": " h", "w": 1, "edit": "number", "step": 0.5, "max": 500},
        {"key": "_del", "label": "", "w": 0.8, "edit": "delete"},
    ]
    changes = tables.inline_table(rows, columns, "tk", can_edit=can_edit,
                                  empty=("No hay tareas con ese filtro", "Quita un filtro o crea una tarea nueva."), icon="filter_alt_off")
    overdue = sum(1 for r in rows if r["late"])
    st.caption(f"{len(rows)} {'tarea' if len(rows) == 1 else 'tareas'}" + (f" · {overdue} {'vencida' if overdue == 1 else 'vencidas'}" if overdue else "")
               + " · Cambia cualquier dato en la tabla y se guarda solo.")
    removed = [rid for rid, cols in changes.items() if cols.get("__delete__")]
    if removed:
        titles = {r["id"]: r["titulo"] for r in rows}
        if attempt(ctx, lambda: actions.delete_rows(
                ctx.store, ctx.user, "3_Tareas", "tarea_id", removed, lambda sheets, fresh, rid: auth.check_delete_task(sheets, fresh, rid),
                "eliminar tarea", titles), ok="Tarea eliminada"):
            st.rerun()
    changes = {rid: cols for rid, cols in changes.items() if not cols.get("__delete__")}
    if changes:
        fields = {"titulo": "titulo", "estado": "estado", "prioridad": "prioridad", "vence": "fecha_limite", "horas": "horas_reales", "resp_id": "asignado_a_id"}
        mapped = {rid: {fields[c]: value for c, value in cols.items()} for rid, cols in changes.items()}
        if attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "3_Tareas", "tarea_id", mapped,
                lambda sheets, fresh, rid, cols: auth.check_edit_task(sheets, fresh, rid, cols), "edición en línea de tareas",
                normalize=actions.task_columns), ok="Guardado"):
            st.rerun()


def _task_card(ctx, task, state, users, sales):
    task_id = text(task["tarea_id"])
    due = text(task["fecha_limite"])[:10]
    late = bool(due) and due < today().isoformat() and state != "Completada"
    meta = f"{person_name(users, task['asignado_a_id'])} · {due or 'sin fecha'} · {rules.task_progress(state)} %"
    with st.container(border=True):
        theme.task_card_head(text(task["titulo"]), text(task["prioridad"]), meta)
        if late:
            st.markdown('<p class="kb-meta late">Vencida</p>', unsafe_allow_html=True)
        if text(task["descripcion"]):
            st.caption(text(task["descripcion"])[:180])
        if text(task["venta_id"]):
            st.caption(sale_label(sales, task["venta_id"]))
        if not auth.can_edit_task(task, ctx.user):
            return
        editor = st.expander("Editar tarea")
        with editor, st.form(f"task-{task_id}"):
            next_state = st.selectbox("Etapa", TASK_STATES, index=TASK_STATES.index(state), key=f"st-{task_id}")
            hours = st.number_input("Horas reales", min_value=0.0, max_value=500.0, step=0.5,
                                    value=float(to_number(task["horas_reales"]) or 0.0), key=f"hr-{task_id}")
            comments = st.text_input("Comentarios", value=text(task["comentarios"]), key=f"cm-{task_id}")
            extra = None
            if auth.is_leader(ctx.user):
                extra = st.checkbox("Hora extra autorizada", value=truthy(task["es_hora_extra"]), key=f"ex-{task_id}")
            if st.form_submit_button("Actualizar"):
                changes = {"estado": next_state, "horas_reales": hours, "comentarios": comments.strip()[:1000],
                           "fecha_completada": today().isoformat() if next_state == "Completada" else ""}
                if extra is not None:
                    changes["es_hora_extra"] = bool(extra)
                if attempt(ctx, lambda: write_change(
                    ctx.store, ctx.user, "3_Tareas", lambda frame: replace_values(frame, "tarea_id", task_id, changes),
                    "actualizar tarea", task_id, "Campos: " + ", ".join(sorted(changes)),
                    check=lambda sheets, fresh: auth.check_edit_task(sheets, fresh, task_id, changes),
                ), ok="Tarea completada" if next_state == "Completada" else "Tarea actualizada"):
                    if next_state == "Completada":
                        st.balloons()
                    st.rerun()


def _monthly_goals(ctx):
    goals = ctx.live.get("metas", [])
    if not goals:
        st.caption("Aún no hay metas definidas para este mes (la dirección las define en Administración → Metas del equipo).")
        return
    editors.goals_editor(ctx, goals, "goals_month", with_person=auth.is_leader(ctx.user))


def _personal_goals(ctx):
    """Objetivos personales en texto libre (filas ``meta_personal.<user_id>.<nn>`` en 0_Parametros)."""
    user, params = ctx.user, ctx.data["0_Parametros"]
    prefix = f"{auth.GOAL_PREFIX}{user['id']}."
    mine = params[params["clave"].map(text).str.startswith(prefix)].sort_values("clave")
    current = [text(value) for value in mine["valor"]]
    with st.form("personal-goals"):
        goals = st.text_area("Objetivos (uno por línea)", value="\n".join(current), height=100)
        if st.form_submit_button("Guardar objetivos"):
            lines = [line.strip()[:250] for line in goals.splitlines() if line.strip()][:20]

            def update(frame):
                kept = frame[~frame["clave"].map(text).str.startswith(prefix)]
                for number, goal in enumerate(lines, start=1):
                    kept = append_unique(kept, "clave", {"clave": f"{prefix}{number:02d}", "valor": goal,
                                                         "descripcion": "Objetivo personal (visible solo para su dueño y las personas líderes)."})
                return kept.reset_index(drop=True)

            if attempt(ctx, lambda: write_change(
                ctx.store, user, "0_Parametros", update, "actualizar metas", user["id"], f"{len(lines)} objetivos",
                check=lambda sheets, fresh: auth.check_own_goals(fresh, user["id"])), ok="Objetivos guardados"):
                st.rerun()


# --- Calendario ---------------------------------------------------------------------------------

_EVENT_COLUMNS = ["Inicio", "Fin", "Reunión", "Tipo", "Modalidad", "Lugar o enlace", "Responsable", "Venta", "Estado"]
CAL_MODES = ("Mes", "Semana", "Agenda")


def _event_row(event, data):
    return {
        "Inicio": text(event["fecha_inicio_iso"]).replace("T", " "), "Fin": text(event["fecha_fin_iso"])[11:], "Reunión": text(event["titulo"]),
        "Tipo": text(event["tipo_evento"]), "Modalidad": text(event["modalidad"]), "Lugar o enlace": text(event["ubicacion_o_link"]),
        "Responsable": person_name(data["1_Usuarios"], event["responsable_id"]),
        "Venta": sale_label(data["2_Clientes_Ventas"], event["venta_id"]), "Estado": tables.with_emoji(event["estado"], tables.EVENT_EMOJI),
    }


def events_frame(ctx, days):
    data = ctx.data
    now = datetime.now(COT).replace(tzinfo=None)
    rows = []
    for _, event in data["6_Calendario_Eventos"].iterrows():
        try:
            start = datetime.fromisoformat(text(event["fecha_inicio_iso"]))
        except ValueError:
            continue
        if now - timedelta(hours=1) <= start <= now + timedelta(days=days):
            rows.append(_event_row(event, data))
    return pd.DataFrame(rows, columns=_EVENT_COLUMNS)


def ics_for(event):
    """Archivo .ics de un evento (para importarlo en cualquier calendario). No es una invitación."""
    def stamp(value):
        return datetime.fromisoformat(text(value)).strftime("%Y%m%dT%H%M%S")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SAVA SOFTWARE//Espacio interno//ES", "BEGIN:VEVENT",
             f"UID:{text(event['evento_id'])}@sava", f"DTSTART;TZID=America/Bogota:{stamp(event['fecha_inicio_iso'])}",
             f"DTEND;TZID=America/Bogota:{stamp(event['fecha_fin_iso'])}", f"SUMMARY:{text(event['titulo']).replace(',', ' ')}",
             f"LOCATION:{text(event['ubicacion_o_link']).replace(',', ' ')}", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines).encode("utf-8")


def _cal_set(day):
    st.session_state["cal_cursor"] = day
    st.session_state["cal_goto"] = day


def _cal_move(delta):
    _cal_set(agenda.shift_cursor(st.session_state["cal_cursor"], st.session_state.get("cal_mode", "Mes"), delta))


def _cal_today():
    _cal_set(today())


def _cal_goto():
    st.session_state["cal_cursor"] = st.session_state["cal_goto"]


def calendar_view(ctx):
    st.session_state.setdefault("cal_cursor", today())
    st.session_state.setdefault("cal_goto", st.session_state["cal_cursor"])
    st.session_state.setdefault("cal_mode", "Mes")
    view_cal_view = view_switch(["Calendario", "Lista de reuniones", "Seguimiento"], "cal_view")
    if view_cal_view == "Calendario":
        _calendar_panel(ctx)
    if view_cal_view == "Lista de reuniones":
        _meeting_list(ctx)
    if view_cal_view == "Seguimiento":
        _meeting_follow_up(ctx)
    with st.expander("¿Cómo funciona el calendario?"):
        st.caption(CALENDAR_NOTICE)

def _calendar_panel(ctx):
    cursor, mode = st.session_state["cal_cursor"], st.session_state["cal_mode"]
    left, middle, right = st.columns([2.4, 4, 2.4], vertical_alignment="center")
    left.radio("Vista", CAL_MODES, horizontal=True, key="cal_mode", label_visibility="collapsed")
    nav = middle.columns([1, 4, 1], vertical_alignment="center")
    nav[0].button(":material/chevron_left:", key="cal_prev", on_click=_cal_move, args=(-1,), help="Anterior", use_container_width=True)
    title = agenda.month_title(cursor.year, cursor.month) if mode == "Mes" else (
        f"Semana del {agenda.week_days(cursor)[0].day} de {agenda.MONTHS_ES[agenda.week_days(cursor)[0].month - 1]}" if mode == "Semana" else "Próximos 30 días")
    nav[1].markdown(f'<div class="sv-cal-title">{escape(title)}</div>', unsafe_allow_html=True)
    nav[2].button(":material/chevron_right:", key="cal_next", on_click=_cal_move, args=(1,), help="Siguiente", use_container_width=True)
    end = right.columns([1, 1.5], vertical_alignment="center")
    end[0].button("Hoy", key="cal_today", on_click=_cal_today, use_container_width=True)
    filters = end[1].popover("Filtros", icon=":material/filter_list:", use_container_width=True)
    if page_actions(ctx, [(":material/event: Agendar reunión", "ev_new", "primary")])[0]:
        dialogs.event_dialog(ctx, day=cursor)
    with filters:
        shown = tables.pill_filter("Mostrar", list(agenda.KIND_LABELS.values()), key="cal_kinds", default=list(agenda.KIND_LABELS.values()))
        st.date_input("Ir a una fecha", key="cal_goto", on_change=_cal_goto, format="DD/MM/YYYY")
    cursor, mode = st.session_state["cal_cursor"], st.session_state["cal_mode"]
    wanted = {k for k, label in agenda.KIND_LABELS.items() if not shown or label in shown}
    start, end = agenda.view_range(cursor, mode)
    items = agenda.collect_items(ctx.data, start, end, wanted, today())
    by_day = agenda.group_by_day(items)
    with filters:
        st.markdown(agenda.legend_html(wanted), unsafe_allow_html=True)
    if mode == "Mes":
        st.markdown(agenda.month_html(cursor.year, cursor.month, by_day, today(), cursor), unsafe_allow_html=True)
    elif mode == "Semana":
        st.markdown(agenda.week_html(agenda.week_days(cursor), by_day, today(), cursor), unsafe_allow_html=True)
    else:
        st.markdown(agenda.agenda_html(items, today(), "No hay nada programado en los próximos 30 días."), unsafe_allow_html=True)
        return
    strip = st.columns(7)
    for column, day in zip(strip, agenda.week_days(cursor)):
        column.button(f"{agenda.WEEKDAYS_SHORT[day.weekday()]} {day.day}", key=f"cal_day_{day.isoformat()}", on_click=_cal_set, args=(day,),
                      type="primary" if day == cursor else "secondary", use_container_width=True)
    theme.section(agenda.long_date(cursor), f"{len(by_day.get(cursor, []))} {'elemento' if len(by_day.get(cursor, [])) == 1 else 'elementos'}")
    st.markdown(agenda.agenda_html(by_day.get(cursor, []), today(), "Día libre: no hay nada programado."), unsafe_allow_html=True)


def _event_fields(row, cols):
    """Traduce lo editado en la tabla a columnas del contrato; al mover la reunión se conserva su duración."""
    fields = {"titulo": "titulo", "tipo": "tipo_evento", "lugar": "ubicacion_o_link", "resp_id": "responsable_id", "estado": "estado"}
    out = {fields[c]: v for c, v in cols.items() if c in fields}
    if "inicio" in cols or "hora" in cols:
        hour = text(cols.get("hora", row["hora"])).strip()
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hour):
            raise DataError("La hora debe tener el formato HH:MM (por ejemplo 14:30).")
        day = cols.get("inicio", row["inicio"])
        day = day.isoformat()[:10] if hasattr(day, "isoformat") else text(day)[:10]
        start = datetime.fromisoformat(f"{day}T{hour}")
        try:
            length = datetime.fromisoformat(row["fin_iso"]) - datetime.fromisoformat(row["inicio_iso"])
        except ValueError:
            length = timedelta(minutes=30)
        out["fecha_inicio_iso"] = start.strftime("%Y-%m-%dT%H:%M")
        out["fecha_fin_iso"] = (start + length).strftime("%Y-%m-%dT%H:%M")
    return out


def _meeting_list(ctx):
    data, user = ctx.data, ctx.user
    events = data["6_Calendario_Eventos"]
    if events.empty:
        theme.empty_state("Aún no hay reuniones visibles para ti", "Agenda la primera con «Agendar reunión».", "event")
        return
    leader, me = auth.is_leader(user), user["id"]
    ordered = events.assign(_s=events["fecha_inicio_iso"].map(text)).sort_values("_s")
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in data["1_Usuarios"].iterrows() if truthy(r.get("activo", True))}
    rows = [{"id": text(r["evento_id"]), "inicio": text(r["fecha_inicio_iso"])[:10], "hora": text(r["fecha_inicio_iso"])[11:16],
             "titulo": text(r["titulo"]), "tipo": text(r["tipo_evento"]), "lugar": text(r["ubicacion_o_link"]),
             "resp_id": text(r["responsable_id"]), "resp": person_name(data["1_Usuarios"], r["responsable_id"]), "estado": text(r["estado"]),
             "inicio_iso": text(r["fecha_inicio_iso"]), "fin_iso": text(r["fecha_fin_iso"])} for _, r in ordered.iterrows()]
    columns = [
        {"key": "inicio", "label": "Fecha", "kind": "date", "w": 1.7, "edit": "date"},
        {"key": "hora", "label": "Hora", "w": 1, "edit": "text", "max_chars": 5, "placeholder": "HH:MM"},
        {"key": "titulo", "label": "Reunión", "kind": "strong", "w": 3, "edit": "text", "max_chars": 150},
        {"key": "tipo", "label": "Tipo", "w": 2.4, "edit": "select", "options": EVENT_TYPES},
        {"key": "lugar", "label": "Lugar o enlace", "w": 2, "edit": "text", "max_chars": 300},
        {"key": "resp_id", "display": "resp", "label": "Responsable", "kind": "person", "w": 2, "edit": "select",
         "options": list(people), "format": lambda uid: people.get(uid, uid)},
        {"key": "estado", "label": "Estado", "w": 1.7, "edit": "select", "options": EVENT_STATES},
        {"key": "_del", "label": "", "w": 0.8, "edit": "delete"}]

    def can_edit(row):
        if leader:
            return True
        return {"inicio", "hora", "titulo", "lugar", "estado", "_del"} if row["resp_id"] == me else False

    changes = tables.inline_table(rows, columns, "ev", can_edit=can_edit, empty=("Aún no hay reuniones visibles para ti", ""), icon="event")
    st.caption("Cambia fecha, hora, lugar o estado directamente en la tabla; se guarda solo. Si la reunión está en Google Calendar, "
               "ese evento no se actualiza solo.")
    removed = [rid for rid, cols in changes.items() if cols.get("__delete__")]
    if removed:
        titles = {r["id"]: r["titulo"] for r in rows}
        if attempt(ctx, lambda: actions.delete_rows(
                ctx.store, ctx.user, "6_Calendario_Eventos", "evento_id", removed,
                lambda sheets, fresh, rid: auth.check_edit_event(sheets, fresh, rid), "eliminar reunión", titles), ok="Reunión eliminada"):
            st.rerun()
    edits = {rid: cols for rid, cols in changes.items() if not cols.get("__delete__")}
    if edits:
        by_id = {r["id"]: r for r in rows}
        try:
            mapped = {rid: _event_fields(by_id[rid], cols) for rid, cols in edits.items()}
        except (DataError, ValueError) as exc:
            st.error(str(exc) if isinstance(exc, DataError) else "La fecha o la hora no son válidas.")
        else:
            if attempt(ctx, lambda: actions.apply_inline_changes(
                    ctx.store, ctx.user, "6_Calendario_Eventos", "evento_id", mapped,
                    lambda sheets, fresh, rid, cols: auth.check_edit_event_fields(sheets, fresh, rid, cols), "edición en línea de reuniones"), ok="Guardado"):
                st.rerun()
    picked = st.selectbox("Descargar .ics de", [text(v) for v in ordered["evento_id"]],
                          format_func=lambda v: text(ordered[ordered["evento_id"].map(text) == v].iloc[0]["titulo"]))
    st.download_button("Descargar .ics", ics_for(ordered[ordered["evento_id"].map(text) == picked].iloc[0]), file_name=f"{picked}.ics", mime="text/calendar")


def _meeting_follow_up(ctx):
    data, user = ctx.data, ctx.user
    events = data["6_Calendario_Eventos"]
    mine = events[(events["responsable_id"].map(text) == user["id"]) | (auth.is_leader(user))]
    if mine.empty:
        theme.empty_state("No tienes reuniones por actualizar", "", "✅")
        return
    labels = {text(r["evento_id"]): f"{text(r['titulo'])} · {text(r['fecha_inicio_iso'])}" for _, r in mine.iterrows()}
    with st.form("update-meeting"):
        event_id = st.selectbox("Reunión", list(labels), format_func=labels.get)
        state = st.selectbox("Estado", EVENT_STATES)
        result = st.text_area("Notas de resultado")
        if st.form_submit_button("Guardar") and attempt(ctx, lambda: write_change(
            ctx.store, user, "6_Calendario_Eventos",
            lambda f: replace_values(f, "evento_id", event_id, {"estado": state, "notas_resultado": result.strip()[:2000]}),
            "actualizar reunión", event_id, f"Estado: {state}", check=lambda s, fresh: auth.check_edit_event(s, fresh, event_id)),
                ok="Reunión actualizada"):
            st.rerun()


# --- Documentos ----------------------------------------------------------------------

def documents_view(ctx):
    """Documentos en tarjetas (solo Word y Excel) con editor dentro de la app; Google Workspace queda como opción."""
    docs = ctx.data["4_Documentos_Venta"]
    if len(docs):
        docs = docs[docs["nombre_archivo"].map(lambda v: text(v).lower().endswith((".docx", ".xlsx")))]
        docs = docs[[_visible(r, ctx.user) for _, r in docs.iterrows()]]
    opened = st.session_state.get("doc_open")
    if opened and len(docs) and opened in set(docs["doc_id"].map(text)):
        _doc_editor(ctx, docs[docs["doc_id"].map(text) == opened].iloc[0])
        return
    _doc_gallery(ctx, docs)
    if auth.is_leader(ctx.user):
        with st.expander("Subir un documento Word o Excel", icon=":material/upload_file:"):
            _upload_form(ctx)
    else:
        st.caption("Aquí tienes las plantillas de cotización y venta. Descárgalas y complétalas; "
                   "solo la dirección gestiona y cambia documentos.")
    if integrations.google_ready(ctx):
        with st.expander("Google Workspace", icon=":material/cloud:"):
            _google_section(ctx)


def _visible(document, user):
    try:
        auth.check_document_access(document, user)
        return True
    except auth.AccessError:
        return False


def _doc_title(name):
    stem = re.sub(r"\.(docx|xlsx)$", "", text(name), flags=re.I)
    return re.sub(r"^SAVA( SOFTWARE)? - ", "", stem)


def _doc_gallery(ctx, docs):
    if docs.empty:
        theme.empty_state("Aún no hay documentos", "Sube un Word o Excel, o genera una propuesta desde Ventas.", "folder_open")
        return
    groups = {"Plantillas de venta": [], "Ventas y propuestas": [], "Cobro y facturación": [], "Contratos del equipo": [], "Empresa": []}
    for _, row in docs.sort_values("nombre_archivo").iterrows():
        name = text(row["nombre_archivo"])
        key = ("Plantillas de venta" if text(row["tipo_documento"]) == DOC_TEMPLATE else "Ventas y propuestas" if text(row["venta_id"])
               else "Cobro y facturación" if any(w in name.lower() for w in ("cobro", "factura"))
               else "Contratos del equipo" if "contrato" in name.lower() and "plantilla" not in name.lower() else "Empresa")
        groups[key].append(row)
    for title, rows in groups.items():
        if not rows:
            continue
        theme.section(title, f"{len(rows)} {'documento' if len(rows) == 1 else 'documentos'}")
        grid = st.columns(3)
        for n, row in enumerate(rows):
            excel = text(row["nombre_archivo"]).lower().endswith(".xlsx")
            meta = f"{'Excel' if excel else 'Word'} · {text(row['tamano_kb']) or '—'} KB · {tables.date_text(text(row['fecha_subida'])[:10])}"
            with grid[n % 3].container(border=True):
                st.markdown(f'<div class="doc-card"><div class="ic {"x" if excel else "w"}"><span class="msi">{"table_chart" if excel else "description"}</span></div>'
                            f'<div><div class="t">{escape(_doc_title(row["nombre_archivo"]))}</div><div class="m">{escape(meta)}</div></div></div>',
                            unsafe_allow_html=True)
                if st.button("Abrir", key=f"open-{text(row['doc_id'])}", icon=":material/open_in_new:", use_container_width=True):
                    st.session_state["doc_open"] = text(row["doc_id"])
                    st.rerun()


def _doc_editor(ctx, document):
    doc_id, path, filename = text(document["doc_id"]), text(document["ruta_repo_privado"]), text(document["nombre_archivo"])
    content = st.session_state.get(f"_doc_{doc_id}")
    if content is None:
        try:
            content = st.session_state[f"_doc_{doc_id}"] = ctx.store.get_document(path)
        except StoreError as exc:
            st.error(str(exc))
            content = None
    head = st.columns([6, 1.6, 1.3], vertical_alignment="center")
    head[0].markdown(f"#### {escape(_doc_title(filename))}")
    if content is not None:
        head[1].download_button("Descargar", content, file_name=filename, icon=":material/download:", use_container_width=True, key=f"dl-{doc_id}",
                                mime=editors.EXCEL_MIME if filename.lower().endswith(".xlsx") else editors.WORD_MIME)
    if head[2].button("Cerrar", icon=":material/close:", use_container_width=True, key=f"close-{doc_id}"):
        st.session_state.pop("doc_open", None)
        st.rerun()
    if content is None:
        return
    writable = editors.can_write(document, ctx.user)
    if filename.lower().endswith(".xlsx"):
        _excel_editor(ctx, document, content, writable)
        return
    try:
        lines = editors.docx_lines(content)
    except Exception as exc:
        st.error(f"No se pudo leer el documento Word ({type(exc).__name__}).")
        return
    left, right = st.columns(2)
    with left, st.container(key=f"docedit-{doc_id}"):
        new_text = st.text_area("Contenido", value="\n".join(lines), height=560, key=f"docx-{doc_id}", label_visibility="collapsed", disabled=not writable)
        st.caption("Cada línea es un párrafo · «# » título · «## » subtítulo · «- » viñeta. Tablas, imágenes y estilos del original se conservan.")
        if writable and st.button("Guardar nueva versión", type="primary", icon=":material/save:", key=f"save-{doc_id}"):
            new_content = editors.docx_apply(content, new_text)
            if editors.update_document(ctx, document, new_content):
                st.session_state[f"_doc_{doc_id}"] = new_content
                st.session_state.pop(f"docx-{doc_id}", None)
                st.rerun()
    right.markdown(editors.page_html(new_text), unsafe_allow_html=True)


def _excel_editor(ctx, document, content, writable):
    doc_id = text(document["doc_id"])
    try:
        sheets, sheet, rows, columns = editors.xlsx_sheet(content, st.session_state.get(f"xl-sheet-{doc_id}"))
    except Exception as exc:
        st.error(f"No se pudo leer el Excel ({type(exc).__name__}).")
        return
    if len(sheets) > 1:
        st.segmented_control("Hoja", sheets, default=sheet, key=f"xl-sheet-{doc_id}", label_visibility="collapsed")
    changes = tables.inline_table(rows, columns, f"xl_{doc_id}_{sheet}", can_edit=lambda row: writable, page_size=30,
                                  empty=("Hoja vacía", ""), icon="table_chart")
    st.caption("Cambia una celda y se guarda como nueva versión del Excel (las fórmulas se escriben empezando con «=»).")
    if changes and writable:
        new_content = editors.xlsx_apply(content, sheet, changes)
        if editors.update_document(ctx, document, new_content):
            st.session_state[f"_doc_{doc_id}"] = new_content
            st.rerun()


def _upload_form(ctx):
    data, user = ctx.data, ctx.user
    sales = data["2_Clientes_Ventas"]
    options = ([""] if auth.is_leader(user) else []) + [text(value) for value in sales["venta_id"]]
    if not options:
        st.caption("Registra una venta para adjuntarle documentos.")
        return
    with st.form(form_key("doc")):
        cols = st.columns(2)
        sale_id = cols[0].selectbox("Venta", options, format_func=lambda v: sale_label(sales, v) if v else INSTITUTIONAL_LABEL)
        types = (DOCUMENT_TYPES + INSTITUTIONAL_DOC_TYPES) if auth.is_leader(user) else DOCUMENT_TYPES
        doc_type = cols[1].selectbox("Tipo", types, help="«Institucional (equipo)» lo ve todo el equipo; «Institucional (dirección)» solo la dirección.")
        upload = st.file_uploader("Archivo Word o Excel", type=list(UPLOAD_EXTENSIONS))
        notes = st.text_input("Notas (opcional)")
        if st.form_submit_button("Subir", type="primary", icon=":material/upload:"):
            if upload is None:
                st.error("Selecciona un archivo.")
            elif not sale_id and doc_type not in INSTITUTIONAL_DOC_TYPES:
                st.error("Un documento sin venta debe ser de tipo institucional.")
            else:
                _store_new_document(ctx, sale_id, doc_type, upload.name, upload.getvalue(), notes)


def _store_new_document(ctx, sale_id, doc_type, original_name, content, notes):
    user = ctx.user
    doc_id = pending_id("doc", "DOC")
    path = f"documentos/{sale_id or 'institucional'}/{doc_id}__{editors.safe_filename(original_name)}"
    row = {"doc_id": doc_id, "venta_id": sale_id, "tipo_documento": doc_type, "nombre_archivo": original_name[:150],
           "ruta_repo_privado": path, "tamano_kb": max(1, ceil(len(content) / 1024)), "subido_por_id": user["id"],
           "fecha_subida": cot_now(), "notas": notes.strip()[:500]}
    # Orden deliberado: primero el archivo, luego sus metadatos (reintento idempotente por doc_id), con
    # autorización contra el workbook FRESCO antes de tocar el repositorio.
    try:
        authorize_fresh(ctx, lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id))
        ctx.store.put_document(path, content)
    except (StoreError, auth.AccessError) as exc:
        st.error(f"No se pudo subir el archivo: {exc}")
        return
    if attempt(ctx, lambda: write_change(
        ctx.store, user, "4_Documentos_Venta", lambda frame: append_unique(frame, "doc_id", row), "subir documento", doc_id,
        f"Tipo: {doc_type}; {row['tamano_kb']} KB", check=lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id),
    ), clear="doc", ok="Documento guardado en el repositorio privado"):
        st.rerun()
    else:
        st.warning("El archivo se subió pero sus metadatos no se guardaron; reintenta con el mismo archivo.")


def _google_section(ctx):
    data, user = ctx.data, ctx.user
    workspace, sales = data["5_Workspace_Google"], data["2_Clientes_Ventas"]
    if not ctx.config.google:
        st.info(ctx.config.google_issue or "Google Workspace está desactivado: configura la sección [google] en Secrets "
                "(OAuth, APIs activadas y permisos). Mientras tanto no se edita nada en Google.")
    if auth.is_leader(user):
        with st.form("link-google"):
            kind = st.selectbox("Tipo", ["docs", "sheets"])
            title = st.text_input("Título")
            url = st.text_input("Enlace de edición")
            sale_id = st.selectbox("Venta (opcional)", [""] + [text(v) for v in sales["venta_id"]], format_func=lambda v: sale_label(sales, v))
            if st.form_submit_button("Vincular archivo"):
                try:
                    file_id = GoogleWorkspace.document_id(url) if kind == "docs" else GoogleWorkspace.spreadsheet_id(url)
                except StoreError as exc:
                    st.error(str(exc))
                else:
                    ws_id, stamp = pending_id("ws", "GWS"), cot_now()
                    row = {"ws_doc_id": ws_id, "tipo": kind, "titulo": (title.strip() or "Sin título")[:200], "google_file_id": file_id,
                           "url_edicion": url.strip(), "venta_id": sale_id, "tarea_id": "", "creado_por_id": user["id"],
                           "fecha_creacion": stamp, "ultima_actualizacion": stamp}
                    if attempt(ctx, lambda: write_change(
                        ctx.store, user, "5_Workspace_Google", lambda f: append_unique(f, "ws_doc_id", row), "vincular Google", ws_id,
                        f"Tipo: {kind}", check=lambda s, fresh: auth.check_leader(fresh)), clear="ws", ok="Archivo vinculado"):
                        st.rerun()
    if workspace.empty:
        st.caption("No hay archivos de Google vinculados visibles para ti.")
        return
    labels = {text(r["ws_doc_id"]): f"{text(r['titulo'])} ({text(r['tipo'])})" for _, r in workspace.iterrows()}
    ws_id = st.selectbox("Archivo vinculado", list(labels), format_func=labels.get)
    link = workspace[workspace["ws_doc_id"].map(text) == ws_id].iloc[0]
    if text(link["url_edicion"]):
        st.link_button("Abrir en Google", text(link["url_edicion"]))
    if ctx.config.google:
        _google_editor(ctx, link)


def _google_editor(ctx, link):
    file_id, kind, ws_id = text(link["google_file_id"]), text(link["tipo"]), text(link["ws_doc_id"])
    if not GoogleWorkspace.valid_file_id(file_id):
        st.error("El identificador de Google del registro no es válido.")
        return
    key = f"_google_{ws_id}"
    try:
        google = GoogleWorkspace.from_config(ctx.config.google)
    except StoreError as exc:
        st.error(str(exc))
        return
    if st.button("Cargar contenido de Google", key=f"gload-{ws_id}"):
        try:
            if kind == "docs":
                _, body = google.read_doc(file_id)
                st.session_state[key] = body
            else:
                st.session_state[key] = "\n".join("\t".join(str(c) for c in row) for row in google.read_sheet(file_id))
        except StoreError as exc:
            st.error(str(exc))
    if key not in st.session_state:
        return
    edited = st.text_area("Contenido (se reemplaza al guardar)" if kind == "docs"
                          else "Celdas A1:Z50 (TSV; se reemplazan como VALORES, no como fórmulas)",
                          value=st.session_state[key], height=240, key=f"gedit-{ws_id}")
    if st.button("Guardar en Google", key=f"gsave-{ws_id}"):
        try:
            if kind == "docs":
                google.replace_doc_text(file_id, edited)
            else:
                google.replace_sheet_values(file_id, "A1:Z50", [line.split("\t") for line in edited.splitlines()])
        except StoreError as exc:
            st.error(str(exc))
            return
        st.session_state[key] = edited
        attempt(ctx, lambda: write_audit(ctx.store, ctx.user, "5_Workspace_Google", "editar Google", ws_id, f"Tipo: {kind}"))
        st.success("Google confirmó la actualización.")
    st.caption("No es coedición en tiempo real: la app lee y reemplaza de forma explícita con una cuenta OAuth compartida.")


# --- Equipo: liquidación propia y datos confidenciales propios -----------------------------------

def my_account_view(ctx):
    """Mi cuenta: el pago del mes y los datos confidenciales en un solo lugar."""
    if view_switch(["Mi pago", "Mis datos"], "acct_view") == "Mi pago":
        my_payroll_view(ctx)
    else:
        my_data_view(ctx)


def my_payroll_view(ctx):
    rows = (ctx.live.get("liquidacion") or {}).get("filas", [])
    st.subheader(f"Periodo {ctx.live.get('periodo', '')}")
    if ctx.live.get("error"):
        st.info("La liquidación del mes aún no está disponible.")
    elif rows:
        row = rows[0]
        kpi_row([("Honorarios", cop(row["honorarios_cop"]), None), ("Comisión", cop(row["comision_cop"]), None),
                 ("Bono de equipo", cop(row["bono_equipo_cop"]), None), ("Horas extra", cop(row["horas_extra_cop"]), None)])
        kpi_row([("Total estimado del mes", cop(row["total_cop"]), None)])
        st.caption("Estimado con los pagos recibidos hasta hoy. Comisión y bono según la cláusula séptima de tu contrato; "
                   "se pagan en el mes en que el cliente paga y en proporción a lo recibido.")
    history = ctx.data["12_Liquidaciones"]
    if not history.empty:
        st.subheader("Meses anteriores")
        tables.liquidation_table(history.sort_values("periodo", ascending=False), ctx.data["1_Usuarios"])


def my_data_view(ctx):
    user, key = ctx.user, ctx.config.data_key
    st.subheader("Mis datos confidenciales")
    st.caption("Los necesita SAVA para tu contrato y tus pagos (Ley 1581 de 2012). Se guardan cifrados; solo tú y las personas líderes pueden verlos.")
    if not key:
        st.warning("El cifrado aún no está configurado (falta security.data_key en Secrets). Pídele a la dirección que lo active.")
        return
    try:
        current = personal.read_personal(ctx.data, key, ctx.config.previous_keys, user["id"], user)
    except (CryptoError, auth.AccessError) as exc:
        st.error(str(exc))
        return
    with st.form("my-confidential"):
        values = {k: st.text_input(label, value=current.get(k, ""), key=f"my-{k}") for k, label in PERSONAL_FIELDS}
        if st.form_submit_button("Guardar (cifrado)"):
            if attempt(ctx, lambda: personal.save_personal(ctx.store, user, key, user["id"], values), ok="Datos guardados"):
                st.rerun()
