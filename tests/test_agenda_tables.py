"""Calendario (lógica pura y pantalla), tabla rica en HTML y componentes del tema. Todo offline."""
import unittest
from datetime import date

from streamlit.testing.v1 import AppTest

from sava_app import agenda, insights, tables, theme
from support import sample_workbook
from test_startup_and_views import rendered_text
from test_master_features import december_store

DEC3 = date(2026, 12, 3)  # fecha de los eventos de ejemplo de tests/support.py


class CalendarLogicTests(unittest.TestCase):
    def test_month_grid_starts_on_monday_and_covers_the_month(self):
        weeks = agenda.month_weeks(2026, 12)
        self.assertTrue(all(len(week) == 7 and week[0].weekday() == 0 for week in weeks))
        days = [day for week in weeks for day in week]
        self.assertIn(date(2026, 12, 1), days)
        self.assertIn(date(2026, 12, 31), days)
        self.assertEqual(len(days), len(set(days)))

    def test_navigation_wraps_years_and_clamps_the_day(self):
        self.assertEqual(agenda.shift_month(2026, 12, 1), (2027, 1))
        self.assertEqual(agenda.shift_month(2026, 1, -1), (2025, 12))
        self.assertEqual(agenda.shift_cursor(date(2026, 1, 31), "Mes", 1), date(2026, 2, 28))
        self.assertEqual(agenda.shift_cursor(date(2026, 12, 3), "Semana", 1), date(2026, 12, 10))
        self.assertEqual(agenda.shift_cursor(date(2026, 12, 3), "Agenda", -1), date(2026, 11, 3))
        self.assertEqual(agenda.view_range(DEC3, "Semana"), (date(2026, 11, 30), date(2026, 12, 6)))
        start, end = agenda.view_range(DEC3, "Agenda")
        self.assertEqual((end - start).days, 29)

    def test_items_combine_meetings_task_deadlines_and_closings(self):
        workbook = december_store()[0].workbook()
        items = agenda.collect_items(workbook, date(2026, 12, 1), date(2026, 12, 31), today=date(2026, 12, 20))
        kinds = {item["kind"] for item in items}
        self.assertIn(agenda.KIND_CLOSE, kinds)
        self.assertEqual(items, sorted(items, key=lambda i: (i["date"], i["time"] or "99:99", i["title"])))
        only_close = agenda.collect_items(workbook, date(2026, 12, 1), date(2026, 12, 31), kinds={agenda.KIND_CLOSE}, today=date(2026, 12, 20))
        self.assertTrue(only_close and all(i["kind"] == agenda.KIND_CLOSE for i in only_close))
        self.assertEqual(agenda.collect_items(workbook, date(2030, 1, 1), date(2030, 1, 31), today=date(2026, 12, 20)), [])

    def test_pending_items_are_never_red_completed_ones_are_hidden_and_cancelled_meetings_are_grey(self):
        workbook = sample_workbook()
        tasks = workbook["3_Tareas"].copy().astype(object)
        tasks.loc[0, "fecha_limite"], tasks.loc[0, "estado"] = "2026-12-01", "En progreso"
        tasks.loc[1, "fecha_limite"], tasks.loc[1, "estado"] = "2026-12-02", "Completada"
        workbook["3_Tareas"] = tasks
        events = workbook["6_Calendario_Eventos"].copy().astype(object)
        events.loc[0, "estado"] = "Cancelada"
        workbook["6_Calendario_Eventos"] = events
        items = agenda.collect_items(workbook, date(2026, 12, 1), date(2026, 12, 31), today=date(2026, 12, 10))
        by_id = {i["id"]: i for i in items}
        self.assertEqual(by_id[str(tasks.loc[0, "tarea_id"])]["tone"], "warning")  # ayuda visual: sin alarmas de atraso
        self.assertNotIn(str(tasks.loc[1, "tarea_id"]), by_id)
        self.assertEqual(by_id[str(events.loc[0, "evento_id"])]["tone"], "neutral")

    def test_html_escapes_titles_and_marks_today_selection_and_overflow(self):
        workbook = sample_workbook()
        events = workbook["6_Calendario_Eventos"].copy().astype(object)
        events.loc[0, "titulo"] = '<script>alert("x")</script>'
        workbook["6_Calendario_Eventos"] = events
        items = agenda.collect_items(workbook, date(2026, 12, 1), date(2026, 12, 31), today=DEC3)
        by_day = agenda.group_by_day(items)
        month = agenda.month_html(2026, 12, by_day, DEC3, DEC3, limit=1)
        self.assertNotIn("<script>", month)
        self.assertIn("&lt;script&gt;", agenda.agenda_html(items, DEC3) + month)
        self.assertIn("today", month)
        self.assertIn("sel", month)
        self.assertIn("más</span>", month)  # hay más de un elemento ese día y el límite es 1
        self.assertIn("No hay nada", agenda.agenda_html([], DEC3, "No hay nada."))
        self.assertIn("Lun 30", agenda.week_html(agenda.week_days(DEC3), by_day, DEC3, DEC3))

    def test_long_dates_in_spanish(self):
        self.assertEqual(agenda.long_date(date(2026, 12, 3)), "Jueves 3 de diciembre de 2026")
        self.assertEqual(agenda.month_title(2026, 12), "Diciembre 2026")


