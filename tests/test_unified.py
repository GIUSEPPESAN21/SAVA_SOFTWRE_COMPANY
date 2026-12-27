"""Ventas y tareas en un solo registro: lectura unificada, pronóstico, enlaces en un commit, permisos, aviso y conexión."""
import unittest
from datetime import date, time

from streamlit.testing.v1 import AppTest

from sava_app import agenda, outreach as wa, unified, views_agenda
from sava_app.auth import AccessError, scope_workbook
from sava_app.catalog import PRICE_LIST_V4
from sava_app.data import DataError, append_unique, verify_log_chain
from sava_app.github_store import StoreError
from sava_app.schema import OUTREACH_SHEET, serialize_workbook, text
from sava_app.ui import saved_message
from support import EMP1, EMP2, LEADER, FakeGitHub, http_error, make_store, sample_workbook

TODAY = date(2026, 12, 22)


def with_prices(workbook):
    for key, (value, description) in PRICE_LIST_V4.items():
        if key not in {text(k) for k in workbook["0_Parametros"]["clave"]}:
            workbook["0_Parametros"] = append_unique(workbook["0_Parametros"], "clave", {"clave": key, "valor": value, "descripcion": description})
    return workbook


class Base(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialize_workbook(with_prices(sample_workbook())))
        self.store = make_store(self.fake)
        wa.add_businesses(self.store, EMP1, [{"id": "PRW-1", "negocio_nombre": "Ferretería Uno", "telefono": "300 000 0101", "giro": "ferreteria",
                                              "ciudad": "Buga", "consentimiento": True, "autorizacion_medio": wa.CONSENT_CHANNELS[0]}])
        wa.add_businesses(self.store, EMP2, [{"id": "PRW-2", "negocio_nombre": "Panadería Dos", "ciudad": "Tuluá"}])

    def book(self):
        return self.store.load()


class ReadTests(Base):
    def test_prospects_and_open_sales_without_tasks_show_as_activities(self):
        book = self.book()
        items = {i["id"]: i for i in unified.business_items(book, TODAY)}
        self.assertEqual(items["PRW-1"]["titulo"], "Escribir por WhatsApp")
        self.assertEqual(items["PRW-1"]["dia"], TODAY)  # tiene teléfono y autorización: toca escribirle hoy
        self.assertIsNone(items["PRW-2"]["dia"])  # sin teléfono: queda sin fecha, no se pierde
        self.assertNotIn("VTA-1", items)  # ya tiene una tarea pendiente: se ve por su tarea
        self.assertNotIn("VTA-2", items)  # cerrada: no es pronóstico

    def test_tasks_carry_the_business_stage_and_forecast_of_their_sale(self):
        book = self.book()
        rows = {r["id"]: r for r in unified.enrich(views_agenda.item_rows(book, TODAY), book)}
        self.assertEqual((rows["TSK-1"]["negocio"], rows["TSK-1"]["valor"], rows["TSK-1"]["etapa"]), ("Negocio Uno", 950000, "Demo 48h y Propuesta"))
        self.assertTrue(rows["TSK-1"]["abierta"])
        self.assertIsInstance(rows["TSK-1"]["valor"], int)  # dinero en enteros COP
        self.assertFalse(rows["TSK-2"]["abierta"])

    def test_forecast_counts_each_open_sale_once(self):
        summary = unified.forecast(self.book(), TODAY)
        self.assertEqual((summary["abiertas"], summary["valor_abierto"]), (1, 950000))
        self.assertEqual((summary["prospectos"], summary["por_escribir"]), (2, 1))

    def test_employee_only_sees_her_prospects(self):
        scoped = scope_workbook(self.book(), EMP1)
        ids = {i["id"] for i in unified.business_items(scoped, TODAY)}
        self.assertIn("PRW-1", ids)
        self.assertNotIn("PRW-2", ids)
        options = unified.business_options(scoped, EMP1)
        self.assertIn("p:PRW-1", options)
        self.assertNotIn("p:PRW-2", options)

    def test_do_not_contact_never_comes_back(self):
        wa.set_state(self.store, EMP1, "PRW-1", "No contactar")
        self.assertNotIn("PRW-1", {i["id"] for i in unified.business_items(self.book(), TODAY)})


