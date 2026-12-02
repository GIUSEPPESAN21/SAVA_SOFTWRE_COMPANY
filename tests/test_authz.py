import unittest

import pandas as pd

from sava_app import auth
from sava_app.auth import AccessError, resolve_user, scope_workbook
from sava_app.data import DataError, append_unique, bootstrap_admin, replace_values, write_change
from sava_app.schema import serialize_workbook, text
from support import EMP1, EMP2, LEADER, FakeGitHub, make_store, sample_workbook, serialized_sample


def ids(frame, column):
    return sorted(text(value) for value in frame[column])


class UserResolutionTests(unittest.TestCase):
    def test_active_registered_user_gets_normalized_role(self):
        users = sample_workbook()["1_Usuarios"]
        user, needs = resolve_user(users, "UNO@Example.test")
        self.assertEqual((user["id"], user["rol"], needs), ("USR-E1", "Empleado", False))

    def test_unknown_inactive_and_blank_emails_are_denied(self):
        users = sample_workbook()["1_Usuarios"]
        self.assertEqual(resolve_user(users, "otra@example.test"), (None, False))
        self.assertEqual(resolve_user(users, ""), (None, False))
        users.loc[1, "activo"] = False
        self.assertEqual(resolve_user(users, "uno@example.test"), (None, False))

    def test_only_the_configured_admin_email_can_bootstrap(self):
        empty = sample_workbook()["1_Usuarios"].iloc[0:0]
        self.assertEqual(resolve_user(empty, "admin@example.test", "ADMIN@example.test"), (None, True))
        self.assertEqual(resolve_user(empty, "intruso@example.test", "admin@example.test"), (None, False))
        self.assertEqual(resolve_user(empty, "intruso@example.test", ""), (None, False))

    def test_duplicate_email_is_an_error_not_a_guess(self):
        users = pd.concat([sample_workbook()["1_Usuarios"]] * 2, ignore_index=True)
        with self.assertRaises(ValueError):
            resolve_user(users, "uno@example.test")


class ReadScopeTests(unittest.TestCase):
    def setUp(self):
        self.workbook = sample_workbook()

    def test_employee_sees_only_own_tasks_ventas_docs_and_goals(self):
        scoped = scope_workbook(self.workbook, EMP1)
        self.assertEqual(ids(scoped["3_Tareas"], "tarea_id"), ["TSK-1"])
        self.assertEqual(ids(scoped["2_Clientes_Ventas"], "venta_id"), ["VTA-1"])
        self.assertEqual(ids(scoped["4_Documentos_Venta"], "doc_id"), [])  # solo ve plantillas de venta (aquí no hay)
        goals = [k for k in ids(scoped["0_Parametros"], "clave") if k.startswith("meta_personal.")]
        self.assertEqual(goals, ["meta_personal.USR-E1.01"])
        self.assertEqual(ids(scoped["5_Workspace_Google"], "ws_doc_id"), ["GWS-1"])

    def test_employee_never_receives_pii_finance_log_or_other_peoples_private_data(self):
        scoped = scope_workbook(self.workbook, EMP1)
        sale = scoped["2_Clientes_Ventas"].iloc[0]
        for column in ("contacto_nombre", "telefono", "correo_cliente", "valor_unico_cop",
                       "monto_recaudado_cop", "autorizacion_datos_1581"):
            self.assertEqual(text(sale[column]), "", column)
        self.assertEqual(text(sale["empresa_nombre"]), "Negocio Uno")
        self.assertTrue(scoped["7_Log_Trazabilidad"].empty)
        users = scoped["1_Usuarios"]
        other = users[users["user_id"] == "USR-E2"].iloc[0]
        for column in ("correo", "contrato_cps", "horas_mes_base", "password_hash"):
            self.assertEqual(text(other[column]), "", column)
        blob = " ".join(str(v) for frame in scoped.values() for v in frame.to_numpy().ravel())
        for secret in ("cliente2@example.test", "3000000002", "dos@example.test", "$2b$12$hashdeprueba", "Meta de Dos"):
            self.assertNotIn(secret, blob)

    def test_nobody_gets_password_hash_not_even_leaders(self):
        scoped = scope_workbook(self.workbook, LEADER)
        self.assertEqual({text(v) for v in scoped["1_Usuarios"]["password_hash"]}, {""})
        self.assertEqual(len(scoped["2_Clientes_Ventas"]), 2)
        self.assertEqual(len(scoped["7_Log_Trazabilidad"]), 0)

    def test_scoping_does_not_mutate_the_source_workbook(self):
        scope_workbook(self.workbook, EMP1)
        self.assertEqual(text(self.workbook["1_Usuarios"].loc[0, "password_hash"]), "$2b$12$hashdeprueba")
        self.assertEqual(len(self.workbook["3_Tareas"]), 2)


