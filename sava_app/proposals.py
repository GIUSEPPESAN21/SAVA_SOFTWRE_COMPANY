"""Generador determinista de propuestas comerciales (.docx) con la marca y las condiciones de SAVA."""
from io import BytesIO

from sava_app.branding import BRAND_NAME, LOGO_PATH
from sava_app.rules import parameter_number
from sava_app.schema import text, to_number, truthy

PRODUCT_TEXT = {
    "SAVA Stock (Licencia)": "Programa de inventario y ventas a la medida, con la marca de su negocio. Licencia todo incluido: uso "
                             "permanente para el negocio (no incluye el código fuente), SAVA Setup, 12 meses de SAVA Care, usuarios "
                             "por rol, refuerzo de capacitación a los 30 días, informe de procesos y 2 etiquetas SAVA NFC.",
    "SAVA Basic": "Inventario y ventas listo para usar: versión estándar cerrada, sin desarrollo a la medida. Registro de productos y "
                  "ventas, cuadre de caja diario y estadísticas del mes. Con SAVA Care (obligatorio).",
    "SAVA NFC": "Etiqueta NFC programada para el mostrador, la mesa o la vitrina: sus clientes la tocan con el celular y llegan a sus "
                "redes, a dejar una reseña en Google o a su WhatsApp.",
    "SAVA Stock (Suscripción)": "Programa de inventario y ventas a la medida, con la marca de su negocio. Derecho de uso mientras se "
                                "pague SAVA Care (obligatorio).",
    "SAVA Flow": "Automatización con IA: pedidos y recordatorios por WhatsApp, reportes al celular y conexión entre formularios, "
                 "hojas de cálculo e inventario. Los flujos más grandes se cotizan según su alcance.",
    "SAVA Setup": "Instalación en el negocio, carga del inventario, capacitación presencial de hasta 10 personas y manual de uso.",
    "SAVA Care": "Mensualidad durante 6 meses (la primera con el pago inicial); después no se paga más. Incluye alojamiento, copias "
                 "de seguridad, corrección de fallas, soporte por WhatsApp y mejoras.",
}


def cop(value):
    return "$" + f"{value:,.0f}".replace(",", ".")


def proposal_lines(sale, parameters):
    """Líneas (concepto, descripción, valor) deducidas de la venta; usa precios del registro o de 0_Parametros."""
    product = text(sale["producto"])
    one_time = to_number(sale["valor_unico_cop"])
    monthly = to_number(sale["valor_mensual_cop"])
    if one_time is None:
        one_time = {
            "SAVA Stock (Licencia)": parameter_number(parameters, "precio.stock_licencia_cop"),
            "SAVA Stock (Suscripción)": parameter_number(parameters, "precio.stock_suscripcion_cop"),
            "SAVA Flow": parameter_number(parameters, "precio.flow_desde_cop"),
            "SAVA Basic": parameter_number(parameters, "precio.basic_cop"),
            "SAVA NFC": parameter_number(parameters, "precio.nfc_cop"),
        }.get(product)
    lines = []
    if product and product != "SAVA Care":
        lines.append((product, PRODUCT_TEXT.get(product, ""), one_time))
    license_ = product == "SAVA Stock (Licencia)"  # la licencia ya incluye SAVA Setup y 12 meses de SAVA Care
    if truthy(sale["incluye_setup"]) and not license_:
        lines.append(("SAVA Setup", PRODUCT_TEXT["SAVA Setup"], parameter_number(parameters, "precio.setup_cop")))
    care_price = monthly if monthly else parameter_number(parameters, "precio.care_mensual_cop")
    care = (truthy(sale["incluye_care"]) or product in ("SAVA Stock (Suscripción)", "SAVA Flow", "SAVA Care", "SAVA Basic")) and not license_
    return lines, (care_price if care else None)


def payment_line(parameters):
    """Cómo se paga (parámetro privado «empresa.pago»: llave Bre-B, Nequi/Daviplata…); sin él, el texto genérico."""
    how = text(parameters.get("empresa.pago", ""))
    return (f"El pago se realiza por {how}, con soporte escrito. No se recibe efectivo." if how
            else "El pago se realiza a la cuenta indicada por SAVA, con soporte escrito. No se recibe efectivo.")


