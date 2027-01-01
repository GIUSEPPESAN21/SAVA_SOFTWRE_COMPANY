"""Perfil maestro: cierre mensual, cadena de hashes, datos cifrados, baja/eliminación, Google Calendar, CLI."""
import io
import unittest
from unittest.mock import patch
from datetime import date

import pandas as pd
from docx import Document

from sava_app import auth, cli, crypto, insights, monthly, personal, proposals, rules
from sava_app.auth import AccessError
from sava_app.data import DataError, append_unique, verify_log_chain, write_audit
from sava_app.github_store import StoreError
from sava_app.google_workspace import SCOPES, GoogleWorkspace
from sava_app.schema import SHEET_SCHEMAS, load_workbook_bytes, purge_erased_accounts, serialize_workbook, text, validate_workbook
from support import FakeGitHub, frame, make_store
from test_payroll import add_payment, add_sale, base_workbook, SELLERS

LEADER_USER = {"id": "USR-CEO", "nombre": "CEO", "email": "ceo@example.test", "rol": "Lider", "area": ""}


def december_store(extra_old=True):
    wb = base_workbook()
    add_sale(wb, "V1", SELLERS["valeria"], 1)
    add_sale(wb, "V2", SELLERS["salome"], 2)
    add_sale(wb, "V3", SELLERS["mateo"], 3)
    add_sale(wb, "V4", SELLERS["alejandro"], 4)
    add_payment(wb, "P1", "V1", 950000, "Entrada suscripción")
    add_payment(wb, "P2", "V2", 950000, "Entrada suscripción")
    add_payment(wb, "P3", "V3", 4000000, "Licencia")
    add_payment(wb, "P4", "V4", 950000, "Entrada suscripción")
    wb["3_Tareas"] = frame("3_Tareas", [
        {"tarea_id": "T-DONE", "titulo": "Hecha", "estado": "Completada", "prioridad": "Alta", "asignado_a_id": "USR-C02",
         "creado_por_id": "USR-CEO", "fecha_completada": "2026-12-10", "fecha_asignacion": "2026-12-01"},
        {"tarea_id": "T-OPEN", "titulo": "Abierta", "estado": "En progreso", "prioridad": "Media", "asignado_a_id": "USR-C02",
         "creado_por_id": "USR-CEO", "fecha_asignacion": "2026-12-05"},
        {"tarea_id": "T-JAN", "titulo": "Enero", "estado": "Completada", "prioridad": "Baja", "asignado_a_id": "USR-C03",
         "creado_por_id": "USR-CEO", "fecha_completada": "2027-01-04", "fecha_asignacion": "2027-01-02"}])
    wb["6_Calendario_Eventos"] = frame("6_Calendario_Eventos", [
        {"evento_id": "E-DEC", "tipo_evento": "Sesión Quincenal Equipo", "titulo": "Sesión dic", "responsable_id": "USR-CEO",
         "fecha_inicio_iso": "2026-12-12T09:00", "fecha_fin_iso": "2026-12-12T10:00", "estado": "Realizada"},
        {"evento_id": "E-FUT", "tipo_evento": "Sesión Quincenal Equipo", "titulo": "Sesión ene", "responsable_id": "USR-CEO",
         "fecha_inicio_iso": "2027-01-12T09:00", "fecha_fin_iso": "2027-01-12T10:00", "estado": "Programada"}])
    wb["9_Metas"] = frame("9_Metas", [
        {"meta_id": "M-DEC", "user_id": "USR-C06", "periodo": "2026-12", "indicador": "Contactos", "objetivo": 15}])
    wb["2_Clientes_Ventas"] = append_unique(wb["2_Clientes_Ventas"], "venta_id", {
        "venta_id": "V-LOST", "empresa_nombre": "Perdido SA", "etapa_embudo": "Perdido", "fecha_creacion": "2026-11-02",
        "autorizacion_datos_1581": True})
    validate_workbook(wb)
    fake = FakeGitHub(serialize_workbook(wb))
    return fake, make_store(fake)


