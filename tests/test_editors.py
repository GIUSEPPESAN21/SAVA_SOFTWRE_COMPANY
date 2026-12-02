"""Editor de documentos dentro de la app: Word conserva tablas y estilos; Excel solo cambia las celdas editadas."""
import unittest
from io import BytesIO

from docx import Document
from openpyxl import Workbook, load_workbook

from sava_app import editors, tables


def sample_docx():
    doc = Document()
    doc.add_heading("Contrato de prestación de servicios", 1)
    doc.add_paragraph("Primera cláusula original.")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Concepto", "Valor"
    doc.add_paragraph("Segunda cláusula original.")
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


class WordEditorTests(unittest.TestCase):
    def test_lines_mark_headings_and_round_trip_without_changes(self):
        content = sample_docx()
        lines = editors.docx_lines(content)
        self.assertEqual(lines[0], "# Contrato de prestación de servicios")
        again = editors.docx_lines(editors.docx_apply(content, "\n".join(lines)))
        self.assertEqual(again, lines)

    def test_only_changed_paragraphs_change_and_table_is_kept(self):
        content = sample_docx()
        lines = editors.docx_lines(content)
        lines[1] = "Primera cláusula editada en la app."
        lines.append("## Anexo")
        lines.append("- Viñeta nueva")
        doc = Document(BytesIO(editors.docx_apply(content, "\n".join(lines))))
        texts = [p.text for p in doc.paragraphs]
        self.assertIn("Primera cláusula editada en la app.", texts)
        self.assertIn("Segunda cláusula original.", texts)
        self.assertEqual(len(doc.tables), 1)
        self.assertEqual(doc.tables[0].cell(0, 1).text, "Valor")
        self.assertEqual([p.style.name for p in doc.paragraphs if p.text == "Anexo"], ["Heading 2"])

    def test_removed_lines_remove_paragraphs(self):
        content = sample_docx()
        lines = [line for line in editors.docx_lines(content) if "Segunda" not in line]
        texts = [p.text for p in Document(BytesIO(editors.docx_apply(content, "\n".join(lines)))).paragraphs]
        self.assertNotIn("Segunda cláusula original.", texts)

    def test_page_preview_escapes_text(self):
        html = editors.page_html("# Título <b>\n- uno\ntexto")
        self.assertIn("<h1>Título &lt;b&gt;</h1>", html)
        self.assertIn("<li>uno</li>", html)


class ExcelEditorTests(unittest.TestCase):
    def test_changed_cells_are_written_with_types_and_formulas_kept(self):
        book = Workbook()
        sheet = book.active
        sheet.title = "Resumen"
        for row in (["Concepto", "Valor"], ["Ventas", 100], ["Total", "=B2*2"]):
            sheet.append(row)
        out = BytesIO()
        book.save(out)
        names, name, rows, columns = editors.xlsx_sheet(out.getvalue())
        self.assertEqual((names, name, len(rows)), (["Resumen"], "Resumen", 3))
        self.assertEqual(rows[2]["c2"], "=B2*2")
        saved = load_workbook(BytesIO(editors.xlsx_apply(out.getvalue(), "Resumen", {"2": {"c2": "250"}, "1": {"c1": "Rubro"}})))["Resumen"]
        self.assertEqual((saved["B2"].value, saved["A1"].value, saved["B3"].value), (250, "Rubro", "=B2*2"))


class InlineValueTests(unittest.TestCase):
    def test_money_and_percent_text_parse_back_to_numbers(self):
        self.assertEqual(tables._num("$ 4.200.000"), 4200000)
        self.assertEqual(tables._num("12,5 %"), 12.5)
        self.assertEqual(tables._num("13 %"), 13)
        self.assertEqual(tables._display("money", "950000"), "$ 950.000")
        self.assertEqual(tables._cmp("money", "$ 950.000"), tables._cmp("money", 950000))



class ProposalContactTests(unittest.TestCase):
    def test_proposal_uses_private_contact_payment_and_vat_parameters(self):
        from sava_app.proposals import proposal_text
        sale = {"empresa_nombre": "Cliente X", "contacto_nombre": "", "producto": "SAVA Stock (Suscripción)", "valor_unico_cop": 950000,
                "valor_mensual_cop": 85000, "incluye_setup": False, "incluye_care": True, "forma_pago": ""}
        params = {"precio.care_mensual_cop": "85000", "empresa.pago": "Llave Bre-B 3000000000 (dato de prueba)",
                  "empresa.contacto": "300 000 0000", "empresa.correo": "prueba@example.test",
                  "empresa.direccion": "Calle 1 # 2-3 (dato de prueba)", "empresa.iva": "persona natural no responsable de IVA"}
        body = proposal_text(sale, params, "Vendedor", "01/12/2026")
        for expected in ("Llave Bre-B 3000000000", "Contacto: 300 000 0000 · prueba@example.test", "Dirección: Calle 1 # 2-3",
                         "no responsable de IVA"):
            self.assertIn(expected, body)
        self.assertIn("cuenta indicada por SAVA", proposal_text(sale, {"precio.care_mensual_cop": "85000"}, "V", "01/12/2026"))


if __name__ == "__main__":
    unittest.main()
