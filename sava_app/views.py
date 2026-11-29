import json
from datetime import date, datetime, time, timedelta

import pandas as pd
import streamlit as st

from sava_app.auth import can_edit_task, can_view_event, filter_user_tasks
from sava_app.branding import BRAND_NAME, load_logo
from sava_app.data import append_row, new_id, parse_goals, utc_now, write_audit, write_change
from sava_app.github_store import StoreError
from sava_app.google_workspace import GoogleWorkspace, StreamlitSecretNotFoundError
from sava_app.rules import PRIORITIES, TASK_STATES, personal_progress, summarize


def render_app(streamlit, store, workbook, user):
    st.markdown(
        """
        <style>
        .block-container { max-width: 1440px; padding-top: 1.5rem; }
        [data-testid="stMetric"] { border: 1px solid #e6e9ef; padding: 1rem; border-radius: 12px; }
        [data-testid="stSidebar"] { border-right: 1px solid #e6e9ef; }
        [data-testid="stImage"] { display: inline-block; padding: .5rem; background: #fff; border-radius: 12px; }
        @media (max-width: 700px) { .block-container { padding: 1rem .7rem; } }
        </style>
        """,
        unsafe_allow_html=True,
    )
    with st.sidebar:
        st.image(load_logo(), width=210)
        st.title(BRAND_NAME)
        st.caption("Espacio interno de trabajo")
        st.write(f"**{user['nombre']}**")
        st.caption("Líder" if user["rol"] == "lider" else "Empleado")
        section = st.radio(
            "Navegación",
            ["Resumen", "Tareas y metas", "Calendario y reuniones", "Clientes y documentos"],
            label_visibility="collapsed",
        )
        if st.button("Cerrar sesión"):
            st.logout()
    st.title(section)
    if section == "Resumen":
        _dashboard(workbook, store, user)
    elif section == "Tareas y metas":
        _tasks(workbook, store, user)
    elif section == "Calendario y reuniones":
        _calendar(workbook, store, user)
    else:
        _clients_and_documents(workbook, store, user)


def _dashboard(workbook, store, user):
    tasks = filter_user_tasks(workbook["3_Tareas"], user)
    if user["rol"] == "lider":
        tasks = workbook["3_Tareas"]
    metrics = summarize(tasks, workbook["1_Usuarios"], workbook["2_Clientes_Ventas"])
    columns = st.columns(4)
    columns[0].metric("Tareas abiertas", metrics["tareas_abiertas"])
    columns[1].metric("Tareas vencidas", metrics["tareas_vencidas"])
    columns[2].metric("Progreso promedio", f"{metrics['progreso_promedio']}%")
    columns[3].metric("Clientes activos", metrics["clientes_activos"])

    if user["rol"] == "lider":
        st.subheader("Avance del equipo")
        st.dataframe(pd.DataFrame(personal_progress(workbook["3_Tareas"], workbook["1_Usuarios"])),
                     use_container_width=True, hide_index=True)
    else:
        st.subheader("Mi trabajo")
        st.caption(f"{metrics['total_tareas']} tareas en total · {metrics['empleados_activos']} personas activas en el equipo.")
        _personal_goals(workbook, store, user)

    upcoming = _upcoming_events(
        workbook["6_Calendario_Eventos"], user, workbook["2_Clientes_Ventas"], days=14
    )
    st.subheader("Próximos eventos")
    if upcoming.empty:
        st.caption("No tienes reuniones próximas visibles.")
    else:
        st.dataframe(upcoming[["titulo", "tipo", "inicio", "fin"]], use_container_width=True, hide_index=True)


