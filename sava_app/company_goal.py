"""Meta de ventas de la empresa como lista para marcar, con el saldo del mes calculado al instante.

Lógica pura (sin Streamlit). Cada mes tiene un plan guardado en ``0_Parametros`` como una fila
``meta_empresa.<AAAA-MM>`` cuyo valor es JSON::

    {"honorarios_cop": 170000,
     "items": [{"id": "1", "producto": "basic", "vendedor_id": "U-002", "cliente": "", "hecho": false,
                "venta_id": "VTA-..."}, ...]}

Cada venta de la meta puede apuntar a un prospecto de ``2_Clientes_Ventas`` (``venta_id``): cuando ese prospecto llega a
Cierre en el embudo, la casilla se marca sola. Si Joseph ya pagó los honorarios del mes de su bolsillo
(``contratista.honorarios_anticipados_cop.AAAA-MM``), el saldo muestra cuánto de ese anticipo recupera con lo vendido.

Esquema de pagos vigente: el mismo de la liquidación (``payroll``), con los mismos parámetros de ``0_Parametros``:
10 % para quien vende (contratista), 5 % para cada contratista, NFC 50 % al bono, honorarios del mes, reserva de
nómina y reparto 25 % SAVA / 75 % Joseph. Si un parámetro falta, se usa su valor base de ``rules.PARAMETER_DEFAULTS``.

Todo el dinero es entero en COP.
"""
import json

from sava_app.payroll import recovery, split_month
from sava_app.rules import PARAMETER_DEFAULTS
from sava_app.schema import CLOSED_STAGES, text, to_number

PREFIX = "meta_empresa."
PROGRAM, NFC = "programa", "nfc"

# producto -> (nombre, claves de precio que se suman, tipo)
PRODUCTS = {
    "basic": ("SAVA Basic + 1.er mes de SAVA Care", ("precio.basic_cop", "precio.care_mensual_cop"), PROGRAM),
    "suscripcion": ("SAVA Stock suscripción + 1.er mes de SAVA Care", ("precio.stock_suscripcion_cop", "precio.care_mensual_cop"), PROGRAM),
    "licencia": ("SAVA Stock licencia", ("precio.stock_licencia_cop",), PROGRAM),
    "setup": ("SAVA Setup", ("precio.setup_cop",), PROGRAM),
    "nfc_par": ("SAVA NFC · par en promoción", ("precio.nfc_promo_par_cop",), NFC),
    "nfc": ("SAVA NFC · unidad", ("precio.nfc_cop",), NFC),
}

RATE_KEYS = ("comision.vendedor_pct", "comision.bono_integrante_pct", "nfc.bono_equipo_pct", "reparto.sava_pct", "reserva.saldo_cop")

# Meta de diciembre de 2026 (decisión de Joseph, 17-dic-2026): 2 SAVA Basic + 9 NFC (2 pares + 5 unidades).
DECEMBER_2026 = ("2026-12", 170000, ["basic", "basic", "nfc_par", "nfc_par", "nfc", "nfc", "nfc", "nfc", "nfc"])


class GoalError(ValueError):
    """Plan de meta inválido."""


def plan_key(period):
    return f"{PREFIX}{str(period)[:7]}"


def unit_price(parameters, product):
    if product not in PRODUCTS:
        raise GoalError(f"Producto desconocido: {product}.")
    total = 0
    for key in PRODUCTS[product][1]:
        value = to_number(parameters.get(key))
        if value is None:
            raise GoalError(f"Falta el precio «{key}» en Parámetros.")
        total += int(round(value))
    return total


def rate(parameters, key):
    value = to_number(parameters.get(key))
    return int(round(value)) if value is not None else int(PARAMETER_DEFAULTS[key][0])


def default_plan(period, contractor_ids, fee_cop):
    """Plan inicial del mes. Diciembre de 2026 trae la meta acordada; los demás meses empiezan vacíos.

    Reparto inicial de vendedores en diciembre (editable): 1.er contratista, un Basic y las unidades NFC;
    2.º contratista, el otro Basic y los pares.
    """
    period = str(period)[:7]
    if period != DECEMBER_2026[0]:
        return {"honorarios_cop": int(fee_cop), "items": []}
    first = contractor_ids[0] if contractor_ids else ""
    second = contractor_ids[1] if len(contractor_ids) > 1 else first
    sellers = {"basic": [first, second], "nfc_par": [second, second], "nfc": [first] * 5}
    items, used = [], {key: 0 for key in sellers}
    for number, product in enumerate(DECEMBER_2026[2], start=1):
        seller = sellers[product][used[product]]
        used[product] += 1
        items.append({"id": str(number), "producto": product, "vendedor_id": seller, "cliente": "", "hecho": False, "venta_id": ""})
    return {"honorarios_cop": DECEMBER_2026[1], "items": items}


