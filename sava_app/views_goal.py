"""Vista «Meta de la empresa»: lista de ventas para marcar y el saldo del mes al instante.

La lógica (precios, comisiones, reserva y reparto) está en ``company_goal``; aquí solo se pinta y se guarda.
"""
import pandas as pd
import streamlit as st

from sava_app import auth, company_goal as cg, payroll, rules, theme
from sava_app.data import append_unique, write_change
from sava_app.schema import ROLE_EMPLOYEE, normalize_role, text, truthy
from sava_app.ui import attempt, cop, kpi_row, period_label, today

NO_SELLER = "— Joseph / sin asignar —"


def _team(users, period):
    """IDs de los contratistas del mes (el directorio de un Empleado no trae fechas: se usa «activo»)."""
    if {"fecha_baja", "fecha_inicio"} <= set(users.columns):
        rows = payroll.contractors(users, period)
    else:
        rows = [r for _, r in users.iterrows() if normalize_role(r["rol"]) == ROLE_EMPLOYEE and truthy(r["activo"])]
    return [text(r["user_id"]) for r in rows]


def _save(ctx, period, plan, detail):
    key, value = cg.plan_key(period), cg.dump_plan(plan)

    def update(frame):
        kept = frame[frame["clave"].map(text) != key]
        return append_unique(kept, "clave", {"clave": key, "valor": value,
                                             "descripcion": f"Meta de la empresa de {period} (lista para marcar)."}).reset_index(drop=True)

    return attempt(ctx, lambda: write_change(ctx.store, ctx.user, "0_Parametros", update, "actualizar meta de la empresa", key, detail,
                                             check=lambda sheets, fresh: auth.check_leader(fresh)), ok="Meta guardada")


def company_goal_view(ctx):
    period = today().strftime("%Y-%m")
    params = rules.read_parameters(ctx.data["0_Parametros"])
    users = ctx.data["1_Usuarios"]
    team = _team(users, period)
    names = {text(r["user_id"]): text(r["nombre_completo"]).split(" ")[0] for _, r in users.iterrows()}
    leader = auth.is_leader(ctx.user)
    theme.section(f"Meta de la empresa · {period_label(period)}", "marca cada venta cuando el cliente pague y el saldo se calcula solo")
    try:
        default_fee = payroll.fee_for(params, {}, period) if params.get("contratista.honorarios_mes_cop") else 0
        plan = cg.read_plan(params, period) or cg.default_plan(period, team, default_fee)
        shown, closed = cg.link_sales(plan, ctx.data.get("2_Clientes_Ventas"))
        advance = payroll.advance_for(params, period)
        state = cg.progress(shown, params)
        done_only = cg.balance(shown, params, team, advance=advance)
        full = cg.balance(shown, params, team, only_done=False, advance=advance)
    except cg.GoalError as exc:
        hint = " Cárgalo en Ajustes → «Actualizar lista de precios»." if "precio" in str(exc) else ""
        st.warning(f"No se pudo calcular la meta: {exc}{hint}")
        return
    if not plan["items"]:
        st.caption("Aún no hay meta para este mes." + (" Créala en «Editar la meta»." if leader else " La define la dirección."))
    else:
        st.progress(state["pct"] / 100, text=f"{state['hechas']} de {state['total']} ventas · {cop(state['ingreso_cop'])} de {cop(state['meta_cop'])} ({state['pct']} %)")
        if leader:
            kpi_row([("Ingreso", cop(done_only["ingreso_cop"]), f"meta {cop(full['ingreso_cop'])}"),
                     ("Pago al equipo", cop(done_only["equipo_cop"]), f"meta {cop(full['equipo_cop'])}"),
                     ("SAVA (25 %)", cop(done_only["sava_cop"]), f"meta {cop(full['sava_cop'])}"),
                     ("Joseph (75 %)", cop(done_only["joseph_cop"]), f"meta {cop(full['joseph_cop'])}")])
            if done_only["anticipo_cop"]:
                if done_only["por_recuperar_cop"]:
                    st.info(f"Los honorarios del mes ({cop(done_only['anticipo_cop'])}) ya los pagaste de tu bolsillo. "
                            f"Con lo vendido recuperas {cop(done_only['recuperado_cop'])}; faltan {cop(done_only['por_recuperar_cop'])}. "
                            f"Con la meta completa recuperas todo y te quedan {cop(full['joseph_cop'])} más.", icon=":material/savings:")
                else:
                    st.success(f"Recuperaste los {cop(done_only['anticipo_cop'])} de honorarios que pagaste de tu bolsillo. "
                               f"Reserva: {cop(done_only['reserva_cop'])}.", icon=":material/check_circle:")
            elif done_only["falta_honorarios_cop"]:
                st.warning(f"Faltan {cop(done_only['falta_honorarios_cop'])} para cubrir los honorarios del mes "
                           f"({cop(done_only['honorarios_total_cop'])}).", icon=":material/warning:")
            else:
                st.success(f"Honorarios cubiertos. Reserva: {cop(done_only['reserva_cop'])}.", icon=":material/check_circle:")
        elif ctx.user["id"] in done_only["personas"]:
            mine, goal = done_only["personas"][ctx.user["id"]], full["personas"][ctx.user["id"]]
            kpi_row([("Tu pago con lo marcado", cop(mine["total_cop"]), f"meta {cop(goal['total_cop'])}"),
                     ("Comisión", cop(mine["comision_cop"]), None), ("Bono", cop(mine["bono_cop"]), None)])
        _checklist(ctx, period, plan, shown, closed, params, names, leader)
    if leader:
        _editor(ctx, period, plan, team, names)


