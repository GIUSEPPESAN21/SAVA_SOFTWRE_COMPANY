"""El motor de liquidación debe reproducir los números del Plan Comercial y Meta de Diciembre 2026."""
import unittest

import pandas as pd

from sava_app import payroll, rules
from sava_app.data import append_unique
from sava_app.schema import create_empty_workbook, load_workbook_bytes, validate_workbook
from support import frame

SELLERS = {"isabela": "USR-C06", "salome": "USR-C05", "sebastian": "USR-C04", "alejandro": "USR-C02"}


def base_workbook():
    wb = load_workbook_bytes(create_empty_workbook())
    wb["0_Parametros"] = frame("0_Parametros", [
        {"clave": key, "valor": value, "descripcion": d} for key, (value, d) in rules.PARAMETER_DEFAULTS.items()])
    users = [{"user_id": "USR-CEO", "nombre_completo": "CEO", "rol": "Lider", "correo": "ceo@example.test", "activo": True}]
    names = {"USR-C01": "Juan", "USR-C02": "Alejandro", "USR-C03": "Karen", "USR-C04": "Sebastian",
             "USR-C05": "Salome", "USR-C06": "Isabela"}
    for uid, name in names.items():
        users.append({"user_id": uid, "nombre_completo": name, "rol": "Empleado", "activo": True,
                      "correo": f"{name.lower()}@example.test", "horas_mes_base": 10, "honorarios_mes_cop": 130000})
    wb["1_Usuarios"] = frame("1_Usuarios", users)
    return wb


def add_sale(wb, venta_id, seller, order, date_close="2026-12-10", stage="5. Cierre"):
    row = {"venta_id": venta_id, "empresa_nombre": f"Cliente {venta_id}", "etapa_embudo": stage, "vendedor_id": seller,
           "fecha_cierre": date_close, "orden_cierre_mes": order, "autorizacion_datos_1581": True,
           "fecha_creacion": "2026-12-01"}
    wb["2_Clientes_Ventas"] = append_unique(wb["2_Clientes_Ventas"], "venta_id", row)


def add_payment(wb, pago_id, venta_id, amount, concept, date="2026-12-15"):
    wb["8_Pagos"] = append_unique(wb["8_Pagos"], "pago_id", {
        "pago_id": pago_id, "venta_id": venta_id, "fecha_pago": date, "monto_cop": amount, "concepto": concept,
        "registrado_por_id": "USR-CEO"})


