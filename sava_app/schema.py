"""Contrato maestro de datos de SAVA SOFTWARE.

Las hojas y columnas de ``SHEET_SCHEMAS`` son el contrato existente en el repositorio
privado de datos y se conservan literalmente. Cualquier cambio de columnas exige una
migración versionada y aprobada (ver ``docs/migracion_propuesta.md``); no se agregan
columnas de forma silenciosa. En particular, ``vendedor_id`` NO existe en
``2_Clientes_Ventas`` aunque el contrato histórico lo describa como clave foránea.
"""
import math
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from io import BytesIO

import pandas as pd


COT = timezone(timedelta(hours=-5), "COT")  # Colombia no usa horario de verano.


def today_cot():
    """Fecha actual en Colombia (el servidor de Streamlit Cloud corre en UTC)."""
    return datetime.now(COT).date()


SCHEMA_VERSION = "contrato-maestro-v3"
SCHEMA_VERSION_V2 = "contrato-maestro-v2"
SCHEMA_VERSION_V1 = "contrato-maestro-v1"

# v1: contrato original del repositorio privado (se conserva literal para detectar y migrar).
CONTRACT_V1 = {
    "0_Parametros": ["clave", "valor", "descripcion"],
    "1_Usuarios": [
        "user_id", "nombre_completo", "contrato_cps", "rol", "area", "correo",
        "password_hash", "horas_mes_base", "activo",
    ],
    "2_Clientes_Ventas": [
        "venta_id", "empresa_nombre", "contacto_nombre", "telefono", "correo_cliente",
        "ciudad", "segmento", "cumple_filtro_3de4", "etapa_embudo", "producto",
        "incluye_setup", "incluye_care", "valor_unico_cop", "valor_mensual_cop",
        "forma_pago", "monto_recaudado_cop", "orden_cierre_mes",
        "autorizacion_datos_1581", "fecha_creacion", "fecha_cierre",
    ],
    "3_Tareas": [
        "tarea_id", "titulo", "descripcion", "estado", "prioridad", "asignado_a_id",
        "creado_por_id", "venta_id", "fecha_asignacion", "fecha_limite",
        "fecha_completada", "horas_estimadas", "horas_reales", "es_hora_extra",
        "comentarios",
    ],
    "4_Documentos_Venta": [
        "doc_id", "venta_id", "tipo_documento", "nombre_archivo", "ruta_repo_privado",
        "tamano_kb", "subido_por_id", "fecha_subida", "notas",
    ],
    "5_Workspace_Google": [
        "ws_doc_id", "tipo", "titulo", "google_file_id", "url_edicion", "venta_id",
        "tarea_id", "creado_por_id", "fecha_creacion", "ultima_actualizacion",
    ],
    "6_Calendario_Eventos": [
        "evento_id", "tipo_evento", "titulo", "venta_id", "responsable_id",
        "fecha_inicio_iso", "fecha_fin_iso", "modalidad", "ubicacion_o_link",
        "google_event_id", "estado", "notas_resultado",
    ],
    "7_Log_Trazabilidad": [
        "log_id", "timestamp_cot", "usuario_id", "modulo", "entidad_id", "accion",
        "detalle_cambio", "correo_enviado", "destinatarios",
    ],
}

# v2 = v1 + columnas nuevas AL FINAL de hojas existentes + hojas nuevas AL FINAL. Nada se renombra
# ni se reordena. Cambios aprobados por la propietaria el 2026-11-28 (ver docs/migracion_propuesta.md).
V2_ADDED_COLUMNS = {
    "1_Usuarios": ["honorarios_mes_cop", "fecha_inicio", "fecha_baja"],
    "2_Clientes_Ventas": ["vendedor_id", "covendedor_id"],
    "6_Calendario_Eventos": ["participantes_ids"],
    "7_Log_Trazabilidad": ["integridad_hash"],
}
V2_NEW_SHEETS = {
    "8_Pagos": ["pago_id", "venta_id", "fecha_pago", "monto_cop", "concepto", "registrado_por_id", "notas"],
    "9_Metas": ["meta_id", "user_id", "periodo", "indicador", "objetivo", "logrado", "actualizado_en"],
    "10_Personal_Confidencial": ["user_id", "datos_cifrados", "version_cifrado", "actualizado_por_id", "actualizado_en"],
    "11_Cierres_Mensuales": [
        "periodo", "ventas_cerradas", "ventas_pago_unico_cop", "recaudo_total_cop", "ingreso_care_cop",
        "comisiones_cop", "bono_equipo_cop", "honorarios_cop", "horas_extra_cop", "reserva_cop",
        "ceo_60_cop", "tareas_completadas", "archivo_ruta", "hash_log_final", "cerrado_por_id", "cerrado_en",
    ],
    "12_Liquidaciones": [
        "liq_id", "periodo", "user_id", "honorarios_cop", "comision_cop", "bono_equipo_cop",
        "horas_extra_cop", "total_cop", "estado", "pagado_en", "notas",
    ],
}
CONTRACT_V2 = {name: columns + V2_ADDED_COLUMNS.get(name, []) for name, columns in CONTRACT_V1.items()}
CONTRACT_V2.update(V2_NEW_SHEETS)
# v3 = v2 + una hoja nueva AL FINAL: negocios visitados a los que se les escribe por WhatsApp (ver docs/AGENTE_WHATSAPP.md).
OUTREACH_SHEET = "13_Prospeccion"
V3_NEW_SHEETS = {
    OUTREACH_SHEET: [
        "prospecto_id", "negocio_nombre", "contacto_nombre", "telefono", "ciudad", "giro", "observacion", "filtro_4",
        "fecha_visita", "autorizacion_datos_1581", "autorizacion_medio", "autorizacion_fecha", "estado", "analisis", "mensaje",
        "mensaje_origen", "mensajes_enviados", "ultimo_envio", "proximo_contacto", "responsable_id", "venta_id", "fecha_creacion",
    ],
}
SHEET_SCHEMAS = {**CONTRACT_V2, **V3_NEW_SHEETS}
SYSTEM_USER_ID = "SISTEMA"  # actor de tareas automáticas (cierre mensual por GitHub Actions)