def _tasks(workbook, store, user):
    all_tasks = workbook["3_Tareas"].copy()
    if user["rol"] == "lider":
        view = st.radio("Tablero", ["General", "Mi tablero"], horizontal=True)
        tasks = all_tasks if view == "General" else filter_user_tasks(all_tasks, user)
    else:
        tasks = filter_user_tasks(all_tasks, user)
    if user["rol"] == "lider":
        st.subheader("Indicadores por persona")
        st.dataframe(pd.DataFrame(personal_progress(all_tasks, workbook["1_Usuarios"])),
                     use_container_width=True, hide_index=True)
    st.subheader("Kanban")
    columns = st.columns(4)
    for column, state in zip(columns, TASK_STATES):
        with column:
            st.markdown(f"**{state}**")
            cards = tasks[tasks["estado"].fillna("").astype(str) == state]
            for _, task in cards.iterrows():
                with st.container(border=True):
                    st.write(f"**{task['titulo']}**")
                    if str(task["descripcion"]).strip():
                        st.caption(str(task["descripcion"])[:180])
                    owner_name = _user_name(workbook["1_Usuarios"], task["asignado_a"])
                    st.caption(f"{owner_name} · {task['prioridad']} · {task['progreso']}%")
                    due = str(task["fecha_limite"] or "").strip()
                    if due:
                        st.caption(f"Vence: {due[:10]}")
                    if can_edit_task(task, user):
                        with st.form(f"status-{task['tarea_id']}"):
                            next_state = st.selectbox(
                                "Etapa", TASK_STATES, index=TASK_STATES.index(state),
                                key=f"stage-{task['tarea_id']}", label_visibility="collapsed",
                            )
                            progress = st.slider(
                                "Progreso", 0, 100, _as_int(task["progreso"]),
                                key=f"progress-{task['tarea_id']}",
                            )
                            if st.form_submit_button("Actualizar"):
                                _update_task(
                                    store, user, task["tarea_id"], estado=next_state,
                                    progreso=100 if next_state == "Completada" else progress,
                                )
                                st.rerun()

    with st.expander("Crear tarea", expanded=False):
        users = workbook["1_Usuarios"]
        active_users = users[users["activo"].map(_truthy)]
        if active_users.empty:
            st.warning("Agrega usuarios activos antes de asignar tareas.")
        else:
            if user["rol"] != "lider":
                active_users = active_users[active_users["usuario_id"].astype(str) == user["id"]]
            options = {str(row["usuario_id"]): str(row["nombre"]) for _, row in active_users.iterrows()}
            if not options:
                st.warning("Tu cuenta no está activa en la lista de asignaciones.")
                return
            default_owner = user["id"] if user["id"] in options else next(iter(options))
            with st.form("create-task", clear_on_submit=True):
                title = st.text_input("Título")
                description = st.text_area("Descripción")
                assigned = st.selectbox(
                    "Responsable", list(options), index=list(options).index(default_owner),
                    format_func=lambda value: options[value],
                )
                clients = workbook["2_Clientes_Ventas"]
                client_options = [""] + clients["cliente_id"].dropna().astype(str).tolist()
                client_id = st.selectbox("Cliente relacionado (opcional)", client_options,
                                         format_func=lambda value: "Sin cliente" if not value else _client_name(clients, value))
                priority = st.selectbox("Prioridad", PRIORITIES, index=1)
                due_date = st.date_input("Fecha límite", value=None)
                if st.form_submit_button("Crear tarea"):
                    if not title.strip():
                        st.error("Escribe un título para la tarea.")
                    else:
                        task_id = new_id("TASK")
                        row = {
                            "tarea_id": task_id, "titulo": title.strip(), "descripcion": description.strip(),
                            "asignado_a": assigned, "cliente_id": client_id, "estado": "Pendiente",
                            "prioridad": priority, "progreso": 0,
                            "fecha_limite": due_date.isoformat() if due_date else "",
                            "creado_por": user["id"], "actualizado_en": utc_now(),
                        }
                        write_change(store, user, "3_Tareas",
                                     lambda frame: append_row(frame, row), "crear", task_id, title[:120])
                        st.rerun()
    st.subheader("Mis metas")
    _personal_goals(workbook, store, user)
    if user["rol"] == "lider":
        _team_management(workbook, store, user)


