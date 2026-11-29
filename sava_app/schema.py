import re
from datetime import datetime
from io import BytesIO
from math import isfinite

import pandas as pd


SHEET_SCHEMAS = {
    "0_Parametros": ["clave", "valor"],
    "1_Usuarios": ["usuario_id", "nombre", "email", "rol", "activo", "metas_json"],
    "2_Clientes_Ventas": [
        "cliente_id", "nombre", "correo", "estado", "objetivo", "fecha_objetivo", "notas"
    ],
    "3_Tareas": [
        "tarea_id", "titulo", "descripcion", "asignado_a", "cliente_id", "estado",
        "prioridad", "progreso", "fecha_limite", "creado_por", "actualizado_en"
    ],
    "4_Documentos_Venta": [
        "documento_id", "cliente_id", "nombre", "tipo", "contenido_texto",
        "actualizado_por", "actualizado_en"
    ],
    "5_Workspace_Google": [
        "workspace_id", "usuario_id", "cliente_id", "google_doc_url", "google_sheet_url",
        "actualizado_en"
    ],
    "6_Calendario_Eventos": [
        "evento_id", "titulo", "tipo", "cliente_id", "inicio", "fin", "participantes",
        "notas", "privado", "creado_por"
    ],
    "7_Log_Trazabilidad": [
        "log_id", "actor", "accion", "entidad", "entidad_id", "fecha", "detalle"
    ],
}


def create_empty_workbook():
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for sheet_name, columns in SHEET_SCHEMAS.items():
            pd.DataFrame(columns=columns).to_excel(writer, sheet_name=sheet_name, index=False)
    output.seek(0)
    return output.getvalue()


def load_workbook_bytes(content):
    source = BytesIO(content)
    try:
        return pd.read_excel(source, sheet_name=None, dtype=object, engine="openpyxl")
    except Exception as exc:
        raise ValueError(f"No se pudo leer el archivo Excel: {exc}") from exc


def serialize_workbook(workbook):
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        for sheet_name, columns in SHEET_SCHEMAS.items():
            frame = workbook.get(sheet_name, pd.DataFrame(columns=columns)).copy()
            frame = frame.reindex(columns=columns)
            frame.to_excel(writer, sheet_name=sheet_name, index=False)
    return output.getvalue()


