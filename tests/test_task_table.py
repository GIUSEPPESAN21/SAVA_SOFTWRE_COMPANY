"""Columnas nuevas de la tabla rica y edición en lote de títulos. Todo offline."""
import unittest
from datetime import date

from streamlit.testing.v1 import AppTest

from sava_app import actions, tables
from sava_app.auth import AccessError, check_edit_task
from sava_app.data import DataError
from sava_app.schema import text
from support import EMP1, LEADER, FakeGitHub, make_store, serialized_sample

TODAY = date(2026, 12, 20)


class TableColumnTests(unittest.TestCase):
    def test_stage_pill_drops_the_number_but_keeps_the_full_name_as_tooltip(self):
        columns = [{"key": "e", "label": "Etapa", "kind": "pill", "tones": tables.STAGE_TONES, "strip_prefix": True}]
        html = tables.rich_table_html(columns, [{"e": "4. Demo 48h y Propuesta"}])
        self.assertIn(">Demo 48h y Propuesta<", html)
        self.assertIn('title="4. Demo 48h y Propuesta"', html)
        self.assertIn("#9A3412", html)  # el tono se busca con el nombre completo (naranja)

    def test_nowrap_widths_and_minimum_width_are_emitted(self):
        columns = [{"key": "t", "label": "Teléfono", "kind": "muted", "nowrap": True, "width": "12%"}, {"key": "n", "label": "N", "kind": "number", "suffix": " h"}]
        html = tables.rich_table_html(columns, [{"t": "3001234567", "n": 2}])
        self.assertIn('<td class="nw">', html)
        self.assertIn('<col style="width:12%">', html)
        self.assertIn("2 h", html)
        self.assertIn("min-width:420px", html)  # tabla angosta: cabe en su columna
        wide = tables.rich_table_html([{"key": str(i), "label": str(i)} for i in range(12)], [])
        self.assertIn("min-width:1120px", wide)

    def test_rows_are_marked_late_or_done_and_text_is_escaped(self):
        columns = [{"key": "t", "label": "Tarea", "kind": "stack", "extra": "d"}]
        html = tables.rich_table_html(columns, [{"t": "<b>x</b>", "d": "", "late": True}, {"t": "y", "estado": "Completada"}])
        self.assertIn('class="is-late"', html)
        self.assertIn('class="is-done"', html)
        self.assertNotIn("<b>x</b>", html)


class TitleEditTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGitHub(serialized_sample())
        self.store = make_store(self.fake)

    def edit(self, user, changes, normalize=actions.task_columns):
        return actions.apply_inline_changes(self.store, user, "3_Tareas", "tarea_id", changes,
                                            lambda sheets, fresh, rid, cols: check_edit_task(sheets, fresh, rid, cols), "edición en línea de tareas",
                                            normalize=normalize)

    def title(self, task_id):
        tasks = self.fake.workbook()["3_Tareas"]
        return text(tasks[tasks["tarea_id"] == task_id].iloc[0]["titulo"])

    def test_owner_and_leader_can_rename_with_trim_and_length_limit(self):
        self.edit(EMP1, {"TSK-1": {"titulo": "  Visitar Ferretería Central  "}})  # su perfil: edita sus tareas
        self.assertEqual(self.title("TSK-1"), "Visitar Ferretería Central")
        self.edit(LEADER, {"TSK-2": {"titulo": "x" * 500}})
        self.assertEqual(len(self.title("TSK-2")), 200)

    def test_blank_title_is_rejected_and_nothing_is_saved(self):
        before, puts = self.title("TSK-1"), self.fake.puts
        with self.assertRaisesRegex(DataError, "título"):
            self.edit(LEADER, {"TSK-1": {"titulo": "   ", "prioridad": "Alta"}})
        self.assertEqual((self.title("TSK-1"), self.fake.puts), (before, puts))

    def test_an_employee_cannot_rename_someone_elses_task(self):
        with self.assertRaises(AccessError):
            self.edit(EMP1, {"TSK-2": {"titulo": "Secuestrada"}})
        self.assertNotEqual(self.title("TSK-2"), "Secuestrada")

    def test_completing_in_batch_stamps_the_completion_date(self):
        self.edit(LEADER, {"TSK-1": {"estado": "Completada"}}, normalize=lambda cols: actions.task_columns(cols, TODAY))
        tasks = self.fake.workbook()["3_Tareas"]
        self.assertEqual(text(tasks[tasks["tarea_id"] == "TSK-1"].iloc[0]["fecha_completada"]), "2026-12-20")


def render_form(columns, row):
    import streamlit as st
    from sava_app import tables
    if pending := tables.take_pending("t"):
        st.session_state["got"] = pending
    tables.edit_dialog.__wrapped__("t", "R1", row, columns, True, "Fila")


class EditFormTests(unittest.TestCase):
    COLUMNS = [{"key": "nombre", "label": "Nombre", "edit": "text"}, {"key": "valor", "label": "Valor", "edit": "money"},
               {"key": "dia", "label": "Día", "edit": "date"}, {"key": "tipo", "label": "Tipo", "edit": "select", "options": ["A", "B"]}]
    ROW = {"nombre": "Uno", "valor": 1350000, "dia": "2026-12-22", "tipo": "A"}

    def test_only_what_changed_is_returned(self):
        app = AppTest.from_function(render_form, args=(self.COLUMNS, self.ROW)).run()
        self.assertEqual(app.text_input(key="ed_t_R1_valor").value, "$ 1.350.000")
        app.text_input(key="ed_t_R1_valor").set_value("1.400.000")
        app.selectbox(key="ed_t_R1_tipo").set_value("B")
        app.button(key="ed_t_save").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertEqual(app.session_state["got"], {"R1": {"valor": 1400000.0, "tipo": "B"}})

    def test_an_emptied_number_never_erases_a_value(self):
        self.assertEqual(tables.changed_fields(self.ROW, self.COLUMNS, {"valor": "", "nombre": " Uno "}), {})

    def test_delete_needs_its_own_button(self):
        app = AppTest.from_function(render_form, args=(self.COLUMNS, self.ROW)).run()
        app.button(key="ed_t_delete").click().run()
        self.assertEqual(app.session_state["got"], {"R1": {"__delete__": True}})


if __name__ == "__main__":
    unittest.main()