def _personal_goals(workbook, store, user):
    users = workbook["1_Usuarios"]
    match = users[users["usuario_id"].astype(str) == user["id"]]
    current = parse_goals(match.iloc[0]["metas_json"]) if not match.empty else []
    with st.form("personal-goals"):
        goals = st.text_area("Metas (una por línea)", value="\n".join(current), height=110)
        if st.form_submit_button("Guardar metas"):
            goal_list = [line.strip()[:250] for line in goals.splitlines() if line.strip()]
            encoded = json.dumps(goal_list, ensure_ascii=False)
            write_change(
                store, user, "1_Usuarios",
                lambda frame: _replace_value(frame, "usuario_id", user["id"], "metas_json", encoded),
                "actualizar metas", user["id"], f"{len(goal_list)} metas",
            )
            st.rerun()
    if current:
        st.caption("Metas actuales: " + " · ".join(current))


def _calendar(workbook, store, user):
    events = _upcoming_events(
        workbook["6_Calendario_Eventos"], user, workbook["2_Clientes_Ventas"], days=3650
    )
    st.subheader("Calendario del equipo")
    if events.empty:
        st.info("Aún no hay reuniones visibles.")
    else:
        st.dataframe(
            events[["inicio", "fin", "titulo", "tipo", "cliente", "participantes", "notas"]],
            use_container_width=True, hide_index=True,
        )
    tasks = filter_user_tasks(workbook["3_Tareas"], user)
    due_tasks = tasks[tasks["fecha_limite"].fillna("").astype(str).str.strip() != ""]
    st.subheader("Tareas con fecha límite")
    if due_tasks.empty:
        st.caption("No hay tareas con fecha límite asignadas.")
    else:
        st.dataframe(due_tasks[["fecha_limite", "titulo", "estado", "prioridad"]]
                     .sort_values("fecha_limite"), use_container_width=True, hide_index=True)

    st.subheader("Agendar reunión")
    clients = workbook["2_Clientes_Ventas"]
    client_options = [""] + clients["cliente_id"].dropna().astype(str).tolist()
    with st.form("create-meeting", clear_on_submit=True):
        title = st.text_input("Título")
        meeting_type = st.selectbox("Tipo", ["Reunión privada interna", "Reunión de equipo", "Reunión con cliente"])
        client_id = st.selectbox("Cliente", client_options,
                                 format_func=lambda value: "Sin cliente" if not value else _client_name(clients, value))
        start_day = st.date_input("Fecha", value=date.today())
        start_time = st.time_input("Hora de inicio", value=time(9, 0), step=timedelta(minutes=15))
        end_time = st.time_input("Hora de finalización", value=time(10, 0), step=timedelta(minutes=15))
        participants = st.text_input("Correos de participantes (separados por coma)")
        notes = st.text_area("Notas")
        private = meeting_type == "Reunión privada interna"
        st.caption(
            "Visible solo para participantes y líderes."
            if private else "Visible para el equipo."
        )
        if st.form_submit_button("Agendar reunión"):
            start = datetime.combine(start_day, start_time)
            end = datetime.combine(start_day, end_time)
            if not title.strip():
                st.error("Escribe el título de la reunión.")
            elif end <= start:
                st.error("La hora de finalización debe ser posterior al inicio.")
            else:
                event_id = new_id("EVT")
                row = {
                    "evento_id": event_id, "titulo": title.strip(), "tipo": meeting_type,
                    "cliente_id": client_id, "inicio": start.isoformat(timespec="minutes"),
                    "fin": end.isoformat(timespec="minutes"), "participantes": participants.strip(),
                    "notas": notes.strip(), "privado": private, "creado_por": user["id"],
                }
                write_change(store, user, "6_Calendario_Eventos",
                             lambda frame: append_row(frame, row), "agendar", event_id, title[:120])
                st.rerun()


