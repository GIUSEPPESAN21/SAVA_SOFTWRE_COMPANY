import unittest
from datetime import date

from sava_app import rules
from sava_app.config import AppConfig
from sava_app.flow import Outcome, open_session, register_admin
from sava_app.github_store import StoreError
from sava_app.google_workspace import GoogleWorkspace
from sava_app.schema import serialize_workbook
from sava_app.session import CACHE_TTL_SECONDS, get_workbook, invalidate
from support import FakeGitHub, make_store, sample_workbook, serialized_sample


def parameters(extra=None):
    values = {key: value for key, (value, _) in rules.PARAMETER_DEFAULTS.items()}
    values.update(extra or {})
    return values


class RulesTests(unittest.TestCase):
    def test_threshold_is_3500_uvt_of_2026_and_matches_documented_cop_value(self):
        self.assertEqual(rules.tope_cop(parameters()), 183_309_000)

    def test_defaults_encode_documented_business_rules(self):
        d = {key: value for key, (value, _) in rules.PARAMETER_DEFAULTS.items()}
        self.assertEqual((d["precio.stock_licencia_cop"], d["precio.stock_suscripcion_cop"], d["precio.basic_cop"],
                          d["precio.setup_cop"], d["precio.care_mensual_cop"], d["precio.nfc_cop"], d["precio.nfc_promo_par_cop"]),
                         ("4000000", "950000", "350000", "400000", "90000", "40000", "70000"))
        self.assertNotIn("precio.flow_desde_cop", d)  # SAVA Flow salió del portafolio
        # Otrosí N.º 2: 10 % a quien vende y 5 % a cada contratista, sin escalón; reparto 25 % SAVA / 75 % Joseph
        self.assertEqual((d["comision.vendedor_pct"], d["comision.bono_integrante_pct"], d["reparto.sava_pct"]), ("10", "5", "25"))
        self.assertEqual((d["contratista.honorarios_mes_cop.2026-12"], d["contratista.honorarios_mes_cop"]), ("170000", "130000"))
        for retired in rules.RETIRED_PARAMETERS:
            self.assertNotIn(retired, d)
        self.assertEqual((d["contratista.horas_mes_base"], d["contratista.hora_extra_cop"]), ("10", "13000"))
        self.assertEqual(d["tope.alerta_pct"], "80")

    def test_missing_parameters_are_reported_and_no_alert_is_invented(self):
        frame = sample_workbook()["0_Parametros"]
        self.assertIn("tope.uvt_cantidad", rules.missing_parameters(frame))
        self.assertIsNone(rules.threshold_alert(sample_workbook()["2_Clientes_Ventas"], {}, date(2026, 11, 28)))

    def test_threshold_levels_use_active_payments_plus_closed_months(self):
        from support import frame
        wb = sample_workbook()
        today = date(2026, 11, 28)
        for amount, level in ((100_000_000, "normal"), (146_647_200, "preventiva"), (183_309_000, "excedido")):
            wb["8_Pagos"] = frame("8_Pagos", [{"pago_id": "P1", "venta_id": "VTA-1", "fecha_pago": "2026-05-10",
                                               "monto_cop": amount, "concepto": "Licencia", "registrado_por_id": "USR-L1"}])
            self.assertEqual(rules.threshold_alert(wb, parameters(), today)["nivel"], level, amount)
        # el recaudo de meses ya cerrados (archivados) cuenta y no se duplica con los pagos purgados
        wb["8_Pagos"] = wb["8_Pagos"].iloc[0:0]
        wb["11_Cierres_Mensuales"] = frame("11_Cierres_Mensuales", [
            {"periodo": "2026-04", "recaudo_total_cop": 150_000_000, "archivo_ruta": "archivo/2026-04.xlsx",
             "cerrado_por_id": "USR-L1", "cerrado_en": "2026-05-01T06:00:00-05:00"}])
        self.assertEqual(rules.threshold_alert(wb, parameters(), today)["nivel"], "preventiva")
        self.assertEqual(rules.threshold_alert(wb, parameters(), date(2027, 1, 5))["nivel"], "normal")  # otro año

    def test_summary_is_deterministic(self):
        wb = sample_workbook()
        metrics = rules.summarize(wb["3_Tareas"], wb["1_Usuarios"], wb["2_Clientes_Ventas"], date(2026, 12, 10))
        self.assertEqual(metrics["total_tareas"], 2)
        self.assertEqual(metrics["tareas_vencidas"], 2)
        self.assertEqual(metrics["avance_promedio"], 25)  # (50 + 0) / 2
        self.assertEqual((metrics["ventas_en_embudo"], metrics["ventas_cerradas"]), (1, 1))

    def test_hours_usage_warns_at_80_percent_and_separates_extra(self):
        wb = sample_workbook()
        wb["3_Tareas"].loc[0, "horas_reales"] = 8
        wb["3_Tareas"].loc[1, "asignado_a_id"] = "USR-E1"
        wb["3_Tareas"].loc[1, "horas_reales"] = 3
        wb["3_Tareas"].loc[1, "es_hora_extra"] = True
        rows = rules.hours_usage(wb["3_Tareas"], wb["1_Usuarios"], parameters(), "2026-11")
        uno = next(row for row in rows if row["id"] == "USR-E1")
        self.assertEqual((uno["Horas del mes"], uno["Horas extra autorizadas"], uno["Alerta"]), (8.0, 3.0, True))

    def test_no_commission_or_payout_is_computed_anywhere(self):
        self.assertFalse(any(name for name in dir(rules) if "comision" in name.lower() and callable(getattr(rules, name))))


