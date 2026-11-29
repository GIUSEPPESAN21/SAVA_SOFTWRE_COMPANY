import re
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from io import BytesIO
from math import ceil

import pandas as pd
import streamlit as st

from sava_app import auth, rules
from sava_app.branding import BRAND_NAME, load_logo
from sava_app.data import (
    COT, DataError, append_unique, cot_now, new_id, replace_values, write_audit, write_change,
)
from sava_app.github_store import StoreError, git_blob_sha
from sava_app.google_workspace import GoogleWorkspace
from sava_app.schema import (
    CLIENT_EVENT_TYPES, EVENT_MODALITIES, EVENT_STATES, EVENT_TYPES, PRIORITIES, ROLES, SCHEMA_VERSION,
    TASK_STATES, serialize_workbook, text, to_number, truthy,
)

SECTIONS_EMPLOYEE = ["Resumen", "Tareas y metas", "Calendario y reuniones", "Ventas y documentos"]
SECTIONS_LEADER = SECTIONS_EMPLOYEE + ["Finanzas", "Administración"]
SALE_STAGES = ("3. Diagnóstico 30m", "4. Demo 48h y Propuesta", "5. Cierre")
SALE_PRODUCTS = ("SAVA Stock (Licencia)", "SAVA Stock (Suscripción)", "SAVA Flow", "SAVA Setup", "SAVA Care")
DOCUMENT_TYPES = ("Contrato", "Propuesta", "Cotización", "Autorización de datos", "Otro")
UPLOAD_EXTENSIONS = ("docx", "pdf", "txt", "md", "xlsx", "png", "jpg")
EDITABLE_EXTENSIONS = (".txt", ".md")
CALENDAR_NOTICE = (
    "Calendario local del workbook: **no** se sincroniza con Google Calendar, **no** envía "
    "invitaciones ni recordatorios y no hay flujo de correo. Las horas son de Colombia (COT). "
    "Una reunión «Privada Interna» solo la ven su responsable y las personas líderes."
)


@dataclass
class Context:
    store: object
    user: dict
    data: dict          # workbook YA filtrado por scope_workbook para este usuario
    config: object
    invalidate: callable
    warnings: list = field(default_factory=list)  # avisos calculados sobre datos SIN filtrar (solo Líderes)


def today():
    return datetime.now(COT).date()


# --- Utilidades de interfaz -----------------------------------------------------------------

def _attempt(ctx, operation, clear=None):
    """Ejecuta una escritura mostrando errores legibles; invalida la caché si tuvo éxito."""
    try:
        result = operation()
    except auth.AccessError as exc:
        st.error(str(exc))
    except (StoreError, DataError) as exc:
        st.error(f"No se pudo guardar: {exc}")
    else:
        ctx.invalidate()
        if clear:
            st.session_state.pop(f"_pending_{clear}", None)
            st.session_state[f"_gen_{clear}"] = st.session_state.get(f"_gen_{clear}", 0) + 1  # reinicia el formulario
        return result if result is not None else True
    return False


def _authorize_fresh(ctx, check):
    """Relee el workbook y re-autoriza ANTES de operar fuera del workbook (archivos de documentos)."""
    fresh_sheets = ctx.store.load()
    fresh_user = auth.require_active_user(fresh_sheets["1_Usuarios"], ctx.user)
    check(fresh_sheets, fresh_user)


def _form_key(name):
    """Clave de formulario con contador: el formulario se vacía solo tras un guardado exitoso,
    no cuando la validación falla (clear_on_submit borraría lo escrito)."""
    return f"{name}-form-{st.session_state.get(f'_gen_{name}', 0)}"


def _pending_id(name, prefix):
    """ID fijado por formulario: si el reintento ocurre tras un fallo de red, no se duplica."""
    return st.session_state.setdefault(f"_pending_{name}", new_id(prefix))


def _name(users, user_id):
    match = users[users["user_id"].map(text) == text(user_id)]
    return text(match.iloc[0]["nombre_completo"]) if not match.empty else "Sin asignar"


def _sale_label(sales, sale_id):
    if not text(sale_id):
        return "Sin venta"
    match = sales[sales["venta_id"].map(text) == text(sale_id)]
    return f"{text(match.iloc[0]['empresa_nombre'])} · {sale_id}" if not match.empty else text(sale_id)


def _table(frame, columns, rename=None):
    view = frame[columns].copy()
    for column in view.columns:
        view[column] = view[column].map(text)
    if rename:
        view = view.rename(columns=rename)
    st.dataframe(view, hide_index=True)


def _active_users(users):
    return users[users["activo"].map(truthy)]


# --- Estructura principal -------------------------------------------------------------------