class MonthlyCloseTests(unittest.TestCase):
    def test_close_archives_detail_keeps_essentials_and_records_summary(self):
        fake, store = december_store()
        result = monthly.close_month(store, LEADER_USER, "2026-12", today=date(2027, 1, 2))
        active = fake.workbook()
        archive = load_workbook_bytes(fake.files["archivo/2026-12.xlsx"])
        # lo esencial se conserva
        self.assertEqual(len(active["1_Usuarios"]), 7)
        self.assertEqual(sorted(text(v) for v in active["3_Tareas"]["tarea_id"]), ["T-JAN", "T-OPEN"])
        self.assertEqual([text(v) for v in active["6_Calendario_Eventos"]["evento_id"]], ["E-FUT"])
        self.assertEqual(len(active["8_Pagos"]), 0)
        self.assertEqual(len(active["9_Metas"]), 0)
        self.assertNotIn("V-LOST", [text(v) for v in active["2_Clientes_Ventas"]["venta_id"]])
        self.assertEqual(len(active["2_Clientes_Ventas"]), 4)  # los clientes (ventas cerradas) NO se archivan
        # el detalle va al archivo con el mismo contrato
        self.assertEqual([text(v) for v in archive["3_Tareas"]["tarea_id"]], ["T-DONE"])
        self.assertEqual(len(archive["8_Pagos"]), 4)
        self.assertEqual(list(archive), list(SHEET_SCHEMAS))
        # resumen compacto + liquidaciones
        close = active["11_Cierres_Mensuales"].iloc[0]
        # 6 contratistas de prueba: 10 % de $6.850.000 de comisión y reserva de un mes de honorarios (6 × $170.000)
        self.assertEqual((text(close["periodo"]), int(close["comisiones_cop"]), int(close["reserva_cop"])), ("2026-12", 685000, 1020000))
        self.assertEqual(len(active["12_Liquidaciones"]), 6)
        self.assertEqual(int(active["12_Liquidaciones"]["total_cop"].astype(float).sum()), 3_760_000)
        # la reserva apartada queda registrada para el mes siguiente
        self.assertEqual(rules.read_parameters(active["0_Parametros"])["reserva.saldo_cop"], "1020000")
        self.assertEqual(result["filas_archivadas"]["8_Pagos"], 4)
        validate_workbook(active)
        self.assertTrue(verify_log_chain(active)[0])

    def test_hash_chain_continues_across_the_close_via_anchor(self):
        fake, store = december_store()
        with patch("sava_app.data.cot_now", return_value="2026-12-20T10:00:00-05:00"):  # la bitácora es del mes que se cierra
            for index in range(3):
                write_audit(store, LEADER_USER, "x", f"accion {index}", "e", "d")
        monthly.close_month(store, LEADER_USER, "2026-12", today=date(2027, 1, 2))
        write_audit(store, LEADER_USER, "x", "después del cierre", "e", "d")
        workbook = fake.workbook()
        ok, verified, message = verify_log_chain(workbook)
        self.assertTrue(ok, message)
        self.assertGreaterEqual(verified, 1)
        anchor = text(workbook["11_Cierres_Mensuales"].iloc[0]["hash_log_final"])
        self.assertTrue(anchor)

    def test_chain_stays_valid_when_the_closed_month_has_no_log_rows_to_archive(self):
        """Regresión: cerrar un mes SIN filas de bitácora archivables no debe mover el ancla a la última fila."""
        fake, store = december_store()
        for index in range(3):
            write_audit(store, LEADER_USER, "x", f"accion {index}", "e", "d")
        monthly.close_month(store, LEADER_USER, "2026-10", today=date(2027, 1, 2))  # la bitácora es de noviembre en adelante
        close = fake.workbook()["11_Cierres_Mensuales"].iloc[0]
        self.assertEqual(text(close["hash_log_final"]), "")
        ok, verified, message = verify_log_chain(fake.workbook())
        self.assertTrue(ok, message)
        self.assertGreaterEqual(verified, 3)
        write_audit(store, LEADER_USER, "x", "despues", "e", "d")
        self.assertTrue(verify_log_chain(fake.workbook())[0])

    def test_cannot_close_current_month_twice_or_without_parameters(self):
        _, store = december_store()
        with self.assertRaisesRegex(DataError, "ya terminado"):
            monthly.close_month(store, LEADER_USER, "2026-12", today=date(2026, 12, 20))
        monthly.close_month(store, LEADER_USER, "2026-12", today=date(2027, 1, 2))
        with self.assertRaisesRegex(DataError, "ya está cerrado"):
            monthly.close_month(store, LEADER_USER, "2026-12", today=date(2027, 1, 3))
        wb = base_workbook()
        wb["0_Parametros"] = wb["0_Parametros"].iloc[0:0]
        fake = FakeGitHub(serialize_workbook(wb))
        with self.assertRaisesRegex(DataError, "Faltan parámetros"):
            monthly.close_month(make_store(fake), LEADER_USER, "2026-12", today=date(2027, 1, 2))
        self.assertNotIn("archivo/2026-12.xlsx", fake.files)

    def test_close_aborts_without_deleting_if_data_changes_meanwhile(self):
        fake, store = december_store()

        def someone_adds_a_payment(f):
            wb = f.workbook()
            wb["8_Pagos"] = append_unique(wb["8_Pagos"], "pago_id", {
                "pago_id": "P-LATE", "venta_id": "V1", "fecha_pago": "2026-12-31", "monto_cop": 85000,
                "concepto": "SAVA Care", "registrado_por_id": "USR-CEO"})
            f.files["data/sava_company.xlsx"] = serialize_workbook(wb)

        fake.on_put.append(someone_adds_a_payment)  # ocurre al intentar el PUT del cierre
        with self.assertRaisesRegex(DataError, "cambiaron"):
            monthly.close_month(store, LEADER_USER, "2026-12", today=date(2027, 1, 2))
        active = fake.workbook()
        self.assertEqual(len(active["8_Pagos"]), 5)  # nada se borró
        self.assertEqual(len(active["11_Cierres_Mensuales"]), 0)

    def test_only_leaders_can_close_and_system_actor_can(self):
        _, store = december_store()
        employee = {"id": "USR-C02", "nombre": "Alejandro", "email": "alejandro@example.test", "rol": "Empleado", "area": ""}
        with self.assertRaises(AccessError):
            monthly.close_month(store, employee, "2026-12", today=date(2027, 1, 2))
        monthly.close_month(store, cli.SYSTEM_ACTOR, "2026-12", today=date(2027, 1, 2))
        self.assertTrue(any(text(v) == "SISTEMA" for v in store.load()["7_Log_Trazabilidad"]["usuario_id"]))

    def test_mark_paid_and_dry_run_preview(self):
        fake, store = december_store()
        preview = monthly.preview(store.load(), "2026-12")
        self.assertEqual(preview["filas_a_archivar"]["8_Pagos"], 4)
        self.assertFalse(preview["ya_cerrado"])
        self.assertEqual(fake.puts, 0)
        monthly.close_month(store, LEADER_USER, "2026-12", today=date(2027, 1, 2))
        monthly.mark_paid(store, LEADER_USER, "2026-12")
        liq = fake.workbook()["12_Liquidaciones"]
        self.assertEqual({text(v) for v in liq["estado"]}, {"Pagada"})
        with self.assertRaisesRegex(DataError, "No hay liquidaciones"):
            monthly.mark_paid(store, LEADER_USER, "2026-12")

    def test_previous_period_handles_january(self):
        self.assertEqual(monthly.previous_period(date(2027, 1, 1)), "2026-12")
        self.assertEqual(monthly.previous_period(date(2026, 12, 31)), "2026-11")


