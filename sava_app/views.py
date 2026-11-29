"""Shell de la aplicación: navegación por rol, tareas, calendario, documentos y datos propios.

Las secciones grandes viven en ``views_home`` (inicio y buscador), ``views_sales`` (ventas) y
``views_master`` (perfil maestro: auditoría, equipo, liquidación, administración).
"""
import re
from datetime import datetime, timedelta
from html import escape
from io import BytesIO
from math import ceil

import pandas as pd
import streamlit as st

from sava_app import actions, agenda, auth, dialogs, personal, rules, tables, theme
from sava_app.crypto import PERSONAL_FIELDS, CryptoError
from sava_app.data import COT, append_unique, cot_now, replace_values, write_audit, write_change
from sava_app.github_store import StoreError, git_blob_sha
from sava_app.google_workspace import GoogleWorkspace
from sava_app.schema import (
    INSTITUTIONAL_DOC_TYPES, EVENT_STATES, PRIORITIES, TASK_STATES, text, to_number, truthy,
)
from sava_app.ui import (
    Context, attempt, authorize_fresh, cop, form_key, kpi_row, pending_id, person_name, sale_label, today,
)
from sava_app.views_home import command_center, my_day, render_search
from sava_app.views_master import admin_view, audit_view, payroll_view, team_view
from sava_app.views_sales import sales_view

__all__ = ["Context", "render_app", "events_frame"]

SECTIONS_EMPLOYEE = ["Mi día", "Tareas y metas", "Ventas y clientes", "Calendario", "Documentos y Google", "Mi liquidación", "Mis datos"]
SECTIONS_LEADER = ["Centro de mando", "Tareas y metas", "Ventas y clientes", "Calendario", "Documentos y Google",
                   "Liquidación", "Equipo", "Auditoría", "Administración"]
DOCUMENT_TYPES = ("Contrato", "Propuesta", "Cotización", "Autorización de datos", "Otro")
INSTITUTIONAL_LABEL = "— Sin venta (documento de la empresa) —"
UPLOAD_EXTENSIONS = ("docx", "pdf", "txt", "md", "xlsx", "png", "jpg")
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
    "Tareas y metas": ("task_alt", "✅", "Trabajo", "Tablero Kanban, horas y metas del mes"),
    "Ventas y clientes": ("storefront", "🤝", "Comercial", "Embudo, prospectos, pagos y propuestas"),
    "Calendario": ("calendar_month", "📅", "Agenda", "Reuniones del equipo y de clientes"),
    "Documentos y Google": ("folder_open", "📁", "Archivos", "Documentos de venta y Google Workspace"),
    "Liquidación": ("payments", "💰", "Finanzas", "Honorarios, comisiones, reparto y cierre mensual"),
    "Mi liquidación": ("payments", "💰", "Finanzas", "Tu pago del mes, claro y detallado"),
    "Equipo": ("groups", "👥", "Personas", "Altas, bajas y datos confidenciales cifrados"),
    "Auditoría": ("fact_check", "🛡️", "Seguridad", "Quién hizo qué, con cadena de verificación"),
    "Administración": ("tune", "⚙️", "Sistema", "Parámetros, metas, diagnóstico y respaldo"),
    "Mis datos": ("badge", "🔐", "Mi perfil", "Tus datos confidenciales, cifrados"),
}


def _nav_label(section):
    return f":material/{NAV[section][0]}:  {section}"