def render_app(ctx, refresh):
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
    user = ctx.user
    with st.sidebar:
        st.image(load_logo(), width=210)
        st.title(BRAND_NAME)
        st.caption("Espacio interno de trabajo")
        st.write(f"**{user['nombre']}**")
        st.caption("Líder" if auth.is_leader(user) else "Empleado")
        sections = SECTIONS_LEADER if auth.is_leader(user) else SECTIONS_EMPLOYEE
        section = st.radio("Navegación", sections, label_visibility="collapsed")
        if st.button("Actualizar datos"):
            refresh()
            st.rerun()
        if st.button("Cerrar sesión"):
            st.logout()
    st.title(section)
    {
        "Resumen": _dashboard,
        "Tareas y metas": _tasks,
        "Calendario y reuniones": _calendar,
        "Ventas y documentos": _sales_and_documents,
        "Finanzas": _finance,
        "Administración": _admin,
    }[section](ctx)


# --- Resumen --------------------------------------------------------------------------------

def _dashboard(ctx):
    data, user = ctx.data, ctx.user
    metrics = rules.summarize(data["3_Tareas"], data["1_Usuarios"], data["2_Clientes_Ventas"], today())
    columns = st.columns(4)
    columns[0].metric("Tareas abiertas", metrics["tareas_abiertas"])
    columns[1].metric("Tareas vencidas", metrics["tareas_vencidas"])
    columns[2].metric("Avance por etapa", f"{metrics['avance_promedio']}%")
    columns[3].metric("Ventas en embudo", metrics["ventas_en_embudo"])
    st.caption("El avance se calcula por etapa del Kanban (Pendiente 0 %, En progreso 50 %, En revisión 80 %, Completada 100 %).")

    parameters = rules.read_parameters(data["0_Parametros"])
    if auth.is_leader(user):
        alert = rules.threshold_alert(data["2_Clientes_Ventas"], parameters, today())
        if alert and alert["nivel"] != "normal":
            message = (f"Recaudo del año: {_cop(alert['recaudado_cop'])} = {alert['porcentaje']} % del tope "
                       f"de {_cop(alert['tope_cop'])}.")
            (st.error if alert["nivel"] == "excedido" else st.warning)(message)
        st.subheader("Avance del equipo")
        st.dataframe(pd.DataFrame(rules.personal_progress(data["3_Tareas"], data["1_Usuarios"])), hide_index=True)
        usage = rules.hours_usage(data["3_Tareas"], data["1_Usuarios"], parameters, today().strftime("%Y-%m"))
        if usage:
            st.subheader("Horas del mes")
            st.dataframe(pd.DataFrame(usage).drop(columns="id"), hide_index=True)
    else:
        st.subheader("Mi trabajo")
        usage = [row for row in rules.hours_usage(
            data["3_Tareas"], data["1_Usuarios"], parameters, today().strftime("%Y-%m")
        ) if row["id"] == user["id"]]
        if usage and usage[0]["Alerta"]:
            st.warning("Estás cerca de tu cupo mensual de horas. Pide autorización a una persona líder antes de registrar horas extra.")
        _goals_form(ctx)

    st.subheader("Próximos eventos")
    upcoming = _events_frame(ctx, days=14)
    if upcoming.empty:
        st.caption("No hay reuniones próximas visibles para ti.")
    else:
        st.dataframe(upcoming, hide_index=True)


def _cop(value):
    return f"COP {value:,.0f}".replace(",", ".")


# --- Tareas, Kanban y metas ---------------------------------------------------------------------

def _tasks(ctx):
    data, user = ctx.data, ctx.user
    tasks = data["3_Tareas"]
    users, sales = data["1_Usuarios"], data["2_Clientes_Ventas"]
    if auth.is_leader(user):
        view = st.radio("Tablero", ["General", "Mi tablero"], horizontal=True)
        if view == "Mi tablero":
            tasks = tasks[tasks["asignado_a_id"].map(text) == user["id"]]
        st.subheader("Indicadores por persona")
        st.dataframe(pd.DataFrame(rules.personal_progress(data["3_Tareas"], users)), hide_index=True)
    st.subheader("Kanban")
    for column, state in zip(st.columns(len(TASK_STATES)), TASK_STATES):
        with column:
            st.markdown(f"**{state}**")
            for _, task in tasks[tasks["estado"].map(text) == state].iterrows():
                _task_card(ctx, task, state, users, sales)

    with st.expander("Crear tarea"):
        _create_task_form(ctx)
    st.subheader("Mis metas")
    _goals_form(ctx)


