import json
from datetime import datetime, timezone
from uuid import uuid4

import pandas as pd


def new_id(prefix):
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def append_row(frame, row):
    result = frame.copy()
    result.loc[len(result)] = {column: row.get(column, "") for column in result.columns}
    return result


def write_change(store, user, sheet_name, update, action, entity_id, detail):
    timestamp = utc_now()

    def apply(sheets):
        sheets[sheet_name] = update(sheets[sheet_name])
        append_audit(sheets, user, action, sheet_name, entity_id, detail, timestamp)
        return sheets

    store.update_workbook(apply)


def write_audit(store, user, action, entity, entity_id, detail):
    timestamp = utc_now()

    def apply(sheets):
        append_audit(sheets, user, action, entity, entity_id, detail, timestamp)
        return sheets

    store.update_workbook(apply)


def append_audit(sheets, user, action, entity, entity_id, detail, timestamp):
    log_row = {
        "log_id": new_id("LOG"),
        "actor": user["id"],
        "accion": action,
        "entidad": entity,
        "entidad_id": entity_id,
        "fecha": timestamp,
        "detalle": detail,
    }
    sheets["7_Log_Trazabilidad"] = append_row(sheets["7_Log_Trazabilidad"], log_row)


def parse_goals(value):
    try:
        goals = json.loads(str(value or "[]"))
        return [str(item) for item in goals if str(item).strip()]
    except (TypeError, ValueError):
        return []
