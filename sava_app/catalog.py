"""Catálogo de productos y planes de SAVA (lógica pura, sin Streamlit).

Fuente: «SAVA SOFTWARE - Plan de Empresa 2026» v5.0 (9-dic-2026), §3.1 «Lista oficial (desde el 9 de diciembre de 2026)»
y §3.2 «Combinaciones frecuentes». Los precios NO se codifican en la lógica: se leen de ``0_Parametros`` (claves ``precio.*``).
``PRICE_LIST_V4`` solo documenta los valores de esa versión para cargarlos o compararlos desde Administración.

Reglas del plan que se aplican aquí:

* SAVA Care es obligatorio en SAVA Basic y en la suscripción: ``care_meses`` mensualidades, la primera se paga al empezar.
* La licencia todo incluido ya trae SAVA Setup, 12 meses de SAVA Care y 2 etiquetas SAVA NFC: no se cobran aparte.
* SAVA NFC: precio por etiqueta; promoción de 2 por el precio del par si el cliente sigue a @savasoftware (no se combina con
  otros descuentos, así que la promoción solo aplica a pares completos).
* SAVA Flow no hace parte del portafolio (Plan de Empresa v5.0).
* SAVA no emite factura electrónica DIAN: estos valores son la venta de SAVA, no un documento tributario.

Todo el dinero es ``int`` en pesos colombianos (COP).
"""
from dataclasses import dataclass, field

from sava_app.schema import text, to_number

PRICE_VERSION = "Plan de Empresa 2026 v5.0 (lista desde el 9-dic-2026)"

# clave -> (valor, descripción). Valores tomados literalmente del Plan de Empresa v5.0, §3.1 (el nombre de la constante se conserva).
PRICE_LIST_V4 = {
    "precio.basic_cop": ("350000", "SAVA Basic: entrada (COP). Plantilla estándar cerrada; SAVA Care obligatorio."),
    "precio.stock_suscripcion_cop": ("950000", "SAVA Stock suscripción: entrada (COP), 1 pago o 2 cuotas; SAVA Care obligatorio."),
    "precio.stock_licencia_cop": ("4000000", "SAVA Stock licencia todo incluido (COP), hasta 3 cuotas: Setup, 12 meses de Care y 2 NFC."),
    "precio.setup_cop": ("400000", "SAVA Setup: instalación, carga del inventario y capacitación de hasta 10 personas (COP)."),
    "precio.care_mensual_cop": ("90000", "SAVA Care mensual (COP). Se cobra solo durante los meses de Care."),
    "precio.care_meses": ("6", "Meses de SAVA Care que se cobran en Basic y suscripción (el 1.º con la venta)."),
    "precio.licencia_care_meses": ("12", "Meses de SAVA Care incluidos en la licencia."),
    "precio.nfc_cop": ("40000", "SAVA NFC: etiqueta programada, precio por unidad (COP)."),
    "precio.nfc_promo_par_cop": ("70000", "SAVA NFC: 2 etiquetas por este valor si el cliente sigue a @savasoftware (COP)."),
}

BASIC, SUBSCRIPTION, LICENSE = "SAVA Basic", "SAVA Stock (Suscripción)", "SAVA Stock (Licencia)"
SETUP, CARE, NFC = "SAVA Setup", "SAVA Care", "SAVA NFC"

# Concepto del libro de pagos (8_Pagos) para cada línea cobrada.
LINE_CONCEPT = {BASIC: "Entrada Basic", SUBSCRIPTION: "Entrada suscripción", LICENSE: "Licencia", SETUP: "SAVA Setup",
                CARE: "SAVA Care", NFC: "SAVA NFC"}
# Plan Comercial dic-2026: «El pago va siempre a la cuenta de Joseph, con soporte escrito. Nadie recibe efectivo.»
PAYMENT_METHODS = ("Transferencia", "Nequi", "Daviplata", "Tarjeta", "Otro")


