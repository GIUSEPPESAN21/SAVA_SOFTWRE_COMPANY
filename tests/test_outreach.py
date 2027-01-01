"""Prospección por WhatsApp: autorización, horario, mensajes, envíos, permisos, IA simulada y pantalla."""
import io
import json
import unittest
import urllib.error
from datetime import date, datetime, timedelta
from unittest import mock
from urllib.parse import parse_qs, urlparse

from streamlit.testing.v1 import AppTest

from sava_app import outreach as wa, outreach_ai as ai
from sava_app.auth import AccessError, scope_workbook
from sava_app.catalog import PRICE_LIST_V4
from sava_app.config import load_config
from sava_app.data import DataError, append_unique, verify_log_chain
from sava_app.schema import CONTRACT_V2, COT, OUTREACH_SHEET, OUTREACH_STATES, serialize_workbook, text, validate_workbook
from support import EMP1, EMP2, LEADER, FakeGitHub, make_store, sample_workbook
from test_startup_and_views import render_section

TUESDAY = datetime(2026, 12, 22, 10, 0, tzinfo=COT)
CONFIG = {"api_key": "CLAVE-FALSA"}


def business(n=1, **extra):
    return {"id": f"PRW-{n}", "negocio_nombre": f"Ferretería Prueba {n}", "telefono": f"300 000 01{n:02d}", "giro": "ferreteria", "ciudad": "Buga",
            "consentimiento": True, "autorizacion_medio": wa.CONSENT_CHANNELS[0], "contacto_nombre": "Carlos Pérez", **extra}


class Base(unittest.TestCase):
    def setUp(self):
        workbook = sample_workbook()
        for key, (value, description) in PRICE_LIST_V4.items():
            if key not in {text(k) for k in workbook["0_Parametros"]["clave"]}:
                workbook["0_Parametros"] = append_unique(workbook["0_Parametros"], "clave", {"clave": key, "valor": value, "descripcion": description})
        self.fake = FakeGitHub(serialize_workbook(workbook))
        self.store = make_store(self.fake)

    def rows(self):
        return self.store.load()[OUTREACH_SHEET]

    def row(self, prospect_id="PRW-1"):
        frame = self.rows()
        return frame[frame[wa.KEY].map(text) == prospect_id].iloc[0]

    def send(self, prospect_id="PRW-1", now=TUESDAY, user=LEADER):
        row = self.row(prospect_id)
        sent = int(row["mensajes_enviados"])
        wa.mark_sent(self.store, user, prospect_id, wa.template_message(row, "Joseph"), sent, now)


class PhoneAndCalendarTests(unittest.TestCase):
    def test_phone_formats(self):
        for raw in ("300 123 4567", "+57 300-123-4567", "573001234567", "3001234567.0", 3001234567):
            self.assertEqual(wa.normalize_phone(raw), "3001234567")
        self.assertEqual(wa.normalize_phone("602 237 1000"), "6022371000")
        self.assertEqual(wa.normalize_phone(""), "")
        for bad in ("123", "2001234567", "sin número", "+1 300 123 4567 89"):
            with self.assertRaises(DataError):
                wa.normalize_phone(bad)

    def test_link_keeps_the_whole_message(self):
        message = "Hola & adiós\n¿50 + 1? #NFC"
        url = urlparse(wa.whatsapp_link("300 123 4567", message))
        self.assertEqual((url.netloc, url.path), ("wa.me", "/573001234567"))
        self.assertEqual(parse_qs(url.query)["text"], [message])

    def test_holidays_match_the_official_calendar(self):
        self.assertEqual(sorted(wa.colombia_holidays(2026)), [date(2026, m, d) for m, d in (
            (1, 1), (1, 12), (3, 23), (4, 2), (4, 3), (5, 1), (5, 18), (6, 8), (6, 15), (6, 29), (7, 20), (8, 7), (8, 17), (10, 12), (11, 2),
            (11, 16), (12, 8), (12, 25))])

    def test_hours_of_law_2300(self):
        cases = {(22, 6, 59): False, (22, 7, 0): True, (22, 18, 59): True, (22, 19, 0): False, (26, 8, 0): True, (26, 15, 0): False,
                 (27, 10, 0): False, (25, 10, 0): False}  # martes, sábado, domingo y Navidad
        for (day, hour, minute), allowed in cases.items():
            self.assertEqual(wa.can_write_now(datetime(2026, 12, day, hour, minute, tzinfo=COT)), allowed, (day, hour))
        self.assertEqual(wa.next_window(datetime(2026, 12, 24, 20, 0, tzinfo=COT)), datetime(2026, 12, 26, 8, 0, tzinfo=COT))

    def test_visits_fall_on_monday_wednesday_or_friday(self):
        self.assertEqual(wa.next_visit_day(date(2026, 12, 23)), date(2026, 12, 28))  # el viernes 25 es festivo