class AuditChainTests(unittest.TestCase):
    def test_tampering_with_any_logged_row_is_detected(self):
        fake, store = december_store()
        for index in range(4):
            write_audit(store, LEADER_USER, "mod", f"acción {index}", "ent", "detalle")
        workbook = fake.workbook()
        self.assertTrue(verify_log_chain(workbook)[0])
        edited = fake.workbook()
        edited["7_Log_Trazabilidad"].loc[1, "detalle_cambio"] = "ALTERADO"
        ok, _, message = verify_log_chain(edited)
        self.assertFalse(ok)
        self.assertIn("no coincide", message)
        deleted = fake.workbook()
        deleted["7_Log_Trazabilidad"] = deleted["7_Log_Trazabilidad"].drop(index=1).reset_index(drop=True)
        self.assertFalse(verify_log_chain(deleted)[0])
        blanked = fake.workbook()
        blanked["7_Log_Trazabilidad"].loc[2, "integridad_hash"] = ""
        self.assertFalse(verify_log_chain(blanked)[0])


class ConfidentialDataTests(unittest.TestCase):
    def setUp(self):
        self.key = crypto.generate_key()
        self.fake, self.store = december_store()

    def test_encrypt_decrypt_round_trip_and_unknown_fields_are_dropped(self):
        token = crypto.encrypt_fields(self.key, {"cedula": "123456789", "celular": "3000000000", "inventado": "x"})
        self.assertNotIn("123456789", token)
        data = crypto.decrypt_fields(self.key, token)
        self.assertEqual((data["cedula"], data["celular"], data["direccion"]), ("123456789", "3000000000", ""))
        self.assertNotIn("inventado", data)

    def test_wrong_key_missing_key_and_corruption_fail_without_leaking(self):
        token = crypto.encrypt_fields(self.key, {"cedula": "1"})
        with self.assertRaisesRegex(crypto.CryptoError, "clave incorrecta"):
            crypto.decrypt_fields(crypto.generate_key(), token)
        with self.assertRaisesRegex(crypto.CryptoError, "desactivados"):
            crypto.encrypt_fields("", {"cedula": "1"})
        with self.assertRaises(crypto.CryptoError):
            crypto.decrypt_fields(self.key, "basura")
        self.assertFalse(crypto.valid_key("no-es-clave"))

    def _screen(self, body, user_id, key):
        """Dibuja una sola pantalla de datos confidenciales con la base de prueba."""
        from types import SimpleNamespace

        from streamlit.testing.v1 import AppTest
        me = {"id": "USR-C02", "nombre": "Alejandro", "email": "alejandro@example.test", "rol": "Empleado", "area": ""}
        ctx = SimpleNamespace(user=LEADER_USER if user_id == "USR-CEO" else me,
                              config=SimpleNamespace(data_key=key, previous_keys=()), store=self.store, data=self.store.load())
        ctx.invalidate = lambda: setattr(ctx, "data", self.store.load())
        app = AppTest.from_function(body, default_timeout=30)
        app.session_state["ctx_prueba"] = ctx
        return app.run()

    def _stored(self, user_id, key):
        sheet = self.fake.workbook()["10_Personal_Confidencial"]
        return crypto.decrypt_fields(key, text(sheet[sheet["user_id"] == user_id].iloc[0]["datos_cifrados"]))

    def _rewrite(self, app, prefix, new, old):
        self.assertFalse(app.exception)
        self.assertTrue(any("otra clave" in w.value for w in app.warning))
        save = next(b for b in app.button if b.label == "Guardar (cifrado)")
        app.text_input(key=f"{prefix}-cedula").set_value("222")
        save.click().run()  # sin la casilla no se reemplaza nada
        self.assertTrue(any("casilla" in e.value for e in app.error))
        self.assertEqual(self._stored("USR-C02", old)["cedula"], "111")
        app.checkbox(key=f"{prefix}-reemplazar").check()
        next(b for b in app.button if b.label == "Guardar (cifrado)").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self._stored("USR-C02", new)["cedula"], "222")

    def test_leader_can_rewrite_a_record_saved_with_a_lost_key(self):
        old, new = crypto.generate_key(), crypto.generate_key()
        personal.save_personal(self.store, LEADER_USER, old, "USR-C02", {"cedula": "111"})

        def body():
            import streamlit as st
            from sava_app.views_master import _confidential
            _confidential(st.session_state["ctx_prueba"], "USR-C02", "Alejandro")

        app = self._screen(body, "USR-CEO", new)
        app.button(key="conf-open-USR-C02").click().run()
        self._rewrite(app, "conf-USR-C02", new, old)

    def test_leader_creates_a_valid_key_on_screen_and_nothing_is_stored(self):
        def body():
            import streamlit as st
            from sava_app.views_master import _confidential
            _confidential(st.session_state["ctx_prueba"], "USR-C02", "Alejandro")

        before = self.fake.files["data/sava_company.xlsx"]
        app = self._screen(body, "USR-CEO", "")
        self.assertFalse(app.code)
        app.button(key="conf-newkey-USR-C02").click().run()
        self.assertFalse(app.exception)
        key = app.code[0].value.split('"')[1]
        self.assertTrue(crypto.valid_key(key))
        self.assertTrue(app.code[0].value.startswith("[security]\n"))
        self.assertEqual(self.fake.files["data/sava_company.xlsx"], before)

    def test_employee_can_rewrite_own_record_saved_with_a_lost_key(self):
        old, new = crypto.generate_key(), crypto.generate_key()
        personal.save_personal(self.store, LEADER_USER, old, "USR-C02", {"cedula": "111"})

        def body():
            import streamlit as st
            from sava_app.views import my_data_view
            my_data_view(st.session_state["ctx_prueba"])

        self._rewrite(self._screen(body, "USR-C02", new), "my", new, old)

    def test_key_rotation_reads_old_tokens_and_rotates(self):
        old, new = crypto.generate_key(), crypto.generate_key()
        token = crypto.encrypt_fields(old, {"cedula": "9"})
        self.assertEqual(crypto.decrypt_fields(new, token, previous=(old,))["cedula"], "9")
        rotated = crypto.rotate(new, (old,), token)
        self.assertEqual(crypto.decrypt_fields(new, rotated)["cedula"], "9")

    def test_stored_sheet_never_contains_plaintext(self):
        personal.save_personal(self.store, LEADER_USER, self.key, "USR-C02", {"cedula": "1010101010", "numero_pago": "NEQUI-3001112233"})
        raw = self.fake.files["data/sava_company.xlsx"]
        self.assertNotIn(b"1010101010", raw)
        self.assertNotIn(b"NEQUI-3001112233", raw)
        stored = text(self.fake.workbook()["10_Personal_Confidencial"].iloc[0]["datos_cifrados"])
        self.assertEqual(crypto.decrypt_fields(self.key, stored)["cedula"], "1010101010")

    def test_employee_can_only_write_and_read_own_data_and_leader_reads_all(self):
        me = {"id": "USR-C02", "nombre": "Alejandro", "email": "alejandro@example.test", "rol": "Empleado", "area": ""}
        personal.save_personal(self.store, me, self.key, "USR-C02", {"cedula": "42"})
        with self.assertRaises(AccessError):
            personal.save_personal(self.store, me, self.key, "USR-C03", {"cedula": "99"})
        workbook = self.store.load()
        self.assertEqual(personal.read_personal(workbook, self.key, (), "USR-C02", me)["cedula"], "42")
        with self.assertRaises(AccessError):
            personal.read_personal(workbook, self.key, (), "USR-C03", me)
        self.assertEqual(personal.read_personal(workbook, self.key, (), "USR-C02", LEADER_USER)["cedula"], "42")

    def test_employee_scope_has_only_own_encrypted_row(self):
        personal.save_personal(self.store, LEADER_USER, self.key, "USR-C02", {"cedula": "1"})
        personal.save_personal(self.store, LEADER_USER, self.key, "USR-C03", {"cedula": "2"})
        me = {"id": "USR-C02", "nombre": "Alejandro", "email": "alejandro@example.test", "rol": "Empleado", "area": ""}
        scoped = auth.scope_workbook(self.store.load(), me)
        self.assertEqual([text(v) for v in scoped["10_Personal_Confidencial"]["user_id"]], ["USR-C02"])

    def test_viewing_someone_elses_data_is_audited_but_own_is_not(self):
        personal.log_personal_view(self.store, LEADER_USER, "USR-C02")
        personal.log_personal_view(self.store, LEADER_USER, "USR-CEO")
        actions = [text(v) for v in self.fake.workbook()["7_Log_Trazabilidad"]["accion"]]
        self.assertEqual(actions.count("ver datos confidenciales"), 1)


