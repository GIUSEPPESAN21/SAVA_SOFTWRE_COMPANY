"""Identidad, roles y autorización del lado servidor.

OIDC solo autentica. Quién es la persona, su rol y qué puede ver/escribir se decide aquí a
partir de la hoja ``1_Usuarios`` del workbook privado, nunca de datos enviados por el navegador.

Dos garantías:
* Lectura: ``scope_workbook`` devuelve únicamente las filas/columnas permitidas para ese
  usuario; las vistas no reciben nada más.
* Escritura: las funciones ``check_*`` se ejecutan sobre la versión FRESCA del workbook dentro
  de la escritura (usuario activo, rol vigente, propiedad de la fila), no sobre la caché de sesión.
"""
import pandas as pd

from sava_app.schema import (
    CLIENT_EVENT_TYPES,
    DOC_TEMPLATE,
    OUTREACH_SHEET,
    ROLE_LEADER,
    TEAM_EVENT_TYPES,
    filter_rows,
    normalize_role,
    text,
    truthy,
)


class AccessError(PermissionError):
    """La persona no tiene permiso para la operación solicitada."""


# Columnas de 2_Clientes_Ventas que una persona con rol Empleado puede ver (sin PII ni finanzas).
EMPLOYEE_SALE_COLUMNS = (
    "venta_id", "empresa_nombre", "ciudad", "segmento", "producto",  # sin etapa, valor ni vendedor: no ve el avance de otros
    "incluye_setup", "incluye_care",
)
# Columnas de 1_Usuarios visibles de otras personas para un Empleado (directorio mínimo).
DIRECTORY_COLUMNS = ("user_id", "nombre_completo", "area", "rol", "activo")
GOAL_PREFIX = "meta_personal."


def resolve_user(users, email, admin_email=""):
    """Devuelve (usuario|None, requiere_registro_admin).

    Lanza ValueError si el correo está duplicado o el rol configurado es inválido.
    """
    email = text(email).lower()
    if not email:
        return None, False
    matches = users[users["correo"].map(lambda value: text(value).lower()) == email]
    if len(matches) > 1:
        raise ValueError("La cuenta aparece más de una vez en la hoja de usuarios.")
    if matches.empty:
        return None, bool(email == text(admin_email).lower())
    row = matches.iloc[0]
    if not truthy(row["activo"]):
        return None, False
    role = normalize_role(row["rol"])
    if role is None:
        raise ValueError("El rol configurado no es válido.")
    return _user_dict(row, role), False


def require_active_user(users, user):
    """Re-autoriza contra la hoja fresca: debe seguir activa y conservar el mismo rol."""
    match = users[users["user_id"].map(text) == user["id"]]
    if len(match) != 1:
        raise AccessError("Tu cuenta ya no existe en el espacio de trabajo.")
    row = match.iloc[0]
    role = normalize_role(row["rol"])
    if not truthy(row["activo"]) or role is None:
        raise AccessError("Tu cuenta fue desactivada; se canceló el cambio.")
    if role != user["rol"] or text(row["correo"]).lower() != user["email"]:
        raise AccessError("Tu rol o correo cambió; vuelve a iniciar sesión para continuar.")
    return _user_dict(row, role)


def is_leader(user):
    return user.get("rol") == ROLE_LEADER


def _user_dict(row, role):
    return {
        "id": text(row["user_id"]),
        "nombre": text(row["nombre_completo"]),
        "email": text(row["correo"]).lower(),
        "rol": role,
        "area": text(row["area"]),
    }


# --- Lectura -----------------------------------------------------------------------------

def visible_tasks(tasks, user):
    if is_leader(user):
        return tasks.copy()
    mine = (tasks["asignado_a_id"].map(text) == user["id"]) | (tasks["creado_por_id"].map(text) == user["id"])
    return tasks[mine].copy()


def event_kind(event):
    """'privada', 'equipo' o 'cliente'. Un tipo desconocido se trata como privado (fail-closed)."""
    kind = text(event.get("tipo_evento", ""))
    if kind in TEAM_EVENT_TYPES:
        return "equipo"
    if kind in CLIENT_EVENT_TYPES:
        return "cliente"
    return "privada"  # incluye PRIVATE_EVENT_TYPE y cualquier valor no reconocido


