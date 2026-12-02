"""Edición completa desde el perfil maestro: reuniones, personas y eliminación en cascada, con permisos y auditoría."""
import unittest

from sava_app import actions, auth
from sava_app.auth import AccessError
from sava_app.schema import text

from tests.support import EMP1, LEADER, FakeGitHub, make_store, sample_workbook, serialized_sample


class EventPermissionTests(unittest.TestCase):
    def setUp(self):
        self.sheets = sample_workbook()

    def test_responsible_employee_edits_own_meeting_but_not_its_type_or_owner(self):
        auth.check_edit_event_fields(self.sheets, EMP1, "EVT-PRIV1", {"titulo": "x", "estado": "Realizada", "fecha_inicio_iso": "2026-12-03T10:00"})
        with self.assertRaises(AccessError):
            auth.check_edit_event_fields(self.sheets, EMP1, "EVT-PRIV1", {"tipo_evento": "Sesión Quincenal Equipo"})  # no la hace visible al equipo
        with self.assertRaises(AccessError):
            auth.check_edit_event_fields(self.sheets, EMP1, "EVT-PRIV1", {"responsable_id": "USR-E2"})

    def test_employee_cannot_touch_someone_elses_meeting_and_leader_can_do_everything(self):
        with self.assertRaises(AccessError):
            auth.check_edit_event(self.sheets, EMP1, "EVT-TEAM")
        auth.check_edit_event_fields(self.sheets, LEADER, "EVT-PRIV1", {"tipo_evento": "Privada Interna", "responsable_id": "USR-E2"})


class PersonEditTests(unittest.TestCase):
    def test_only_the_leader_edits_people_and_the_email_must_be_valid_and_unique(self):
        sheets = sample_workbook()
        with self.assertRaises(AccessError):
            auth.check_edit_person(sheets, EMP1, "USR-E1", {"area": "x"})
        with self.assertRaises(AccessError):
            auth.check_edit_person(sheets, LEADER, "USR-E1", {"correo": "sin-arroba"})
        taken = text(sheets["1_Usuarios"].loc[sheets["1_Usuarios"]["user_id"] == "USR-E2", "correo"].iloc[0])
        with self.assertRaisesRegex(AccessError, "ya está registrado"):
            auth.check_edit_person(sheets, LEADER, "USR-E1", {"correo": taken.upper()})
        auth.check_edit_person(sheets, LEADER, "USR-E1", {"correo": "nuevo@example.test", "area": "Ventas"})


class CascadeDeleteTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialized_sample())
        self.store = make_store(self.fake)

    def test_deleting_a_sale_removes_its_tasks_meetings_and_documents_and_is_audited(self):
        before = self.fake.workbook()
        self.assertIn("VTA-1", [text(v) for v in before["2_Clientes_Ventas"]["venta_id"]])
        actions.delete_rows(self.store, LEADER, "2_Clientes_Ventas", "venta_id", ["VTA-1"], lambda s, f, rid: auth.check_leader(f),
                            "eliminar venta", {"VTA-1": "Cliente 1"}, cascade=actions.SALE_CASCADE)
        after = self.fake.workbook()
        self.assertNotIn("VTA-1", [text(v) for v in after["2_Clientes_Ventas"]["venta_id"]])
        for sheet in ("3_Tareas", "6_Calendario_Eventos", "4_Documentos_Venta", "8_Pagos"):
            self.assertNotIn("VTA-1", [text(v) for v in after[sheet]["venta_id"]], sheet)
        self.assertIn("VTA-2", [text(v) for v in after["2_Clientes_Ventas"]["venta_id"]])  # lo demás intacto
        self.assertIn("eliminar venta", [text(v) for v in after["7_Log_Trazabilidad"]["accion"]])

    def test_an_employee_cannot_delete_a_sale(self):
        with self.assertRaises(AccessError):
            actions.delete_rows(self.store, EMP1, "2_Clientes_Ventas", "venta_id", ["VTA-1"], lambda s, f, rid: auth.check_leader(f),
                                "eliminar venta", cascade=actions.SALE_CASCADE)
        self.assertIn("VTA-1", [text(v) for v in self.fake.workbook()["2_Clientes_Ventas"]["venta_id"]])


if __name__ == "__main__":
    unittest.main()