class OffboardingTests(unittest.TestCase):
    def setUp(self):
        self.key = crypto.generate_key()
        self.fake, self.store = december_store()
        personal.save_personal(self.store, LEADER_USER, self.key, "USR-C02", {"cedula": "123"})

    def test_deactivate_reassigns_open_tasks_and_blocks_access(self):
        with self.assertRaisesRegex(DataError, "persona activa"):
            personal.deactivate_user(self.store, LEADER_USER, "USR-C02", "")
        personal.deactivate_user(self.store, LEADER_USER, "USR-C02", "USR-C03")
        wb = self.fake.workbook()
        user = wb["1_Usuarios"][wb["1_Usuarios"]["user_id"] == "USR-C02"].iloc[0]
        self.assertEqual((bool(user["activo"]), bool(text(user["fecha_baja"]))), (False, True))
        open_task = wb["3_Tareas"][wb["3_Tareas"]["tarea_id"] == "T-OPEN"].iloc[0]
        self.assertEqual(text(open_task["asignado_a_id"]), "USR-C03")
        self.assertEqual(auth.resolve_user(wb["1_Usuarios"], "alejandro@example.test"), (None, False))
        personal.reactivate_user(self.store, LEADER_USER, "USR-C02")
        self.assertTrue(auth.resolve_user(self.fake.workbook()["1_Usuarios"], "alejandro@example.test")[0])

    def test_erase_removes_the_person_everywhere_and_keeps_the_totals(self):
        before = self.fake.workbook()
        with self.assertRaisesRegex(DataError, "persona activa"):  # tiene una tarea abierta y nadie la recibe
            personal.erase_user(self.store, LEADER_USER, "USR-C02")
        personal.erase_user(self.store, LEADER_USER, "USR-C02", "USR-C03")
        wb = self.fake.workbook()
        for name, sheet in wb.items():
            if name != "7_Log_Trazabilidad":  # la bitácora conserva solo el código
                self.assertFalse(sheet.map(lambda v: "USR-C02" in text(v)).any().any(), name)
        self.assertNotIn(b"alejandro", self.fake.files["data/sava_company.xlsx"].lower())
        self.assertEqual(len(wb["1_Usuarios"]), len(before["1_Usuarios"]) - 1)
        self.assertEqual(len(wb["2_Clientes_Ventas"]), len(before["2_Clientes_Ventas"]))  # ventas y pagos siguen
        self.assertEqual([text(v) for v in wb["8_Pagos"]["monto_cop"]], [text(v) for v in before["8_Pagos"]["monto_cop"]])
        self.assertEqual(text(wb["3_Tareas"].query("tarea_id == 'T-OPEN'").iloc[0]["asignado_a_id"]), "USR-C03")
        validate_workbook(wb)
        self.assertTrue(verify_log_chain(wb)[0])

    def test_erase_waits_for_unpaid_liquidations(self):
        sheets = {k: v.copy() for k, v in self.fake.workbook().items()}
        sheets["12_Liquidaciones"] = append_unique(sheets["12_Liquidaciones"], "liq_id", {
            "liq_id": "LIQ-1", "periodo": "2026-11", "user_id": "USR-C02", "estado": "Calculada"})
        with self.assertRaisesRegex(DataError, "sin pagar"):
            personal.remove_person(sheets, "USR-C02", "USR-C03", "USR-CEO")

    def test_accounts_erased_by_an_older_version_disappear_on_load(self):
        sheets = dict(self.fake.workbook())
        ghost = {"user_id": "USR-OLD", "nombre_completo": "Persona eliminada", "rol": "Empleado", "correo": "eliminado-usr-old@sava.invalid", "activo": False}
        sheets["1_Usuarios"] = append_unique(sheets["1_Usuarios"], "user_id", ghost)
        self.assertNotIn("USR-OLD", [text(v) for v in purge_erased_accounts(sheets)["1_Usuarios"]["user_id"]])
        tasks = sheets["3_Tareas"].astype(object)
        tasks.loc[0, "asignado_a_id"] = "USR-OLD"
        sheets["3_Tareas"] = tasks
        self.assertIn("USR-OLD", [text(v) for v in purge_erased_accounts(sheets)["1_Usuarios"]["user_id"]])  # algo aún la usa: no se toca

    def test_cannot_remove_self_last_leader_or_act_as_employee(self):
        with self.assertRaisesRegex(AccessError, "propia cuenta"):
            personal.deactivate_user(self.store, LEADER_USER, "USR-CEO", "")
        employee = {"id": "USR-C03", "nombre": "Karen", "email": "karen@example.test", "rol": "Empleado", "area": ""}
        with self.assertRaises(AccessError):
            personal.deactivate_user(self.store, employee, "USR-C02", "USR-C03")
        with self.assertRaises(AccessError):
            personal.erase_user(self.store, employee, "USR-C02", "USR-C03")