class WriteTests(Base):
    def test_new_business_creates_sale_and_task_in_one_commit(self):
        puts = self.fake.puts
        result = unified.create_activity(self.store, EMP1, {"id": "TASK-N1", "titulo": "Visitar la ferretería", "resp_id": EMP1["id"], "dia": TODAY,
                                                            "negocio": {"kind": "nuevo", "nombre": "Ferretería Nueva"}, "producto": "SAVA Basic"}, TODAY)
        self.assertEqual(self.fake.puts, puts + 1)
        book = self.book()
        sale = book["2_Clientes_Ventas"].query("venta_id == 'VTA-TASK-N1'").iloc[0]
        task = book["3_Tareas"].query("tarea_id == 'TASK-N1'").iloc[0]
        self.assertEqual((text(sale["vendedor_id"]), text(sale["etapa_embudo"]), float(sale["valor_unico_cop"])), (EMP1["id"], "1. Prospecto nuevo", 350000.0))
        self.assertEqual((text(task["venta_id"]), result["venta_id"]), ("VTA-TASK-N1", "VTA-TASK-N1"))
        self.assertTrue(verify_log_chain(book)[0])

    def test_repeating_the_same_save_never_duplicates(self):
        fields = {"id": "TASK-N2", "titulo": "Llamar", "resp_id": EMP1["id"], "dia": TODAY, "negocio": {"kind": "nuevo", "nombre": "Uno"}, "producto": "SAVA NFC"}
        unified.create_activity(self.store, EMP1, fields, TODAY)
        unified.create_activity(self.store, EMP1, fields, TODAY)
        book = self.book()
        self.assertEqual(int((book["3_Tareas"]["tarea_id"].map(text) == "TASK-N2").sum()), 1)
        self.assertEqual(int((book["2_Clientes_Ventas"]["venta_id"].map(text) == "VTA-TASK-N2").sum()), 1)

    def test_scheduling_a_prospect_links_it_with_the_same_id_as_the_pipeline(self):
        unified.create_activity(self.store, EMP1, {"id": "EVT-P1", "titulo": "Visita", "resp_id": EMP1["id"], "dia": TODAY, "hora": time(10, 0),
                                                   "negocio": {"kind": "prospecto", "id": "PRW-1"}, "producto": "SAVA NFC"}, TODAY)
        book = self.book()
        prospect = book[OUTREACH_SHEET].query("prospecto_id == 'PRW-1'").iloc[0]
        self.assertEqual(text(prospect["venta_id"]), "VTA-PRW-1")
        self.assertEqual(text(prospect["estado"]), "Por escribir")  # la cola de WhatsApp sigue igual
        event = book["6_Calendario_Eventos"].query("evento_id == 'EVT-P1'").iloc[0]
        self.assertEqual((text(event["venta_id"]), text(event["fecha_inicio_iso"])), ("VTA-PRW-1", "2026-12-22T10:00"))
        self.assertEqual(text(book["2_Clientes_Ventas"].query("venta_id == 'VTA-PRW-1'").iloc[0]["telefono"]), text(prospect["telefono"]))
        # pasar el mismo negocio al embudo después no crea otra venta
        wa.to_pipeline(self.store, EMP1, prospect, "SAVA NFC")
        self.assertEqual(int((self.book()["2_Clientes_Ventas"]["venta_id"].map(text) == "VTA-PRW-1").sum()), 1)
        # ya enlazado: sale por su reunión, no como prospecto suelto
        self.assertNotIn("PRW-1", {i["id"] for i in unified.business_items(self.book(), TODAY)})

    def test_a_prospect_needs_a_product_to_become_a_forecast(self):
        with self.assertRaisesRegex(DataError, "producto"):
            unified.create_activity(self.store, EMP1, {"id": "TASK-P2", "titulo": "Escribirle", "resp_id": EMP1["id"], "dia": TODAY,
                                                       "negocio": {"kind": "prospecto", "id": "PRW-1"}}, TODAY)
        self.assertNotIn("TASK-P2", set(self.book()["3_Tareas"]["tarea_id"].map(text)))

    def test_nobody_works_someone_elses_prospect_or_assigns_tasks_to_others(self):
        with self.assertRaises(AccessError):
            unified.create_activity(self.store, EMP1, {"id": "TASK-X", "titulo": "Robar", "resp_id": EMP1["id"], "dia": TODAY,
                                                       "negocio": {"kind": "prospecto", "id": "PRW-2"}, "producto": "SAVA NFC"}, TODAY)
        with self.assertRaises(AccessError):
            unified.create_activity(self.store, EMP1, {"id": "TASK-Y", "titulo": "Para Dos", "resp_id": EMP2["id"], "dia": TODAY}, TODAY)

    def test_internal_task_without_business_is_a_plain_task(self):
        result = unified.create_activity(self.store, EMP1, {"id": "TASK-I", "titulo": "Grabar video", "resp_id": EMP1["id"], "dia": None}, TODAY)
        task = self.book()["3_Tareas"].query("tarea_id == 'TASK-I'").iloc[0]
        self.assertEqual((result["venta_id"], text(task["venta_id"]), text(task["fecha_limite"])), ("", "", ""))

    def test_empty_title_and_meeting_without_date_are_rejected(self):
        with self.assertRaises(DataError):
            unified.create_activity(self.store, EMP1, {"id": "TASK-E", "titulo": "  ", "resp_id": EMP1["id"]}, TODAY)
        with self.assertRaises(DataError):
            unified.create_activity(self.store, EMP1, {"id": "EVT-E", "titulo": "Reunión", "resp_id": EMP1["id"], "hora": time(9, 0)}, TODAY)

    def test_only_the_leader_changes_a_forecast_and_only_on_open_sales(self):
        with self.assertRaises(AccessError):
            unified.set_forecast(self.store, EMP1, "VTA-1", 800000)
        unified.set_forecast(self.store, LEADER, "VTA-1", "800000")
        self.assertEqual(float(self.book()["2_Clientes_Ventas"].query("venta_id == 'VTA-1'").iloc[0]["valor_unico_cop"]), 800000.0)
        with self.assertRaisesRegex(DataError, "abiertas"):
            unified.set_forecast(self.store, LEADER, "VTA-2", 1)
        with self.assertRaises(DataError):
            unified.set_forecast(self.store, LEADER, "VTA-1", -5)

    def test_employee_cannot_set_her_own_forecast_value(self):
        unified.create_activity(self.store, EMP1, {"id": "TASK-V", "titulo": "Demo", "resp_id": EMP1["id"], "dia": TODAY, "valor": 1,
                                                   "negocio": {"kind": "nuevo", "nombre": "Barato"}, "producto": "SAVA Basic"}, TODAY)
        sale = self.book()["2_Clientes_Ventas"].query("venta_id == 'VTA-TASK-V'").iloc[0]
        self.assertEqual(float(sale["valor_unico_cop"]), 350000.0)  # precio de lista, no el que escribió


