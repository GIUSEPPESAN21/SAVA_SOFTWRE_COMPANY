"""Inicio: Centro de mando (perfil maestro) y Mi día (equipo), más el buscador global."""
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from sava_app import editors, agenda, auth, dialogs, insights, ledger, rules, tables, theme
from sava_app import goals as goal_rules
from sava_app.schema import COT, shown, text, to_number
from sava_app.ui import view_switch, cop, kpi_row, long_date, person_name, today


def greeting(user):
    hour = datetime.now(COT).hour
    salute = "Buenos días" if hour < 12 else "Buenas tardes" if hour < 19 else "Buenas noches"
    return f"{salute}, {user['nombre'].split()[0] if user['nombre'] else ''}"


def quick_actions(ctx):
    """Lo que más se hace, a un clic."""
    leader = auth.is_leader(ctx.user)
    specs = [(":material/point_of_sale: Nueva venta", "qa_sale", dialogs.sale_dialog)] if leader else []
    specs += [(":material/person_add: Nuevo prospecto", "qa_prospect", dialogs.prospect_wizard), (":material/add_task: Nueva tarea o reunión", "qa_task", dialogs.activity_dialog)]
    specs += [(":material/payments: Registrar pago", "qa_pay", dialogs.payment_dialog)] if leader else []
    slots = st.container(key="quickacts").columns(len(specs), gap="small")
    for n, (slot, (label, key, dialog)) in enumerate(zip(slots, specs)):
        if slot.button(label, type="secondary" if n else "primary", key=key, use_container_width=True):
            dialog(ctx)


def _funnel(ctx):
    counts = insights.funnel(ctx.data["2_Clientes_Ventas"])
    rows = [(shown(stage), reached, pct, theme.TONES[tables.STAGE_TONES.get(stage, "info")][3]) for stage, reached, pct in insights.conversion(counts)]
    st.markdown(theme.funnel_html(rows), unsafe_allow_html=True)
    st.caption("Cuántas ventas llegaron a cada etapa (o más lejos) y qué porcentaje pasó desde la etapa anterior.")


def _team(ctx, parameters):
    """Una sola tabla del equipo: tareas, avance y horas del mes."""
    data = ctx.data
    hours = {r["Persona"]: r for r in rules.hours_usage(data["3_Tareas"], data["1_Usuarios"], parameters, today().strftime("%Y-%m"))}
    rows = []
    for r in rules.personal_progress(data["3_Tareas"], data["1_Usuarios"]):
        used = hours.get(r["Persona"], {})
        rows.append(r | {"horas": f"{used.get('Horas del mes', 0):g} de {used.get('Horas base', 0):g} h" if used.get("Horas base") else f"{used.get('Horas del mes', 0):g} h"})
    tables.rich_table([{"key": "Persona", "label": "Persona", "kind": "person"}, {"key": "Tareas", "label": "Tareas", "kind": "number"},
                       {"key": "Abiertas", "label": "Abiertas", "kind": "number"}, {"key": "Avance promedio", "label": "Avance", "kind": "progress"},
                       {"key": "horas", "label": "Horas del mes"}], rows, empty=("Aún no hay tareas asignadas", ""), icon="task_alt")