class SellerScopeTests(unittest.TestCase):
    def setUp(self):
        self.wb = base_workbook()
        add_sale(self.wb, "V1", "USR-C06", 1)
        add_sale(self.wb, "V2", "USR-C05", 2)
        self.wb["2_Clientes_Ventas"].loc[0, ["contacto_nombre", "telefono"]] = ["Decisor Uno", "3001"]
        self.wb["2_Clientes_Ventas"].loc[1, ["contacto_nombre", "telefono"]] = ["Decisor Dos", "3002"]
        add_payment(self.wb, "P1", "V1", 950000, "Entrada suscripción")
        add_payment(self.wb, "P2", "V2", 950000, "Entrada suscripción")
        self.valeria = {"id": "USR-C06", "nombre": "Valeria", "email": "valeria@example.test", "rol": "Empleado", "area": ""}

    def test_seller_sees_own_prospects_in_full_and_payments_but_not_others(self):
        scoped = auth.scope_workbook(self.wb, self.valeria)
        self.assertEqual([text(v) for v in scoped["2_Clientes_Ventas"]["venta_id"]], ["V1"])
        self.assertEqual(text(scoped["2_Clientes_Ventas"].iloc[0]["telefono"]), "3001")
        self.assertEqual([text(v) for v in scoped["8_Pagos"]["pago_id"]], ["P1"])
        self.assertTrue(scoped["11_Cierres_Mensuales"].empty)
        keys = [text(v) for v in scoped["0_Parametros"]["clave"]]
        self.assertTrue(any(k.startswith("comision.") for k in keys))      # ve las reglas de SU contrato
        self.assertFalse(any(k.startswith(("reparto.", "tope.")) for k in keys))  # no ve el reparto del CEO ni el tope

    def test_seller_edit_rules(self):
        sheets = self.wb
        auth.check_create_sale(self.valeria, "USR-C06")
        with self.assertRaises(AccessError):
            auth.check_create_sale(self.valeria, "USR-C05")
        sheets["2_Clientes_Ventas"].loc[0, "etapa_embudo"] = "3. Diagnóstico 30m"
        auth.check_edit_sale(sheets, self.valeria, "V1", {"etapa_embudo": "4. Demo 48h y Propuesta"})
        with self.assertRaisesRegex(AccessError, "cierre"):
            auth.check_edit_sale(sheets, self.valeria, "V1", {"etapa_embudo": "5. Cierre"})
        with self.assertRaises(AccessError):
            auth.check_edit_sale(sheets, self.valeria, "V1", {"vendedor_id": "USR-C06", "monto_recaudado_cop": 1})
        with self.assertRaises(AccessError):
            auth.check_edit_sale(sheets, self.valeria, "V2", {"etapa_embudo": "2. Contacto"})
        with self.assertRaises(AccessError):
            auth.check_register_payment(self.valeria)
        auth.check_register_payment(LEADER_USER)

    def test_goal_reporting_rules(self):
        sheets = self.wb
        auth.check_meta_write(sheets, self.valeria, "USR-C06", {"logrado": 5})
        with self.assertRaises(AccessError):
            auth.check_meta_write(sheets, self.valeria, "USR-C06", {"objetivo": 99})
        with self.assertRaises(AccessError):
            auth.check_meta_write(sheets, self.valeria, "USR-C05", {"logrado": 5})

    def test_invited_participant_sees_private_meeting(self):
        event = {"tipo_evento": "Privada Interna", "responsable_id": "USR-C05", "participantes_ids": "USR-C06,USR-C02", "venta_id": ""}
        self.assertTrue(auth.can_view_event(event, self.valeria))
        self.assertFalse(auth.can_view_event({**event, "participantes_ids": ""}, self.valeria))


