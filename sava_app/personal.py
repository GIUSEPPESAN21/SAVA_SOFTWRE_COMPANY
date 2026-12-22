"""Gestión de personal para el perfil maestro: datos confidenciales cifrados, baja y eliminación.

* Datos confidenciales: un JSON cifrado por persona (``10_Personal_Confidencial``). Un Líder puede
  ver y editar los de todos; cada persona solo puede completar/editar los suyos. Cada lectura por un
  Líder queda en la bitácora (``ver datos confidenciales``).
* Baja: desactiva la cuenta (sin acceso), fecha de baja y traspaso de sus tareas abiertas.
* Eliminación: la persona sale de todas las hojas. Lo que tenía abierto (tareas, prospectos, reuniones futuras, negocios
  visitados) pasa a quien se indique; lo ya terminado queda a nombre de la dirección, así los totales no cambian y no se le
  suman comisiones ni horas a otro contratista. Sus metas, datos confidenciales y liquidaciones pagadas se borran. No se puede
  eliminar a alguien con una liquidación sin pagar. La bitácora conserva solo su código (borrar filas rompería la cadena de
  hashes) y el historial de Git del repositorio privado conserva versiones anteriores.
"""
import json

from sava_app import auth
from sava_app.crypto import CRYPTO_VERSION, decrypt_fields, encrypt_fields
from sava_app.data import DataError, append_unique, cot_now, replace_values, write_audit, write_multi
from sava_app.schema import (
    CLOSED_STAGES, OUTREACH_SHEET, ROLE_LEADER, SYSTEM_USER_ID, _FOREIGN_KEYS, normalize_role, text, truthy,
)

def check_personal_write(sheets, user, target_id):
    users = sheets["1_Usuarios"]
    if not (users["user_id"].map(text) == target_id).any():
        raise auth.AccessError("La persona ya no existe.")
    if not auth.is_leader(user) and target_id != user["id"]:
        raise auth.AccessError("Solo puedes completar tus propios datos confidenciales.")


def save_personal(store, user, key, target_id, fields):
    """Cifra y guarda los datos confidenciales de ``target_id`` (alta o reemplazo)."""
    token = encrypt_fields(key, fields)  # falla antes de tocar nada si no hay clave
    stamp = cot_now()

    def mutate(sheets, fresh_user):
        row = {"user_id": target_id, "datos_cifrados": token, "version_cifrado": CRYPTO_VERSION,
               "actualizado_por_id": fresh_user["id"], "actualizado_en": stamp}
        frame = sheets["10_Personal_Confidencial"]
        if (frame["user_id"].map(text) == target_id).any():
            sheets["10_Personal_Confidencial"] = replace_values(frame, "user_id", target_id, {
                k: v for k, v in row.items() if k != "user_id"})
        else:
            sheets["10_Personal_Confidencial"] = append_unique(frame, "user_id", row)

    return write_multi(store, user, mutate, "guardar datos confidenciales", target_id,
                       "Datos confidenciales cifrados actualizados", modulo="10_Personal_Confidencial",
                       check=lambda sheets, fresh: check_personal_write(sheets, fresh, target_id))


def read_personal(workbook, key, previous, target_id, viewer):
    """Descifra los datos de ``target_id`` si ``viewer`` está autorizado. {} si no hay registro."""
    if not auth.is_leader(viewer) and target_id != viewer["id"]:
        raise auth.AccessError("No tienes acceso a esos datos confidenciales.")
    frame = workbook["10_Personal_Confidencial"]
    match = frame[frame["user_id"].map(text) == target_id]
    if match.empty:
        return {}
    return decrypt_fields(key, match.iloc[0]["datos_cifrados"], previous)


def log_personal_view(store, user, target_id):
    """Deja constancia de que ``user`` abrió los datos confidenciales de ``target_id`` (solo si no es él mismo)."""
    if user["id"] != target_id:
        write_audit(store, user, "10_Personal_Confidencial", "ver datos confidenciales", target_id,
                    "Consulta de datos confidenciales")


