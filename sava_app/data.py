import hashlib
import re
from datetime import datetime
from uuid import uuid4

from sava_app.auth import require_active_user
from sava_app.schema import COT, ROLE_LEADER, SYSTEM_USER_ID, text

_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_SEP = "\x1f"


class DataError(RuntimeError):
    """Error de datos recuperable (registro inexistente, etc.)."""


def new_id(prefix):
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def stable_user_id(email):
    """ID determinista por correo: reintentar el alta del administrador no crea duplicados."""
    digest = hashlib.sha256(text(email).lower().encode("utf-8")).hexdigest()[:12].upper()
    return f"USR-{digest}"


def cot_now():
    return datetime.now(COT).isoformat(timespec="seconds")


def safe_detail(value, limit=300):
    """Texto para la bitácora: sin correos, sin saltos de línea y acotado."""
    cleaned = _EMAIL.sub("[correo]", " ".join(str(value or "").split()))
    return cleaned[:limit]


def _mask(frame, key, identifier):
    return frame[key].map(text) == str(identifier)


def append_unique(frame, key, row):
    """Agrega ``row`` salvo que su ``key`` ya exista: reaplicar tras un conflicto no duplica."""
    identifier = text(row.get(key))
    if identifier and _mask(frame, key, identifier).any():
        return frame
    # reset_index: ``loc[len(frame)]`` sobrescribiría una fila existente si el índice tiene huecos
    # (p. ej. tras filtrar); con un índice contiguo siempre se añade al final.
    result = frame.reset_index(drop=True).astype(object)  # object: admite "" en columnas numéricas
    result.loc[len(result)] = {column: row.get(column, "") for column in result.columns}
    return result.astype(object)  # pandas 3 puede re-inferir `str` al ampliar; se mantiene object


def replace_values(frame, key, identifier, values):
    result = frame.copy()
    mask = _mask(result, key, identifier)
    if not mask.any():
        raise DataError(f"El registro {identifier} ya no existe.")
    for column, value in values.items():
        if column not in result.columns:
            raise DataError(f"Columna no reconocida: {column}.")
        result[column] = result[column].astype(object)
        result.loc[mask, column] = value
    return result


def upsert_row(frame, key, identifier, row):
    if _mask(frame, key, identifier).any():
        return replace_values(frame, key, identifier, {k: v for k, v in row.items() if k != key})
    return append_unique(frame, key, row)


# --- Bitácora con cadena de hashes (evidencia de alteración; NO es inmutable) -----------------

def log_hash(previous, row):
    fields = [previous] + [text(row.get(column)) for column in (
        "log_id", "timestamp_cot", "usuario_id", "modulo", "entidad_id", "accion", "detalle_cambio",
        "correo_enviado", "destinatarios")]
    return hashlib.sha256(_SEP.join(fields).encode("utf-8")).hexdigest()


def chain_anchor(sheets):
    """Hash previo para la próxima fila: el de la última fila, o el ancla del último cierre mensual."""
    log = sheets["7_Log_Trazabilidad"]
    hashes = [text(value) for value in log["integridad_hash"] if text(value)]
    if hashes:
        return hashes[-1]
    closes = sheets["11_Cierres_Mensuales"]
    anchors = [text(value) for value in closes.sort_values("periodo")["hash_log_final"] if text(value)]
    return anchors[-1] if anchors else ""


def verify_log_chain(workbook, anchor=None):
    """(ok, filas_verificadas, mensaje). Las filas previas a la cadena (sin hash) se omiten."""
    log = workbook["7_Log_Trazabilidad"].reset_index(drop=True)
    if anchor is None:
        closes = workbook["11_Cierres_Mensuales"].sort_values("periodo")
        anchors = [text(v) for v in closes["hash_log_final"] if text(v)]
        anchor = anchors[-1] if anchors else ""
    previous, verified, started = anchor, 0, False
    for index, row in log.iterrows():
        stored = text(row["integridad_hash"])
        if not stored:
            if started:
                return False, verified, f"La fila {index + 2} perdió su hash: la bitácora fue alterada."
            continue
        started = True
        if stored != log_hash(previous, row):
            return False, verified, f"La fila {index + 2} (log {text(row['log_id'])}) no coincide con la cadena."
        previous, verified = stored, verified + 1
    return True, verified, "Cadena íntegra."


