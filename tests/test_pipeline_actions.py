"""Flujo comercial de punta a punta, cotización automática y acciones reutilizables."""
import unittest
from datetime import date, datetime

from sava_app import actions, payroll, pipeline, rules
from sava_app.auth import AccessError
from sava_app.data import DataError
from sava_app.schema import serialize_workbook, text, validate_workbook
from support import FakeGitHub, make_store
from test_payroll import base_workbook

CEO = {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""}
VALERIA = {"id": "USR-C06", "nombre": "Valeria", "email": "valeria@example.test", "rol": "Empleado", "area": "Ventas"}
SALOME = {"id": "USR-C05", "nombre": "Salome", "email": "salome@example.test", "rol": "Empleado", "area": "Marketing"}
PARAMS = {k: v for k, (v, _) in rules.PARAMETER_DEFAULTS.items()}
DAY = date(2026, 12, 10)


def prospect(venta_id="VTA-NEW", product="SAVA Stock (Suscripción)", setup=False, care=False, seller="USR-C06", **extra):
    data = {"venta_id": venta_id, "empresa_nombre": "Ferretería Nueva", "contacto_nombre": "Decisor", "ciudad": "Buga",
            "segmento": "Pyme (<=10 empleados)", "calificacion": [True, True, True, False], "producto": product,
            "incluye_setup": setup, "incluye_care": care, "consentimiento": True, "vendedor_id": seller, "cuotas": 2}
    data.update(extra)
    return data


