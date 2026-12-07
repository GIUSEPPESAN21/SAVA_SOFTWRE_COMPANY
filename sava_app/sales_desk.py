"""Caja de ventas: registrar en UN paso una venta del catálogo y el dinero recibido, con o sin datos del cliente.

Lógica pura (sin Streamlit). Una sola escritura (``write_multi``) crea la venta, la cierra con su orden del mes (para el escalón
de comisión), crea la tarea de SAVA Setup si aplica y registra los pagos recibidos repartidos por concepto. Es idempotente:
el ID de la venta y de cada pago lo fija quien llama, así que un doble clic no duplica nada.

Una venta «sin cliente» no guarda datos personales (ni decisor, ni teléfono, ni correo): solo una descripción libre como
«Venta de mostrador». Por eso no exige la autorización de la Ley 1581 de 2012. Si después se quieren los datos del cliente,
se completan en la tabla de ventas con su autorización.

SAVA no emite factura electrónica DIAN: este registro es el control interno de ventas y recaudo.
"""
from sava_app import auth, catalog, pipeline, rules
from sava_app.data import DataError, append_unique, replace_values, write_multi
from sava_app.schema import ANONYMOUS_SEGMENT, PAYMENT_CONCEPTS, SEGMENTS, text, today_cot

OTHER_PLAN = "otro"  # ingreso por fuera del catálogo (por ejemplo, desarrollo a la medida): valor y concepto libres
CLIENT_FIELDS = ("empresa_nombre", "contacto_nombre", "telefono", "correo_cliente", "ciudad")


def method_note(method, notes=""):
    """Notas del pago con el medio al inicio: «[Nequi] cuota 1». El medio se lee después con ``ledger.payment_method``."""
    method = text(method) or "Otro"
    if method not in catalog.PAYMENT_METHODS:
        method = "Otro"
    rest = text(notes)
    return (f"[{method}] {rest}" if rest else f"[{method}]")[:300]


def build_quote(parameters, fields):
    """Cotización del pedido: catálogo o, para «otro», una sola línea con el concepto y el valor escritos."""
    plan = fields.get("plan")
    if plan == OTHER_PLAN:
        amount = int(fields.get("valor_otro") or 0)
        concept = text(fields.get("concepto_otro")) or "Desarrollo a la medida"
        if amount <= 0:
            raise DataError("Escribe el valor de la venta.")
        if concept not in PAYMENT_CONCEPTS:
            raise DataError("Concepto de pago no reconocido.")
        care = concept == "SAVA Care"
        line = {"producto": "SAVA Care" if care else text(fields.get("producto_otro")) or "Otro", "concepto": concept,
                "detalle": text(fields.get("descripcion")) or concept, "monto": amount}
        return {"plan": OTHER_PLAN, "producto": line["producto"], "lineas": [line], "valor_unico_cop": 0 if care else amount,
                "pago_inicial_cop": amount, "mensualidad_cop": amount if care else 0, "incluye_care": care,
                "incluye_setup": concept == "SAVA Setup", "max_cuotas": 1, "notas": [], "mensualidades_restantes": 0}
    if plan not in catalog.PLAN_BY_KEY:
        raise DataError("Elige un plan del catálogo.")
    try:
        return catalog.quote_plan(parameters, plan, bool(fields.get("con_setup")), int(fields.get("nfc_cantidad") or 0),
                                  bool(fields.get("nfc_promo")), int(fields.get("care_meses") or 1))
    except ValueError as exc:
        raise DataError(f"{exc} Ve a Ajustes → Parámetros y precios → «Actualizar lista de precios».") from exc