def can_view_event(event, user, sale_ids=frozenset()):
    """Líderes, responsable y participantes invitados siempre; equipo para todo el personal activo;
    cliente si la venta está ligada a la persona (tarea o vendedor). Privadas: solo responsable,
    invitados (``participantes_ids``) y líderes."""
    if is_leader(user) or text(event.get("responsable_id", "")) == user["id"]:
        return True
    guests = {g.strip() for g in text(event.get("participantes_ids", "")).split(",") if g.strip()}
    if user["id"] in guests:
        return True
    kind = event_kind(event)
    if kind == "equipo":
        return True
    if kind == "cliente":
        return text(event.get("venta_id", "")) in sale_ids
    return False


def can_edit_task(task, user):
    return (
        is_leader(user)
        or text(task.get("asignado_a_id", "")) == user["id"]
        or text(task.get("creado_por_id", "")) == user["id"]
    )


def _sale_ids_of(tasks):
    return {text(value) for value in tasks["venta_id"] if text(value)}


EMPLOYEE_PARAM_PREFIXES = ("precio.", "comision.", "contratista.", "meta.", "meta_empresa.", "nfc.", "parametros.",
                           "empresa.contacto", "empresa.correo", "empresa.direccion", "empresa.pago", "empresa.iva")  # solo lo que necesitan sus propuestas


def _own_sale_ids(sales, user_id):
    return {text(s["venta_id"]) for _, s in sales.iterrows()
            if user_id in (text(s["vendedor_id"]), text(s["covendedor_id"]))}


def scope_workbook(workbook, user):
    """Copia del workbook restringida a lo que ``user`` puede ver. Nunca incluye password_hash."""
    users = workbook["1_Usuarios"].astype(object)  # object: permite enmascarar con "" sin error de dtype
    users["password_hash"] = ""
    if is_leader(user):
        scoped = {name: frame.copy() for name, frame in workbook.items()}
        scoped["1_Usuarios"] = users
        return scoped

    uid = user["id"]
    tasks = visible_tasks(workbook["3_Tareas"], user)
    all_sales = workbook["2_Clientes_Ventas"].astype(object)
    own_sales = _own_sale_ids(all_sales, uid)           # sus ventas: ve todo el prospecto
    task_sales = _sale_ids_of(tasks)                     # cliente de una tarea suya (instalar, demo): solo datos del cliente
    sale_ids = own_sales | task_sales
    own = users["user_id"].map(text) == uid
    directory = users.copy()
    for column in directory.columns:
        if column not in DIRECTORY_COLUMNS:
            directory.loc[~own, column] = ""
    sales = all_sales[all_sales["venta_id"].map(text).isin(sale_ids)].copy()
    reduced = ~sales["venta_id"].map(text).isin(own_sales)
    for column in sales.columns:
        if column not in EMPLOYEE_SALE_COLUMNS:
            sales.loc[reduced, column] = ""
    docs = workbook["4_Documentos_Venta"]
    docs = docs[docs["tipo_documento"].map(text) == DOC_TEMPLATE].copy()  # el equipo solo ve las plantillas de venta
    workspace = workbook["5_Workspace_Google"]
    workspace = workspace[
        (workspace["creado_por_id"].map(text) == uid)
        | (workspace["tarea_id"].map(text).isin({text(v) for v in tasks["tarea_id"]}))
    ].copy()
    events = workbook["6_Calendario_Eventos"]
    events = filter_rows(events, lambda row: can_view_event(row, user, sale_ids)).copy()
    params = workbook["0_Parametros"]
    keys = params["clave"].map(text)
    params = params[keys.str.startswith(f"{GOAL_PREFIX}{uid}.") | keys.str.startswith(EMPLOYEE_PARAM_PREFIXES)].copy()
    payments = workbook["8_Pagos"]
    payments = payments[payments["venta_id"].map(text).isin(own_sales)].copy()
    goals = workbook["9_Metas"]
    goals = goals[goals["user_id"].map(text) == uid].copy()
    personal = workbook["10_Personal_Confidencial"]
    personal = personal[personal["user_id"].map(text) == uid].copy()
    liquidations = workbook["12_Liquidaciones"]
    liquidations = liquidations[liquidations["user_id"].map(text) == uid].copy()
    outreach = workbook[OUTREACH_SHEET]
    outreach = outreach[outreach["responsable_id"].map(text) == uid].copy()  # solo los negocios que visitó esa persona
    return {
        "0_Parametros": params,
        "1_Usuarios": directory,
        "2_Clientes_Ventas": sales,
        "3_Tareas": tasks,
        "4_Documentos_Venta": docs,
        "5_Workspace_Google": workspace,
        "6_Calendario_Eventos": events,
        "7_Log_Trazabilidad": pd.DataFrame(columns=workbook["7_Log_Trazabilidad"].columns),
        "8_Pagos": payments,
        "9_Metas": goals,
        "10_Personal_Confidencial": personal,
        "11_Cierres_Mensuales": pd.DataFrame(columns=workbook["11_Cierres_Mensuales"].columns),
        "12_Liquidaciones": liquidations,
        OUTREACH_SHEET: outreach,
    }


