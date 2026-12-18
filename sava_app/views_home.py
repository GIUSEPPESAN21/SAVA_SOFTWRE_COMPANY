"""Inicio: Centro de mando (perfil maestro) y Mi día (equipo), más el buscador global."""
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from sava_app import editors, agenda, auth, dialogs, insights, ledger, rules, tables, theme
from sava_app import goals as goal_rules
from sava_app.schema import COT, text, to_number
from sava_app.ui import view_switch, cop, kpi_row, long_date, period_label, person_name, today


def greeting(user):
    hour = datetime.now(COT).hour
    salute = "Buenos días" if hour < 12 else "Buenas tardes" if hour < 19 else "Buenas noches"
    return f"{salute}, {user['nombre'].split()[0] if user['nombre'] else ''}"


def quick_actions(ctx):
    """Atajos de un clic: abren el diálogo correspondiente con valores inteligentes ya puestos."""
    leader = auth.is_leader(ctx.user)
    columns = list(st.columns(5 if leader else 3, gap="small"))
    if leader and columns.pop(0).button(":material/point_of_sale: Nueva venta", type="primary", key="qa_sale", use_container_width=True):
        dialogs.sale_dialog(ctx)
    if columns[0].button(":material/person_add: Nuevo prospecto", type="secondary" if leader else "primary", key="qa_prospect", use_container_width=True):
        dialogs.prospect_wizard(ctx)
    if columns[1].button(":material/add_task: Nueva tarea", key="qa_task", use_container_width=True):
        dialogs.task_dialog(ctx)
    if columns[2].button(":material/event: Agendar reunión", key="qa_event", use_container_width=True):
        dialogs.event_dialog(ctx)
    if leader and columns[3].button(":material/payments: Registrar pago", key="qa_pay", use_container_width=True):
        dialogs.payment_dialog(ctx)


def _funnel(ctx):
    counts = insights.funnel(ctx.data["2_Clientes_Ventas"])
    rows = [(stage, reached, pct, theme.TONES[tables.STAGE_TONES.get(stage, "info")][3]) for stage, reached, pct in insights.conversion(counts)]
    st.markdown(theme.funnel_html(rows), unsafe_allow_html=True)
    st.caption("Cuántas ventas llegaron a cada etapa (o más lejos) y qué porcentaje pasó desde la etapa anterior.")


def _team_tabs(ctx, parameters):
    data = ctx.data
    view_team_view = view_switch(["Avance del equipo", "Horas del mes"], "team_view")
    if view_team_view == "Avance del equipo":
        progress = rules.personal_progress(data["3_Tareas"], data["1_Usuarios"])
        tables.rich_table([{"key": "Persona", "label": "Persona", "kind": "person"}, {"key": "Tareas", "label": "Tareas", "kind": "number"},
                           {"key": "Abiertas", "label": "Abiertas", "kind": "number"}, {"key": "Avance promedio", "label": "Avance promedio", "kind": "progress"}],
                          progress, empty=("Aún no hay tareas asignadas", ""), icon="✅")
    if view_team_view == "Horas del mes":
        usage = rules.hours_usage(data["3_Tareas"], data["1_Usuarios"], parameters, today().strftime("%Y-%m"))
        rows = [dict(r, uso=round(100 * r["Horas del mes"] / r["Horas base"]) if r["Horas base"] else 0) for r in usage]
        tables.rich_table([{"key": "Persona", "label": "Persona", "kind": "person"}, {"key": "Horas del mes", "label": "Horas del mes", "kind": "number"},
                           {"key": "Horas base", "label": "Horas base", "kind": "number"},
                           {"key": "uso", "label": "Uso del cupo", "kind": "progress", "tone": "warning"}],
                          rows, empty=("Aún no hay horas registradas este mes", ""), icon="⏱️")