def _clients_and_documents(workbook, store, user):
    clients = workbook["2_Clientes_Ventas"]
    documents = workbook["4_Documentos_Venta"]
    if user["rol"] == "lider":
        with st.expander("Agregar cliente", expanded=False):
            with st.form("add-client", clear_on_submit=True):
                name = st.text_input("Nombre del cliente")
                email = st.text_input("Correo de contacto")
                state = st.selectbox("Estado", ["Prospecto", "Activo", "En negociación", "Cerrado", "Perdido"])
                target = st.text_input("Objetivo o venta")
                due = st.date_input("Fecha objetivo", value=None)
                notes = st.text_area("Notas")
                if st.form_submit_button("Guardar cliente"):
                    if not name.strip():
                        st.error("El nombre es obligatorio.")
                    else:
                        client_id = new_id("CLI")
                        row = {
                            "cliente_id": client_id, "nombre": name.strip(), "correo": email.strip(),
                            "estado": state, "objetivo": target.strip(),
                            "fecha_objetivo": due.isoformat() if due else "", "notas": notes.strip(),
                        }
                        write_change(store, user, "2_Clientes_Ventas",
                                     lambda frame: append_row(frame, row), "crear", client_id, name[:120])
                        st.rerun()

    st.subheader("Clientes y oportunidades")
    if clients.empty:
        st.info("Todavía no hay clientes registrados.")
    else:
        st.dataframe(clients[["nombre", "correo", "estado", "objetivo", "fecha_objetivo"]],
                     use_container_width=True, hide_index=True)

    st.subheader("Expediente y editor de documentos")
    if clients.empty:
        st.info("Se requiere al menos un cliente para asociar documentos.")
        return
    client_ids = clients["cliente_id"].astype(str).tolist()
    client_id = st.selectbox("Cliente del expediente", client_ids,
                             format_func=lambda value: _client_name(clients, value))
    docs = documents[documents["cliente_id"].fillna("").astype(str) == client_id]
    choices = {"Nuevo documento": None}
    choices.update({
        f"{row['nombre']} · {row['documento_id']}": row
        for _, row in docs.iterrows()
    })
    selected_label = st.selectbox("Documento", list(choices))
    selected = choices[selected_label]
    initial_text = str(selected["contenido_texto"]) if selected is not None else ""

    uploaded = st.file_uploader("Importar Word (.docx)", type=["docx"])
    if uploaded is not None:
        try:
            from docx import Document
            imported = Document(uploaded)
            extracted = "\n".join(paragraph.text for paragraph in imported.paragraphs)
            initial_text = extracted
            st.caption("Se importó el texto de los párrafos. El formato avanzado y los cambios no textuales pueden perderse.")
        except Exception as exc:
            st.error(f"No se pudo leer el documento Word: {exc}")

    title = st.text_input("Nombre del documento", value=str(selected["nombre"]) if selected is not None else "")
    body = st.text_area("Contenido editable", value=initial_text, height=320,
                        help="Límite de almacenamiento: 30.000 caracteres por documento.")
    if st.button("Guardar documento", type="primary"):
        if not title.strip():
            st.error("Escribe el nombre del documento.")
        elif len(body) > 30000:
            st.error("El documento supera el límite de 30.000 caracteres del formato Excel.")
        else:
            doc_id = str(selected["documento_id"]) if selected is not None else new_id("DOC")
            row = {
                "documento_id": doc_id, "cliente_id": client_id, "nombre": title.strip(),
                "tipo": "texto", "contenido_texto": body, "actualizado_por": user["id"],
                "actualizado_en": utc_now(),
            }
            if selected is None:
                update = lambda frame: append_row(frame, row)
                action = "crear documento"
            else:
                update = lambda frame: _replace_row(frame, "documento_id", doc_id, row)
                action = "editar documento"
            write_change(store, user, "4_Documentos_Venta", update, action, doc_id, title[:120])
            st.rerun()
    if selected is not None and body:
        try:
            from docx import Document
            from io import BytesIO
            output = BytesIO()
            doc = Document()
            for paragraph in body.splitlines():
                doc.add_paragraph(paragraph)
            doc.save(output)
            st.download_button("Exportar a Word (.docx)", output.getvalue(),
                               file_name=f"{title or 'documento'}.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        except ImportError:
            st.warning("Falta python-docx para exportar documentos Word.")
    _google_editor(workbook, store, user, client_id)


def _google_editor(workbook, store, user, client_id):
    st.markdown("---")
    st.subheader("Google Docs y Sheets")
    links = workbook["5_Workspace_Google"]
    saved = links[links["cliente_id"].fillna("").astype(str) == client_id]
    prior = saved.iloc[0] if not saved.empty else {}
    docs_url = str(prior.get("google_doc_url", "")).strip()
    sheet_url = str(prior.get("google_sheet_url", "")).strip()
    if docs_url:
        try:
            GoogleWorkspace.document_id(docs_url)
            st.link_button("Abrir documento en Google Docs", docs_url)
        except StoreError as exc:
            st.error(str(exc))
    if sheet_url:
        try:
            GoogleWorkspace.spreadsheet_id(sheet_url)
            st.link_button("Abrir hoja en Google Sheets", sheet_url)
        except StoreError as exc:
            st.error(str(exc))
    if user["rol"] == "lider":
        with st.form(f"google-links-{client_id}"):
            docs_url_input = st.text_input("Enlace de Google Docs", value=docs_url)
            sheet_url_input = st.text_input("Enlace de Google Sheets", value=sheet_url)
            if st.form_submit_button("Guardar enlaces"):
                workspace_id = str(prior.get("workspace_id", "")) or new_id("GWS")
                row = {
                    "workspace_id": workspace_id, "usuario_id": user["id"], "cliente_id": client_id,
                    "google_doc_url": docs_url_input.strip(), "google_sheet_url": sheet_url_input.strip(),
                    "actualizado_en": utc_now(),
                }
                update = lambda frame: _replace_row(frame, "workspace_id", workspace_id, row)
                write_change(store, user, "5_Workspace_Google", update, "actualizar enlaces Google",
                             workspace_id, "Enlaces de documentos del cliente")
                st.rerun()
    elif not docs_url and not sheet_url:
        st.info("La persona líder todavía no ha vinculado documentos de Google a este cliente.")

    doc_state_key = f"google_doc_loaded_{client_id}"
    if docs_url and st.button("Cargar Google Doc vinculado", key=f"load-doc-{client_id}"):
        try:
            doc_id, doc_title, text = _google_api().read_doc(docs_url)
            st.session_state[doc_state_key] = {
                "id": doc_id, "title": doc_title, "text": text,
            }
        except StoreError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"No se pudo leer Google Docs (revisa OAuth, permisos y cuota): {exc}")
    loaded = st.session_state.get(doc_state_key)
    if loaded:
        st.caption(f"Documento: {loaded['title']}. La edición reemplaza su contenido de texto.")
        updated_text = st.text_area("Texto de Google Docs", value=loaded["text"], height=260,
                                    key=f"google-doc-text-{loaded['id']}")
        if st.button("Guardar cambios en Google Docs", key=f"save-doc-{loaded['id']}"):
            try:
                _google_api().replace_doc_text(loaded["id"], updated_text)
            except Exception as exc:
                st.error(f"No se pudo actualizar Google Docs: {exc}")
            else:
                try:
                    write_audit(store, user, "editar Google Docs", "Google Docs",
                                loaded["id"], loaded["title"])
                except Exception as exc:
                    st.error(f"Google Docs se actualizó, pero no se pudo registrar la auditoría privada: {exc}")
                else:
                    loaded["text"] = updated_text
                    st.success("Google Docs confirmó la actualización.")

    sheet_state_key = f"google_sheet_loaded_{client_id}"
    range_name = "A1:Z50"
    if sheet_url and st.button("Cargar Google Sheets vinculado", key=f"load-sheet-{client_id}"):
        try:
            spreadsheet_id, values = _google_api().read_sheet(sheet_url, range_name)
            st.session_state[sheet_state_key] = {
                "id": spreadsheet_id, "range": range_name, "rows": values,
            }
        except Exception as exc:
            st.error(f"No se pudo leer Google Sheets (revisa OAuth, permisos y cuota): {exc}")
    loaded_sheet = st.session_state.get(sheet_state_key)
    if loaded_sheet:
        initial = "\n".join("\t".join(str(cell) for cell in row) for row in loaded_sheet["rows"])
        tsv = st.text_area("Celdas (formato TSV)", value=initial, height=220,
                           key=f"google-sheet-values-{loaded_sheet['id']}")
        if st.button("Guardar celdas en Google Sheets", key=f"save-sheet-{loaded_sheet['id']}"):
            try:
                values = [line.split("\t") for line in tsv.splitlines()]
                if len(values) > 50 or any(len(row) > 26 for row in values):
                    st.error("El editor admite hasta 50 filas y 26 columnas por operación.")
                    return
            except Exception as exc:
                st.error(f"No se pudo actualizar Google Sheets: {exc}")
            else:
                try:
                    _google_api().replace_sheet_values(loaded_sheet["id"], loaded_sheet["range"], values)
                except Exception as exc:
                    st.error(f"No se pudo actualizar Google Sheets: {exc}")
                else:
                    try:
                        write_audit(store, user, "editar Google Sheets", "Google Sheets",
                                    loaded_sheet["id"], loaded_sheet["range"])
                    except Exception as exc:
                        st.error(f"Google Sheets se actualizó, pero no se pudo registrar la auditoría privada: {exc}")
                    else:
                        st.success("Google Sheets confirmó la actualización.")
    st.caption("La coedición avanzada sucede en Google. Esta app realiza lecturas y reemplazos explícitos, no sincronización en tiempo real.")