def _task_card(ctx, task, state, users, sales):
    task_id = text(task["tarea_id"])
    with st.container(border=True):
        st.write(f"**{text(task['titulo'])}**")
        if text(task["descripcion"]):
            st.caption(text(task["descripcion"])[:180])
        st.caption(f"{_name(users, task['asignado_a_id'])} · {text(task['prioridad'])} · "
                   f"{rules.task_progress(state)}%")
        if text(task["venta_id"]):
            st.caption(f"Venta: {_sale_label(sales, task['venta_id'])}")
        if text(task["fecha_limite"]):
            st.caption(f"Vence: {text(task['fecha_limite'])[:10]}")
        if not auth.can_edit_task(task, ctx.user):
            return
        with st.form(f"task-{task_id}"):
            next_state = st.selectbox("Etapa", TASK_STATES, index=TASK_STATES.index(state), key=f"st-{task_id}")
            hours = st.number_input("Horas reales", min_value=0.0, max_value=500.0, step=0.5,
                                    value=float(to_number(task["horas_reales"]) or 0.0), key=f"hr-{task_id}")
            comments = st.text_input("Comentarios", value=text(task["comentarios"]), key=f"cm-{task_id}")
            extra = None
            if auth.is_leader(ctx.user):
                extra = st.checkbox("Hora extra autorizada", value=truthy(task["es_hora_extra"]), key=f"ex-{task_id}")
            if st.form_submit_button("Actualizar"):
                changes = {
                    "estado": next_state, "horas_reales": hours, "comentarios": comments.strip()[:1000],
                    "fecha_completada": today().isoformat() if next_state == "Completada" else "",
                }
                if extra is not None:
                    changes["es_hora_extra"] = bool(extra)
                if _attempt(ctx, lambda: write_change(
                    ctx.store, ctx.user, "3_Tareas",
                    lambda frame: replace_values(frame, "tarea_id", task_id, changes),
                    "actualizar tarea", task_id, "Campos: " + ", ".join(sorted(changes)),
                    check=lambda sheets, fresh: auth.check_edit_task(sheets, fresh, task_id, changes),
                )):
                    st.rerun()


def _create_task_form(ctx):
    data, user = ctx.data, ctx.user
    users, sales = data["1_Usuarios"], data["2_Clientes_Ventas"]
    candidates = _active_users(users)
    if not auth.is_leader(user):
        candidates = candidates[candidates["user_id"].map(text) == user["id"]]
    options = {text(row["user_id"]): text(row["nombre_completo"]) for _, row in candidates.iterrows()}
    if not options:
        st.warning("No hay personas activas disponibles para asignar tareas.")
        return
    sale_options = [""] + [text(value) for value in sales["venta_id"]]
    default = list(options).index(user["id"]) if user["id"] in options else 0
    with st.form(_form_key("task")):
        title = st.text_input("Título")
        description = st.text_area("Descripción")
        assignee = st.selectbox("Responsable", list(options), index=default, format_func=options.get)
        sale_id = st.selectbox("Venta relacionada (opcional)", sale_options,
                               format_func=lambda value: _sale_label(sales, value))
        priority = st.selectbox("Prioridad", PRIORITIES, index=1)
        due = st.date_input("Fecha límite", value=None)
        estimated = st.number_input("Horas estimadas", min_value=0.0, max_value=500.0, step=0.5)
        if st.form_submit_button("Crear tarea"):
            if not title.strip():
                st.error("Escribe un título para la tarea.")
                return
            task_id = _pending_id("task", "TASK")
            row = {
                "tarea_id": task_id, "titulo": title.strip()[:200], "descripcion": description.strip()[:2000],
                "estado": "Pendiente", "prioridad": priority, "asignado_a_id": assignee,
                "creado_por_id": user["id"], "venta_id": sale_id, "fecha_asignacion": today().isoformat(),
                "fecha_limite": due.isoformat() if due else "", "fecha_completada": "",
                "horas_estimadas": estimated, "horas_reales": "", "es_hora_extra": False, "comentarios": "",
            }
            if _attempt(ctx, lambda: write_change(
                ctx.store, user, "3_Tareas", lambda frame: append_unique(frame, "tarea_id", row),
                "crear tarea", task_id, "Tarea creada",
                check=lambda sheets, fresh: auth.check_create_task(sheets, fresh, assignee, sale_id),
            ), clear="task"):
                st.rerun()


def _goals_form(ctx):
    """Metas personales en 0_Parametros (clave ``meta_personal.<user_id>.<nn>``): el contrato no
    tiene una hoja de metas. Cada persona solo lee y edita las suyas."""
    user, params = ctx.user, ctx.data["0_Parametros"]
    prefix = f"{auth.GOAL_PREFIX}{user['id']}."
    mine = params[params["clave"].map(text).str.startswith(prefix)].sort_values("clave")
    current = [text(value) for value in mine["valor"]]
    with st.form("personal-goals"):
        goals = st.text_area("Metas (una por línea)", value="\n".join(current), height=110)
        if st.form_submit_button("Guardar metas"):
            lines = [line.strip()[:250] for line in goals.splitlines() if line.strip()][:20]

            def update(frame):
                kept = frame[~frame["clave"].map(text).str.startswith(prefix)]
                for number, goal in enumerate(lines, start=1):
                    kept = append_unique(kept, "clave", {
                        "clave": f"{prefix}{number:02d}", "valor": goal,
                        "descripcion": "Meta personal (visible solo para su dueño y las personas líderes).",
                    })
                return kept.reset_index(drop=True)

            if _attempt(ctx, lambda: write_change(
                ctx.store, user, "0_Parametros", update, "actualizar metas", user["id"], f"{len(lines)} metas",
                check=lambda sheets, fresh: auth.check_own_goals(fresh, user["id"]),
            )):
                st.rerun()