# Vocabularios controlados. Los de reuniones y roles provienen de la vista previa interactiva.
ROLE_LEADER = "Lider"
ROLE_EMPLOYEE = "Empleado"
ROLES = (ROLE_LEADER, ROLE_EMPLOYEE)
TASK_STATES = ("Pendiente", "En progreso", "En revisión", "Completada")
PRIORITIES = ("Baja", "Media", "Alta", "Urgente")
EVENT_STATES = ("Programada", "Realizada", "Cancelada")
EVENT_MODALITIES = ("Presencial", "Virtual")
PRIVATE_EVENT_TYPE = "Privada Interna"
TEAM_EVENT_TYPES = ("Sesión Quincenal Equipo",)
CLIENT_EVENT_TYPES = ("Diagnóstico Cliente (30m)", "Demo Cliente (48h)", "Instalación SAVA Setup")
EVENT_TYPES = (PRIVATE_EVENT_TYPE,) + TEAM_EVENT_TYPES + CLIENT_EVENT_TYPES
GOOGLE_TYPES = ("docs", "sheets")
DOC_TEAM = "Institucional (equipo)"        # biblioteca de la empresa visible para todo el equipo
DOC_LEADER = "Institucional (dirección)"   # biblioteca de la empresa solo para la dirección
DOC_TEMPLATE = "Plantilla (equipo)"        # plantillas de venta: lo ÚNICO de documentos que ve el equipo
INSTITUTIONAL_DOC_TYPES = (DOC_TEMPLATE, DOC_TEAM, DOC_LEADER)
SALE_STAGES = (
    "1. Prospecto nuevo", "2. Contacto", "3. Diagnóstico 30m", "4. Demo 48h y Propuesta", "5. Cierre",
    "6. Instalación", "7. SAVA Care", "Perdido",
)
CLOSED_STAGES = ("5. Cierre", "6. Instalación", "7. SAVA Care")
PAYMENT_CONCEPTS = (
    "Licencia", "Entrada suscripción", "Desarrollo a la medida", "SAVA Setup", "SAVA Care",
    "Entrada Basic", "SAVA NFC",
)
# Conceptos que ya no se ofrecen (SAVA Flow salió del portafolio en el Plan de Empresa 2026). Solo se aceptan al leer pagos
# antiguos del libro, para que un registro histórico no bloquee la app ni cambie una liquidación ya hecha.
LEGACY_PAYMENT_CONCEPTS = ("Entrada Flow",)
# Base de comisión: entradas, licencia, desarrollo y Setup. SAVA Care (mensualidad) y SAVA NFC (50 % SAVA / 50 % bono) no comisionan.
COMMISSIONABLE_CONCEPTS = ("Licencia", "Entrada suscripción", "Desarrollo a la medida", "SAVA Setup", "Entrada Basic") + LEGACY_PAYMENT_CONCEPTS
# Pagos que abonan al valor único de la venta (todo menos las mensualidades de SAVA Care).
ONE_TIME_CONCEPTS = tuple(c for c in PAYMENT_CONCEPTS + LEGACY_PAYMENT_CONCEPTS if c != "SAVA Care")
META_INDICATORS = ("Contactos", "Diagnósticos", "Propuestas", "Cierres", "Publicaciones", "Entregables", "Ventas (COP)")
LIQUIDATION_STATES = ("Calculada", "Pagada")
OUTREACH_STATES = ("Por escribir", "Enviado", "Respondió", "Interesado", "En el embudo", "Sin respuesta", "No contactar")
SALE_PRODUCTS = ("SAVA Stock (Licencia)", "SAVA Stock (Suscripción)", "SAVA Setup", "SAVA Care", "SAVA Basic", "SAVA NFC")
SEGMENTS = ("Pyme (<=10 empleados)", "Empresa (>10 empleados)")
# Para contar los cierres del mes cuenta cada PROGRAMA vendido; Setup, NFC y Care solos no suman.
NON_PROGRAM_PRODUCTS = ("SAVA Setup", "SAVA NFC", "SAVA Care")
ANONYMOUS_SEGMENT = "Sin cliente registrado"  # venta o pago registrado sin datos personales del cliente
QUALIFICATION_QUESTIONS = (
    "Maneja inventario físico que hoy cuenta a mano o en Excel",
    "Vende por más de un canal (tienda, WhatsApp, Instagram)",
    "Quien decide la compra está en la conversación",
    "Puede pagar la entrada o la primera cuota este mes",
)
PERIOD_PATTERN = r"\d{4}-(0[1-9]|1[0-2])"