@dataclass(frozen=True)
class Plan:
    key: str
    name: str
    product: str              # valor de ``producto`` en 2_Clientes_Ventas
    tagline: str
    for_whom: str
    includes: tuple
    entry_key: str = ""       # clave de precio de la entrada (vacío = sin entrada)
    care_required: bool = False
    setup_included: bool = False
    setup_optional: bool = True
    max_installments: int = 1
    nfc_included: int = 0
    tone: str = "info"
    extras: tuple = field(default_factory=tuple)


PLANS = (
    Plan("stock_suscripcion", "SAVA Stock · suscripción", SUBSCRIPTION, "Inventario y ventas con la marca del negocio",
         "Negocios de hasta 10 personas", ("Programa con el logo y los colores del negocio", "Carga del catálogo",
                                           "Lector de códigos de barras y alertas de stock mínimo", "Reportes PDF y resúmenes con IA"),
         entry_key="precio.stock_suscripcion_cop", care_required=True, max_installments=2, tone="info"),
    Plan("stock_licencia", "SAVA Stock · licencia todo incluido", LICENSE, "Uso permanente, todo incluido",
         "Empresas de más de 10 personas", ("Uso permanente (sin código fuente)", "SAVA Setup incluido", "12 meses de SAVA Care",
                                            "Usuarios por rol y refuerzo de capacitación a los 30 días", "Informe de procesos y 2 etiquetas SAVA NFC"),
         entry_key="precio.stock_licencia_cop", setup_included=True, setup_optional=False, max_installments=3, nfc_included=2, tone="violet"),
    Plan("basic", "SAVA Basic", BASIC, "Inventario y ventas, listo para usar", "Negocios pequeños que quieren empezar ya",
         ("Versión estándar cerrada, sin desarrollo a la medida", "Registro de productos y ventas", "Cuadre de caja diario",
          "Estadísticas del mes"), entry_key="precio.basic_cop", care_required=True, tone="teal"),
    Plan("setup", "SAVA Setup (solo instalación)", SETUP, "Instalación, carga inicial y capacitación", "Cualquier cliente",
         ("Instalación en computadores y celulares", "Carga inicial del inventario o catálogo", "Capacitación de hasta 10 personas"),
         entry_key="precio.setup_cop", setup_optional=False, tone="orange"),
    Plan("nfc", "SAVA NFC (solo etiquetas)", NFC, "Más seguidores y reseñas en Google", "Complemento de cualquier plan",
         ("Etiqueta para el mostrador, la mesa o la vitrina", "Los clientes la tocan con el celular y llegan a las redes, a una reseña en Google o al WhatsApp",
          "Programada con el enlace que el negocio elija", "Promoción: 2 por el precio del par si siguen a @savasoftware (no se combina con otros descuentos)"),
         setup_optional=False, tone="pink"),
    Plan("care", "SAVA Care (mensualidad)", CARE, "Soporte y mejoras", "Clientes que ya tienen SAVA",
         ("Alojamiento y copias de seguridad", "Soporte por WhatsApp", "Mejoras al programa"), setup_optional=False, tone="success"),
)
PLAN_BY_KEY = {plan.key: plan for plan in PLANS}


def price(parameters, key):
    """Precio entero (COP) de una clave de ``0_Parametros``; ``None`` si falta (nunca se inventa)."""
    value = to_number(parameters.get(key))
    return None if value is None else int(round(value))


def missing_prices(parameters):
    return [key for key in PRICE_LIST_V4 if price(parameters, key) is None]


def nfc_total(parameters, quantity, promo=False):
    """Total de ``quantity`` etiquetas NFC. Con promoción: cada par al precio del par; la impar suelta, a precio normal."""
    quantity = max(0, int(quantity or 0))
    unit = price(parameters, "precio.nfc_cop") or 0
    if not promo:
        return quantity * unit
    pairs, single = divmod(quantity, 2)
    return pairs * (price(parameters, "precio.nfc_promo_par_cop") or 0) + single * unit