class PrivateMeetingTests(unittest.TestCase):
    def setUp(self):
        self.workbook = sample_workbook()

    def visible(self, user):
        return set(ids(scope_workbook(self.workbook, user)["6_Calendario_Eventos"], "evento_id"))

    def test_employee_does_not_see_someone_elses_private_meeting_or_unrelated_client_meetings(self):
        seen = self.visible(EMP1)
        self.assertNotIn("EVT-PRIV2", seen)
        self.assertNotIn("EVT-CLI2", seen)
        self.assertNotIn("EVT-UNK", seen)  # tipo desconocido = privado (fail-closed)

    def test_employee_sees_team_own_private_and_own_client_meetings(self):
        self.assertEqual(self.visible(EMP1), {"EVT-TEAM", "EVT-CLI1", "EVT-PRIV1"})
        self.assertEqual(self.visible(EMP2), {"EVT-TEAM", "EVT-CLI2", "EVT-PRIV2"})

    def test_leader_sees_everything(self):
        self.assertEqual(len(self.visible(LEADER)), 6)

    def test_privacy_is_decided_by_event_type_not_by_ui(self):
        private = {"tipo_evento": "Privada Interna", "responsable_id": "USR-E2", "venta_id": ""}
        self.assertFalse(auth.can_view_event(private, EMP1))
        self.assertTrue(auth.can_view_event(private, EMP2))
        self.assertTrue(auth.can_view_event(private, LEADER))
        self.assertEqual(auth.event_kind({"tipo_evento": ""}), "privada")
        self.assertEqual(auth.event_kind({}), "privada")


class WriteAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialized_sample())
        self.store = make_store(self.fake)

    def edit_task(self, user, task_id, **changes):
        return write_change(
            self.store, user, "3_Tareas", lambda f: replace_values(f, "tarea_id", task_id, changes),
            "actualizar tarea", task_id, "x",
            check=lambda sheets, fresh: auth.check_edit_task(sheets, fresh, task_id, changes))

    def test_employee_cannot_edit_someone_elses_task(self):
        with self.assertRaises(AccessError):
            self.edit_task(EMP1, "TSK-2", estado="Completada")
        self.assertEqual(self.fake.puts, 0)

    def test_employee_edits_own_task_but_cannot_authorize_extra_hours_or_reassign(self):
        self.edit_task(EMP1, "TSK-1", estado="En revisión", horas_reales=3)
        self.assertEqual(text(self.fake.workbook()["3_Tareas"].loc[0, "estado"]), "En revisión")
        with self.assertRaisesRegex(AccessError, "horas extra"):
            self.edit_task(EMP1, "TSK-1", es_hora_extra=True)
        with self.assertRaisesRegex(AccessError, "reasigna"):
            self.edit_task(EMP1, "TSK-1", asignado_a_id="USR-E2")

    def test_leader_authorizes_extra_hours(self):
        self.edit_task(LEADER, "TSK-2", es_hora_extra=True)
        self.assertTrue(self.fake.workbook()["3_Tareas"].loc[1, "es_hora_extra"])

    def test_employee_cannot_assign_to_others_or_attach_unrelated_sale(self):
        sheets = sample_workbook()
        with self.assertRaisesRegex(AccessError, "líder"):
            auth.check_create_task(sheets, EMP1, "USR-E2", "")
        with self.assertRaisesRegex(AccessError, "venta"):
            auth.check_create_task(sheets, EMP1, "USR-E1", "VTA-2")
        auth.check_create_task(sheets, EMP1, "USR-E1", "VTA-1")
        auth.check_create_task(sheets, LEADER, "USR-E2", "VTA-2")

    def test_assigning_to_an_inactive_or_unknown_person_is_refused(self):
        sheets = sample_workbook()
        sheets["1_Usuarios"].loc[2, "activo"] = False
        for target in ("USR-E2", "USR-404"):
            with self.assertRaises(AccessError):
                auth.check_create_task(sheets, LEADER, target, "")

    def test_meetings_only_for_self_unless_leader_and_only_responsable_edits(self):
        sheets = sample_workbook()
        with self.assertRaises(AccessError):
            auth.check_event(sheets, EMP1, "USR-E2", "")
        auth.check_event(sheets, EMP1, "USR-E1", "VTA-1")
        auth.check_event(sheets, LEADER, "USR-E2", "")
        with self.assertRaises(AccessError):
            auth.check_edit_event(sheets, EMP1, "EVT-PRIV2")
        auth.check_edit_event(sheets, EMP2, "EVT-PRIV2")
        auth.check_edit_event(sheets, LEADER, "EVT-PRIV2")

    def test_goals_are_only_editable_by_their_owner(self):
        with self.assertRaises(AccessError):
            auth.check_own_goals(EMP1, "USR-E2")
        auth.check_own_goals(EMP1, "USR-E1")

    def test_only_leaders_open_documents_except_sales_templates(self):
        sheets = sample_workbook()
        with self.assertRaises(AccessError):  # aunque lo haya subido, el equipo solo abre plantillas de venta
            auth.check_document_row(sheets, EMP1, "DOC-1")
        auth.check_document_row(sheets, LEADER, "DOC-2")
        auth.check_document_access({"tipo_documento": "Plantilla (equipo)"}, EMP1)
        with self.assertRaises(AccessError):
            auth.check_document_row(sheets, EMP1, "DOC-2")

    def test_leader_only_actions_reject_employees(self):
        with self.assertRaises(AccessError):
            auth.check_leader(EMP1)
        auth.check_leader(LEADER)

    def test_cannot_deactivate_self_or_last_active_leader(self):
        sheets = sample_workbook()  # un único Líder activo: USR-L1
        with self.assertRaisesRegex(AccessError, "propia cuenta"):
            auth.check_access_change(sheets, LEADER, "USR-L1", False)
        # Defensa en profundidad: un actor Líder que ya no figura en la hoja no puede dejarla sin Líder.
        stale_actor = {**LEADER, "id": "USR-L9"}
        with self.assertRaisesRegex(AccessError, "última"):
            auth.check_access_change(sheets, stale_actor, "USR-L1", False)
        # Con dos Líderes activos, uno puede desactivar al otro.
        sheets["1_Usuarios"] = pd.concat([sheets["1_Usuarios"], pd.DataFrame([{
            "user_id": "USR-L2", "nombre_completo": "Otro", "rol": "Lider", "correo": "l2@example.test",
            "activo": True}])], ignore_index=True)
        auth.check_access_change(sheets, {**LEADER, "id": "USR-L2"}, "USR-L1", False)
        # Reactivar siempre es posible para un Líder; un Empleado no puede cambiar accesos.
        auth.check_access_change(sheets, LEADER, "USR-E1", True)
        with self.assertRaises(AccessError):
            auth.check_access_change(sheets, EMP1, "USR-E2", False)

    def test_role_change_or_deactivation_invalidates_the_session(self):
        users = sample_workbook()["1_Usuarios"]
        auth.require_active_user(users, EMP1)
        users.loc[1, "rol"] = "Lider"
        with self.assertRaisesRegex(AccessError, "rol"):
            auth.require_active_user(users, EMP1)
        users.loc[1, "activo"] = False
        with self.assertRaises(AccessError):
            auth.require_active_user(users, EMP1)
        with self.assertRaises(AccessError):
            auth.require_active_user(users.iloc[0:0], EMP1)


