"""Shell de la aplicación: navegación por rol, tareas, calendario, documentos y datos propios.

Las secciones grandes viven en ``views_home`` (inicio y buscador), ``views_sales`` (ventas) y
``views_master`` (perfil maestro: auditoría, equipo, liquidación, administración).
"""
import re
from datetime import datetime, time, timedelta
from io import BytesIO
from math import ceil

import pandas as pd
import streamlit as st

from sava_app import auth, personal, rules, theme
from sava_app.crypto import PERSONAL_FIELDS, CryptoError
from sava_app.data import COT, append_unique, cot_now, replace_values, write_audit, write_change
from sava_app.github_store import StoreError, git_blob_sha
from sava_app.google_workspace import GoogleWorkspace
from sava_app.schema import (
    CLIENT_EVENT_TYPES, EVENT_MODALITIES, INSTITUTIONAL_DOC_TYPES, EVENT_STATES, EVENT_TYPES, PRIORITIES, TASK_STATES, text, to_number, truthy,
)
from sava_app.ui import (
    Context, active_users, attempt, authorize_fresh, cop, form_key, pending_id, person_name, sale_label, show_table, today,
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

def tasks_view(ctx):
    data, user = ctx.data, ctx.user
    tasks, users, sales = data["3_Tareas"], data["1_Usuarios"], data["2_Clientes_Ventas"]
    if auth.is_leader(user):
        view = st.radio("Tablero", ["General", "Mi tablero"], horizontal=True)
        if view == "Mi tablero":
            tasks = tasks[tasks["asignado_a_id"].map(text) == user["id"]]
    tab_board, tab_new, tab_goals = st.tabs(["Tablero Kanban", "Nueva tarea", "Metas"])
    with tab_board:
        for column, state in zip(st.columns(len(TASK_STATES)), TASK_STATES):
            with column:
                in_state = tasks[tasks["estado"].map(text) == state]
                theme.kanban_header(state, len(in_state))
                for _, task in in_state.iterrows():
                    _task_card(ctx, task, state, users, sales)
    with tab_new:
        _create_task_form(ctx)
    with tab_goals:
        theme.section("Metas del mes", "se calculan solas las de cierres y ventas")
        _monthly_goals(ctx)
        theme.section("Mis objetivos personales", "texto libre, solo tú y la dirección")
        _personal_goals(ctx)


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
                ), ok="Tarea actualizada ✅" if next_state == "Completada" else None):
                    st.rerun()


def _create_task_form(ctx):
    data, user = ctx.data, ctx.user
    users, sales = data["1_Usuarios"], data["2_Clientes_Ventas"]
    candidates = active_users(users)
    if not auth.is_leader(user):
        candidates = candidates[candidates["user_id"].map(text) == user["id"]]
    options = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in candidates.iterrows()}
    if not options:
        st.warning("No hay personas activas disponibles para asignar tareas.")
        return
    sale_options = [""] + [text(v) for v in sales["venta_id"]]
    default = list(options).index(user["id"]) if user["id"] in options else 0
    with st.form(form_key("task")):
        title = st.text_input("Título")
        description = st.text_area("Descripción")
        assignee = st.selectbox("Responsable", list(options), index=default, format_func=options.get)
        sale_id = st.selectbox("Venta relacionada (opcional)", sale_options, format_func=lambda v: sale_label(sales, v))
        priority = st.selectbox("Prioridad", PRIORITIES, index=1)
        due = st.date_input("Fecha límite", value=None)
        estimated = st.number_input("Horas estimadas", min_value=0.0, max_value=500.0, step=0.5)
        if st.form_submit_button("Crear tarea"):
            if not title.strip():
                st.error("Escribe un título para la tarea.")
                return
            task_id = pending_id("task", "TASK")
            row = {
                "tarea_id": task_id, "titulo": title.strip()[:200], "descripcion": description.strip()[:2000],
                "estado": "Pendiente", "prioridad": priority, "asignado_a_id": assignee, "creado_por_id": user["id"],
                "venta_id": sale_id, "fecha_asignacion": today().isoformat(), "fecha_limite": due.isoformat() if due else "",
                "fecha_completada": "", "horas_estimadas": estimated, "horas_reales": "", "es_hora_extra": False, "comentarios": "",
            }
            if attempt(ctx, lambda: write_change(
                ctx.store, user, "3_Tareas", lambda frame: append_unique(frame, "tarea_id", row), "crear tarea", task_id, "Tarea creada",
                check=lambda sheets, fresh: auth.check_create_task(sheets, fresh, assignee, sale_id),
            ), clear="task", ok="Tarea creada"):
                st.rerun()


