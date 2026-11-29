"""Prueba opcional contra una COPIA en memoria del workbook real (sin red).

Se ejecuta solo si SAVA_REAL_WORKBOOK_COPY apunta a un .xlsx local descargado del repo privado.
Nunca escribe en el repositorio real: sirve los bytes reales a través del GitHub falso.
"""
import os
import unittest
from pathlib import Path

from sava_app.config import AppConfig
from sava_app.data import write_change, append_unique
from sava_app.flow import open_session, register_admin
from sava_app.schema import compare_headers, validate_workbook
from support import BRANCH, WORKBOOK_PATH, FakeGitHub, make_store

COPY = os.environ.get("SAVA_REAL_WORKBOOK_COPY")


@unittest.skipUnless(COPY and Path(COPY).is_file(), "defina SAVA_REAL_WORKBOOK_COPY con una copia local del workbook real")
class RealWorkbookCopyTests(unittest.TestCase):
    CONFIG = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", BRANCH, WORKBOOK_PATH, "admin@example.test")

    def setUp(self):
        self.fake = FakeGitHub(Path(COPY).read_bytes())
        self.store = make_store(self.fake)

    def test_real_workbook_matches_contract_and_loads(self):
        workbook = self.store.load()
        self.assertEqual(compare_headers(workbook), [])
        validate_workbook(workbook)
        self.assertEqual(sum(len(frame) for frame in workbook.values()), 0)  # solo cabeceras

    def test_full_flow_on_the_real_workbook_copy(self):
        self.assertEqual(open_session(self.store, self.CONFIG, "admin@example.test", {}).status, "bootstrap")
        self.assertEqual(open_session(self.store, self.CONFIG, "otra@example.test", {}).status, "denied")
        self.assertTrue(register_admin(self.store, self.CONFIG, "admin@example.test", "Admin")[0])
        outcome = open_session(self.store, self.CONFIG, "admin@example.test", {}, force=True)
        self.assertEqual((outcome.status, outcome.user["rol"]), ("ready", "Lider"))
        write_change(self.store, outcome.user, "0_Parametros",
                     lambda f: append_unique(f, "clave", {"clave": "prueba", "valor": "1", "descripcion": ""}),
                     "crear parámetro", "prueba", "Prueba sobre copia")
        saved = self.fake.workbook()
        validate_workbook(saved)
        self.assertEqual(compare_headers(saved), [])
        log = saved["7_Log_Trazabilidad"]
        self.assertEqual(len(saved["1_Usuarios"]), 1)
        # El workbook real está en v1: el primer guardado lo migra a v2 y lo deja en la bitácora (actor SISTEMA).
        self.assertEqual([str(a) for a in log["accion"]], ["migrar esquema", "registrar administrador", "crear parámetro"])
        from sava_app.data import verify_log_chain
        self.assertTrue(verify_log_chain(saved)[0])
