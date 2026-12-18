"""El motor de liquidación reproduce los números del Plan de Empresa 2026 (§8 y §9.7) y del otrosí N.º 2."""
import unittest

import pandas as pd

from sava_app import payroll, rules
from sava_app.data import append_unique
from sava_app.schema import create_empty_workbook, load_workbook_bytes, validate_workbook
from support import frame

SELLERS = {"alejandro": "USR-C02", "salome": "USR-C05", "joseph": "USR-CEO", "valeria": "USR-C06", "mateo": "USR-C04"}


OTHER_PEOPLE = {"USR-C01": "Andres", "USR-C03": "Laura", "USR-C04": "Mateo", "USR-C06": "Valeria"}


def team_workbook():
    """Equipo actual: Joseph (Lider), Alejandro y Salomé."""
    wb = base_workbook()
    users = wb["1_Usuarios"]
    wb["1_Usuarios"] = users[~users["user_id"].isin(list(OTHER_PEOPLE))].reset_index(drop=True)
    return wb


def base_workbook():
    wb = load_workbook_bytes(create_empty_workbook())
    wb["0_Parametros"] = frame("0_Parametros", [
        {"clave": key, "valor": value, "descripcion": d} for key, (value, d) in rules.PARAMETER_DEFAULTS.items()])
    users = [{"user_id": "USR-CEO", "nombre_completo": "CEO", "rol": "Lider", "correo": "ceo@example.test", "activo": True}]
    for uid, name in OTHER_PEOPLE.items():  # personas de prueba para otras suites; la liquidación usa team_workbook()
        users.append({"user_id": uid, "nombre_completo": name, "rol": "Empleado", "activo": True,
                      "correo": f"{name.lower()}@example.test", "horas_mes_base": 10, "honorarios_mes_cop": 130000})
    for uid, name in {"USR-C02": "Alejandro", "USR-C05": "Salome"}.items():
        users.append({"user_id": uid, "nombre_completo": name, "rol": "Empleado", "activo": True,
                      "correo": f"{name.lower()}@example.test", "horas_mes_base": 10})
    wb["1_Usuarios"] = frame("1_Usuarios", users)
    return wb


def add_sale(wb, venta_id, seller, order=1, date_close="2026-12-10", stage="5. Cierre", product="SAVA Basic"):
    row = {"venta_id": venta_id, "empresa_nombre": f"Cliente {venta_id}", "etapa_embudo": stage, "vendedor_id": seller,
           "fecha_cierre": date_close, "orden_cierre_mes": order, "producto": product, "autorizacion_datos_1581": True,
           "fecha_creacion": "2026-12-01"}
    wb["2_Clientes_Ventas"] = append_unique(wb["2_Clientes_Ventas"], "venta_id", row)


def add_payment(wb, pago_id, venta_id, amount, concept, date="2026-12-15"):
    wb["8_Pagos"] = append_unique(wb["8_Pagos"], "pago_id", {
        "pago_id": pago_id, "venta_id": venta_id, "fecha_pago": date, "monto_cop": amount, "concepto": concept,
        "registrado_por_id": "USR-CEO"})


def sell(wb, venta_id, seller, plan, date="2026-12-15"):
    """Venta cerrada con su primer pago: SAVA Basic o suscripción con el 1.er mes de SAVA Care."""
    entry = {"basic": (350000, "Entrada Basic", "SAVA Basic"), "suscripcion": (950000, "Entrada suscripción", "SAVA Stock (Suscripción)")}[plan]
    add_sale(wb, venta_id, seller, product=entry[2])
    add_payment(wb, f"{venta_id}-E", venta_id, entry[0], entry[1], date=date)
    add_payment(wb, f"{venta_id}-C1", venta_id, 90000, "SAVA Care", date=date)


def nfc(wb, venta_id, seller, amount):
    add_sale(wb, venta_id, seller, product="SAVA NFC")
    add_payment(wb, f"{venta_id}-N", venta_id, amount, "SAVA NFC")