def _monthly_goals(ctx):
    live = ctx.live
    goals = live.get("metas", [])
    if not goals:
        st.caption("Aún no hay metas definidas para este mes (las define una persona líder en Administración → Metas del equipo).")
        return
    for goal in goals:
        label = f"{goal['Persona']} · {goal['Indicador']}" if auth.is_leader(ctx.user) else goal["Indicador"]
        st.progress(min(goal["Avance %"] / 100, 1.0), text=f"{label}: {goal['Logrado']:.0f} / {goal['Objetivo']:.0f}")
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
            st.caption("«Cierres» y «Ventas (COP)» se calculan solos desde tus ventas y los pagos registrados.")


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


def _event_row(event, data):
    return {
        "Inicio": text(event["fecha_inicio_iso"]), "Fin": text(event["fecha_fin_iso"]), "Reunión": text(event["titulo"]),
        "Tipo": text(event["tipo_evento"]), "Modalidad": text(event["modalidad"]), "Lugar o enlace": text(event["ubicacion_o_link"]),
        "Responsable": person_name(data["1_Usuarios"], event["responsable_id"]),
        "Venta": sale_label(data["2_Clientes_Ventas"], event["venta_id"]), "Estado": text(event["estado"]),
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


def calendar_view(ctx):
    data, user = ctx.data, ctx.user
    st.info(CALENDAR_NOTICE)
    events = data["6_Calendario_Eventos"]
    tab_agenda, tab_new, tab_follow = st.tabs(["Agenda", "Agendar reunión", "Seguimiento"])
    tab_agenda.__enter__()
    if events.empty:
        st.caption("Aún no hay reuniones visibles para ti.")
    else:
        ordered = events.assign(_s=events["fecha_inicio_iso"].map(text)).sort_values("_s")
        st.dataframe(pd.DataFrame([_event_row(r, data) for _, r in ordered.iterrows()], columns=_EVENT_COLUMNS), hide_index=True)
        picked = st.selectbox("Descargar .ics de", [text(v) for v in ordered["evento_id"]],
                              format_func=lambda v: text(ordered[ordered["evento_id"].map(text) == v].iloc[0]["titulo"]))
        st.download_button("Descargar .ics", ics_for(ordered[ordered["evento_id"].map(text) == picked].iloc[0]),
                           file_name=f"{picked}.ics", mime="text/calendar")
    due_tasks = data["3_Tareas"]
    due_tasks = due_tasks[due_tasks["fecha_limite"].map(text) != ""]
    if not due_tasks.empty:
        st.subheader("Tareas con fecha límite")
        show_table(due_tasks.sort_values("fecha_limite"), ["fecha_limite", "titulo", "estado", "prioridad"])

    tab_agenda.__exit__(None, None, None)
    users, sales = data["1_Usuarios"], data["2_Clientes_Ventas"]
    with tab_new:
        candidates = active_users(users) if auth.is_leader(user) else users[users["user_id"].map(text) == user["id"]]
        owners = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in candidates.iterrows()}
        directory = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in active_users(users).iterrows()}
        sale_options = [""] + [text(v) for v in sales["venta_id"]]
        with st.form(form_key("event")):
            title = st.text_input("Título")
            kind = st.selectbox("Tipo", EVENT_TYPES)
            owner = st.selectbox("Responsable", list(owners), format_func=owners.get,
                                 index=list(owners).index(user["id"]) if user["id"] in owners else 0)
            guests = st.multiselect("Invitados del equipo", [k for k in directory if k != owner], format_func=directory.get)
            sale_id = st.selectbox("Venta (opcional)", sale_options, format_func=lambda v: sale_label(sales, v))
            day = st.date_input("Fecha", value=today())
            start_time = st.time_input("Inicio", value=time(9, 0), step=timedelta(minutes=15))
            end_time = st.time_input("Fin", value=time(10, 0), step=timedelta(minutes=15))
            modality = st.selectbox("Modalidad", EVENT_MODALITIES)
            place = st.text_input("Lugar o enlace de la reunión")
            sync = False
            if ctx.config.google:
                sync = st.checkbox("Crear también en Google Calendar (con invitación, recordatorios y Meet)")
            if kind in CLIENT_EVENT_TYPES and not sale_id:
                st.caption("Las reuniones con cliente solo las ven líderes, el responsable, los invitados y quien tenga esa venta.")
            if st.form_submit_button("Agendar"):
                start, end = datetime.combine(day, start_time), datetime.combine(day, end_time)
                if not title.strip():
                    st.error("Escribe el título de la reunión.")
                elif end <= start:
                    st.error("La hora de finalización debe ser posterior al inicio.")
                else:
                    event_id = pending_id("event", "EVT")
                    row = {
                        "evento_id": event_id, "tipo_evento": kind, "titulo": title.strip()[:200], "venta_id": sale_id,
                        "responsable_id": owner, "fecha_inicio_iso": start.isoformat(timespec="minutes"),
                        "fecha_fin_iso": end.isoformat(timespec="minutes"), "modalidad": modality,
                        "ubicacion_o_link": place.strip()[:500], "google_event_id": "", "estado": "Programada",
                        "notas_resultado": "", "participantes_ids": ",".join(guests),
                    }
                    if attempt(ctx, lambda: write_change(
                        ctx.store, user, "6_Calendario_Eventos", lambda f: append_unique(f, "evento_id", row), "agendar reunión",
                        event_id, f"Tipo: {kind}", check=lambda s, fresh: auth.check_event(s, fresh, owner, sale_id)), clear="event", ok="Reunión agendada"):
                        if sync:
                            _sync_google_event(ctx, row, [owner] + guests)
                        st.rerun()

    mine = events[(events["responsable_id"].map(text) == user["id"]) | (auth.is_leader(user))]
    if not mine.empty:
        with tab_follow:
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