class BootstrapAdminTests(unittest.TestCase):
    def empty_store(self):
        workbook = sample_workbook()
        for sheet in ("1_Usuarios", "3_Tareas", "4_Documentos_Venta", "5_Workspace_Google", "6_Calendario_Eventos",
                      "2_Clientes_Ventas"):
            workbook[sheet] = workbook[sheet].iloc[0:0]
        fake = FakeGitHub(serialize_workbook(workbook))
        return fake, make_store(fake)

    def test_only_configured_admin_can_register_and_retry_is_idempotent(self):
        fake, store = self.empty_store()
        with self.assertRaises(DataError):
            bootstrap_admin(store, "admin@example.test", "intruso@example.test", "Intruso")
        self.assertEqual(fake.puts, 0)
        bootstrap_admin(store, "admin@example.test", "ADMIN@example.test", "Admin")
        bootstrap_admin(store, "admin@example.test", "admin@example.test", "Admin")
        users = fake.workbook()["1_Usuarios"]
        self.assertEqual(len(users), 1)
        self.assertEqual((text(users.loc[0, "rol"]), text(users.loc[0, "password_hash"])), ("Lider", ""))

    def test_missing_admin_secret_blocks_bootstrap(self):
        _, store = self.empty_store()
        with self.assertRaises(DataError):
            bootstrap_admin(store, "", "", "X")


class AppendUniqueTests(unittest.TestCase):
    def test_append_unique_is_idempotent(self):
        frame = sample_workbook()["0_Parametros"]
        row = {"clave": "k", "valor": "v", "descripcion": ""}
        once = append_unique(frame, "clave", row)
        twice = append_unique(once, "clave", row)
        self.assertEqual(len(once), len(frame) + 1)
        self.assertEqual(len(twice), len(once))

    def test_append_never_overwrites_rows_when_index_has_gaps(self):
        """Regresión: tras filtrar, el índice tiene huecos y loc[len(frame)] pisaba otra fila."""
        frame = sample_workbook()["0_Parametros"]
        self.assertEqual(len(frame), 3)
        filtered = frame[~frame["clave"].str.startswith("meta_personal.USR-E1.")]  # índice: 0, 2
        self.assertEqual(list(filtered.index), [0, 2])
        result = filtered
        for number in (1, 2):
            result = append_unique(result, "clave", {"clave": f"meta_personal.USR-E1.0{number}",
                                                     "valor": f"nueva {number}", "descripcion": ""})
        self.assertEqual(sorted(result["clave"]), sorted([
            "precio.care_mensual_cop", "meta_personal.USR-E2.01",
            "meta_personal.USR-E1.01", "meta_personal.USR-E1.02"]))


if __name__ == "__main__":
    unittest.main()