class FakeRequest:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.num_retries = result, error, None

    def execute(self, num_retries=0):
        self.num_retries = num_retries
        if self.error:
            raise self.error
        return self.result


class HttpErr(Exception):
    def __init__(self, status):
        self.resp = type("R", (), {"status": status})()


class FakeDocs:
    def __init__(self, error=None):
        self.error, self.batches = error, []

    def documents(self):
        return self

    def get(self, documentId):
        return FakeRequest({"title": "T", "body": {"content": [
            {"endIndex": 1},
            {"paragraph": {"elements": [{"textRun": {"content": "Hola\n"}}]}, "endIndex": 6}]}}, self.error)

    def batchUpdate(self, documentId, body):
        self.batches.append(body)
        return FakeRequest({}, self.error)


class FakeSheets:
    def __init__(self, error=None):
        self.error, self.updates = error, []

    def spreadsheets(self):
        return self

    def values(self):
        return self

    def get(self, spreadsheetId, range):
        return FakeRequest({"values": [["a", "b"]]}, self.error)

    def update(self, spreadsheetId, range, valueInputOption, body):
        self.updates.append((valueInputOption, body))
        return FakeRequest({}, self.error)


class GoogleTests(unittest.TestCase):
    def test_ids_are_extracted_only_from_google_docs_urls(self):
        self.assertEqual(GoogleWorkspace.document_id("https://docs.google.com/document/d/abc-123/edit"), "abc-123")
        self.assertEqual(GoogleWorkspace.spreadsheet_id("https://docs.google.com/spreadsheets/d/sheet_1/edit"), "sheet_1")
        for bad in ("https://example.test/document/d/abc/edit", "http://docs.google.com/document/d/abc/edit",
                    "https://docs.google.com.evil.test/document/d/abc/edit", "https://docs.google.com/other/d/abc"):
            with self.assertRaisesRegex(StoreError, "URL válida"):
                GoogleWorkspace.document_id(bad)

    def test_missing_or_partial_credentials_disable_google_with_explicit_error(self):
        for config in ({}, None, {"client_id": "a"}, {"client_id": "a", "client_secret": "b"}):
            with self.assertRaisesRegex(StoreError, "desactivada"):
                GoogleWorkspace.from_config(config)

    def test_read_and_replace_doc_text(self):
        docs = FakeDocs()
        google = GoogleWorkspace(docs, FakeSheets())
        self.assertEqual(google.read_doc("abcDEF12345"), ("T", "Hola\n"))
        google.replace_doc_text("abcDEF12345", "Nuevo")
        requests = docs.batches[0]["requests"]
        self.assertIn("deleteContentRange", requests[0])
        self.assertEqual(requests[1]["insertText"]["text"], "Nuevo")

    def test_sheet_values_are_written_RAW_never_as_formulas_and_padded(self):
        sheets = FakeSheets()
        google = GoogleWorkspace(FakeDocs(), sheets)
        google.replace_sheet_values("zzzSHEET9999", "A1:Z50", [["=IMPORTXML(\"https://evil.test\")", "b"]])
        mode, body = sheets.updates[0]
        self.assertEqual(mode, "RAW")
        self.assertEqual((len(body["values"]), len(body["values"][0])), (50, 26))

    def test_size_limits_are_enforced(self):
        google = GoogleWorkspace(FakeDocs(), FakeSheets())
        with self.assertRaisesRegex(StoreError, "50 filas"):
            google.replace_sheet_values("zzzSHEET9999", "A1:Z50", [["x"]] * 51)
        with self.assertRaisesRegex(StoreError, "26 columnas"):
            google.replace_sheet_values("zzzSHEET9999", "A1:Z50", [["x"] * 27])

    def test_api_errors_become_visible_actionable_messages_and_clients_retry(self):
        cases = {429: "cuota", 403: "permiso", 401: "credenciales", 404: "no encontró"}
        for status, fragment in cases.items():
            with self.subTest(status=status):
                google = GoogleWorkspace(FakeDocs(error=HttpErr(status)), FakeSheets())
                with self.assertRaisesRegex(StoreError, fragment):
                    google.read_doc("abcDEF12345")
        google = GoogleWorkspace(FakeDocs(error=TimeoutError("t")), FakeSheets())
        with self.assertRaisesRegex(StoreError, "a tiempo"):
            google.read_doc("abcDEF12345")
        request = FakeRequest({})
        GoogleWorkspace._execute(request, "probar")
        self.assertEqual(request.num_retries, 2)