def quote_plan(parameters, plan_key, with_setup=False, nfc_quantity=0, nfc_promo=False, care_months=1):
    """Cotización completa de un plan del catálogo.

    Devuelve las líneas a cobrar al empezar (``lineas``: concepto de pago, descripción y monto), el valor único (todo lo que no es
    Care), el pago al empezar (valor único + primer mes de Care cuando aplica), la mensualidad y cuántas mensualidades quedan.
    ``care_months`` solo se usa en el plan «SAVA Care» (mensualidades que se cobran ahora).
    """
    plan = PLAN_BY_KEY[plan_key]
    lines, notes = [], []
    if plan.entry_key:
        amount = price(parameters, plan.entry_key)
        if amount is None:
            raise ValueError(f"Falta el precio «{plan.entry_key}» en Parámetros.")
        lines.append({"producto": plan.product, "concepto": LINE_CONCEPT[plan.product], "detalle": plan.name, "monto": amount})
    if with_setup and plan.setup_optional:
        amount = price(parameters, "precio.setup_cop")
        if amount is None:
            raise ValueError("Falta el precio «precio.setup_cop» en Parámetros.")
        lines.append({"producto": SETUP, "concepto": LINE_CONCEPT[SETUP], "detalle": "SAVA Setup", "monto": amount})
    quantity = max(0, int(nfc_quantity or 0))
    if quantity:
        promo = bool(nfc_promo) and quantity >= 2
        label = f"SAVA NFC × {quantity}" + (" (promoción @savasoftware)" if promo else "")
        lines.append({"producto": NFC, "concepto": LINE_CONCEPT[NFC], "detalle": label, "monto": nfc_total(parameters, quantity, promo)})
    monthly = price(parameters, "precio.care_mensual_cop") or 0
    months_total = (price(parameters, "precio.care_meses") or 6) if plan.care_required else 0
    first_care = 0
    if plan.care_required:
        first_care = monthly
        lines.append({"producto": CARE, "concepto": LINE_CONCEPT[CARE], "detalle": "SAVA Care · mes 1", "monto": monthly})
    if plan.key == "care":
        months = max(1, int(care_months or 1))
        first_care = monthly * months
        lines.append({"producto": CARE, "concepto": LINE_CONCEPT[CARE], "detalle": f"SAVA Care · {months} mes(es)", "monto": first_care})
    if plan.key == "stock_licencia":
        notes.append(f"Incluye SAVA Setup, {price(parameters, 'precio.licencia_care_meses') or 12} meses de SAVA Care y "
                     f"{plan.nfc_included} etiquetas SAVA NFC.")
    one_time = sum(line["monto"] for line in lines if line["producto"] != CARE)
    start = sum(line["monto"] for line in lines)
    return {
        "plan": plan.key, "producto": plan.product, "lineas": lines, "valor_unico_cop": one_time, "pago_inicial_cop": start,
        "mensualidad_cop": monthly if (plan.care_required or plan.key == "care") else 0,
        "meses_care": months_total, "mensualidades_restantes": max(0, months_total - 1) if plan.care_required else 0,
        "incluye_care": plan.care_required or plan.key == "care" or plan.key == "stock_licencia",
        "incluye_setup": plan.setup_included or (with_setup and plan.setup_optional) or plan.key == "setup",
        "max_cuotas": plan.max_installments, "notas": notes,
    }


def allocate(lines, amount):
    """Reparte lo recibido (``amount``, COP) entre las líneas. Devuelve [(concepto, monto)] con montos > 0.

    Orden: primero el mes de SAVA Care que se paga al empezar (el plan lo cobra con el primer pago, también cuando la entrada va
    en cuotas), luego la entrada o licencia y SAVA Setup, y al final SAVA NFC. Así la primera cuota de una suscripción
    ($475.000 + $90.000) queda como $90.000 de Care y $475.000 de entrada.
    """
    remaining = max(0, int(amount or 0))
    order = sorted(lines, key=lambda line: {CARE: 0, NFC: 2}.get(line["producto"], 1))
    out = []
    for line in order:
        if remaining <= 0:
            break
        take = min(remaining, int(line["monto"]))
        if take > 0:
            out.append((line["concepto"], take))
            remaining -= take
    if remaining > 0 and out:  # se recibió más que lo cotizado: el excedente va a la entrada (o a la única línea) y queda a la vista
        index = next((i for i, (concept, _) in enumerate(out) if concept != LINE_CONCEPT[CARE]), 0)
        concept, value = out[index]
        out[index] = (concept, value + remaining)
    return out