def validate_workbook(workbook):
    actual_sheets = set(workbook)
    expected_sheets = set(SHEET_SCHEMAS)
    if actual_sheets != expected_sheets:
        missing = sorted(expected_sheets - actual_sheets)
        extra = sorted(actual_sheets - expected_sheets)
        raise ValueError(f"Hojas faltantes: {missing or 'ninguna'}; hojas no reconocidas: {extra or 'ninguna'}.")
    for sheet_name, expected_columns in SHEET_SCHEMAS.items():
        actual_columns = list(workbook[sheet_name].columns)
        if actual_columns != expected_columns:
            raise ValueError(
                f"{sheet_name}: encabezados esperados {expected_columns}; recibidos {actual_columns}."
            )
    required_fields = {
        "0_Parametros": ("clave", "valor"),
        "1_Usuarios": ("usuario_id", "nombre", "email", "rol", "activo"),
        "2_Clientes_Ventas": ("cliente_id", "nombre", "estado"),
        "3_Tareas": (
            "tarea_id", "titulo", "asignado_a", "estado", "prioridad", "progreso", "creado_por"
        ),
        "4_Documentos_Venta": (
            "documento_id", "cliente_id", "nombre", "actualizado_por", "actualizado_en"
        ),
        "5_Workspace_Google": ("workspace_id", "usuario_id", "cliente_id"),
        "6_Calendario_Eventos": ("evento_id", "titulo", "tipo", "inicio", "fin", "creado_por"),
        "7_Log_Trazabilidad": ("log_id", "actor", "accion", "entidad", "entidad_id", "fecha"),
    }
    for sheet_name, columns in required_fields.items():
        for index, row in workbook[sheet_name].iterrows():
            for column in columns:
                if _missing(row[column]) or not str(row[column]).strip():
                    raise ValueError(f"{sheet_name}, fila {index + 2}: {column} es obligatorio.")

    identifier_columns = {
        "1_Usuarios": ("usuario_id",),
        "2_Clientes_Ventas": ("cliente_id",),
        "3_Tareas": ("tarea_id", "asignado_a", "creado_por"),
        "4_Documentos_Venta": ("documento_id", "cliente_id", "actualizado_por"),
        "5_Workspace_Google": ("workspace_id", "usuario_id", "cliente_id"),
        "6_Calendario_Eventos": ("evento_id", "creado_por"),
        "7_Log_Trazabilidad": ("log_id", "actor", "entidad_id"),
    }
    for sheet_name, columns in identifier_columns.items():
        for column in columns:
            _validate_identifiers(workbook[sheet_name], column, sheet_name)

    users_frame = workbook["1_Usuarios"]
    for _, user in users_frame.iterrows():
        if str(user["rol"]) not in ("lider", "empleado"):
            raise ValueError(f"1_Usuarios: rol no reconocido para {user['usuario_id']}.")
        email = str(user["email"]).strip()
        if "@" not in email or any(character.isspace() for character in email):
            raise ValueError(f"1_Usuarios: correo no válido para {user['usuario_id']}.")
        active = str(user["activo"]).strip().lower()
        if active not in ("true", "false", "1", "0"):
            raise ValueError(f"1_Usuarios: estado de acceso no válido para {user['usuario_id']}.")
    email_values = users_frame["email"].fillna("").astype(str).str.strip().str.lower()
    if email_values[email_values.duplicated()].any():
        raise ValueError("1_Usuarios: correos duplicados sin distinguir mayúsculas.")

    unique_keys = {
        "0_Parametros": ("clave",),
        "1_Usuarios": ("usuario_id", "email"),
        "2_Clientes_Ventas": ("cliente_id",),
        "3_Tareas": ("tarea_id",),
        "4_Documentos_Venta": ("documento_id",),
        "5_Workspace_Google": ("workspace_id", "cliente_id"),
        "6_Calendario_Eventos": ("evento_id",),
        "7_Log_Trazabilidad": ("log_id",),
    }
    for sheet_name, columns in unique_keys.items():
        for column in columns:
            _validate_unique(workbook[sheet_name], column, sheet_name)

    users = set(workbook["1_Usuarios"]["usuario_id"].dropna().astype(str))
    clients = set(workbook["2_Clientes_Ventas"]["cliente_id"].dropna().astype(str))
    for sheet_name, column, valid_values in (
        ("3_Tareas", "asignado_a", users),
        ("3_Tareas", "creado_por", users),
        ("3_Tareas", "cliente_id", clients),
        ("4_Documentos_Venta", "cliente_id", clients),
        ("4_Documentos_Venta", "actualizado_por", users),
        ("5_Workspace_Google", "usuario_id", users),
        ("5_Workspace_Google", "cliente_id", clients),
        ("6_Calendario_Eventos", "cliente_id", clients),
        ("6_Calendario_Eventos", "creado_por", users),
        ("7_Log_Trazabilidad", "actor", users),
    ):
        _validate_foreign_keys(workbook[sheet_name], column, valid_values, sheet_name)
    tasks = workbook["3_Tareas"]
    allowed_states = {"Pendiente", "En progreso", "En revisión", "Completada"}
    allowed_priorities = {"Baja", "Media", "Alta", "Urgente"}
    for _, task in tasks.iterrows():
        state = str(task["estado"] or "").strip()
        if state and state not in allowed_states:
            raise ValueError(f"3_Tareas: etapa no reconocida: {state}.")
        if str(task["prioridad"]).strip() not in allowed_priorities:
            raise ValueError(f"3_Tareas: prioridad no reconocida para {task['tarea_id']}.")
        try:
            progress = float(task["progreso"]) if str(task["progreso"]).strip() else 0
        except (TypeError, ValueError) as exc:
            raise ValueError("3_Tareas: progreso debe ser un número entre 0 y 100.") from exc
        if not isfinite(progress) or progress < 0 or progress > 100:
            raise ValueError("3_Tareas: progreso debe estar entre 0 y 100.")
    for _, document in workbook["4_Documentos_Venta"].iterrows():
        if len(str(document["contenido_texto"])) > 30000:
            raise ValueError(f"4_Documentos_Venta: el documento {document['documento_id']} excede 30.000 caracteres.")
    for _, event in workbook["6_Calendario_Eventos"].iterrows():
        private_value = str(event["privado"]).strip().lower()
        if private_value not in ("true", "false", "1", "0"):
            raise ValueError(f"6_Calendario_Eventos: privacidad no válida para {event['evento_id']}.")
        try:
            start = datetime.fromisoformat(str(event["inicio"]))
            end = datetime.fromisoformat(str(event["fin"]))
        except ValueError as exc:
            raise ValueError(f"6_Calendario_Eventos: fechas no válidas para {event['evento_id']}.") from exc
        if end <= start:
            raise ValueError(f"6_Calendario_Eventos: la finalización debe ser posterior al inicio ({event['evento_id']}).")


def _validate_unique(frame, column, sheet_name):
    values = frame[column].dropna().astype(str).str.strip()
    values = values[values != ""]
    duplicates = values[values.duplicated()].unique().tolist()
    if duplicates:
        raise ValueError(f"{sheet_name}: valores duplicados en {column}: {duplicates[:5]}.")


def _validate_foreign_keys(frame, column, valid_values, sheet_name):
    invalid = {
        value.strip()
        for value in frame[column].dropna().astype(str)
        if value.strip() and value.strip() not in valid_values
    }
    if invalid:
        raise ValueError(f"{sheet_name}: referencias no válidas en {column}: {sorted(invalid)[:5]}.")


def _validate_identifiers(frame, column, sheet_name):
    for value in frame[column].dropna().astype(str):
        if value != value.strip() or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", value):
            raise ValueError(f"{sheet_name}: ID no válido en {column}: {value!r}.")


def _missing(value):
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False