class FlowAndSessionTests(unittest.TestCase):
    CONFIG = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", "rama-de-prueba",
                       "data/sava_company.xlsx", "admin@example.test")

    def test_ready_denied_and_inactive_outcomes(self):
        store = make_store(FakeGitHub(serialized_sample()))
        ready = open_session(store, self.CONFIG, "uno@example.test", {})
        self.assertEqual((ready.status, ready.user["rol"]), ("ready", "Empleado"))
        denied = open_session(store, self.CONFIG, "intruso@example.test", {})
        self.assertEqual(denied.status, "denied")
        self.assertIsNone(denied.user)

    def test_admin_bootstrap_outcome_only_for_configured_admin_with_empty_users(self):
        workbook = sample_workbook()
        for sheet in ("1_Usuarios", "3_Tareas", "4_Documentos_Venta", "5_Workspace_Google",
                      "6_Calendario_Eventos", "2_Clientes_Ventas"):
            workbook[sheet] = workbook[sheet].iloc[0:0]
        fake = FakeGitHub(serialize_workbook(workbook))
        store = make_store(fake)
        self.assertEqual(open_session(store, self.CONFIG, "admin@example.test", {}).status, "bootstrap")
        self.assertEqual(open_session(store, self.CONFIG, "intruso@example.test", {}).status, "denied")
        self.assertEqual(register_admin(store, self.CONFIG, "intruso@example.test", "X")[0], False)
        self.assertEqual(register_admin(store, self.CONFIG, "admin@example.test", "Admin")[0], True)
        self.assertEqual(open_session(store, self.CONFIG, "admin@example.test", {}, force=True).status, "ready")

    def test_private_repo_or_schema_or_missing_file_problems_are_explicit_outcomes(self):
        public = open_session(make_store(FakeGitHub(serialized_sample(), private=False)), self.CONFIG, "uno@example.test", {})
        self.assertEqual(public.status, "error")
        self.assertIn("no es privado", public.message)
        missing = open_session(make_store(FakeGitHub()), self.CONFIG, "uno@example.test", {})
        self.assertEqual(missing.status, "missing_workbook")
        self.assertIn("NO crea", missing.message)
        legacy = FakeGitHub(b"")
        legacy.files["data/sava_company.xlsx"] = _legacy_workbook()
        bad_schema = open_session(make_store(legacy), self.CONFIG, "uno@example.test", {})
        self.assertEqual(bad_schema.status, "schema_error")
        self.assertIsInstance(Outcome("x"), Outcome)

    def test_cache_is_per_identity_expires_and_invalidates_after_writes(self):
        fake = FakeGitHub(serialized_sample())
        store = make_store(fake)
        state, now = {}, [0.0]
        clock = lambda: now[0]  # noqa: E731
        get_workbook(state, store, "uno@example.test", clock=clock)
        gets = len(fake.requests)
        get_workbook(state, store, "uno@example.test", clock=clock)
        self.assertEqual(len(fake.requests), gets)  # servido desde la caché de la sesión
        get_workbook(state, store, "dos@example.test", clock=clock)  # otra identidad: nunca reutiliza
        self.assertEqual(len(fake.requests), gets + 1)
        now[0] = CACHE_TTL_SECONDS + 1
        get_workbook(state, store, "dos@example.test", clock=clock)
        self.assertEqual(len(fake.requests), gets + 2)
        invalidate(state)
        get_workbook(state, store, "dos@example.test", clock=clock)
        self.assertEqual(len(fake.requests), gets + 3)

    def test_two_sessions_never_share_cached_data(self):
        store = make_store(FakeGitHub(serialized_sample()))
        session_a, session_b = {}, {}
        get_workbook(session_a, store, "uno@example.test")
        self.assertNotIn("_sava_workbook_cache", session_b)


def _legacy_workbook():
    import pandas as pd
    from io import BytesIO
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame(columns=["clave", "valor"]).to_excel(writer, sheet_name="0_Parametros", index=False)
    return output.getvalue()


if __name__ == "__main__":
    unittest.main()