def price_list_rows(parameters):
    """Lista de precios para mostrar: [{producto, precio, forma_pago, incluye}] con enteros COP (o ``None`` si falta)."""
    care, months = price(parameters, "precio.care_mensual_cop"), price(parameters, "precio.care_meses") or 6
    return [
        {"producto": "SAVA Basic", "precio": price(parameters, "precio.basic_cop"), "mensual": care,
         "pago": f"Entrada + primer mes de Care al empezar; Care × {months} meses", "incluye": "Plantilla estándar cerrada"},
        {"producto": "SAVA Stock · suscripción", "precio": price(parameters, "precio.stock_suscripcion_cop"), "mensual": care,
         "pago": f"Entrada en 1 pago o 2 cuotas; Care × {months} meses", "incluye": "Programa con la marca del negocio y carga del catálogo"},
        {"producto": "SAVA Stock · licencia", "precio": price(parameters, "precio.stock_licencia_cop"), "mensual": None,
         "pago": "Pago único, hasta 3 cuotas", "incluye": "Uso permanente, Setup, 12 meses de Care, usuarios por rol y 2 NFC"},
        {"producto": "SAVA Setup", "precio": price(parameters, "precio.setup_cop"), "mensual": None,
         "pago": "Pago único", "incluye": "Instalación, carga del inventario y capacitación de hasta 10 personas"},
        {"producto": "SAVA Care", "precio": None, "mensual": care, "pago": f"{months} meses (el 1.º con la venta); después, $0",
         "incluye": "Alojamiento, copias, soporte por WhatsApp y mejoras"},
        {"producto": "SAVA NFC", "precio": price(parameters, "precio.nfc_cop"), "mensual": None,
         "pago": f"Por etiqueta; 2 por {_cop(price(parameters, 'precio.nfc_promo_par_cop'))} siguiendo a @savasoftware",
         "incluye": "Etiqueta programada con redes, reseñas de Google o WhatsApp"},
    ]


def combos(parameters):
    """Combinaciones frecuentes del plan (§5.2): pago al empezar y mensualidad, calculados desde los parámetros."""
    rows = []
    for title, key, setup in (("SAVA Basic", "basic", False), ("SAVA Basic + Setup", "basic", True),
                              ("Suscripción", "stock_suscripcion", False), ("Suscripción + Setup", "stock_suscripcion", True),
                              ("Licencia todo incluido", "stock_licencia", False)):
        try:
            q = quote_plan(parameters, key, with_setup=setup)
        except ValueError:
            continue
        rows.append({"combinacion": title, "plan": key, "setup": setup, "pago_inicial": q["pago_inicial_cop"],
                     "mensualidad": q["mensualidad_cop"], "mensualidades_restantes": q["mensualidades_restantes"]})
    return rows


def price_changes(parameter_frame):
    """Diferencias entre los parámetros actuales y la lista vigente (v5.0): [{clave, actual, nuevo, descripcion}]."""
    current = {text(r["clave"]): text(r["valor"]) for _, r in parameter_frame.iterrows() if text(r["clave"])}
    out = []
    for key, (value, description) in PRICE_LIST_V4.items():
        if to_number(current.get(key)) != to_number(value):
            out.append({"clave": key, "actual": current.get(key, ""), "nuevo": value, "descripcion": description})
    return out


def apply_price_list(parameter_frame):
    """Devuelve ``0_Parametros`` con la lista vigente (v5.0) aplicada (actualiza o agrega solo las claves de precio)."""
    from sava_app.data import append_unique, replace_values
    frame = parameter_frame
    present = {text(k) for k in frame["clave"]}
    for key, (value, description) in PRICE_LIST_V4.items():
        if key in present:
            frame = replace_values(frame, "clave", key, {"valor": value, "descripcion": description})
        else:
            frame = append_unique(frame, "clave", {"clave": key, "valor": value, "descripcion": description})
    return frame


def _cop(value):
    return "—" if value is None else f"${value:,.0f}".replace(",", ".")