def command_center(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    parameters = rules.read_parameters(data["0_Parametros"])
    period = live.get("periodo", insights.current_period(today()))
    theme.hero("Centro de mando · perfil maestro", greeting(user),
               "Así va SAVA hoy: ventas frente a la meta, reparto del mes, embudo, agenda y equipo.",
               (long_date(today()), period_label(period)))
    quick_actions(ctx)
    money = ledger.money_summary(data, today())
    theme.stat_strip([("Dinero recibido hoy", cop(money["hoy"]), ""), ("Recibido esta semana", cop(money["semana"]), ""),
                      ("Recibido este mes", cop(money["mes"]), ""), ("Por cobrar", cop(money["por_cobrar"]), "")])

    summary = (live.get("liquidacion") or {}).get("resumen", {})
    goal = to_number(parameters.get("meta.ventas_mes_cop")) or 0
    sales_now = summary.get("ventas_pago_unico_cop", 0)
    deltas = insights.kpi_deltas(data, period)
    kpi_row([
        ("Ventas del mes (pago único)", cop(sales_now), deltas.get("ventas", (0, None))[1] or (f"{round(100 * sales_now / goal)} % de la meta" if goal else None)),
        ("Cierres del mes", live["cierres"], deltas.get("cierres", (0, None))[1] or f"meta {parameters.get('meta.cierres_mes', '—')}"),
        ("SAVA Care (MRR)", cop(insights.care_mrr(data["2_Clientes_Ventas"])), None),
        ("Joseph (75 %)", cop(summary.get("joseph_cop", 0)), None),
    ])
    if goal:
        st.progress(min(sales_now / goal, 1.0), text=f"Meta del mes: {cop(goal)}")
    if summary.get("anticipo_cop"):
        if summary.get("por_recuperar_cop"):
            theme.alert_card("info", f"Honorarios del mes pagados por Joseph: con las ventas recupera {cop(summary['recuperado_cop'])}; "
                             f"faltan {cop(summary['por_recuperar_cop'])}.", "Se recupera con cada venta")
    elif summary.get("falta_cop"):
        theme.alert_card("warning", f"Lo recibido este mes aún no cubre el pago al equipo: faltan {cop(summary['falta_cop'])}.",
                         "Cada venta marcada en Tareas → Metas → «Meta de la empresa» muestra cuánto falta.")

    alerts = insights.smart_alerts(data, parameters, today())
    if live.get("error"):
        alerts.insert(0, ("info", "Para ver comisiones, bono y reserva del mes: Administración → Parámetros → cargar parámetros base.", ""))
    view_cc_view = view_switch(["Hoy", "Ventas y metas", "Equipo y actividad"], "cc_view")
    if view_cc_view == "Hoy":
        left, right = st.columns([3, 2])
        with left:
            theme.section("Requiere tu atención", f"{len(alerts)} {'alerta' if len(alerts) == 1 else 'alertas'}, de mayor a menor gravedad" if alerts else "")
            if not alerts:
                theme.alert_card("success", "Todo en orden: no hay cuellos de botella ni pendientes urgentes.")
            for level, message, sub in alerts[:5]:
                theme.alert_card(level, message, sub)
            if len(alerts) > 5:
                with st.expander(f"Ver {len(alerts) - 5} {'alerta' if len(alerts) - 5 == 1 else 'alertas'} más"):
                    for level, message, sub in alerts[5:]:
                        theme.alert_card(level, message, sub)
        with right:
            _upcoming(ctx, days=7, title="Agenda de la semana")
    history = insights.revenue_history(data, period, 6)
    if view_cc_view == "Ventas y metas":
        left, right = st.columns([3, 2])
        with left:
            theme.section("Embudo de ventas", "ventas que llegaron a cada etapa")
            _funnel(ctx)
        with right:
            theme.section("Evolución de ventas", "pago único por mes")
            if sum(1 for _, value in history if value) >= 2:
                st.bar_chart(pd.DataFrame({"Ventas (COP)": [v for _, v in history]}, index=[p for p, _ in history]), color="#1E3660")
            else:
                st.caption("La gráfica aparece cuando haya al menos dos meses con ventas.")
        theme.section("Metas del equipo", "edita objetivos y avances aquí mismo")
        _goal_focus(live.get("metas", []))
        editors.goals_editor(ctx, live.get("metas", []), "goals_home")
    if view_cc_view == "Equipo y actividad":
        left, right = st.columns([5, 3])
        with left:
            theme.section("Equipo", "tareas y horas")
            _team_tabs(ctx, parameters)
        with right:
            theme.section("Actividad reciente", "lo último que pasó")
            _activity(ctx)


def _goal_focus(goals, mine=False):
    """Conteo de metas por ritmo y, si hay alguna atrasada o en riesgo, la que más pide acción hoy."""
    strip = tables.goal_status_html(goals)
    if strip:
        st.markdown(strip, unsafe_allow_html=True)
    for row in goal_rules.attention(goals, limit=1 if mine else 2):
        who = "" if mine else f"{row.get('Persona', '')}: "
        level = "error" if row["Ritmo"] == goal_rules.BEHIND else "warning"
        theme.alert_card(level, f"{who}{row['Indicador']} {row['Ritmo'].lower()}", goal_rules.next_step_text(row) + (
            f". {goal_rules.projection_text(row)}" if goal_rules.projection_text(row) else ""))


def _activity(ctx):
    items = insights.recent_activity(ctx.data, 8)
    if items:
        st.markdown(theme.timeline_html(items), unsafe_allow_html=True)
    else:
        theme.empty_state("Todavía no hay actividad", "", "🕘")


def my_day(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    theme.hero("Mi día", greeting(user), "Tus tareas, tus metas y tu pago estimado, en un solo lugar.",
               (long_date(today()), period_label(live.get('periodo', '')), user.get("area") or "Equipo SAVA"))
    quick_actions(ctx)
    overdue, due_today, upcoming = insights.tasks_due(data["3_Tareas"], user["id"], today())
    own_row = (live.get("liquidacion") or {}).get("filas", [])
    kpi_row([
        ("Vencidas", len(overdue), None), ("Para hoy", len(due_today), None), ("Próximos 7 días", len(upcoming), None),
        ("Mi pago estimado del mes", cop(own_row[0]["total_cop"]) if own_row else "—", None),
    ])
    if overdue:
        theme.alert_card("error" if len(overdue) >= 3 else "warning", f"Tienes {len(overdue)} {'tarea vencida' if len(overdue) == 1 else 'tareas vencidas'}", "Ábrelas en Tareas y metas y actualiza su etapa.")
    theme.alert_card("info", "Tu comisión: 10 % de cada programa o Setup que vendas, más 5 % de bono por todo lo que venda el equipo "
                     "y tu parte del 50 % de cada SAVA NFC. El detalle está en Mi cuenta.")
    badges = insights.achievements(data, user["id"], live["periodo"], today())
    if badges:
        st.markdown("  ".join(f"**{insights.BADGES[k][0]}** ({v})" for k, v in badges.items()))
    left, right = st.columns([3, 2])
    with left:
        for label, rows in (("Vencidas", overdue), ("Para hoy", due_today), ("Próximos 7 días", upcoming)):
            if rows:
                theme.section(label, f"{len(rows)} {'tarea' if len(rows) == 1 else 'tareas'}")
                tables.rich_table([{"key": "t", "label": "Tarea", "kind": "stack", "width": "46%"},
                                   {"key": "v", "label": "Vence", "kind": "due", "width": "16%"},
                                   {"key": "p", "label": "Prioridad", "kind": "pill", "tones": theme.PRIORITY_TONES, "width": "18%"},
                                   {"key": "e", "label": "Etapa", "kind": "pill", "tones": theme.STATE_TONES, "width": "20%"}],
                                  [{"t": text(t["titulo"]), "v": text(t["fecha_limite"]), "p": text(t["prioridad"]), "e": text(t["estado"]),
                                    "estado": text(t["estado"]), "late": label == "Vencidas", "due_today": label == "Para hoy"} for t in rows])
        if not (overdue or due_today or upcoming):
            theme.section("Mis tareas", "próximos 7 días")
            theme.empty_state("Sin tareas pendientes", "Disfruta el día o crea una tarea con «Nueva tarea».", "🎉")
        goals = live.get("metas", [])
        if goals:
            theme.section("Mis metas del mes", "ritmo calculado con los días hábiles que quedan")
            _goal_focus(goals, mine=True)
            tables.goal_table(goals, with_person=False)
    with right:
        _upcoming(ctx, days=7, title="Mi agenda")
    if own_row:
        row = own_row[0]
        with st.expander("Detalle de mi liquidación del mes"):
            st.write(f"Honorarios {cop(row['honorarios_cop'])} · Comisión {cop(row['comision_cop'])} · "
                     f"Bono de equipo {cop(row['bono_equipo_cop'])} · Horas extra {cop(row['horas_extra_cop'])}")
            st.caption("Estimado con los pagos recibidos hasta hoy; se paga con los honorarios del último día hábil del mes.")


def _upcoming(ctx, days=7, title="Próximos eventos"):
    """Agenda compacta de los próximos días: reuniones, vencimientos de tareas y cierres que la persona puede ver."""
    theme.section(title, f"próximos {days} días")
    start = today()
    items = agenda.collect_items(ctx.data, start, start + timedelta(days=days), today=start)
    st.markdown(agenda.agenda_html(items[:8], start, "No hay reuniones ni vencimientos próximos."), unsafe_allow_html=True)
    if len(items) > 8:
        st.caption(f"+{len(items) - 8} más en Calendario.")


def search_results(ctx, query):
    """Búsqueda global sobre lo que la persona puede ver (los datos ya vienen filtrados por rol)."""
    needle, data = query.strip().lower(), ctx.data
    if len(needle) < 2:
        return {}
    found = {}

    def hits(frame, columns, label):
        rows = [r for _, r in frame.iterrows() if any(needle in text(r[c]).lower() for c in columns)]
        if rows:
            found[label] = rows
    hits(data["3_Tareas"], ["titulo", "descripcion"], "Tareas")
    hits(data["2_Clientes_Ventas"], ["empresa_nombre", "ciudad"] + (["contacto_nombre"] if auth.is_leader(ctx.user) else []), "Ventas")
    hits(data["4_Documentos_Venta"], ["nombre_archivo", "tipo_documento"], "Documentos")
    hits(data["6_Calendario_Eventos"], ["titulo"], "Reuniones")
    return found


def render_search(ctx, query):
    results = search_results(ctx, query)
    with st.expander(f"Resultados de «{query}»", expanded=True):
        if not results:
            st.caption("Sin resultados (o no tienes acceso a lo que buscas).")
        for label, rows in results.items():
            st.markdown(f"**{label}**")
            for row in rows[:8]:
                if label == "Tareas":
                    st.write(f"• {text(row['titulo'])} — {text(row['estado'])} · {person_name(ctx.data['1_Usuarios'], row['asignado_a_id'])}")
                elif label == "Ventas":
                    st.write(f"• {text(row['empresa_nombre'])} — {text(row['etapa_embudo'])}")
                elif label == "Documentos":
                    st.write(f"• {text(row['nombre_archivo'])} ({text(row['tipo_documento'])})")
                else:
                    st.write(f"• {text(row['titulo'])} — {text(row['fecha_inicio_iso'])}")
