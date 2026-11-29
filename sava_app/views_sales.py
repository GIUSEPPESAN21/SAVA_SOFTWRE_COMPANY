"""Ventas y clientes: embudo, registro de prospectos, cierre, pagos recibidos y propuestas."""
import streamlit as st

from sava_app import auth, rules
from sava_app.data import DataError, append_unique, replace_values, write_change, write_multi
from sava_app.proposals import build_proposal
from sava_app.schema import CLOSED_STAGES, PAYMENT_CONCEPTS, SALE_STAGES, filter_rows, text, to_number
from sava_app.ui import active_users, attempt, cop, form_key, kpi_row, pending_id, person_name, sale_label, show_table, today

SALE_PRODUCTS = ("SAVA Stock (Licencia)", "SAVA Stock (Suscripción)", "SAVA Flow", "SAVA Setup", "SAVA Care")
SEGMENTS = ("Pyme (<=10 empleados)", "Empresa (>10 empleados)")
QUALIFICATION = (
    "Maneja inventario físico que hoy cuenta a mano o en Excel",
    "Vende por más de un canal (tienda, WhatsApp, Instagram)",
    "Quien decide la compra está en la conversación",
    "Puede pagar la entrada o la primera cuota este mes",
)


def sales_view(ctx):
    data, user = ctx.data, ctx.user
    sales = data["2_Clientes_Ventas"]
    st.caption("SAVA complementa el facturador del cliente (Alegra/Siigo): no emite factura ante la DIAN. "
               "Para que una comisión cuente, el cliente debe estar registrado a nombre del vendedor ANTES del cierre.")
    labels = ["Embudo", "Registrar prospecto", "Cambiar etapa"] + (["Pagos recibidos"] if auth.is_leader(user) else []) + ["Propuestas"]
    tabs = st.tabs(labels)
    tab_list, tab_new, tab_stage = tabs[0], tabs[1], tabs[2]
    tab_pay = tabs[3] if auth.is_leader(user) else None
    tab_prop = tabs[-1]
    with tab_new:
        _new_sale_form(ctx)
    if sales.empty:
        with tab_list:
            st.info("Todavía no hay ventas visibles para ti. Registra el primer prospecto en la pestaña «Registrar prospecto».")
        return
    tab_list.__enter__()
    if not auth.is_leader(user):
        st.caption("Ves los prospectos que registraste con todo su detalle y, de las demás ventas ligadas a tus tareas, solo lo básico.")
    _pipeline_table(ctx, sales)
    tab_list.__exit__(None, None, None)
    with tab_stage:
        _stage_form(ctx)
    if tab_pay is not None:
        with tab_pay:
            _payment_form(ctx)
    with tab_prop:
        _proposal_form(ctx)


def _pipeline_table(ctx, sales):
    data, user = ctx.data, ctx.user
    open_sales = sales[~sales["etapa_embudo"].map(text).isin(CLOSED_STAGES + ("Perdido",))]
    open_value = sum(to_number(v) or 0.0 for v in open_sales["valor_unico_cop"])
    kpi_row([("En el embudo", len(open_sales), None),
             ("Cerradas", int(sales["etapa_embudo"].map(text).isin(CLOSED_STAGES).sum()), None),
             ("Valor en el embudo", cop(open_value) if open_value else "—", None)])
    view = sales.copy()
    view["Vendedor"] = view["vendedor_id"].map(lambda v: person_name(data["1_Usuarios"], v) if text(v) else "")
    view["Valor"] = view["valor_unico_cop"].map(lambda v: cop(to_number(v)) if to_number(v) else "")
    view["Recaudado"] = view["monto_recaudado_cop"].map(lambda v: cop(to_number(v)) if to_number(v) else "")
    if auth.is_leader(user):
        columns = ["empresa_nombre", "contacto_nombre", "ciudad", "producto", "etapa_embudo", "Vendedor", "Valor", "Recaudado"]
    else:
        columns = ["empresa_nombre", "contacto_nombre", "telefono", "ciudad", "producto", "etapa_embudo", "Valor"]
    show_table(view, columns, {"empresa_nombre": "Empresa", "contacto_nombre": "Decisor", "telefono": "Teléfono", "ciudad": "Ciudad",
                               "producto": "Producto", "etapa_embudo": "Etapa"})


