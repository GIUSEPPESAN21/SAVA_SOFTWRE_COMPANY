"""Liquidación mensual determinista: honorarios, comisiones, bono de equipo, horas extra y reparto 60/40.

Implementa la cláusula séptima de los contratos SAVA-CPS-2026 y el «Modelo Financiero 2026»:

* Base: pagos recibidos de Licencia, Entrada de suscripción o de Basic, Desarrollo a la medida y SAVA Setup.
  SAVA Care (mensualidad) NO comisiona ni genera bono.
* Escalón por orden de cierre de la VENTA en su mes: ventas 1 y 2 -> 10 % cerrador + 5 % bono;
  desde la 3.ª -> 13 % + 7 %. Se paga en el mes en que entra el pago y en proporción a lo recibido.
* Cerrador: ``vendedor_id`` (y ``covendedor_id``: partes iguales). Si cierra el CEO (rol Lider) solo
  se causa el bono. Sin vendedor registrado no se causa comisión (regla: registrar antes del cierre).
* Bono de equipo: en partes iguales entre contratistas activos (rol Empleado).
* SAVA NFC no comisiona: ``nfc.bono_equipo_pct`` (50 %) de cada venta va al bono del equipo y el resto queda para SAVA.
* Reparto: 60 % CEO / 40 % bolsa (honorarios + comisiones + bono + horas extra + reserva).
* Horas extra autorizadas (es_hora_extra) a la tarifa parametrizada.

Todos los porcentajes y tarifas salen de ``0_Parametros``; sin ellos no se calcula nada.
"""
from collections import defaultdict

from sava_app import goals as goal_pace
from sava_app.rules import parameter_number, read_parameters, split_exact
from sava_app.schema import (
    CLOSED_STAGES, COMMISSIONABLE_CONCEPTS, NON_PROGRAM_PRODUCTS, ROLE_EMPLOYEE, normalize_role, text, to_number, today_cot, truthy,
)

# Parámetro opcional por mes: día en que arrancan las metas de ese mes (p. ej. «metas.dia_inicio.2026-12» = 10 porque
# el plan de diciembre corre del 10 al 31). Sin él, el ritmo se mide desde el día 1.
GOAL_START_PREFIX = "metas.dia_inicio."


def goal_start_key(period):
    return f"{GOAL_START_PREFIX}{period}"

REQUIRED_PAYROLL_KEYS = (
    "comision.cerrador_1_2_pct", "comision.bono_grupal_1_2_pct", "comision.cerrador_3_mas_pct",
    "comision.bono_grupal_3_mas_pct", "reparto.ceo_pct", "reparto.bolsa_equipo_pct",
    "contratista.hora_extra_cop", "contratista.honorarios_mes_cop",
)


class PayrollError(RuntimeError):
    """Faltan parámetros u orden de cierre para liquidar."""


def month_of(value):
    return text(value)[:7]


def contractors(users, period):
    """Contratistas con contrato vigente en el periodo: rol Empleado, activos y sin baja anterior."""
    rows = []
    for _, user in users.iterrows():
        if normalize_role(user["rol"]) != ROLE_EMPLOYEE:
            continue
        baja, inicio = text(user["fecha_baja"])[:7], text(user["fecha_inicio"])[:7]
        if inicio and inicio > period:
            continue  # aún no empezaba
        if baja and baja < period:
            continue  # se dio de baja en un mes anterior
        if not baja and not truthy(user["activo"]):
            continue  # desactivado sin fecha de baja
        rows.append(user)
    return rows


def closing_orders(ventas):
    """venta_id -> orden de cierre en su mes (usa orden_cierre_mes o lo deriva por fecha_cierre)."""
    orders, by_month = {}, defaultdict(list)
    for _, sale in ventas.iterrows():
        closed = text(sale["fecha_cierre"])
        if not closed:
            continue
        stored = to_number(sale["orden_cierre_mes"])
        if stored:
            orders[text(sale["venta_id"])] = int(stored)
        else:
            by_month[closed[:7]].append((closed, text(sale["venta_id"])))
    for entries in by_month.values():
        for position, (_, venta_id) in enumerate(sorted(entries), start=1):
            orders.setdefault(venta_id, position)
    return orders