class PlanDeEmpresaAnchorsTests(unittest.TestCase):
    def suscripciones(self):
        """§8.1: Alejandro y Salomé venden 1 suscripción y 1 SAVA Basic cada uno; Joseph vende 1 SAVA Basic."""
        wb = team_workbook()
        sell(wb, "V1", SELLERS["alejandro"], "suscripcion")
        sell(wb, "V2", SELLERS["alejandro"], "basic")
        sell(wb, "V3", SELLERS["salome"], "suscripcion")
        sell(wb, "V4", SELLERS["salome"], "basic")
        sell(wb, "V5", SELLERS["joseph"], "basic")
        validate_workbook(wb)
        return wb

    def test_december_with_subscriptions_matches_plan_to_the_peso(self):
        result = payroll.liquidate(self.suscripciones(), "2026-12")
        s = result["resumen"]
        self.assertEqual(s["recaudo_total_cop"], 3_400_000)  # 2 × 1.040.000 + 3 × 440.000
        self.assertEqual(s["comision_cop"], 296_000)
        self.assertEqual(s["bono_equipo_cop"], 340_000)
        self.assertEqual(s["honorarios_cop"], 340_000)
        self.assertEqual(s["equipo_cop"], 976_000)
        self.assertEqual(s["utilidad_cop"], 2_424_000)
        self.assertEqual(s["reserva_cop"], 340_000)
        self.assertEqual((s["sava_cop"], s["joseph_cop"]), (521_000, 1_563_000))
        self.assertEqual({r["nombre"]: r["total_cop"] for r in result["filas"]}, {"Alejandro": 488_000, "Salome": 488_000})

    def test_january_with_full_reserve_matches_plan(self):
        wb = self.suscripciones()
        wb["8_Pagos"]["fecha_pago"] = "2027-01-15"
        wb["0_Parametros"] = rules_set(wb["0_Parametros"], "reserva.saldo_cop", "340000")
        result = payroll.liquidate(wb, "2027-01")
        s = result["resumen"]
        self.assertEqual(s["honorarios_cop"], 260_000)  # $130.000 desde enero
        self.assertEqual(s["reserva_cop"], 0)
        self.assertEqual(s["joseph_cop"], 1_878_000)
        self.assertEqual({r["nombre"]: r["total_cop"] for r in result["filas"]}, {"Alejandro": 448_000, "Salome": 448_000})

    def test_december_goal_matches_financial_model(self):
        """Meta: 2 SAVA Basic + 2 pares NFC + 5 NFC sueltas = $1.220.000."""
        wb = team_workbook()
        sell(wb, "B1", SELLERS["alejandro"], "basic")
        sell(wb, "B2", SELLERS["salome"], "basic")
        nfc(wb, "N1", SELLERS["salome"], 70000)
        nfc(wb, "N2", SELLERS["salome"], 70000)
        nfc(wb, "N3", SELLERS["alejandro"], 200000)
        s = payroll.liquidate(wb, "2026-12")
        rows = {r["nombre"]: r["total_cop"] for r in s["filas"]}
        s = s["resumen"]
        self.assertEqual(s["recaudo_total_cop"], 1_220_000)
        self.assertEqual(s["equipo_cop"], 686_000)
        self.assertEqual(rows, {"Alejandro": 343_000, "Salome": 343_000})
        self.assertEqual((s["reserva_cop"], s["sava_cop"], s["joseph_cop"]), (340_000, 48_500, 145_500))

    def test_month_without_sales_needs_the_reserve(self):
        s = payroll.liquidate(team_workbook(), "2026-12")["resumen"]
        self.assertEqual((s["equipo_cop"], s["falta_cop"], s["reserva_cop"], s["joseph_cop"]), (340_000, 340_000, 0, 0))

    def test_fees_paid_by_joseph_are_recovered_before_the_reserve(self):
        """Diciembre: Joseph pagó de su bolsillo 2 × 170.000; cada venta primero le devuelve ese anticipo."""
        wb = team_workbook()
        wb["0_Parametros"] = append_unique(wb["0_Parametros"], "clave", {
            "clave": payroll.advance_key("2026-12"), "valor": 340000, "descripcion": "Pagado por Joseph"})
        s = payroll.liquidate(wb, "2026-12")["resumen"]
        self.assertEqual((s["anticipo_cop"], s["recuperado_cop"], s["por_recuperar_cop"]), (340_000, 0, 340_000))
        nfc(wb, "N1", SELLERS["salome"], 70000)  # 35.000 de bono; los otros 35.000 devuelven parte del anticipo
        s = payroll.liquidate(wb, "2026-12")["resumen"]
        self.assertEqual((s["recuperado_cop"], s["por_recuperar_cop"]), (35_000, 305_000))
        self.assertEqual(payroll.liquidate(team_workbook(), "2026-12")["resumen"]["anticipo_cop"], 0)


