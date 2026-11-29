"""Reglas de negocio deterministas (sin IA ni servicios de pago).

Los valores comerciales NO se codifican en la lógica: se leen de ``0_Parametros``. Este módulo
define las claves esperadas y los valores base documentados (``PARAMETER_DEFAULTS``) solo para
poder cargarlos una vez, de forma auditada y versionada, o para detectar los que faltan.
No se calculan comisiones ni pagos: el contrato actual no tiene ``vendedor_id`` ni un registro
de pagos/cuotas (ver ``docs/migracion_propuesta.md``).
"""
from datetime import date

from sava_app.schema import text, to_number, truthy

PARAMETERS_VERSION = "2026.1"

# clave -> (valor, descripción)
PARAMETER_DEFAULTS = {
    "parametros.version": (PARAMETERS_VERSION, "Versión del conjunto de parámetros comerciales."),
    "precio.stock_licencia_cop": ("4000000", "SAVA Stock licencia (pago único, COP)."),
    "precio.stock_suscripcion_cop": ("950000", "SAVA Stock suscripción (pago único, COP) + Care mensual."),
    "precio.flow_desde_cop": ("800000", "SAVA Flow desde (pago único, COP) + Care mensual."),
    "precio.setup_cop": ("400000", "SAVA Setup (COP)."),
    "precio.care_mensual_cop": ("85000", "SAVA Care mensual (COP). No comisiona."),
    "reparto.ceo_pct": ("60", "Porcentaje del reparto documentado para CEO."),
    "reparto.bolsa_equipo_pct": ("40", "Porcentaje del reparto documentado para la bolsa de equipo."),
    "comision.cerrador_1_2_pct": ("10", "Comisión del cerrador en las ventas 1 y 2 del mes."),
    "comision.bono_grupal_1_2_pct": ("5", "Bono grupal en las ventas 1 y 2 del mes."),
    "comision.cerrador_3_mas_pct": ("13", "Comisión del cerrador desde la tercera venta del mes."),
    "comision.bono_grupal_3_mas_pct": ("7", "Bono grupal desde la tercera venta del mes."),
    "contratista.horas_mes_base": ("10", "Horas mensuales base por contratista."),
    "contratista.hora_extra_cop": ("13000", "Valor de la hora extra autorizada (COP)."),
    "tope.uvt_cantidad": ("3500", "Tope en UVT."),
    "tope.uvt_valor_cop": ("52374", "Valor de la UVT 2026 (COP)."),
    "tope.alerta_pct": ("80", "Porcentaje del tope en el que se emite la alerta preventiva."),
}
REQUIRED_PARAMETERS = tuple(PARAMETER_DEFAULTS)

# Avance por etapa del Kanban: cálculo determinista y documentado (no hay % manual en el contrato).
STAGE_PROGRESS = {"Pendiente": 0, "En progreso": 50, "En revisión": 80, "Completada": 100}
CLOSING_STAGE_PREFIX = "5"


def read_parameters(frame):
    """Diccionario clave -> valor (texto) de las filas de parámetros de negocio."""
    return {text(row["clave"]): text(row["valor"]) for _, row in frame.iterrows() if text(row["clave"])}


def missing_parameters(frame):
    present = read_parameters(frame)
    return [key for key in REQUIRED_PARAMETERS if key not in present]


def parameter_number(parameters, key):
    return to_number(parameters.get(key))


def tope_cop(parameters):
    uvt, value = parameter_number(parameters, "tope.uvt_cantidad"), parameter_number(parameters, "tope.uvt_valor_cop")
    return None if uvt is None or value is None else uvt * value


def collected_in_year(ventas, year):
    """Suma de ``monto_recaudado_cop`` del año (fecha_cierre, o fecha_creacion si no hay cierre)."""
    total = 0.0
    for _, sale in ventas.iterrows():
        amount = to_number(sale["monto_recaudado_cop"])
        if not amount:
            continue
        reference = text(sale["fecha_cierre"]) or text(sale["fecha_creacion"])
        if reference[:4] == str(year):
            total += amount
    return total