_REQUIRED = {
    "0_Parametros": ("clave", "valor"),
    "1_Usuarios": ("user_id", "nombre_completo", "rol", "correo", "activo"),
    "2_Clientes_Ventas": ("venta_id", "empresa_nombre", "etapa_embudo"),
    "3_Tareas": ("tarea_id", "titulo", "estado", "prioridad", "asignado_a_id", "creado_por_id"),
    "4_Documentos_Venta": (  # venta_id puede ir vacío en documentos institucionales (biblioteca de la empresa)
        "doc_id", "nombre_archivo", "ruta_repo_privado", "subido_por_id", "fecha_subida",
    ),
    "5_Workspace_Google": ("ws_doc_id", "tipo", "titulo", "google_file_id", "creado_por_id"),
    "6_Calendario_Eventos": (
        "evento_id", "tipo_evento", "titulo", "responsable_id", "fecha_inicio_iso",
        "fecha_fin_iso", "estado",
    ),
    "7_Log_Trazabilidad": ("log_id", "timestamp_cot", "usuario_id", "modulo", "accion"),
}
_UNIQUE = {
    "0_Parametros": ("clave",),
    "1_Usuarios": ("user_id",),
    "2_Clientes_Ventas": ("venta_id",),
    "3_Tareas": ("tarea_id",),
    "4_Documentos_Venta": ("doc_id", "ruta_repo_privado"),
    "5_Workspace_Google": ("ws_doc_id",),
    "6_Calendario_Eventos": ("evento_id",),
    "7_Log_Trazabilidad": ("log_id",),
}
_ID_COLUMNS = {
    "1_Usuarios": ("user_id",),
    "2_Clientes_Ventas": ("venta_id",),
    "3_Tareas": ("tarea_id", "asignado_a_id", "creado_por_id", "venta_id"),
    "4_Documentos_Venta": ("doc_id", "venta_id", "subido_por_id"),
    "5_Workspace_Google": ("ws_doc_id", "venta_id", "tarea_id", "creado_por_id"),
    "6_Calendario_Eventos": ("evento_id", "venta_id", "responsable_id"),
    "7_Log_Trazabilidad": ("log_id", "usuario_id"),
}
_BOOLEAN_COLUMNS = {
    "1_Usuarios": ("activo",),
    "2_Clientes_Ventas": (
        "cumple_filtro_3de4", "incluye_setup", "incluye_care", "autorizacion_datos_1581",
    ),
    "3_Tareas": ("es_hora_extra",),
    "7_Log_Trazabilidad": ("correo_enviado",),
}
_NUMBER_COLUMNS = {
    "1_Usuarios": ("horas_mes_base",),
    "2_Clientes_Ventas": (
        "valor_unico_cop", "valor_mensual_cop", "monto_recaudado_cop", "orden_cierre_mes",
    ),
    "3_Tareas": ("horas_estimadas", "horas_reales"),
    "4_Documentos_Venta": ("tamano_kb",),
}
_DATE_COLUMNS = {
    "2_Clientes_Ventas": ("fecha_creacion", "fecha_cierre"),
    "3_Tareas": ("fecha_asignacion", "fecha_limite", "fecha_completada"),
    "4_Documentos_Venta": ("fecha_subida",),
    "5_Workspace_Google": ("fecha_creacion", "ultima_actualizacion"),
    "6_Calendario_Eventos": ("fecha_inicio_iso", "fecha_fin_iso"),
    "7_Log_Trazabilidad": ("timestamp_cot",),
}
_FOREIGN_KEYS = (
    ("3_Tareas", "asignado_a_id", "1_Usuarios", "user_id"),
    ("3_Tareas", "creado_por_id", "1_Usuarios", "user_id"),
    ("3_Tareas", "venta_id", "2_Clientes_Ventas", "venta_id"),
    ("4_Documentos_Venta", "venta_id", "2_Clientes_Ventas", "venta_id"),
    ("4_Documentos_Venta", "subido_por_id", "1_Usuarios", "user_id"),
    ("5_Workspace_Google", "venta_id", "2_Clientes_Ventas", "venta_id"),
    ("5_Workspace_Google", "tarea_id", "3_Tareas", "tarea_id"),
    ("5_Workspace_Google", "creado_por_id", "1_Usuarios", "user_id"),
    ("6_Calendario_Eventos", "venta_id", "2_Clientes_Ventas", "venta_id"),
    ("6_Calendario_Eventos", "responsable_id", "1_Usuarios", "user_id"),
    # 7_Log_Trazabilidad.usuario_id no lleva FK: la bitácora conserva el código de quien ya no está en el equipo
    # (borrar esas filas rompería la cadena de hashes).
)
_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_GOOGLE_FILE_ID = re.compile(r"[A-Za-z0-9_-]{5,200}")
_TEXT_LIMIT = 32000  # Excel admite 32.767 caracteres por celda.
_PERIOD = re.compile(PERIOD_PATTERN)

