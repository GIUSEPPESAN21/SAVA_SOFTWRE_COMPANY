"""Cálculos deterministas para tableros: liquidación viva, MRR, embudo, racha y logros (sin IA ni red)."""
from datetime import timedelta

from sava_app import payroll, rules
from sava_app.auth import is_leader
from datetime import date

from sava_app.schema import CLOSED_STAGES, SALE_STAGES, text, to_number, today_cot, truthy

# Insignias: (clave, emoji+título, descripción)
BADGES = {
    "racha": (":material/local_fire_department: Racha", "Días seguidos completando tareas"),
    "primer_cierre": (":material/emoji_events: Primer cierre", "Cerraste tu primera venta"),
    "escalon": (":material/rocket_launch: Escalón 13 %", "El equipo ya vende al escalón superior este mes"),
    "meta": (":material/flag: Meta cumplida", "Cumpliste una meta del mes"),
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
        earned["primer_cierre"] = f"{len(mine)} {'cierre' if len(mine) == 1 else 'cierres'}"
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
    live["metas"] = payroll.goal_progress(workbook, period, None if is_leader(user) else user["id"], today)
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


# --- Comparativas, cuellos de botella y alertas inteligentes -----------------------------------------------------

def previous_month(period):
    year, month = int(period[:4]), int(period[5:7])
    year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    return f"{year:04d}-{month:02d}"


def month_figures(workbook, period):
    """Cifras clave del mes: del resumen del cierre si ya está cerrado; si no, calculadas en vivo. None si faltan parámetros."""
    closed = workbook["11_Cierres_Mensuales"]
    match = closed[closed["periodo"].map(text) == period]
    if not match.empty:
        row = match.iloc[0]
        return {"ventas": to_number(row["ventas_pago_unico_cop"]) or 0.0, "cierres": to_number(row["ventas_cerradas"]) or 0.0,
                "care": to_number(row["ingreso_care_cop"]) or 0.0}
    try:
        summary = payroll.liquidate(workbook, period)["resumen"]
    except payroll.PayrollError:
        return None
    return {"ventas": summary["ventas_pago_unico_cop"], "cierres": summary["ventas_cerradas"], "care": summary["ingreso_care_cop"]}


def kpi_deltas(workbook, period):
    """Comparativa contra el mes anterior: {'ventas': (valor, delta_texto|None), ...}. Sin dato previo no inventa porcentajes."""
    now, before = month_figures(workbook, period), month_figures(workbook, previous_month(period))
    if now is None:
        return {}
    out = {}
    for key in ("ventas", "cierres", "care"):
        delta = None
        if before and before[key]:
            change = 100 * (now[key] - before[key]) / before[key]
            delta = f"{change:+.0f} % vs mes anterior"
        out[key] = (now[key], delta)
    return out


def bottlenecks(workbook, today=None, stuck_days=10):
    """Alertas accionables: ventas estancadas, cobros pendientes, tareas vencidas e instalaciones sin terminar."""
    today = today or today_cot()
    alerts = []
    for _, sale in workbook["2_Clientes_Ventas"].iterrows():
        stage, created = text(sale["etapa_embudo"]), text(sale["fecha_creacion"])[:10]
        if stage in SALE_STAGES[:4] and created:
            days = (today - date.fromisoformat(created)).days
            if days >= stuck_days:
                alerts.append(("warning", f"{text(sale['empresa_nombre'])} lleva {days} días en «{stage}»", "Define el siguiente paso o márcala como perdida."))
    from sava_app.actions import pending_amount
    for _, sale in workbook["2_Clientes_Ventas"].iterrows():
        if text(sale["etapa_embudo"]) in CLOSED_STAGES:
            pending = pending_amount(sale, workbook["8_Pagos"])
            if pending > 0:
                alerts.append(("info", f"{text(sale['empresa_nombre'])}: falta cobrar ${pending:,.0f}".replace(",", "."), "La comisión se causa sobre lo recibido."))
    overdue = {}
    for _, task in workbook["3_Tareas"].iterrows():
        if text(task["estado"]) != "Completada" and text(task["fecha_limite"]) and text(task["fecha_limite"])[:10] < today.isoformat():
            overdue[text(task["asignado_a_id"])] = overdue.get(text(task["asignado_a_id"]), 0) + 1
    names = {text(u["user_id"]): text(u["nombre_completo"]) for _, u in workbook["1_Usuarios"].iterrows()}
    for user_id, count in sorted(overdue.items(), key=lambda kv: -kv[1]):
        alerts.append(("error" if count >= 3 else "warning", f"{names.get(user_id, user_id)} tiene {count} {'tarea vencida' if count == 1 else 'tareas vencidas'}", "Revisa el tablero Kanban."))
    return alerts


def smart_alerts(workbook, parameters, today=None):
    """Alertas del perfil maestro ordenadas por gravedad (tope anual, mes por cerrar, cuellos de botella)."""
    order = {"error": 0, "warning": 1, "info": 2, "success": 3}
    items = [(level, message, "") for level, message in month_alerts(workbook, parameters, today)] + bottlenecks(workbook, today)
    return sorted(items, key=lambda item: order.get(item[0], 9))


def conversion(funnel_counts):
    """Conversión acumulada: [(etapa, ventas que llegaron hasta ahí o más lejos, % respecto de la etapa anterior)].

    ``funnel_counts`` cuenta ventas por etapa ACTUAL; una venta en «Cierre» ya pasó por las anteriores, por eso se acumula
    de atrás hacia adelante y el porcentaje nunca supera el 100 %.
    """
    stages, running, reached = list(funnel_counts), 0, {}
    for stage in reversed(stages):
        running += funnel_counts[stage]
        reached[stage] = running
    rows, previous = [], None
    for stage in stages:
        rows.append((stage, reached[stage], round(100 * reached[stage] / previous) if previous else None))
        previous = reached[stage] or previous
    return rows


def revenue_history(workbook, period, months=6):
    """Ventas de pago único de los últimos ``months`` meses (incluido ``period``): [(periodo, ventas_cop)]. Omite meses sin cifras."""
    periods = [period]
    for _ in range(months - 1):
        periods.append(previous_month(periods[-1]))
    history = []
    for item in reversed(periods):
        figures = month_figures(workbook, item)
        if figures is not None:
            history.append((item, float(figures["ventas"])))
    return history


def recent_activity(workbook, limit=8):
    """Últimas acciones de la bitácora: [(fecha_hora, descripción, persona)]. Solo para quien ya puede ver la bitácora (dirección)."""
    log = workbook["7_Log_Trazabilidad"]
    names = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in workbook["1_Usuarios"].iterrows()}
    ordered = log.assign(_t=log["timestamp_cot"].map(text)).sort_values("_t", ascending=False).head(limit)
    return [(text(r["timestamp_cot"]).replace("T", " ")[:16], f"{text(r['accion'])}" + (f" · {text(r['entidad_id'])}" if text(r["entidad_id"]) else ""),
             names.get(text(r["usuario_id"]), text(r["usuario_id"]))) for _, r in ordered.iterrows()]