# --- Calendario -----------------------------------------------------------------------------

def _events_frame(ctx, days):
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


_EVENT_COLUMNS = ["Inicio", "Fin", "Reunión", "Tipo", "Modalidad", "Lugar o enlace", "Responsable", "Venta", "Estado"]


def _event_row(event, data):
    return {
        "Inicio": text(event["fecha_inicio_iso"]), "Fin": text(event["fecha_fin_iso"]),
        "Reunión": text(event["titulo"]), "Tipo": text(event["tipo_evento"]),
        "Modalidad": text(event["modalidad"]), "Lugar o enlace": text(event["ubicacion_o_link"]),
        "Responsable": _name(data["1_Usuarios"], event["responsable_id"]),
        "Venta": _sale_label(data["2_Clientes_Ventas"], event["venta_id"]), "Estado": text(event["estado"]),
    }


def _calendar(ctx):
    data, user = ctx.data, ctx.user
    st.info(CALENDAR_NOTICE)
    events = data["6_Calendario_Eventos"]
    st.subheader("Calendario")
    if events.empty:
        st.caption("Aún no hay reuniones visibles para ti.")
    else:
        ordered = events.assign(_s=events["fecha_inicio_iso"].map(text)).sort_values("_s")
        st.dataframe(pd.DataFrame([_event_row(row, data) for _, row in ordered.iterrows()],
                                  columns=_EVENT_COLUMNS), hide_index=True)
    due_tasks = data["3_Tareas"]
    due_tasks = due_tasks[due_tasks["fecha_limite"].map(text) != ""]
    st.subheader("Tareas con fecha límite")
    if due_tasks.empty:
        st.caption("No hay tareas con fecha límite.")
    else:
        _table(due_tasks.sort_values("fecha_limite"), ["fecha_limite", "titulo", "estado", "prioridad"])

    users, sales = data["1_Usuarios"], data["2_Clientes_Ventas"]
    with st.expander("Agendar reunión"):
        candidates = _active_users(users) if auth.is_leader(user) else users[users["user_id"].map(text) == user["id"]]
        owners = {text(row["user_id"]): text(row["nombre_completo"]) for _, row in candidates.iterrows()}
        sale_options = [""] + [text(value) for value in sales["venta_id"]]
        with st.form(_form_key("event")):
            title = st.text_input("Título")
            kind = st.selectbox("Tipo", EVENT_TYPES)
            owner = st.selectbox("Responsable", list(owners), format_func=owners.get,
                                 index=list(owners).index(user["id"]) if user["id"] in owners else 0)
            sale_id = st.selectbox("Venta (opcional)", sale_options, format_func=lambda v: _sale_label(sales, v))
            day = st.date_input("Fecha", value=today())
            start_time = st.time_input("Inicio", value=time(9, 0), step=timedelta(minutes=15))
            end_time = st.time_input("Fin", value=time(10, 0), step=timedelta(minutes=15))
            modality = st.selectbox("Modalidad", EVENT_MODALITIES)
            place = st.text_input("Lugar o enlace de la reunión")
            if kind in CLIENT_EVENT_TYPES and not sale_id:
                st.caption("Las reuniones con cliente solo las ven líderes, el responsable y quien tenga una tarea de esa venta.")
            if st.form_submit_button("Agendar reunión"):
                start, end = datetime.combine(day, start_time), datetime.combine(day, end_time)
                if not title.strip():
                    st.error("Escribe el título de la reunión.")
                elif end <= start:
                    st.error("La hora de finalización debe ser posterior al inicio.")
                else:
                    event_id = _pending_id("event", "EVT")
                    row = {
                        "evento_id": event_id, "tipo_evento": kind, "titulo": title.strip()[:200],
                        "venta_id": sale_id, "responsable_id": owner,
                        "fecha_inicio_iso": start.isoformat(timespec="minutes"),
                        "fecha_fin_iso": end.isoformat(timespec="minutes"), "modalidad": modality,
                        "ubicacion_o_link": place.strip()[:500], "google_event_id": "",
                        "estado": "Programada", "notas_resultado": "",
                    }
                    if _attempt(ctx, lambda: write_change(
                        ctx.store, user, "6_Calendario_Eventos",
                        lambda frame: append_unique(frame, "evento_id", row), "agendar reunión", event_id,
                        f"Tipo: {kind}",
                        check=lambda sheets, fresh: auth.check_event(sheets, fresh, owner, sale_id),
                    ), clear="event"):
                        st.rerun()

    mine = events[(events["responsable_id"].map(text) == user["id"]) | (auth.is_leader(user))]
    if not mine.empty:
        with st.expander("Actualizar estado o resultado de una reunión"):
            ids = [text(value) for value in mine["evento_id"]]
            labels = {text(row["evento_id"]): f"{text(row['titulo'])} · {text(row['fecha_inicio_iso'])}"
                      for _, row in mine.iterrows()}
            with st.form("update-meeting"):
                event_id = st.selectbox("Reunión", ids, format_func=labels.get)
                state = st.selectbox("Estado", EVENT_STATES)
                result = st.text_area("Notas de resultado")
                if st.form_submit_button("Guardar") and _attempt(ctx, lambda: write_change(
                    ctx.store, user, "6_Calendario_Eventos",
                    lambda frame: replace_values(frame, "evento_id", event_id,
                                                 {"estado": state, "notas_resultado": result.strip()[:2000]}),
                    "actualizar reunión", event_id, f"Estado: {state}",
                    check=lambda sheets, fresh: auth.check_edit_event(sheets, fresh, event_id),
                )):
                    st.rerun()


