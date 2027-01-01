"""Tareas y agenda en una sola sección: lo que hay por hacer (tareas y reuniones juntas), calendario, tablero y metas."""
import re
from datetime import date, datetime, timedelta
from html import escape

import streamlit as st

from sava_app import actions, agenda, auth, dialogs, editors, tables, theme
from sava_app.data import DataError, append_unique, write_change
from sava_app.schema import EVENT_MODALITIES, EVENT_STATES, EVENT_TYPES, PRIORITIES, TASK_STATES, shown, text, to_number, truthy
from sava_app.ui import active_users, attempt, form_key, page_actions, pending_id, person_name, today, view_switch
from sava_app.views_goal import company_goal_view

TASK, EVENT = "tarea", "reunion"
QUICK_EVENT_TYPE = "Privada Interna"  # la ven su responsable y la dirección; el tipo se cambia en «Editar»
CAL_MODES = ("Mes", "Semana", "Agenda")
CALENDAR_NOTICE = (
    "Las reuniones se guardan en el calendario de SAVA (hora de Colombia). Si Google Workspace está conectado, puedes "
    "crearlas también en Google Calendar con invitados, recordatorios y enlace de Meet (Google envía las invitaciones; "
    "la app no envía correos). Una reunión «Privada Interna» solo la ven su responsable, sus invitados y las personas líderes."
)
TASK_FIELDS = {"titulo": "titulo", "resp_id": "asignado_a_id", "estado_t": "estado", "prioridad": "prioridad", "vence": "fecha_limite",
               "horas": "horas_reales", "descripcion": "descripcion", "comentarios": "comentarios", "extra": "es_hora_extra"}
EVENT_FIELDS = {"titulo": "titulo", "resp_id": "responsable_id", "tipo": "tipo_evento", "modalidad": "modalidad", "lugar": "ubicacion_o_link",
                "estado_e": "estado", "notas": "notas_resultado"}


def agenda_view(ctx):
    if page_actions(ctx, [(":material/add: Nueva con detalle", "ag_new", "primary")])[0]:
        dialogs.activity_dialog(ctx)
    view = view_switch(["Por hacer", "Calendario", "Tablero", "Metas"], "ag_view")
    {"Por hacer": _todo, "Calendario": _calendar, "Tablero": _board, "Metas": _goals}[view](ctx)


# --- Filas: tareas y reuniones con la misma forma --------------------------------------------------------------------

def item_rows(data, today_):
    """Tareas y reuniones visibles, como filas de una sola lista ordenada por fecha y hora."""
    users, sales = data["1_Usuarios"], data["2_Clientes_Ventas"]
    companies = {text(r["venta_id"]): text(r["empresa_nombre"]) for _, r in sales.iterrows()}
    rows = []
    for _, r in data["3_Tareas"].iterrows():
        due, done = tables.to_date(r["fecha_limite"]), text(r["estado"]) == "Completada"
        rows.append({
            "id": text(r["tarea_id"]), "clase": TASK, "titulo": text(r["titulo"]), "resp_id": text(r["asignado_a_id"]),
            "resp": person_name(users, r["asignado_a_id"]), "creador": text(r["creado_por_id"]), "dia": due, "hora": "", "hecho": done, "done": done,
            "detalle": " · ".join(p for p in (companies.get(text(r["venta_id"]), ""), text(r["descripcion"]) or text(r["comentarios"])) if p)[:110],
            "etiqueta": text(r["prioridad"]), "estado": text(r["estado"]), "late": bool(due) and due < today_ and not done,
            "estado_t": text(r["estado"]), "prioridad": text(r["prioridad"]), "vence": text(r["fecha_limite"])[:10], "horas": to_number(r["horas_reales"]),
            "descripcion": text(r["descripcion"]), "comentarios": text(r["comentarios"]), "extra": truthy(r["es_hora_extra"])})
    for _, r in data["6_Calendario_Eventos"].iterrows():
        start, done = text(r["fecha_inicio_iso"]), text(r["estado"]) != "Programada"
        day = tables.to_date(start)
        rows.append({
            "id": text(r["evento_id"]), "clase": EVENT, "titulo": text(r["titulo"]), "resp_id": text(r["responsable_id"]),
            "resp": person_name(users, r["responsable_id"]), "creador": "", "dia": day, "hora": start[11:16], "hecho": done, "done": done,
            "detalle": " · ".join(p for p in (companies.get(text(r["venta_id"]), ""), shown(r["tipo_evento"]), text(r["ubicacion_o_link"])) if p)[:110],
            "etiqueta": "Reunión" if text(r["estado"]) != "Cancelada" else "Cancelada", "estado": text(r["estado"]),
            "late": bool(day) and day < today_ and not done, "inicio": start[:10], "tipo": text(r["tipo_evento"]), "modalidad": text(r["modalidad"]),
            "lugar": text(r["ubicacion_o_link"]), "estado_e": text(r["estado"]), "notas": text(r["notas_resultado"]),
            "inicio_iso": start, "fin_iso": text(r["fecha_fin_iso"])})
    for row in rows:
        row["cuando"] = when_text(row["dia"], row["hora"], today_)
    return sorted(rows, key=lambda r: (r["dia"] or date.max, r["hora"] or "99:99", r["titulo"].lower()))


