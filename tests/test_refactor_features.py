"""Edición en línea, cierre asistido, alertas inteligentes, propuesta en texto y Google Sheets (todo sin red)."""
import re
import unittest
from datetime import date

import pandas as pd

from sava_app import actions, insights, monthly, pipeline, tables
from sava_app.auth import AccessError, check_edit_task, check_leader
from sava_app.data import DataError
from sava_app.google_workspace import GoogleWorkspace
from sava_app.proposals import proposal_text
from sava_app.rules import PARAMETER_DEFAULTS
from sava_app.schema import serialize_workbook, text
from support import FakeGitHub, make_store
from test_master_features import december_store
from test_payroll import base_workbook
from test_rules_google_flow import FakeDocs, FakeRequest

CEO = {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""}
VALERIA = {"id": "USR-C06", "nombre": "Valeria", "email": "valeria@example.test", "rol": "Empleado", "area": "Ventas"}
PARAMS = {k: v for k, (v, _) in PARAMETER_DEFAULTS.items()}
DEC20 = date(2026, 12, 20)


class DiffRowsTests(unittest.TestCase):
    def frame(self, **overrides):
        data = {"id": ["a", "b", "c"], "Estado": ["Pendiente", "En curso", "Completada"], "Horas": [1.0, None, 3.0], "Nota": ["", "x", "y"]}
        data.update(overrides)
        return pd.DataFrame(data)

    def test_only_changed_editable_cells_are_reported(self):
        original = self.frame()
        edited = original.copy()
        edited.loc[0, "Estado"] = "Completada"
        edited.loc[1, "Horas"] = 2.5
        edited.loc[2, "id"] = "zzz"  # columna no editable: se ignora
        self.assertEqual(tables.diff_rows(original, edited, "id", ["Estado", "Horas"]), {"a": {"Estado": "Completada"}, "b": {"Horas": 2.5}})

    def test_nan_vs_empty_are_not_changes(self):
        original = self.frame(Horas=[1.0, None, 3.0])
        edited = original.copy()
        edited.loc[1, "Horas"] = float("nan")
        self.assertEqual(tables.diff_rows(original, edited, "id", ["Horas", "Nota"]), {})

    def test_empty_tables_do_not_crash(self):
        empty = pd.DataFrame({"id": [], "Estado": []})
        self.assertEqual(tables.diff_rows(empty, empty.copy(), "id", ["Estado"]), {})

    def test_emoji_labels_round_trip(self):
        labelled = tables.with_emoji("Completada", tables.TASK_EMOJI)
        self.assertNotEqual(labelled, "Completada")
        self.assertEqual(tables.strip_emoji(labelled, tables.TASK_EMOJI), "Completada")
        self.assertEqual(tables.strip_emoji("Algo sin emoji", tables.TASK_EMOJI), "Algo sin emoji")


