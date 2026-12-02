"""Lista de trabajo de tareas, columnas nuevas de la tabla rica y edición en lote de títulos. Todo offline."""
import unittest
from datetime import date

from streamlit.testing.v1 import AppTest

from sava_app import actions, tables, views
from sava_app.auth import AccessError, check_edit_task
from sava_app.data import DataError
from sava_app.schema import text
from support import EMP1, LEADER, FakeGitHub, make_store, sample_workbook, serialized_sample
from test_startup_and_views import render_section, rendered_text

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

    def test_creator_and_leader_can_rename_with_trim_and_length_limit(self):
        with self.assertRaisesRegex(AccessError, "no creaste"):  # asignada (no creada) por la persona: solo estado y horas
            self.edit(EMP1, {"TSK-1": {"titulo": "Otro título"}})
        self.edit(LEADER, {"TSK-1": {"titulo": "  Visitar Ferretería Central  "}})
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


class TaskRowTests(unittest.TestCase):
    def rows(self, today_):
        workbook = sample_workbook()
        return views._task_rows(workbook["3_Tareas"], workbook["1_Usuarios"], today_)

    def test_late_due_today_and_done_flags(self):
        workbook = sample_workbook()
        tasks = workbook["3_Tareas"].copy().astype(object)
        tasks.loc[0, "estado"], tasks.loc[1, "estado"] = "En progreso", "Completada"
        rows = views._task_rows(tasks, workbook["1_Usuarios"], "2026-12-01")
        first, second = rows
        self.assertTrue(first["due_today"] and not first["late"])        # vence hoy y sigue abierta
        self.assertTrue(second["done"] and not second["late"])            # completada: nunca vencida
        late = views._task_rows(tasks, workbook["1_Usuarios"], "2026-12-05")[0]
        self.assertTrue(late["late"] and not late["due_today"])

    def test_rows_carry_title_detail_responsible_and_progress(self):
        row = self.rows("2026-11-01")[0]
        for key in ("titulo", "detalle", "resp", "estado", "prioridad", "vence", "avance"):
            self.assertIn(key, row)
        self.assertTrue(row["resp"])


class TaskScreenTests(unittest.TestCase):
    def open(self, role, state=None):
        app = AppTest.from_function(render_section, args=(role, "Tareas y metas"), default_timeout=40)
        for key, value in (state or {}).items():
            app.session_state[key] = value
        app.run()
        app.sidebar.radio[0].set_value("Tareas y metas").run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def test_stat_strip_and_list_are_shown_to_the_leader(self):
        app = self.open("lider")
        text_ = rendered_text(app) + self.list_html(app)
        for expected in ("Abiertas", "Vencidas", "Vencen hoy", "Completadas", "Tarea de Uno", "Tarea de Dos"):
            self.assertIn(expected, text_)

    @staticmethod
    def list_html(app):
        """La lista de trabajo editable: celdas de lectura y títulos editables (el Tablero es otra pestaña)."""
        return " ".join([m.value for m in app.markdown if 'class="it-cell"' in m.value]
                        + [str(t.value) for t in app.text_input if str(t.key).startswith("it_tk_")])

    def test_search_filters_the_list_by_title_and_responsible(self):
        both = self.list_html(self.open("lider"))
        self.assertIn("Tarea de Uno", both)
        self.assertIn("Tarea de Dos", both)
        only_one = self.list_html(self.open("lider", {"tk_search": "uno"}))
        self.assertIn("Tarea de Uno", only_one)
        self.assertNotIn("Tarea de Dos", only_one)
        self.assertIn("No hay tareas con ese filtro", rendered_text(self.open("lider", {"tk_search": "zzz-no-existe"})))

    def test_board_view_groups_tasks_by_state(self):
        text_ = rendered_text(self.open("lider", {"tk_view": "Tablero"}))
        self.assertIn("Tarea de Uno", text_)
        self.assertIn("Tarea de Dos", text_)

    def test_employee_sees_only_her_own_tasks_in_list_and_counts(self):
        text_ = rendered_text(self.open("empleado"))
        self.assertIn("Tarea de Uno", text_)
        self.assertNotIn("Tarea de Dos", text_)

    def test_batch_edit_mode_opens_for_both_roles(self):
        for role in ("lider", "empleado"):
            with self.subTest(role=role):
                self.open(role, {"tk_edit": True})


if __name__ == "__main__":
    unittest.main()