# --- Tablas de validación de las hojas/columnas añadidas en v2 ---
_REQUIRED.update({
    "8_Pagos": ("pago_id", "venta_id", "fecha_pago", "monto_cop", "concepto", "registrado_por_id"),
    "9_Metas": ("meta_id", "user_id", "periodo", "indicador", "objetivo"),
    "10_Personal_Confidencial": ("user_id", "datos_cifrados", "version_cifrado"),
    "11_Cierres_Mensuales": ("periodo", "archivo_ruta", "cerrado_por_id", "cerrado_en"),
    "12_Liquidaciones": ("liq_id", "periodo", "user_id", "estado"),
})
_UNIQUE.update({
    "8_Pagos": ("pago_id",), "9_Metas": ("meta_id",), "10_Personal_Confidencial": ("user_id",),
    "11_Cierres_Mensuales": ("periodo",), "12_Liquidaciones": ("liq_id",),
})
_ID_COLUMNS.update({
    "2_Clientes_Ventas": ("venta_id", "vendedor_id", "covendedor_id"),
    "8_Pagos": ("pago_id", "venta_id", "registrado_por_id"),
    "9_Metas": ("meta_id", "user_id"),
    "10_Personal_Confidencial": ("user_id", "actualizado_por_id"),
    "11_Cierres_Mensuales": ("cerrado_por_id",),
    "12_Liquidaciones": ("liq_id", "user_id"),
})
_REQUIRED[OUTREACH_SHEET] = ("prospecto_id", "negocio_nombre", "giro", "estado", "responsable_id")
_UNIQUE[OUTREACH_SHEET] = ("prospecto_id", "telefono")
_ID_COLUMNS[OUTREACH_SHEET] = ("prospecto_id", "responsable_id", "venta_id")
_BOOLEAN_COLUMNS[OUTREACH_SHEET] = ("autorizacion_datos_1581",)
_NUMBER_COLUMNS[OUTREACH_SHEET] = ("mensajes_enviados",)
_NUMBER_COLUMNS["1_Usuarios"] = ("horas_mes_base", "honorarios_mes_cop")
_NUMBER_COLUMNS.update({
    "8_Pagos": ("monto_cop",),
    "9_Metas": ("objetivo", "logrado"),
    "11_Cierres_Mensuales": (
        "ventas_cerradas", "ventas_pago_unico_cop", "recaudo_total_cop", "ingreso_care_cop", "comisiones_cop",
        "bono_equipo_cop", "honorarios_cop", "horas_extra_cop", "ceo_60_cop", "tareas_completadas",
    ),
    "12_Liquidaciones": ("honorarios_cop", "comision_cop", "bono_equipo_cop", "horas_extra_cop", "total_cop"),
})
_DATE_COLUMNS["1_Usuarios"] = ("fecha_inicio", "fecha_baja")
_DATE_COLUMNS.update({
    "8_Pagos": ("fecha_pago",), "9_Metas": ("actualizado_en",),
    "10_Personal_Confidencial": ("actualizado_en",), "11_Cierres_Mensuales": ("cerrado_en",),
    "12_Liquidaciones": ("pagado_en",),
})
_DATE_COLUMNS[OUTREACH_SHEET] = ("fecha_visita", "autorizacion_fecha", "ultimo_envio", "proximo_contacto", "fecha_creacion")
_FOREIGN_KEYS = _FOREIGN_KEYS + (
    (OUTREACH_SHEET, "responsable_id", "1_Usuarios", "user_id"),
    (OUTREACH_SHEET, "venta_id", "2_Clientes_Ventas", "venta_id"),
    ("2_Clientes_Ventas", "vendedor_id", "1_Usuarios", "user_id"),
    ("2_Clientes_Ventas", "covendedor_id", "1_Usuarios", "user_id"),
    ("8_Pagos", "venta_id", "2_Clientes_Ventas", "venta_id"),
    ("8_Pagos", "registrado_por_id", "1_Usuarios", "user_id"),
    ("9_Metas", "user_id", "1_Usuarios", "user_id"),
    ("10_Personal_Confidencial", "user_id", "1_Usuarios", "user_id"),
    ("10_Personal_Confidencial", "actualizado_por_id", "1_Usuarios", "user_id"),
    ("11_Cierres_Mensuales", "cerrado_por_id", "1_Usuarios", "user_id"),
    ("12_Liquidaciones", "user_id", "1_Usuarios", "user_id"),
)