# --- Escritura (se ejecutan sobre el workbook FRESCO, dentro de la escritura) --------------

def check_leader(user):
    if not is_leader(user):
        raise AccessError("Esta acción solo está disponible para personas con rol Líder.")


def accessible_sale_ids(sheets, user):
    if is_leader(user):
        return {text(value) for value in sheets["2_Clientes_Ventas"]["venta_id"]}
    return _sale_ids_of(visible_tasks(sheets["3_Tareas"], user)) | _own_sale_ids(sheets["2_Clientes_Ventas"], user["id"])


def check_sale_access(sheets, user, sale_id):
    if sale_id and sale_id not in accessible_sale_ids(sheets, user):
        raise AccessError("No tienes acceso a esa venta.")


def check_create_task(sheets, user, assignee_id, sale_id):
    users = sheets["1_Usuarios"]
    assignee = users[users["user_id"].map(text) == assignee_id]
    if assignee.empty or not truthy(assignee.iloc[0]["activo"]):
        raise AccessError("La persona asignada no existe o está inactiva.")
    if not is_leader(user) and assignee_id != user["id"]:
        raise AccessError("Solo una persona líder puede asignar tareas a otras personas.")
    check_sale_access(sheets, user, sale_id)


def check_edit_task(sheets, user, task_id, changes):
    tasks = sheets["3_Tareas"]
    match = tasks[tasks["tarea_id"].map(text) == task_id]
    if match.empty:
        raise AccessError("La tarea ya no existe.")
    if not can_edit_task(match.iloc[0], user):
        raise AccessError("No puedes modificar una tarea que no es tuya.")
    if "es_hora_extra" in changes and not is_leader(user):
        raise AccessError("Solo una persona líder autoriza horas extra.")
    if "asignado_a_id" in changes and not is_leader(user):
        raise AccessError("Solo una persona líder reasigna tareas.")


def check_event(sheets, user, responsable_id, sale_id):
    if not is_leader(user) and responsable_id != user["id"]:
        raise AccessError("Solo una persona líder puede agendar reuniones a nombre de otra persona.")
    check_sale_access(sheets, user, sale_id)


def check_edit_event(sheets, user, event_id):
    events = sheets["6_Calendario_Eventos"]
    match = events[events["evento_id"].map(text) == event_id]
    if match.empty:
        raise AccessError("La reunión ya no existe.")
    if not is_leader(user) and text(match.iloc[0]["responsable_id"]) != user["id"]:
        raise AccessError("Solo el responsable o una persona líder puede modificar la reunión.")


def check_edit_event_fields(sheets, user, event_id, changes):
    """El responsable edita su reunión (fecha, título, lugar, estado); tipo, responsable y venta los cambia la dirección."""
    check_edit_event(sheets, user, event_id)
    if not is_leader(user) and set(changes) & {"tipo_evento", "responsable_id", "venta_id"}:
        raise AccessError("Solo la dirección cambia el tipo, el responsable o la venta de una reunión.")


def check_edit_person(sheets, user, target_id, changes):
    """Solo la dirección edita personas; el correo debe ser válido y no repetirse (es con el que se inicia sesión)."""
    check_leader(user)
    if "correo" in changes:
        email = text(changes["correo"]).strip().lower()
        if "@" not in email or " " in email:
            raise AccessError("Escribe un correo válido.")
        users = sheets["1_Usuarios"]
        others = users[users["user_id"].map(text) != target_id]
        if others["correo"].map(lambda v: text(v).lower()).eq(email).any():
            raise AccessError("Ese correo ya está registrado en otra persona.")