def _new_sale_form(ctx):
    data, user = ctx.data, ctx.user
    parameters = rules.read_parameters(data["0_Parametros"])
    employee_stages = SALE_STAGES[:4]
    stages = SALE_STAGES[:-1] if auth.is_leader(user) else employee_stages
    owners = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in active_users(data["1_Usuarios"]).iterrows()}
    with st.form(form_key("sale")):
        company = st.text_input("Empresa o negocio")
        contact = st.text_input("Decisor")
        phone, email, city = st.text_input("Teléfono"), st.text_input("Correo del cliente"), st.text_input("Ciudad")
        segment = st.selectbox("Segmento", SEGMENTS, help="Guía comercial: hasta 10 empleados, suscripción; más de 10, licencia con SAVA Setup.")
        st.markdown("**Calificación (3 de 4 pasa a diagnóstico)**")
        answers = [st.checkbox(question, key=f"q{i}-{form_key('sale')}") for i, question in enumerate(QUALIFICATION)]
        stage = st.selectbox("Etapa del embudo", stages)
        product = st.selectbox("Producto", SALE_PRODUCTS)
        setup, care = st.checkbox("Incluye SAVA Setup"), st.checkbox("Incluye SAVA Care")
        seller = user["id"]
        if auth.is_leader(user):
            seller = st.selectbox("Vendedor (cerrador)", list(owners), format_func=owners.get,
                                  index=list(owners).index(user["id"]) if user["id"] in owners else 0)
        payment = st.text_input("Forma de pago", placeholder="Pago único, 2 cuotas de $475.000…")
        consent = st.checkbox("Cuento con la autorización de tratamiento de datos (Ley 1581 de 2012)")
        if st.form_submit_button("Guardar"):
            if not company.strip():
                st.error("El nombre de la empresa es obligatorio.")
            elif not consent:
                st.error("Se requiere la autorización de datos (Ley 1581) antes de registrar contactos.")
            else:
                one_time, monthly, care_forced = rules.sale_values(parameters, product, setup, care)
                sale_id = pending_id("sale", "VTA")
                row = {
                    "venta_id": sale_id, "empresa_nombre": company.strip()[:200], "contacto_nombre": contact.strip()[:200],
                    "telefono": phone.strip()[:40], "correo_cliente": email.strip()[:200], "ciudad": city.strip()[:100],
                    "segmento": segment, "cumple_filtro_3de4": sum(answers) >= 3, "etapa_embudo": stage, "producto": product,
                    "incluye_setup": setup, "incluye_care": care or care_forced, "valor_unico_cop": one_time,
                    "valor_mensual_cop": monthly, "forma_pago": payment.strip()[:100], "monto_recaudado_cop": 0,
                    "orden_cierre_mes": "", "autorizacion_datos_1581": True, "fecha_creacion": today().isoformat(),
                    "fecha_cierre": "", "vendedor_id": seller, "covendedor_id": "",
                }
                if attempt(ctx, lambda: write_change(
                    ctx.store, user, "2_Clientes_Ventas", lambda frame: append_unique(frame, "venta_id", row),
                    "crear venta", sale_id, f"Etapa: {stage}",
                    check=lambda sheets, fresh: auth.check_create_sale(fresh, seller)), clear="sale", ok="Prospecto registrado"):
                    st.rerun()


def _stage_form(ctx):
    data, user = ctx.data, ctx.user
    sales = data["2_Clientes_Ventas"]
    mine = sales if auth.is_leader(user) else filter_rows(sales, lambda r: user["id"] in (text(r["vendedor_id"]), text(r["covendedor_id"])) and text(r["etapa_embudo"]) not in CLOSED_STAGES)
    if mine.empty:
        st.caption("No tienes ventas editables. Registra un prospecto a tu nombre primero.")
        return
    stages = SALE_STAGES if auth.is_leader(user) else SALE_STAGES[:4] + ("Perdido",)
    with st.form("update-sale"):
        sale_id = st.selectbox("Venta", [text(v) for v in mine["venta_id"]], format_func=lambda v: sale_label(sales, v))
        stage = st.selectbox("Nueva etapa", stages)
        if not auth.is_leader(user):
            st.caption("El cierre (etapa 5) lo confirma una persona líder cuando entra el pago a la cuenta del CEO.")
        if st.form_submit_button("Guardar etapa"):
            closing = stage in CLOSED_STAGES

            def update(frame):
                changes = {"etapa_embudo": stage}
                current = frame[frame["venta_id"].map(text) == sale_id]
                if closing and not current.empty and not text(current.iloc[0]["fecha_cierre"]):
                    month = today().strftime("%Y-%m")
                    closed = frame[frame["fecha_cierre"].map(text).str.startswith(month)]
                    changes.update({"fecha_cierre": today().isoformat(), "orden_cierre_mes": len(closed) + 1})
                return replace_values(frame, "venta_id", sale_id, changes)

            if attempt(ctx, lambda: write_change(
                ctx.store, user, "2_Clientes_Ventas", update, "actualizar venta", sale_id, f"Etapa: {stage}",
                check=lambda sheets, fresh: auth.check_edit_sale(sheets, fresh, sale_id, {"etapa_embudo": stage}),
            ), ok="Etapa actualizada"):
                if closing:
                    st.balloons()
                st.rerun()