def filter_rows(frame, predicate):
    """Filas de ``frame`` cuyo ``predicate(fila)`` es verdadero. Seguro con frames VACÍOS: una lista o una
    serie no booleana vacía haría que pandas interprete la máscara como selección de columnas."""
    mask = pd.Series([bool(predicate(row)) for _, row in frame.iterrows()], index=frame.index, dtype=bool)
    return frame[mask]


def is_missing(value):
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def text(value):
    """Texto limpio de una celda; las celdas vacías o NaN devuelven cadena vacía."""
    return "" if is_missing(value) else str(value).strip()


_SHOWN = {  # valores guardados en el libro que se muestran con otra palabra: los datos no cambian
    "3. Diagnóstico 30m": "3. Visita gratis", "Diagnóstico Cliente (30m)": "Visita gratis (30 min)", "Diagnósticos": "Visitas gratis",
}


def shown(value):
    """Cómo se le muestra a una persona un valor del contrato de datos («Visita gratis» en lugar de «Diagnóstico»)."""
    value = text(value)
    return _SHOWN.get(value, value)


def truthy(value):
    return text(value).lower() in ("true", "1", "si", "sí", "yes", "verdadero")


def is_boolean_like(value):
    return text(value).lower() in ("true", "false", "1", "0", "si", "sí", "no", "yes", "verdadero", "falso")


def normalize_role(value):
    key = _fold(text(value))
    return {"lider": ROLE_LEADER, "empleado": ROLE_EMPLOYEE}.get(key)


def to_number(value):
    """Número finito o None si está vacío/no es válido."""
    if is_missing(value) or isinstance(value, bool):
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        value = cleaned
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parse_iso(value):
    """datetime/date ISO-8601 o None si está vacío. Lanza ValueError si no es válido."""
    if is_missing(value):
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    cleaned = str(value).strip()
    if not cleaned:
        return None
    return datetime.fromisoformat(cleaned)


def empty_frames():
    return {name: pd.DataFrame(columns=columns) for name, columns in SHEET_SCHEMAS.items()}


def create_empty_workbook():
    return serialize_workbook(empty_frames())


def _read_engines():
    """Lectores de Excel en orden de preferencia: calamine (Rust, ~5 veces más rápido) y openpyxl como respaldo.

    Ambos devuelven los mismos valores y tipos para el contrato (texto, números, fechas, booleanos); lo comprueba
    ``tests/test_fast_io.py``. Si ``python-calamine`` no está instalado, se usa solo openpyxl, como antes.
    """
    try:
        import python_calamine  # noqa: F401
    except ImportError:
        return ("openpyxl",)
    return ("calamine", "openpyxl")


READ_ENGINES = _read_engines()


def load_workbook_bytes(content, engines=None):
    last = None
    for engine in engines or READ_ENGINES:
        try:
            return pd.read_excel(BytesIO(content), sheet_name=None, dtype=object, engine=engine)
        except Exception as exc:  # un lector que falla cede al siguiente; el error final es el del último
            last = exc
    raise ValueError(f"No se pudo leer el archivo Excel: {type(last).__name__}") from last


def _excel_value(value):
    """Valor de una celda tal como lo escribiría pandas: vacíos -> None, Timestamp -> datetime, numpy -> Python."""
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):  # escalares de numpy (int64, float64, bool_)
        value = value.item()
        return None if isinstance(value, float) and math.isnan(value) else value
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def serialize_workbook(workbook):
    """Serializa EXACTAMENTE las hojas del contrato, en orden y sin columnas extra.

    Usa el modo de solo escritura de openpyxl (más rápido que ``DataFrame.to_excel``) y guarda como TEXTO todo valor que
    empiece por «=»: antes se guardaba como fórmula sin resultado y al releer el libro quedaba vacío (se perdía lo escrito).
    """
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font

    book = Workbook(write_only=True)
    bold = Font(bold=True)
    for sheet_name, columns in SHEET_SCHEMAS.items():
        frame = workbook.get(sheet_name)
        if frame is not None and list(frame.columns) != columns:
            raise ValueError(f"{sheet_name}: encabezados esperados {columns}; recibidos {list(frame.columns)}.")
        sheet = book.create_sheet(sheet_name)
        header = []
        for column in columns:
            cell = WriteOnlyCell(sheet, value=column)
            cell.font = bold
            header.append(cell)
        sheet.append(header)
        if frame is None:
            continue
        for record in frame.itertuples(index=False, name=None):
            row = []
            for value in record:
                value = _excel_value(value)
                if isinstance(value, str) and value.startswith("="):
                    cell = WriteOnlyCell(sheet, value=value)
                    cell.data_type = "s"  # texto literal, nunca fórmula
                    row.append(cell)
                else:
                    row.append(value)
            sheet.append(row)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def frames_equal(left, right):
    """Compara dos workbooks hoja por hoja (hojas, columnas, valores y orden de filas)."""
    if list(left) != list(right):
        return False
    for name in left:
        a, b = left[name].reset_index(drop=True), right[name].reset_index(drop=True)
        if list(a.columns) != list(b.columns) or len(a) != len(b):
            return False
        for column in a.columns:
            if [text(value) for value in a[column]] != [text(value) for value in b[column]]:
                return False
    return True


