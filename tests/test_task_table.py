"""Lista de trabajo de tareas, columnas nuevas de la tabla rica y edición en lote de títulos. Todo offline."""
import unittest
from datetime import date, time

from streamlit.testing.v1 import AppTest

from sava_app import actions, tables, views_agenda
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


class ItemRowTests(unittest.TestCase):
    def test_tasks_and_meetings_share_one_ordered_list(self):
        rows = views_agenda.item_rows(sample_workbook(), date(2026, 12, 1))
        self.assertEqual({r["clase"] for r in rows}, {"tarea", "reunion"})
        days = [r["dia"] for r in rows if r["dia"]]
        self.assertEqual(days, sorted(days))

    def test_late_and_done_flags(self):
        workbook = sample_workbook()
        tasks = workbook["3_Tareas"].copy().astype(object)
        tasks.loc[0, "estado"], tasks.loc[1, "estado"] = "En progreso", "Completada"
        workbook["3_Tareas"] = tasks

        def row(day, task_id):
            return next(r for r in views_agenda.item_rows(workbook, day) if r["id"] == task_id)
        self.assertEqual((row(date(2026, 12, 1), "TSK-1")["late"], row(date(2026, 12, 1), "TSK-1")["cuando"]), (False, "Hoy"))
        self.assertTrue(row(date(2026, 12, 5), "TSK-1")["late"])
        self.assertFalse(row(date(2026, 12, 30), "TSK-2")["late"])  # terminada: nunca atrasada

    def test_groups_by_day(self):
        today_ = date(2026, 12, 22)
        cases = {date(2026, 12, 21): "Atrasadas", today_: "Hoy", date(2026, 12, 29): "Próximos 7 días", date(2026, 12, 30): "Más adelante", None: "Sin fecha"}
        for day, group in cases.items():
            self.assertEqual(views_agenda.group_of({"dia": day}, today_), group)

    def test_who_can_change_what(self):
        task = {"clase": "tarea", "resp_id": EMP1["id"], "creador": LEADER["id"]}
        self.assertIn("resp_id", views_agenda.editable_keys(task, LEADER))
        self.assertNotIn("resp_id", views_agenda.editable_keys(task, EMP1))
        self.assertNotIn("extra", views_agenda.editable_keys(task, EMP1))
        self.assertEqual(views_agenda.editable_keys(task | {"resp_id": "OTRA"}, EMP1), set())

    def test_moving_a_meeting_keeps_its_length_and_checks_the_hour(self):
        row = {"inicio": "2026-12-22", "hora": "10:00", "inicio_iso": "2026-12-22T10:00", "fin_iso": "2026-12-22T10:45"}
        self.assertEqual(views_agenda.event_changes(row, {"hora": "15:30"}), {"fecha_inicio_iso": "2026-12-22T15:30", "fecha_fin_iso": "2026-12-22T16:15"})
        with self.assertRaisesRegex(DataError, "HH:MM"):
            views_agenda.event_changes(row, {"hora": "25:00"})


class TaskScreenTests(unittest.TestCase):
    def open(self, role, state=None):
        app = AppTest.from_function(render_section, args=(role, "Tareas y agenda"), default_timeout=40)
        for key, value in (state or {}).items():
            app.session_state[key] = value
        app.run()
        app.sidebar.radio[0].set_value("Tareas y agenda").run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    @staticmethod
    def add(app, title, hour=None):
        next(t for t in app.text_input if t.label == "¿Qué hay que hacer?").set_value(title)
        if hour:
            next(t for t in app.get("time_input")).set_value(hour)
        next(b for b in app.button if b.label == "Agregar").click().run()
        assert not app.exception, [e.value for e in app.exception]
        return app.session_state["fake"].workbook()

    def test_one_line_creates_a_task_and_with_an_hour_a_meeting(self):
        book = self.add(self.open("empleado"), "Llamar a la ferretería")
        row = book["3_Tareas"][book["3_Tareas"]["titulo"] == "Llamar a la ferretería"].iloc[0]
        self.assertEqual((row["asignado_a_id"], row["estado"]), (EMP1["id"], "Pendiente"))
        book = self.add(self.open("empleado"), "Visita a la ferretería", time(15, 0))
        row = book["6_Calendario_Eventos"][book["6_Calendario_Eventos"]["titulo"] == "Visita a la ferretería"].iloc[0]
        self.assertTrue(str(row["fecha_inicio_iso"]).endswith("T15:00"))
        self.assertEqual(row["responsable_id"], EMP1["id"])

    def test_an_empty_title_creates_nothing(self):
        app = self.open("empleado")
        before = len(app.session_state["fake"].workbook()["3_Tareas"])
        self.assertEqual(len(self.add(app, "  ")["3_Tareas"]), before)

    def test_check_completes_the_task_in_one_click(self):
        app = self.open("empleado")
        next(b for b in app.button if str(b.key).startswith("ck_") and str(b.key).endswith("TSK-1")).click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        tasks = app.session_state["fake"].workbook()["3_Tareas"]
        self.assertEqual(tasks[tasks["tarea_id"] == "TSK-1"].iloc[0]["estado"], "Completada")

    def test_search_filters_by_title_and_responsible(self):
        both = rendered_text(self.open("lider"))
        self.assertIn("Tarea de Uno", both)
        self.assertIn("Tarea de Dos", both)
        only_one = rendered_text(self.open("lider", {"ag_search": "tarea de uno"}))
        self.assertIn("Tarea de Uno", only_one)
        self.assertNotIn("Tarea de Dos", only_one)

    def test_board_groups_tasks_by_state(self):
        text_ = rendered_text(self.open("lider", {"ag_view": "Tablero"}))
        self.assertIn("Tarea de Uno", text_)
        self.assertIn("Tarea de Dos", text_)

    def test_employee_sees_only_her_own_tasks(self):
        text_ = rendered_text(self.open("empleado", {"ag_done": True}))
        self.assertIn("Tarea de Uno", text_)
        self.assertNotIn("Tarea de Dos", text_)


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