class MessageTests(unittest.TestCase):
    def test_every_template_passes_the_rules_in_both_steps(self):
        for trade in wa.TRADE_NAMES:
            for step in (1, 2):
                for contact, medium in (("Carlos Pérez", wa.CONSENT_CHANNELS[0]), ("", wa.CONSENT_CHANNELS[1])):
                    row = {"negocio_nombre": "Negocio de Prueba", "contacto_nombre": contact, "giro": trade, "autorizacion_medio": medium}
                    message = wa.template_message(row, "Joseph Javier", step)
                    self.assertEqual(wa.message_issues(message), [], (trade, step))
                    self.assertEqual("SAVA NFC" in message, step == 1, trade)
                    self.assertNotIn("reseña", message.lower())

    def test_forbidden_content_is_blocked(self):
        good = "Hola, soy de SAVA. " + wa.OPT_OUT
        self.assertEqual(wa.message_issues(good), [])
        for bad in ("vale $40.000", "vale 40.000", "son 40 mil", "emitimos factura electrónica", "ante la DIAN", "sube 20 % tus ventas", "Hola {contacto}", "x" * 700):
            self.assertTrue(wa.message_issues(good + " " + bad), bad)
        self.assertTrue(wa.message_issues("Hola, soy de SAVA."))
        self.assertTrue(wa.message_issues(""))

    def test_list_parsing(self):
        ids = iter(f"PRW-{i}" for i in range(9))
        raw = "Negocio; teléfono; actividad\nDroguería A; 3000000001; drogueria; Buga; sí; anota a mano\nCafé B\t3000000002\tcafé\tTuluá\tno\n\nMala; 12; x\nRepetida; 3000000001; x; ; si"
        items, errors = wa.parse_list(raw, lambda: next(ids))
        self.assertEqual([(i["negocio_nombre"], i["consentimiento"]) for i in items], [("Droguería A", True), ("Café B", False)])
        self.assertEqual(items[0]["observacion"], "anota a mano")
        self.assertEqual(len(errors), 2)