def sale_row(fields, quote, day):
    """Fila de ``2_Clientes_Ventas`` (aún en etapa 4: el cierre lo aplica ``pipeline.apply_stage``)."""
    client = fields.get("cliente") or None
    if client:
        company = text(client.get("empresa_nombre")).strip()
        if not company:
            raise DataError("Escribe el nombre del cliente o del negocio.")
        if not client.get("consentimiento"):
            raise DataError("Se requiere la autorización de tratamiento de datos (Ley 1581 de 2012) para guardar los datos del cliente.")
        segment = client.get("segmento") if client.get("segmento") in SEGMENTS else SEGMENTS[0]
        personal = {k: text(client.get(k))[:200] for k in CLIENT_FIELDS}
        consent = True
    else:
        description = text(fields.get("descripcion")).strip() or "Venta sin cliente registrado"
        personal = {"empresa_nombre": description[:200], "contacto_nombre": "", "telefono": "", "correo_cliente": "",
                    "ciudad": text(fields.get("ciudad"))[:100]}
        segment, consent = ANONYMOUS_SEGMENT, False
    detail = " + ".join(line["detalle"] for line in quote["lineas"])
    installments = max(1, min(int(fields.get("cuotas") or 1), quote["max_cuotas"]))
    payment_text = "Pago único" if installments == 1 else f"{installments} cuotas"
    return personal | {
        "venta_id": fields["venta_id"], "segmento": segment, "cumple_filtro_3de4": "", "etapa_embudo": "4. Demo 48h y Propuesta",
        "producto": quote["producto"], "incluye_setup": bool(quote["incluye_setup"]), "incluye_care": bool(quote["incluye_care"]),
        "valor_unico_cop": int(quote["valor_unico_cop"]), "valor_mensual_cop": int(quote["mensualidad_cop"]),
        "forma_pago": f"{payment_text} · {text(fields.get('medio')) or 'Otro'} · {detail}"[:100], "monto_recaudado_cop": 0,
        "orden_cierre_mes": "", "autorizacion_datos_1581": consent, "fecha_creacion": day.isoformat(), "fecha_cierre": "",
        "vendedor_id": fields["vendedor_id"], "covendedor_id": "",
    }


def register_sale(store, user, fields, today=None):
    """Registra venta + cierre + pagos en un commit. Devuelve un resumen con lo creado.

    ``fields``: venta_id, pago_id (prefijo de los pagos), plan, con_setup, nfc_cantidad, nfc_promo, care_meses, cliente (dict
    o ``None``), descripcion, vendedor_id, monto_recibido (int COP), medio, fecha (date), notas, cuotas; para el plan «otro»:
    valor_otro, concepto_otro.
    """
    day = fields.get("fecha") or today or today_cot()
    received = int(fields.get("monto_recibido") or 0)
    if received < 0:
        raise DataError("El monto recibido no puede ser negativo.")
    summary = {}

    def mutate(sheets, fresh_user):
        auth.check_register_payment(fresh_user)
        parameters = rules.read_parameters(sheets["0_Parametros"])
        quote = build_quote(parameters, fields)
        row = sale_row(fields, quote, day)
        sales = sheets["2_Clientes_Ventas"]
        if (sales["venta_id"].map(text) == row["venta_id"]).any():
            summary.update({"venta_id": row["venta_id"], "repetida": True})
            return  # idempotente: un reintento no crea otra venta ni otros pagos
        sheets["2_Clientes_Ventas"] = append_unique(sales, "venta_id", row)
        effects = pipeline.apply_stage(sheets, fresh_user, row["venta_id"], "5. Cierre", day,
                                       {"follow_up": bool(fields.get("cliente")), "installer_id": fields["vendedor_id"]})
        payments = catalog.allocate(quote["lineas"], received)
        for index, (concept, amount) in enumerate(payments, start=1):
            sheets["8_Pagos"] = append_unique(sheets["8_Pagos"], "pago_id", {
                "pago_id": f"{fields['pago_id']}-{index}", "venta_id": row["venta_id"], "fecha_pago": day.isoformat(),
                "monto_cop": int(amount), "concepto": concept, "registrado_por_id": fresh_user["id"],
                "notas": method_note(fields.get("medio"), fields.get("notas"))})
        collected = sum(amount for _, amount in payments)
        sheets["2_Clientes_Ventas"] = replace_values(sheets["2_Clientes_Ventas"], "venta_id", row["venta_id"],
                                                     {"monto_recaudado_cop": collected})
        summary.update({"venta_id": row["venta_id"], "repetida": False, "pagos": payments, "recibido_cop": collected,
                        "pago_inicial_cop": quote["pago_inicial_cop"], "pendiente_cop": max(0, quote["pago_inicial_cop"] - collected),
                        "efectos": effects, "cliente": row["empresa_nombre"]})

    label = "venta con cliente" if fields.get("cliente") else "venta sin cliente"
    write_multi(store, user, mutate, "registrar venta", fields["venta_id"], f"{label}: plan {fields.get('plan')}, recibido {received}",
                modulo="2_Clientes_Ventas")
    return summary