def when_text(day, hour, today_):
    if day is None:
        return "Sin fecha"
    near = {0: "Hoy", 1: "Mañana", -1: "Ayer"}.get((day - today_).days)
    label = near or f"{agenda.WEEKDAYS_SHORT[day.weekday()]} {day.day} {tables.MONTHS_SHORT_ES[day.month - 1]}" + (f" {day.year}" if day.year != today_.year else "")
    return f"{label}, {hour}" if hour else label


GROUPS = (("Atrasadas", "danger"), ("Hoy", "info"), ("Próximos 7 días", "teal"), ("Más adelante", "neutral"), ("Sin fecha", "neutral"))


def group_of(row, today_):
    if row["dia"] is None:
        return "Sin fecha"
    days = (row["dia"] - today_).days
    return "Atrasadas" if days < 0 else "Hoy" if days == 0 else "Próximos 7 días" if days <= 7 else "Más adelante"


def editable_keys(row, user):
    """Lo que esa persona puede cambiar: la dirección todo; el equipo, lo suyo (sin reasignar ni autorizar horas extra)."""
    keys = set(TASK_FIELDS) if row["clase"] == TASK else set(EVENT_FIELDS) | {"inicio", "hora"}
    if auth.is_leader(user):
        return keys | {"_del"}
    if user["id"] not in (row["resp_id"], row["creador"]):
        return set()
    return (keys - {"resp_id", "extra", "tipo"}) | {"_del"}


def _columns(ctx):
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in active_users(ctx.data["1_Usuarios"]).iterrows()}
    tones = dict(theme.PRIORITY_TONES) | {"Reunión": "violet", "Cancelada": "neutral"}
    return [
        {"key": "titulo", "label": "Actividad", "form_label": "¿Qué hay que hacer?", "kind": "stack", "extra": "detalle", "w": 4.6, "edit": "text", "max_chars": 200, "wide": True},
        {"key": "resp_id", "display": "resp", "label": "Responsable", "kind": "person", "w": 2.7, "edit": "select", "options": list(people),
         "format": lambda uid: people.get(uid, uid)},
        {"key": "cuando", "label": "Cuándo", "w": 1.5},
        {"key": "etiqueta", "label": "Prioridad", "kind": "pill", "tones": tones, "w": 1.1},
        {"key": "estado_t", "label": "Estado", "edit": "select", "options": TASK_STATES, "hidden": True},
        {"key": "prioridad", "label": "Prioridad", "edit": "select", "options": PRIORITIES, "hidden": True},
        {"key": "vence", "label": "Fecha límite", "edit": "date", "hidden": True},
        {"key": "horas", "label": "Horas dedicadas", "edit": "number", "step": 0.5, "max": 500, "hidden": True},
        {"key": "descripcion", "label": "Detalle", "edit": "area", "hidden": True},
        {"key": "comentarios", "label": "Comentarios", "edit": "area", "max_chars": 1000, "hidden": True},
        {"key": "extra", "label": "Hora extra autorizada", "edit": "check", "hidden": True},
        {"key": "inicio", "label": "Fecha", "edit": "date", "hidden": True},
        {"key": "hora", "label": "Hora (HH:MM)", "edit": "text", "max_chars": 5, "placeholder": "14:30", "hidden": True},
        {"key": "tipo", "label": "Tipo de reunión", "edit": "select", "options": EVENT_TYPES, "format": shown, "hidden": True},
        {"key": "estado_e", "label": "Estado", "edit": "select", "options": EVENT_STATES, "hidden": True},
        {"key": "modalidad", "label": "Modalidad", "edit": "select", "options": EVENT_MODALITIES, "hidden": True},
        {"key": "lugar", "label": "Lugar o enlace", "edit": "text", "max_chars": 300, "hidden": True},
        {"key": "notas", "label": "Notas del resultado", "edit": "area", "hidden": True},
        {"key": "_del", "label": "", "edit": "delete"},
    ]


