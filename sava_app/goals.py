"""Ritmo de las metas del mes (lógica pura, sin Streamlit).

Responde, para cada meta: ¿cuánto se esperaba llevar a hoy?, ¿vamos en ritmo?, ¿cuánto falta y cuánto hay
que hacer por día hábil para cumplir?, y ¿dónde terminaríamos el mes si seguimos igual?

Días hábiles: lunes a viernes, sin los festivos de fecha fija de Colombia (1 ene, 1 may, 20 jul, 7 ago,
8 dic, 25 dic). Los festivos que se trasladan a lunes (Ley 51 de 1983) no se descuentan: el ritmo es una
guía, no un cálculo laboral.
"""
from calendar import monthrange
from datetime import date

FIXED_HOLIDAYS = ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))

# Estados del ritmo, del mejor al peor (el orden se usa para ordenar y para el resumen).
DONE, ON_TRACK, AT_RISK, BEHIND, NOT_STARTED = "Cumplida", "En ritmo", "En riesgo", "Atrasada", "Por empezar"
STATUS_ORDER = (BEHIND, AT_RISK, ON_TRACK, DONE, NOT_STARTED)
STATUS_TONES = {DONE: "success", ON_TRACK: "info", AT_RISK: "warning", BEHIND: "danger", NOT_STARTED: "neutral"}
ON_TRACK_RATIO, AT_RISK_RATIO = 0.9, 0.6  # logrado / esperado a hoy


def is_business_day(day):
    return day.weekday() < 5 and (day.month, day.day) not in FIXED_HOLIDAYS


def business_days(start, end):
    """Días hábiles entre ``start`` y ``end``, ambos incluidos (0 si el rango está vacío)."""
    if end < start:
        return 0
    total = 0
    for ordinal in range(start.toordinal(), end.toordinal() + 1):
        total += is_business_day(date.fromordinal(ordinal))
    return total


def period_bounds(period, start_day=1):
    """Primer y último día de la ventana de la meta para «AAAA-MM» (``start_day`` permite metas que arrancan a mitad de mes)."""
    year, month = (int(part) for part in str(period)[:7].split("-"))
    last = monthrange(year, month)[1]
    return date(year, month, min(max(int(start_day or 1), 1), last)), date(year, month, last)


def pace(target, done, period, today, start_day=1):
    """Ritmo de una meta. Devuelve un dict con números listos para mostrar (enteros donde corresponde).

    * ``esperado``: lo que debería llevarse a hoy si el objetivo se reparte por igual entre los días hábiles.
    * ``faltan`` y ``por_dia``: lo que queda y cuánto hay que hacer por cada día hábil restante (incluido hoy).
    * ``proyeccion``: dónde terminaría el mes al ritmo actual (``None`` si aún no hay días transcurridos).
    """
    target, done = max(float(target or 0), 0.0), max(float(done or 0), 0.0)
    start, end = period_bounds(period, start_day)
    total = business_days(start, end)
    if today < start:
        elapsed = 0
    elif today > end:
        elapsed = total
    else:
        elapsed = business_days(start, today)
    remaining = business_days(max(today, start), end)  # incluye hoy si es hábil; 0 si el mes ya terminó
    expected = target * elapsed / total if total else target
    left = max(target - done, 0.0)
    if target and done >= target:
        status = DONE
    elif today < start or elapsed == 0:
        status = NOT_STARTED
    elif expected <= 0 or done / expected >= ON_TRACK_RATIO:
        status = ON_TRACK
    elif done / expected >= AT_RISK_RATIO:
        status = AT_RISK
    else:
        status = BEHIND
    projection = (done * total / elapsed) if elapsed else None
    return {
        "estado": status,
        "esperado": expected,
        "faltan": left,
        "por_dia": (left / remaining) if remaining and left else 0.0,
        "dias_habiles": total,
        "dias_transcurridos": elapsed,
        "dias_restantes": remaining,
        "proyeccion": projection,
    }


def summary(rows):
    """Conteo por estado de una lista de metas ya enriquecidas con ``Ritmo``."""
    counts = {status: 0 for status in STATUS_ORDER}
    for row in rows:
        counts[row.get("Ritmo", NOT_STARTED)] = counts.get(row.get("Ritmo", NOT_STARTED), 0) + 1
    return counts


def attention(rows, limit=3):
    """Las metas que más piden acción (atrasadas y en riesgo primero, luego la que más falta por día)."""
    flagged = [r for r in rows if r.get("Ritmo") in (BEHIND, AT_RISK)]
    flagged.sort(key=lambda r: (STATUS_ORDER.index(r["Ritmo"]), -(r.get("Por día") or 0)))
    return flagged[:limit]


def per_day_text(value, money=False):
    """«~2 por día hábil» o «$ 150.000 por día hábil»; redondea hacia arriba lo que se cuenta en unidades."""
    if not value:
        return ""
    if money:
        return f"$ {value:,.0f}".replace(",", ".") + " por día hábil"
    whole = int(-(-value // 1))  # techo: 1,2 contactos por día son 2 en la práctica
    return f"{whole} por día hábil"


def _amount(value, money):
    shown = f"{value:,.0f}".replace(",", ".")
    return f"$ {shown}" if money else shown


def next_step_text(row):
    """Lo que hay que hacer para cumplir la meta, en una línea: «Faltan 12 · 2 por día hábil»."""
    status, money = row.get("Ritmo"), row.get("Indicador") == "Ventas (COP)"
    left = row.get("Faltan") or 0
    if status == DONE:
        return "Meta cumplida"
    if status == NOT_STARTED and not row.get("Logrado"):
        return f"Por empezar · {_amount(row.get('Objetivo') or 0, money)} en el mes"
    if not row.get("Días restantes"):
        return f"Faltaron {_amount(-(-left // 1), money)}" if left else "Meta cumplida"
    count = left if money else -(-left // 1)
    return f"Faltan {_amount(count, money)} · {per_day_text(row.get('Por día') or 0, money)}"


def projection_text(row):
    """«Al ritmo actual: 18 de 25» (o vacío si aún no hay días transcurridos)."""
    projection = row.get("Proyección")
    if projection is None or row.get("Ritmo") in (DONE, NOT_STARTED):
        return ""
    money = row.get("Indicador") == "Ventas (COP)"
    return f"Al ritmo actual: {_amount(projection, money)} de {_amount(row.get('Objetivo') or 0, money)}"