# --- Ventas, documentos y Google --------------------------------------------------------------

def _sales_and_documents(ctx):
    data, user = ctx.data, ctx.user
    sales = data["2_Clientes_Ventas"]
    if auth.is_leader(user):
        _sale_forms(ctx)
    st.subheader("Ventas y oportunidades")
    if sales.empty:
        st.info("Todavía no hay ventas visibles para ti.")
        return
    columns = list(sales.columns) if auth.is_leader(user) else list(auth.EMPLOYEE_SALE_COLUMNS)
    if not auth.is_leader(user):
        st.caption("Ves solo las ventas ligadas a tus tareas y sin datos de contacto ni cifras.")
    _table(sales, columns)
    st.subheader("Documentos")
    _documents(ctx)
    st.markdown("---")
    _google_section(ctx)


def _sale_forms(ctx):
    user, sales = ctx.user, ctx.data["2_Clientes_Ventas"]
    parameters = rules.read_parameters(ctx.data["0_Parametros"])
    with st.expander("Registrar venta u oportunidad"):
        st.caption("SAVA complementa el facturador del cliente (Alegra/Siigo): no emite factura ante la DIAN.")
        with st.form(_form_key("sale")):
            company = st.text_input("Empresa o negocio")
            contact = st.text_input("Decisor")
            phone = st.text_input("Teléfono")
            email = st.text_input("Correo del cliente")
            city = st.text_input("Ciudad")
            segment = st.selectbox("Segmento", ["Pyme (<=10)", "Empresa (>10)"])
            stage = st.selectbox("Etapa del embudo", SALE_STAGES)
            product = st.selectbox("Producto", SALE_PRODUCTS)
            unique_value = st.number_input("Valor único (COP)", min_value=0.0, step=10000.0,
                                           value=float(to_number(parameters.get("precio.stock_suscripcion_cop")) or 0.0))
            monthly = st.number_input("Valor mensual (COP)", min_value=0.0, step=5000.0,
                                      value=float(to_number(parameters.get("precio.care_mensual_cop")) or 0.0))
            setup = st.checkbox("Incluye SAVA Setup")
            care = st.checkbox("Incluye SAVA Care")
            payment = st.text_input("Forma de pago")
            consent = st.checkbox("Cuento con la autorización de tratamiento de datos (Ley 1581 de 2012)")
            if st.form_submit_button("Guardar venta"):
                if not company.strip():
                    st.error("El nombre de la empresa es obligatorio.")
                elif not consent:
                    st.error("Se requiere la autorización de datos (Ley 1581) antes de registrar contactos.")
                else:
                    sale_id = _pending_id("sale", "VTA")
                    row = {
                        "venta_id": sale_id, "empresa_nombre": company.strip()[:200],
                        "contacto_nombre": contact.strip()[:200], "telefono": phone.strip()[:40],
                        "correo_cliente": email.strip()[:200], "ciudad": city.strip()[:100], "segmento": segment,
                        "cumple_filtro_3de4": "", "etapa_embudo": stage, "producto": product,
                        "incluye_setup": setup, "incluye_care": care, "valor_unico_cop": unique_value,
                        "valor_mensual_cop": monthly, "forma_pago": payment.strip()[:100],
                        "monto_recaudado_cop": 0, "orden_cierre_mes": "", "autorizacion_datos_1581": True,
                        "fecha_creacion": today().isoformat(), "fecha_cierre": "",
                    }
                    if _attempt(ctx, lambda: write_change(
                        ctx.store, user, "2_Clientes_Ventas", lambda frame: append_unique(frame, "venta_id", row),
                        "crear venta", sale_id, "Venta creada",
                        check=lambda sheets, fresh: auth.check_leader(fresh),
                    ), clear="sale"):
                        st.rerun()
    if sales.empty:
        return
    ids = [text(value) for value in sales["venta_id"]]
    with st.expander("Etapa y recaudo de una venta"):
        with st.form("update-sale"):
            sale_id = st.selectbox("Venta", ids, format_func=lambda v: _sale_label(sales, v))
            stage = st.selectbox("Nueva etapa", SALE_STAGES)
            collected = st.number_input("Monto recaudado acumulado (COP)", min_value=0.0, step=10000.0)
            st.caption("No existe un registro de pagos/cuotas en el contrato: este valor acumulado es manual.")
            if st.form_submit_button("Guardar"):
                def update(frame):
                    changes = {"etapa_embudo": stage, "monto_recaudado_cop": collected}
                    current = frame[frame["venta_id"].map(text) == sale_id]
                    if stage.startswith(rules.CLOSING_STAGE_PREFIX) and not current.empty \
                            and not text(current.iloc[0]["fecha_cierre"]):
                        month = today().strftime("%Y-%m")
                        closed = frame[frame["fecha_cierre"].map(text).str.startswith(month)]
                        changes.update({"fecha_cierre": today().isoformat(), "orden_cierre_mes": len(closed) + 1})
                    return replace_values(frame, "venta_id", sale_id, changes)

                if _attempt(ctx, lambda: write_change(
                    ctx.store, user, "2_Clientes_Ventas", update, "actualizar venta", sale_id,
                    f"Etapa: {stage}", check=lambda sheets, fresh: auth.check_leader(fresh),
                )):
                    st.rerun()


