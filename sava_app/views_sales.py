"""Ventas y clientes: embudo con acciones de un clic, tabla editable en línea, propuestas y pagos."""
import re

import pandas as pd
import streamlit as st

from sava_app import actions, auth, dialogs, integrations, pipeline, rules, tables, theme
from sava_app.proposals import build_proposal, proposal_lines
from sava_app.schema import CLOSED_STAGES, SALE_STAGES, text, to_number
from sava_app.ui import attempt, cop, kpi_row, person_name, plural, sale_label, today

STAGE_COLOR = {
    "1. Prospecto nuevo": theme.TONES["info"][3], "2. Contacto": theme.TONES["info"][3],
    "3. Diagnóstico 30m": theme.TONES["warning"][3], "4. Demo 48h y Propuesta": theme.TONES["warning"][3],
    "5. Cierre": theme.TONES["success"][3], "6. Instalación": theme.TONES["success"][3],
    "7. SAVA Care": theme.TONES["info"][3], "Perdido": theme.TONES["neutral"][3],
}
ACTION_ICONS = {
    "diagnostico": ":material/search:",
    "propuesta": ":material/description:",
    "cerrar": ":material/check_circle:",
    "instalar": ":material/build:",
    "care": ":material/favorite:",
    "perdida": ":material/cancel:",
}
NUMBER_PREFIX = r"^[0-9]+[.]\s*"
INLINE_FIELDS = {"Decisor": "contacto_nombre", "Teléfono": "telefono", "Forma de pago": "forma_pago"}


def sales_view(ctx):
    sales = ctx.data["2_Clientes_Ventas"]
    leader = auth.is_leader(ctx.user)
    bar = st.columns([1.3, 1.3, 4])
    if bar[0].button("Nuevo prospecto", type="primary", icon=":material/add:", key="sv_new"):
        dialogs.prospect_wizard(ctx)
    if leader and bar[1].button("Registrar pago", icon=":material/payments:", key="sv_pay"):
        dialogs.payment_dialog(ctx)
    st.caption("SAVA complementa el facturador del cliente (Alegra/Siigo): no emite factura ante la DIAN. Para que una comisión cuente, "
               "el cliente debe estar registrado a nombre del vendedor ANTES del cierre.")
    tabs = st.tabs(["Tablero comercial", "Tabla", "Propuestas"] + (["Pagos recibidos"] if leader else []))
    with tabs[0]:
        _board(ctx, sales)
    with tabs[1]:
        _table(ctx, sales)
    with tabs[2]:
        _proposals(ctx, sales)
    if leader:
        with tabs[3]:
            _payments(ctx)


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
    for action in pipeline.available_actions(sale, leader):
        meta = pipeline.ACTIONS[action]
        if st.button(meta["label"], icon=ACTION_ICONS.get(action, ":material/arrow_forward:"),
                     key=f"qa-{sale_id}-{action}", type="primary" if action == "cerrar" else "secondary", use_container_width=True):
            dialogs.advance_dialog(ctx, sale_id, action)


# --- Tabla con filtros y edición en línea -----------------------------------------------------------------------

def _stage_label(stage):
    return re.sub(NUMBER_PREFIX, "", stage)