def render_app(ctx, refresh):
    theme.inject()
    user = ctx.user
    sections = SECTIONS_LEADER if auth.is_leader(user) else SECTIONS_EMPLOYEE
    with st.sidebar:
        theme.sidebar_brand(user["nombre"], "Perfil maestro · Líder" if auth.is_leader(user) else f"Equipo · {user.get('area') or 'Colaborador'}")
        query = st.text_input("Buscar", placeholder="Buscar en todo…", label_visibility="collapsed")
        section = st.radio("Navegación", sections, label_visibility="collapsed", format_func=_nav_label)
        st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)
        if st.button("↻  Actualizar datos"):
            refresh()
            st.rerun()
        if st.button("Cerrar sesión"):
            st.logout()
    icon, emoji, kicker, subtitle = NAV[section]
    if section not in ("Centro de mando", "Mi día"):
        theme.page_header(emoji, kicker, section, subtitle)
    if query.strip():
        render_search(ctx, query)
    {
        "Centro de mando": command_center, "Mi día": my_day, "Tareas y metas": tasks_view,
        "Ventas y clientes": sales_view, "Calendario": calendar_view, "Documentos y Google": documents_view,
        "Liquidación": payroll_view, "Mi liquidación": my_payroll_view, "Equipo": team_view,
        "Auditoría": audit_view, "Administración": admin_view, "Mis datos": my_data_view,
    }[section](ctx)
    theme.footer()


# --- Tareas, Kanban y metas ---------------------------------------------------------------------

TASK_INLINE = {"Estado": "estado", "Prioridad": "prioridad", "Vence": "fecha_limite", "Horas reales": "horas_reales"}


def tasks_view(ctx):
    data, user = ctx.data, ctx.user
    tasks, users, sales = data["3_Tareas"], data["1_Usuarios"], data["2_Clientes_Ventas"]
    bar = st.columns([1.3, 3])
    if bar[0].button("➕ Nueva tarea", type="primary", key="tk_new"):
        dialogs.task_dialog(ctx)
    if auth.is_leader(user):
        scope = bar[1].radio("Ver", ["Todas", "Mis tareas"], horizontal=True, key="tk_scope", label_visibility="collapsed")
        if scope == "Mis tareas":
            tasks = tasks[tasks["asignado_a_id"].map(text) == user["id"]]
    tab_list, tab_board, tab_goals = st.tabs(["Lista", "Tablero Kanban", "Metas"])
    with tab_list:
        _task_list(ctx, tasks, users)
    with tab_board:
        for column, state in zip(st.columns(len(TASK_STATES)), TASK_STATES):
            with column:
                in_state = tasks[tasks["estado"].map(text) == state]
                theme.kanban_header(state, len(in_state))
                for _, task in in_state.iterrows():
                    _task_card(ctx, task, state, users, sales)
    with tab_goals:
        theme.section("Metas del mes", "«Cierres» y «Ventas (COP)» se calculan solas")
        _monthly_goals(ctx)
        theme.section("Mis objetivos personales", "texto libre, solo tú y la dirección")
        _personal_goals(ctx)


