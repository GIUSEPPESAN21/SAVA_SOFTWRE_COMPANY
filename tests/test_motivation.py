"""Mensaje del día: 20 por grupo, uno por fecha, y el grupo cambia cada tres meses."""
from datetime import date, timedelta

from sava_app import motivation as m


def test_every_set_has_twenty_short_distinct_messages():
    everything = [message for group in m.SETS for message in group]
    assert all(len(group) == 20 for group in m.SETS)
    assert len(set(everything)) == len(everything)
    assert max(map(len, everything)) <= 75


def test_one_message_per_day_and_the_twenty_repeat():
    days = [m.START + timedelta(days=n) for n in range(40)]
    shown = [m.message_for(day) for day in days]
    assert set(shown[:20]) == set(m.SETS[0])
    assert shown[:20] == shown[20:]


def test_the_set_changes_every_three_months_and_comes_back_after_a_year():
    assert m.message_for(date(2027, 3, 21)) in m.SETS[0]
    assert m.message_for(date(2027, 3, 22)) in m.SETS[1]
    assert m.message_for(date(2027, 6, 22)) in m.SETS[2]
    assert m.message_for(date(2027, 9, 22)) in m.SETS[3]
    assert m.message_for(date(2027, 12, 22)) in m.SETS[0]
