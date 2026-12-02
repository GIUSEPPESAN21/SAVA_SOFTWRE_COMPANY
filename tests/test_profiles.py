"""Perfiles personales: cada quien gestiona (y puede eliminar) lo suyo; la dirección todo, con auditoría."""
import unittest

from sava_app import actions, auth
from sava_app.auth import AccessError
from sava_app.schema import text

from tests.support import EMP1, LEADER, FakeGitHub, make_store, serialized_sample


def delete(store, user, task_id):
    return actions.delete_rows(store, user, "3_Tareas", "tarea_id", [task_id],
                               lambda sheets, fresh, rid: auth.check_delete_task(sheets, fresh, rid), "eliminar tarea", {task_id: "x"})


class TaskDeletionTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialized_sample())
        self.store = make_store(self.fake)

    def task_ids(self):
        return [text(v) for v in self.fake.workbook()["3_Tareas"]["tarea_id"]]

    def test_employee_deletes_a_task_of_her_profile_and_it_is_audited(self):
        delete(self.store, EMP1, "TSK-1")
        self.assertNotIn("TSK-1", self.task_ids())
        log = self.fake.workbook()["7_Log_Trazabilidad"]
        self.assertIn("eliminar tarea", [text(v) for v in log["accion"]])

    def test_employee_cannot_delete_someone_elses_task(self):
        with self.assertRaises(AccessError):
            delete(self.store, EMP1, "TSK-2")
        self.assertIn("TSK-2", self.task_ids())

    def test_leader_deletes_any_task(self):
        delete(self.store, LEADER, "TSK-2")
        self.assertNotIn("TSK-2", self.task_ids())


class DocumentManagementTests(unittest.TestCase):
    def test_only_leaders_attach_documents_even_to_own_sales(self):
        from tests.support import sample_workbook
        sheets = sample_workbook()
        with self.assertRaises(AccessError):
            auth.check_attach_document(sheets, EMP1, "VTA-1")
        auth.check_attach_document(sheets, LEADER, "VTA-1")


class EmployeeIssuerDataTests(unittest.TestCase):
    def test_employee_reads_only_the_issuer_parameters_needed_for_proposals(self):
        import pandas as pd
        from sava_app.auth import scope_workbook
        from tests.support import sample_workbook
        sheets = sample_workbook()
        rows = [(k, "x") for k in ("empresa.contacto", "empresa.correo", "empresa.direccion", "empresa.pago", "empresa.iva",
                                   "empresa.documento", "empresa.emisor")]
        extra = pd.DataFrame([{"clave": k, "valor": v, "descripcion": ""} for k, v in rows])
        sheets["0_Parametros"] = pd.concat([sheets["0_Parametros"], extra], ignore_index=True)
        keys = {text(k) for k in scope_workbook(sheets, EMP1)["0_Parametros"]["clave"]}
        self.assertTrue({"empresa.contacto", "empresa.correo", "empresa.direccion", "empresa.pago", "empresa.iva"} <= keys)
        self.assertFalse({"empresa.documento", "empresa.emisor"} & keys)  # documento/NIT: solo dirección


if __name__ == "__main__":
    unittest.main()