class PlanComercialAnchorsTests(unittest.TestCase):
    def meta_scenario(self):
        wb = base_workbook()
        add_sale(wb, "V1", SELLERS["isabela"], 1)
        add_sale(wb, "V2", SELLERS["salome"], 2)
        add_sale(wb, "V3", SELLERS["sebastian"], 3)
        add_sale(wb, "V4", SELLERS["alejandro"], 4)
        add_payment(wb, "P1", "V1", 950000, "Entrada suscripción")
        add_payment(wb, "P2", "V2", 950000, "Entrada suscripción")
        add_payment(wb, "P3", "V3", 4000000, "Licencia")
        add_payment(wb, "P4", "V4", 950000, "Entrada suscripción")
        validate_workbook(wb)
        return wb

    def test_meta_scenario_matches_plan_to_the_peso(self):
        result = payroll.liquidate(self.meta_scenario(), "2026-12")
        s = result["resumen"]
        self.assertEqual(s["ventas_pago_unico_cop"], 6_850_000)
        self.assertEqual(s["comision_cop"], 833_500)
        self.assertEqual(s["bono_equipo_cop"], 441_500)
        self.assertEqual(s["honorarios_cop"], 780_000)
        self.assertEqual(s["ceo_60_cop"], 4_110_000)
        self.assertEqual(s["reserva_cop"], 685_000)
        self.assertEqual(s["queda_ceo_cop"], 4_795_000)
        team_total = s["honorarios_cop"] + s["comision_cop"] + s["bono_equipo_cop"]
        self.assertEqual(team_total, 2_055_000)  # «Equipo recibe» del plan

    def test_per_person_totals_match_plan_table(self):
        rows = {r["nombre"]: r["total_cop"] for r in payroll.liquidate(self.meta_scenario(), "2026-12")["filas"]}
        # El plan muestra el bono por persona redondeado ($73.583,33); aquí el total se reparte exacto,
        # por lo que cada persona puede diferir en 1 peso de la tabla del plan.
        for name, expected in (("Sebastian", 723_583), ("Salome", 298_583), ("Isabela", 298_583),
                               ("Alejandro", 327_083), ("Juan", 203_583), ("Karen", 203_583)):
            self.assertAlmostEqual(rows[name], expected, delta=1, msg=name)
        self.assertEqual(sum(rows.values()), 2_055_000)  # el total sí es exacto

    def test_positive_scenario_with_setup_and_care_matches_plan(self):
        wb = base_workbook()
        for venta, seller, order in (("V1", "isabela", 1), ("V2", "salome", 2), ("V3", "sebastian", 3), ("V4", "alejandro", 4)):
            add_sale(wb, venta, SELLERS[seller], order)
        add_payment(wb, "P1", "V1", 950000, "Entrada suscripción")
        add_payment(wb, "P1S", "V1", 400000, "SAVA Setup")
        add_payment(wb, "P2", "V2", 950000, "Entrada suscripción")
        add_payment(wb, "P2S", "V2", 400000, "SAVA Setup")
        add_payment(wb, "P3", "V3", 4000000, "Licencia")
        add_payment(wb, "P3S", "V3", 400000, "SAVA Setup")
        add_payment(wb, "P4", "V4", 950000, "Entrada suscripción")
        s = payroll.liquidate(wb, "2026-12")["resumen"]
        self.assertEqual(s["ventas_pago_unico_cop"], 8_050_000)
        self.assertEqual(s["comision_cop"], 965_500)
        self.assertEqual(s["bono_equipo_cop"], 509_500)
        self.assertEqual(s["reserva_cop"], 965_000)
        self.assertEqual(s["queda_ceo_cop"], 5_795_000)

    def test_conservative_scenario_has_negative_reserve(self):
        wb = base_workbook()
        add_sale(wb, "V1", SELLERS["isabela"], 1)
        add_sale(wb, "V2", SELLERS["salome"], 2)
        add_payment(wb, "P1", "V1", 950000, "Entrada suscripción")
        add_payment(wb, "P2", "V2", 950000, "Entrada suscripción")
        s = payroll.liquidate(wb, "2026-12")["resumen"]
        self.assertEqual((s["comision_cop"], s["bono_equipo_cop"], s["reserva_cop"]), (190_000, 95_000, -305_000))
        self.assertEqual(s["queda_ceo_cop"], 835_000)


