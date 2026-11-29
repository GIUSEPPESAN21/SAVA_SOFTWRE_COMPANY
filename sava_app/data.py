import hashlib
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sava_app.auth import require_active_user
from sava_app.schema import ROLE_LEADER, text

COT = timezone(timedelta(hours=-5), "COT")  # Colombia no usa horario de verano.
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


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
    result = frame.reset_index(drop=True)
    result.loc[len(result)] = {column: row.get(column, "") for column in result.columns}
    return result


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


def audit_row(user_id, modulo, entity_id, action, detail, log_id, timestamp):
    return {
        "log_id": log_id, "timestamp_cot": timestamp, "usuario_id": user_id, "modulo": modulo,
        "entidad_id": entity_id, "accion": action, "detalle_cambio": safe_detail(detail),
        "correo_enviado": False, "destinatarios": "",
    }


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
        sheets["7_Log_Trazabilidad"] = append_unique(
            sheets["7_Log_Trazabilidad"], "log_id",
            audit_row(user["id"], sheet_name, entity_id, action, detail, log_id, timestamp),
        )
        return sheets

    return store.update_workbook(apply)


def write_audit(store, user, modulo, action, entity_id, detail):
    """Solo bitácora (p. ej. tras editar un Google Doc). No altera otras hojas."""
    log_id, timestamp = new_id("LOG"), cot_now()

    def apply(sheets):
        require_active_user(sheets["1_Usuarios"], user)
        sheets["7_Log_Trazabilidad"] = append_unique(
            sheets["7_Log_Trazabilidad"], "log_id",
            audit_row(user["id"], modulo, entity_id, action, detail, log_id, timestamp),
        )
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
        }
        sheets["1_Usuarios"] = append_unique(users, "user_id", row)
        sheets["7_Log_Trazabilidad"] = append_unique(
            sheets["7_Log_Trazabilidad"], "log_id",
            audit_row(user_id, "1_Usuarios", user_id, "registrar administrador",
                      "Alta inicial del administrador configurado", log_id, timestamp),
        )
        return sheets

    return store.update_workbook(apply)
