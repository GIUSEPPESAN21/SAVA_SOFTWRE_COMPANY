"""Calendario con seguimientos y pronósticos, aviso de guardado y conexión estable."""
import unittest
from datetime import date

from sava_app import agenda, outreach as wa
from sava_app.github_store import StoreError
from sava_app.schema import OUTREACH_SHEET, serialize_workbook
from sava_app.ui import saved_message
from support import EMP1, EMP2, FakeGitHub, http_error, make_store, sample_workbook

TODAY = date(2026, 12, 22)


class Base(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialize_workbook(sample_workbook()))
        self.store = make_store(self.fake)
        wa.add_businesses(self.store, EMP1, [{"id": "PRW-1", "negocio_nombre": "Ferretería Uno", "telefono": "300 000 0101", "giro": "ferreteria",
                                              "ciudad": "Buga", "consentimiento": True, "autorizacion_medio": wa.CONSENT_CHANNELS[0]}])
        wa.add_businesses(self.store, EMP2, [{"id": "PRW-2", "negocio_nombre": "Panadería Dos", "ciudad": "Tuluá"}])

    def book(self):
        return self.store.load()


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


if __name__ == "__main__":
    unittest.main()