def compare_headers(workbook, schemas=None):
    """Lista de diferencias de hojas/encabezados respecto del contrato (vacía = coincide)."""
    schemas = SHEET_SCHEMAS if schemas is None else schemas
    problems = []
    actual, expected = list(workbook), list(schemas)
    missing = [name for name in expected if name not in actual]
    extra = [name for name in actual if name not in schemas]
    if missing:
        problems.append(f"Hojas faltantes: {missing}.")
    if extra:
        problems.append(f"Hojas no reconocidas: {extra}.")
    for name in expected:
        if name in workbook and list(workbook[name].columns) != schemas[name]:
            problems.append(
                f"{name}: encabezados esperados {schemas[name]}; recibidos {list(workbook[name].columns)}."
            )
    if not problems and actual != expected:
        problems.append(f"El orden de las hojas debe ser {expected}; recibido {actual}.")
    return problems


def detect_version(workbook):
    """'v3', 'v2', 'v1' o None según los encabezados exactos del workbook."""
    if not compare_headers(workbook):
        return "v3"
    if not compare_headers(workbook, CONTRACT_V2):
        return "v2"
    if not compare_headers(workbook, CONTRACT_V1):
        return "v1"
    return None


def upgrade_to_current(workbook):
    """v1 o v2 -> v3 sin perder datos: añade columnas al final (vacías) y hojas nuevas (vacías).
    Idempotente: un workbook v3 se devuelve igual. Lanza ValueError si no es v1, v2 ni v3."""
    version = detect_version(workbook)
    if version == "v3":
        return dict(workbook), False
    if version not in ("v1", "v2"):
        raise ValueError("; ".join(compare_headers(workbook)))
    upgraded = {}
    for name, columns in SHEET_SCHEMAS.items():
        if name in workbook:
            frame = workbook[name].astype(object).copy()
            for column in columns:
                if column not in frame.columns:
                    frame[column] = pd.Series([""] * len(frame), index=frame.index, dtype=object)
            upgraded[name] = frame[columns]
        else:
            upgraded[name] = pd.DataFrame(columns=columns)
    return upgraded, True


ERASED_PREFIX, ERASED_DOMAIN = "eliminado-", "@sava.invalid"


def purge_erased_accounts(workbook):
    """Quita de ``1_Usuarios`` las cuentas que una versión anterior dejó como «Persona eliminada».

    Solo salen las que ninguna otra hoja usa (la bitácora no cuenta: guarda códigos, no nombres). El libro remoto se limpia
    en el siguiente guardado.
    """
    users = workbook["1_Usuarios"]
    emails = users["correo"].map(lambda v: text(v).lower())
    erased = {text(uid) for uid, email in zip(users["user_id"], emails)
              if email.startswith(ERASED_PREFIX) and email.endswith(ERASED_DOMAIN)}
    for child, column, parent, _ in _FOREIGN_KEYS:
        if parent == "1_Usuarios" and erased:
            erased -= {text(v) for v in workbook[child][column]}
    if not erased:
        return workbook
    cleaned = dict(workbook)
    cleaned["1_Usuarios"] = users[~users["user_id"].map(text).isin(erased)].reset_index(drop=True)
    return cleaned


