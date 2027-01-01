"""Calendario del equipo: mes, semana y día con lo registrado en Ventas (ventas nuevas, pagos, reuniones, pendientes y cierres).

Lógica pura (sin Streamlit): recibe el workbook que la app ya filtró por rol, así que respeta la privacidad de las reuniones
(``scope_workbook``). Todo texto de la hoja se escapa antes de entrar al HTML.
"""
import calendar
from datetime import date, datetime, timedelta
from html import escape

from sava_app import theme
from sava_app.schema import CLOSED_STAGES, OUTREACH_SHEET, shown, text, to_number

MONTHS_ES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")
WEEKDAYS_ES = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")
WEEKDAYS_SHORT = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")

KIND_MEETING, KIND_TASK, KIND_CLOSE, KIND_SALE, KIND_PAY, KIND_FOLLOW = "reunion", "tarea", "cierre", "venta", "pago", "seguimiento"
ALL_KINDS = (KIND_SALE, KIND_MEETING, KIND_TASK, KIND_FOLLOW, KIND_CLOSE, KIND_PAY)
KIND_LABELS = {KIND_SALE: "Ventas nuevas", KIND_MEETING: "Reuniones", KIND_TASK: "Pendientes", KIND_FOLLOW: "Seguimientos",
               KIND_CLOSE: "Cierres de venta", KIND_PAY: "Pagos"}
EVENT_TONES = {
    "Privada Interna": "violet", "Sesión Quincenal Equipo": "teal", "Diagnóstico Cliente (30m)": "info",
    "Demo Cliente (48h)": "orange", "Instalación SAVA Setup": "pink",
}
MAX_CHIPS = 3


# --- fechas ---------------------------------------------------------------------------------------------------

def month_title(year, month):
    return f"{MONTHS_ES[month - 1].capitalize()} {year}"


def long_date(day):
    return f"{WEEKDAYS_ES[day.weekday()]} {day.day} de {MONTHS_ES[day.month - 1]} de {day.year}"


def shift_month(year, month, delta):
    index = year * 12 + (month - 1) + delta
    return index // 12, index % 12 + 1


def month_weeks(year, month):
    """Semanas (lunes a domingo) que cubren el mes, con los días vecinos para completar las filas."""
    return calendar.Calendar(firstweekday=0).monthdatescalendar(year, month)


def week_days(day):
    monday = day - timedelta(days=day.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


def shift_cursor(day, mode, delta):
    """Mueve el día seleccionado según la vista: un mes, una semana o un día."""
    if mode == "Mes":
        year, month = shift_month(day.year, day.month, delta)
        return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))
    return day + timedelta(days=7 * delta if mode == "Semana" else delta)


def view_range(day, mode):
    if mode == "Mes":
        weeks = month_weeks(day.year, day.month)
        return weeks[0][0], weeks[-1][-1]
    if mode == "Semana":
        days = week_days(day)
        return days[0], days[-1]
    return day, day


def _parse(value):
    value = text(value)
    if not value:
        return None, ""
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        try:
            return date.fromisoformat(value[:10]), ""
        except ValueError:
            return None, ""
    has_time = len(value) > 10
    return moment.date(), moment.strftime("%H:%M") if has_time else ""


# --- elementos --------------------------------------------------------------------------------------------------