def _task_list(ctx, tasks, users):
    """Tabla editable: cambia etapa, prioridad, fecha y horas sin abrir formularios; se guarda todo junto."""
    if tasks.empty:
        st.info("No hay tareas todavía. Crea la primera con «➕ Nueva tarea».")
        return
    states = tables.pill_filter("Etapa", [tables.with_emoji(s, tables.TASK_EMOJI) for s in TASK_STATES], key="tk_filter")
    view = tasks
    if states:
        wanted = {tables.strip_emoji(s, tables.TASK_EMOJI) for s in states}
        view = tasks[tasks["estado"].map(text).isin(wanted)]
    view = view.assign(_due=view["fecha_limite"].map(text)).sort_values(["_due"], ascending=True)
    if not tables.edit_toggle("tk_edit"):
        today_ = today().isoformat()
        rows = [{"titulo": text(r["titulo"]), "resp": person_name(users, r["asignado_a_id"]), "estado": text(r["estado"]), "prioridad": text(r["prioridad"]),
                 "vence": text(r["fecha_limite"]), "horas": to_number(r["horas_reales"]), "avance": rules.task_progress(text(r["estado"])),
                 "late": bool(text(r["fecha_limite"])) and text(r["fecha_limite"])[:10] < today_ and text(r["estado"]) != "Completada"}
                for _, r in view.iterrows()]
        for row in rows:
            row["vence_txt"] = row["vence"][:10]
        tables.rich_table([
            {"key": "titulo", "label": "Tarea", "kind": "strong"}, {"key": "resp", "label": "Responsable", "kind": "person"},
            {"key": "estado", "label": "Estado", "kind": "pill", "tones": theme.STATE_TONES}, {"key": "prioridad", "label": "Prioridad", "kind": "pill", "tones": theme.PRIORITY_TONES},
            {"key": "vence_txt", "label": "Vence", "kind": "date"}, {"key": "horas", "label": "Horas", "kind": "number"},
            {"key": "avance", "label": "Avance", "kind": "progress"}], rows, empty=("No hay tareas con ese filtro", "Quita el filtro o crea una tarea nueva."), icon="✅")
        overdue = sum(1 for r in rows if r["late"])
        st.caption(f"{len(rows)} tarea(s)" + (f" · {overdue} vencida(s)" if overdue else "") + ". Activa «Editar en tabla» para cambiar estado, prioridad, fecha u horas.")
        return
    frame = pd.DataFrame({
        "tarea_id": view["tarea_id"].map(text), "Tarea": view["titulo"].map(text),
        "Responsable": view["asignado_a_id"].map(lambda v: person_name(users, v)),
        "Estado": view["estado"].map(lambda v: tables.with_emoji(v, tables.TASK_EMOJI)),
        "Prioridad": view["prioridad"].map(lambda v: tables.with_emoji(v, tables.PRIORITY_EMOJI)),
        "Vence": view["fecha_limite"].map(tables.to_date), "Horas reales": view["horas_reales"].map(lambda v: tables.number_or_none(v) or 0.0),
        "Avance": view["estado"].map(lambda v: rules.task_progress(text(v))),
    })
    config = {
        "tarea_id": None, "Estado": tables.select_column("Estado", [tables.with_emoji(s, tables.TASK_EMOJI) for s in TASK_STATES]),
        "Prioridad": tables.select_column("Prioridad", [tables.with_emoji(p, tables.PRIORITY_EMOJI) for p in PRIORITIES]),
        "Vence": tables.date_column("Vence", editable=True), "Avance": tables.progress_column("Avance"),
        "Horas reales": st.column_config.NumberColumn("Horas reales", min_value=0.0, max_value=500.0, step=0.5),
    }
    changes = tables.editable_table(frame, "tarea_id", list(TASK_INLINE), config, "tk_editor")
    if tables.save_bar(changes):
        mapped = {}
        for row_id, cols in changes.items():
            clean = {}
            for column, value in cols.items():
                field = TASK_INLINE[column]
                clean[field] = (tables.strip_emoji(value, tables.TASK_EMOJI if field == "estado" else tables.PRIORITY_EMOJI)
                                if field in ("estado", "prioridad") else value)
            mapped[row_id] = clean
        if attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "3_Tareas", "tarea_id", mapped,
                lambda sheets, fresh, rid, cols: auth.check_edit_task(sheets, fresh, rid, cols), "edición en línea de tareas",
                normalize=actions.task_columns), ok="Tareas actualizadas"):
            st.rerun()


def _task_card(ctx, task, state, users, sales):
    task_id = text(task["tarea_id"])
    with st.container(border=True):
        theme.task_card_head(text(task["titulo"]), text(task["prioridad"]),
                             f"{person_name(users, task['asignado_a_id'])} · avance {rules.task_progress(state)}%")
        if text(task["descripcion"]):
            st.caption(text(task["descripcion"])[:180])
        if text(task["venta_id"]):
            st.caption(f"Venta: {sale_label(sales, task['venta_id'])}")
        if text(task["fecha_limite"]):
            st.caption(f"Vence: {text(task['fecha_limite'])[:10]}")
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
                ), ok="Tarea completada ✅" if next_state == "Completada" else "Tarea actualizada"):
                    if next_state == "Completada":
                        st.balloons()
                    st.rerun()