def append_audit(sheets, user_id, modulo, entity_id, action, detail, log_id, timestamp):
    """Agrega una fila de bitácora encadenada (idempotente por ``log_id``)."""
    log = sheets["7_Log_Trazabilidad"]
    if _mask(log, "log_id", log_id).any():
        return
    row = {
        "log_id": log_id, "timestamp_cot": timestamp, "usuario_id": user_id, "modulo": modulo,
        "entidad_id": entity_id, "accion": action, "detalle_cambio": safe_detail(detail),
        "correo_enviado": False, "destinatarios": "",
    }
    row["integridad_hash"] = log_hash(chain_anchor(sheets), row)
    sheets["7_Log_Trazabilidad"] = append_unique(log, "log_id", row)


def write_change(store, user, sheet_name, update, action, entity_id, detail, check=None):
    """Aplica ``update`` y la fila de bitácora en un único commit.

    * El ``log_id`` y la marca de tiempo se fijan antes de escribir, de modo que reaplicar la
      escritura tras un 409 o un timeout no duplica filas (idempotencia).
    * Se re-autoriza contra el workbook FRESCO: ``require_active_user`` y ``check``.
    """
    log_id, timestamp = new_id("LOG"), cot_now()

    def apply(sheets):
        fresh_user = require_active_user(sheets["1_Usuarios"], user)
        if check is not None:
            check(sheets, fresh_user)
        sheets[sheet_name] = update(sheets[sheet_name])
        append_audit(sheets, user["id"], sheet_name, entity_id, action, detail, log_id, timestamp)
        return sheets

    return store.update_workbook(apply)


def write_multi(store, user, mutate, action, entity_id, detail, modulo="varios", check=None):
    """Como write_change, pero ``mutate(sheets, fresh_user)`` puede tocar varias hojas en un commit."""
    log_id, timestamp = new_id("LOG"), cot_now()

    def apply(sheets):
        fresh_user = user if user.get("system") else require_active_user(sheets["1_Usuarios"], user)
        if check is not None:
            check(sheets, fresh_user)
        mutate(sheets, fresh_user)
        append_audit(sheets, user["id"], modulo, entity_id, action, detail, log_id, timestamp)
        return sheets

    return store.update_workbook(apply)


def write_audit(store, user, modulo, action, entity_id, detail):
    """Solo bitácora (p. ej. tras editar un Google Doc o ver datos confidenciales)."""
    log_id, timestamp = new_id("LOG"), cot_now()

    def apply(sheets):
        require_active_user(sheets["1_Usuarios"], user)
        append_audit(sheets, user["id"], modulo, entity_id, action, detail, log_id, timestamp)
        return sheets

    return store.update_workbook(apply)


def bootstrap_admin(store, admin_email, identity_email, display_name):
    """Registra la primera persona Líder. Solo procede si el correo coincide con el administrador
    configurado en Secrets; es idempotente y también se valida contra el workbook fresco."""
    admin_email, identity_email = text(admin_email).lower(), text(identity_email).lower()
    if not admin_email or identity_email != admin_email:
        raise DataError("Solo el administrador configurado puede registrar la primera cuenta.")
    user_id = stable_user_id(identity_email)
    log_id, timestamp = new_id("LOG"), cot_now()

    def apply(sheets):
        users = sheets["1_Usuarios"]
        if users["correo"].map(lambda value: text(value).lower()).eq(identity_email).any():
            return sheets
        row = {
            "user_id": user_id, "nombre_completo": text(display_name) or identity_email.split("@")[0],
            "contrato_cps": "", "rol": ROLE_LEADER, "area": "", "correo": identity_email,
            "password_hash": "", "horas_mes_base": "", "activo": True,
            "honorarios_mes_cop": "", "fecha_inicio": timestamp[:10], "fecha_baja": "",
        }
        sheets["1_Usuarios"] = append_unique(users, "user_id", row)
        append_audit(sheets, user_id, "1_Usuarios", user_id, "registrar administrador",
                     "Alta inicial del administrador configurado", log_id, timestamp)
        return sheets

    return store.update_workbook(apply)


def migration_audit(sheets, from_version, to_version):
    """Fila de bitácora de una migración de esquema (actor SISTEMA)."""
    append_audit(sheets, SYSTEM_USER_ID, "esquema", to_version, "migrar esquema",
                 f"{from_version} -> {to_version}", new_id("LOG"), cot_now())
