"""Gestión de personal para el perfil maestro: datos confidenciales cifrados, baja y eliminación.

* Datos confidenciales: un JSON cifrado por persona (``10_Personal_Confidencial``). Un Líder puede
  ver y editar los de todos; cada persona solo puede completar/editar los suyos. Cada lectura por un
  Líder queda en la bitácora (``ver datos confidenciales``).
* Baja: desactiva la cuenta (sin acceso), fecha de baja y traspaso de sus tareas abiertas.
* Eliminación definitiva: anonimiza la cuenta (nombre, correo, contrato, área, honorarios), borra sus
  datos confidenciales y metas, conserva IDs y registros financieros (liquidaciones, pagos, ventas) para
  no romper la contabilidad. IMPORTANTE: el historial de Git del repositorio privado conserva versiones
  anteriores; borrarlas del todo exige reescribir historia (procedimiento aparte, con respaldo).
"""
from sava_app import auth
from sava_app.crypto import CRYPTO_VERSION, decrypt_fields, encrypt_fields
from sava_app.data import DataError, append_unique, cot_now, replace_values, write_audit, write_multi
from sava_app.schema import SYSTEM_USER_ID, normalize_role, text, truthy, ROLE_LEADER

ERASED_NAME = "Persona eliminada"


def erased_email(user_id):
    return f"eliminado-{user_id.lower()}@sava.invalid"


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


def erase_user(store, user, target_id, reassign_to="", confirmation=""):
    """Eliminación definitiva = anonimización irreversible. Exige escribir ``ELIMINAR <id>``."""
    if confirmation.strip() != f"ELIMINAR {target_id}":
        raise DataError(f"Para confirmar escribe exactamente: ELIMINAR {target_id}")
    stamp = cot_now()[:10]

    def mutate(sheets, fresh_user):
        _check_target(sheets, fresh_user, target_id)
        _reassign_open_tasks(sheets, target_id, reassign_to)
        users = sheets["1_Usuarios"]
        existing_baja = text(users[users["user_id"].map(text) == target_id].iloc[0]["fecha_baja"])
        sheets["1_Usuarios"] = replace_values(users, "user_id", target_id, {
            "nombre_completo": ERASED_NAME, "contrato_cps": "", "area": "", "correo": erased_email(target_id),
            "password_hash": "", "horas_mes_base": "", "honorarios_mes_cop": "", "activo": False,
            "fecha_baja": existing_baja or stamp,
        })
        personal = sheets["10_Personal_Confidencial"]
        sheets["10_Personal_Confidencial"] = personal[personal["user_id"].map(text) != target_id].reset_index(drop=True)
        goals = sheets["9_Metas"]
        sheets["9_Metas"] = goals[goals["user_id"].map(text) != target_id].reset_index(drop=True)
        params = sheets["0_Parametros"]
        sheets["0_Parametros"] = params[~params["clave"].map(text).str.startswith(f"{auth.GOAL_PREFIX}{target_id}.")].reset_index(drop=True)

    return write_multi(store, user, mutate, "eliminar persona (anonimizar)", target_id,
                       "Cuenta anonimizada; datos confidenciales y metas borrados", modulo="1_Usuarios")