def _sync_google_event(ctx, row, attendee_ids):
    """Crea el evento en Google Calendar; si falla, el evento local ya está guardado (se avisa)."""
    users = ctx.data["1_Usuarios"]
    emails = [text(users[users["user_id"].map(text) == uid].iloc[0]["correo"]) for uid in dict.fromkeys(attendee_ids)
              if not users[users["user_id"].map(text) == uid].empty]
    try:
        google = GoogleWorkspace.from_config(ctx.config.google)
        event_id, link, meet = google.create_event(
            row["titulo"], row["fecha_inicio_iso"] + ":00", row["fecha_fin_iso"] + ":00", [e for e in emails if e],
            row["ubicacion_o_link"], "Agendada desde el espacio de trabajo de SAVA SOFTWARE",
            meet=row["modalidad"] == "Virtual", request_id=row["evento_id"])
    except StoreError as exc:
        st.warning(f"La reunión quedó en el calendario de SAVA, pero no se creó en Google: {exc}")
        return
    attempt(ctx, lambda: write_change(
        ctx.store, ctx.user, "6_Calendario_Eventos",
        lambda f: replace_values(f, "evento_id", row["evento_id"], {"google_event_id": event_id,
                                                                   "ubicacion_o_link": row["ubicacion_o_link"] or meet}),
        "sincronizar Google Calendar", row["evento_id"], "Evento creado en Google Calendar"),
        ok="Evento creado en Google Calendar")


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
        st.dataframe(pd.DataFrame([{"Honorarios": cop(row["honorarios_cop"]), "Comisión": cop(row["comision_cop"]),
                                    "Bono de equipo": cop(row["bono_equipo_cop"]), "Horas extra": cop(row["horas_extra_cop"]),
                                    "Total estimado": cop(row["total_cop"])}]), hide_index=True)
        st.caption("Estimado con los pagos recibidos hasta hoy. Comisión y bono según la cláusula séptima de tu contrato; "
                   "se pagan en el mes en que el cliente paga y en proporción a lo recibido.")
    history = ctx.data["12_Liquidaciones"]
    if not history.empty:
        st.subheader("Meses anteriores")
        show_table(history.sort_values("periodo", ascending=False),
                   ["periodo", "honorarios_cop", "comision_cop", "bono_equipo_cop", "horas_extra_cop", "total_cop", "estado", "pagado_en"])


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