def extra_lines(parameters):
    """Contacto, dirección e IVA del emisor (parámetros privados «empresa.contacto», «empresa.correo», «empresa.direccion», «empresa.iva»)."""
    out = []
    contact = " · ".join(text(parameters.get(k, "")) for k in ("empresa.contacto", "empresa.correo") if text(parameters.get(k, "")))
    if contact:
        out.append(f"Contacto: {contact}")
    if text(parameters.get("empresa.direccion", "")):
        out.append(f"Dirección: {text(parameters['empresa.direccion'])}")
    if text(parameters.get("empresa.iva", "")):
        out.append(f"Valores sin IVA: {text(parameters['empresa.iva'])}.")
    return out


def proposal_text(sale, parameters, seller_name, date_text):
    """La misma propuesta como texto plano (para crear un Google Doc sin volver a digitar nada)."""
    lines, care_price = proposal_lines(sale, parameters)
    out = [f"Propuesta comercial · {BRAND_NAME}", "", f"Cliente: {text(sale['empresa_nombre'])}"]
    if text(sale["contacto_nombre"]):
        out.append(f"Atención: {text(sale['contacto_nombre'])}")
    out += [f"Fecha: {date_text} · Elaborada por: {seller_name}"] + extra_lines(parameters) + [""]
    total = 0.0
    for concept, description, value in lines:
        out.append(f"• {concept}: {cop(value) if value else 'A cotizar'}")
        out.append(f"  {description}")
        total += value or 0.0
    if care_price:
        out.append(f"• SAVA Care: {cop(care_price)} al mes")
        out.append(f"  {PRODUCT_TEXT['SAVA Care']}")
    out += ["", f"Pago único: {cop(total)}" + (f" · Mensualidad SAVA Care: {cop(care_price)}" if care_price else "")]
    if text(sale["forma_pago"]):
        out.append(f"Forma de pago: {text(sale['forma_pago'])}")
    out += ["", "Condiciones:",
            "- SAVA no emite factura electrónica ante la DIAN: trabaja junto al facturador que usted ya tiene (Alegra, Siigo u otro).",
            "- " + payment_line(parameters),
            "- Los descuentos distintos a los de la lista oficial requieren autorización de la dirección.",
            "- Los datos personales se tratan conforme a la Ley 1581 de 2012."]
    return "\n".join(out)


def build_proposal(sale, parameters, seller_name, date_text):
    from docx import Document
    from docx.shared import Pt, Inches

    lines, care_price = proposal_lines(sale, parameters)
    doc = Document()
    try:
        doc.add_picture(str(LOGO_PATH), width=Inches(2.2))
    except Exception:  # el logo es opcional para que la propuesta nunca falle
        pass
    doc.add_heading(f"Propuesta comercial · {BRAND_NAME}", level=1)
    doc.add_paragraph(f"Cliente: {text(sale['empresa_nombre'])}")
    if text(sale["contacto_nombre"]):
        doc.add_paragraph(f"Atención: {text(sale['contacto_nombre'])}")
    doc.add_paragraph(f"Fecha: {date_text} · Elaborada por: {seller_name}")
    for line in extra_lines(parameters):
        doc.add_paragraph(line)
    table = doc.add_table(rows=1, cols=3)
    table.style = "Light Grid Accent 1"
    for cell, label in zip(table.rows[0].cells, ("Concepto", "Qué incluye", "Valor")):
        cell.text = label
    total = 0.0
    for concept, description, value in lines:
        row = table.add_row().cells
        row[0].text, row[1].text = concept, description
        row[2].text = cop(value) if value else "A cotizar"
        total += value or 0.0
    if care_price:
        row = table.add_row().cells
        row[0].text, row[1].text, row[2].text = "SAVA Care", PRODUCT_TEXT["SAVA Care"], cop(care_price) + " al mes"
    doc.add_paragraph()
    paragraph = doc.add_paragraph()
    run = paragraph.add_run(f"Pago único: {cop(total)}" + (f" · Mensualidad SAVA Care: {cop(care_price)}" if care_price else ""))
    run.bold, run.font.size = True, Pt(12)
    if text(sale["forma_pago"]):
        doc.add_paragraph(f"Forma de pago: {text(sale['forma_pago'])}")
    doc.add_heading("Condiciones", level=2)
    for item in (
        "SAVA no emite factura electrónica ante la DIAN: trabaja junto al facturador que usted ya tiene (Alegra, Siigo u otro).",
        payment_line(parameters),
        "Los descuentos distintos a los de la lista oficial requieren autorización de la dirección.",
        "Los datos personales se tratan conforme a la Ley 1581 de 2012 y a la política de tratamiento de datos de SAVA.",
    ):
        doc.add_paragraph(item, style="List Bullet")
    output = BytesIO()
    doc.save(output)
    return output.getvalue()
