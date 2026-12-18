"""Liquidación mensual determinista: honorarios, comisión, bono de equipo, horas extra, reserva y reparto 25/75.

Implementa la cláusula séptima de los contratos SAVA-CPS-2026 (otrosíes N.º 1 y N.º 2) y el Modelo Financiero 2026:

* Base de comisión y bono: pagos de Licencia, Entrada de suscripción o de Basic, Desarrollo a la medida, SAVA Setup
  y el PRIMER mes de SAVA Care de un SAVA Basic o de una suscripción (cobrado con la venta). Las mensualidades
  siguientes de SAVA Care, el NFC y los impuestos no comisionan.
* Sin escalón: ``comision.vendedor_pct`` (10 %) para quien vende y ``comision.bono_integrante_pct`` (5 %) para CADA
  contratista. El 5 % de Joseph queda en la empresa. Se paga en el mes en que entra el pago y en proporción a lo recibido.
* Vendedor: ``vendedor_id`` (y ``covendedor_id``: partes iguales). Si vende Joseph (rol Lider) solo se causa el bono.
  Sin vendedor registrado no se causa comisión (regla: registrar antes del cierre).
* SAVA NFC no comisiona: ``nfc.bono_equipo_pct`` (50 %) de cada venta es bono repartido por igual entre los contratistas.
* Honorarios: ``contratista.honorarios_mes_cop.AAAA-MM`` si existe (p. ej. $170.000 en 2026-12); si no, el valor de la
  persona en ``1_Usuarios``; si no, ``contratista.honorarios_mes_cop`` ($130.000 desde enero de 2027).
* Horas extra autorizadas (es_hora_extra) a ``contratista.hora_extra_cop``.
* Reparto: utilidad = todo lo recibido en el mes − pago al equipo. Primero se aparta lo que falte para tener un mes de
  honorarios como reserva (``reserva.saldo_cop`` es lo que ya hay); del resto, ``reparto.sava_pct`` (25 %) es de SAVA y
  el 75 % es de Joseph. Si la utilidad es negativa, la diferencia se cubre con la reserva.

Todos los porcentajes y tarifas salen de ``0_Parametros``; sin ellos no se calcula nada. Dinero en enteros COP.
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
    "comision.vendedor_pct", "comision.bono_integrante_pct", "reparto.sava_pct", "nfc.bono_equipo_pct",
    "contratista.hora_extra_cop", "contratista.honorarios_mes_cop",
)
FEE_PREFIX = "contratista.honorarios_mes_cop."
FIRST_CARE_PRODUCTS = ("SAVA Basic", "SAVA Stock (Suscripción)")  # el 1.er mes de Care de estos planes comisiona


def fee_key(period):
    return f"{FEE_PREFIX}{period}"


ADVANCE_PREFIX = "contratista.honorarios_anticipados_cop."


def advance_key(period):
    return f"{ADVANCE_PREFIX}{period}"


def advance_for(parameters, period):
    """Honorarios del mes que Joseph ya pagó de su bolsillo (total del equipo, COP). 0 si no hay anticipo."""
    value = parameter_number(parameters, advance_key(period))
    return max(0, int(round(value))) if value is not None else 0


def recovery(income, team_cost, fees, advance):
    """Cuánto del anticipo de honorarios recupera Joseph con lo recibido en el mes.

    Lo recibido paga primero comisiones, bonos y horas extra; lo que sigue devuelve el anticipo (hasta los honorarios
    del mes) y solo después van la reserva y el reparto 25/75.
    """
    advance = min(int(advance), int(fees))
    variable = int(team_cost) - int(fees)
    recovered = max(0, min(advance, int(income) - variable))
    return {"anticipo_cop": advance, "recuperado_cop": recovered, "por_recuperar_cop": advance - recovered}


def fee_for(parameters, user, period):
    """Honorarios del mes: parámetro del periodo > valor de la persona > valor general."""
    by_period = parameter_number(parameters, fee_key(period))
    if by_period is not None:
        return int(round(by_period))
    own = to_number(user.get("honorarios_mes_cop"))
    return int(round(own if own is not None else parameter_number(parameters, "contratista.honorarios_mes_cop")))


def split_month(income, team_cost, fees, reserve_balance, sava_pct):
    """Reserva y reparto 25/75 del mes (enteros COP). Lo usan la liquidación y la meta de la empresa."""
    profit = int(income) - int(team_cost)
    needed = max(0, int(fees) - int(reserve_balance))
    reserve = max(0, min(needed, profit))
    remainder = max(0, profit - reserve)
    sava = remainder * int(sava_pct) // 100
    return {"utilidad_cop": profit, "reserva_cop": reserve, "sava_cop": sava, "joseph_cop": remainder - sava,
            "falta_cop": max(0, -profit)}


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


def _params(workbook):
    parameters = read_parameters(workbook["0_Parametros"])
    missing = [key for key in REQUIRED_PAYROLL_KEYS if parameter_number(parameters, key) is None]
    if missing:
        raise PayrollError("Faltan parámetros para liquidar: " + ", ".join(missing))
    return parameters


def first_care_payments(pagos, ventas):
    """pago_id del primer pago de SAVA Care de cada SAVA Basic o suscripción (es el que se cobra con la venta)."""
    products = {text(v["venta_id"]): text(v["producto"]) for _, v in ventas.iterrows()}
    first = {}
    for _, payment in pagos.iterrows():
        venta_id = text(payment["venta_id"])
        if text(payment["concepto"]) != "SAVA Care" or products.get(venta_id) not in FIRST_CARE_PRODUCTS:
            continue
        key = (text(payment["fecha_pago"])[:10], text(payment["pago_id"]))
        if venta_id not in first or key < first[venta_id]:
            first[venta_id] = key
    return {pago_id for _, pago_id in first.values()}


def liquidate(workbook, period):
    """Liquidación del mes ``period`` (AAAA-MM). Devuelve dict con filas por persona, resumen, advertencias y detalle."""
    p = _params(workbook)
    num = lambda key: parameter_number(p, key)  # noqa: E731
    users, ventas, pagos, tareas = (workbook[n] for n in ("1_Usuarios", "2_Clientes_Ventas", "8_Pagos", "3_Tareas"))
    team = contractors(users, period)
    team_ids = [text(u["user_id"]) for u in team]
    sales = {text(s["venta_id"]): s for _, s in ventas.iterrows()}
    first_care = first_care_payments(pagos, ventas)
    seller_pct, bonus_pct, nfc_pct = num("comision.vendedor_pct"), num("comision.bono_integrante_pct"), num("nfc.bono_equipo_pct")

    commission, bonus = defaultdict(float), defaultdict(float)
    one_time = care = commissionable = nfc = 0.0
    warnings, detail = [], []
    for _, payment in pagos.iterrows():
        if month_of(payment["fecha_pago"]) != period:
            continue
        amount, concept, venta_id = to_number(payment["monto_cop"]) or 0.0, text(payment["concepto"]), text(payment["venta_id"])
        pago_id = text(payment["pago_id"])
        if concept == "SAVA NFC":  # no comisiona: una parte es bono del equipo y el resto queda para SAVA
            one_time += amount
            nfc += amount
            for uid, share in zip(team_ids, split_exact(amount * nfc_pct / 100, len(team_ids))):
                bonus[uid] += share
            continue
        if concept == "SAVA Care":
            care += amount
            if pago_id not in first_care:
                continue  # mensualidades siguientes: no comisionan
        else:
            if concept not in COMMISSIONABLE_CONCEPTS:
                care += amount
                continue
            one_time += amount
        sale = sales.get(venta_id)
        if sale is None or not text(sale["fecha_cierre"]) or text(sale["etapa_embudo"]) not in CLOSED_STAGES:
            warnings.append(f"Pago {pago_id}: la venta {venta_id} no está cerrada; no causa comisión ni bono todavía.")
            continue
        commissionable += amount
        sellers = [s for s in (text(sale["vendedor_id"]), text(sale["covendedor_id"])) if s]
        if not sellers:
            warnings.append(f"Venta {venta_id}: sin vendedor_id; no se causó comisión (debe registrarse antes del cierre).")
        share = amount * seller_pct / 100 / len(sellers) if sellers else 0.0
        paid = 0.0
        for seller in sellers:
            if seller in team_ids:  # si vende Joseph (Lider) no hay comisión: solo se causa el bono
                commission[seller] += share
                paid += share
        for uid in team_ids:
            bonus[uid] += amount * bonus_pct / 100
        detail.append({"venta_id": venta_id, "pago_id": pago_id, "base_cop": amount, "comision_cop": paid,
                       "bono_cop": amount * bonus_pct / 100 * len(team_ids)})

    overtime = defaultdict(float)
    for _, task in tareas.iterrows():
        if truthy(task["es_hora_extra"]):
            reference = text(task["fecha_completada"]) or text(task["fecha_asignacion"])
            if reference[:7] == period:
                overtime[text(task["asignado_a_id"])] += (to_number(task["horas_reales"]) or 0.0) * num("contratista.hora_extra_cop")

    rows = []
    for user in team:
        user_id = text(user["user_id"])
        fee = fee_for(p, user, period)
        row = {"user_id": user_id, "nombre": text(user["nombre_completo"]), "honorarios_cop": fee,
               "comision_cop": round(commission[user_id]), "bono_equipo_cop": round(bonus[user_id]),
               "horas_extra_cop": round(overtime[user_id])}
        row["total_cop"] = row["honorarios_cop"] + row["comision_cop"] + row["bono_equipo_cop"] + row["horas_extra_cop"]
        rows.append(row)
    totals = {key: sum(row[key] for row in rows) for key in
              ("honorarios_cop", "comision_cop", "bono_equipo_cop", "horas_extra_cop", "total_cop")}
    income = round(one_time + care)
    split = split_month(income, totals["total_cop"], totals["honorarios_cop"], num("reserva.saldo_cop") or 0, num("reparto.sava_pct"))
    summary = {
        "periodo": period, "ventas_cerradas": sum(1 for sale in sales.values() if month_of(sale["fecha_cierre"]) == period),
        "ventas_pago_unico_cop": round(one_time), "ingreso_care_cop": round(care), "recaudo_total_cop": income,
        "ventas_nfc_cop": round(nfc), "base_comisionable_cop": round(commissionable), "equipo_cop": totals["total_cop"],
        **{key: totals[key] for key in ("honorarios_cop", "comision_cop", "bono_equipo_cop", "horas_extra_cop")},
        **split,
        **recovery(income, totals["total_cop"], totals["honorarios_cop"], advance_for(p, period)),
    }
    return {"filas": rows, "resumen": summary, "advertencias": warnings, "detalle": detail}


def month_closes(workbook, period):
    """Ventas de programas cerradas en el mes (Setup, NFC y Care solos no cuentan)."""
    return sum(1 for _, s in workbook["2_Clientes_Ventas"].iterrows()
               if month_of(s["fecha_cierre"]) == period and text(s["producto"]) not in NON_PROGRAM_PRODUCTS)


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