class RichTableTests(unittest.TestCase):
    COLUMNS = [{"key": "n", "label": "Nombre", "kind": "person"}, {"key": "e", "label": "Estado", "kind": "pill", "tones": {"Activo": "success"}},
               {"key": "m", "label": "Monto", "kind": "money"}, {"key": "p", "label": "Avance", "kind": "progress"}, {"key": "d", "label": "Fecha", "kind": "date"}]

    def test_cells_are_formatted_and_user_text_is_escaped(self):
        html = tables.rich_table_html(self.COLUMNS, [{"n": '<img src=x onerror=alert(1)>', "e": "Activo", "m": 1350000, "p": 140, "d": "2026-11-20"}])
        self.assertNotIn("<img", html)
        self.assertIn("&lt;img", html)
        for expected in ("$ 1.350.000", "20 nov 2026", "100%", "#14532D"):  # progreso acotado a 100 % y tono «success» de la pastilla
            self.assertIn(expected, html)

    def test_empty_values_become_dashes_and_unknown_tones_are_neutral(self):
        html = tables.rich_table_html(self.COLUMNS, [{"n": "", "e": "Raro", "m": None, "p": None, "d": ""}])
        self.assertGreaterEqual(html.count("—"), 4)
        self.assertIn("#475569", html)  # tono neutro por defecto

    def test_formatting_helpers(self):
        self.assertEqual(tables.money_text(-5000), "$ -5.000")
        self.assertEqual(tables.money_text("x"), "—")
        self.assertEqual(tables.date_text("no es fecha"), "—")
        self.assertEqual(tables.date_text(date(2026, 1, 5)), "5 ene 2026")

    def test_row_limit(self):
        rows = [{"n": f"P{i}", "e": "Activo", "m": 1, "p": 1, "d": ""} for i in range(10)]
        self.assertEqual(tables.rich_table_html(self.COLUMNS, rows, limit=3).count("<tr>"), 1 + 3)  # encabezado + 3 filas

    def test_stack_and_due_escape_and_mark_overdue_rows(self):
        columns = [{"key": "t", "label": "Tarea", "kind": "stack", "extra": "detalle"},
                   {"key": "v", "label": "Vence", "kind": "due"}]
        html = tables.rich_table_html(columns, [{"t": "Lista <b>15</b>", "detalle": "<img>", "v": "2026-12-11", "late": True, "estado": "Pendiente"}])
        self.assertNotIn("<b>", html)
        self.assertNotIn("<img>", html)
        self.assertIn("&lt;b&gt;", html)
        self.assertIn("is-late", html)
        self.assertIn("due-late", html)
        self.assertIn("colgroup", html)


class ThemeComponentTests(unittest.TestCase):
    def test_pill_funnel_and_timeline_escape_text(self):
        self.assertNotIn("<b>", theme.pill_html("<b>x</b>", "danger"))
        funnel = theme.funnel_html([("Etapa <i>", 4, None, "#123456"), ("Siguiente", 2, 50, "#654321")])
        self.assertNotIn("<i>", funnel)
        self.assertIn("50% de la anterior", funnel)
        self.assertNotIn("<u>", theme.timeline_html([("hoy", "<u>hizo algo</u>", "Ana")]))
        self.assertIn("&lt;u&gt;", theme.timeline_html([("hoy", "<u>hizo algo</u>", "Ana")]))

    def test_bar_is_clamped_and_avatar_is_stable(self):
        self.assertIn("width:100%", theme.bar_html(250))
        self.assertIn("width:0%", theme.bar_html(-5))
        self.assertEqual(theme.avatar_color("Ana"), theme.avatar_color("Ana"))
        self.assertEqual(theme.initials("ana maría pérez"), "AM")


class InsightsExtrasTests(unittest.TestCase):
    def test_recent_activity_and_revenue_history(self):
        fake, _ = december_store()
        workbook = fake.workbook()
        history = insights.revenue_history(workbook, "2026-12", 3)
        self.assertEqual(history[-1], ("2026-12", 6_850_000.0))
        self.assertEqual([p for p, _ in history], sorted(p for p, _ in history))
        self.assertLessEqual(len(insights.recent_activity(workbook, 3)), 3)