def _google_api():
    try:
        secrets = st.secrets
    except StreamlitSecretNotFoundError as exc:
        raise StoreError(
            "La integración de Google está desactivada: configura OAuth en Streamlit Secrets."
        ) from exc
    return GoogleWorkspace.from_secrets(secrets)


def _update_task(store, user, task_id, **changes):
    changes["actualizado_en"] = utc_now()
    write_change(
        store, user, "3_Tareas",
        lambda frame: _replace_values(frame, "tarea_id", task_id, changes),
        "actualizar tarea", task_id, ", ".join(f"{key}={value}" for key, value in changes.items()),
    )


def _replace_value(frame, key, identifier, column, value):
    result = frame.copy()
    mask = result[key].astype(str) == str(identifier)
    if not mask.any():
        raise StoreError(f"El registro {identifier} ya no existe.")
    result.loc[mask, column] = value
    return result


def _replace_values(frame, key, identifier, values):
    result = frame.copy()
    mask = result[key].astype(str) == str(identifier)
    if not mask.any():
        raise StoreError(f"El registro {identifier} ya no existe.")
    for column, value in values.items():
        result.loc[mask, column] = value
    return result


def _replace_row(frame, key, identifier, row):
    result = frame.copy()
    mask = result[key].astype(str) == str(identifier)
    if not mask.any():
        return append_row(result, row)
    for column, value in row.items():
        result.loc[mask, column] = value
    return result