class QuoteTests(unittest.TestCase):
    def test_subscription_with_setup_matches_the_official_combination(self):
        q = rules.quote(PARAMS, "SAVA Stock (Suscripción)", True, False, installments=2)
        self.assertEqual((q["pago_unico_cop"], q["mensualidad_cop"], q["care_obligatorio"], q["horas_setup"]), (1_350_000, 90_000, True, 12.0))
        self.assertEqual([c["monto"] for c in q["cuotas"]], [675_000, 675_000])

    def test_subscription_entry_in_two_installments_of_475k_and_license_in_three_exact(self):
        q = rules.quote(PARAMS, "SAVA Stock (Suscripción)", False, False, installments=2)
        self.assertEqual([c["monto"] for c in q["cuotas"]], [475_000, 475_000])
        lic = rules.quote(PARAMS, "SAVA Stock (Licencia)", False, False, installments=3)
        self.assertEqual(sum(c["monto"] for c in lic["cuotas"]), 4_000_000)
        self.assertEqual(sorted(c["monto"] for c in lic["cuotas"]), [1_333_333, 1_333_333, 1_333_334])
        self.assertFalse(lic["incluye_care"])  # con licencia Care es opcional
        self.assertEqual(rules.quote(PARAMS, "SAVA Basic", False, False, installments=5)["cuotas"].__len__(), 1)  # Basic: sin cuotas

    def test_business_validations(self):
        base = {"producto": "SAVA Basic", "incluye_care": False, "autorizacion_datos_1581": True, "valor_unico_cop": 350000}
        self.assertTrue(any(l == "error" and "Care" in m for l, m in rules.sale_issues(base, PARAMS)))
        ok = base | {"incluye_care": True}
        self.assertEqual([i for i in rules.sale_issues(ok, PARAMS) if i[0] == "error"], [])
        self.assertTrue(any("Ley 1581" in m for _, m in rules.sale_issues(ok | {"autorizacion_datos_1581": False}, PARAMS)))
        discount = ok | {"valor_unico_cop": 300000}
        self.assertEqual([l for l, m in rules.sale_issues(discount, PARAMS, is_leader=False) if "descuentos" in m], ["error"])
        self.assertEqual([l for l, m in rules.sale_issues(discount, PARAMS, is_leader=True) if "descuentos" in m], ["warning"])
        self.assertTrue(any("vendedor" in m for _, m in rules.sale_issues(ok | {"etapa_embudo": "5. Cierre", "vendedor_id": ""}, PARAMS)))
        self.assertTrue(any(l == "warning" for l, _ in rules.sale_issues(ok | {"cumple_filtro_3de4": False}, PARAMS)))


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialize_workbook(base_workbook()))
        self.store = make_store(self.fake)

    def sale(self, venta_id="VTA-NEW"):
        sales = self.fake.workbook()["2_Clientes_Ventas"]
        return sales[sales["venta_id"] == venta_id].iloc[0]

    def test_seller_registers_prospect_with_automatic_prices_and_diagnosis_in_one_commit(self):
        puts = self.fake.puts
        sale_id, messages = pipeline.submit_prospect(self.store, VALERIA, prospect(setup=True), today=DAY, diagnose=True)
        self.assertEqual(self.fake.puts, puts + 1)  # una sola operación
        row = self.sale(sale_id)
        self.assertEqual((float(row["valor_unico_cop"]), float(row["valor_mensual_cop"]), bool(row["incluye_care"])), (1_350_000.0, 90000.0, True))
        self.assertEqual((text(row["vendedor_id"]), text(row["etapa_embudo"]), bool(row["cumple_filtro_3de4"])), ("USR-C06", "3. Diagnóstico 30m", True))
        self.assertEqual(text(row["forma_pago"]), "2 cuotas de $675.000")
        events = self.fake.workbook()["6_Calendario_Eventos"]
        self.assertEqual([text(v) for v in events["evento_id"]], ["EVT-VTA-NEW-DIAG"])
        self.assertEqual(text(events.iloc[0]["responsable_id"]), "USR-C06")
        self.assertEqual(len(messages), 2)
        validate_workbook(self.fake.workbook())

    def test_prospect_creation_is_idempotent_and_guards_authorization_and_rules(self):
        pipeline.submit_prospect(self.store, VALERIA, prospect(), today=DAY)
        pipeline.submit_prospect(self.store, VALERIA, prospect(), today=DAY)  # mismo ID: reintento
        self.assertEqual(len(self.fake.workbook()["2_Clientes_Ventas"]), 1)
        with self.assertRaises(AccessError):
            pipeline.submit_prospect(self.store, VALERIA, prospect("VTA-2", seller="USR-C05"), today=DAY)  # no a nombre de otra persona
        with self.assertRaisesRegex(DataError, "Ley 1581"):
            pipeline.submit_prospect(self.store, VALERIA, prospect("VTA-3", consentimiento=False), today=DAY)
        # un empleado no puede rebajar el precio: el sistema aplica la lista oficial
        pipeline.submit_prospect(self.store, VALERIA, prospect("VTA-4", valor_unico_cop=1000), today=DAY)
        self.assertEqual(float(self.sale("VTA-4")["valor_unico_cop"]), 950000.0)

    def test_end_to_end_prospect_to_commission(self):
        pipeline.submit_prospect(self.store, VALERIA, prospect(setup=True), today=DAY)
        self.assertEqual(pipeline.available_actions(self.sale(), False), ["diagnostico", "perdida"])
        pipeline.advance_sale(self.store, VALERIA, "VTA-NEW", "diagnostico", today=DAY)
        pipeline.advance_sale(self.store, VALERIA, "VTA-NEW", "propuesta", today=DAY)
        self.assertEqual(text(self.sale()["etapa_embudo"]), "4. Demo 48h y Propuesta")
        self.assertEqual(pipeline.available_actions(self.sale(), False), ["perdida"])  # cerrar solo la dirección
        with self.assertRaises(AccessError):
            pipeline.advance_sale(self.store, VALERIA, "VTA-NEW", "cerrar", today=DAY)

        puts = self.fake.puts
        effects = pipeline.advance_sale(self.store, CEO, "VTA-NEW", "cerrar", today=DAY, options={"installer_id": "USR-C02"})
        self.assertEqual(self.fake.puts, puts + 1)  # cierre + tareas + bitácora en un commit
        wb = self.fake.workbook()
        sale = self.sale()
        self.assertEqual((text(sale["etapa_embudo"]), text(sale["fecha_cierre"]), int(sale["orden_cierre_mes"])), ("5. Cierre", "2026-12-10", 1))
        tasks = {text(t["tarea_id"]): t for _, t in wb["3_Tareas"].iterrows()}
        setup, care7 = tasks["TSK-VTA-NEW-SETUP"], tasks["TSK-VTA-NEW-CARE7"]
        self.assertEqual((text(setup["asignado_a_id"]), float(setup["horas_estimadas"]), bool(setup["es_hora_extra"])), ("USR-C02", 12.0, True))
        self.assertEqual((text(care7["asignado_a_id"]), text(care7["fecha_limite"])), ("USR-C06", "2026-12-17"))
        self.assertTrue(any("venta n.º 1 del mes" in e for e in effects))

        again = pipeline.advance_sale(self.store, CEO, "VTA-NEW", "cerrar", today=DAY)  # doble clic: nada se duplica
        self.assertIn("ya estaba", again[0])
        self.assertEqual(len(self.fake.workbook()["3_Tareas"]), 3)  # demo + instalación + seguimiento: sin duplicados

        pipeline.advance_sale(self.store, CEO, "VTA-NEW", "instalar", today=DAY, options={"when": datetime(2026, 12, 14, 9, 0)})
        wb = self.fake.workbook()
        self.assertEqual(text(wb["3_Tareas"][wb["3_Tareas"]["tarea_id"] == "TSK-VTA-NEW-SETUP"].iloc[0]["estado"]), "En progreso")
        self.assertIn("EVT-VTA-NEW-SETUP", [text(v) for v in wb["6_Calendario_Eventos"]["evento_id"]])

        actions.register_payment(self.store, CEO, {"id": "PAG-1", "venta_id": "VTA-NEW", "concepto": "Entrada suscripción",
                                                   "monto": 950000, "fecha": date(2026, 12, 12)})
        actions.register_payment(self.store, CEO, {"id": "PAG-2", "venta_id": "VTA-NEW", "concepto": "SAVA Setup",
                                                   "monto": 400000, "fecha": date(2026, 12, 12)})
        result = payroll.liquidate(self.fake.workbook(), "2026-12")
        rows = {r["user_id"]: r for r in result["filas"]}
        self.assertEqual(rows["USR-C06"]["comision_cop"], 135_000)  # 10 % de $1.350.000: venta n.º 1 del mes
        self.assertEqual(result["resumen"]["bono_equipo_cop"], 405_000)  # 5 % de $1.350.000 para cada uno de los 6
        self.assertEqual(float(self.sale()["monto_recaudado_cop"]), 1_350_000.0)

    def test_cannot_close_without_seller_and_unknown_actions_are_rejected(self):
        wb = base_workbook()
        pipeline_row = pipeline.build_prospect_row(PARAMS, prospect("VTA-X", seller=""), DAY)
        pipeline_row["etapa_embudo"] = "4. Demo 48h y Propuesta"
        pipeline_row["vendedor_id"] = ""
        from sava_app.data import append_unique
        wb["2_Clientes_Ventas"] = append_unique(wb["2_Clientes_Ventas"], "venta_id", pipeline_row)
        fake = FakeGitHub(serialize_workbook(wb))
        with self.assertRaisesRegex(DataError, "vendedor"):
            pipeline.advance_sale(make_store(fake), CEO, "VTA-X", "cerrar", today=DAY)
        with self.assertRaises(DataError):
            pipeline.advance_sale(make_store(fake), CEO, "VTA-X", "inventada", today=DAY)

    def test_lost_sale_and_demo_task(self):
        pipeline.submit_prospect(self.store, VALERIA, prospect(), today=DAY)
        pipeline.advance_sale(self.store, VALERIA, "VTA-NEW", "diagnostico", today=DAY)
        pipeline.advance_sale(self.store, VALERIA, "VTA-NEW", "propuesta", today=DAY, options={"assignee_id": "USR-C01"})
        demo = self.fake.workbook()["3_Tareas"].iloc[0]
        self.assertEqual((text(demo["tarea_id"]), text(demo["asignado_a_id"]), text(demo["fecha_limite"])), ("TSK-VTA-NEW-DEMO", "USR-C01", "2026-12-12"))
        pipeline.advance_sale(self.store, VALERIA, "VTA-NEW", "perdida", today=DAY)
        self.assertEqual(text(self.sale()["etapa_embudo"]), "Perdido")
        self.assertEqual(pipeline.available_actions(self.sale(), True), [])


class ActionsTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialize_workbook(base_workbook()))
        self.store = make_store(self.fake)

    def test_task_and_event_with_smart_defaults_and_idempotency(self):
        fields = {"id": "TSK-A", "titulo": "Visitar ferretería", "asignado_a_id": "USR-C06", "prioridad": "Alta", "fecha_limite": date(2026, 12, 15)}
        actions.create_task(self.store, VALERIA, fields)
        actions.create_task(self.store, VALERIA, fields)
        self.assertEqual(len(self.fake.workbook()["3_Tareas"]), 1)
        with self.assertRaises(AccessError):
            actions.create_task(self.store, VALERIA, fields | {"id": "TSK-B", "asignado_a_id": "USR-C05"})
        with self.assertRaisesRegex(DataError, "título"):
            actions.create_task(self.store, VALERIA, fields | {"id": "TSK-C", "titulo": " "})
        row = actions.create_event(self.store, VALERIA, {"id": "EVT-A", "tipo": "Diagnóstico Cliente (30m)", "titulo": "Diag", "responsable_id": "USR-C06",
                                                          "inicio": datetime(2026, 12, 15, 10, 0)})
        self.assertEqual(row["fecha_fin_iso"], "2026-12-15T10:30")  # duración sugerida por tipo
        with self.assertRaisesRegex(DataError, "posterior"):
            actions.create_event(self.store, VALERIA, {"id": "EVT-B", "tipo": "Privada Interna", "titulo": "x", "responsable_id": "USR-C06",
                                                       "inicio": datetime(2026, 12, 15, 10), "fin": datetime(2026, 12, 15, 9)})

    def test_payment_suggestion_registration_and_permissions(self):
        pipeline.submit_prospect(self.store, VALERIA, prospect(), today=DAY)
        wb = self.fake.workbook()
        sale = wb["2_Clientes_Ventas"].iloc[0]
        suggestion = actions.suggest_payment(sale, wb["8_Pagos"], installments=2)
        self.assertEqual((suggestion["concepto"], suggestion["pendiente"], suggestion["monto"]), ("Entrada suscripción", 950000.0, 475000))
        with self.assertRaises(AccessError):
            actions.register_payment(self.store, VALERIA, {"id": "P1", "venta_id": "VTA-NEW", "concepto": "Licencia", "monto": 1, "fecha": DAY})
        fields = {"id": "P1", "venta_id": "VTA-NEW", "concepto": "Entrada suscripción", "monto": 475000, "fecha": DAY}
        actions.register_payment(self.store, CEO, fields)
        actions.register_payment(self.store, CEO, fields)  # reintento: no suma dos veces
        wb = self.fake.workbook()
        self.assertEqual(float(wb["2_Clientes_Ventas"].iloc[0]["monto_recaudado_cop"]), 475000.0)
        after = actions.suggest_payment(wb["2_Clientes_Ventas"].iloc[0], wb["8_Pagos"], installments=1)
        self.assertEqual(after["pendiente"], 475000.0)
        with self.assertRaisesRegex(DataError, "mayor que 0"):
            actions.register_payment(self.store, CEO, fields | {"id": "P2", "monto": 0})

    def test_add_person_requires_leader_and_unique_email(self):
        fields = {"id": "USR-N1", "nombre": "Nueva Persona", "correo": "Nueva@Example.test", "rol": "Empleado", "area": "Ventas", "honorarios": 130000}
        with self.assertRaises(AccessError):
            actions.add_person(self.store, VALERIA, fields)
        actions.add_person(self.store, CEO, fields)
        with self.assertRaisesRegex(DataError, "ya está registrado"):
            actions.add_person(self.store, CEO, fields | {"id": "USR-N2"})
        self.assertIn("nueva@example.test", [text(v) for v in self.fake.workbook()["1_Usuarios"]["correo"]])


if __name__ == "__main__":
    unittest.main()
