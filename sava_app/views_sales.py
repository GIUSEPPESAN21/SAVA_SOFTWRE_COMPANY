"""Ventas y clientes: embudo con acciones de un clic, tabla editable en línea, propuestas y pagos."""
import re

import streamlit as st

from sava_app import actions, auth, catalog, dialogs, editors, integrations, ledger, pipeline, rules, tables, theme
from sava_app.proposals import build_proposal, proposal_lines
from sava_app.schema import CLOSED_STAGES, PAYMENT_CONCEPTS, SALE_STAGES, text, to_number
from sava_app.views_outreach import outreach_view
from sava_app.ui import attempt, cop, kpi_row, page_actions, period_label, view_switch, person_name, sale_label, today

STAGE_COLOR = {"1. Prospecto nuevo": "#8B5CF6", "2. Contacto": "#6EA0FF", "3. Diagnóstico 30m": "#F59E0B", "4. Demo 48h y Propuesta": "#F97316",
               "5. Cierre": "#22C55E", "6. Instalación": "#14B8A6", "7. SAVA Care": "#2F6BFF", "Perdido": "#64748B"}
NUMBER_PREFIX = r"^[0-9]+[.]\s*"
INLINE_FIELDS = {"Decisor": "contacto_nombre", "Teléfono": "telefono", "Forma de pago": "forma_pago"}


def sales_view(ctx):
    sales = ctx.data["2_Clientes_Ventas"]
    leader = auth.is_leader(ctx.user)
    if not leader and len(sales):  # perfil personal: en Ventas solo aparecen SUS ventas
        me = ctx.user["id"]
        sales = sales[[me in (text(r["vendedor_id"]), text(r["covendedor_id"])) for _, r in sales.iterrows()]]
    # la dirección ve dos accesos (vender y cobrar); el equipo, «Nuevo prospecto». El prospecto de la dirección vive en el tablero.
    specs = ([(":material/point_of_sale: Nueva venta", "sv_sale", "primary"), (":material/payments: Registrar pago", "sv_pay", "secondary")]
             if leader else [(":material/person_add: Nuevo prospecto", "sv_new", "primary")])
    clicks = dict(zip([key for _, key, _ in specs], page_actions(ctx, specs)))
    if clicks.get("sv_sale"):
        dialogs.sale_dialog(ctx)
    if clicks.get("sv_new"):
        dialogs.prospect_wizard(ctx)
    if clicks.get("sv_pay"):
        dialogs.payment_dialog(ctx)
    views = (["Caja y dinero"] if leader else []) + ["Tablero comercial", "WhatsApp", "Tabla", "Productos y precios", "Propuestas"] + \
        (["Pagos recibidos"] if leader else [])
    view = view_switch(views, "sv_view")
    if view == "Caja y dinero":
        money_view(ctx)
    if view == "Tablero comercial":
        if leader and st.button(":material/person_add: Nuevo prospecto", key="sv_new_board"):
            dialogs.prospect_wizard(ctx)
        _board(ctx, sales)
    if view == "WhatsApp":
        outreach_view(ctx)
    if view == "Tabla":
        _table(ctx, sales)
    if view == "Productos y precios":
        catalog_view(ctx)
    if view == "Propuestas":
        _proposals(ctx, sales)
    if leader and view == "Pagos recibidos":
        _payments(ctx)
    st.caption("SAVA complementa el facturador del cliente (Alegra, Siigo u otro): no emite factura electrónica ante la DIAN. "
               "Para que una comisión cuente, la venta debe estar a nombre del vendedor antes del cierre.")


# --- Caja: dinero recibido y por cobrar ------------------------------------------------------------------------

