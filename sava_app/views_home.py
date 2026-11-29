"""Inicio: Centro de mando (perfil maestro) y Mi día (equipo), más el buscador global."""
from datetime import datetime

import pandas as pd
import streamlit as st

from sava_app import auth, dialogs, insights, rules, tables, theme
from sava_app.schema import COT, text, to_number
from sava_app.ui import cop, kpi_row, person_name, today


def greeting(user):
    hour = datetime.now(COT).hour
    salute = "Buenos días" if hour < 12 else "Buenas tardes" if hour < 19 else "Buenas noches"
    return f"{salute}, {user['nombre'].split()[0] if user['nombre'] else ''}"


def quick_actions(ctx):
    """Atajos de un clic: abren el diálogo correspondiente con valores inteligentes ya puestos."""
    columns = st.columns([1.3, 1.2, 1.3, 3])
    if columns[0].button("➕ Nuevo prospecto", type="primary", key="qa_prospect"):
        dialogs.prospect_wizard(ctx)
    if columns[1].button("✅ Nueva tarea", key="qa_task"):
        dialogs.task_dialog(ctx)
    if columns[2].button("📅 Agendar reunión", key="qa_event"):
        dialogs.event_dialog(ctx)


def command_center(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    parameters = rules.read_parameters(data["0_Parametros"])
    period = live.get("periodo", insights.current_period(today()))
    theme.hero("Centro de mando · perfil maestro", greeting(user),
               "Así va SAVA hoy: ventas frente a la meta, escalón de comisión, embudo y equipo.",
               (today().strftime("%d/%m/%Y"), f"Periodo {period}", "Controla tu inventario. Vende más."))
    quick_actions(ctx)

    alerts = insights.smart_alerts(data, parameters, today())
    if live.get("error"):
        alerts.insert(0, ("info", "Para ver comisiones, bono y reserva del mes: Administración → Parámetros → cargar parámetros base.", ""))
    if alerts:
        theme.section("Requiere tu atención", f"{len(alerts)} alerta(s), de mayor a menor gravedad")
        for level, message, sub in alerts[:4]:
            theme.alert_card(level, message, sub)
        if len(alerts) > 4:
            with st.expander(f"Ver {len(alerts) - 4} alerta(s) más"):
                for level, message, sub in alerts[4:]:
                    theme.alert_card(level, message, sub)

    summary = (live.get("liquidacion") or {}).get("resumen", {})
    goal = to_number(parameters.get("meta.ventas_mes_cop")) or 0
    sales_now = summary.get("ventas_pago_unico_cop", 0)
    deltas = insights.kpi_deltas(data, period)
    mrr = insights.care_mrr(data["2_Clientes_Ventas"])
    kpi_row([
        ("Ventas del mes (pago único)", cop(sales_now), deltas.get("ventas", (0, None))[1] or (f"{round(100 * sales_now / goal)} % de la meta" if goal else None)),
        ("Cierres del mes", live["escalon"]["cierres"], deltas.get("cierres", (0, None))[1] or f"meta {parameters.get('meta.cierres_mes', '—')}"),
        ("SAVA Care (MRR)", cop(mrr), None),
        ("Queda al CEO (60 % + reserva)", cop(summary.get("queda_ceo_cop", 0)), None),
    ])
    if goal:
        st.progress(min(sales_now / goal, 1.0), text=f"Meta del mes: {cop(goal)}")
    tier = live["escalon"]
    if tier["escalon"] == 1:
        theme.alert_card("info", f"Llevan {tier['cierres']} cierre(s). {tier['faltan_para_escalon_2']} más y sube al escalón del 13 % de comisión + 7 % de bono.")
    else:
        theme.alert_card("success", "🚀 Escalón superior activo: 13 % de comisión y 7 % de bono de equipo.")

    left, right = st.columns([3, 2])
    with left:
        theme.section("Embudo de ventas", "cantidad y conversión por etapa")
        funnel = insights.funnel(data["2_Clientes_Ventas"])
        st.bar_chart(pd.DataFrame({"Ventas": list(funnel.values())}, index=list(funnel)), horizontal=True, color="#2F6BFF")
        conv = pd.DataFrame([{"Etapa": stage, "Llegaron": count, "Conversión": pct} for stage, count, pct in insights.conversion(funnel)])
        st.dataframe(conv, hide_index=True, column_config={"Conversión": tables.progress_column("Conversión vs etapa anterior")})
    with right:
        theme.section("Metas del equipo", "avance del mes")
        goals = live.get("metas", [])
        if goals:
            frame = pd.DataFrame([{"Persona": g["Persona"], "Indicador": g["Indicador"], "Logro": f"{g['Logrado']:,.0f} / {g['Objetivo']:,.0f}".replace(",", "."),
                                   "Avance %": g["Avance %"]} for g in goals])
            st.dataframe(frame, hide_index=True, column_config={"Avance %": tables.progress_column("Avance")})
        else:
            st.caption("Aún no hay metas del mes (Administración → Metas del equipo).")

    theme.section("Equipo", "tareas y horas")
    tab_progress, tab_hours = st.tabs(["Avance del equipo", "Horas del mes"])
    with tab_progress:
        progress = pd.DataFrame(rules.personal_progress(data["3_Tareas"], data["1_Usuarios"]))
        st.dataframe(progress, hide_index=True, column_config={"Avance promedio": tables.progress_column("Avance promedio")})
    with tab_hours:
        usage = rules.hours_usage(data["3_Tareas"], data["1_Usuarios"], parameters, today().strftime("%Y-%m"))
        if usage:
            frame = pd.DataFrame(usage).drop(columns="id")
            frame["Uso del cupo"] = [round(100 * r["Horas del mes"] / r["Horas base"]) if r["Horas base"] else 0 for r in usage]
            st.dataframe(frame, hide_index=True, column_config={"Uso del cupo": tables.progress_column("Uso del cupo")})
        else:
            st.caption("Aún no hay horas registradas este mes.")
    _upcoming(ctx)


def my_day(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    theme.hero("Mi día", greeting(user), "Tus tareas, tus metas y tu pago estimado, en un solo lugar.",
               (today().strftime("%d/%m/%Y"), f"Periodo {live.get('periodo', '')}", user.get("area") or "Equipo SAVA"))
    quick_actions(ctx)
    overdue, due_today, upcoming = insights.tasks_due(data["3_Tareas"], user["id"], today())
    own_row = (live.get("liquidacion") or {}).get("filas", [])
    if overdue:
        theme.alert_card("error" if len(overdue) >= 3 else "warning", f"Tienes {len(overdue)} tarea(s) vencida(s)", "Ábrelas en Tareas y metas y actualiza su etapa.")
    kpi_row([
        ("Vencidas", len(overdue), None), ("Para hoy", len(due_today), None), ("Próximos 7 días", len(upcoming), None),
        ("Mi pago estimado del mes", cop(own_row[0]["total_cop"]) if own_row else "—", None),
    ])
    tier = live["escalon"]
    theme.alert_card("info", f"Equipo: {tier['cierres']} cierre(s) este mes." + (
        f" Con {tier['faltan_para_escalon_2']} más, todos suben a 13 % / 7 %." if tier["escalon"] == 1 else " 🚀 Escalón 13 % / 7 % activo."))
    badges = insights.achievements(data, user["id"], live["periodo"], today())
    if badges:
        st.markdown("  ".join(f"**{insights.BADGES[k][0]}** ({v})" for k, v in badges.items()))
    for label, rows in (("Vencidas", overdue), ("Para hoy", due_today), ("Próximos 7 días", upcoming)):
        if rows:
            theme.section(label)
            st.dataframe(pd.DataFrame([{"Tarea": text(t["titulo"]), "Vence": tables.to_date(t["fecha_limite"]), "Prioridad": tables.with_emoji(t["prioridad"], tables.PRIORITY_EMOJI),
                                        "Etapa": tables.with_emoji(t["estado"], tables.TASK_EMOJI)} for t in rows]),
                         hide_index=True, column_config={"Vence": tables.date_column("Vence")})
    goals = live.get("metas", [])
    if goals:
        theme.section("Mis metas del mes")
        for goal in goals:
            st.progress(min(goal["Avance %"] / 100, 1.0), text=f"{goal['Indicador']}: {goal['Logrado']:.0f} / {goal['Objetivo']:.0f}")
    if own_row:
        row = own_row[0]
        with st.expander("Detalle de mi liquidación del mes"):
            st.write(f"Honorarios {cop(row['honorarios_cop'])} · Comisión {cop(row['comision_cop'])} · "
                     f"Bono de equipo {cop(row['bono_equipo_cop'])} · Horas extra {cop(row['horas_extra_cop'])}")
            st.caption("Estimado con los pagos recibidos hasta hoy; se paga con los honorarios del último día hábil del mes.")
    _upcoming(ctx)


def _upcoming(ctx):
    from sava_app.views import events_frame
    theme.section("Próximos eventos", "siguientes 14 días")
    upcoming = events_frame(ctx, days=14)
    if upcoming.empty:
        st.caption("No hay reuniones próximas visibles para ti.")
    else:
        st.dataframe(upcoming, hide_index=True)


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
