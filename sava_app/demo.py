"""Modo demostración LOCAL con datos 100 % ficticios (sin GitHub, sin Google, sin credenciales).

Solo lo usa ``demo_app.py`` (``streamlit run demo_app.py``). ``app.py`` —el que se despliega— no importa
este módulo ni tiene ningún atajo de autenticación. Nada de lo que se haga aquí se guarda: vive en memoria.
"""
import pandas as pd

from sava_app import rules
from sava_app.data import append_audit, new_id
from sava_app.github_store import SaveResult, WorkbookData
from sava_app.insights import current_period
from sava_app.schema import OUTREACH_SHEET, SHEET_SCHEMAS, create_empty_workbook, load_workbook_bytes, validate_workbook

DEMO_TEAM = (
    ("USR-D01", "Colaboradora Demo 1", "Ventas a pymes (<=10)", "SAVA-CPS-DEMO-001"),
    ("USR-D02", "Colaborador Demo 2", "Ventas a empresas (>10)", "SAVA-CPS-DEMO-002"),
    ("USR-D03", "Colaboradora Demo 3", "Marketing y ventas", "SAVA-CPS-DEMO-003"),
    ("USR-D04", "Colaborador Demo 4", "Soporte e instalación", "SAVA-CPS-DEMO-004"),
    ("USR-D05", "Colaboradora Demo 5", "Marketing e instalación", "SAVA-CPS-DEMO-005"),
    ("USR-D06", "Colaborador Demo 6", "Programación", "SAVA-CPS-DEMO-006"),
)
DEMO_USERS = {"CEO (perfil maestro)": ("USR-D00", "Lider"), **{f"{n} · {a}": (u, "Empleado") for u, n, a, _ in DEMO_TEAM}}


def _frame(sheet, rows):
    return pd.DataFrame([{c: r.get(c, "") for c in SHEET_SCHEMAS[sheet]} for r in rows], columns=SHEET_SCHEMAS[sheet]).astype(object)


