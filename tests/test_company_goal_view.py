"""Pantalla «Meta de la empresa» (Tareas → Metas): el líder marca ventas y se guarda; el equipo solo ve."""
import unittest
from datetime import date
from unittest import mock

from streamlit.testing.v1 import AppTest

from sava_app import company_goal as cg, rules
from sava_app.catalog import PRICE_LIST_V4
from sava_app.data import append_unique
from sava_app.schema import serialize_workbook
from support import FakeGitHub, sample_workbook
from test_startup_and_views import render_section, rendered_text

DEC_18 = date(2026, 12, 18)


class CompanyGoalViewTests(unittest.TestCase):
    def open(self, role, with_prices=True, prepare=None):
        workbook = sample_workbook()
        if with_prices:  # la lista de precios vigente cargada en Parámetros (Ajustes → «Actualizar lista de precios»)
            for key, (value, description) in PRICE_LIST_V4.items():
                workbook["0_Parametros"] = append_unique(workbook["0_Parametros"], "clave", {"clave": key, "valor": value, "descripcion": description})
        if prepare:
            prepare(workbook)
        app = AppTest.from_function(render_section, args=(role, "Ventas y clientes"), default_timeout=30)
        app.session_state["fake"] = FakeGitHub(serialize_workbook(workbook))
        app.session_state["sv_view"] = "Metas"
        app.run()
        app.sidebar.radio[0].set_value("Ventas y clientes").run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def goal_boxes(self, app):
        return [box for box in app.checkbox if str(box.key).startswith("cgoal_2026-12_")]

    @mock.patch("sava_app.views_goal.today", return_value=DEC_18)
    def test_leader_ticks_a_sale_and_it_is_saved_with_audit(self, _today):
        app = self.open("lider")
        boxes = self.goal_boxes(app)
        self.assertEqual(len(boxes), 9)  # 2 SAVA Basic + 2 pares NFC + 5 unidades NFC
        self.assertIn("Faltan", rendered_text(app))
        boxes[0].check().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        workbook = app.session_state["fake"].workbook()
        params = rules.read_parameters(workbook["0_Parametros"])
        plan = cg.read_plan(params, "2026-12")
        self.assertEqual([item["hecho"] for item in plan["items"]], [True] + [False] * 8)
        self.assertIn("actualizar meta de la empresa", [str(v) for v in workbook["7_Log_Trazabilidad"]["accion"]])

    @mock.patch("sava_app.views_goal.today", return_value=DEC_18)
    def test_employee_sees_the_goal_but_cannot_tick(self, _today):
        app = self.open("empleado")
        boxes = self.goal_boxes(app)
        self.assertEqual(len(boxes), 9)
        self.assertTrue(all(box.disabled for box in boxes))
        text = rendered_text(app)
        self.assertNotIn("Joseph (75 %)", text)
        self.assertNotIn("Editar la meta", [e.label for e in app.expander])

    @mock.patch("sava_app.views_goal.today", return_value=DEC_18)
    def test_missing_prices_explain_how_to_load_them(self, _today):
        app = self.open("lider", with_prices=False)
        self.assertEqual(self.goal_boxes(app), [])
        self.assertIn("Actualizar lista de precios", rendered_text(app))

    @mock.patch("sava_app.views_goal.today", return_value=DEC_18)
    def test_prospect_closed_in_sales_ticks_its_goal_and_advance_shows_recovery(self, _today):
        def prepare(workbook):
            from sava_app import payroll
            from sava_app.views_goal import _team
            team = _team(workbook["1_Usuarios"], "2026-12")
            plan = cg.default_plan("2026-12", team, 170000)
            plan["items"][2]["venta_id"] = "VTA-META-03"  # un par NFC: 70.000
            params = workbook["0_Parametros"]
            params = append_unique(params, "clave", {"clave": cg.plan_key("2026-12"), "valor": cg.dump_plan(plan), "descripcion": ""})
            workbook["0_Parametros"] = append_unique(params, "clave", {
                "clave": payroll.advance_key("2026-12"), "valor": 170000 * len(team), "descripcion": "Pagado por Joseph"})
            workbook["2_Clientes_Ventas"] = append_unique(workbook["2_Clientes_Ventas"], "venta_id", {
                "venta_id": "VTA-META-03", "empresa_nombre": "Barbería La 7", "etapa_embudo": "5. Cierre", "producto": "SAVA NFC",
                "segmento": "Sin cliente registrado", "fecha_creacion": "2026-12-18", "fecha_cierre": "2026-12-18"})

        app = self.open("lider", prepare=prepare)
        boxes = self.goal_boxes(app)
        closed = [box for box in boxes if box.value]
        self.assertEqual(len(closed), 1)
        self.assertTrue(closed[0].disabled)
        self.assertIn("Barbería La 7", closed[0].label)
        text = rendered_text(app)
        self.assertIn("ya los pagaste de tu bolsillo", text)
        self.assertIn("recuperas $ 35.000", text)

    def test_leader_applies_current_payment_parameters_from_settings(self):
        app = AppTest.from_function(render_section, args=("lider", "Administración"), default_timeout=30)
        app.session_state["adm_view"] = "Parámetros y precios"
        app.run()
        app.sidebar.radio[0].set_value("Administración").run()
        [button] = [b for b in app.button if b.label == "Aplicar parámetros vigentes"]
        button.click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        params = rules.read_parameters(app.session_state["fake"].workbook()["0_Parametros"])
        self.assertEqual((params["comision.vendedor_pct"], params["comision.bono_integrante_pct"], params["reparto.sava_pct"]), ("10", "5", "25"))
        self.assertEqual(params["contratista.honorarios_mes_cop.2026-12"], "170000")
        self.assertEqual(rules.parameter_changes(app.session_state["fake"].workbook()["0_Parametros"]), [])


if __name__ == "__main__":
    unittest.main()