class OperationTests(Base):
    def test_without_authorization_no_personal_data_is_stored(self):
        wa.add_businesses(self.store, LEADER, [business(consentimiento=False)])
        row = self.row()
        self.assertEqual((text(row["telefono"]), text(row["contacto_nombre"])), ("", ""))
        self.assertEqual(wa.queue(self.rows(), TUESDAY.date()), [])
        self.assertNotIn(b"0000101", self.fake.files["data/sava_company.xlsx"])
        broken = self.store.load()
        broken[OUTREACH_SHEET].loc[0, "telefono"] = "3000000101"
        with self.assertRaisesRegex(ValueError, "1581"):
            validate_workbook(broken)

    def test_authorization_can_be_added_later(self):
        wa.add_businesses(self.store, LEADER, [business(consentimiento=False)])
        wa.edit_business(self.store, LEADER, "PRW-1", business())
        self.assertEqual(text(self.row()["telefono"]), "3000000101")
        self.assertEqual(len(wa.queue(self.rows(), TUESDAY.date())), 1)

    def test_retry_does_not_duplicate_and_repeated_phone_is_rejected(self):
        wa.add_businesses(self.store, LEADER, [business()])
        wa.add_businesses(self.store, LEADER, [business()])
        self.assertEqual(len(self.rows()), 1)
        with self.assertRaisesRegex(DataError, "ya está en la lista"):
            wa.add_businesses(self.store, LEADER, [business(2, telefono="3000000101")])

    def test_current_client_is_not_prospected(self):
        with self.assertRaisesRegex(DataError, "cliente de SAVA"):
            wa.add_businesses(self.store, LEADER, [business(telefono="3000000002")])  # VTA-2, venta cerrada

    def test_two_messages_three_days_apart_and_then_stop(self):
        wa.add_businesses(self.store, LEADER, [business()])
        self.send()
        self.assertEqual(text(self.row()["proximo_contacto"]), "2026-12-25")
        self.assertEqual(wa.queue(self.rows(), date(2026, 12, 24)), [])
        with self.assertRaisesRegex(DataError, "no se le puede escribir hoy"):
            self.send(now=datetime(2026, 12, 23, 10, tzinfo=COT))
        self.send(now=datetime(2026, 12, 26, 10, tzinfo=COT))
        self.assertEqual(wa.queue(self.rows(), date(2027, 3, 1)), [])

    def test_double_click_counts_once(self):
        wa.add_businesses(self.store, LEADER, [business()])
        message = wa.template_message(self.row(), "Joseph")
        wa.mark_sent(self.store, LEADER, "PRW-1", message, 0, TUESDAY)
        with self.assertRaisesRegex(DataError, "ya estaba registrado"):
            wa.mark_sent(self.store, LEADER, "PRW-1", message, 0, TUESDAY)
        self.assertEqual(int(self.row()["mensajes_enviados"]), 1)

    def test_do_not_contact_is_final_and_blocks_registering_again(self):
        wa.add_businesses(self.store, LEADER, [business()])
        wa.set_state(self.store, LEADER, "PRW-1", "No contactar")
        self.assertEqual(text(self.row()["contacto_nombre"]), "")
        self.assertEqual(wa.queue(self.rows(), TUESDAY.date()), [])
        with self.assertRaises(DataError):
            wa.set_state(self.store, LEADER, "PRW-1", "Interesado")
        with self.assertRaisesRegex(DataError, "no le escriban"):
            wa.add_businesses(self.store, LEADER, [business(2, telefono="3000000101")])

    def test_each_person_only_sees_and_changes_their_own(self):
        wa.add_businesses(self.store, EMP1, [business()])
        self.assertEqual(len(scope_workbook(self.store.load(), EMP1)[OUTREACH_SHEET]), 1)
        self.assertEqual(len(scope_workbook(self.store.load(), EMP2)[OUTREACH_SHEET]), 0)
        self.assertEqual(len(scope_workbook(self.store.load(), LEADER)[OUTREACH_SHEET]), 1)
        for action in (lambda: wa.set_state(self.store, EMP2, "PRW-1", "Interesado"), lambda: wa.delete_business(self.store, EMP2, "PRW-1"),
                       lambda: self.send(user=EMP2), lambda: wa.edit_business(self.store, EMP2, "PRW-1", business()),
                       lambda: wa.add_businesses(self.store, EMP2, [business(2)], owner_id="USR-E1")):
            with self.assertRaises(AccessError):
                action()

    def test_interested_business_becomes_a_sale_with_list_price_and_visit(self):
        wa.add_businesses(self.store, LEADER, [business(respuestas=[True, True, True, True])])
        self.send()
        wa.set_state(self.store, LEADER, "PRW-1", "Interesado")
        for _ in range(2):  # repetir tras un fallo de red no crea otra venta
            sale_id = wa.to_pipeline(self.store, LEADER, self.row(), "SAVA NFC", datetime(2026, 12, 23, 9, 0))
        workbook = self.store.load()
        sales = workbook["2_Clientes_Ventas"]
        sale = sales[sales["venta_id"] == sale_id]
        self.assertEqual(len(sale), 1)
        self.assertEqual(int(sale.iloc[0]["valor_unico_cop"]), int(PRICE_LIST_V4["precio.nfc_cop"][0]))
        self.assertIn(f"EVT-{sale_id}-DIAG", [text(v) for v in workbook["6_Calendario_Eventos"]["evento_id"]])
        self.assertEqual(text(self.row()["estado"]), "En el embudo")
        self.assertEqual(wa.results(workbook[OUTREACH_SHEET], sales),
                         [{"giro": "Ferretería", "contactados": 1, "respondieron": 1, "interesados": 1, "ventas": 0}])
        self.assertTrue(verify_log_chain(workbook)[0])

    def test_audit_log_never_holds_the_phone_or_the_message(self):
        wa.add_businesses(self.store, LEADER, [business()])
        self.send()
        log = " ".join(text(v) for v in self.store.load()["7_Log_Trazabilidad"].to_numpy().ravel())
        self.assertNotIn("3000000101", log)
        self.assertNotIn("Carlos", log)

    def test_delete_removes_the_row(self):
        wa.add_businesses(self.store, LEADER, [business()])
        wa.delete_business(self.store, LEADER, "PRW-1")
        self.assertEqual(len(self.rows()), 0)

    def test_queue_puts_answers_and_qualified_first(self):
        wa.add_businesses(self.store, LEADER, [business(1, giro="barberia"), business(2), business(3, respuestas=[True, True, True, None])])
        self.assertEqual([text(r[wa.KEY]) for r in wa.queue(self.rows(), TUESDAY.date())], ["PRW-3", "PRW-2", "PRW-1"])

    def test_v2_workbook_is_migrated_on_first_write_and_logged(self):
        v2 = {n: f for n, f in sample_workbook().items() if n in CONTRACT_V2}
        from io import BytesIO
        import pandas as pd
        out = BytesIO()
        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            for name, frame in v2.items():
                frame.to_excel(writer, sheet_name=name, index=False)
        store = make_store(FakeGitHub(out.getvalue()))
        self.assertEqual(store.load().legacy, "contrato-maestro-v2")
        wa.add_businesses(store, LEADER, [business()])
        saved = store.load()
        self.assertFalse(saved.legacy)
        self.assertEqual(len(saved["2_Clientes_Ventas"]), 2)
        self.assertIn("contrato-maestro-v2 -> contrato-maestro-v3", [text(v) for v in saved["7_Log_Trazabilidad"]["detalle_cambio"]])