def money_view(ctx):
    """Cuánto ha entrado (hoy, semana, mes, año), qué falta por cobrar y de dónde vino el dinero del mes."""
    summary = ledger.money_summary(ctx.data, today())
    kpi_row([("Recibido hoy", cop(summary["hoy"]), None), ("Esta semana", cop(summary["semana"]), None),
             ("Este mes", cop(summary["mes"]), f"{summary['pagos_mes']} pagos · {summary['ventas_mes']} ventas cerradas"),
             ("Por cobrar", cop(summary["por_cobrar"]), None)])
    st.caption(f"En {today().year}: {cop(summary['anio'])} · Desde el inicio: {cop(summary['historico'])}")
    series = summary["serie_mensual"]
    if any(item["monto"] for item in series):
        theme.section("Dinero recibido por mes", "Últimos 12 meses, en pesos")
        import pandas as pd
        chart = pd.DataFrame({"Mes": [period_label(i["periodo"]) for i in series], "Recibido (COP)": [i["monto"] for i in series]})
        st.bar_chart(chart, x="Mes", y="Recibido (COP)", color=theme.BRAND["navy"], height=260, sort=False)
    left, mid, right = st.columns(3)
    for column, title, data in ((left, "Por concepto", summary["por_concepto_mes"]), (mid, "Por medio de pago", summary["por_medio_mes"]),
                                (right, "Por producto", summary["por_producto_mes"])):
        with column:
            theme.section(title, "Este mes")
            total = sum(data.values())
            if not total:
                st.caption("Sin pagos este mes.")
                continue
            tables.rich_table([{"key": "k", "label": title.replace("Por ", "").capitalize(), "kind": "strong"},
                               {"key": "v", "label": "Monto", "kind": "money"}, {"key": "p", "label": "%", "kind": "progress"}],
                              [{"k": k, "v": v, "p": round(100 * v / total)} for k, v in data.items()])
    theme.section("Últimos pagos")
    rows = sorted(ledger.payments_table(ctx.data), key=lambda r: (r["fecha"], r["pago_id"]), reverse=True)[:15]
    tables.rich_table([{"key": "fecha", "label": "Fecha", "kind": "date"}, {"key": "cliente", "label": "Cliente o venta", "kind": "strong"},
                       {"key": "concepto", "label": "Concepto"}, {"key": "medio", "label": "Medio"}, {"key": "monto", "label": "Monto", "kind": "money"}],
                      [r | {"fecha": r["fecha"].isoformat()} for r in rows],
                      empty=("Aún no hay pagos", "Usa «Nueva venta» para registrar una venta y el dinero recibido."), icon="payments")


# --- Catálogo: productos, planes y precios vigentes --------------------------------------------------------------

def catalog_view(ctx):
    """Planes listos para vender con un clic y lista de precios vigente (sale de Parámetros, no de memoria)."""
    parameters = rules.read_parameters(ctx.data["0_Parametros"])
    leader = auth.is_leader(ctx.user)
    if catalog.missing_prices(parameters):
        st.warning("Faltan precios de la lista vigente en Parámetros. La dirección los carga en Ajustes → «Actualizar lista de precios».")
    theme.section("Planes", "Elige un plan para registrar la venta con los precios ya puestos")
    plans = [p for p in catalog.PLANS if p.key in ("stock_suscripcion", "stock_licencia", "basic", "nfc")]
    for column, plan in zip(st.columns(len(plans)), plans):
        with column:
            try:
                q = catalog.quote_plan(parameters, plan.key)
            except ValueError:
                q = None
            value = cop(q["pago_inicial_cop"]) + " al empezar" if q else "Falta precio"
            monthly = f" + {cop(q['mensualidad_cop'])}/mes × {q['meses_care'] - 1}" if q and q["mensualidad_cop"] else ""
            if plan.key == "nfc":
                unit, pair = catalog.price(parameters, "precio.nfc_cop"), catalog.price(parameters, "precio.nfc_promo_par_cop")
                value = f"{cop(unit)} c/u · 2 por {cop(pair)} siguiendo a @savasoftware" if unit and pair else "Falta precio"
                monthly = ""
            st.markdown(theme.plan_card_html(plan.name, plan.tagline, plan.for_whom, plan.includes, value + monthly, plan.tone),
                        unsafe_allow_html=True)
            if leader and st.button("Vender este plan", key=f"cat_sell_{plan.key}", type="primary", use_container_width=True,
                                    icon=":material/point_of_sale:"):
                dialogs.sale_dialog(ctx, plan.key)
    theme.section("Combinaciones frecuentes", "Pago al empezar y mensualidad de SAVA Care")
    tables.rich_table([{"key": "combinacion", "label": "Combinación", "kind": "strong"},
                       {"key": "pago_inicial", "label": "Pago al empezar", "kind": "money"},
                       {"key": "mensualidad", "label": "Mensualidad", "kind": "money"},
                       {"key": "resto", "label": "Mensualidades después"}],
                      [r | {"resto": f"{r['mensualidades_restantes']} más" if r["mensualidades_restantes"] else "Incluida (12 meses)"}
                       for r in catalog.combos(parameters)])
    theme.section("Lista de precios", "Vigente desde el 9 de diciembre de 2026 · los descuentos solo los aprueba la dirección")
    tables.rich_table([{"key": "producto", "label": "Producto", "kind": "strong"}, {"key": "precio", "label": "Precio", "kind": "money"},
                       {"key": "mensual", "label": "Mensual", "kind": "money"}, {"key": "pago", "label": "Forma de pago"},
                       {"key": "incluye", "label": "Incluye"}], catalog.price_list_rows(parameters))
    st.caption("Portafolio vigente: SAVA Stock (con SAVA Basic como plan de entrada), SAVA Setup, SAVA Care y SAVA NFC.")