def _monthly_goals(ctx):
    goals = ctx.live.get("metas", [])
    if not goals:
        st.caption("Aún no hay metas definidas para este mes (las define una persona líder en Administración → Metas del equipo).")
        return
    tables.goal_table(goals, with_person=auth.is_leader(ctx.user))
    manual = [g for g in goals if not g["automatico"] and (auth.is_leader(ctx.user) or g["user_id"] == ctx.user["id"])]
    if manual:
        with st.expander("Reportar mi avance semanal"):
            labels = {g["meta_id"]: f"{g['Persona']} · {g['Indicador']}" for g in manual}
            with st.form("report-goal"):
                meta_id = st.selectbox("Meta", list(labels), format_func=labels.get)
                done = st.number_input("Total logrado en el mes", min_value=0.0, step=1.0)
                if st.form_submit_button("Guardar avance"):
                    owner = next(g["user_id"] for g in manual if g["meta_id"] == meta_id)
                    changes = {"logrado": done, "actualizado_en": today().isoformat()}
                    if attempt(ctx, lambda: write_change(
                        ctx.store, ctx.user, "9_Metas", lambda f: replace_values(f, "meta_id", meta_id, changes),
                        "reportar avance", meta_id, f"logrado={done:.0f}",
                        check=lambda sheets, fresh: auth.check_meta_write(sheets, fresh, owner, changes)), ok="Avance guardado"):
                        st.rerun()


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
    tab_cal, tab_list, tab_follow = st.tabs(["Calendario", "Lista de reuniones", "Seguimiento"])
    with tab_cal:
        _calendar_panel(ctx)
    with tab_list:
        _meeting_list(ctx)
    with tab_follow:
        _meeting_follow_up(ctx)
    with st.expander("¿Cómo funciona el calendario?"):
        st.caption(CALENDAR_NOTICE)


def _calendar_panel(ctx):
    cursor, mode = st.session_state["cal_cursor"], st.session_state["cal_mode"]
    top = st.columns([0.55, 0.9, 0.55, 3, 2])
    top[0].button("◀", key="cal_prev", on_click=_cal_move, args=(-1,), help="Anterior")
    top[1].button("Hoy", key="cal_today", on_click=_cal_today)
    top[2].button("▶", key="cal_next", on_click=_cal_move, args=(1,), help="Siguiente")
    title = agenda.month_title(cursor.year, cursor.month) if mode == "Mes" else (
        f"Semana del {agenda.week_days(cursor)[0].day} de {agenda.MONTHS_ES[agenda.week_days(cursor)[0].month - 1]}" if mode == "Semana" else "Próximos 30 días")
    top[3].markdown(f'<div class="sv-cal-title">{escape(title)}</div>', unsafe_allow_html=True)
    if top[4].button("➕ Agendar reunión", type="primary", key="ev_new"):
        dialogs.event_dialog(ctx, day=cursor)
    options = st.columns([3, 4.5, 2])
    options[0].radio("Vista", CAL_MODES, horizontal=True, key="cal_mode", label_visibility="collapsed")
    with options[1]:
        shown = tables.pill_filter("Mostrar", list(agenda.KIND_LABELS.values()), key="cal_kinds", default=list(agenda.KIND_LABELS.values()))
    options[2].date_input("Ir a una fecha", key="cal_goto", on_change=_cal_goto, label_visibility="collapsed", format="DD/MM/YYYY")
    cursor, mode = st.session_state["cal_cursor"], st.session_state["cal_mode"]
    wanted = {k for k, label in agenda.KIND_LABELS.items() if not shown or label in shown}
    start, end = agenda.view_range(cursor, mode)
    items = agenda.collect_items(ctx.data, start, end, wanted, today())
    by_day = agenda.group_by_day(items)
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
    theme.section(agenda.long_date(cursor), f"{len(by_day.get(cursor, []))} elemento(s)")
    st.markdown(agenda.agenda_html(by_day.get(cursor, []), today(), "Día libre: no hay nada programado."), unsafe_allow_html=True)