def event_changes(row, cols):
    """Traduce el formulario a columnas del contrato; al mover la reunión se conserva su duración."""
    out = {EVENT_FIELDS[c]: v for c, v in cols.items() if c in EVENT_FIELDS}
    if "inicio" in cols or "hora" in cols:
        hour = text(cols.get("hora", row["hora"]))
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", hour):
            raise DataError("La hora debe tener el formato HH:MM (por ejemplo 14:30).")
        day = text(cols.get("inicio", row["inicio"]))[:10]
        if not day:
            raise DataError("La reunión necesita una fecha.")
        start = datetime.fromisoformat(f"{day}T{hour}")
        try:
            length = datetime.fromisoformat(row["fin_iso"]) - datetime.fromisoformat(row["inicio_iso"])
        except ValueError:
            length = timedelta(minutes=30)
        out |= {"fecha_inicio_iso": start.strftime("%Y-%m-%dT%H:%M"), "fecha_fin_iso": (start + length).strftime("%Y-%m-%dT%H:%M")}
    return out


def _apply(ctx, rows, changes):
    """Guarda lo que devolvió la lista o el tablero (editar, ✓ o eliminar), en tareas y en reuniones."""
    if not changes:
        return
    by_id = {r["id"]: r for r in rows}
    edited, removed, checked = tables.split_changes({i: c for i, c in changes.items() if i in by_id})
    for i in checked:
        edited[i] = {"estado_t": "Completada"} if by_id[i]["clase"] == TASK else {"estado_e": "Realizada"}
    done = False
    for kind, sheet, key, check_delete in ((TASK, "3_Tareas", "tarea_id", auth.check_delete_task), (EVENT, "6_Calendario_Eventos", "evento_id", auth.check_edit_event)):
        drop = [i for i in removed if by_id[i]["clase"] == kind]
        if drop:
            done |= bool(attempt(ctx, lambda: actions.delete_rows(  # noqa: B023 - se ejecuta aquí mismo
                ctx.store, ctx.user, sheet, key, drop, check_delete, f"eliminar {kind}", {i: by_id[i]["titulo"] for i in drop}), ok="Eliminada"))  # noqa: B023
        try:
            mapped = {i: ({TASK_FIELDS[c]: v for c, v in cols.items()} if kind == TASK else event_changes(by_id[i], cols))
                      for i, cols in edited.items() if by_id[i]["clase"] == kind}
        except DataError as exc:
            st.error(str(exc))
            continue
        if mapped:
            check = auth.check_edit_task if kind == TASK else auth.check_edit_event_fields
            done |= bool(attempt(ctx, lambda: actions.apply_inline_changes(  # noqa: B023
                ctx.store, ctx.user, sheet, key, mapped, check, f"editar {kind}", normalize=actions.task_columns if kind == TASK else None),  # noqa: B023
                ok="Hecho" if checked else "Guardado"))
    if done:
        st.rerun()


# --- Por hacer ------------------------------------------------------------------------------------------------------------

