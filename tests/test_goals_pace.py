"""Ritmo de las metas: días hábiles, estados, lo que falta por día y la proyección al cierre del mes."""
import unittest
from datetime import date

from sava_app import goals, payroll
from sava_app.demo import build_demo_workbook
from sava_app.data import append_unique


class BusinessDaysTests(unittest.TestCase):
    def test_december_2026_skips_weekends_and_fixed_holidays(self):
        # Diciembre 2026: 23 días de lunes a viernes, menos el 8 (martes) y el 25 (viernes) = 21.
        self.assertEqual(goals.business_days(date(2026, 12, 1), date(2026, 12, 31)), 21)
        # Del 10 al 31: 16 de lunes a viernes, menos el 25 = 15.
        self.assertEqual(goals.business_days(date(2026, 12, 10), date(2026, 12, 31)), 15)

    def test_empty_range(self):
        self.assertEqual(goals.business_days(date(2026, 12, 31), date(2026, 12, 1)), 0)

    def test_period_bounds_clamps_start_day(self):
        self.assertEqual(goals.period_bounds("2026-02", 40), (date(2026, 2, 28), date(2026, 2, 28)))
        self.assertEqual(goals.period_bounds("2026-12", 0), (date(2026, 12, 1), date(2026, 12, 31)))


class PaceTests(unittest.TestCase):
    def test_on_track_at_risk_and_behind(self):
        # 10 al 31 de dic.: 15 días hábiles. Al viernes 18 van 7 (10, 11, 14, 15, 16, 17, 18). Objetivo 15 -> esperado 7.
        today = date(2026, 12, 18)
        self.assertEqual(goals.pace(15, 7, "2026-12", today, 10)["estado"], goals.ON_TRACK)
        self.assertEqual(goals.pace(15, 5, "2026-12", today, 10)["estado"], goals.AT_RISK)
        self.assertEqual(goals.pace(15, 2, "2026-12", today, 10)["estado"], goals.BEHIND)
        self.assertEqual(goals.pace(15, 15, "2026-12", today, 10)["estado"], goals.DONE)

    def test_remaining_per_day_and_projection(self):
        result = goals.pace(25, 7, "2026-12", date(2026, 12, 18), 10)
        self.assertAlmostEqual(result["esperado"], 25 * 7 / 15)
        self.assertEqual(result["faltan"], 18)
        self.assertEqual(result["dias_restantes"], 9)  # 18, 21, 22, 23, 24, 28, 29, 30, 31 (el 25 es festivo)
        self.assertAlmostEqual(result["por_dia"], 2.0)
        self.assertAlmostEqual(result["proyeccion"], 15.0)

    def test_before_start_is_not_started(self):
        result = goals.pace(25, 0, "2026-12", date(2026, 12, 5), 10)
        self.assertEqual(result["estado"], goals.NOT_STARTED)
        self.assertIsNone(result["proyeccion"])

    def test_month_over(self):
        result = goals.pace(10, 4, "2026-11", date(2026, 12, 2))
        self.assertEqual(result["dias_restantes"], 0)
        self.assertEqual(result["por_dia"], 0.0)
        self.assertEqual(goals.next_step_text({"Ritmo": result["estado"], "Faltan": result["faltan"], "Días restantes": 0,
                                               "Indicador": "Contactos", "Objetivo": 10, "Logrado": 4}), "Faltaron 6")

    def test_zero_target_never_divides_by_zero(self):
        result = goals.pace(0, 0, "2026-12", date(2026, 12, 18))
        self.assertIn(result["estado"], (goals.ON_TRACK, goals.NOT_STARTED))


class TextTests(unittest.TestCase):
    def test_next_step_counts_round_up_and_money_is_cop(self):
        row = {"Ritmo": goals.AT_RISK, "Faltan": 12, "Por día": 1.2, "Días restantes": 10, "Indicador": "Contactos", "Objetivo": 25, "Logrado": 13}
        self.assertEqual(goals.next_step_text(row), "Faltan 12 · 2 por día hábil")
        money = {"Ritmo": goals.BEHIND, "Faltan": 1500000, "Por día": 150000, "Días restantes": 10, "Indicador": "Ventas (COP)",
                 "Objetivo": 4000000, "Logrado": 2500000}
        self.assertEqual(goals.next_step_text(money), "Faltan $ 1.500.000 · $ 150.000 por día hábil")

    def test_projection_text(self):
        row = {"Ritmo": goals.AT_RISK, "Proyección": 15.0, "Objetivo": 25, "Indicador": "Contactos"}
        self.assertEqual(goals.projection_text(row), "Al ritmo actual: 15 de 25")
        self.assertEqual(goals.projection_text({**row, "Ritmo": goals.DONE}), "")

    def test_summary_and_attention_order(self):
        rows = [{"Ritmo": goals.ON_TRACK}, {"Ritmo": goals.AT_RISK, "Por día": 1}, {"Ritmo": goals.BEHIND, "Por día": 3},
                {"Ritmo": goals.BEHIND, "Por día": 5}]
        self.assertEqual(goals.summary(rows)[goals.BEHIND], 2)
        flagged = goals.attention(rows, limit=3)
        self.assertEqual([r["Por día"] for r in flagged], [5, 3, 1])


class GoalProgressIntegrationTests(unittest.TestCase):
    def test_goal_progress_carries_pace_and_reads_start_day_parameter(self):
        wb = build_demo_workbook()
        period = sorted({str(p) for p in wb["9_Metas"]["periodo"]})[0]
        year, month = (int(x) for x in period.split("-"))
        today = date(year, month, 20)
        rows = payroll.goal_progress(wb, period, today=today)
        self.assertTrue(rows)
        for row in rows:
            self.assertIn(row["Ritmo"], goals.STATUS_ORDER)
            self.assertIn("Por día", row)
        wb["0_Parametros"] = append_unique(wb["0_Parametros"], "clave", {"clave": payroll.goal_start_key(period), "valor": "25", "descripcion": ""})
        later = payroll.goal_progress(wb, period, today=today)
        self.assertTrue(all(r["Ritmo"] in (goals.NOT_STARTED, goals.DONE) for r in later))


if __name__ == "__main__":
    unittest.main()