class FakeRequest:
    def __init__(self, result=None, error=None):
        self.result, self.error, self.num_retries = result, error, None

    def execute(self, num_retries=0):
        self.num_retries = num_retries
        if self.error:
            raise self.error
        return self.result


class FakeCalendar:
    def __init__(self, error=None):
        self.error, self.inserted, self.deleted = error, [], []

    def events(self):
        return self

    def insert(self, calendarId, body, sendUpdates, conferenceDataVersion):
        self.inserted.append((calendarId, body, sendUpdates, conferenceDataVersion))
        return FakeRequest({"id": "ev1", "htmlLink": "https://calendar.google.com/e", "hangoutLink": "https://meet.google.com/x"}, self.error)

    def delete(self, calendarId, eventId, sendUpdates):
        self.deleted.append((eventId, sendUpdates))
        return FakeRequest({}, self.error)


class FakeDocs:
    def __init__(self):
        self.created, self.batches = [], []

    def documents(self):
        return self

    def create(self, body):
        self.created.append(body)
        return FakeRequest({"documentId": "newDocId123"})

    def batchUpdate(self, documentId, body):
        self.batches.append((documentId, body))
        return FakeRequest({})


class GoogleCalendarTests(unittest.TestCase):
    def test_scopes_are_minimal_and_include_calendar_events_only(self):
        self.assertIn("https://www.googleapis.com/auth/calendar.events", SCOPES)
        self.assertNotIn("https://www.googleapis.com/auth/calendar", SCOPES)
        self.assertFalse(any("gmail" in s or "drive" in s for s in SCOPES))

    def test_create_event_sends_invites_meet_reminders_and_stable_request_id(self):
        calendar = FakeCalendar()
        google = GoogleWorkspace(FakeDocs(), None, calendar)
        event_id, link, meet = google.create_event("Diagnóstico", "2026-12-03T09:00:00", "2026-12-03T10:00:00",
                                                  ["a@example.test", ""], "Buga", "desc", meet=True, request_id="EVT-1")
        self.assertEqual((event_id, meet), ("ev1", "https://meet.google.com/x"))
        _, body, send_updates, conference = calendar.inserted[0]
        self.assertEqual((send_updates, conference), ("all", 1))
        self.assertEqual(body["attendees"], [{"email": "a@example.test"}])
        self.assertEqual(body["conferenceData"]["createRequest"]["requestId"], "EVT-1")
        self.assertEqual(body["start"]["timeZone"], "America/Bogota")
        self.assertEqual({r["method"] for r in body["reminders"]["overrides"]}, {"popup", "email"})

    def test_calendar_errors_are_visible_and_missing_service_is_explicit(self):
        class Http(Exception):
            resp = type("R", (), {"status": 403})()
        google = GoogleWorkspace(FakeDocs(), None, FakeCalendar(error=Http()))
        with self.assertRaisesRegex(StoreError, "permiso"):
            google.create_event("x", "2026-12-03T09:00:00", "2026-12-03T10:00:00")
        with self.assertRaisesRegex(StoreError, "no está disponible"):
            GoogleWorkspace(FakeDocs(), None, None).create_event("x", "a", "b")

    def test_create_doc_writes_text_and_returns_url(self):
        docs = FakeDocs()
        doc_id, url = GoogleWorkspace(docs, None).create_doc("Propuesta", "Hola")
        self.assertEqual((doc_id, url), ("newDocId123", "https://docs.google.com/document/d/newDocId123/edit"))
        self.assertEqual(docs.batches[0][1]["requests"][0]["insertText"]["text"], "Hola")