class CommissionRulesTests(unittest.TestCase):
    def test_care_monthly_fee_never_commissions(self):
        wb = base_workbook()
        add_sale(wb, "V1", SELLERS["isabela"], 1)
        add_payment(wb, "P1", "V1", 85000, "SAVA Care")
        s = payroll.liquidate(wb, "2026-12")["resumen"]
        self.assertEqual((s["comision_cop"], s["bono_equipo_cop"], s["ingreso_care_cop"]), (0, 0, 85_000))

    def test_ceo_closing_only_generates_team_bonus(self):
        wb = base_workbook()
        add_sale(wb, "V1", "USR-CEO", 1)
        add_payment(wb, "P1", "V1", 1000000, "Licencia")
        s = payroll.liquidate(wb, "2026-12")["resumen"]
        self.assertEqual((s["comision_cop"], s["bono_equipo_cop"]), (0, 50_000))

    def test_two_closers_split_commission_equally(self):
        wb = base_workbook()
        add_sale(wb, "V1", SELLERS["isabela"], 1)
        wb["2_Clientes_Ventas"].loc[0, "covendedor_id"] = SELLERS["salome"]
        add_payment(wb, "P1", "V1", 1000000, "Licencia")
        rows = {r["nombre"]: r["comision_cop"] for r in payroll.liquidate(wb, "2026-12")["filas"]}
        self.assertEqual((rows["Isabela"], rows["Salome"], rows["Juan"]), (50_000, 50_000, 0))

    def test_installment_pays_in_proportion_in_the_month_it_is_received(self):
        wb = base_workbook()
        add_sale(wb, "V1", SELLERS["isabela"], 1)
        add_payment(wb, "P1", "V1", 475000, "Entrada suscripción", date="2026-12-20")
        add_payment(wb, "P2", "V1", 475000, "Entrada suscripción", date="2027-01-05")
        self.assertEqual(payroll.liquidate(wb, "2026-12")["resumen"]["comision_cop"], 47_500)
        self.assertEqual(payroll.liquidate(wb, "2027-01")["resumen"]["comision_cop"], 47_500)  # conserva su escalón

    def test_sale_without_seller_or_not_closed_causes_no_commission_and_warns(self):
        wb = base_workbook()
        add_sale(wb, "V1", "", 1)
        add_sale(wb, "V2", SELLERS["isabela"], 2, stage="4. Demo 48h y Propuesta", date_close="")
        wb["2_Clientes_Ventas"].loc[1, "orden_cierre_mes"] = ""
        add_payment(wb, "P1", "V1", 1000000, "Licencia")
        add_payment(wb, "P2", "V2", 1000000, "Licencia")
        result = payroll.liquidate(wb, "2026-12")
        self.assertEqual(result["resumen"]["comision_cop"], 0)
        self.assertEqual(len(result["advertencias"]), 2)

    def test_overtime_is_paid_at_parametrized_rate_only_when_authorized(self):
        wb = base_workbook()
        wb["3_Tareas"] = frame("3_Tareas", [
            {"tarea_id": "T1", "titulo": "Instalación", "estado": "Completada", "prioridad": "Alta",
             "asignado_a_id": "USR-C02", "creado_por_id": "USR-CEO", "fecha_completada": "2026-12-12",
             "horas_reales": 12, "es_hora_extra": True},
            {"tarea_id": "T2", "titulo": "Sin autorizar", "estado": "Completada", "prioridad": "Baja",
             "asignado_a_id": "USR-C02", "creado_por_id": "USR-CEO", "fecha_completada": "2026-12-13",
             "horas_reales": 5, "es_hora_extra": False}])
        rows = {r["nombre"]: r["horas_extra_cop"] for r in payroll.liquidate(wb, "2026-12")["filas"]}
        self.assertEqual(rows["Alejandro"], 156_000)  # 12 h x $13.000, igual que «una instalación toma ~12 h»

    def test_missing_parameters_block_the_calculation(self):
        wb = base_workbook()
        wb["0_Parametros"] = wb["0_Parametros"].iloc[0:0]
        with self.assertRaisesRegex(payroll.PayrollError, "Faltan parámetros"):
            payroll.liquidate(wb, "2026-12")

    def test_contractor_removed_before_the_period_is_not_paid(self):
        wb = base_workbook()
        wb["1_Usuarios"].loc[wb["1_Usuarios"]["user_id"] == "USR-C01", ["activo", "fecha_baja"]] = [False, "2026-11-30"]
        names = [r["nombre"] for r in payroll.liquidate(wb, "2026-12")["filas"]]
        self.assertNotIn("Juan", names)
        self.assertEqual(len(names), 5)

    def test_tier_status_and_goal_progress(self):
        wb = base_workbook()
        add_sale(wb, "V1", SELLERS["isabela"], 1)
        add_sale(wb, "V2", SELLERS["isabela"], 2)
        self.assertEqual(payroll.month_tier_status(wb, "2026-12"), {"cierres": 2, "escalon": 1, "faltan_para_escalon_2": 1})
        wb["9_Metas"] = frame("9_Metas", [
            {"meta_id": "M1", "user_id": "USR-C06", "periodo": "2026-12", "indicador": "Cierres", "objetivo": 1},
            {"meta_id": "M2", "user_id": "USR-C06", "periodo": "2026-12", "indicador": "Contactos", "objetivo": 15, "logrado": 9}])
        rows = {r["Indicador"]: r for r in payroll.goal_progress(wb, "2026-12", "USR-C06")}
        self.assertEqual((rows["Cierres"]["Logrado"], rows["Cierres"]["Avance %"]), (2.0, 200))
        self.assertEqual((rows["Contactos"]["Logrado"], rows["Contactos"]["Avance %"]), (9.0, 60))
        self.assertIsInstance(pd.DataFrame(rows.values()), pd.DataFrame)


if __name__ == "__main__":
    unittest.main()