class InlineEditTests(unittest.TestCase):
    def setUp(self):
        self.fake, _ = december_store()
        self.store = make_store(self.fake)

    def task_ids(self):
        return [text(v) for v in self.fake.workbook()["3_Tareas"]["tarea_id"]]

    def test_inline_changes_are_one_commit_with_automatic_completion_date(self):
        actions.create_task(self.store, CEO, {"id": "TSK-1", "titulo": "A", "asignado_a_id": "USR-C06"})
        actions.create_task(self.store, CEO, {"id": "TSK-2", "titulo": "B", "asignado_a_id": "USR-C06"})
        puts = self.fake.puts
        actions.apply_inline_changes(
            self.store, CEO, "3_Tareas", "tarea_id", {"TSK-1": {"estado": "Completada", "horas_reales": 2.0}, "TSK-2": {"prioridad": "Alta"}},
            lambda sheets, fresh, rid, cols: check_edit_task(sheets, fresh, rid, cols), "edición en línea de tareas",
            normalize=lambda cols: actions.task_columns(cols, DEC20))
        self.assertEqual(self.fake.puts, puts + 1)
        tasks = self.fake.workbook()["3_Tareas"].set_index("tarea_id")
        self.assertEqual((tasks.loc["TSK-1", "estado"], text(tasks.loc["TSK-1", "fecha_completada"])), ("Completada", "2026-12-20"))
        self.assertEqual(tasks.loc["TSK-2", "prioridad"], "Alta")
        self.assertIn("edición en línea de tareas", [text(v) for v in self.fake.workbook()["7_Log_Trazabilidad"]["accion"]])

    def test_reopening_a_task_clears_its_completion_date(self):
        self.assertEqual(actions.task_columns({"estado": "En progreso"}, DEC20)["fecha_completada"], "")

    def test_one_unauthorized_row_aborts_the_whole_batch(self):
        actions.create_task(self.store, CEO, {"id": "TSK-MIA", "titulo": "Mía", "asignado_a_id": "USR-C06"})
        actions.create_task(self.store, CEO, {"id": "TSK-AJENA", "titulo": "Ajena", "asignado_a_id": "USR-C05"})
        puts = self.fake.puts
        with self.assertRaises(AccessError):
            actions.apply_inline_changes(
                self.store, VALERIA, "3_Tareas", "tarea_id", {"TSK-MIA": {"prioridad": "Alta"}, "TSK-AJENA": {"prioridad": "Alta"}},
                lambda sheets, fresh, rid, cols: check_edit_task(sheets, fresh, rid, cols), "edición en línea de tareas")
        self.assertEqual(self.fake.puts, puts)  # nada se guardó, ni siquiera la fila permitida
        tasks = self.fake.workbook()["3_Tareas"].set_index("tarea_id")
        self.assertNotEqual(tasks.loc["TSK-MIA", "prioridad"], "Alta")

    def test_non_leaders_cannot_edit_people_or_parameters_inline(self):
        with self.assertRaises(AccessError):
            actions.apply_inline_changes(self.store, VALERIA, "0_Parametros", "clave", {"precio.care_mensual_cop": {"valor": "1"}},
                                         lambda sheets, fresh, rid, cols: check_leader(fresh), "edición en línea de parámetros")
        actions.apply_inline_changes(self.store, CEO, "0_Parametros", "clave", {"precio.care_mensual_cop": {"valor": "90000"}},
                                     lambda sheets, fresh, rid, cols: check_leader(fresh), "edición en línea de parámetros")
        params = self.fake.workbook()["0_Parametros"].set_index("clave")
        self.assertEqual(text(params.loc["precio.care_mensual_cop", "valor"]), "90000")

    def test_nothing_to_change_makes_no_commit(self):
        puts = self.fake.puts
        self.assertIsNone(actions.apply_inline_changes(self.store, CEO, "3_Tareas", "tarea_id", {}, lambda *a: None, "x"))
        self.assertEqual(self.fake.puts, puts)


class MonthlyAssistTests(unittest.TestCase):
    def test_clean_december_has_no_blocking_errors_and_summary_matches_the_plan(self):
        fake, _ = december_store()
        workbook = fake.workbook()
        self.assertEqual([m for level, m in monthly.pre_checks(workbook, "2026-12") if level == "error"], [])
        summary = monthly.executive_summary(workbook, "2026-12")
        self.assertIn("6.850.000", summary)   # ventas de diciembre
        self.assertIn("1.552.500", summary)   # Joseph 75 %: 6.850.000 − 3.760.000 − 1.020.000 de reserva = 2.070.000
        self.assertIn("2026-12", summary)

    def test_missing_parameters_and_sale_without_seller_are_blocking(self):
        fake, _ = december_store()
        workbook = fake.workbook()
        workbook["0_Parametros"] = workbook["0_Parametros"][workbook["0_Parametros"]["clave"] != "precio.care_mensual_cop"].reset_index(drop=True)
        errors = [m for level, m in monthly.pre_checks(workbook, "2026-12") if level == "error"]
        self.assertTrue(any("parámetros" in m for m in errors))
        sales = workbook["2_Clientes_Ventas"].copy().astype(object)
        sales.loc[0, "vendedor_id"] = ""
        workbook["2_Clientes_Ventas"] = sales
        errors = [m for level, m in monthly.pre_checks(workbook, "2026-12") if level == "error"]
        self.assertTrue(any("sin vendedor" in m for m in errors))

    def test_empty_workbook_never_crashes_the_close_assistant(self):
        workbook = base_workbook()
        self.assertIsInstance(monthly.pre_checks(workbook, "2026-12"), list)


