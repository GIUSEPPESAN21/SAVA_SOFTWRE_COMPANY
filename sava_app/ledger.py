"""Dinero recibido: totales de caja por día, semana, mes y año, por concepto, por medio y por producto (lógica pura).

Todo sale de ``8_Pagos`` (pagos que ya entraron) y de ``2_Clientes_Ventas`` (lo que falta por cobrar). Los meses ya cerrados y
archivados se suman desde ``11_Cierres_Mensuales`` en la serie mensual y en el año, sin contar dos veces. Las fechas se cortan en
hora de Colombia (America/Bogota); el dinero es ``int`` en COP.
"""
import re
from collections import defaultdict
from datetime import date, timedelta

from sava_app.catalog import PAYMENT_METHODS
from sava_app.schema import CLOSED_STAGES, ONE_TIME_CONCEPTS, text, to_number, today_cot

_METHOD = re.compile(r"^\[([^\]]{1,30})\]")


def payment_method(notes):
    """Medio de pago guardado al inicio de las notas («[Nequi] …»); «Sin dato» si no se registró."""
    match = _METHOD.match(text(notes))
    if not match:
        return "Sin dato"
    method = match.group(1).strip()
    return method if method in PAYMENT_METHODS else "Otro"


def _int(value):
    return int(round(to_number(value) or 0))


def _date(value):
    try:
        return date.fromisoformat(text(value)[:10])
    except ValueError:
        return None


def payments_table(workbook):
    """Pagos con fecha, monto entero, medio y producto de su venta: [{pago_id, fecha, monto, concepto, medio, venta_id, cliente, producto}]."""
    sales = {text(s["venta_id"]): s for _, s in workbook["2_Clientes_Ventas"].iterrows()}
    rows = []
    for _, payment in workbook["8_Pagos"].iterrows():
        day = _date(payment["fecha_pago"])
        if day is None:
            continue
        sale = sales.get(text(payment["venta_id"]))
        rows.append({
            "pago_id": text(payment["pago_id"]), "fecha": day, "monto": _int(payment["monto_cop"]), "concepto": text(payment["concepto"]),
            "medio": payment_method(payment["notas"]), "venta_id": text(payment["venta_id"]),
            "cliente": text(sale["empresa_nombre"]) if sale is not None else "", "producto": text(sale["producto"]) if sale is not None else "",
        })
    return rows


def receivable(workbook):
    """Por cobrar: valor único de las ventas cerradas menos lo recibido que no es mensualidad (nunca negativo)."""
    paid = defaultdict(int)
    for _, payment in workbook["8_Pagos"].iterrows():
        if text(payment["concepto"]) in ONE_TIME_CONCEPTS:
            paid[text(payment["venta_id"])] += _int(payment["monto_cop"])
    total = 0
    for _, sale in workbook["2_Clientes_Ventas"].iterrows():
        if text(sale["etapa_embudo"]) in CLOSED_STAGES:
            total += max(0, _int(sale["valor_unico_cop"]) - paid[text(sale["venta_id"])])
    return total


def money_summary(workbook, today=None):
    """Resumen de caja para el tablero. ``today`` es la fecha de Colombia (inyectable en pruebas)."""
    today = today or today_cot()
    rows = payments_table(workbook)
    week_start = today - timedelta(days=today.weekday())
    month, year = today.strftime("%Y-%m"), today.year

    def total(predicate):
        return sum(r["monto"] for r in rows if predicate(r["fecha"]))

    archived = {text(c["periodo"]): _int(c["recaudo_total_cop"]) for _, c in workbook["11_Cierres_Mensuales"].iterrows()}
    by_month = defaultdict(int)
    for row in rows:
        by_month[row["fecha"].strftime("%Y-%m")] += row["monto"]
    for period, amount in archived.items():
        by_month[period] += amount
    in_month = [r for r in rows if r["fecha"].strftime("%Y-%m") == month]

    def group(key, source):
        out = defaultdict(int)
        for row in source:
            out[row[key] or "Sin dato"] += row["monto"]
        return dict(sorted(out.items(), key=lambda item: -item[1]))

    closed_this_month = sum(1 for _, s in workbook["2_Clientes_Ventas"].iterrows() if text(s["fecha_cierre"])[:7] == month)
    return {
        "hoy": total(lambda d: d == today), "semana": total(lambda d: week_start <= d <= today), "mes": total(lambda d: d.strftime("%Y-%m") == month),
        "anio": total(lambda d: d.year == year) + sum(v for p, v in archived.items() if p[:4] == str(year)),
        "historico": sum(r["monto"] for r in rows) + sum(archived.values()), "por_cobrar": receivable(workbook),
        "pagos_mes": len(in_month), "ventas_mes": closed_this_month,
        "por_concepto_mes": group("concepto", in_month), "por_medio_mes": group("medio", in_month), "por_producto_mes": group("producto", in_month),
        "serie_mensual": [{"periodo": p, "monto": by_month[p]} for p in last_periods(today, 12)],
    }


def last_periods(today, count):
    """Los últimos ``count`` periodos AAAA-MM terminando en el mes de ``today`` (en orden cronológico)."""
    year, month = today.year, today.month
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return out[::-1]