def build_demo_workbook(period=None):
    period = period or current_period()
    wb = load_workbook_bytes(create_empty_workbook())
    wb["0_Parametros"] = _frame("0_Parametros", [
        {"clave": k, "valor": v, "descripcion": d} for k, (v, d) in rules.PARAMETER_DEFAULTS.items()])
    users = [{"user_id": "USR-D00", "nombre_completo": "Dirección Demo", "rol": "Lider", "area": "Dirección y estrategia",
              "correo": "ceo@demo.invalid", "activo": True, "fecha_inicio": f"{period}-01"}]
    for uid, name, area, contract in DEMO_TEAM:
        users.append({"user_id": uid, "nombre_completo": name, "rol": "Empleado", "area": area, "contrato_cps": contract,
                      "correo": f"{uid.lower()}@demo.invalid", "horas_mes_base": 10, "honorarios_mes_cop": 130000,
                      "activo": True, "fecha_inicio": f"{period}-01"})
    wb["1_Usuarios"] = _frame("1_Usuarios", users)
    sales = [("V-D1", "Ferretería Demo", "USR-D01", 1, "SAVA Stock (Suscripción)", True, 1350000, 90000),
             ("V-D2", "Droguería Demo", "USR-D03", 2, "SAVA Stock (Suscripción)", False, 950000, 90000),
             ("V-D3", "Distribuidora Demo", "USR-D02", 3, "SAVA Stock (Licencia)", True, 4000000, 0),
             ("V-D4", "Minimercado Demo", "USR-D04", 4, "SAVA Basic", False, 350000, 90000)]
    wb["2_Clientes_Ventas"] = _frame("2_Clientes_Ventas", [{
        "venta_id": v, "empresa_nombre": c, "contacto_nombre": "Decisor Demo", "telefono": "3000000000", "ciudad": "Buga",
        "segmento": "Pyme (<=10 empleados)", "cumple_filtro_3de4": True, "etapa_embudo": "5. Cierre", "producto": p,
        "incluye_setup": s, "incluye_care": m > 0, "valor_unico_cop": u, "valor_mensual_cop": m, "monto_recaudado_cop": u,
        "orden_cierre_mes": o, "autorizacion_datos_1581": True, "fecha_creacion": f"{period}-01",
        "fecha_cierre": f"{period}-{8 + o:02d}", "vendedor_id": seller} for v, c, seller, o, p, s, u, m in sales] + [
        {"venta_id": "V-D5", "empresa_nombre": "Papelería Demo", "contacto_nombre": "Decisor Demo", "etapa_embudo": "4. Demo 48h y Propuesta",
         "producto": "SAVA Stock (Suscripción)", "valor_unico_cop": 950000, "valor_mensual_cop": 90000, "incluye_care": True,
         "autorizacion_datos_1581": True, "fecha_creacion": f"{period}-12", "vendedor_id": "USR-D01"},
        {"venta_id": "V-D6", "empresa_nombre": "Tienda Demo", "contacto_nombre": "Decisor Demo", "etapa_embudo": "3. Diagnóstico 30m",
         "producto": "SAVA Basic", "valor_unico_cop": 350000, "valor_mensual_cop": 90000, "incluye_care": True,
         "autorizacion_datos_1581": True, "fecha_creacion": f"{period}-14", "vendedor_id": "USR-D03"},
        {"venta_id": "V-D7", "empresa_nombre": "Etiquetas NFC · feria", "segmento": "Sin cliente registrado", "etapa_embudo": "5. Cierre",
         "producto": "SAVA NFC", "valor_unico_cop": 70000, "monto_recaudado_cop": 70000, "orden_cierre_mes": 4,
         "fecha_creacion": f"{period}-16", "fecha_cierre": f"{period}-16", "vendedor_id": "USR-D05"}])
    concept = {"V-D1": [("Entrada suscripción", 950000), ("SAVA Setup", 400000)], "V-D2": [("Entrada suscripción", 950000)],
               "V-D3": [("Licencia", 4000000)], "V-D4": [("Entrada Basic", 350000), ("SAVA Care", 90000)],
               "V-D7": [("SAVA NFC", 70000)]}
    payments = []
    for venta, items in concept.items():
        for index, (name, amount) in enumerate(items, start=1):
            payments.append({"pago_id": f"P-{venta}-{index}", "venta_id": venta, "fecha_pago": f"{period}-15", "monto_cop": amount,
                             "concepto": name, "registrado_por_id": "USR-D00", "notas": "[Transferencia]" if index == 1 else "[Nequi]"})
    wb["8_Pagos"] = _frame("8_Pagos", payments)
    wb["3_Tareas"] = _frame("3_Tareas", [
        {"tarea_id": "T-D1", "titulo": "Demo con productos reales del prospecto", "estado": "En progreso", "prioridad": "Alta",
         "asignado_a_id": "USR-D06", "creado_por_id": "USR-D00", "venta_id": "V-D5", "fecha_asignacion": f"{period}-10",
         "fecha_limite": f"{period}-22", "horas_estimadas": 3, "horas_reales": 2, "es_hora_extra": False},
        {"tarea_id": "T-D2", "titulo": "Instalación SAVA Setup en Ferretería Demo", "estado": "Pendiente", "prioridad": "Urgente",
         "asignado_a_id": "USR-D04", "creado_por_id": "USR-D00", "venta_id": "V-D1", "fecha_asignacion": f"{period}-16",
         "fecha_limite": f"{period}-21", "horas_estimadas": 12, "es_hora_extra": True},
        {"tarea_id": "T-D3", "titulo": "Calendario de contenido de enero", "estado": "En revisión", "prioridad": "Media",
         "asignado_a_id": "USR-D05", "creado_por_id": "USR-D00", "fecha_asignacion": f"{period}-08", "fecha_limite": f"{period}-20"},
        {"tarea_id": "T-D4", "titulo": "Guion de la visita gratis de 30 minutos", "estado": "Completada", "prioridad": "Media",
         "asignado_a_id": "USR-D01", "creado_por_id": "USR-D00", "fecha_asignacion": f"{period}-05", "fecha_completada": f"{period}-09"}])
    wb["6_Calendario_Eventos"] = _frame("6_Calendario_Eventos", [
        {"evento_id": "E-D1", "tipo_evento": "Sesión Quincenal Equipo", "titulo": "Sesión de mitad de mes", "responsable_id": "USR-D00",
         "fecha_inicio_iso": f"{period}-27T09:00", "fecha_fin_iso": f"{period}-27T11:00", "modalidad": "Virtual", "estado": "Programada"},
        {"evento_id": "E-D2", "tipo_evento": "Diagnóstico Cliente (30m)", "titulo": "Visita gratis · Tienda Demo", "venta_id": "V-D6",
         "responsable_id": "USR-D03", "fecha_inicio_iso": f"{period}-23T10:00", "fecha_fin_iso": f"{period}-23T10:30", "modalidad": "Presencial",
         "ubicacion_o_link": "Buga", "estado": "Programada"},
        {"evento_id": "E-D3", "tipo_evento": "Privada Interna", "titulo": "Revisión privada de honorarios", "responsable_id": "USR-D00",
         "fecha_inicio_iso": f"{period}-24T15:00", "fecha_fin_iso": f"{period}-24T15:30", "modalidad": "Virtual", "estado": "Programada"}])
    wb["9_Metas"] = _frame("9_Metas", [
        {"meta_id": "M-D1", "user_id": "USR-D01", "periodo": period, "indicador": "Contactos", "objetivo": 15, "logrado": 9},
        {"meta_id": "M-D2", "user_id": "USR-D01", "periodo": period, "indicador": "Cierres", "objetivo": 1},
        {"meta_id": "M-D3", "user_id": "USR-D03", "periodo": period, "indicador": "Publicaciones", "objetivo": 8, "logrado": 5},
        {"meta_id": "M-D4", "user_id": "USR-D02", "periodo": period, "indicador": "Ventas (COP)", "objetivo": 4000000}])
    wb[OUTREACH_SHEET] = _frame(OUTREACH_SHEET, [
        {"prospecto_id": f"PRW-D{n}", "negocio_nombre": name, "contacto_nombre": contact, "telefono": phone, "ciudad": city, "giro": trade,
         "observacion": note, "filtro_4": answers, "fecha_visita": f"{period}-14", "autorizacion_datos_1581": bool(phone),
         "autorizacion_medio": "De palabra, en la visita" if phone else "", "autorizacion_fecha": f"{period}-14" if phone else "", "estado": state,
         "mensajes_enviados": sent, "ultimo_envio": f"{period}-15T10:00:00-05:00" if sent else "", "responsable_id": owner, "fecha_creacion": f"{period}-14"}
        for n, (name, contact, phone, city, trade, note, answers, state, sent, owner) in enumerate((
            ("Ferretería Ficticia", "Contacto Demo", "3000000101", "Buga", "Ferretería", "Dicta la llave y anota ventas en cuaderno.", "SSSS", "Por escribir", 0, "USR-D00"),
            ("Barbería Ficticia", "", "3000000102", "Tuluá", "Barbería y belleza", "Agenda las citas de memoria.", "NSS-", "Por escribir", 0, "USR-D01"),
            ("Cafetería Ficticia", "", "3000000103", "Buga", "Cafetería y panadería", "", "", "Respondió", 1, "USR-D00"),
            ("Droguería Ficticia", "", "3000000104", "Buga", "Droguería", "", "SSS-", "Interesado", 1, "USR-D01"),
            ("Papelería Ficticia", "", "", "Buga", "Papelería y miscelánea", "Falta pedir autorización.", "", "Por escribir", 0, "USR-D00")), start=1)])
    for index in range(1, 5):  # algo de bitácora para la auditoría
        append_audit_demo(wb, index, period)
    validate_workbook(wb)
    return wb