def _table(ctx, sales):
    data = ctx.data
    if sales.empty:
        st.info("Aún no hay ventas.")
        return
    # etiquetas cortas (sin el «4. ») para que las 8 etapas quepan en una sola fila de filtros
    labels = {_stage_label(stage): stage for stage in SALE_STAGES}
    stage_filter = tables.pill_filter("Etapa", list(labels), key="sv_filter_stage")
    bar = st.columns([3, 2])
    needle = bar[0].text_input("Buscar empresa o decisor", key="sv_search", placeholder="Ferretería, Ana…", label_visibility="collapsed").strip().lower()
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

    if not bar[1].toggle("Editar en lote", key="sv_edit", help="Cambia celdas directamente y guarda todo junto."):
        rows = [{"empresa": text(r["empresa_nombre"]), "etapa": text(r["etapa_embudo"]), "producto": text(r["producto"]), "valor": to_number(r["valor_unico_cop"]),
                 "cobro": collected_pct(r), "vendedor": person_name(data["1_Usuarios"], r["vendedor_id"]) if text(r["vendedor_id"]) else "",
                 "decisor": text(r["contacto_nombre"]), "telefono": text(r["telefono"]), "pago": text(r["forma_pago"]), "cierre": text(r["fecha_cierre"])}
                for _, r in view.iterrows()]
        tables.rich_table([
            {"key": "empresa", "label": "Cliente", "kind": "stack", "extra": "producto", "width": "17%"},
            {"key": "etapa", "label": "Etapa", "kind": "pill", "tones": tables.STAGE_TONES, "strip_prefix": True, "width": "18%"},
            {"key": "valor", "label": "Valor", "kind": "money", "width": "11%"},
            {"key": "cobro", "label": "Cobrado", "kind": "progress", "tone": "success", "width": "9%"},
            {"key": "vendedor", "label": "Vendedor", "kind": "person", "width": "11%"},
            {"key": "decisor", "label": "Decisor", "kind": "text", "width": "10%"},
            {"key": "telefono", "label": "Teléfono", "kind": "muted", "nowrap": True, "width": "12%"},
            {"key": "cierre", "label": "Cierre", "kind": "date", "width": "12%"}],
            rows,
            empty=("No hay ventas con esos filtros", "Quita un filtro o crea un prospecto nuevo."), icon="search")
        st.caption(f"{plural(len(rows), 'venta')}. Activa «Editar en lote» para corregir decisor, teléfono o forma de pago.")
        return
    frame = pd.DataFrame({
        "venta_id": view["venta_id"].map(text), "Empresa": view["empresa_nombre"].map(text),
        "Etapa": view["etapa_embudo"].map(text), "Producto": view["producto"].map(text),
        "Valor (COP)": view["valor_unico_cop"].map(tables.number_or_none), "Cobro": [collected_pct(r) for _, r in view.iterrows()],
        "Vendedor": view["vendedor_id"].map(lambda v: person_name(data["1_Usuarios"], v) if text(v) else ""),
        "Decisor": view["contacto_nombre"].map(text), "Teléfono": view["telefono"].map(text), "Forma de pago": view["forma_pago"].map(text),
        "Cierre": view["fecha_cierre"].map(tables.to_date),
    })
    config = {"venta_id": None, "Valor (COP)": tables.money_column("Valor (COP)"), "Cobro": tables.progress_column("Cobro"), "Cierre": tables.date_column("Cierre")}
    changes = tables.editable_table(frame, "venta_id", list(INLINE_FIELDS), config, "sv_editor")
    if tables.save_bar(changes):
        mapped = {row_id: {INLINE_FIELDS[c]: v for c, v in cols.items()} for row_id, cols in changes.items()}
        if attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "2_Clientes_Ventas", "venta_id", mapped,
                lambda sheets, fresh, rid, cols: auth.check_edit_sale(sheets, fresh, rid, cols), "edición en línea de ventas"), ok="Cambios guardados"):
            st.rerun()
    st.caption("La etapa cambia con los botones del Tablero comercial (así se crean solas las tareas y reuniones que siguen).")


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
    try:
        content = build_proposal(sale, parameters, seller, today().strftime("%d/%m/%Y"))
        left.download_button("Descargar propuesta (.docx)", content, file_name=f"Propuesta SAVA - {text(sale['empresa_nombre'])[:40]}.docx",
                             icon=":material/download:", type="primary",
                             mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    except Exception as exc:
        left.error(f"No se pudo generar la propuesta ({type(exc).__name__}).")
    if integrations.google_ready(ctx):
        if right.button("Crear en Google Docs (vinculada al cliente)", icon=":material/description:", key="proposal-gdoc"):
            url = integrations.create_proposal_doc(ctx, sale)
            if url:
                st.link_button("Abrir en Google Docs", url)
    else:
        right.caption("Conecta Google Workspace para crear la propuesta como Google Doc con un clic.")
    st.caption("Usa los precios de la venta o la lista oficial de 0_Parametros. Revísala antes de enviarla; los descuentos solo los aprueba la dirección.")


# --- Pagos (solo dirección) -------------------------------------------------------------------------------------

def _payments(ctx):
    payments, sales, users = ctx.data["8_Pagos"], ctx.data["2_Clientes_Ventas"], ctx.data["1_Usuarios"]
    if payments.empty:
        st.info("Aún no hay pagos registrados. Usa «Registrar pago» cuando el dinero entre a la cuenta del CEO.")
        return
    ordered = payments.assign(_d=payments["fecha_pago"].map(text)).sort_values("_d", ascending=False)
    rows = [{"fecha": text(r["fecha_pago"]), "cliente": sale_label(sales, r["venta_id"]), "concepto": text(r["concepto"]), "monto": to_number(r["monto_cop"]),
             "quien": person_name(users, r["registrado_por_id"]), "notas": text(r["notas"])} for _, r in ordered.iterrows()]
    tables.rich_table([
        {"key": "fecha", "label": "Fecha", "kind": "date"}, {"key": "cliente", "label": "Cliente", "kind": "strong"},
        {"key": "concepto", "label": "Concepto", "kind": "pill", "tone": "info"}, {"key": "monto", "label": "Monto", "kind": "money"},
        {"key": "quien", "label": "Registró", "kind": "person"}, {"key": "notas", "label": "Notas", "kind": "muted"}], rows)
    st.caption(f"Total registrado: {cop(sum(to_number(v) or 0.0 for v in payments['monto_cop']))}")
