import base64
import io
import json
import urllib.error
import unittest
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest
from streamlit.errors import StreamlitSecretNotFoundError

from sava_app.auth import can_view_event, filter_user_tasks, resolve_user
from sava_app.branding import BRAND_NAME, ICON_PATH, load_logo
from sava_app.data import append_row
from sava_app.github_store import GitHubWorkbookStore
from sava_app.google_workspace import GoogleWorkspace
from sava_app.github_store import StoreError
from sava_app.rules import personal_progress, summarize
from sava_app.schema import (
    SHEET_SCHEMAS,
    create_empty_workbook,
    load_workbook_bytes,
    serialize_workbook,
    validate_workbook,
)


def valid_workbook():
    workbook = load_workbook_bytes(create_empty_workbook())
    workbook["1_Usuarios"] = pd.DataFrame([{
        "usuario_id": "USR-01", "nombre": "Persona", "email": "persona@example.test",
        "rol": "empleado", "activo": True, "metas_json": "[]",
    }], columns=SHEET_SCHEMAS["1_Usuarios"])
    workbook["2_Clientes_Ventas"] = pd.DataFrame([{
        "cliente_id": "CLI-01", "nombre": "Cliente", "correo": "", "estado": "Activo",
        "objetivo": "", "fecha_objetivo": "", "notas": "",
    }], columns=SHEET_SCHEMAS["2_Clientes_Ventas"])
    workbook["3_Tareas"] = pd.DataFrame([{
        "tarea_id": "TASK-01", "titulo": "Entrega", "descripcion": "",
        "asignado_a": "USR-01", "cliente_id": "CLI-01", "estado": "En progreso",
        "prioridad": "Alta", "progreso": 40, "fecha_limite": "2026-01-01",
        "creado_por": "USR-01", "actualizado_en": "2026-01-01T00:00:00+00:00",
    }], columns=SHEET_SCHEMAS["3_Tareas"])
    return workbook


class AuthAndRulesTests(unittest.TestCase):
    def test_user_lookup_requires_active_registered_identity(self):
        users = valid_workbook()["1_Usuarios"]
        user, needs_registration = resolve_user(users, "PERSONA@example.test")
        self.assertEqual(user["rol"], "empleado")
        self.assertFalse(needs_registration)
        self.assertEqual(resolve_user(users, "new@example.test"), (None, False))
        self.assertEqual(resolve_user(users, "admin@example.test", "ADMIN@example.test"), (None, True))
        users.loc[0, "activo"] = False
        self.assertEqual(resolve_user(users, "persona@example.test"), (None, False))

    def test_task_filter_and_private_event_visibility(self):
        workbook = valid_workbook()
        user, _ = resolve_user(workbook["1_Usuarios"], "persona@example.test")
        self.assertEqual(len(filter_user_tasks(workbook["3_Tareas"], user)), 1)
        private_event = {"privado": True, "participantes": "lead@example.test", "creado_por": "USR-02"}
        self.assertFalse(can_view_event(private_event, user))
        self.assertTrue(can_view_event({**private_event, "participantes": "PERSONA@example.test"}, user))
        leader = {**user, "rol": "lider"}
        self.assertTrue(can_view_event(private_event, leader))

    def test_summary_is_deterministic_and_progress_is_bounded(self):
        workbook = valid_workbook()
        metrics = summarize(
            workbook["3_Tareas"], workbook["1_Usuarios"], workbook["2_Clientes_Ventas"]
        )
        self.assertEqual(metrics["total_tareas"], 1)
        self.assertEqual(metrics["progreso_promedio"], 40)
        self.assertEqual(metrics["tareas_vencidas"], 1)
        progress = personal_progress(workbook["3_Tareas"], workbook["1_Usuarios"])
        self.assertEqual(progress[0]["Progreso promedio"], 40)

    def test_schema_rejects_duplicate_identity_and_orphan_reference(self):
        workbook = valid_workbook()
        workbook["1_Usuarios"] = pd.concat(
            [workbook["1_Usuarios"], workbook["1_Usuarios"]], ignore_index=True
        )
        with self.assertRaisesRegex(ValueError, "duplicados"):
            validate_workbook(workbook)
        workbook = valid_workbook()
        workbook["3_Tareas"].loc[0, "asignado_a"] = "USR-404"
        with self.assertRaisesRegex(ValueError, "referencias no válidas"):
            validate_workbook(workbook)

    def test_schema_rejects_invalid_progress_and_nonfinite_values(self):
        workbook = valid_workbook()
        workbook["3_Tareas"]["progreso"] = workbook["3_Tareas"]["progreso"].astype(object)
        workbook["3_Tareas"].loc[0, "progreso"] = float("inf")
        with self.assertRaisesRegex(ValueError, "entre 0 y 100"):
            validate_workbook(workbook)

    def test_workbook_round_trip_keeps_exact_sheet_contract(self):
        workbook = valid_workbook()
        restored = load_workbook_bytes(serialize_workbook(workbook))
        validate_workbook(restored)
        self.assertEqual(list(restored), list(SHEET_SCHEMAS))