def append_audit_demo(wb, index, period):
    actions = ("crear tarea", "actualizar venta", "registrar pago", "agendar reunión")
    append_audit(wb, "USR-D00", "demo", f"E-{index}", actions[index - 1], "Dato ficticio de demostración",
                 new_id("LOG"), f"{period}-{10 + index:02d}T09:00:00-05:00")


def _seed_documents(store):
    """Un Word y un Excel de ejemplo para probar la galería y el editor de documentos (solo en la demostración)."""
    from io import BytesIO

    from docx import Document
    from openpyxl import Workbook

    from sava_app.data import append_unique
    from sava_app.schema import text

    doc = Document()
    doc.add_heading("Propuesta comercial · Ferretería Demo", 1)
    doc.add_paragraph("Gracias por su interés en SAVA Stock: inventario claro, ventas más ágiles.")
    doc.add_heading("Inversión", 2)
    doc.add_paragraph("Suscripción SAVA Stock: $ 950.000 (pago único)", style="List Bullet")
    doc.add_paragraph("SAVA Care: $ 90.000 / mes durante 6 meses", style="List Bullet")
    word = BytesIO()
    doc.save(word)
    book = Workbook()
    sheet = book.active
    sheet.title = "Resumen"
    for row in (["Concepto", "Valor"], ["Ventas del mes", 7650000], ["Meta del mes", 6850000], ["Cumplimiento", "=B2/B3"]):
        sheet.append(row)
    excel = BytesIO()
    book.save(excel)
    users, sales = store._wb["1_Usuarios"], store._wb["2_Clientes_Ventas"]
    leader = next((text(r["user_id"]) for _, r in users.iterrows() if text(r["rol"]) == "Lider"), "")
    sale = text(sales["venta_id"].iloc[0]) if len(sales) else ""
    frame = store._wb["4_Documentos_Venta"]
    for doc_id, kind, name, content, sale_id in (
            ("DOC-DEMO-W", "Propuesta", "Propuesta SAVA - Ferretería Demo.docx", word.getvalue(), sale),
            ("DOC-DEMO-X", "Plantilla (equipo)", "SAVA - Plantilla Cotización.xlsx", excel.getvalue(), "")):
        path = f"documentos/{sale_id or 'institucional'}/{doc_id}__{name.replace(' ', '_')}"
        store._files[path] = content
        frame = append_unique(frame, "doc_id", {"doc_id": doc_id, "venta_id": sale_id, "tipo_documento": kind, "nombre_archivo": name,
                                                "ruta_repo_privado": path, "tamano_kb": max(1, len(content) // 1024), "subido_por_id": leader,
                                                "fecha_subida": "2026-12-01T09:00:00-05:00", "notas": ""})
    store._wb["4_Documentos_Venta"] = frame


class DemoStore:
    """Almacén en memoria con la misma interfaz que ``GitHubWorkbookStore`` (lo que la app necesita)."""
    repository, branch, path = "demo", "demo", "demo.xlsx"

    def __init__(self, workbook):
        self._wb = {n: f.copy() for n, f in workbook.items()}
        self._files = {}
        _seed_documents(self)

    def verify_private_repository(self, require_push=True):
        return None

    def load(self):
        return WorkbookData({n: f.copy() for n, f in self._wb.items()}, "demo")

    def update_workbook(self, mutator):
        sheets = mutator({n: f.copy() for n, f in self._wb.items()})
        validate_workbook(sheets)
        self._wb = sheets
        return SaveResult("saved", 1, "demo")

    def put_document(self, path, content, message="", overwrite=False, prefix="documentos/", max_bytes=5 * 1024 * 1024):
        self._files[path] = content
        return "demo"

    def get_document(self, path, prefix="documentos/"):
        return self._files[path]

    put_archive = put_document

    def get_archive(self, path):
        return self._files[path]

    def file_exists(self, path):
        return path in self._files