def collect_items(workbook, start, end, kinds=ALL_KINDS, today=None):
    """Elementos del calendario entre ``start`` y ``end`` (incluidos), ordenados por día, hora y título."""
    today = today or date.today()
    names = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in workbook["1_Usuarios"].iterrows()}
    sales = {text(r["venta_id"]): text(r["empresa_nombre"]) for _, r in workbook["2_Clientes_Ventas"].iterrows()}
    forecasts = {text(r["venta_id"]): _forecast_text(r) for _, r in workbook["2_Clientes_Ventas"].iterrows()}
    items = []
    if KIND_MEETING in kinds:
        for _, event in workbook["6_Calendario_Eventos"].iterrows():
            day, clock = _parse(event["fecha_inicio_iso"])
            if day is None or not start <= day <= end:
                continue
            _, end_clock = _parse(event["fecha_fin_iso"])
            cancelled = text(event["estado"]) == "Cancelada"
            where = text(event["ubicacion_o_link"])
            detail = " · ".join(part for part in (text(event["modalidad"]), where, sales.get(text(event["venta_id"]), "")) if part)
            items.append({
                "date": day, "time": clock, "end": end_clock, "title": text(event["titulo"]), "kind": KIND_MEETING, "label": shown(event["tipo_evento"]),
                "tone": "neutral" if cancelled else EVENT_TONES.get(text(event["tipo_evento"]), "info"), "owner": names.get(text(event["responsable_id"]), ""),
                "detail": detail, "status": text(event["estado"]), "id": text(event["evento_id"]),
            })
    if KIND_TASK in kinds:
        for _, task in workbook["3_Tareas"].iterrows():
            day, _ = _parse(task["fecha_limite"])
            if day is None or not start <= day <= end or text(task["estado"]) == "Completada":
                continue
            items.append({
                "date": day, "time": "", "end": "", "title": text(task["titulo"]), "kind": KIND_TASK, "label": "Pendiente",
                "tone": "warning", "owner": names.get(text(task["asignado_a_id"]), ""),
                "detail": sales.get(text(task["venta_id"]), "") + forecasts.get(text(task["venta_id"]), ""),
                "status": text(task["estado"]), "id": text(task["tarea_id"]),
            })
    if KIND_FOLLOW in kinds and OUTREACH_SHEET in workbook:
        for _, row in workbook[OUTREACH_SHEET].iterrows():
            day, _ = _parse(row["proximo_contacto"])
            if day is None or not start <= day <= end or text(row["estado"]) == "No contactar":
                continue
            items.append({
                "date": day, "time": "", "end": "", "title": f"Seguimiento · {text(row['negocio_nombre'])}", "kind": KIND_FOLLOW,
                "label": "Seguimiento por WhatsApp", "tone": "orange", "owner": names.get(text(row["responsable_id"]), ""),
                "detail": text(row["estado"]), "status": text(row["estado"]), "id": text(row["prospecto_id"]),
            })
    if KIND_CLOSE in kinds:
        for _, sale in workbook["2_Clientes_Ventas"].iterrows():
            day, _ = _parse(sale["fecha_cierre"])
            if day is None or not start <= day <= end or text(sale["etapa_embudo"]) not in CLOSED_STAGES:
                continue
            items.append({
                "date": day, "time": "", "end": "", "title": f"Cierre · {text(sale['empresa_nombre'])}", "kind": KIND_CLOSE, "label": "Cierre de venta",
                "tone": "success", "owner": names.get(text(sale["vendedor_id"]), ""), "detail": text(sale["producto"]), "status": text(sale["etapa_embudo"]),
                "id": text(sale["venta_id"]),
            })
    if KIND_SALE in kinds:
        for _, sale in workbook["2_Clientes_Ventas"].iterrows():
            day, _ = _parse(sale["fecha_creacion"])
            if day is None or not start <= day <= end or text(sale["etapa_embudo"]) == "Perdido":
                continue
            items.append({
                "date": day, "time": "", "end": "", "title": f"Nueva · {text(sale['empresa_nombre'])}", "kind": KIND_SALE, "label": "Venta registrada",
                "tone": "info", "owner": names.get(text(sale["vendedor_id"]), ""), "detail": text(sale["producto"]), "status": text(sale["etapa_embudo"]),
                "id": text(sale["venta_id"]),
            })
    if KIND_PAY in kinds:
        for _, payment in workbook["8_Pagos"].iterrows():
            day, _ = _parse(payment["fecha_pago"])
            if day is None or not start <= day <= end:
                continue
            amount = f"$ {to_number(payment['monto_cop']) or 0:,.0f}".replace(",", ".")
            items.append({
                "date": day, "time": "", "end": "", "title": f"Pago {amount} · {sales.get(text(payment['venta_id']), '')}".rstrip(" ·"), "kind": KIND_PAY,
                "label": "Pago recibido", "tone": "teal", "owner": "", "detail": text(payment["concepto"]), "status": "", "id": text(payment["pago_id"]),
            })
    return sorted(items, key=lambda i: (i["date"], i["time"] or "99:99", i["title"]))