def _safe_filename(name):
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "documento"
    return stem[-80:]


def _documents(ctx):
    data, user = ctx.data, ctx.user
    sales, docs = data["2_Clientes_Ventas"], data["4_Documentos_Venta"]
    st.caption("Los archivos se guardan en el repositorio PRIVADO de datos (carpeta documentos/); los "
               "metadatos, en 4_Documentos_Venta. Límite de 5 MB por archivo.")
    sale_ids = [text(value) for value in sales["venta_id"]]
    if sale_ids:
        with st.form(_form_key("doc")):
            sale_id = st.selectbox("Venta", sale_ids, format_func=lambda v: _sale_label(sales, v))
            doc_type = st.selectbox("Tipo de documento", DOCUMENT_TYPES)
            upload = st.file_uploader("Archivo", type=list(UPLOAD_EXTENSIONS))
            notes = st.text_input("Notas")
            if st.form_submit_button("Subir al repositorio privado"):
                if upload is None:
                    st.error("Selecciona un archivo.")
                else:
                    _store_new_document(ctx, sale_id, doc_type, upload.name, upload.getvalue(), notes)
    if docs.empty:
        st.caption("No hay documentos visibles para ti.")
        return
    labels = {text(row["doc_id"]): f"{text(row['nombre_archivo'])} · {text(row['doc_id'])}" for _, row in docs.iterrows()}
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
        edited = st.text_area("Contenido editable", value=content.decode("utf-8", errors="replace"),
                              height=300, key=f"edit-{doc_id}")
        if st.button("Guardar nueva versión", key=f"save-{doc_id}"):
            _update_text_document(ctx, doc_id, path, edited)
        _word_export(filename, edited)
    elif lowered.endswith(".docx"):
        _docx_preview(content)


def _store_new_document(ctx, sale_id, doc_type, original_name, content, notes):
    user = ctx.user
    doc_id = _pending_id("doc", "DOC")
    path = f"documentos/{sale_id}/{doc_id}__{_safe_filename(original_name)}"
    row = {
        "doc_id": doc_id, "venta_id": sale_id, "tipo_documento": doc_type,
        "nombre_archivo": original_name[:150], "ruta_repo_privado": path,
        "tamano_kb": max(1, ceil(len(content) / 1024)), "subido_por_id": user["id"],
        "fecha_subida": cot_now(), "notas": notes.strip()[:500],
    }
    # Orden deliberado: primero el archivo, luego sus metadatos. Si falla el segundo paso el
    # archivo queda huérfano pero el reintento (mismo doc_id) es idempotente. La autorización se
    # comprueba contra el workbook FRESCO antes de tocar el repositorio.
    try:
        _authorize_fresh(ctx, lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id))
        ctx.store.put_document(path, content)
    except (StoreError, auth.AccessError) as exc:
        st.error(f"No se pudo subir el archivo: {exc}")
        return
    if _attempt(ctx, lambda: write_change(
        ctx.store, user, "4_Documentos_Venta", lambda frame: append_unique(frame, "doc_id", row),
        "subir documento", doc_id, f"Tipo: {doc_type}; {row['tamano_kb']} KB",
        check=lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id),
    ), clear="doc"):
        st.success("Documento guardado en el repositorio privado.")
        st.rerun()
    else:
        st.warning("El archivo se subió pero sus metadatos no se guardaron; reintenta con el mismo archivo.")