def _check_target(sheets, user, target_id, allow_self=False):
    auth.check_leader(user)
    users = sheets["1_Usuarios"]
    match = users[users["user_id"].map(text) == target_id]
    if match.empty:
        raise auth.AccessError("La cuenta ya no existe.")
    if target_id == SYSTEM_USER_ID or (target_id == user["id"] and not allow_self):
        raise auth.AccessError("No puedes dar de baja ni eliminar tu propia cuenta.")
    row = match.iloc[0]
    if normalize_role(row["rol"]) == ROLE_LEADER and truthy(row["activo"]):
        active_leaders = users[users["rol"].map(normalize_role).eq(ROLE_LEADER) & users["activo"].map(truthy)]
        if len(active_leaders) <= 1:
            raise auth.AccessError("No se puede dar de baja a la última persona Líder activa.")
    return row


def _reassign_open_tasks(sheets, target_id, reassign_to):
    tasks = sheets["3_Tareas"]
    open_mine = (tasks["asignado_a_id"].map(text) == target_id) & (tasks["estado"].map(text) != "Completada")
    if not open_mine.any():
        return 0
    users = sheets["1_Usuarios"]
    receiver = users[(users["user_id"].map(text) == reassign_to) & users["activo"].map(truthy)]
    if not reassign_to or reassign_to == target_id or receiver.empty:
        raise DataError("Indica una persona activa para recibir las tareas abiertas.")
    tasks = tasks.astype(object)
    tasks.loc[open_mine, "asignado_a_id"] = reassign_to
    sheets["3_Tareas"] = tasks
    return int(open_mine.sum())


def deactivate_user(store, user, target_id, reassign_to=""):
    """Baja: sin acceso, con fecha de baja y tareas abiertas traspasadas."""
    stamp = cot_now()[:10]

    def mutate(sheets, fresh_user):
        _check_target(sheets, fresh_user, target_id)
        _reassign_open_tasks(sheets, target_id, reassign_to)
        sheets["1_Usuarios"] = replace_values(sheets["1_Usuarios"], "user_id", target_id,
                                              {"activo": False, "fecha_baja": stamp})

    return write_multi(store, user, mutate, "dar de baja", target_id, "Cuenta desactivada con fecha de baja",
                       modulo="1_Usuarios")


def reactivate_user(store, user, target_id):
    def mutate(sheets, fresh_user):
        auth.check_leader(fresh_user)
        sheets["1_Usuarios"] = replace_values(sheets["1_Usuarios"], "user_id", target_id,
                                              {"activo": True, "fecha_baja": ""})

    return write_multi(store, user, mutate, "reactivar cuenta", target_id, "Cuenta reactivada", modulo="1_Usuarios")


def _open_work(sheets, target_id, today):
    """Máscaras de lo que la persona tiene abierto, por hoja y columna: es lo que hay que entregarle a alguien."""
    tasks, sales = sheets["3_Tareas"], sheets["2_Clientes_Ventas"]
    events, outreach = sheets["6_Calendario_Eventos"], sheets[OUTREACH_SHEET]
    live_sale = ~sales["etapa_embudo"].map(text).isin(CLOSED_STAGES + ("Perdido",)).astype(bool)
    return {
        ("3_Tareas", "asignado_a_id"): (tasks["asignado_a_id"].map(text) == target_id) & (tasks["estado"].map(text) != "Completada"),
        ("2_Clientes_Ventas", "vendedor_id"): (sales["vendedor_id"].map(text) == target_id) & live_sale,
        ("6_Calendario_Eventos", "responsable_id"): (events["responsable_id"].map(text) == target_id)
        & (events["estado"].map(text) == "Programada") & (events["fecha_inicio_iso"].map(lambda v: text(v)[:10]) >= today),
        (OUTREACH_SHEET, "responsable_id"): outreach["responsable_id"].map(text) == target_id,
    }