def _quick_add(ctx):
    """Una línea para crear: con hora queda como reunión; sin hora, como tarea."""
    leader = auth.is_leader(ctx.user)
    people = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in active_users(ctx.data["1_Usuarios"]).iterrows()} if leader else {}
    with st.container(key="quickadd"), st.form(form_key("quick"), border=False):
        slots = st.columns([3.4, 2.2, 1.9, 1.3, 1.6] if leader else [5, 1.9, 1.3, 1.6], vertical_alignment="bottom", gap="small")
        title = slots[0].text_input("¿Qué hay que hacer?", placeholder="Ej. Llamar a la ferretería para agendar la visita", max_chars=200)
        who = ctx.user["id"]
        if leader:
            who = slots[1].selectbox("Responsable", list(people), format_func=people.get, index=list(people).index(who) if who in people else 0)
        day = slots[-3].date_input("Fecha", value=today(), format="DD/MM/YYYY")
        hour = slots[-2].time_input("Hora", value=None, help="Déjala vacía si es una tarea.", step=timedelta(minutes=15))
        if slots[-1].form_submit_button("Agregar", type="primary", icon=":material/add:", use_container_width=True):
            new_id = pending_id("quick", "EVT" if hour else "TASK")
            if hour:
                fields = {"id": new_id, "tipo": QUICK_EVENT_TYPE, "titulo": title, "responsable_id": who, "inicio": datetime.combine(day, hour)}
                saved = attempt(ctx, lambda: actions.create_event(ctx.store, ctx.user, fields), clear="quick", ok="Reunión agendada")
            else:
                fields = {"id": new_id, "titulo": title, "asignado_a_id": who, "fecha_limite": day}
                saved = attempt(ctx, lambda: actions.create_task(ctx.store, ctx.user, fields), clear="quick", ok="Tarea creada")
            if saved:
                st.rerun()
    st.caption("Con hora se agenda como reunión; sin hora queda como tarea.")


def _todo(ctx):
    _quick_add(ctx)
    today_, user = today(), ctx.user
    rows = item_rows(ctx.data, today_)
    leader = auth.is_leader(user)
    with st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", key="todo-filters"):
        scope = st.segmented_control("Ver", ["Todo el equipo", "Lo mío"], default="Todo el equipo", key="ag_scope", label_visibility="collapsed") if leader else "Lo mío"
        needle = st.text_input("Buscar", placeholder="Buscar…", key="ag_search", label_visibility="collapsed", width=260).strip().lower()
        finished = st.toggle("Ver terminadas", key="ag_done")
    if leader and scope == "Lo mío":
        rows = [r for r in rows if r["resp_id"] == user["id"]]
    if needle:
        rows = [r for r in rows if needle in f"{r['titulo']} {r['detalle']} {r['resp']}".lower()]
    pending = [r for r in rows if not r["hecho"]]
    columns, shared = _columns(ctx), {"can_edit": lambda r: editable_keys(r, user), "title_key": "titulo", "head": False}
    if not pending:
        theme.empty_state("Nada pendiente", "Agrega la siguiente actividad en la línea de arriba.", "task_alt")
    changes = {}
    for label, tone in GROUPS:
        group = [r for r in pending if group_of(r, today_) == label]
        if group:
            theme.group_title(label, len(group), tone)
            changes |= tables.data_list(group, columns, f"todo-{GROUPS.index((label, tone))}", **shared, check=lambda r: (
                "Marcar como hecha" if r["clase"] == TASK else "Marcar como realizada") if editable_keys(r, user) else None)
    if finished:
        done = sorted((r for r in rows if r["hecho"]), key=lambda r: r["dia"] or date.min, reverse=True)
        theme.group_title("Terminadas", len(done), "success")
        changes |= tables.data_list([r | {"etiqueta": r["estado"]} for r in done], [c | ({"tones": theme.STATE_TONES | tables.EVENT_TONES} if c["key"] == "etiqueta" else {}) for c in columns],
                                    "todo-done", **shared, empty=("Aún no hay actividades terminadas", ""), icon="task_alt")
    _apply(ctx, rows, changes)


# --- Tablero -----------------------------------------------------------------------------------------------------------------

NEXT_STATE = {"Pendiente": "En progreso", "En progreso": "En revisión", "En revisión": "Completada"}
NEXT_LABEL = {"En progreso": "Empezar", "En revisión": "A revisión", "Completada": "Completar"}
BOARD_LIMIT = 12


def _board(ctx):
    rows = [r for r in item_rows(ctx.data, today()) if r["clase"] == TASK]
    changes = tables.take_pending("kb")
    columns = [c for c in _columns(ctx) if c.get("edit") and c["edit"] != "delete"]
    for column, state in zip(st.columns(len(TASK_STATES), gap="small"), TASK_STATES):
        inside = [r for r in rows if r["estado"] == state]
        if state == "Completada":
            inside.reverse()
        with column:
            theme.kanban_header(state, len(inside))
            for row in inside[:BOARD_LIMIT]:
                _task_card(ctx, row, state, columns, changes)
            if len(inside) > BOARD_LIMIT:
                st.caption(f"{len(inside) - BOARD_LIMIT} más en «Por hacer».")
    _apply(ctx, rows, changes)