# --- Tablero comercial: tarjetas con botones de transición ---------------------------------------------------

def _kpis(ctx, sales):
    stages = sales["etapa_embudo"].map(text)
    open_sales = sales[~stages.isin(CLOSED_STAGES + ("Perdido",))]
    closed = sales[stages.isin(CLOSED_STAGES)]
    open_value = sum(to_number(v) or 0.0 for v in open_sales["valor_unico_cop"])
    to_collect = sum(actions.pending_amount(sale, ctx.data["8_Pagos"]) for _, sale in closed.iterrows())
    kpi_row([("En el embudo", len(open_sales), None), ("Cerradas", len(closed), None),
             ("Valor en el embudo", cop(open_value) if open_value else "—", None), ("Por cobrar", cop(to_collect) if to_collect else "—", None)])


def _board(ctx, sales):
    if sales.empty:
        st.info("Todavía no hay ventas visibles para ti. Crea el primer prospecto con «Nuevo prospecto»: el sistema calcula el precio, el Care y las cuotas.")
        return
    _kpis(ctx, sales)
    leader = auth.is_leader(ctx.user)
    stages = SALE_STAGES[:5]
    for column, stage in zip(st.columns(len(stages)), stages):
        in_stage = sales[sales["etapa_embudo"].map(text) == stage]
        color = STAGE_COLOR[stage]
        with column:
            st.markdown(f'<div class="kb-col" style="border-top:4px solid {color}"><span>{stage.split(". ", 1)[-1]}</span>'
                        f'<span class="count" style="background:{color}">{len(in_stage)}</span></div>', unsafe_allow_html=True)
            for _, sale in in_stage.iterrows():
                _card(ctx, sale, leader, color)
    stage_text = sales["etapa_embudo"].map(text)
    later = sales[stage_text.isin(("6. Instalación", "7. SAVA Care"))]
    st.caption(f"En instalación o Care: {len(later)} · Perdidas: {int((stage_text == 'Perdido').sum())}")
    for _, sale in later.iterrows():
        _card(ctx, sale, leader, STAGE_COLOR[text(sale["etapa_embudo"])], compact=True)


SHORT_ACTIONS = {"diagnostico": "Diagnóstico", "propuesta": "Propuesta", "cerrar": "Cerrar venta", "instalar": "Setup", "care": "Activar Care"}


def _card(ctx, sale, leader, color, compact=False):
    sale_id = text(sale["venta_id"])
    value = to_number(sale["valor_unico_cop"])
    seller = person_name(ctx.data["1_Usuarios"], sale["vendedor_id"]) if text(sale["vendedor_id"]) else "Sin vendedor"
    theme.info_card(text(sale["empresa_nombre"]), f"{text(sale['producto'])} · {seller}", cop(value) if value else "", accent=color)
    if value and text(sale["etapa_embudo"]) in CLOSED_STAGES:
        pending = actions.pending_amount(sale, ctx.data["8_Pagos"])
        st.progress(min(1.0, max(0.0, 1 - pending / value)), text="Cobrado" if pending <= 0 else f"Falta {cop(pending)}")
    if compact:
        return
    available = pipeline.available_actions(sale, leader)
    if not available:
        return
    main = next((a for a in available if a != "perdida"), available[0])
    rest = [a for a in available if a != main]
    slots = st.container(key=f"sact-{sale_id}").columns([4, 1], gap="small") if rest else [st.container(key=f"sact-{sale_id}")]
    meta = pipeline.ACTIONS[main]
    if slots[0].button(f"{meta['icon']} {SHORT_ACTIONS.get(main, meta['label'])}", key=f"qa-{sale_id}-{main}", help=meta["label"],
                       type="primary" if main == "cerrar" else "secondary", use_container_width=True):
        dialogs.advance_dialog(ctx, sale_id, main)
    if rest:
        with slots[1].popover("", icon=":material/more_horiz:", use_container_width=True, help="Más acciones"):
            for action in rest:
                meta = pipeline.ACTIONS[action]
                if st.button(f"{meta['icon']} {meta['label']}", key=f"qa-{sale_id}-{action}", use_container_width=True):
                    dialogs.advance_dialog(ctx, sale_id, action)