class FakeGemini:
    def __init__(self, reply=None, code=None):
        self.reply, self.code, self.requests = reply, code, []

    def __call__(self, request, timeout):
        self.requests.append(request)
        if self.code:
            raise urllib.error.HTTPError(request.full_url, self.code, "x", {}, io.BytesIO(b"{}"))
        body = {"candidates": [{"content": {"parts": [{"text": "pienso", "thought": True}, {"text": json.dumps(self.reply)}]}}]}
        return io.BytesIO(json.dumps(body).encode())


ROW = {wa.KEY: "PRW-1", "negocio_nombre": "Ferretería El Tornillo", "contacto_nombre": "Carlos Pérez", "telefono": "3000000101", "giro": "Ferretería",
       "observacion": "Carlos dicta la llave 300 000 0101 en Ferretería El Tornillo; correo c@example.test", "filtro_4": "SS-N",
       "autorizacion_medio": wa.CONSENT_CHANNELS[0], "mensajes_enviados": 0}
GOOD = {"problema": "Pierde tiempo en caja.", "personalizacion": "NFC con página de pago para {negocio}.",
        "mensaje": "Hola, {contacto}. Soy {remitente}, de SAVA Software. ¿Te toca dictar la llave en {negocio}? " + wa.OPT_OUT}


class AITests(unittest.TestCase):
    def test_personal_data_never_leaves_the_app(self):
        gemini = FakeGemini(GOOD)
        result = ai.draft(ROW, "Joseph Javier", CONFIG, opener=gemini)
        sent = gemini.requests[0].data.decode("utf-8")
        sent = json.dumps(json.loads(sent), ensure_ascii=False)
        for secret in ("Carlos", "Pérez", "Tornillo", "0101", "300 000", "c@example.test", "Joseph", "CLAVE-FALSA"):
            self.assertNotIn(secret, sent)
        self.assertNotIn("CLAVE-FALSA", gemini.requests[0].full_url)
        self.assertIn("Hola, Carlos. Soy Joseph, de SAVA", result["mensaje"])
        self.assertIn("Ferretería El Tornillo", result["mensaje"])
        self.assertEqual(result["origen"], "IA")

    def test_a_draft_that_breaks_a_rule_is_discarded(self):
        for bad in (GOOD["mensaje"] + " Vale $40.000", "Hola {contacto}, soy de SAVA", GOOD["mensaje"] + " {ciudad}"):
            with self.assertRaises(ai.AIError):
                ai.draft(ROW, "Joseph", CONFIG, opener=FakeGemini({**GOOD, "mensaje": bad}))
        for broken in ({}, [], {**GOOD, "mensaje": None}):
            with self.assertRaises(ai.AIError):
                ai.draft(ROW, "Joseph", CONFIG, opener=FakeGemini(broken))

    def test_quota_exhausted_falls_back_to_template_and_stops(self):
        gemini = FakeGemini(code=429)
        drafts, notes = ai.prepare([ROW, {**ROW, wa.KEY: "PRW-2"}], lambda r: "Joseph", CONFIG, opener=gemini)
        self.assertEqual([d["origen"] for d in drafts.values()], ["Plantilla"])
        self.assertEqual(len(gemini.requests), 1)
        self.assertIn("cupo gratuito", notes[0])

    def test_without_key_there_is_no_call(self):
        gemini = FakeGemini(GOOD)
        with self.assertRaises(ai.AIError):
            ai.draft(ROW, "Joseph", {}, opener=gemini)
        self.assertEqual(gemini.requests, [])

    def test_config_reads_the_optional_key(self):
        base = {"github": {"database_token": "x" * 30}, "app": {"admin_email": "a@example.test"},
                "auth": {"redirect_uri": "https://a/oauth2callback", "cookie_secret": "s" * 20, "client_id": "a", "client_secret": "b", "server_metadata_url": "https://c"}}
        self.assertEqual(load_config(base)[0].gemini, {})
        self.assertEqual(load_config({**base, "gemini": {"api_key": "k", "model": "m"}})[0].gemini, {"api_key": "k", "model": "m"})
        self.assertEqual(load_config({**base, "gemini": "mal"})[0].gemini, {})