class InsightsTests(unittest.TestCase):
    def test_month_over_month_delta_is_computed_only_when_there_is_previous_data(self):
        workbook = december_store()[0].workbook()
        deltas = insights.kpi_deltas(workbook, "2026-12")
        self.assertEqual(deltas["ventas"][0], 6_850_000)
        self.assertIsNone(deltas["ventas"][1])  # noviembre sin datos: no inventa porcentajes
        self.assertEqual(insights.previous_month("2026-01"), "2025-12")
        self.assertEqual(insights.previous_month("2026-12"), "2026-11")

    def test_bottlenecks_flag_stalled_sales_pending_collection_and_overdue_tasks(self):
        fake, _ = december_store()
        store = make_store(fake)
        data = {"venta_id": "VTA-OLD", "empresa_nombre": "Ferretería Vieja", "segmento": "Pyme (<=10 empleados)", "calificacion": [True] * 4,
                "producto": "SAVA Stock (Suscripción)", "incluye_setup": False, "incluye_care": False, "vendedor_id": "USR-C06", "consentimiento": True}
        pipeline.submit_prospect(store, VALERIA, data, today=date(2026, 12, 1))
        actions.create_task(store, CEO, {"id": "TSK-LATE", "titulo": "Vencida", "asignado_a_id": "USR-C06", "fecha_limite": date(2026, 12, 5)})
        alerts = insights.bottlenecks(fake.workbook(), today=DEC20)
        messages = [m for _, m, _ in alerts]
        self.assertTrue(any("Ferretería Vieja" in m and "19 días" in m for m in messages))
        self.assertTrue(any(re.search(r"\d+ tareas? vencidas?", m) for m in messages))
        ordered = insights.smart_alerts(fake.workbook(), PARAMS, DEC20)
        levels = [level for level, _, _ in ordered]
        rank = {"error": 0, "warning": 1, "info": 2, "success": 3}
        self.assertEqual(levels, sorted(levels, key=lambda l: rank[l]))  # de mayor a menor gravedad

    def test_conversion_between_stages(self):
        # ventas por etapa ACTUAL: 4 prospectos, 3 en contacto, 2 en cierre -> llegaron 9, 5, 2
        rows = insights.conversion({"Prospecto": 4, "Contacto": 3, "Cierre": 2, "Care": 0})
        self.assertEqual(rows, [("Prospecto", 9, None), ("Contacto", 5, 56), ("Cierre", 2, 40), ("Care", 0, 0)])
        self.assertTrue(all(pct is None or pct <= 100 for _, _, pct in rows))  # nunca más de 100 %


class GoogleAndProposalTests(unittest.TestCase):
    def test_proposal_text_carries_prices_care_and_conditions(self):
        fake = FakeGitHub(serialize_workbook(base_workbook()))
        store = make_store(fake)
        data = {"venta_id": "VTA-P", "empresa_nombre": "Ferretería Central", "contacto_nombre": "Ana", "segmento": "Pyme (<=10 empleados)",
                "calificacion": [True] * 4, "producto": "SAVA Stock (Suscripción)", "incluye_setup": True, "incluye_care": True,
                "vendedor_id": "USR-C06", "consentimiento": True, "cuotas": 2}
        pipeline.submit_prospect(store, VALERIA, data, today=DEC20)
        sale = fake.workbook()["2_Clientes_Ventas"].iloc[0]
        body = proposal_text(sale, PARAMS, "Valeria", "20/12/2026")
        for expected in ("Ferretería Central", "Atención: Ana", "SAVA Care", "90.000", "DIAN", "Ley 1581", "20/12/2026"):
            self.assertIn(expected, body)

    def test_append_row_writes_values_raw_and_truncates_cells(self):
        class Values:
            def __init__(self):
                self.calls = []

            def append(self, **kwargs):
                self.calls.append(kwargs)
                return FakeRequest({})

        class Spreadsheets:
            def __init__(self):
                self.values_api = Values()

            def values(self):
                return self.values_api

        class Sheets:
            def __init__(self):
                self.api = Spreadsheets()

            def spreadsheets(self):
                return self.api

        sheets = Sheets()
        GoogleWorkspace(FakeDocs(), sheets).append_row("sheet-1", "A1", ["2026-12-20", "=HYPERLINK(\"x\")", "y" * 900])
        call = sheets.api.values_api.calls[0]
        self.assertEqual((call["spreadsheetId"], call["valueInputOption"], call["insertDataOption"]), ("sheet-1", "RAW", "INSERT_ROWS"))
        row = call["body"]["values"][0]
        self.assertEqual(row[1], "=HYPERLINK(\"x\")")  # RAW: se guarda como texto, nunca se evalúa
        self.assertEqual(len(row[2]), 500)


class ProspectGuardTests(unittest.TestCase):
    def test_sale_is_never_saved_at_zero_when_the_price_list_is_missing(self):
        wb = base_workbook()
        wb["0_Parametros"] = wb["0_Parametros"][~wb["0_Parametros"]["clave"].astype(str).str.startswith("precio.stock")].reset_index(drop=True)
        fake = FakeGitHub(serialize_workbook(wb))
        data = {"venta_id": "VTA-Z", "empresa_nombre": "Sin lista", "producto": "SAVA Stock (Licencia)", "vendedor_id": "USR-C06", "consentimiento": True}
        with self.assertRaisesRegex(DataError, "Falta el precio de lista"):
            pipeline.submit_prospect(make_store(fake), VALERIA, data, today=DEC20)
        self.assertEqual(len(fake.workbook()["2_Clientes_Ventas"]), 0)


if __name__ == "__main__":
    unittest.main()