def _meeting_list(ctx):
    data = ctx.data
    events = data["6_Calendario_Eventos"]
    if events.empty:
        theme.empty_state("Aún no hay reuniones visibles para ti", "Agenda la primera con «➕ Agendar reunión».", "🗓️")
        return
    ordered = events.assign(_s=events["fecha_inicio_iso"].map(text)).sort_values("_s")
    rows = [{"inicio": text(r["fecha_inicio_iso"])[:10], "hora": text(r["fecha_inicio_iso"])[11:16], "titulo": text(r["titulo"]), "tipo": text(r["tipo_evento"]),
             "modalidad": text(r["modalidad"]), "lugar": text(r["ubicacion_o_link"]), "resp": person_name(data["1_Usuarios"], r["responsable_id"]),
             "venta": sale_label(data["2_Clientes_Ventas"], r["venta_id"]) if text(r["venta_id"]) else "", "estado": text(r["estado"])}
            for _, r in ordered.iterrows()]
    tables.rich_table([
        {"key": "inicio", "label": "Fecha", "kind": "date"}, {"key": "hora", "label": "Hora", "kind": "muted"}, {"key": "titulo", "label": "Reunión", "kind": "strong"},
        {"key": "tipo", "label": "Tipo", "kind": "pill", "tones": agenda.EVENT_TONES}, {"key": "modalidad", "label": "Modalidad", "kind": "muted"},
        {"key": "lugar", "label": "Lugar o enlace", "kind": "muted"}, {"key": "resp", "label": "Responsable", "kind": "person"},
        {"key": "venta", "label": "Venta", "kind": "text"}, {"key": "estado", "label": "Estado", "kind": "pill", "tones": tables.EVENT_TONES}], rows)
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


# --- Documentos y Google ----------------------------------------------------------------------

def documents_view(ctx):
    tab_docs, tab_google = st.tabs(["Documentos de venta", "Google Workspace"])
    with tab_docs:
        _documents(ctx)
    with tab_google:
        _google_section(ctx)


def _safe_filename(name):
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "documento"
    return stem[-80:]


