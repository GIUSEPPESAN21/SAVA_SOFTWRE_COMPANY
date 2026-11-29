"""Cuerpos de los diálogos (st.dialog) ejercitados con AppTest.

AppTest no puede abrir un modal real, pero sí ejecutar la función original (``__wrapped__``) dentro de la página:
así se hacen clics reales sobre sus widgets y se verifica lo que se persiste en el GitHub falso.
"""
import unittest

from streamlit.testing.v1 import AppTest


def render_dialog(user_key, name, args=(), seed=None):
    import streamlit as st
    from unittest.mock import patch
    from sava_app import dialogs, pipeline
    from sava_app.auth import is_leader, scope_workbook
    from sava_app.config import AppConfig
    from sava_app.insights import compute_live
    from sava_app.schema import workbook_warnings
    from sava_app.ui import Context
    from support import make_store
    from test_master_features import december_store

    users = {"ceo": {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""},
             "isabela": {"id": "USR-C06", "nombre": "Isabela", "email": "isabela@example.test", "rol": "Empleado", "area": ""}}
    if "fake" not in st.session_state:
        st.session_state["fake"] = december_store()[0]
        if seed == "prospect":  # una venta abierta para probar las acciones rápidas
            from datetime import date
            pipeline.submit_prospect(make_store(st.session_state["fake"]), users["ceo"], {
                "venta_id": "VTA-SEED", "empresa_nombre": "Ferretería Semilla", "segmento": "Pyme (<=10 empleados)", "calificacion": [True] * 4,
                "producto": "SAVA Stock (Licencia)", "incluye_setup": True, "incluye_care": False, "vendedor_id": "USR-C06",
                "consentimiento": True, "cuotas": 3}, today=date(2026, 12, 1))
    store, user = make_store(st.session_state["fake"]), users[user_key]
    config = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", "rama-de-prueba", "data/sava_company.xlsx", "a@example.test")
    raw = store.load()
    context = Context(store=store, user=user, data=scope_workbook(raw, user), config=config, invalidate=lambda: None,
                      warnings=workbook_warnings(raw) if is_leader(user) else [], live=compute_live(raw, user))
    original = st.rerun
    with patch.object(st, "rerun", lambda scope="app": original()):  # un diálogo es un fragmento; aquí es la página completa
        getattr(dialogs, name).__wrapped__(context, *args)


def render_close_box(break_data):
    import streamlit as st
    from datetime import date
    from unittest.mock import patch
    from sava_app import views_master
    from sava_app.config import AppConfig
    from sava_app.ui import Context
    from support import make_store
    from test_master_features import december_store

    if "fake" not in st.session_state:
        st.session_state["fake"] = december_store()[0]
    store = make_store(st.session_state["fake"])
    raw = store.load()
    if break_data:  # una venta cerrada sin vendedor: debe bloquear el cierre
        sales = raw["2_Clientes_Ventas"].copy().astype(object)
        sales.loc[0, "vendedor_id"] = ""
        raw["2_Clientes_Ventas"] = sales
    ceo = {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""}
    config = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", "rama-de-prueba", "data/sava_company.xlsx", "a@example.test")
    context = Context(store=store, user=ceo, data=raw, config=config, invalidate=lambda: None, warnings=[], live={})
    with patch.object(views_master, "today", return_value=date(2027, 1, 5)):
        views_master._close_month_box(context, "2026-12")


def render_offboarding():
    import streamlit as st
    from sava_app.config import AppConfig
    from sava_app.ui import Context
    from sava_app.views_master import _offboarding
    from support import make_store
    from test_master_features import december_store

    if "fake" not in st.session_state:
        st.session_state["fake"] = december_store()[0]
    store = make_store(st.session_state["fake"])
    data = store.load()
    user = {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""}
    config = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", "rama-de-prueba", "data/sava_company.xlsx", "a@example.test")
    context = Context(store=store, user=user, data=data, config=config, invalidate=lambda: None, warnings=[], live={})
    people = {str(row["user_id"]): str(row["nombre_completo"]) for _, row in data["1_Usuarios"].iterrows()}
    row = data["1_Usuarios"].query("user_id == 'USR-C06'").iloc[0]
    _offboarding(context, "USR-C06", people, row)