# --- Tabla con filtros y edición en línea -----------------------------------------------------------------------

def _stage_label(stage):
    """«4. Demo 48h y Propuesta» -> «🟠 Demo 48h y Propuesta» (emoji de la etapa, sin el número)."""
    return f"{tables.STAGE_EMOJI.get(stage, '')} {re.sub(NUMBER_PREFIX, '', stage)}".strip()


def _table(ctx, sales):
    data = ctx.data
    if sales.empty:
        st.info("Aún no hay ventas.")
        return
    # etiquetas cortas (sin el «4. ») para que las 8 etapas quepan en una sola fila de filtros
    labels = {_stage_label(stage): stage for stage in SALE_STAGES}
    bar = st.columns([4, 1], vertical_alignment="center")
    needle = bar[0].text_input("Buscar empresa o decisor", key="sv_search", placeholder="Buscar empresa o decisor…", label_visibility="collapsed").strip().lower()
    with bar[1].popover("Filtros", icon=":material/filter_list:", use_container_width=True):
        stage_filter = tables.pill_filter("Etapa", list(labels), key="sv_filter_stage")
    view = sales.copy()
    if stage_filter:
        wanted = {labels[label] for label in stage_filter if label in labels}
        view = view[view["etapa_embudo"].map(text).isin(wanted)]
    if needle:
        view = view[[needle in (text(r["empresa_nombre"]) + " " + text(r["contacto_nombre"])).lower() for _, r in view.iterrows()]] if len(view) else view

    def collected_pct(row):
        value = to_number(row["valor_unico_cop"])
        if text(row["etapa_embudo"]) in CLOSED_STAGES and value:
            return round(100 * (1 - actions.pending_amount(row, data["8_Pagos"]) / value))
        return None

    leader, me = auth.is_leader(ctx.user), ctx.user["id"]
    rows = [{"id": text(r["venta_id"]), "empresa": text(r["empresa_nombre"]), "producto": text(r["producto"]), "etapa": text(r["etapa_embudo"]),
             "valor": to_number(r["valor_unico_cop"]), "cobro": collected_pct(r),
             "vendedor": person_name(data["1_Usuarios"], r["vendedor_id"]) if text(r["vendedor_id"]) else "",
             "decisor": text(r["contacto_nombre"]), "telefono": text(r["telefono"]), "pago": text(r["forma_pago"]), "cierre": text(r["fecha_cierre"]),
             "vendedor_id": text(r["vendedor_id"]),
             "owners": (text(r["vendedor_id"]), text(r["covendedor_id"])), "closed": text(r["etapa_embudo"]) in CLOSED_STAGES} for _, r in view.iterrows()]
    sellers = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in data["1_Usuarios"].iterrows() if text(r["nombre_completo"])}
    columns = [
        {"key": "empresa", "label": "Cliente", "kind": "stack", "extra": "producto", "w": 2.4, "edit": "text", "max_chars": 150},
        {"key": "etapa", "label": "Etapa", "kind": "pill", "tones": tables.STAGE_TONES, "strip_prefix": True, "w": 1.9},
        {"key": "valor", "label": "Valor", "kind": "money", "w": 1.4, "edit": "money"},
        {"key": "cobro", "label": "Cobrado", "kind": "progress", "tone": "success", "w": 1.3},
        {"key": "vendedor_id", "display": "vendedor", "label": "Vendedor", "kind": "person", "w": 1.8, "edit": "select",
         "options": list(sellers), "format": lambda uid: sellers.get(uid, uid)},
        {"key": "decisor", "label": "Decisor", "w": 1.7, "edit": "text", "max_chars": 120},
        {"key": "telefono", "label": "Teléfono", "w": 1.4, "edit": "text", "max_chars": 40},
        {"key": "pago", "label": "Forma de pago", "w": 1.4, "edit": "text", "max_chars": 80},
        {"key": "cierre", "label": "Cierre", "kind": "date", "w": 1.2}] + ([{"key": "_del", "label": "", "w": 0.8, "edit": "delete"}] if leader else [])
    changes = tables.inline_table(rows, columns, "sv", can_edit=lambda row: True if leader else ({"decisor", "telefono", "pago"} if me in row["owners"] and not row["closed"] else False),
                                  empty=("No hay ventas con esos filtros", "Quita un filtro o crea un prospecto nuevo."), icon="search_off")
    st.caption("Decisor, teléfono y forma de pago se cambian en la tabla. La etapa avanza con los botones del Tablero comercial.")
    removed = [rid for rid, cols in changes.items() if cols.get("__delete__")]
    if removed:
        names = {r["id"]: r["empresa"] for r in rows}
        if attempt(ctx, lambda: actions.delete_rows(
                ctx.store, ctx.user, "2_Clientes_Ventas", "venta_id", removed, lambda sheets, fresh, rid: auth.check_leader(fresh),
                "eliminar venta", names, cascade=actions.SALE_CASCADE), ok="Venta eliminada con sus pagos, tareas y reuniones"):
            st.rerun()
    changes = {rid: cols for rid, cols in changes.items() if not cols.get("__delete__")}
    if changes:
        fields = {"decisor": "contacto_nombre", "telefono": "telefono", "pago": "forma_pago", "empresa": "empresa_nombre",
                  "valor": "valor_unico_cop", "vendedor_id": "vendedor_id"}
        mapped = {rid: {fields[c]: value for c, value in cols.items()} for rid, cols in changes.items()}
        if attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "2_Clientes_Ventas", "venta_id", mapped,
                lambda sheets, fresh, rid, cols: auth.check_edit_sale(sheets, fresh, rid, cols), "edición en línea de ventas"), ok="Guardado"):
            st.rerun()