def threshold_alert(ventas, parameters, today=None):
    """Alerta preventiva del tope. Devuelve None si faltan parámetros (no inventa valores)."""
    today = today or date.today()
    limit, alert_pct = tope_cop(parameters), parameter_number(parameters, "tope.alerta_pct")
    if not limit or alert_pct is None:
        return None
    collected = collected_in_year(ventas, today.year)
    ratio = collected / limit
    if ratio >= 1:
        level = "excedido"
    elif ratio >= alert_pct / 100:
        level = "preventiva"
    else:
        level = "normal"
    return {"recaudado_cop": collected, "tope_cop": limit, "porcentaje": round(ratio * 100, 1), "nivel": level}


def task_progress(state):
    return STAGE_PROGRESS.get(text(state), 0)


def summarize(tasks, users, ventas, today=None):
    today = today or date.today()
    states = tasks["estado"].map(text)
    open_tasks = tasks[states != "Completada"]
    overdue = sum(
        bool(text(value)) and text(value)[:10] < today.isoformat() for value in open_tasks["fecha_limite"]
    )
    progress = sum(task_progress(value) for value in states) / len(tasks) if len(tasks) else 0
    return {
        "total_tareas": len(tasks),
        "tareas_abiertas": len(open_tasks),
        "tareas_vencidas": int(overdue),
        "avance_promedio": round(progress),
        "personas_activas": int(sum(truthy(value) for value in users["activo"])),
        "ventas_en_embudo": int(sum(
            not text(stage).startswith(CLOSING_STAGE_PREFIX) and text(stage) != "Perdido"
            for stage in ventas["etapa_embudo"]
        )),
        "ventas_cerradas": int(sum(text(stage).startswith(CLOSING_STAGE_PREFIX) for stage in ventas["etapa_embudo"])),
    }


def personal_progress(tasks, users):
    result = []
    for _, person in users[users["activo"].map(truthy)].iterrows():
        assigned = tasks[tasks["asignado_a_id"].map(text) == text(person["user_id"])]
        states = assigned["estado"].map(text)
        result.append({
            "Persona": text(person["nombre_completo"]),
            "Tareas": len(assigned),
            "Abiertas": int((states != "Completada").sum()),
            "Avance promedio": round(
                sum(task_progress(value) for value in states) / len(assigned)
            ) if len(assigned) else 0,
        })
    return result


def hours_usage(tasks, users, parameters, month_prefix):
    """Horas reales por persona en el mes (YYYY-MM) frente a su cupo; avisa al 80 %.

    El mes de una tarea es el de ``fecha_completada`` o, si no hay, el de ``fecha_asignacion``.
    Las horas marcadas como extra (``es_hora_extra``) se reportan aparte: solo cuentan si un
    líder las autorizó.
    """
    default_base = parameter_number(parameters, "contratista.horas_mes_base")
    rows = []
    for _, person in users[users["activo"].map(truthy)].iterrows():
        base = to_number(person["horas_mes_base"])
        base = default_base if base is None else base
        regular = extra = 0.0
        mine = tasks[tasks["asignado_a_id"].map(text) == text(person["user_id"])]
        for _, task in mine.iterrows():
            reference = text(task["fecha_completada"]) or text(task["fecha_asignacion"])
            hours = to_number(task["horas_reales"]) or 0.0
            if reference[:7] != month_prefix:
                continue
            if truthy(task["es_hora_extra"]):
                extra += hours
            else:
                regular += hours
        rows.append({
            "id": text(person["user_id"]), "Persona": text(person["nombre_completo"]),
            "Horas base": base, "Horas del mes": regular, "Horas extra autorizadas": extra,
            "Alerta": bool(base) and regular >= 0.8 * base,
        })
    return rows