def render_calendar(role_key):
    import streamlit as st
    from sava_app.auth import is_leader, scope_workbook
    from sava_app.config import AppConfig
    from sava_app.insights import compute_live
    from sava_app.schema import workbook_warnings
    from sava_app.ui import Context
    from sava_app.views import render_app
    from support import EMP1, LEADER, FakeGitHub, make_store, serialized_sample

    if "fake" not in st.session_state:
        st.session_state["fake"] = FakeGitHub(serialized_sample())
    store = make_store(st.session_state["fake"])
    user = LEADER if role_key == "lider" else EMP1
    config = AppConfig("t" * 30, "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE", "rama-de-prueba", "data/sava_company.xlsx", "a@example.test")
    raw = store.load()
    context = Context(store=store, user=user, data=scope_workbook(raw, user), config=config, invalidate=lambda: None,
                      warnings=workbook_warnings(raw) if is_leader(user) else [], live=compute_live(raw, user))
    render_app(context, lambda: None)


class SalesOnCalendarTests(unittest.TestCase):
    def test_new_sales_and_payments_show_on_their_day_and_lost_ones_do_not(self):
        workbook = december_store()[0].workbook()
        sales = workbook["2_Clientes_Ventas"].copy().astype(object)
        sales["fecha_creacion"] = "2026-12-10"
        sales.loc[0, "etapa_sava"] = "Perdido"
        workbook["2_Clientes_Ventas"] = sales
        payments = workbook["8_Pagos"].copy().astype(object)
        payments["fecha_pago"], payments["monto_cop"] = "2026-12-11", 90000
        workbook["8_Pagos"] = payments
        items = agenda.collect_items(workbook, date(2026, 12, 1), date(2026, 12, 31), today=date(2026, 12, 20))
        new = [i for i in items if i["kind"] == agenda.KIND_SALE]
        paid = [i for i in items if i["kind"] == agenda.KIND_PAY]
        self.assertEqual(len(new), len(sales) - 1)  # la venta perdida no aparece
        self.assertEqual({i["date"] for i in new}, {date(2026, 12, 10)})
        self.assertEqual(len(paid), len(payments))
        self.assertTrue(all(i["title"].startswith("Pago $ 90.000") for i in paid))


class CalendarScreenTests(unittest.TestCase):
    def open(self, role, mode="Mes", cursor=DEC3):
        app = AppTest.from_function(render_calendar, args=(role,), default_timeout=40)
        app.session_state["cal_cursor"], app.session_state["cal_goto"], app.session_state["cal_mode"] = cursor, cursor, mode
        app.run()
        app.sidebar.radio[0].set_value("Calendario").run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        return app

    def test_month_view_shows_the_month_with_events_and_the_selected_day_agenda(self):
        text_ = rendered_text(self.open("lider"))
        self.assertIn("Diciembre 2026", text_)
        self.assertIn("Sesión de equipo", text_)       # evento del 3 de dic en la rejilla y en la agenda del día
        self.assertIn("Jueves 3 de diciembre de 2026", text_)

    def test_navigation_buttons_move_the_month_and_back_to_today(self):
        app = self.open("lider")
        app.button(key="cal_next").click().run()
        self.assertFalse(app.exception, [e.value for e in app.exception])
        self.assertIn("Enero 2027", rendered_text(app))
        app.button(key="cal_prev").click().run()
        app.button(key="cal_prev").click().run()
        self.assertIn("Noviembre 2026", rendered_text(app))
        app.button(key="cal_today").click().run()
        self.assertEqual(app.session_state["cal_cursor"], agenda_today())

    def test_week_and_day_views_render_and_day_strip_selects_a_day(self):
        for mode in ("Semana", "Día"):
            with self.subTest(mode=mode):
                text_ = rendered_text(self.open("lider", mode))
                self.assertIn("Sesión de equipo", text_)
        app = self.open("lider")
        app.button(key="cal_day_2026-12-04").click().run()
        self.assertEqual(app.session_state["cal_cursor"], date(2026, 12, 4))
        self.assertIn("Viernes 4 de diciembre de 2026", rendered_text(app))

    def test_employee_calendar_never_shows_other_peoples_private_meetings(self):
        text_ = rendered_text(self.open("empleado"))
        self.assertIn("Privada de Uno", text_)
        self.assertNotIn("Privada de Dos", text_)
        self.assertNotIn("Diagnóstico Dos", text_)


    def test_calendar_is_only_a_visual_aid(self):
        app = self.open("lider")
        labels = " ".join(b.label for b in app.button)
        for word in ("Nueva", "Agregar", "Guardar", "Completar"):
            self.assertNotIn(word, labels)
        self.assertEqual([t.label for t in app.text_input], ["Buscar"])  # solo el buscador del menú
        self.assertNotIn("Tareas y agenda", app.sidebar.radio[0].options)


def agenda_today():
    from sava_app.ui import today
    return today()


if __name__ == "__main__":
    unittest.main()