def open_work_count(sheets, target_id):
    """Cuántas cosas abiertas tiene la persona (si es 0, no hace falta elegir quién las recibe)."""
    return sum(int(mask.sum()) for mask in _open_work(sheets, target_id, cot_now()[:10]).values())


def _assign(sheets, sheet, column, mask, user_id):
    if mask.any():
        frame = sheets[sheet].astype(object)
        frame.loc[mask, column] = user_id
        sheets[sheet] = frame


def _without_seller(value, target_id):
    """Plan de la meta de la empresa (JSON): las ventas de esa persona quedan sin asignar."""
    try:
        plan = json.loads(value)
        items = plan["items"]
    except (TypeError, ValueError, KeyError):
        return value
    if not any(item.get("vendedor_id") == target_id for item in items):
        return value
    plan["items"] = [item | {"vendedor_id": ""} if item.get("vendedor_id") == target_id else item for item in items]
    return json.dumps(plan, ensure_ascii=False)


def remove_person(sheets, target_id, heir_id, leader_id):
    """Saca a ``target_id`` de todas las hojas (menos la bitácora). Función pura sobre ``sheets``."""
    unpaid = sheets["12_Liquidaciones"]
    if ((unpaid["user_id"].map(text) == target_id) & (unpaid["estado"].map(text) != "Pagada")).any():
        raise DataError("Tiene una liquidación sin pagar. Márcala como pagada en Finanzas y vuelve a intentarlo.")
    pending = _open_work(sheets, target_id, cot_now()[:10])
    if any(mask.any() for mask in pending.values()):
        users = sheets["1_Usuarios"]
        receiver = users[(users["user_id"].map(text) == heir_id) & users["activo"].map(truthy)]
        if not heir_id or heir_id == target_id or receiver.empty:
            raise DataError("Elige a una persona activa para recibir su trabajo abierto.")
        for (sheet, column), mask in pending.items():
            _assign(sheets, sheet, column, mask, heir_id)
    for sheet in ("9_Metas", "10_Personal_Confidencial", "12_Liquidaciones", "1_Usuarios"):
        frame = sheets[sheet]
        sheets[sheet] = frame[frame["user_id"].map(text) != target_id].reset_index(drop=True)
    for sheet, column, parent, _ in _FOREIGN_KEYS:  # lo terminado y lo que registró queda a nombre de la dirección
        if parent == "1_Usuarios":
            _assign(sheets, sheet, column, sheets[sheet][column].map(text) == target_id, leader_id)
    events = sheets["6_Calendario_Eventos"]
    invited = events["participantes_ids"].map(lambda v: target_id in [g.strip() for g in text(v).split(",")]).astype(bool)
    if invited.any():
        events = events.astype(object)
        events.loc[invited, "participantes_ids"] = events.loc[invited, "participantes_ids"].map(
            lambda v: ",".join(g.strip() for g in text(v).split(",") if g.strip() and g.strip() != target_id))
        sheets["6_Calendario_Eventos"] = events
    params = sheets["0_Parametros"]
    keys = params["clave"].map(text)
    params = params[~keys.str.startswith(f"{auth.GOAL_PREFIX}{target_id}.")].reset_index(drop=True).astype(object)
    plans = params["clave"].map(text).str.startswith("meta_empresa.")
    if plans.any():
        params.loc[plans, "valor"] = params.loc[plans, "valor"].map(lambda v: _without_seller(v, target_id))
    sheets["0_Parametros"] = params


def erase_user(store, user, target_id, reassign_to=""):
    """Elimina a la persona de todo el programa, en un solo guardado. La interfaz pide confirmación antes."""
    def mutate(sheets, fresh_user):
        _check_target(sheets, fresh_user, target_id)
        remove_person(sheets, target_id, reassign_to, fresh_user["id"])

    return write_multi(store, user, mutate, "eliminar persona", target_id, "Cuenta eliminada de todas las hojas",
                       modulo="1_Usuarios")
