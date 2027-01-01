"""Calendario: ayuda visual de todo lo registrado en Ventas, por mes, semana o día. Aquí no se crea ni se edita nada."""
from html import escape

import streamlit as st

from sava_app import agenda, tables, theme
from sava_app.ui import today

CAL_MODES = ("Mes", "Semana", "Día")


def _cal_set(day):
    st.session_state["cal_cursor"] = day
    st.session_state["cal_goto"] = day


def _cal_move(delta):
    _cal_set(agenda.shift_cursor(st.session_state["cal_cursor"], st.session_state.get("cal_mode", "Mes"), delta))


def _cal_today():
    _cal_set(today())


def _cal_goto():
    st.session_state["cal_cursor"] = st.session_state["cal_goto"]


def calendar_view(ctx):
    st.session_state.setdefault("cal_cursor", today())
    st.session_state.setdefault("cal_goto", st.session_state["cal_cursor"])
    st.session_state.setdefault("cal_mode", "Mes")
    cursor, mode = st.session_state["cal_cursor"], st.session_state["cal_mode"]
    nav = st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", key="cal-nav")
    nav.button("", icon=":material/chevron_left:", key="cal_prev", on_click=_cal_move, args=(-1,), help="Anterior", type="tertiary")
    if mode == "Mes":
        title = agenda.month_title(cursor.year, cursor.month)
    elif mode == "Semana":
        monday = agenda.week_days(cursor)[0]
        title = f"Semana del {monday.day} de {agenda.MONTHS_ES[monday.month - 1]}"
    else:
        title = agenda.long_date(cursor)
    nav.markdown(f'<div class="sv-cal-title">{escape(title)}</div>', unsafe_allow_html=True, width=300)
    nav.button("", icon=":material/chevron_right:", key="cal_next", on_click=_cal_move, args=(1,), help="Siguiente", type="tertiary")
    tools = st.container(horizontal=True, horizontal_alignment="center", vertical_alignment="center", key="cal-tools")
    tools.radio("Vista", CAL_MODES, horizontal=True, key="cal_mode", label_visibility="collapsed", width="content")
    tools.button("Hoy", key="cal_today", on_click=_cal_today)
    filters = tools.popover("Filtros", icon=":material/filter_list:")
    with filters:
        shown = tables.pill_filter("Mostrar", list(agenda.KIND_LABELS.values()), key="cal_kinds", default=list(agenda.KIND_LABELS.values()))
        st.date_input("Ir a una fecha", key="cal_goto", on_change=_cal_goto, format="DD/MM/YYYY")
    wanted = {k for k, label in agenda.KIND_LABELS.items() if not shown or label in shown}
    start, end = agenda.view_range(cursor, mode)
    items = agenda.collect_items(ctx.data, start, end, wanted, today())
    by_day = agenda.group_by_day(items)
    with filters:
        st.markdown(agenda.legend_html(wanted), unsafe_allow_html=True)
    if mode == "Día":
        st.markdown(agenda.agenda_html(items, today(), "Día libre: no hay nada registrado."), unsafe_allow_html=True)
        return
    if mode == "Mes":
        st.markdown(agenda.month_html(cursor.year, cursor.month, by_day, today(), cursor), unsafe_allow_html=True)
    else:
        st.markdown(agenda.week_html(agenda.week_days(cursor), by_day, today(), cursor), unsafe_allow_html=True)
    for column, day in zip(st.columns(7), agenda.week_days(cursor)):
        column.button(f"{agenda.WEEKDAYS_SHORT[day.weekday()]} {day.day}", key=f"cal_day_{day.isoformat()}", on_click=_cal_set, args=(day,),
                      type="primary" if day == cursor else "secondary", use_container_width=True)
    count = len(by_day.get(cursor, []))
    theme.section(agenda.long_date(cursor), f"{count} {'elemento' if count == 1 else 'elementos'}")
    st.markdown(agenda.agenda_html(by_day.get(cursor, []), today(), "Día libre: no hay nada registrado."), unsafe_allow_html=True)