def _task_card(ctx, row, state, columns, changes):
    keys = editable_keys(row, ctx.user)
    with st.container(border=True):
        theme.task_card_head(row["titulo"], row["prioridad"], f"{row['resp']} · {row['cuando']}")
        if row["late"]:
            st.markdown('<p class="kb-meta late">Atrasada</p>', unsafe_allow_html=True)
        if row["detalle"]:
            st.caption(row["detalle"])
        if not keys:
            return
        with st.container(horizontal=True, key=f"kbact-{row['id']}"):
            following = NEXT_STATE.get(state)
            if following and st.button(NEXT_LABEL[following], key=f"kb-next-{row['id']}", icon=":material/arrow_forward:"):
                changes[row["id"]] = {"estado_t": following}
            if st.button("", icon=":material/edit:", key=f"kb-edit-{row['id']}", help="Editar", type="tertiary"):
                tables.edit_dialog("kb", row["id"], row, [c for c in columns if c["key"] in keys], "_del" in keys, row["titulo"])


# --- Metas -------------------------------------------------------------------------------------------------------------------

def _goals(ctx):
    company_goal_view(ctx)
    theme.section("Metas del mes", "«Cierres» y «Ventas (COP)» se calculan solas")
    _monthly_goals(ctx)
    theme.section("Mis objetivos personales", "texto libre, solo tú y la dirección")
    _personal_goals(ctx)


def _monthly_goals(ctx):
    goals = ctx.live.get("metas", [])
    if not goals:
        st.caption("Aún no hay metas definidas para este mes (la dirección las define en Ajustes → Metas del equipo).")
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


# --- Calendario ---------------------------------------------------------------------------------------------------------------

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


def _calendar(ctx):
    st.session_state.setdefault("cal_cursor", today())
    st.session_state.setdefault("cal_goto", st.session_state["cal_cursor"])
    st.session_state.setdefault("cal_mode", "Mes")
    _calendar_panel(ctx)
    with st.expander("Privacidad y otros calendarios"):
        st.caption(CALENDAR_NOTICE)
        events = ctx.data["6_Calendario_Eventos"]
        coming = events[events["estado"].map(text) == "Programada"]
        if len(coming):
            names = {text(r["evento_id"]): f"{text(r['titulo'])} · {text(r['fecha_inicio_iso'])[:16].replace('T', ' ')}" for _, r in coming.iterrows()}
            picked = st.selectbox("Llevar una reunión a otro calendario", list(names), format_func=names.get)
            st.download_button("Descargar .ics", ics_for(coming[coming["evento_id"].map(text) == picked].iloc[0]), file_name=f"{picked}.ics", mime="text/calendar")


def _calendar_panel(ctx):
    cursor, mode = st.session_state["cal_cursor"], st.session_state["cal_mode"]
    nav = st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", key="cal-nav")
    nav.button("", icon=":material/chevron_left:", key="cal_prev", on_click=_cal_move, args=(-1,), help="Anterior", type="tertiary")
    title = agenda.month_title(cursor.year, cursor.month) if mode == "Mes" else (
        f"Semana del {agenda.week_days(cursor)[0].day} de {agenda.MONTHS_ES[agenda.week_days(cursor)[0].month - 1]}" if mode == "Semana" else "Próximos 30 días")
    nav.markdown(f'<div class="sv-cal-title">{escape(title)}</div>', unsafe_allow_html=True, width=230)
    nav.button("", icon=":material/chevron_right:", key="cal_next", on_click=_cal_move, args=(1,), help="Siguiente", type="tertiary")
    tools = st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", key="cal-tools")
    tools.radio("Vista", CAL_MODES, horizontal=True, key="cal_mode", label_visibility="collapsed", width="content")
    tools.button("Hoy", key="cal_today", on_click=_cal_today)
    filters = tools.popover("Filtros", icon=":material/filter_list:")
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