# --- Propuestas --------------------------------------------------------------------------------------------------

def _proposals(ctx, sales):
    data, user = ctx.data, ctx.user
    mine = sales[[auth.is_leader(user) or user["id"] in (text(r["vendedor_id"]), text(r["covendedor_id"])) for _, r in sales.iterrows()]] if len(sales) else sales
    if mine.empty:
        st.caption("Registra un prospecto a tu nombre para generar su propuesta con precios automáticos.")
        return
    sale_id = st.selectbox("Venta", [text(v) for v in mine["venta_id"]], format_func=lambda v: sale_label(sales, v), key="proposal-sale")
    sale = mine[mine["venta_id"].map(text) == sale_id].iloc[0]
    parameters = rules.read_parameters(data["0_Parametros"])
    seller = person_name(data["1_Usuarios"], sale["vendedor_id"]) if text(sale["vendedor_id"]) else user["nombre"]
    lines, care = proposal_lines(sale, parameters)
    for concept, _, value in lines:
        theme.info_card(concept, "Pago único", cop(value) if value else "A cotizar")
    if care:
        theme.info_card("SAVA Care", "Mensualidad", cop(care) + " / mes", accent="#22C55E")
    left, right = st.columns(2)
    if not auth.is_leader(user):
        try:
            left.download_button("Descargar propuesta (.docx)", build_proposal(sale, parameters, seller, today().strftime("%d/%m/%Y")),
                                 file_name=f"Propuesta SAVA - {text(sale['empresa_nombre'])[:40]}.docx", icon=":material/download:",
                                 mime=editors.WORD_MIME, type="primary", use_container_width=True, key="proposal-dl-emp")
        except Exception as exc:
            left.error(f"No se pudo generar la propuesta ({type(exc).__name__}).")
    elif left.button("Crear y guardar propuesta", type="primary", icon=":material/note_add:", key="proposal-save", use_container_width=True):
        try:
            content = build_proposal(sale, parameters, seller, today().strftime("%d/%m/%Y"))
        except Exception as exc:
            left.error(f"No se pudo generar la propuesta ({type(exc).__name__}).")
        else:
            if editors.store_proposal(ctx, sale, content):
                st.session_state[f"_prop_{sale_id}"] = content
                st.toast("Propuesta guardada en Documentos", icon=":material/check_circle:")
    saved = st.session_state.get(f"_prop_{sale_id}")
    if saved:
        left.download_button("Descargar (.docx)", saved, file_name=f"Propuesta SAVA - {text(sale['empresa_nombre'])[:40]}.docx", icon=":material/download:",
                             mime=editors.WORD_MIME, use_container_width=True, key="proposal-dl")
    if integrations.google_ready(ctx):
        if right.button(":material/description: Crear en Google Docs (vinculada al cliente)", key="proposal-gdoc"):
            url = integrations.create_proposal_doc(ctx, sale)
            if url:
                st.link_button("Abrir en Google Docs", url)
    else:
        right.caption("Conecta Google Workspace para crear la propuesta como Google Doc con un clic.")
    st.caption("Usa los precios de la venta o la lista oficial de 0_Parametros. Revísala antes de enviarla; los descuentos solo los aprueba la dirección.")