class ViewTests(Base):
    def open(self, view, role="lider", now=TUESDAY):
        app = AppTest.from_function(render_section, args=(role, "Ventas y clientes"), default_timeout=30)
        app.session_state["fake"] = self.fake
        app.session_state["sv_view"], app.session_state["wa_view"] = "WhatsApp", view
        with mock.patch("sava_app.views_outreach._now", return_value=now):
            app.run()
            app.sidebar.radio[0].set_value("Ventas y clientes").run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def test_all_screens_open_for_both_roles(self):
        wa.add_businesses(self.store, EMP1, [business(respuestas=[True] * 4), business(2)])
        self.send()
        for role in ("lider", "empleado"):
            for view in ("Por enviar", "Respuestas", "Negocios"):
                self.open(view, role)

    def test_one_click_opens_whatsapp_with_the_message_and_records_it(self):
        wa.add_businesses(self.store, LEADER, [business()])
        app = self.open("Por enviar")
        [button] = [b for b in app.get("link_button") if b.proto.label == "Enviar por WhatsApp"]
        self.assertTrue(button.proto.url.startswith("https://wa.me/57300"))
        self.assertIn("Prueba", button.proto.url)
        self.assertFalse(button.proto.disabled)
        # AppTest no pulsa enlaces: se ejecuta la misma función que Streamlit llama al hacer clic
        from sava_app import views_outreach
        ctx = mock.Mock(store=self.store, user=LEADER)
        with mock.patch.object(views_outreach, "_now", return_value=TUESDAY), mock.patch.object(views_outreach, "attempt", lambda _ctx, operation, ok=None: operation()):
            views_outreach._register(ctx, "PRW-1", wa.template_message(self.row(), "Ana"), 0)
        self.assertEqual((text(self.row()["estado"]), int(self.row()["mensajes_enviados"])), ("Enviado", 1))

    def test_a_send_that_did_not_happen_can_be_corrected_the_same_day(self):
        wa.add_businesses(self.store, LEADER, [business()])
        self.send()
        with self.assertRaisesRegex(DataError, "registrado hoy"):
            wa.undo_sent(self.store, LEADER, "PRW-1", TUESDAY.date() + timedelta(days=1))
        wa.undo_sent(self.store, LEADER, "PRW-1", TUESDAY.date())
        self.assertEqual((text(self.row()["estado"]), int(self.row()["mensajes_enviados"])), ("Por escribir", 0))
        self.assertTrue(wa.is_due(self.row(), TUESDAY.date()))

    def test_outside_hours_the_buttons_are_disabled(self):
        wa.add_businesses(self.store, LEADER, [business()])
        app = self.open("Por enviar", now=datetime(2026, 12, 27, 10, tzinfo=COT))
        [button] = [b for b in app.get("link_button") if b.proto.label == "Enviar por WhatsApp"]
        self.assertTrue(button.proto.disabled)
        self.assertIn("Ley 2300", " ".join(i.value for i in app.info))

    def test_client_link_needs_consent_a_valid_phone_and_no_opt_out(self):
        sale = {"etapa_embudo": "4. Demo 48h y Propuesta", "empresa_nombre": "Tienda Prueba", "contacto_nombre": "Rosa Prueba", "telefono": "300 000 0009",
                "autorizacion_datos_1581": True}
        link = wa.client_link(sale, "Ana Prueba")
        self.assertTrue(link.startswith("https://wa.me/573000000009?text=Hola%2C%20Rosa."))
        self.assertIn("propuesta", link)
        for change in ({"autorizacion_datos_1581": False}, {"telefono": ""}, {"telefono": "123"}, {"etapa_embudo": "Perdido"}):
            self.assertEqual(wa.client_link(sale | change, "Ana"), "")
        self.assertEqual(wa.client_link(sale, "Ana", blocked={"3000000009"}), "")

    def test_states_have_a_tone(self):
        from sava_app.views_outreach import STATE_TONES
        self.assertEqual(set(STATE_TONES), set(OUTREACH_STATES))


if __name__ == "__main__":
    unittest.main()