def rules_set(params, key, value):
    from sava_app.data import replace_values
    return replace_values(params, "clave", key, {"valor": value})


class CommissionRulesTests(unittest.TestCase):
    def test_only_the_first_care_month_commissions(self):
        wb = team_workbook()
        sell(wb, "V1", SELLERS["alejandro"], "basic")
        add_payment(wb, "V1-C2", "V1", 90000, "SAVA Care", date="2027-01-10")
        dec = payroll.liquidate(wb, "2026-12")["resumen"]
        jan = payroll.liquidate(wb, "2027-01")["resumen"]
        self.assertEqual(dec["base_comisionable_cop"], 440_000)
        self.assertEqual((jan["comision_cop"], jan["bono_equipo_cop"], jan["ingreso_care_cop"]), (0, 0, 90_000))

    def test_joseph_closing_only_generates_team_bonus(self):
        wb = team_workbook()
        add_sale(wb, "V1", "USR-CEO", product="SAVA Stock (Licencia)")
        add_payment(wb, "P1", "V1", 1000000, "Licencia")
        s = payroll.liquidate(wb, "2026-12")["resumen"]
        self.assertEqual((s["comision_cop"], s["bono_equipo_cop"]), (0, 100_000))  # 5 % para cada uno de los 2

    def test_two_sellers_split_commission_equally(self):
        wb = team_workbook()
        add_sale(wb, "V1", SELLERS["alejandro"], product="SAVA Stock (Licencia)")
        wb["2_Clientes_Ventas"].loc[0, "covendedor_id"] = SELLERS["salome"]
        add_payment(wb, "P1", "V1", 1000000, "Licencia")
        rows = {r["nombre"]: r["comision_cop"] for r in payroll.liquidate(wb, "2026-12")["filas"]}
        self.assertEqual(rows, {"Alejandro": 50_000, "Salome": 50_000})

    def test_no_tier_even_from_the_third_sale(self):
        wb = team_workbook()
        for n in range(1, 5):
            add_sale(wb, f"V{n}", SELLERS["alejandro"], n, product="SAVA Stock (Licencia)")
            add_payment(wb, f"P{n}", f"V{n}", 1000000, "Licencia")
        self.assertEqual(payroll.liquidate(wb, "2026-12")["resumen"]["comision_cop"], 400_000)

    def test_installment_pays_in_proportion_in_the_month_it_is_received(self):
        wb = team_workbook()
        add_sale(wb, "V1", SELLERS["alejandro"], product="SAVA Stock (Suscripción)")
        add_payment(wb, "P1", "V1", 475000, "Entrada suscripción", date="2026-12-20")
        add_payment(wb, "P2", "V1", 475000, "Entrada suscripción", date="2027-01-05")
        self.assertEqual(payroll.liquidate(wb, "2026-12")["resumen"]["comision_cop"], 47_500)
        self.assertEqual(payroll.liquidate(wb, "2027-01")["resumen"]["comision_cop"], 47_500)

    def test_sale_without_seller_or_not_closed_causes_no_commission_and_warns(self):
        wb = team_workbook()
        add_sale(wb, "V1", "", 1)
        add_sale(wb, "V2", SELLERS["salome"], 2, stage="4. Demo 48h y Propuesta", date_close="")
        wb["2_Clientes_Ventas"].loc[1, "orden_cierre_mes"] = ""
        add_payment(wb, "P1", "V1", 1000000, "Licencia")
        add_payment(wb, "P2", "V2", 1000000, "Licencia")
        result = payroll.liquidate(wb, "2026-12")
        self.assertEqual(result["resumen"]["comision_cop"], 0)
        self.assertEqual(len(result["advertencias"]), 2)

    def test_fee_by_period_beats_person_and_general_value(self):
        wb = team_workbook()
        wb["1_Usuarios"].loc[wb["1_Usuarios"]["user_id"] == "USR-C02", "honorarios_mes_cop"] = 150000
        dec = {r["nombre"]: r["honorarios_cop"] for r in payroll.liquidate(wb, "2026-12")["filas"]}
        jan = {r["nombre"]: r["honorarios_cop"] for r in payroll.liquidate(wb, "2027-01")["filas"]}
        self.assertEqual(dec, {"Alejandro": 170_000, "Salome": 170_000})
        self.assertEqual(jan, {"Alejandro": 150_000, "Salome": 130_000})

    def test_overtime_is_paid_at_parametrized_rate_only_when_authorized(self):
        wb = team_workbook()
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
        wb = team_workbook()
        wb["0_Parametros"] = wb["0_Parametros"].iloc[0:0]
        with self.assertRaisesRegex(payroll.PayrollError, "Faltan parámetros"):
            payroll.liquidate(wb, "2026-12")

    def test_contractor_removed_before_the_period_is_not_paid(self):
        wb = team_workbook()
        wb["1_Usuarios"].loc[wb["1_Usuarios"]["user_id"] == "USR-C02", ["activo", "fecha_baja"]] = [False, "2026-11-30"]
        names = [r["nombre"] for r in payroll.liquidate(wb, "2026-12")["filas"]]
        self.assertNotIn("Alejandro", names)
        self.assertEqual(names, ["Salome"])

    def test_month_closes_and_goal_progress(self):
        wb = team_workbook()
        add_sale(wb, "V1", SELLERS["salome"], 1)
        add_sale(wb, "V2", SELLERS["salome"], 2)
        self.assertEqual(payroll.month_closes(wb, "2026-12"), 2)
        wb["9_Metas"] = frame("9_Metas", [
            {"meta_id": "M1", "user_id": "USR-C05", "periodo": "2026-12", "indicador": "Cierres", "objetivo": 1},
            {"meta_id": "M2", "user_id": "USR-C05", "periodo": "2026-12", "indicador": "Contactos", "objetivo": 15, "logrado": 9}])
        rows = {r["Indicador"]: r for r in payroll.goal_progress(wb, "2026-12", "USR-C05")}
        self.assertEqual((rows["Cierres"]["Logrado"], rows["Cierres"]["Avance %"]), (2.0, 200))
        self.assertEqual((rows["Contactos"]["Logrado"], rows["Contactos"]["Avance %"]), (9.0, 60))
        self.assertIsInstance(pd.DataFrame(rows.values()), pd.DataFrame)


if __name__ == "__main__":
    unittest.main()


def test_reserve_is_not_spent_on_fees_joseph_already_paid():
    from sava_app import monthly
    params = frame("0_Parametros", [{"clave": "reserva.saldo_cop", "valor": "100000", "descripcion": ""}])
    covered = {"reserva_cop": 0, "falta_cop": 305000, "por_recuperar_cop": 305000}
    value = lambda p: str(p[p["clave"] == "reserva.saldo_cop"].iloc[0]["valor"])  # noqa: E731
    assert value(monthly._update_reserve(params, covered, "2026-12")) == "100000"
    uncovered = {"reserva_cop": 0, "falta_cop": 60000}
    assert value(monthly._update_reserve(params, uncovered, "2027-01")) == "40000"