def _params(workbook):
    parameters = read_parameters(workbook["0_Parametros"])
    missing = [key for key in REQUIRED_PAYROLL_KEYS if parameter_number(parameters, key) is None]
    if missing:
        raise PayrollError("Faltan parámetros para liquidar: " + ", ".join(missing))
    return parameters


def liquidate(workbook, period):
    """Liquidación del mes ``period`` (AAAA-MM). Devuelve dict con filas por persona y totales."""
    p = _params(workbook)
    num = lambda key: parameter_number(p, key)  # noqa: E731
    users, ventas, pagos, tareas = (workbook[n] for n in ("1_Usuarios", "2_Clientes_Ventas", "8_Pagos", "3_Tareas"))
    team = contractors(users, period)
    team_ids = [text(u["user_id"]) for u in team]
    orders = closing_orders(ventas)
    sales = {text(s["venta_id"]): s for _, s in ventas.iterrows()}

    commission, bono_pool = defaultdict(float), 0.0
    one_time = care = commissionable = nfc = 0.0
    nfc_pct = (parameter_number(p, "nfc.bono_equipo_pct") or 0.0) / 100  # sin el parámetro, el NFC no genera bono
    warnings, detail = [], []
    for _, payment in pagos.iterrows():
        if month_of(payment["fecha_pago"]) != period:
            continue
        amount, concept, venta_id = to_number(payment["monto_cop"]) or 0.0, text(payment["concepto"]), text(payment["venta_id"])
        if concept == "SAVA NFC":  # no comisiona: una parte va al bono del equipo y el resto queda para SAVA
            one_time += amount
            nfc += amount
            bono_pool += amount * nfc_pct if team_ids else 0.0
            continue
        if concept not in COMMISSIONABLE_CONCEPTS:
            care += amount
            continue
        one_time += amount
        sale = sales.get(venta_id)
        order = orders.get(venta_id)
        if sale is None or not order or text(sale["etapa_embudo"]) not in CLOSED_STAGES:
            warnings.append(f"Pago {text(payment['pago_id'])}: la venta {venta_id} no está cerrada; no causa comisión ni bono todavía.")
            continue
        commissionable += amount
        tier = 1 if order <= 2 else 2
        close_pct = num("comision.cerrador_1_2_pct" if tier == 1 else "comision.cerrador_3_mas_pct") / 100
        bono_pct = num("comision.bono_grupal_1_2_pct" if tier == 1 else "comision.bono_grupal_3_mas_pct") / 100
        sellers = [text(sale["vendedor_id"]), text(sale["covendedor_id"])]
        sellers = [s for s in sellers if s]
        if not sellers:
            warnings.append(f"Venta {venta_id}: sin vendedor_id; no se causó comisión (debe registrarse antes del cierre).")
        share = amount * close_pct / len(sellers) if sellers else 0.0
        for seller in sellers:
            if seller in team_ids:  # el CEO (Lider) no cobra comisión: solo se causa el bono
                commission[seller] += share
        bono_pool += amount * bono_pct if team_ids else 0.0
        detail.append({"venta_id": venta_id, "pago_id": text(payment["pago_id"]), "orden": order, "escalon": tier,
                       "base_cop": amount, "comision_cop": amount * close_pct if any(s in team_ids for s in sellers) else 0.0,
                       "bono_cop": amount * bono_pct})

    overtime = defaultdict(float)
    for _, task in tareas.iterrows():
        if truthy(task["es_hora_extra"]):
            reference = text(task["fecha_completada"]) or text(task["fecha_asignacion"])
            if reference[:7] == period:
                overtime[text(task["asignado_a_id"])] += (to_number(task["horas_reales"]) or 0.0) * num("contratista.hora_extra_cop")

    bono = dict(zip(sorted(team_ids), split_exact(bono_pool, len(team_ids))))
    rows = []
    for user in team:
        user_id = text(user["user_id"])
        fee = to_number(user["honorarios_mes_cop"])
        fee = num("contratista.honorarios_mes_cop") if fee is None else fee
        total = round(fee) + round(commission[user_id]) + bono.get(user_id, 0) + round(overtime[user_id])
        rows.append({
            "user_id": user_id, "nombre": text(user["nombre_completo"]), "honorarios_cop": round(fee),
            "comision_cop": round(commission[user_id]), "bono_equipo_cop": bono.get(user_id, 0),
            "horas_extra_cop": round(overtime[user_id]), "total_cop": round(total),
        })
    totals = {key: sum(row[key] for row in rows) for key in
              ("honorarios_cop", "comision_cop", "bono_equipo_cop", "horas_extra_cop", "total_cop")}
    ceo_pct, pool_pct = num("reparto.ceo_pct") / 100, num("reparto.bolsa_equipo_pct") / 100
    ceo_share, pool = one_time * ceo_pct, one_time * pool_pct
    reserve = pool - totals["honorarios_cop"] - totals["comision_cop"] - totals["bono_equipo_cop"] - totals["horas_extra_cop"]
    summary = {
        "periodo": period, "ventas_cerradas": sum(1 for sale in sales.values() if month_of(sale["fecha_cierre"]) == period),
        "ventas_pago_unico_cop": round(one_time), "ingreso_care_cop": round(care),
        "recaudo_total_cop": round(one_time + care), "ventas_nfc_cop": round(nfc), "ceo_60_cop": round(ceo_share), "bolsa_40_cop": round(pool),
        "reserva_cop": round(reserve), "queda_ceo_cop": round(ceo_share + reserve), "base_comisionable_cop": round(commissionable),
        **{key: totals[key] for key in ("honorarios_cop", "comision_cop", "bono_equipo_cop", "horas_extra_cop")},
    }
    return {"filas": rows, "resumen": summary, "advertencias": warnings, "detalle": detail}