def check_access_change(sheets, user, target_id, make_active):
    """Solo líderes; nadie se desactiva a sí mismo ni se deja el espacio sin un Líder activo."""
    check_leader(user)
    users = sheets["1_Usuarios"]
    target = users[users["user_id"].map(text) == target_id]
    if target.empty:
        raise AccessError("La cuenta ya no existe.")
    if not make_active:
        if target_id == user["id"]:
            raise AccessError("No puedes desactivar tu propia cuenta.")
        active_leaders = users[users["rol"].map(normalize_role).eq(ROLE_LEADER) & users["activo"].map(truthy)]
        if normalize_role(target.iloc[0]["rol"]) == ROLE_LEADER and len(active_leaders) <= 1:
            raise AccessError("No se puede desactivar a la última persona Líder activa.")


def check_delete_task(sheets, user, task_id):
    """La dirección elimina cualquier tarea; cada persona, las de su perfil (asignadas o creadas). Queda en la bitácora."""
    tasks = sheets["3_Tareas"]
    match = tasks[tasks["tarea_id"].map(text) == task_id]
    if match.empty:
        raise AccessError("La tarea ya no existe.")
    if not can_edit_task(match.iloc[0], user):
        raise AccessError("Solo puedes eliminar tareas de tu propio perfil.")


def check_own_goals(user, owner_id):
    if owner_id != user["id"]:
        raise AccessError("Solo puedes editar tus propias metas.")


def check_attach_document(sheets, user, sale_id):
    """Solo la dirección gestiona documentos (subir, generar, reemplazar)."""
    check_leader(user)
    if sale_id:
        check_sale_access(sheets, user, sale_id)


def check_document_access(document, user):
    if is_leader(user) or text(document.get("tipo_documento", "")) == DOC_TEMPLATE:
        return
    raise AccessError("No tienes acceso a este documento.")


def check_document_row(sheets, user, doc_id):
    docs = sheets["4_Documentos_Venta"]
    match = docs[docs["doc_id"].map(text) == doc_id]
    if match.empty:
        raise AccessError("El documento ya no existe.")
    check_document_access(match.iloc[0], user)


# --- Ventas, pagos y metas (modelo de negocio SAVA) ---------------------------------------

def check_create_sale(user, vendedor_id):
    """Cualquier contratista registra prospectos A SU NOMBRE (regla de comisión); el Líder, a nombre de cualquiera."""
    if not is_leader(user) and vendedor_id != user["id"]:
        raise AccessError("Solo puedes registrar prospectos a tu nombre.")


def check_edit_sale(sheets, user, sale_id, changes):
    """Líder: todo. Vendedor: solo sus ventas, sin cerrar (etapas 5+), sin cifras ni reasignar."""
    from sava_app.schema import CLOSED_STAGES
    if is_leader(user):
        return
    sales = sheets["2_Clientes_Ventas"]
    match = sales[sales["venta_id"].map(text) == sale_id]
    if match.empty:
        raise AccessError("La venta ya no existe.")
    row = match.iloc[0]
    if user["id"] not in (text(row["vendedor_id"]), text(row["covendedor_id"])):
        raise AccessError("Solo puedes modificar tus propios prospectos.")
    if text(row["etapa_embudo"]) in CLOSED_STAGES or text(changes.get("etapa_embudo", "")) in CLOSED_STAGES:
        raise AccessError("El cierre de una venta lo confirma una persona líder (los pagos van a la cuenta del CEO).")
    forbidden = {"vendedor_id", "covendedor_id", "monto_recaudado_cop", "fecha_cierre", "orden_cierre_mes", "valor_unico_cop", "valor_mensual_cop"}
    if forbidden & set(changes):
        raise AccessError("Ese dato solo lo modifica una persona líder.")


def check_outreach(sheets, user, prospect_id):
    """Fila fresca del negocio visitado; cada persona solo trabaja los suyos y la dirección, todos."""
    rows = sheets[OUTREACH_SHEET]
    match = rows[rows["prospecto_id"].map(text) == prospect_id]
    if match.empty:
        raise AccessError("Ese negocio ya no está en la lista.")
    if not is_leader(user) and text(match.iloc[0]["responsable_id"]) != user["id"]:
        raise AccessError("Solo puedes trabajar los negocios registrados a tu nombre.")
    return match.iloc[0]


def check_register_payment(user):
    check_leader(user)


def check_meta_write(sheets, user, owner_id, changes):
    if is_leader(user):
        return
    if owner_id != user["id"]:
        raise AccessError("Solo puedes reportar tus propias metas.")
    if set(changes) - {"logrado", "actualizado_en"}:
        raise AccessError("El objetivo de una meta lo define una persona líder.")