def _documents(ctx):
    data, user = ctx.data, ctx.user
    sales, docs = data["2_Clientes_Ventas"], data["4_Documentos_Venta"]
    st.caption("Los archivos se guardan en el repositorio PRIVADO de datos (carpeta documentos/); los metadatos, en 4_Documentos_Venta. "
               "Límite de 5 MB por archivo. No subas contratos de terceros que no necesites.")
    sale_ids = [text(value) for value in sales["venta_id"]]
    options = ([""] if auth.is_leader(user) else []) + sale_ids
    if options:
        with st.form(form_key("doc")):
            sale_id = st.selectbox("Venta", options, format_func=lambda v: sale_label(sales, v) if v else INSTITUTIONAL_LABEL)
            types = (DOCUMENT_TYPES + INSTITUTIONAL_DOC_TYPES) if auth.is_leader(user) else DOCUMENT_TYPES
            doc_type = st.selectbox("Tipo de documento", types,
                                    help="«Institucional (equipo)» lo ve todo el equipo; «Institucional (dirección)» solo la dirección.")
            upload = st.file_uploader("Archivo", type=list(UPLOAD_EXTENSIONS))
            notes = st.text_input("Notas")
            if st.form_submit_button("Subir al repositorio privado"):
                if upload is None:
                    st.error("Selecciona un archivo.")
                elif not sale_id and doc_type not in INSTITUTIONAL_DOC_TYPES:
                    st.error("Un documento sin venta debe ser de tipo institucional.")
                else:
                    _store_new_document(ctx, sale_id, doc_type, upload.name, upload.getvalue(), notes)
    if docs.empty:
        st.caption("No hay documentos visibles para ti.")
        return
    labels = {text(r["doc_id"]): f"{text(r['nombre_archivo'])} · {text(r['tipo_documento'])}" for _, r in docs.iterrows()}
    doc_id = st.selectbox("Documento", list(labels), format_func=labels.get)
    document = docs[docs["doc_id"].map(text) == doc_id].iloc[0]
    try:
        auth.check_document_access(document, user)
    except auth.AccessError as exc:
        st.error(str(exc))
        return
    path, filename = text(document["ruta_repo_privado"]), text(document["nombre_archivo"])
    if st.button("Cargar documento", key=f"load-doc-{doc_id}"):
        try:
            st.session_state[f"_doc_{doc_id}"] = ctx.store.get_document(path)
        except StoreError as exc:
            st.error(str(exc))
    content = st.session_state.get(f"_doc_{doc_id}")
    if content is None:
        return
    st.download_button("Descargar archivo original", content, file_name=filename, key=f"dl-{doc_id}")
    lowered = filename.lower()
    if lowered.endswith(EDITABLE_EXTENSIONS):
        edited = st.text_area("Contenido editable", value=content.decode("utf-8", errors="replace"), height=300, key=f"edit-{doc_id}")
        if st.button("Guardar nueva versión", key=f"save-{doc_id}"):
            _update_text_document(ctx, doc_id, path, edited)
        _word_export(filename, edited)
    elif lowered.endswith(".docx"):
        _docx_preview(content)


def _store_new_document(ctx, sale_id, doc_type, original_name, content, notes):
    user = ctx.user
    doc_id = pending_id("doc", "DOC")
    path = f"documentos/{sale_id or 'institucional'}/{doc_id}__{_safe_filename(original_name)}"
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


def _update_text_document(ctx, doc_id, path, text_value):
    content = text_value.encode("utf-8")

    def check(sheets, fresh):
        auth.check_document_row(sheets, fresh, doc_id)

    try:
        authorize_fresh(ctx, check)
        ctx.store.put_document(path, content, "Actualizar documento de venta", overwrite=True)
    except (StoreError, auth.AccessError) as exc:
        st.error(f"No se pudo guardar el documento: {exc}")
        return
    if attempt(ctx, lambda: write_change(
        ctx.store, ctx.user, "4_Documentos_Venta",
        lambda frame: replace_values(frame, "doc_id", doc_id, {"tamano_kb": max(1, ceil(len(content) / 1024))}),
        "editar documento", doc_id, f"sha {git_blob_sha(content)[:8]}", check=check), ok="Nueva versión guardada"):
        st.session_state[f"_doc_{doc_id}"] = content


def _word_export(filename, body):
    try:
        from docx import Document
        output = BytesIO()
        document = Document()
        for paragraph in body.splitlines():
            document.add_paragraph(paragraph)
        document.save(output)
    except ImportError:
        st.warning("Falta python-docx para exportar a Word.")
        return
    st.download_button("Exportar texto a Word (.docx)", output.getvalue(), file_name=f"{filename}.docx",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    st.caption("Word: exportación/lectura básica de PÁRRAFOS. No se garantizan tablas, imágenes, estilos ni fidelidad de Microsoft Word.")


def _docx_preview(content):
    try:
        from docx import Document
        paragraphs = [paragraph.text for paragraph in Document(BytesIO(content)).paragraphs]
    except Exception as exc:
        st.error(f"No se pudo leer el documento Word ({type(exc).__name__}).")
        return
    st.text_area("Vista previa de párrafos (solo lectura)", value="\n".join(paragraphs), height=240)
    st.caption("La vista previa solo muestra el texto de los párrafos; descarga el original para ver tablas, imágenes y estilos. "
               "Edita el .docx en Word o Google Docs: la app no lo reescribe.")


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