def _payment_form(ctx):
    data, user = ctx.data, ctx.user
    sales = data["2_Clientes_Ventas"]
    if sales.empty:
        return
    st.caption("Registra solo pagos que ya entraron a la cuenta del CEO, con soporte escrito. Las mensualidades de SAVA Care no comisionan.")
    with st.form(form_key("payment")):
        sale_id = st.selectbox("Venta", [text(v) for v in sales["venta_id"]], format_func=lambda v: sale_label(sales, v))
        concept = st.selectbox("Concepto", PAYMENT_CONCEPTS)
        amount = st.number_input("Monto recibido (COP)", min_value=0.0, step=10000.0)
        paid_on = st.date_input("Fecha de pago", value=today())
        notes = st.text_input("Notas (soporte, cuota…)")
        if st.form_submit_button("Registrar pago"):
            if amount <= 0:
                st.error("El monto debe ser mayor que 0.")
                return
            pago_id = pending_id("payment", "PAG")
            row = {"pago_id": pago_id, "venta_id": sale_id, "fecha_pago": paid_on.isoformat(), "monto_cop": amount,
                   "concepto": concept, "registrado_por_id": user["id"], "notas": notes.strip()[:300]}

            def mutate(sheets, fresh_user):
                if not (sheets["2_Clientes_Ventas"]["venta_id"].map(text) == sale_id).any():
                    raise DataError("La venta ya no existe.")
                before = len(sheets["8_Pagos"])
                sheets["8_Pagos"] = append_unique(sheets["8_Pagos"], "pago_id", row)
                if len(sheets["8_Pagos"]) > before:  # idempotente: un reintento no suma dos veces
                    sales_ = sheets["2_Clientes_Ventas"]
                    current = to_number(sales_[sales_["venta_id"].map(text) == sale_id].iloc[0]["monto_recaudado_cop"]) or 0.0
                    sheets["2_Clientes_Ventas"] = replace_values(sales_, "venta_id", sale_id, {"monto_recaudado_cop": current + amount})

            if attempt(ctx, lambda: write_multi(
                ctx.store, user, mutate, "registrar pago", pago_id, f"{concept}: {cop(amount)}", modulo="8_Pagos",
                check=lambda sheets, fresh: auth.check_register_payment(fresh)), clear="payment", ok="Pago registrado"):
                st.rerun()


def _proposal_form(ctx):
    data, user = ctx.data, ctx.user
    sales = data["2_Clientes_Ventas"]
    editable = filter_rows(sales, lambda r: auth.is_leader(user) or user["id"] in (text(r["vendedor_id"]), text(r["covendedor_id"])))
    if editable.empty:
        st.caption("Registra un prospecto a tu nombre para generar su propuesta.")
        return
    sale_id = st.selectbox("Venta", [text(v) for v in editable["venta_id"]], format_func=lambda v: sale_label(sales, v), key="proposal-sale")
    sale = editable[editable["venta_id"].map(text) == sale_id].iloc[0]
    parameters = rules.read_parameters(data["0_Parametros"])
    seller = person_name(data["1_Usuarios"], sale["vendedor_id"]) if text(sale["vendedor_id"]) else user["nombre"]
    try:
        content = build_proposal(sale, parameters, seller, today().strftime("%d/%m/%Y"))
    except Exception as exc:
        st.error(f"No se pudo generar la propuesta ({type(exc).__name__}).")
        return
    st.download_button("Descargar propuesta (.docx)", content, file_name=f"Propuesta SAVA - {text(sale['empresa_nombre'])[:40]}.docx",
                       mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    st.caption("Usa los precios de la venta o, si faltan, la lista oficial de 0_Parametros. Revísala antes de enviarla; los descuentos solo los aprueba la dirección.")