class CalendarTests(Base):
    def test_calendar_shows_prospect_follow_ups_and_task_forecasts(self):
        book = self.book()
        frame = book[OUTREACH_SHEET]
        frame.loc[frame["prospecto_id"] == "PRW-1", "proximo_contacto"] = "2026-12-23"
        items = agenda.collect_items(book, date(2026, 12, 1), date(2026, 12, 31), today=TODAY)
        follow = [i for i in items if i["kind"] == agenda.KIND_FOLLOW]
        self.assertEqual([(i["title"], i["date"]) for i in follow], [("Seguimiento · Ferretería Uno", date(2026, 12, 23))])
        task = next(i for i in items if i["id"] == "TSK-1")
        self.assertIn("Pronóstico $950.000", task["detail"])


class NoticeAndConnectionTests(unittest.TestCase):
    def test_every_save_says_cambio_guardado(self):
        self.assertEqual(saved_message(), "Cambio guardado")
        self.assertEqual(saved_message("Guardado"), "Cambio guardado")
        self.assertEqual(saved_message("Tarea creada"), "Cambio guardado · Tarea creada")

        class Same:
            status = "unchanged"
        self.assertEqual(saved_message("Tarea creada", Same()), "Sin cambios: ya estaba guardado")

    def test_a_read_retries_a_passing_network_failure(self):
        fake = FakeGitHub(serialize_workbook(sample_workbook()))
        failures = [TimeoutError("timed out"), http_error("https://api.github.com/x", 502)]

        def flaky(request, timeout):
            if request.get_method() == "GET" and failures:
                raise failures.pop(0)
            return fake(request, timeout)

        store = make_store(flaky)
        self.assertIn("3_Tareas", store.load())
        self.assertEqual(failures, [])

    def test_a_read_does_not_retry_a_bad_token(self):
        calls = []

        def denied(request, timeout):
            calls.append(1)
            raise http_error(request.full_url, 401)

        with self.assertRaises(StoreError):
            make_store(denied).load()
        self.assertEqual(len(calls), 1)


class ScreenTests(unittest.TestCase):
    def open(self, role, state=None):
        from test_startup_and_views import render_section
        app = AppTest.from_function(render_section, args=(role, "Ventas y tareas"), default_timeout=40)
        for key, value in (state or {}).items():
            app.session_state[key] = value
        app.run()
        app.sidebar.radio[0].set_value("Ventas y tareas").run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def test_one_section_replaces_sales_and_tasks(self):
        app = self.open("lider")
        menu = " ".join(app.sidebar.radio[0].options)
        self.assertIn("Ventas y tareas", menu)
        self.assertNotIn("Tareas y agenda", menu)
        self.assertNotIn("Ventas y clientes", menu)
        labels = [m.label for m in app.metric]
        self.assertIn("Pronóstico abierto", labels)

    def test_quick_line_links_the_task_to_a_sale_and_toasts(self):
        app = self.open("lider")
        next(t for t in app.text_input if t.label == "¿Qué hay que hacer?").set_value("Enviar la propuesta")
        negocio = next(s for s in app.selectbox if s.label == "Negocio")
        self.assertTrue(any(o.startswith("Negocio Uno") for o in negocio.options))
        negocio.set_value("v:VTA-1")
        next(b for b in app.button if b.label == "Agregar").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        tasks = app.session_state["fake"].workbook()["3_Tareas"]
        row = tasks[tasks["titulo"] == "Enviar la propuesta"].iloc[0]
        self.assertEqual(text(row["venta_id"]), "VTA-1")
        self.assertTrue(any("Cambio guardado" in str(t.value) for t in app.toast))


if __name__ == "__main__":
    unittest.main()
