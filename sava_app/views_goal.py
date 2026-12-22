"""Vista «Meta de la empresa»: lista de ventas para marcar y el saldo del mes al instante.

La lógica (precios, comisiones, reserva y reparto) está en ``company_goal``; aquí solo se pinta y se guarda.
"""
import streamlit as st

from sava_app import auth, company_goal as cg, editors, payroll, rules, tables, theme
from sava_app.data import append_unique, write_change
from sava_app.schema import ROLE_EMPLOYEE, normalize_role, text, truthy
from sava_app.ui import attempt, cop, form_key, kpi_row, period_label, today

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
    """La dirección arma la meta: honorarios del mes y una fila por venta esperada."""
    with st.expander("Editar la meta", icon=":material/edit:"):
        sellers = [""] + list(team)
        products = list(cg.PRODUCTS)
        with st.form(form_key("cgoal"), border=False):
            slots = st.columns([2.4, 2, 2.4, 1.2], vertical_alignment="bottom", gap="small")
            product = slots[0].selectbox("Venta esperada", products, format_func=lambda k: cg.PRODUCTS[k][0])
            seller = slots[1].selectbox("Vende", sellers, format_func=lambda uid: names.get(uid, NO_SELLER))
            client = slots[2].text_input("Cliente (opcional)", max_chars=120)
            if slots[3].form_submit_button("Agregar", type="primary", icon=":material/add:", use_container_width=True):
                used = {int(i["id"]) for i in plan["items"] if str(i["id"]).isdigit()}
                item = {"id": str(max(used, default=0) + 1), "producto": product, "vendedor_id": seller, "cliente": client, "hecho": False, "venta_id": ""}
                _store(ctx, period, plan | {"items": [*plan["items"], item]}, "venta agregada a la meta", clear="cgoal")
        rows = [{"id": i["id"], "producto": i["producto"], "nombre": cg.PRODUCTS[i["producto"]][0], "vendedor_id": i["vendedor_id"],
                 "vende": names.get(i["vendedor_id"], "Joseph / sin asignar"), "cliente": i["cliente"]} for i in plan["items"]]
        columns = [{"key": "producto", "display": "nombre", "label": "Producto", "kind": "strong", "w": 2.4, "edit": "select", "options": products,
                    "format": lambda k: cg.PRODUCTS[k][0]},
                   {"key": "vendedor_id", "display": "vende", "label": "Vende", "w": 2, "edit": "select", "options": sellers,
                    "format": lambda uid: names.get(uid, NO_SELLER)},
                   {"key": "cliente", "label": "Cliente", "w": 2.4, "edit": "text", "max_chars": 120}, {"key": "_del", "label": "", "edit": "delete"}]
        edited, removed, _ = tables.split_changes(tables.data_list(rows, columns, "cgoal", title_key="nombre", empty=("La meta está vacía", "Agrega la primera venta esperada."), icon="flag"))
        if edited or removed:
            items = [item | edited.get(item["id"], {}) for item in plan["items"] if item["id"] not in removed]
            _store(ctx, period, plan | {"items": items}, f"{len(items)} ventas en la meta")
        with st.form(f"cgoal-fee-{period}", border=False):
            left, right = st.columns([3, 1], vertical_alignment="bottom")
            fee = left.number_input("Honorarios de cada contratista este mes (COP)", min_value=0, max_value=5_000_000, step=10_000, value=int(plan["honorarios_cop"]))
            if right.form_submit_button("Guardar honorarios", use_container_width=True):
                _store(ctx, period, plan | {"honorarios_cop": fee}, "honorarios del mes")
        st.caption("Si vende Joseph, no hay comisión pero el equipo recibe su bono.")


def _store(ctx, period, new_plan, detail, clear=None):
    try:
        cg.normalize(new_plan)
    except cg.GoalError as exc:
        st.error(str(exc))
        return
    if _save(ctx, period, new_plan, detail):
        for key in [k for k in st.session_state if str(k).startswith(f"cgoal_{period}_")]:
            del st.session_state[key]  # las casillas toman el plan nuevo
        if clear:
            st.session_state[f"_gen_{clear}"] = st.session_state.get(f"_gen_{clear}", 0) + 1
        st.rerun()


# --- Metas -------------------------------------------------------------------------------------------------------------------

def goals_view(ctx):
    company_goal_view(ctx)
    theme.section("Metas del mes", "«Cierres» y «Ventas (COP)» se calculan solas")
    _monthly_goals(ctx)
    theme.section("Mis objetivos personales", "texto libre, solo tú y la dirección")
    _personal_goals(ctx)


def _monthly_goals(ctx):
    goals = ctx.live.get("metas", [])
    if not goals:
        st.caption("Aún no hay metas definidas para este mes (la dirección las define en Ajustes → Metas del equipo).")
        return
    editors.goals_editor(ctx, goals, "goals_month", with_person=auth.is_leader(ctx.user))


def _personal_goals(ctx):
    """Objetivos personales en texto libre (filas ``meta_personal.<user_id>.<nn>`` en 0_Parametros)."""
    user, params = ctx.user, ctx.data["0_Parametros"]
    prefix = f"{auth.GOAL_PREFIX}{user['id']}."
    mine = params[params["clave"].map(text).str.startswith(prefix)].sort_values("clave")
    current = [text(value) for value in mine["valor"]]
    with st.form("personal-goals"):
        goals = st.text_area("Objetivos (uno por línea)", value="\n".join(current), height=100)
        if st.form_submit_button("Guardar objetivos"):
            lines = [line.strip()[:250] for line in goals.splitlines() if line.strip()][:20]

            def update(frame):
                kept = frame[~frame["clave"].map(text).str.startswith(prefix)]
                for number, goal in enumerate(lines, start=1):
                    kept = append_unique(kept, "clave", {"clave": f"{prefix}{number:02d}", "valor": goal,
                                                         "descripcion": "Objetivo personal (visible solo para su dueño y las personas líderes)."})
                return kept.reset_index(drop=True)

            if attempt(ctx, lambda: write_change(
                ctx.store, user, "0_Parametros", update, "actualizar metas", user["id"], f"{len(lines)} objetivos",
                check=lambda sheets, fresh: auth.check_own_goals(fresh, user["id"])), ok="Objetivos guardados"):
                st.rerun()