def _upcoming_events(events, user, clients, days):
    cutoff = datetime.now() + timedelta(days=days)
    rows = []
    for _, event in events.iterrows():
        if not can_view_event(event, user):
            continue
        try:
            start = datetime.fromisoformat(str(event["inicio"]))
        except (ValueError, TypeError):
            continue
        if start < datetime.now() or start > cutoff:
            continue
        rows.append({
            "titulo": event["titulo"], "tipo": event["tipo"], "inicio": event["inicio"],
            "fin": event["fin"], "cliente": _client_name(clients, event["cliente_id"]),
            "participantes": event["participantes"], "notas": event["notas"],
        })
    return pd.DataFrame(rows, columns=[
        "titulo", "tipo", "inicio", "fin", "cliente", "participantes", "notas"
    ])


def _client_name(clients, identifier):
    if clients.empty or not identifier:
        return "Sin cliente"
    matches = clients[clients["cliente_id"].astype(str) == str(identifier)]
    return str(matches.iloc[0]["nombre"]) if not matches.empty else "Cliente"


def _user_name(users, identifier):
    matches = users[users["usuario_id"].astype(str) == str(identifier)]
    return str(matches.iloc[0]["nombre"]) if not matches.empty else "Sin asignar"


def _truthy(value):
    return str(value).strip().lower() in ("true", "1", "si", "sí", "yes")