# --- Pagos (solo dirección) -------------------------------------------------------------------------------------

def _payments(ctx):
    """Pagos recibidos: la dirección corrige fecha, concepto, monto y notas en la tabla, o elimina un pago (queda en la auditoría)."""
    payments, sales, users = ctx.data["8_Pagos"], ctx.data["2_Clientes_Ventas"], ctx.data["1_Usuarios"]
    if payments.empty:
        st.info("Aún no hay pagos registrados. Usa «Registrar pago» cuando el dinero entre a la cuenta del CEO.")
        return
    ordered = payments.assign(_d=payments["fecha_pago"].map(text)).sort_values("_d", ascending=False)
    rows = [{"id": text(r["pago_id"]), "fecha": text(r["fecha_pago"])[:10], "cliente": sale_label(sales, r["venta_id"]), "concepto": text(r["concepto"]),
             "monto": to_number(r["monto_cop"]), "medio": ledger.payment_method(r["notas"]), "quien": person_name(users, r["registrado_por_id"]),
             "notas": text(r["notas"])} for _, r in ordered.iterrows()]
    columns = [
        {"key": "fecha", "label": "Fecha", "kind": "date", "w": 1.6, "edit": "date"}, {"key": "cliente", "label": "Cliente", "kind": "strong", "w": 2.6},
        {"key": "concepto", "label": "Concepto", "w": 2.2, "edit": "select", "options": PAYMENT_CONCEPTS},
        {"key": "monto", "label": "Monto", "kind": "money", "w": 1.6, "edit": "money"}, {"key": "medio", "label": "Medio", "w": 1.3},
        {"key": "quien", "label": "Registró", "kind": "person", "w": 2},
        {"key": "notas", "label": "Notas", "w": 2, "edit": "text", "max_chars": 300}, {"key": "_del", "label": "", "w": 0.8, "edit": "delete"}]
    changes = tables.inline_table(rows, columns, "pay", empty=("Aún no hay pagos", ""), icon="payments")
    st.caption(f"Total registrado: {cop(sum(to_number(v) or 0.0 for v in payments['monto_cop']))} · Corrige un dato en la tabla y se guarda solo; "
               "las comisiones y la liquidación se recalculan.")
    removed = [rid for rid, cols in changes.items() if cols.get("__delete__")]
    if removed:
        labels = {r["id"]: f"{r['cliente']} {cop(r['monto'] or 0)}" for r in rows}
        if attempt(ctx, lambda: actions.delete_rows(
                ctx.store, ctx.user, "8_Pagos", "pago_id", removed, lambda sheets, fresh, rid: auth.check_register_payment(fresh), "eliminar pago", labels),
                ok="Pago eliminado"):
            st.rerun()
    edits = {rid: cols for rid, cols in changes.items() if not cols.get("__delete__")}
    if edits:
        fields = {"fecha": "fecha_pago", "concepto": "concepto", "monto": "monto_cop", "notas": "notas"}
        mapped = {rid: {fields[c]: v for c, v in cols.items()} for rid, cols in edits.items()}
        if any("monto_cop" in cols and not (to_number(cols["monto_cop"]) or 0) > 0 for cols in mapped.values()):
            st.error("El monto de un pago debe ser mayor que cero.")
        elif attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "8_Pagos", "pago_id", mapped, lambda sheets, fresh, rid, cols: auth.check_register_payment(fresh),
                "edición en línea de pagos"), ok="Guardado"):
            st.rerun()