def validate_workbook(workbook):
    """Valida hojas, encabezados, obligatorios, IDs, unicidad, FKs y vocabularios.

    Lanza ValueError con el primer problema; no modifica el workbook.
    """
    problems = compare_headers(workbook)
    if problems:
        raise ValueError(" ".join(problems))

    for sheet_name, columns in _REQUIRED.items():
        frame = workbook[sheet_name]
        for column in columns:
            for position, value in enumerate(frame[column]):
                if not text(value):
                    raise ValueError(f"{sheet_name}, fila {position + 2}: {column} es obligatorio.")
    for sheet_name, frame in workbook.items():
        for column in frame.columns:
            for value in frame[column]:
                if len(text(value)) > _TEXT_LIMIT:
                    raise ValueError(f"{sheet_name}: {column} excede el límite de celda de Excel.")

    for sheet_name, columns in _ID_COLUMNS.items():
        for column in columns:
            for value in workbook[sheet_name][column]:
                cleaned = text(value)
                if cleaned and (cleaned != str(value) or not _ID_PATTERN.fullmatch(cleaned)):
                    raise ValueError(f"{sheet_name}: ID no válido en {column}: {str(value)!r}.")

    for sheet_name, columns in _UNIQUE.items():
        for column in columns:
            values = [text(value) for value in workbook[sheet_name][column] if text(value)]
            if column == "ruta_repo_privado":
                values = [value.lower() for value in values]
            duplicates = sorted({value for value in values if values.count(value) > 1})
            if duplicates:
                raise ValueError(f"{sheet_name}: valores duplicados en {column}: {duplicates[:5]}.")
    emails = [text(value).lower() for value in workbook["1_Usuarios"]["correo"]]
    if len(set(emails)) != len(emails):
        raise ValueError("1_Usuarios: correos duplicados sin distinguir mayúsculas.")

    for child_sheet, child_column, parent_sheet, parent_column in _FOREIGN_KEYS:
        valid = {text(value) for value in workbook[parent_sheet][parent_column]}
        if parent_sheet == "1_Usuarios":
            valid.add(SYSTEM_USER_ID)
        invalid = sorted({
            text(value) for value in workbook[child_sheet][child_column]
            if text(value) and text(value) not in valid
        })
        if invalid:
            raise ValueError(
                f"{child_sheet}: referencias no válidas en {child_column}: {invalid[:5]}."
            )

    for sheet_name, columns in _BOOLEAN_COLUMNS.items():
        for column in columns:
            for value in workbook[sheet_name][column]:
                if text(value) and not is_boolean_like(value):
                    raise ValueError(f"{sheet_name}: {column} debe ser verdadero/falso.")
    for sheet_name, columns in _NUMBER_COLUMNS.items():
        for column in columns:
            for value in workbook[sheet_name][column]:
                if text(value):
                    number = to_number(value)
                    if number is None or number < 0:
                        raise ValueError(f"{sheet_name}: {column} debe ser un número finito mayor o igual a 0.")
    for sheet_name, columns in _DATE_COLUMNS.items():
        for column in columns:
            for value in workbook[sheet_name][column]:
                try:
                    parse_iso(value)
                except ValueError as exc:
                    raise ValueError(f"{sheet_name}: {column} no es una fecha ISO válida.") from exc

    _validate_vocabularies(workbook)
    _validate_documents_and_google(workbook)


def workbook_warnings(workbook):
    """Avisos no bloqueantes (p. ej. contenido heredado que la app nunca usa)."""
    warnings = []
    hashes = workbook["1_Usuarios"]["password_hash"] if "1_Usuarios" in workbook else []
    if any(text(value) for value in hashes):
        warnings.append(
            "1_Usuarios.password_hash contiene valores. La app autentica con OIDC, no usa ni muestra "
            "esa columna; elimina cualquier hash o clave semilla conocida."
        )
    return warnings