def _as_int(value):
    try:
        return max(0, min(100, int(float(value))))
    except (TypeError, ValueError):
        return 0


def _team_management(workbook, store, user):
    st.subheader("Equipo y accesos")
    users = workbook["1_Usuarios"]
    if users.empty:
        st.caption("No hay otras cuentas registradas.")
    else:
        team = users[["nombre", "email", "rol", "activo", "metas_json"]].copy()
        team["Metas"] = team["metas_json"].map(
            lambda value: " · ".join(parse_goals(value))
        )
        st.dataframe(team[["nombre", "email", "rol", "activo", "Metas"]],
                     use_container_width=True, hide_index=True)
    with st.expander("Agregar cuenta autorizada", expanded=False):
        with st.form("add-user", clear_on_submit=True):
            name = st.text_input("Nombre")
            email = st.text_input("Correo OIDC (sin crear contraseña)")
            role = st.selectbox("Rol", ["empleado", "lider"])
            if st.form_submit_button("Agregar persona"):
                normalized = email.strip().lower()
                if not name.strip() or "@" not in normalized:
                    st.error("Indica nombre y un correo válido.")
                elif users["email"].fillna("").astype(str).str.strip().str.lower().eq(normalized).any():
                    st.error("Ese correo ya está registrado.")
                else:
                    user_id = new_id("USR")
                    row = {
                        "usuario_id": user_id, "nombre": name.strip(), "email": normalized,
                        "rol": role, "activo": True, "metas_json": "[]",
                    }
                    write_change(store, user, "1_Usuarios",
                                 lambda frame: append_row(frame, row), "agregar usuario",
                                 user_id, normalized)
                    st.rerun()
    manageable = users[users["usuario_id"].astype(str) != user["id"]]
    if not manageable.empty:
        with st.expander("Activar o revocar acceso", expanded=False):
            user_ids = manageable["usuario_id"].astype(str).tolist()
            options = {
                str(row["usuario_id"]): f"{row['nombre']} · {row['email']}"
                for _, row in manageable.iterrows()
            }
            target_id = st.selectbox("Cuenta", user_ids, format_func=lambda value: options[value])
            target = manageable[manageable["usuario_id"].astype(str) == target_id].iloc[0]
            with st.form("toggle-user-access"):
                active = st.checkbox(
                    "Cuenta activa", value=_truthy(target["activo"])
                )
                if st.form_submit_button("Guardar acceso"):
                    was_active = _truthy(target["activo"])
                    active_leaders = users[
                        users["rol"].astype(str).str.lower().eq("lider")
                        & users["activo"].map(_truthy)
                    ]
                    if was_active and not active and target["rol"] == "lider" and len(active_leaders) <= 1:
                        st.error("No se puede desactivar a la última persona líder activa.")
                    else:
                        write_change(
                            store, user, "1_Usuarios",
                            lambda frame: _replace_values(
                                frame, "usuario_id", target_id, {"activo": active}
                            ),
                            "cambiar acceso", target_id,
                            "Cuenta activada" if active else "Cuenta desactivada",
                        )
                        st.rerun()