def _update_text_document(ctx, doc_id, path, text_value):
    content = text_value.encode("utf-8")

    def check(sheets, fresh):
        auth.check_document_row(sheets, fresh, doc_id)

    try:
        _authorize_fresh(ctx, check)
        ctx.store.put_document(path, content, "Actualizar documento de venta", overwrite=True)
    except (StoreError, auth.AccessError) as exc:
        st.error(f"No se pudo guardar el documento: {exc}")
        return
    if _attempt(ctx, lambda: write_change(
        ctx.store, ctx.user, "4_Documentos_Venta",
        lambda frame: replace_values(frame, "doc_id", doc_id, {"tamano_kb": max(1, ceil(len(content) / 1024))}),
        "editar documento", doc_id, f"sha {git_blob_sha(content)[:8]}", check=check,
    )):
        st.session_state[f"_doc_{doc_id}"] = content
        st.success("Nueva versión guardada.")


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
    st.subheader("Google Docs y Sheets")
    if not ctx.config.google:
        st.info(ctx.config.google_issue or "Google Docs/Sheets está desactivado: configura la sección [google] en Secrets "
                "(OAuth, APIs activadas y permisos). Mientras tanto no se edita nada en Google.")
    if auth.is_leader(user):
        with st.form("link-google"):
            kind = st.selectbox("Tipo", ["docs", "sheets"])
            title = st.text_input("Título")
            url = st.text_input("Enlace de edición")
            sale_id = st.selectbox("Venta (opcional)", [""] + [text(v) for v in sales["venta_id"]],
                                   format_func=lambda v: _sale_label(sales, v))
            if st.form_submit_button("Vincular archivo"):
                try:
                    file_id = GoogleWorkspace.document_id(url) if kind == "docs" else GoogleWorkspace.spreadsheet_id(url)
                except StoreError as exc:
                    st.error(str(exc))
                else:
                    ws_id = _pending_id("ws", "GWS")
                    stamp = cot_now()
                    row = {
                        "ws_doc_id": ws_id, "tipo": kind, "titulo": (title.strip() or "Sin título")[:200],
                        "google_file_id": file_id, "url_edicion": url.strip(), "venta_id": sale_id,
                        "tarea_id": "", "creado_por_id": user["id"], "fecha_creacion": stamp,
                        "ultima_actualizacion": stamp,
                    }
                    if _attempt(ctx, lambda: write_change(
                        ctx.store, user, "5_Workspace_Google", lambda frame: append_unique(frame, "ws_doc_id", row),
                        "vincular Google", ws_id, f"Tipo: {kind}", check=lambda s, fresh: auth.check_leader(fresh),
                    ), clear="ws"):
                        st.rerun()
    if workspace.empty:
        st.caption("No hay archivos de Google vinculados visibles para ti.")
        return
    labels = {text(row["ws_doc_id"]): f"{text(row['titulo'])} ({text(row['tipo'])})" for _, row in workspace.iterrows()}
    ws_id = st.selectbox("Archivo vinculado", list(labels), format_func=labels.get)
    link = workspace[workspace["ws_doc_id"].map(text) == ws_id].iloc[0]
    if text(link["url_edicion"]):
        st.link_button("Abrir en Google", text(link["url_edicion"]))
    if not ctx.config.google:
        return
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
                title, body = google.read_doc(file_id)
                st.session_state[key] = body
            else:
                rows = google.read_sheet(file_id)
                st.session_state[key] = "\n".join("\t".join(str(c) for c in row) for row in rows)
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
        _attempt(ctx, lambda: write_audit(ctx.store, ctx.user, "5_Workspace_Google", "editar Google", ws_id, f"Tipo: {kind}"))
        st.success("Google confirmó la actualización.")
    st.caption("No es coedición en tiempo real: la app lee y reemplaza de forma explícita con una cuenta OAuth compartida.")


# --- Finanzas (solo líderes) -------------------------------------------------------------------

def _finance(ctx):
    data, user = ctx.data, ctx.user
    st.info("SAVA no factura ante la DIAN: complementa el facturador del cliente. Esta vista no calcula "
            "comisiones ni pagos: el contrato actual no tiene `vendedor_id` ni un registro de pagos/cuotas.")
    params = data["0_Parametros"]
    parameters = rules.read_parameters(params)
    missing = rules.missing_parameters(params)
    if missing:
        st.warning(f"Faltan {len(missing)} parámetros comerciales en 0_Parametros.")
        st.caption(", ".join(missing))
        if st.button("Cargar parámetros base (v%s)" % rules.PARAMETERS_VERSION):
            def update(frame):
                for key in missing:
                    value, description = rules.PARAMETER_DEFAULTS[key]
                    frame = append_unique(frame, "clave", {"clave": key, "valor": value, "descripcion": description})
                return frame
            if _attempt(ctx, lambda: write_change(
                ctx.store, user, "0_Parametros", update, "cargar parámetros", rules.PARAMETERS_VERSION,
                f"{len(missing)} parámetros", check=lambda sheets, fresh: auth.check_leader(fresh),
            )):
                st.rerun()
    else:
        st.caption(f"Parámetros versión {parameters.get('parametros.version', '?')}.")
    visible = params[~params["clave"].map(text).str.startswith(auth.GOAL_PREFIX)]
    if not visible.empty:
        _table(visible, ["clave", "valor", "descripcion"])
    alert = rules.threshold_alert(data["2_Clientes_Ventas"], parameters, today())
    st.subheader("Tope anual (alerta preventiva)")
    if alert is None:
        st.caption("Carga los parámetros del tope para calcular la alerta.")
    else:
        st.metric("Recaudado en el año", _cop(alert["recaudado_cop"]), f"{alert['porcentaje']} % de {_cop(alert['tope_cop'])}")
        st.progress(min(alert["porcentaje"] / 100, 1.0))
        if alert["nivel"] == "preventiva":
            st.warning("Alcanzaste el umbral preventivo del tope.")
        elif alert["nivel"] == "excedido":
            st.error("El recaudo alcanzó o superó el tope.")
    st.caption("Suma de monto_recaudado_cop del año según fecha_cierre (o fecha_creacion). Es una ayuda informativa, no asesoría tributaria.")