def command_center(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    parameters = rules.read_parameters(data["0_Parametros"])
    period = live.get("periodo", insights.current_period(today()))
    theme.hero(greeting(user), (long_date(today()),))
    quick_actions(ctx)
    money = ledger.money_summary(data, today())
    summary = (live.get("liquidacion") or {}).get("resumen", {})
    goal = to_number(parameters.get("meta.ventas_mes_cop")) or 0
    sales_now = summary.get("ventas_pago_unico_cop", 0)
    deltas = insights.kpi_deltas(data, period)
    kpi_row([
        ("Recibido este mes", cop(money["mes"]), None), ("Por cobrar", cop(money["por_cobrar"]), None),
        ("Ventas del mes", cop(sales_now), deltas.get("ventas", (0, None))[1] or (f"{round(100 * sales_now / goal)} % de la meta" if goal else None)),
        ("Cierres del mes", live["cierres"], deltas.get("cierres", (0, None))[1] or f"meta {parameters.get('meta.cierres_mes', '—')}"),
    ])
    if summary.get("anticipo_cop") and summary.get("por_recuperar_cop"):
        theme.alert_card("info", f"Honorarios del mes pagados por Joseph: con las ventas recupera {cop(summary['recuperado_cop'])}; "
                         f"faltan {cop(summary['por_recuperar_cop'])}.", "Se recupera con cada venta")
    elif not summary.get("anticipo_cop") and summary.get("falta_cop"):
        theme.alert_card("warning", f"Lo recibido este mes aún no cubre el pago al equipo: faltan {cop(summary['falta_cop'])}.", "El detalle está en Finanzas.")
    alerts = insights.smart_alerts(data, parameters, today())
    if live.get("error"):
        alerts.insert(0, ("info", "Para ver comisiones, bono y reserva del mes: Ajustes → Parámetros → cargar parámetros base.", ""))
    if view_switch(["Hoy", "Avance del mes"], "cc_view") == "Hoy":
        left, right = st.columns([3, 2], gap="medium")
        with left:
            theme.section("Requiere tu atención")
            if not alerts:
                theme.alert_card("success", "Todo en orden: no hay pendientes urgentes.")
            for level, message, sub in alerts[:5]:
                theme.alert_card(level, message, sub)
            if len(alerts) > 5:
                with st.expander(f"Ver {len(alerts) - 5} más"):
                    for level, message, sub in alerts[5:]:
                        theme.alert_card(level, message, sub)
        with right:
            _upcoming(ctx, days=7, title="Próximos 7 días")
        return
    if goal:
        st.progress(min(sales_now / goal, 1.0), text=f"{cop(sales_now)} de {cop(goal)} de la meta del mes")
    history = insights.revenue_history(data, period, 6)
    left, right = st.columns([3, 2], gap="medium")
    with left:
        theme.section("Embudo de ventas")
        _funnel(ctx)
    with right:
        theme.section("Ventas por mes")
        if sum(1 for _, value in history if value) >= 2:
            st.bar_chart(pd.DataFrame({"Ventas (COP)": [v for _, v in history]}, index=[p for p, _ in history]), color=theme.BRAND["blue"])
        else:
            st.caption("La gráfica aparece cuando haya al menos dos meses con ventas.")
    theme.section("Metas del equipo")
    _goal_focus(live.get("metas", []))
    editors.goals_editor(ctx, live.get("metas", []), "goals_home")
    theme.section("Equipo")
    _team(ctx, parameters)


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


def my_day(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    theme.hero(greeting(user), (long_date(today()), user.get("area") or "Equipo SAVA"))
    quick_actions(ctx)
    overdue, due_today, upcoming = insights.tasks_due(data["3_Tareas"], user["id"], today())
    own_row = (live.get("liquidacion") or {}).get("filas", [])
    kpi_row([
        ("Vencidas", len(overdue), None), ("Para hoy", len(due_today), None), ("Próximos 7 días", len(upcoming), None),
        ("Mi pago estimado del mes", cop(own_row[0]["total_cop"]) if own_row else "—", None),
    ])
    if overdue:
        theme.alert_card("error" if len(overdue) >= 3 else "warning", f"Tienes {len(overdue)} {'tarea vencida' if len(overdue) == 1 else 'tareas vencidas'}", "Márcalas o cámbiales la fecha en Ventas y tareas.")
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
            theme.empty_state("Sin tareas pendientes", "Disfruta el día o crea una tarea con «Nueva tarea o reunión».", "task_alt")
        goals = live.get("metas", [])
        if goals:
            theme.section("Mis metas del mes", "ritmo calculado con los días hábiles que quedan")
            _goal_focus(goals, mine=True)
            tables.goal_table(goals, with_person=False)
    with right:
        _upcoming(ctx, days=7, title="Mi agenda")


def _upcoming(ctx, days=7, title="Próximos eventos"):
    """Agenda compacta de los próximos días: reuniones, vencimientos de tareas y cierres que la persona puede ver."""
    theme.section(title)
    start = today()
    items = agenda.collect_items(ctx.data, start, start + timedelta(days=days), today=start)
    st.markdown(agenda.agenda_html(items[:8], start, "No hay reuniones ni vencimientos próximos."), unsafe_allow_html=True)
    if len(items) > 8:
        st.caption(f"+{len(items) - 8} más en Ventas y tareas.")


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
                    st.write(f"• {text(row['empresa_nombre'])} — {shown(row['etapa_embudo'])}")
                elif label == "Documentos":
                    st.write(f"• {text(row['nombre_archivo'])} ({text(row['tipo_documento'])})")
                else:
                    st.write(f"• {text(row['titulo'])} — {text(row['fecha_inicio_iso'])}")