def month_tier_status(workbook, period):
    """Cuántas ventas se cerraron en el mes y en qué escalón está el equipo (para motivar)."""
    count = sum(1 for _, s in workbook["2_Clientes_Ventas"].iterrows()
                if month_of(s["fecha_cierre"]) == period and text(s["producto"]) not in NON_PROGRAM_PRODUCTS)
    return {"cierres": count, "escalon": 1 if count < 3 else 2, "faltan_para_escalon_2": max(0, 3 - count)}


def goal_progress(workbook, period, user_id=None, today=None):
    """Metas del mes por persona. 'Cierres' y 'Ventas (COP)' se calculan solos; el resto lo reporta cada persona.

    Cada fila trae además su ritmo (``goals.pace``): estado, lo esperado a hoy, lo que falta, cuánto por día hábil
    y la proyección al cierre del mes.
    """
    today = today or today_cot()
    start_day = to_number(read_parameters(workbook["0_Parametros"]).get(goal_start_key(period))) or 1
    metas = workbook["9_Metas"]
    ventas, pagos = workbook["2_Clientes_Ventas"], workbook["8_Pagos"]
    names = {text(u["user_id"]): text(u["nombre_completo"]) for _, u in workbook["1_Usuarios"].iterrows()}
    rows = []
    for _, meta in metas.iterrows():
        owner = text(meta["user_id"])
        if text(meta["periodo"]) != period or (user_id and owner != user_id):
            continue
        indicator, target = text(meta["indicador"]), to_number(meta["objetivo"]) or 0.0
        done = to_number(meta["logrado"]) or 0.0
        mine = {text(s["venta_id"]) for _, s in ventas.iterrows() if owner in (text(s["vendedor_id"]), text(s["covendedor_id"]))}
        if indicator == "Cierres":
            done = float(sum(1 for _, s in ventas.iterrows() if text(s["venta_id"]) in mine and month_of(s["fecha_cierre"]) == period))
        elif indicator == "Ventas (COP)":
            done = float(sum((to_number(pg["monto_cop"]) or 0.0) for _, pg in pagos.iterrows()
                             if text(pg["venta_id"]) in mine and month_of(pg["fecha_pago"]) == period
                             and text(pg["concepto"]) in COMMISSIONABLE_CONCEPTS))
        rhythm = goal_pace.pace(target, done, period, today, start_day)
        rows.append({"meta_id": text(meta["meta_id"]), "user_id": owner, "Persona": names.get(owner, owner),
                     "Indicador": indicator, "Objetivo": target, "Logrado": done,
                     "Avance %": round(100 * done / target) if target else 0,
                     "automatico": indicator in ("Cierres", "Ventas (COP)"),
                     "Ritmo": rhythm["estado"], "Esperado": rhythm["esperado"], "Faltan": rhythm["faltan"],
                     "Por día": rhythm["por_dia"], "Proyección": rhythm["proyeccion"], "Días restantes": rhythm["dias_restantes"]})
    return rows