def _validate_vocabularies(workbook):
    for _, user in workbook["1_Usuarios"].iterrows():
        if text(user["user_id"]) == SYSTEM_USER_ID:
            raise ValueError("1_Usuarios: el ID SISTEMA está reservado para tareas automáticas.")
        if normalize_role(user["rol"]) is None:
            raise ValueError(f"1_Usuarios: rol no reconocido para {text(user['user_id'])}.")
        email = text(user["correo"])
        if "@" not in email or any(character.isspace() for character in email):
            raise ValueError(f"1_Usuarios: correo no válido para {text(user['user_id'])}.")
    for _, task in workbook["3_Tareas"].iterrows():
        if text(task["estado"]) not in TASK_STATES:
            raise ValueError(f"3_Tareas: etapa no reconocida: {text(task['estado'])}.")
        if text(task["prioridad"]) not in PRIORITIES:
            raise ValueError(f"3_Tareas: prioridad no reconocida para {text(task['tarea_id'])}.")
    for _, event in workbook["6_Calendario_Eventos"].iterrows():
        event_id = text(event["evento_id"])
        if text(event["estado"]) not in EVENT_STATES:
            raise ValueError(f"6_Calendario_Eventos: estado no reconocido para {event_id}.")
        if text(event["modalidad"]) and text(event["modalidad"]) not in EVENT_MODALITIES:
            raise ValueError(f"6_Calendario_Eventos: modalidad no reconocida para {event_id}.")
        if parse_iso(event["fecha_fin_iso"]) <= parse_iso(event["fecha_inicio_iso"]):
            raise ValueError(
                f"6_Calendario_Eventos: la finalización debe ser posterior al inicio ({event_id})."
            )
    for _, row in workbook["5_Workspace_Google"].iterrows():
        if text(row["tipo"]) not in GOOGLE_TYPES:
            raise ValueError(f"5_Workspace_Google: tipo no reconocido para {text(row['ws_doc_id'])}.")
    for _, sale in workbook["2_Clientes_Ventas"].iterrows():
        if text(sale["etapa_embudo"]) not in SALE_STAGES:
            raise ValueError(f"2_Clientes_Ventas: etapa no reconocida para {text(sale['venta_id'])}.")
    user_ids = {text(v) for v in workbook["1_Usuarios"]["user_id"]} | {SYSTEM_USER_ID}
    for _, event in workbook["6_Calendario_Eventos"].iterrows():
        guests = [g.strip() for g in text(event["participantes_ids"]).split(",") if g.strip()]
        if any(guest not in user_ids for guest in guests):
            raise ValueError(f"6_Calendario_Eventos: participantes_ids no válidos para {text(event['evento_id'])}.")
    for _, row in workbook["8_Pagos"].iterrows():
        if text(row["concepto"]) not in PAYMENT_CONCEPTS + LEGACY_PAYMENT_CONCEPTS:
            raise ValueError(f"8_Pagos: concepto no reconocido para {text(row['pago_id'])}.")
        if (to_number(row["monto_cop"]) or 0) <= 0:
            raise ValueError(f"8_Pagos: monto_cop debe ser mayor que 0 ({text(row['pago_id'])}).")
    for _, row in workbook["9_Metas"].iterrows():
        if text(row["indicador"]) not in META_INDICATORS:
            raise ValueError(f"9_Metas: indicador no reconocido para {text(row['meta_id'])}.")
        if not _PERIOD.fullmatch(text(row["periodo"])):
            raise ValueError(f"9_Metas: periodo debe ser AAAA-MM ({text(row['meta_id'])}).")
    for _, row in workbook[OUTREACH_SHEET].iterrows():
        prospect_id = text(row["prospecto_id"])
        if text(row["estado"]) not in OUTREACH_STATES:
            raise ValueError(f"{OUTREACH_SHEET}: estado no reconocido para {prospect_id}.")
        if text(row["telefono"]) and not truthy(row["autorizacion_datos_1581"]):
            raise ValueError(f"{OUTREACH_SHEET}: {prospect_id} tiene teléfono sin autorización de datos (Ley 1581).")
    for sheet, key in (("11_Cierres_Mensuales", "periodo"), ("12_Liquidaciones", "liq_id")):
        for _, row in workbook[sheet].iterrows():
            if not _PERIOD.fullmatch(text(row["periodo"])):
                raise ValueError(f"{sheet}: periodo debe ser AAAA-MM ({text(row[key])}).")
    for _, row in workbook["12_Liquidaciones"].iterrows():
        if text(row["estado"]) not in LIQUIDATION_STATES:
            raise ValueError(f"12_Liquidaciones: estado no reconocido para {text(row['liq_id'])}.")


def _validate_documents_and_google(workbook):
    for _, row in workbook["11_Cierres_Mensuales"].iterrows():
        if not is_safe_repo_path(text(row["archivo_ruta"]), prefix="archivo/"):
            raise ValueError(f"11_Cierres_Mensuales: archivo_ruta no válida ({text(row['periodo'])}).")
    for _, row in workbook["4_Documentos_Venta"].iterrows():
        if not is_safe_repo_path(text(row["ruta_repo_privado"]), prefix="documentos/"):
            raise ValueError(
                f"4_Documentos_Venta: ruta_repo_privado no válida para {text(row['doc_id'])}."
            )
    for _, row in workbook["5_Workspace_Google"].iterrows():
        if not _GOOGLE_FILE_ID.fullmatch(text(row["google_file_id"])):
            raise ValueError(
                f"5_Workspace_Google: google_file_id no válido para {text(row['ws_doc_id'])}."
            )
        url = text(row["url_edicion"])
        if url and not url.startswith("https://docs.google.com/"):
            raise ValueError(
                f"5_Workspace_Google: url_edicion debe ser https://docs.google.com/… ({text(row['ws_doc_id'])})."
            )


_SAFE_PATH = re.compile(r"[A-Za-z0-9._ \-/áéíóúñÁÉÍÓÚÑ()]+")


def is_safe_repo_path(path, prefix=""):
    """Ruta relativa dentro del repo privado: sin '..', sin absolutas, sin backslash ni controles."""
    if not path or len(path) > 300 or not path.startswith(prefix):
        return False
    if path.startswith("/") or "\\" in path or not _SAFE_PATH.fullmatch(path):
        return False
    parts = path.split("/")
    return all(part not in ("", ".", "..") and not part.startswith(".") for part in parts)


def _fold(value):
    normalized = unicodedata.normalize("NFKD", value.lower())
    return "".join(character for character in normalized if not unicodedata.combining(character))