class CloseAssistantUITests(unittest.TestCase):
    def test_clean_month_shows_review_summary_and_enables_close_after_confirmation(self):
        app = AppTest.from_function(render_close_box, args=(False,), default_timeout=40).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        text_ = " ".join(m.value for m in app.markdown)
        self.assertIn("Resumen de 2026-12", text_)
        self.assertIn("Revisión previa sin pendientes", text_)
        self.assertTrue(app.button(key="close-2026-12").disabled)  # hasta confirmar el resumen
        app.checkbox(key="close-sure-2026-12").check().run()
        self.assertFalse(app.button(key="close-2026-12").disabled)

    def test_blocking_error_disables_the_close(self):
        app = AppTest.from_function(render_close_box, args=(True,), default_timeout=40).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertTrue(app.checkbox(key="close-sure-2026-12").disabled)
        self.assertTrue(app.button(key="close-2026-12").disabled)
        self.assertIn("sin vendedor", " ".join(m.value for m in app.markdown))


class DialogBodyTests(unittest.TestCase):
    def run_dialog(self, user, name, args=(), seed=None, state=None):
        app = AppTest.from_function(render_dialog, args=(user, name, args, seed), default_timeout=40)
        for key, value in (state or {}).items():
            app.session_state[key] = value
        app.run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def ok(self, app):
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def workbook(self, app):
        return app.session_state["fake"].workbook()

    def click(self, app, key):
        app.button(key=key).click().run()
        return self.ok(app)

    # --- asistente de prospecto -----------------------------------------------------------------------------
    def test_wizard_runs_three_steps_and_persists_with_automatic_prices(self):
        app = self.run_dialog("ceo", "prospect_wizard")
        self.assertEqual(self.click(app, "wz_next1").error[0].value, "Escribe el nombre de la empresa.")
        app.text_input(key="wz_company").set_value("Ferretería del Valle")
        app.text_input(key="wz_city").set_value("Buga")
        for index in range(3):
            app.checkbox(key=f"wz_q{index}").check()
        self.click(app, "wz_next1")
        self.assertEqual(app.session_state["_wiz_prospect"]["step"], 2)
        app.selectbox(key="wz_product").set_value("SAVA Stock (Suscripción)")
        app.run()
        self.ok(app)
        self.assertTrue(any("1.350.000" in m.value or "950.000" in m.value for m in app.metric) or app.metric)  # cotización en vivo visible
        metrics = {m.label: m.value for m in app.metric}
        self.assertEqual(metrics["Pago único"], "$ 950.000")
        self.assertEqual(metrics["Mensualidad Care"], "$ 85.000")  # Care obligatorio con la suscripción
        self.assertTrue(app.checkbox(key="wz_care_True").disabled)
        app.checkbox(key="wz_setup").check().run()
        self.assertEqual({m.label: m.value for m in app.metric}["Pago único"], "$ 1.350.000")  # + Setup
        self.click(app, "wz_next2")
        self.assertEqual(app.session_state["_wiz_prospect"]["step"], 3)
        self.click(app, "wz_create")  # sin consentimiento no guarda
        self.assertTrue(any("Ley 1581" in e.value for e in app.error))
        self.assertNotIn("Ferretería del Valle", [str(v) for v in self.workbook(app)["2_Clientes_Ventas"]["empresa_nombre"]])
        app.checkbox(key="wz_consent").check()
        self.click(app, "wz_create")
        sales = self.workbook(app)["2_Clientes_Ventas"]
        row = sales[sales["empresa_nombre"] == "Ferretería del Valle"].iloc[0]
        self.assertEqual((float(row["valor_unico_cop"]), float(row["valor_mensual_cop"]), bool(row["incluye_care"])), (1_350_000.0, 85000.0, True))
        self.assertEqual(str(row["vendedor_id"]), "USR-CEO")
        self.assertEqual(str(row["etapa_embudo"]), "3. Diagnóstico 30m")  # pasa el filtro 3 de 4 y se agenda el diagnóstico
        self.assertEqual(app.session_state["_wiz_prospect"], {"step": 1, "data": {}})  # el asistente vuelve a empezar, sin datos viejos
        events = self.workbook(app)["6_Calendario_Eventos"]
        self.assertIn("EVT-" + str(row["venta_id"]) + "-DIAG", [str(v) for v in events["evento_id"]])

    def test_wizard_double_click_does_not_duplicate_the_sale(self):
        app = self.run_dialog("ceo", "prospect_wizard", state={"_wiz_prospect": {"step": 3, "data": {
            "empresa_nombre": "Doble Clic", "segmento": "Pyme (<=10 empleados)", "calificacion": [True] * 4, "producto": "SAVA Flow",
            "incluye_setup": False, "incluye_care": True, "cuotas": 1, "vendedor_id": "USR-CEO"}}})
        app.checkbox(key="wz_consent").check()
        app.button(key="wz_create").click().run()
        self.ok(app)
        sales = self.workbook(app)["2_Clientes_Ventas"]
        self.assertEqual(int((sales["empresa_nombre"] == "Doble Clic").sum()), 1)

    def test_employee_wizard_cannot_choose_another_seller(self):
        app = self.run_dialog("isabela", "prospect_wizard", state={"_wiz_prospect": {"step": 2, "data": {
            "empresa_nombre": "X", "segmento": "Pyme (<=10 empleados)", "calificacion": [True] * 4}}})
        self.assertEqual([s.label for s in app.selectbox if s.label.startswith("Vendedor")], [])  # el vendedor es ella misma

    # --- tarea, reunión, pago, persona ---------------------------------------------------------------------
    def test_task_dialog_creates_task_with_defaults(self):
        app = self.run_dialog("ceo", "task_dialog")
        app.text_input(key="tk_title").set_value("Llamar a Ferretería Central")
        app.selectbox(key="tk_prio").set_value("Alta")
        self.click(app, "tk_save")
        tasks = self.workbook(app)["3_Tareas"]
        row = tasks[tasks["titulo"] == "Llamar a Ferretería Central"].iloc[0]
        self.assertEqual((row["prioridad"], row["estado"], row["asignado_a_id"]), ("Alta", "Pendiente", "USR-CEO"))

    def test_task_dialog_rejects_empty_title_and_employee_sees_only_self(self):
        app = self.run_dialog("isabela", "task_dialog")
        self.assertEqual((len(app.selectbox(key="tk_who").options), app.selectbox(key="tk_who").value), (1, "USR-C06"))  # solo ella misma
        self.click(app, "tk_save")
        self.assertTrue(any("título" in e.value for e in app.error))

    def test_event_dialog_defaults_duration_and_title_by_type(self):
        app = self.run_dialog("ceo", "event_dialog")
        app.selectbox(key="ev_kind").set_value("Diagnóstico Cliente (30m)").run()
        self.ok(app)
        self.assertTrue(any("30 min" in c.value for c in app.caption))
        self.click(app, "ev_save")
        events = self.workbook(app)["6_Calendario_Eventos"]
        row = events[events["tipo_evento"] == "Diagnóstico Cliente (30m)"].iloc[0]
        self.assertEqual(str(row["fecha_inicio_iso"])[11:], "10:00")
        self.assertEqual(str(row["fecha_fin_iso"])[11:], "10:30")

    def test_payment_dialog_suggests_next_installment_and_updates_balance(self):
        app = self.run_dialog("ceo", "payment_dialog", args=("VTA-SEED",), seed="prospect")
        self.assertEqual(app.selectbox(key="pay_sale").value, "VTA-SEED")
        app.select_slider(key="pay_n_VTA-SEED").set_value(3).run()
        self.ok(app)
        suggested = app.number_input(key="pay_a_VTA-SEED_3").value
        self.assertAlmostEqual(suggested, 4_400_000 / 3, delta=1)  # licencia + Setup en 3 cuotas
        self.click(app, "pay_save")
        wb = self.workbook(app)
        paid = wb["8_Pagos"].query("venta_id == 'VTA-SEED'")
        self.assertEqual(len(paid), 1)
        sale = wb["2_Clientes_Ventas"].query("venta_id == 'VTA-SEED'").iloc[0]
        self.assertAlmostEqual(float(sale["monto_recaudado_cop"]), float(paid.iloc[0]["monto_cop"]))

    def test_payment_dialog_on_fully_paid_sale_registers_nothing(self):
        app = self.run_dialog("ceo", "payment_dialog", args=("V1",))
        before = len(self.workbook(app)["8_Pagos"])
        self.click(app, "pay_save")
        self.assertEqual(len(self.workbook(app)["8_Pagos"]), before)
        self.assertTrue(app.error)

    def test_person_dialog_adds_person_and_blocks_duplicate_email(self):
        app = self.run_dialog("ceo", "person_dialog")
        app.text_input(key="pp_name").set_value("Nueva Persona")
        app.text_input(key="pp_mail").set_value("nueva@example.test")
        self.click(app, "pp_save")
        users = self.workbook(app)["1_Usuarios"]
        self.assertIn("nueva@example.test", [str(v) for v in users["correo"]])
        self.click(app, "pp_save")  # mismo ID pendiente: reintento idempotente
        self.assertEqual(int((self.workbook(app)["1_Usuarios"]["correo"] == "nueva@example.test").sum()), 1)

    # --- acciones rápidas -------------------------------------------------------------------------------------
    def test_quick_actions_move_the_sale_and_create_follow_ups(self):
        app = self.run_dialog("ceo", "advance_dialog", args=("VTA-SEED", "diagnostico"), seed="prospect")
        self.click(app, "ad_ok")
        sale = self.workbook(app)["2_Clientes_Ventas"].query("venta_id == 'VTA-SEED'").iloc[0]
        self.assertEqual(str(sale["etapa_embudo"]), "3. Diagnóstico 30m")
        self.assertIn("EVT-VTA-SEED-DIAG", [str(v) for v in self.workbook(app)["6_Calendario_Eventos"]["evento_id"]])

    def test_close_action_shows_tier_creates_setup_and_care_tasks(self):
        app = self.run_dialog("ceo", "advance_dialog", args=("VTA-SEED", "cerrar"), seed="prospect")
        self.assertTrue(any("venta n.º" in s.value for s in app.success))
        self.click(app, "ad_ok")
        wb = self.workbook(app)
        self.assertEqual(str(wb["2_Clientes_Ventas"].query("venta_id == 'VTA-SEED'").iloc[0]["etapa_embudo"]), "5. Cierre")
        task_ids = [str(v) for v in wb["3_Tareas"]["tarea_id"]]
        self.assertIn("TSK-VTA-SEED-SETUP", task_ids)
        self.assertIn("TSK-VTA-SEED-CARE7", task_ids)

    def test_loss_action_requires_an_explicit_confirmation(self):
        app = self.run_dialog("ceo", "advance_dialog", args=("VTA-SEED", "perdida"), seed="prospect")
        self.assertTrue(app.button(key="ad_ok").disabled)
        self.assertNotEqual(str(self.workbook(app)["2_Clientes_Ventas"].query("venta_id == 'VTA-SEED'").iloc[0]["etapa_embudo"]), "Perdido")
        app.checkbox(key="ad_loss_confirm_VTA-SEED").check().run()
        self.assertFalse(app.button(key="ad_ok").disabled)
        self.click(app, "ad_ok")
        sale = self.workbook(app)["2_Clientes_Ventas"].query("venta_id == 'VTA-SEED'").iloc[0]
        self.assertEqual(str(sale["etapa_embudo"]), "Perdido")

    def test_every_quick_action_dialog_renders_without_errors(self):
        for action in ("diagnostico", "propuesta", "cerrar", "instalar", "care", "perdida"):
            with self.subTest(action=action):
                self.run_dialog("ceo", "advance_dialog", args=("VTA-SEED", action), seed="prospect")

    def test_offboarding_requires_confirmation_before_deactivation(self):
        app = AppTest.from_function(render_offboarding, default_timeout=40).run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertTrue(app.button(key="baja-USR-C06").disabled)
        app.checkbox(key="baja-confirm-USR-C06").check().run()
        self.assertFalse(app.button(key="baja-USR-C06").disabled)


if __name__ == "__main__":
    unittest.main()