class _Response(io.BytesIO):
    def __init__(self, value):
        super().__init__(json.dumps(value).encode("utf-8"))
        self.status = 200


class GitHubWorkbookTests(unittest.TestCase):
    def test_store_refuses_any_other_repository(self):
        with self.assertRaisesRegex(ValueError, "solo puede apuntar"):
            GitHubWorkbookStore("test-token", "owner/public-repo", "data.xlsx")

    def test_public_database_repository_is_rejected(self):
        store = GitHubWorkbookStore(
            "token-only-in-test", "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE",
            "data/workbook.xlsx", opener=lambda request, timeout: _Response({"private": False}),
        )
        with self.assertRaisesRegex(Exception, "no es privado"):
            store.verify_private_repository()

    def test_update_uses_latest_sha_and_reapplies_change_after_conflict(self):
        remote = {"content": create_empty_workbook(), "sha": "sha-a"}
        put_sha_values = []
        conflict_sent = False

        def opener(request, timeout):
            nonlocal conflict_sent
            if request.method == "GET":
                return _Response({
                    "content": base64.b64encode(remote["content"]).decode("ascii"),
                    "sha": remote["sha"],
                })
            payload = json.loads(request.data.decode("utf-8"))
            put_sha_values.append(payload["sha"])
            if not conflict_sent:
                conflict_sent = True
                concurrent = load_workbook_bytes(remote["content"])
                concurrent["0_Parametros"] = append_row(
                    concurrent["0_Parametros"], {"clave": "concurrente", "valor": "conservado"}
                )
                remote["content"] = serialize_workbook(concurrent)
                remote["sha"] = "sha-b"
                raise urllib.error.HTTPError(request.full_url, 409, "conflict", {}, io.BytesIO())
            remote["content"] = base64.b64decode(payload["content"])
            remote["sha"] = "sha-c"
            return _Response({"content": "", "sha": "sha-c"})

        store = GitHubWorkbookStore(
            "token-only-in-test", "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE",
            "data/workbook.xlsx", opener=opener,
        )
        store.update_sheet(
            "0_Parametros",
            lambda frame: append_row(frame, {"clave": "mi_cambio", "valor": "guardado"}),
        )
        self.assertEqual(put_sha_values, ["sha-a", "sha-b"])
        saved = load_workbook_bytes(remote["content"])
        self.assertEqual(saved["0_Parametros"]["clave"].tolist(), ["concurrente", "mi_cambio"])

    def test_load_accepts_github_base64_whitespace(self):
        remote_bytes = create_empty_workbook()

        def opener(request, timeout):
            encoded = base64.encodebytes(remote_bytes).decode("ascii")
            return _Response({"content": encoded, "sha": "sha-a"})

        store = GitHubWorkbookStore(
            "token-only-in-test", "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE",
            "data/workbook.xlsx", opener=opener,
        )
        loaded = store.load()
        validate_workbook(loaded)
        self.assertEqual(loaded.sha, "sha-a")


class GoogleLinkTests(unittest.TestCase):
    def test_google_file_ids_are_extracted_only_from_expected_urls(self):
        self.assertEqual(
            GoogleWorkspace.document_id("https://docs.google.com/document/d/abc-123/edit"),
            "abc-123",
        )
        self.assertEqual(
            GoogleWorkspace.spreadsheet_id("https://docs.google.com/spreadsheets/d/sheet_1/edit"),
            "sheet_1",
        )
        with self.assertRaisesRegex(Exception, "URL válida"):
            GoogleWorkspace.document_id("https://example.test/not-a-doc")
        with self.assertRaisesRegex(Exception, "URL válida"):
            GoogleWorkspace.document_id("https://attacker.test/document/d/abc-123/edit")

    def test_missing_google_secrets_show_explicit_disabled_configuration(self):
        with self.assertRaisesRegex(StoreError, "Google.*desactivada"):
            GoogleWorkspace.from_secrets({})

        class MissingSecrets:
            def get(self, key, default=None):
                raise StreamlitSecretNotFoundError("Secrets file missing")

        with self.assertRaisesRegex(StoreError, "configura OAuth en Streamlit Secrets"):
            GoogleWorkspace.from_secrets(MissingSecrets())


class BrandingTests(unittest.TestCase):
    def test_official_brand_identity_and_logo_assets_load(self):
        self.assertEqual(BRAND_NAME, "SAVA SOFTWARE")
        self.assertTrue(load_logo().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(ICON_PATH.is_file())
        self.assertTrue(ICON_PATH.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

    def test_login_screen_displays_sava_software_without_auth_secrets(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run()
        self.assertFalse(app.exception)
        self.assertIn(BRAND_NAME, [item.value for item in app.title])
        self.assertEqual([item.label for item in app.button], ["Iniciar sesión"])


if __name__ == "__main__":
    unittest.main()