class ProposalAndInsightsTests(unittest.TestCase):
    def test_proposal_uses_official_prices_conditions_and_dian_note(self):
        parameters = {k: v for k, (v, _) in rules.PARAMETER_DEFAULTS.items()}
        sale = pd.Series({"empresa_nombre": "Negocio X", "contacto_nombre": "Ana", "producto": "SAVA Stock (Suscripción)",
                          "incluye_setup": True, "incluye_care": True, "valor_unico_cop": "", "valor_mensual_cop": "",
                          "forma_pago": "2 cuotas de $475.000"})
        content = proposals.build_proposal(sale, parameters, "Vendedora", "01/12/2026")
        document = Document(io.BytesIO(content))
        body = "\n".join(p.text for p in document.paragraphs) + "\n" + "\n".join(c.text for t in document.tables for r in t.rows for c in r.cells)
        self.assertIn("$1.350.000", body)       # suscripción + Setup, tal como el plan
        self.assertIn("$90.000 al mes", body)  # SAVA Care, Plan de Empresa v4.0
        self.assertIn("no emite factura electrónica ante la DIAN", body)
        self.assertIn("Negocio X", body)

    def test_sale_values_follow_official_price_list(self):
        p = {k: v for k, (v, _) in rules.PARAMETER_DEFAULTS.items()}
        self.assertEqual(rules.sale_values(p, "SAVA Stock (Suscripción)", True, False), (1_350_000, 90_000, True))
        self.assertEqual(rules.sale_values(p, "SAVA Stock (Licencia)", True, False), (4_000_000, 0.0, False))  # v4.0: Setup incluido
        self.assertEqual(rules.sale_values(p, "SAVA Stock (Licencia)", True, True), (4_000_000, 90_000, False))
        self.assertEqual(rules.sale_values(p, "SAVA Basic", False, False), (350_000, 90_000, True))
        self.assertNotIn("SAVA Flow", rules.CARE_REQUIRED_PRODUCTS)  # SAVA Flow salió del portafolio (Plan de Empresa v5.0)

    def test_streak_mrr_funnel_and_badges(self):
        wb = base_workbook()
        add_sale(wb, "V1", "USR-C06", 1)
        wb["2_Clientes_Ventas"].loc[0, ["incluye_care", "valor_mensual_cop"]] = [True, 85000]
        wb["3_Tareas"] = frame("3_Tareas", [
            {"tarea_id": f"T{i}", "titulo": "x", "estado": "Completada", "prioridad": "Baja", "asignado_a_id": "USR-C06",
             "creado_por_id": "USR-CEO", "fecha_completada": f"2026-12-{day:02d}"} for i, day in enumerate((8, 9, 10))])
        self.assertEqual(insights.streak_days(wb["3_Tareas"], "USR-C06", date(2026, 12, 10)), 3)
        self.assertEqual(insights.streak_days(wb["3_Tareas"], "USR-C06", date(2026, 12, 20)), 0)
        self.assertEqual(insights.care_mrr(wb["2_Clientes_Ventas"]), 85000)
        self.assertEqual(insights.funnel(wb["2_Clientes_Ventas"])["5. Cierre"], 1)
        badges = insights.achievements(wb, "USR-C06", "2026-12", date(2026, 12, 10))
        self.assertIn("racha", badges)
        self.assertIn("primer_cierre", badges)

    def test_employee_live_data_contains_only_own_liquidation_row(self):
        wb = base_workbook()
        add_sale(wb, "V1", "USR-C06", 1)
        add_payment(wb, "P1", "V1", 950000, "Entrada suscripción", date="2026-12-15")
        mine = {"id": "USR-C06", "nombre": "Valeria", "email": "valeria@example.test", "rol": "Empleado", "area": ""}
        live = insights.compute_live(wb, mine, date(2026, 12, 20))
        self.assertEqual([r["user_id"] for r in live["liquidacion"]["filas"]], ["USR-C06"])
        self.assertEqual(live["liquidacion"]["resumen"], {})  # sin cifras globales ni reparto del CEO
        boss = insights.compute_live(wb, LEADER_USER, date(2026, 12, 20))
        self.assertEqual(len(boss["liquidacion"]["filas"]), 6)


