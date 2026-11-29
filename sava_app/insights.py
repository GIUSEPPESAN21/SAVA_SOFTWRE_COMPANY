"""Cálculos deterministas para tableros: liquidación viva, MRR, embudo, racha y logros (sin IA ni red)."""
from datetime import timedelta

from sava_app import payroll, rules
from sava_app.auth import is_leader
from sava_app.schema import CLOSED_STAGES, SALE_STAGES, text, to_number, today_cot, truthy

# Insignias: (clave, emoji+título, descripción)
BADGES = {
    "racha": ("🔥 Racha", "Días seguidos completando tareas"),
    "primer_cierre": ("🏆 Primer cierre", "Cerraste tu primera venta"),
    "escalon": ("🚀 Escalón 13 %", "El equipo ya vende al escalón superior este mes"),
    "meta": ("🎯 Meta cumplida", "Cumpliste una meta del mes"),
}


def current_period(today=None):
    today = today or today_cot()
    return f"{today.year:04d}-{today.month:02d}"


def care_mrr(ventas):
    """Ingreso mensual recurrente de SAVA Care: mensualidades de ventas cerradas que incluyen Care."""
    return sum(to_number(s["valor_mensual_cop"]) or 0.0 for _, s in ventas.iterrows()
               if text(s["etapa_embudo"]) in CLOSED_STAGES and truthy(s["incluye_care"]))


def funnel(ventas):
    counts = {stage: 0 for stage in SALE_STAGES if stage != "Perdido"}
    for stage in ventas["etapa_embudo"]:
        if text(stage) in counts:
            counts[text(stage)] += 1
    return counts


def streak_days(tasks, user_id, today=None):
    """Días consecutivos (terminando hoy o ayer) con al menos una tarea completada por la persona."""
    today = today or today_cot()
    days = {text(t["fecha_completada"])[:10] for _, t in tasks.iterrows()
            if text(t["asignado_a_id"]) == user_id and text(t["estado"]) == "Completada" and text(t["fecha_completada"])}
    cursor = today if today.isoformat() in days else today - timedelta(days=1)
    count = 0
    while cursor.isoformat() in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


def achievements(workbook, user_id, period, today=None):
    """Insignias ganadas por la persona (calculadas sobre los datos visibles para ella)."""
    earned = {}
    streak = streak_days(workbook["3_Tareas"], user_id, today)
    if streak >= 2:
        earned["racha"] = f"{streak} días"
    mine = [s for _, s in workbook["2_Clientes_Ventas"].iterrows()
            if user_id in (text(s["vendedor_id"]), text(s["covendedor_id"])) and text(s["fecha_cierre"])]
    if mine:
        earned["primer_cierre"] = f"{len(mine)} cierre(s)"
    if payroll.month_tier_status(workbook, period)["escalon"] == 2:
        earned["escalon"] = "activo"
    if any(row["Avance %"] >= 100 for row in payroll.goal_progress(workbook, period, user_id)):
        earned["meta"] = "¡bien!"
    return earned


def compute_live(workbook, user, today=None):
    """Liquidación/metas/niveles del mes calculados sobre el workbook COMPLETO y filtrados por persona.

    Un Empleado recibe únicamente su propia fila de liquidación; nunca las de otras personas.
    """
    today = today or today_cot()
    period = current_period(today)
    live = {"periodo": period, "error": "", "liquidacion": None, "metas": [], "escalon": payroll.month_tier_status(workbook, period)}
    try:
        full = payroll.liquidate(workbook, period)
        if is_leader(user):
            live["liquidacion"] = full
        else:
            mine = [r for r in full["filas"] if r["user_id"] == user["id"]]
            live["liquidacion"] = {"filas": mine, "resumen": {}, "advertencias": [], "detalle": []}
    except payroll.PayrollError as exc:
        live["error"] = str(exc)
    live["metas"] = payroll.goal_progress(workbook, period, None if is_leader(user) else user["id"])
    return live


def tasks_due(tasks, user_id, today=None):
    """(vencidas, de hoy, próximas 7 días) de tareas abiertas de la persona."""
    today = today or today_cot()
    overdue, due_today, upcoming = [], [], []
    for _, task in tasks.iterrows():
        if text(task["estado"]) == "Completada" or text(task["asignado_a_id"]) != user_id or not text(task["fecha_limite"]):
            continue
        due = text(task["fecha_limite"])[:10]
        if due < today.isoformat():
            overdue.append(task)
        elif due == today.isoformat():
            due_today.append(task)
        elif due <= (today + timedelta(days=7)).isoformat():
            upcoming.append(task)
    return overdue, due_today, upcoming


def month_alerts(workbook, parameters, today=None):
    """Alertas para el perfil maestro (tope anual, mes sin cerrar)."""
    from sava_app.monthly import previous_period
    today = today or today_cot()
    alerts = []
    tope = rules.threshold_alert(workbook, parameters, today)
    if tope and tope["nivel"] != "normal":
        alerts.append(("error" if tope["nivel"] == "excedido" else "warning",
                       f"Recaudo del año al {tope['porcentaje']} % del tope de 3.500 UVT."))
    previous = previous_period(today)
    closed = {text(p) for p in workbook["11_Cierres_Mensuales"]["periodo"]}
    has_activity = (not workbook["8_Pagos"].empty) or (not workbook["3_Tareas"].empty)
    if has_activity and previous not in closed and today.day >= 1:
        alerts.append(("info", f"El mes {previous} está listo para cerrarse (Liquidación → Cierre mensual)."))
    pending = workbook["12_Liquidaciones"]
    pending = pending[pending["estado"].map(text) == "Calculada"]
    if not pending.empty:
        alerts.append(("info", f"Hay {len(pending)} liquidaciones calculadas pendientes de pago."))
    return alerts