def normalize(plan):
    """Valida y limpia un plan (lanza GoalError)."""
    if not isinstance(plan, dict):
        raise GoalError("El plan debe ser un objeto.")
    fee = to_number(plan.get("honorarios_cop"))
    if fee is None or fee < 0:
        raise GoalError("Los honorarios del mes deben ser un número positivo.")
    items, seen = [], set()
    for raw in plan.get("items") or []:
        product = text(raw.get("producto"))
        if product not in PRODUCTS:
            raise GoalError(f"Producto desconocido: {product or '(vacío)'}.")
        item_id = text(raw.get("id")) or str(len(items) + 1)
        while item_id in seen:
            item_id = f"{item_id}b"
        seen.add(item_id)
        items.append({"id": item_id, "producto": product, "vendedor_id": text(raw.get("vendedor_id")),
                      "cliente": text(raw.get("cliente"))[:120], "hecho": bool(raw.get("hecho")),
                      "venta_id": text(raw.get("venta_id"))[:64]})
    if len(items) > 60:
        raise GoalError("Una meta mensual admite máximo 60 ventas.")
    return {"honorarios_cop": int(round(fee)), "items": items}


def read_plan(parameters, period):
    """Plan guardado del mes o None."""
    raw = parameters.get(plan_key(period))
    if not raw:
        return None
    try:
        return normalize(json.loads(raw))
    except (json.JSONDecodeError, TypeError) as exc:
        raise GoalError(f"El plan guardado de {period} no es legible.") from exc


def dump_plan(plan):
    return json.dumps(normalize(plan), ensure_ascii=False, separators=(",", ":"))


def _split(amount, ids):
    """Reparte ``amount`` en partes enteras iguales; el residuo va a los primeros."""
    if not ids:
        return {}
    base, rest = divmod(int(amount), len(ids))
    return {uid: base + (1 if index < rest else 0) for index, uid in enumerate(ids)}


def link_sales(plan, sales):
    """Plan con el estado del embudo: una venta de la meta cuyo prospecto ya está en Cierre (o después) cuenta como
    hecha, y el cliente se toma del prospecto. ``sales``: filas de ``2_Clientes_Ventas`` (DataFrame).

    Devuelve (plan, ids cerrados en el embudo). No cambia el plan guardado.
    """
    plan = normalize(plan)
    rows = {text(r["venta_id"]): r for _, r in sales.iterrows()} if sales is not None and len(sales) else {}
    closed = set()
    for item in plan["items"]:
        sale = rows.get(item["venta_id"])
        if sale is None:
            continue
        if text(sale["etapa_embudo"]) in CLOSED_STAGES:
            item["hecho"] = True
            closed.add(item["id"])
        name = text(sale["empresa_nombre"])
        if name and not item["cliente"]:
            item["cliente"] = name
    return plan, closed


def balance(plan, parameters, contractor_ids, only_done=True, advance=0):
    """Saldo del mes con las ventas marcadas (``only_done``) o con la meta completa.

    Devuelve ingreso, pago de cada contratista (honorarios, comisión, bono), equipo, utilidad,
    reserva, SAVA, Joseph y lo que falta para cubrir honorarios.
    """
    plan = normalize(plan)
    ids = [uid for uid in contractor_ids if uid]
    commission_pct = rate(parameters, "comision.vendedor_pct")
    bonus_pct = rate(parameters, "comision.bono_integrante_pct")
    nfc_pct = rate(parameters, "nfc.bono_equipo_pct")
    fee = plan["honorarios_cop"]
    people = {uid: {"honorarios_cop": fee, "comision_cop": 0, "bono_cop": 0} for uid in ids}
    income = 0
    for item in plan["items"]:
        if only_done and not item["hecho"]:
            continue
        amount = unit_price(parameters, item["producto"])
        income += amount
        if PRODUCTS[item["producto"]][2] == PROGRAM:
            if item["vendedor_id"] in people:
                people[item["vendedor_id"]]["comision_cop"] += amount * commission_pct // 100
            for uid in ids:
                people[uid]["bono_cop"] += amount * bonus_pct // 100
        else:
            for uid, share in _split(amount * nfc_pct // 100, ids).items():
                people[uid]["bono_cop"] += share
    for person in people.values():
        person["total_cop"] = person["honorarios_cop"] + person["comision_cop"] + person["bono_cop"]
    team = sum(person["total_cop"] for person in people.values())
    fees = fee * len(ids)
    split = split_month(income, team, fees, rate(parameters, "reserva.saldo_cop"), rate(parameters, "reparto.sava_pct"))
    return {"ingreso_cop": income, "equipo_cop": team, "honorarios_total_cop": fees, "personas": people,
            "utilidad_cop": split["utilidad_cop"], "reserva_cop": split["reserva_cop"], "sava_cop": split["sava_cop"],
            "joseph_cop": split["joseph_cop"], "falta_honorarios_cop": split["falta_cop"],
            **recovery(income, team, fees, advance)}


def progress(plan, parameters):
    """Avance de la meta: ventas marcadas, total y porcentaje del ingreso."""
    plan = normalize(plan)
    total = sum(unit_price(parameters, item["producto"]) for item in plan["items"])
    done = sum(unit_price(parameters, item["producto"]) for item in plan["items"] if item["hecho"])
    count = sum(1 for item in plan["items"] if item["hecho"])
    return {"hechas": count, "total": len(plan["items"]), "ingreso_cop": done, "meta_cop": total,
            "pct": round(100 * done / total) if total else 0}


def set_done(plan, item_id, done):
    plan = normalize(plan)
    for item in plan["items"]:
        if item["id"] == item_id:
            item["hecho"] = bool(done)
            return plan
    raise GoalError("Esa venta ya no está en la meta.")