def _forecast_text(sale):
    """« · Pronóstico $350.000» para tareas de una venta abierta (vacío si está cerrada, perdida o sin valor)."""
    value = to_number(sale["valor_unico_cop"])
    stage = text(sale["etapa_embudo"])
    if not value or stage in CLOSED_STAGES or stage == "Perdido":
        return ""
    return " · Pronóstico $" + f"{int(round(value)):,}".replace(",", ".")


def group_by_day(items):
    grouped = {}
    for item in items:
        grouped.setdefault(item["date"], []).append(item)
    return grouped


# --- HTML -------------------------------------------------------------------------------------------------------

def _chip(item):
    fg, bg, _, solid = theme.TONES.get(item["tone"], theme.TONES["neutral"])
    clock = f"{item['time']} " if item["time"] else ""
    return (f'<span class="ev" title="{escape(item["label"])} · {escape(item["title"])}" style="color:{fg};background:{bg};border-left-color:{solid}">'
            f'{escape(clock)}{escape(item["title"])}</span>')


def _day_cell(day, by_day, today, selected, month, limit):
    classes = ["day"]
    if month is not None and day.month != month:
        classes.append("out")
    if day == today:
        classes.append("today")
    if day == selected:
        classes.append("sel")
    items = by_day.get(day, [])
    chips = "".join(_chip(i) for i in items[:limit])
    more = f'<span class="more">+{len(items) - limit} más</span>' if len(items) > limit else ""
    return f'<div class="{" ".join(classes)}"><span class="n">{day.day}</span>{chips}{more}</div>'


def month_html(year, month, by_day, today, selected=None, limit=MAX_CHIPS):
    head = "".join(f"<div>{name}</div>" for name in WEEKDAYS_SHORT)
    weeks = "".join(f'<div class="week">{"".join(_day_cell(d, by_day, today, selected, month, limit) for d in week)}</div>' for week in month_weeks(year, month))
    return f'<div class="sv-cal"><div class="head">{head}</div>{weeks}</div>'


def week_html(days, by_day, today, selected=None):
    head = "".join(f"<div>{WEEKDAYS_SHORT[d.weekday()]} {d.day}</div>" for d in days)
    cells = "".join(_day_cell(d, by_day, today, selected, None, 12) for d in days)
    return f'<div class="sv-cal tall"><div class="head">{head}</div><div class="week">{cells}</div></div>'


def agenda_item_html(item):
    _, _, _, solid = theme.TONES.get(item["tone"], theme.TONES["neutral"])
    clock = item["time"] + (f" – {item['end']}" if item["end"] else "") if item["time"] else "Todo el día"
    owner = f" · {escape(item['owner'])}" if item["owner"] else ""
    status = f" · {escape(item['status'])}" if item["kind"] == KIND_MEETING and item["status"] else ""
    return (f'<div class="sv-agenda-item" style="border-left-color:{solid}"><div class="time">{escape(clock)}</div><div>'
            f'<div class="ttl">{escape(item["title"])} {theme.pill_html(item["label"], item["tone"])}</div>'
            f'<div class="det">{escape(item["detail"])}{owner}{status}</div></div></div>')


def agenda_html(items, today=None, empty="No hay nada programado."):
    if not items:
        return f'<div class="sv-empty"><div class="big"><span class="msi" aria-hidden="true">event_busy</span></div><b>{escape(empty)}</b></div>'
    out = []
    for day, day_items in group_by_day(items).items():
        tag = " · hoy" if today and day == today else ""
        out.append(f'<div class="sv-agenda-day">{escape(long_date(day))}{tag}</div>' + "".join(agenda_item_html(i) for i in day_items))
    return "".join(out)


def legend_html(kinds=ALL_KINDS):
    parts = []
    if KIND_MEETING in kinds:
        parts += [(label, EVENT_TONES[label]) for label in EVENT_TONES]
    if KIND_TASK in kinds:
        parts += [("Pendiente", "warning")]
    if KIND_FOLLOW in kinds:
        parts += [("Seguimiento por WhatsApp", "orange")]
    if KIND_CLOSE in kinds:
        parts += [("Cierre de venta", "success")]
    if KIND_SALE in kinds:
        parts += [("Venta registrada", "info")]
    if KIND_PAY in kinds:
        parts += [("Pago recibido", "teal")]
    return '<div class="sv-legend">' + "".join(f'<span><i style="background:{theme.TONES[t][3]}"></i>{escape(l)}</span>' for l, t in parts) + "</div>"
