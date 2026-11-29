"""Inicio: Centro de mando (perfil maestro) y Mi día (equipo), más el buscador global."""
from datetime import datetime

import pandas as pd
import streamlit as st

from sava_app import auth, insights, rules, theme
from sava_app.schema import COT, text, to_number
from sava_app.ui import cop, kpi_row, person_name, today


def greeting(user):
    hour = datetime.now(COT).hour
    salute = "Buenos días" if hour < 12 else "Buenas tardes" if hour < 19 else "Buenas noches"
    return f"{salute}, {user['nombre'].split()[0] if user['nombre'] else ''}"


def command_center(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    parameters = rules.read_parameters(data["0_Parametros"])
    theme.hero("Centro de mando · perfil maestro", greeting(user),
               "Así va SAVA hoy: ventas frente a la meta, escalón de comisión, embudo y equipo.",
               (today().strftime("%d/%m/%Y"), f"Periodo {live.get('periodo', '')}", "Controla tu inventario. Vende más."))
    for level, message in insights.month_alerts(data, parameters, today()):
        {"error": st.error, "warning": st.warning}.get(level, st.info)(message)
    if live.get("error"):
        st.info("Para ver comisiones, bono y reserva del mes: Administración → Parámetros → cargar parámetros base.")

    summary = (live.get("liquidacion") or {}).get("resumen", {})
    goal = to_number(parameters.get("meta.ventas_mes_cop")) or 0
    sales_now = summary.get("ventas_pago_unico_cop", 0)
    mrr = insights.care_mrr(data["2_Clientes_Ventas"])
    kpi_row([
        ("Ventas del mes (pago único)", cop(sales_now), f"{round(100 * sales_now / goal)} % de la meta" if goal else None),
        ("Cierres del mes", live["escalon"]["cierres"], f"meta {parameters.get('meta.cierres_mes', '—')}"),
        ("SAVA Care (MRR)", cop(mrr), None),
        ("Queda al CEO (60 % + reserva)", cop(summary.get("queda_ceo_cop", 0)), None),
    ])
    if goal:
        st.progress(min(sales_now / goal, 1.0), text=f"Meta del mes: {cop(goal)}")
    tier = live["escalon"]
    if tier["escalon"] == 1:
        st.info(f"Llevan {tier['cierres']} cierre(s). {tier['faltan_para_escalon_2']} más y sube al escalón del 13 % de comisión + 7 % de bono.")
    else:
        st.success("🚀 Escalón superior activo: 13 % de comisión y 7 % de bono de equipo.")

    left, right = st.columns([3, 2])
    with left:
        theme.section("Embudo de ventas", "ventas por etapa")
        funnel = insights.funnel(data["2_Clientes_Ventas"])
        st.bar_chart(pd.DataFrame({"Ventas": list(funnel.values())}, index=list(funnel)), horizontal=True, color="#2563EB")
    with right:
        theme.section("Metas del equipo", "avance del mes")
        goals = live.get("metas", [])
        if goals:
            st.dataframe(pd.DataFrame(goals)[["Persona", "Indicador", "Objetivo", "Logrado", "Avance %"]], hide_index=True)
        else:
            st.caption("Aún no hay metas del mes (Tareas y metas).")
    theme.section("Equipo", "tareas y horas")
    tab_progress, tab_hours = st.tabs(["Avance del equipo", "Horas del mes"])
    with tab_progress:
        st.dataframe(pd.DataFrame(rules.personal_progress(data["3_Tareas"], data["1_Usuarios"])), hide_index=True)
    with tab_hours:
        usage = rules.hours_usage(data["3_Tareas"], data["1_Usuarios"], parameters, today().strftime("%Y-%m"))
        if usage:
            st.dataframe(pd.DataFrame(usage).drop(columns="id"), hide_index=True)
        else:
            st.caption("Aún no hay horas registradas este mes.")
    _upcoming(ctx)


def my_day(ctx):
    data, user, live = ctx.data, ctx.user, ctx.live
    theme.hero("Mi día", greeting(user), "Tus tareas, tus metas y tu pago estimado, en un solo lugar.",
               (today().strftime("%d/%m/%Y"), f"Periodo {live.get('periodo', '')}", user.get("area") or "Equipo SAVA"))
    overdue, due_today, upcoming = insights.tasks_due(data["3_Tareas"], user["id"], today())
    own_row = (live.get("liquidacion") or {}).get("filas", [])
    kpi_row([
        ("Vencidas", len(overdue), None), ("Para hoy", len(due_today), None), ("Próximos 7 días", len(upcoming), None),
        ("Mi pago estimado del mes", cop(own_row[0]["total_cop"]) if own_row else "—", None),
    ])
    tier = live["escalon"]
    st.info(f"Equipo: {tier['cierres']} cierre(s) este mes." + (
        f" Con {tier['faltan_para_escalon_2']} más, todos suben a 13 % / 7 %." if tier["escalon"] == 1 else " 🚀 Escalón 13 % / 7 % activo."))
    badges = insights.achievements(data, user["id"], live["periodo"], today())
    if badges:
        st.markdown("  ".join(f"**{insights.BADGES[k][0]}** ({v})" for k, v in badges.items()))
    for label, rows in (("Vencidas", overdue), ("Para hoy", due_today), ("Próximos 7 días", upcoming)):
        if rows:
            st.markdown(f"**{label}**")
            st.dataframe(pd.DataFrame([{"Tarea": text(t["titulo"]), "Vence": text(t["fecha_limite"])[:10],
                                        "Prioridad": text(t["prioridad"]), "Etapa": text(t["estado"])} for t in rows]),
                         hide_index=True)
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