# --- Administración (solo líderes) -------------------------------------------------------------

def _admin(ctx):
    data, user = ctx.data, ctx.user
    users = data["1_Usuarios"]
    st.subheader("Equipo y accesos")
    team = users.drop(columns=["password_hash"]).copy()
    _table(team, list(team.columns))
    with st.expander("Agregar cuenta autorizada"):
        with st.form(_form_key("user")):
            name = st.text_input("Nombre completo")
            email = st.text_input("Correo OIDC (no se crean contraseñas)")
            role = st.selectbox("Rol", ROLES, index=1)
            area = st.text_input("Área")
            contract = st.text_input("Contrato CPS (opcional)")
            hours = st.number_input("Horas/mes base", min_value=0.0, max_value=300.0,
                                    value=float(to_number(rules.read_parameters(data["0_Parametros"]).get("contratista.horas_mes_base")) or 10.0))
            if st.form_submit_button("Agregar persona"):
                normalized = email.strip().lower()
                if not name.strip() or "@" not in normalized:
                    st.error("Indica nombre y un correo válido.")
                else:
                    user_id = _pending_id("user", "USR")

                    def add(frame):
                        if frame["correo"].map(lambda v: text(v).lower()).eq(normalized).any():
                            raise DataError("Ese correo ya está registrado.")
                        return append_unique(frame, "user_id", {
                            "user_id": user_id, "nombre_completo": name.strip()[:150], "contrato_cps": contract.strip()[:50],
                            "rol": role, "area": area.strip()[:100], "correo": normalized, "password_hash": "",
                            "horas_mes_base": hours, "activo": True,
                        })

                    if _attempt(ctx, lambda: write_change(
                        ctx.store, user, "1_Usuarios", add, "agregar usuario", user_id, f"Rol: {role}",
                        check=lambda sheets, fresh: auth.check_leader(fresh),
                    ), clear="user"):
                        st.rerun()
    others = users[users["user_id"].map(text) != user["id"]]
    if not others.empty:
        with st.expander("Activar o revocar acceso"):
            labels = {text(row["user_id"]): text(row["nombre_completo"]) for _, row in others.iterrows()}
            with st.form("toggle-access"):
                target = st.selectbox("Cuenta", list(labels), format_func=labels.get)
                active = st.checkbox("Cuenta activa", value=True)
                if st.form_submit_button("Guardar acceso") and _attempt(ctx, lambda: write_change(
                    ctx.store, user, "1_Usuarios",
                    lambda frame: replace_values(frame, "user_id", target, {"activo": bool(active)}),
                    "cambiar acceso", target, "Cuenta activada" if active else "Cuenta desactivada",
                    check=lambda sheets, fresh: auth.check_access_change(sheets, fresh, target, bool(active)),
                )):
                    st.rerun()
    st.subheader("Diagnóstico de datos")
    st.write(f"Contrato de datos: `{SCHEMA_VERSION}` · rama `{ctx.config.branch}` · archivo `{ctx.config.workbook_path}`")
    st.dataframe(pd.DataFrame(
        [{"Hoja": name, "Filas": len(frame)} for name, frame in data.items()]), hide_index=True)
    for warning in ctx.warnings:
        st.warning(warning)
    st.subheader("Respaldo")
    st.caption("El historial de Git NO es un respaldo suficiente. Descarga copias periódicas, guárdalas cifradas y prueba la restauración. "
               "El archivo contiene datos personales; la columna password_hash se exporta en blanco.")
    if st.button("Preparar copia de respaldo (.xlsx)"):
        if _attempt(ctx, lambda: write_audit(ctx.store, user, "7_Log_Trazabilidad", "exportar respaldo",
                                             "workbook", "Descarga de respaldo")):
            st.session_state["_backup_bytes"] = serialize_workbook(data)
    if "_backup_bytes" in st.session_state:
        st.download_button("Descargar respaldo", st.session_state["_backup_bytes"],
                           file_name=f"respaldo-sava-{today().isoformat()}.xlsx")
