"""Carga inicial de la empresa y biblioteca institucional de documentos."""
import tempfile
import unittest
from pathlib import Path

from docx import Document

from sava_app import auth, crypto, seed
from sava_app.auth import AccessError, scope_workbook
from sava_app.schema import DOC_LEADER, DOC_TEAM, serialize_workbook, text, validate_workbook
from support import FakeGitHub, frame, make_store, sample_workbook, serialized_sample

LEADER = {"id": "USR-L1", "nombre": "Lider Ejemplo", "email": "lider@example.test", "rol": "Lider", "area": ""}
EMP = {"id": "USR-E1", "nombre": "Empleado Uno", "email": "uno@example.test", "rol": "Empleado", "area": "Ventas"}
SILENT = lambda *_: None  # noqa: E731


def make_folder(root):
    root = Path(root)
    (root / "03 Contratos").mkdir()
    full = {
        "C.C. N.° y lugar de expedición": "1234567890 de Buga", "Dirección y ciudad": "Calle 1 # 2-3, Buga",
        "Celular": "3001234567", "Correo electrónico": "Cinco@Example.test",
        "Medio de pago (Nequi, Daviplata o banco y número)": "Nequi 3001234567", "Fecha de inicio": "26/11/2026",
    }
    people = {"002": ("Persona Dos", "Ventas e instalación", {}), "005": ("Persona Cinco", "Marketing y ventas", full)}
    for number, (name, area, extra) in people.items():
        document = Document()
        table = document.add_table(rows=0, cols=2)
        data = {"Contratista": name, "C.C. N.° y lugar de expedición": "", "Dirección y ciudad": "", "Celular": "",
                "Correo electrónico": "", "Medio de pago (Nequi, Daviplata o banco y número)": "", "Área": area,
                "Honorarios": "Ciento treinta mil pesos ($130.000) mensuales", "Fecha de inicio": ""}
        data.update(extra)
        for key, value in data.items():
            cells = table.add_row().cells
            cells[0].text, cells[1].text = key, value
        document.save(root / "03 Contratos" / f"SAVA - Contrato {number} - {name}.docx")
        (root / "03 Contratos" / f"SAVA - Contrato {number} - {name}.pdf").write_bytes(b"%PDF-fake")
    # la copia firmada a mano por el contratista no se carga como un contrato más
    Document().save(root / "03 Contratos" / "SAVA - Contrato 002 - Persona Dos - original del contratista.docx")
    for name, _ in seed.COMPANY_DOCS:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(b"contenido de prueba " + name.encode("utf-8"))
    return root


class SeedTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = make_folder(self._tmp.name)
        self.fake = FakeGitHub(serialized_sample())
        self.store = make_store(self.fake)
        self.key = crypto.generate_key()

    def tearDown(self):
        self._tmp.cleanup()

    def test_dry_run_writes_nothing(self):
        out = []
        seed.run(self.store, self.folder, self.key, apply=False, out=out.append)
        self.assertEqual(self.fake.puts, 0)
        self.assertTrue(any("no se escribió nada" in line for line in out))

    def test_apply_loads_team_goals_tasks_events_documents_and_encrypts_personal_data(self):
        result = seed.run(self.store, self.folder, self.key, apply=True, out=SILENT)
        wb = self.fake.workbook()
        validate_workbook(wb)
        users = {text(r["user_id"]): r for _, r in wb["1_Usuarios"].iterrows()}
        self.assertEqual(result["personas"], 2)
        self.assertEqual(text(users["USR-CPS002"]["correo"]), "pendiente-cps002@sava.invalid")   # sin correo en el contrato: marcador
        self.assertEqual(text(users["USR-CPS005"]["correo"]), "cinco@example.test")               # correo del contrato
        self.assertEqual((text(users["USR-CPS005"]["contrato_cps"]), float(users["USR-CPS005"]["honorarios_mes_cop"]),
                          text(users["USR-CPS005"]["fecha_inicio"])), ("SAVA-CPS-2026-005", 130000.0, "2026-11-26"))
        self.assertEqual([text(v) for v in wb["10_Personal_Confidencial"]["user_id"]], ["USR-CPS005"])
        raw = self.fake.files["data/sava_company.xlsx"]
        for secret in (b"1234567890", b"3001234567", b"Calle 1"):
            self.assertNotIn(secret, raw)  # nada en texto plano
        stored = text(wb["10_Personal_Confidencial"].iloc[0]["datos_cifrados"])
        self.assertEqual(crypto.decrypt_fields(self.key, stored)["celular"], "3001234567")
        self.assertGreater(result["parametros"], 10)
        starts = wb["3_Tareas"]["tarea_id"].map(text).str.startswith("TSK-ARRANQUE")
        self.assertEqual(int(starts.sum()), 2)
        self.assertEqual(result["reuniones"], 2)
        self.assertEqual(result["documentos"], len(seed.COMPANY_DOCS) + 4)  # 10 institucionales + 2 contratos x (docx, pdf); la copia «original» no se carga
        self.assertTrue(any(k.startswith("documentos/institucional/DOC-CPS005-DOCX") for k in self.fake.files))

    def test_idempotent_second_run_adds_nothing(self):
        seed.run(self.store, self.folder, self.key, apply=True, out=SILENT)
        before = self.fake.workbook()
        again = seed.run(self.store, self.folder, self.key, apply=True, out=SILENT)
        self.assertEqual(again, {k: 0 for k in again})
        after = self.fake.workbook()
        sizes = lambda w: {n: len(f) for n, f in w.items() if n != "7_Log_Trazabilidad"}  # noqa: E731
        self.assertEqual(sizes(before), sizes(after))

    def test_does_not_duplicate_a_person_already_registered_by_email(self):
        wb = self.fake.workbook()
        row = {c: "" for c in wb["1_Usuarios"].columns}
        row.update({"user_id": "USR-X", "nombre_completo": "Ya existe", "rol": "Empleado", "correo": "cinco@example.test", "activo": True})
        wb["1_Usuarios"].loc[len(wb["1_Usuarios"])] = row
        self.fake.files["data/sava_company.xlsx"] = serialize_workbook(wb)
        seed.run(self.store, self.folder, self.key, apply=True, out=SILENT)
        emails = [text(e) for e in self.fake.workbook()["1_Usuarios"]["correo"]]
        self.assertEqual(emails.count("cinco@example.test"), 1)

    def test_requires_a_registered_leader(self):
        wb = self.fake.workbook()
        for sheet in ("1_Usuarios", "3_Tareas", "2_Clientes_Ventas", "4_Documentos_Venta", "5_Workspace_Google", "6_Calendario_Eventos"):
            wb[sheet] = wb[sheet].iloc[0:0]
        self.fake.files["data/sava_company.xlsx"] = serialize_workbook(wb)
        with self.assertRaisesRegex(Exception, "Líder"):
            seed.run(self.store, self.folder, self.key, apply=True, out=SILENT)


class InstitutionalLibraryTests(unittest.TestCase):
    def setUp(self):
        self.wb = sample_workbook()
        stamp = "2026-11-29T10:00:00-05:00"
        self.wb["4_Documentos_Venta"] = frame("4_Documentos_Venta", [
            {"doc_id": "D-T", "tipo_documento": DOC_TEAM, "nombre_archivo": "plan comercial.pdf",
             "ruta_repo_privado": "documentos/institucional/D-T__a.pdf", "subido_por_id": "USR-L1", "fecha_subida": stamp},
            {"doc_id": "D-L", "tipo_documento": DOC_LEADER, "nombre_archivo": "modelo financiero.xlsx",
             "ruta_repo_privado": "documentos/institucional/D-L__b.xlsx", "subido_por_id": "USR-L1", "fecha_subida": stamp},
            {"doc_id": "D-OWN", "venta_id": "VTA-1", "tipo_documento": "Propuesta", "nombre_archivo": "mia.docx",
             "ruta_repo_privado": "documentos/VTA-1/D-OWN__mia.docx", "subido_por_id": "USR-E1", "fecha_subida": stamp}])
        validate_workbook(self.wb)

    def ids(self, user):
        return {text(v) for v in scope_workbook(self.wb, user)["4_Documentos_Venta"]["doc_id"]}

    def test_documents_without_sale_are_valid_and_visibility_follows_the_type(self):
        self.assertEqual(self.ids(EMP), set())  # el equipo solo ve «Plantilla (equipo)»; nada institucional ni de otros
        self.assertEqual(self.ids(LEADER), {"D-T", "D-L", "D-OWN"})
        other = {"id": "USR-E2", "nombre": "x", "email": "dos@example.test", "rol": "Empleado", "area": ""}
        self.assertEqual(self.ids(other), set())

    def test_access_checks(self):
        docs = self.wb["4_Documentos_Venta"]
        auth.check_document_access({"tipo_documento": "Plantilla (equipo)"}, EMP)  # plantillas de venta: permitido
        with self.assertRaises(AccessError):
            auth.check_document_access(docs.iloc[0], EMP)       # biblioteca institucional: solo dirección
        with self.assertRaises(AccessError):
            auth.check_document_access(docs.iloc[1], EMP)       # dirección: negado
        with self.assertRaises(AccessError):
            auth.check_attach_document(self.wb, EMP, "")        # un empleado no crea documentos institucionales
        auth.check_attach_document(self.wb, LEADER, "")


if __name__ == "__main__":
    unittest.main()