def _checklist(ctx, period, plan, shown, closed, params, names, leader):
    """Una casilla por venta. Las que ya están cerradas en el embudo (Ventas y clientes) salen marcadas y bloqueadas."""
    changed = None
    saved = {item["id"]: item["hecho"] for item in plan["items"]}
    for item in shown["items"]:
        label = (f"{cg.PRODUCTS[item['producto']][0]} · {cop(cg.unit_price(params, item['producto']))} · "
                 f"{names.get(item['vendedor_id'], 'Joseph / sin asignar')}" + (f" · {item['cliente']}" if item["cliente"] else "")
                 + (" · cerrada en Ventas" if item["id"] in closed else ""))
        value = st.checkbox(label, value=item["hecho"], key=f"cgoal_{period}_{item['id']}", disabled=not leader or item["id"] in closed)
        if leader and item["id"] not in closed and value != saved[item["id"]] and changed is None:
            changed = (item["id"], value)
    if changed:
        updated = cg.set_done(plan, *changed)
        if _save(ctx, period, updated, f"venta {changed[0]} {'marcada' if changed[1] else 'desmarcada'}"):
            st.rerun()


def _editor(ctx, period, plan, team, names):
    with st.expander("Editar la meta", icon=":material/edit:"):
        options = {uid: names.get(uid, uid) for uid in team}
        sellers = [NO_SELLER] + [options[uid] for uid in team]
        by_name = {name: uid for uid, name in options.items()}
        labels = {key: spec[0] for key, spec in cg.PRODUCTS.items()}
        by_label = {label: key for key, label in labels.items()}
        frame = pd.DataFrame([{"Producto": labels[i["producto"]], "Vende": options.get(i["vendedor_id"], NO_SELLER),
                               "Cliente": i["cliente"], "Pagada": i["hecho"]} for i in plan["items"]],
                             columns=["Producto", "Vende", "Cliente", "Pagada"])
        with st.form(f"cgoal-edit-{period}"):
            fee = st.number_input("Honorarios de cada contratista este mes (COP)", min_value=0, max_value=5_000_000, step=10_000,
                                  value=int(plan["honorarios_cop"]))
            edited = st.data_editor(frame, num_rows="dynamic", use_container_width=True, hide_index=True, column_config={
                "Producto": st.column_config.SelectboxColumn(options=list(by_label), required=True),
                "Vende": st.column_config.SelectboxColumn(options=sellers, required=True),
                "Cliente": st.column_config.TextColumn(max_chars=120),
                "Pagada": st.column_config.CheckboxColumn(default=False)})
            st.caption("Agrega o quita filas para cambiar la meta. Si vende Joseph, no hay comisión pero el equipo recibe su bono.")
            if st.form_submit_button("Guardar meta", type="primary"):
                rows = [r for r in edited.to_dict("records") if text(r.get("Producto"))]
                links = [i["venta_id"] for i in plan["items"]]  # cada fila conserva su prospecto (las filas nuevas no tienen)
                new_plan = {"honorarios_cop": fee, "items": [
                    {"id": str(n), "producto": by_label.get(text(r["Producto"]), ""), "vendedor_id": by_name.get(text(r.get("Vende")), ""),
                     "cliente": text(r.get("Cliente")), "hecho": bool(r.get("Pagada")),
                     "venta_id": links[n - 1] if n - 1 < len(links) else ""} for n, r in enumerate(rows, start=1)]}
                try:
                    cg.normalize(new_plan)
                except cg.GoalError as exc:
                    st.error(str(exc))
                else:
                    if _save(ctx, period, new_plan, f"{len(rows)} ventas en la meta"):
                        for key in [k for k in st.session_state if str(k).startswith(f"cgoal_{period}_")]:
                            del st.session_state[key]  # las casillas toman el plan nuevo
                        st.rerun()