class CliTests(unittest.TestCase):
    def test_auto_close_respects_the_parameter_and_system_actor_closes(self):
        fake, store = december_store()
        out = []
        self.assertEqual(cli.run(["auto-close"], store=store, out=out.append), 0)
        self.assertIn("desactivado", out[-1])
        wb = fake.workbook()
        params = wb["0_Parametros"]
        wb["0_Parametros"] = params.assign(valor=params.apply(lambda r: "true" if text(r["clave"]) == "cierre.automatico" else r["valor"], axis=1))
        fake.files["data/sava_company.xlsx"] = serialize_workbook(wb)
        self.assertEqual(cli.run(["close", "--period", "2026-12", "--dry-run"], store=store, out=out.append), 0)
        self.assertEqual(len(fake.workbook()["11_Cierres_Mensuales"]), 0)
        self.assertEqual(cli.run(["verify"], store=store, out=out.append), 0)

    def test_close_cli_reports_errors_without_traceback(self):
        _, store = december_store()
        out = []
        self.assertEqual(cli.run(["close", "--period", "2099-01"], store=store, out=out.append), 1)
        self.assertIn("ERROR", out[-1])

    def test_genkey_prints_a_valid_key(self):
        out = []
        cli.run(["genkey"], out=out.append)
        self.assertTrue(crypto.valid_key(out[0]))

    def test_token_missing_is_a_clean_exit(self):
        with self.assertRaises(SystemExit):
            cli.store_from_env({})


class LegacyMigrationOnWriteTests(unittest.TestCase):
    def test_v1_workbook_is_migrated_on_first_write_with_audit_and_valid_chain(self):
        from sava_app.schema import CONTRACT_V1
        v1 = {n: pd.DataFrame(columns=c) for n, c in CONTRACT_V1.items()}
        buffer = io.BytesIO()
        with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
            for name, frame_ in v1.items():
                frame_.to_excel(writer, sheet_name=name, index=False)
        fake = FakeGitHub(buffer.getvalue())
        store = make_store(fake)
        self.assertTrue(store.load().legacy)
        result = store.update_workbook(lambda s: s)
        self.assertEqual(result.status, "saved")
        wb = fake.workbook()
        self.assertEqual(list(wb), list(SHEET_SCHEMAS))
        self.assertEqual([text(a) for a in wb["7_Log_Trazabilidad"]["accion"]], ["migrar esquema"])
        self.assertTrue(verify_log_chain(wb)[0])
        self.assertFalse(store.load().legacy)
        self.assertEqual(store.update_workbook(lambda s: s).status, "unchanged")


if __name__ == "__main__":
    unittest.main()
