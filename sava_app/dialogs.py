"""Flujos de creación ágiles en modales (``st.dialog``): asistente por pasos, valores inteligentes y un clic para confirmar.

Los diálogos son una capa fina: toda la lógica y la autorización viven en ``actions.py`` y ``pipeline.py``.
"""
from datetime import datetime, time, timedelta

import streamlit as st

from sava_app import actions, auth, catalog, editors, integrations, payroll, pipeline, rules, sales_desk, theme
from sava_app.proposals import build_proposal
from sava_app.schema import (
    EVENT_MODALITIES, EVENT_TYPES, PRIORITIES, PAYMENT_CONCEPTS, ROLES, SALE_PRODUCTS, SEGMENTS, QUALIFICATION_QUESTIONS,
    shown, text, to_number, truthy,
)
from sava_app.ui import active_users, attempt, cop, pending_id, person_name, sale_label, today

WIZARD = "_wiz_prospect"
OFFERED_PRODUCTS = SALE_PRODUCTS  # portafolio vigente (Plan de Empresa 2026): Stock, Basic, Setup, Care y NFC


def _parameters(ctx):
    return rules.read_parameters(ctx.data["0_Parametros"])


def _people(ctx, only_self=False):
    users = active_users(ctx.data["1_Usuarios"])
    if only_self:
        users = users[users["user_id"].map(text) == ctx.user["id"]]
    return {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}


def _close(ctx, *state_keys):
    for key in state_keys:
        st.session_state.pop(key, None)
    ctx.invalidate()
    st.rerun()


# --- Nuevo prospecto: asistente de 3 pasos --------------------------------------------------------------------

@st.dialog("Nuevo prospecto", width="large")
def prospect_wizard(ctx):
    state = st.session_state.setdefault(WIZARD, {"step": 1, "data": {}})
    data, step = state["data"], state["step"]
    theme.stepper(step, 3)
    parameters = _parameters(ctx)

    if step == 1:
        st.markdown("**1 · Empresa y calificación**")
        company = st.text_input("Empresa o negocio", value=data.get("empresa_nombre", ""), key="wz_company")
        left, right = st.columns(2)
        contact = left.text_input("Decisor", value=data.get("contacto_nombre", ""), key="wz_contact")
        city = right.text_input("Ciudad", value=data.get("ciudad", ""), key="wz_city")
        phone = left.text_input("Teléfono", value=data.get("telefono", ""), key="wz_phone")
        email = right.text_input("Correo del cliente", value=data.get("correo_cliente", ""), key="wz_email")
        segment = st.radio("Segmento", SEGMENTS, horizontal=True, index=SEGMENTS.index(data.get("segmento", SEGMENTS[0])), key="wz_segment",
                           help="Guía comercial: hasta 10 empleados, suscripción; más de 10, licencia con SAVA Setup.")
        answers = [st.checkbox(q, value=data.get("calificacion", [False] * 4)[i], key=f"wz_q{i}") for i, q in enumerate(QUALIFICATION_QUESTIONS)]
        passes = sum(answers) >= 3
        st.markdown(theme.badge("Pasa a visita gratis" if passes else f"{sum(answers)}/4 · aún no califica", "#22C55E" if passes else "#F59E0B"),
                    unsafe_allow_html=True)
        if st.button("Siguiente →", type="primary", key="wz_next1"):
            if not company.strip():
                st.error("Escribe el nombre de la empresa.")
            else:
                data.update({"empresa_nombre": company, "contacto_nombre": contact, "ciudad": city, "telefono": phone, "correo_cliente": email,
                             "segmento": segment, "calificacion": answers})
                state["step"] = 2
                st.rerun(scope="fragment")
    elif step == 2:
        st.markdown("**2 · Producto y precio (automático)**")
        default_product = data.get("producto") or ("SAVA Stock (Suscripción)" if "<=10" in data.get("segmento", "") else "SAVA Stock (Licencia)")
        product = st.selectbox("Producto", OFFERED_PRODUCTS, index=OFFERED_PRODUCTS.index(default_product) if default_product in OFFERED_PRODUCTS else 0,
                               key="wz_product")
        left, right = st.columns(2)
        if "Licencia" in product:
            setup = True
            left.caption("La licencia ya incluye SAVA Setup, 12 meses de SAVA Care y 2 etiquetas SAVA NFC.")
        else:
            setup = left.checkbox("Incluye SAVA Setup (instalación y capacitación)", value=bool(data.get("incluye_setup", False)), key="wz_setup")
        forced = product in rules.CARE_REQUIRED_PRODUCTS
        care = right.checkbox("Incluye SAVA Care" + (" (obligatorio)" if forced else ""), value=True if forced else bool(data.get("incluye_care")),
                              disabled=forced, key=f"wz_care_{forced}")
        max_installments = rules.MAX_INSTALLMENTS.get(product, 1)
        installments = st.select_slider("Cuotas del pago único", options=list(range(1, max_installments + 1)),
                                        value=min(int(data.get("cuotas", 1)), max_installments), key=f"wz_inst_{product}") if max_installments > 1 else 1
        quote = rules.quote(parameters, product, setup, care, installments)
        c1, c2, c3 = st.columns(3)
        c1.metric("Pago único", cop(quote["pago_unico_cop"]))
        c2.metric("Mensualidad Care", cop(quote["mensualidad_cop"]) if quote["incluye_care"] else "—")
        c3.metric("Horas de Setup", f"{quote['horas_setup']:.0f} h" if quote["horas_setup"] else "—")
        if len(quote["cuotas"]) > 1:
            st.caption("Cuotas: " + " · ".join(f"{c['n']}) {cop(c['monto'])}" for c in quote["cuotas"]))
        seller = ctx.user["id"]
        if auth.is_leader(ctx.user):
            people = _people(ctx)
            seller = st.selectbox("Vendedor (cerrador)", list(people), format_func=people.get,
                                  index=list(people).index(data.get("vendedor_id", ctx.user["id"])) if data.get("vendedor_id", ctx.user["id"]) in people else 0,
                                  key="wz_seller")
        back, nxt = st.columns(2)
        if back.button("← Atrás", key="wz_back2"):
            state["step"] = 1
            st.rerun(scope="fragment")
        if nxt.button("Siguiente →", type="primary", key="wz_next2"):
            data.update({"producto": product, "incluye_setup": setup, "incluye_care": care or forced, "cuotas": installments, "vendedor_id": seller})
            state["step"] = 3
            st.rerun(scope="fragment")
    else:
        st.markdown("**3 · Revisión y confirmación**")
        quote = rules.quote(parameters, data["producto"], data["incluye_setup"], data["incluye_care"], data.get("cuotas", 1))
        theme.info_card(data["empresa_nombre"], f"{data['producto']} · {data.get('ciudad', '')} · vendedor: {person_name(ctx.data['1_Usuarios'], data['vendedor_id'])}",
                        f"{cop(quote['pago_unico_cop'])} + {cop(quote['mensualidad_cop'])}/mes" if quote["incluye_care"] else cop(quote["pago_unico_cop"]))
        passes = sum(data.get("calificacion", [])) >= 3
        diagnose = st.checkbox("Agendar visita gratis de 30 min (mañana 10:00)", value=passes, key="wz_diag")
        consent = st.checkbox("Cuento con la autorización de tratamiento de datos (Ley 1581 de 2012)", key="wz_consent")
        back, create = st.columns(2)
        if back.button("← Atrás", key="wz_back3"):
            state["step"] = 2
            st.rerun(scope="fragment")
        if create.button("Crear prospecto", type="primary", key="wz_create"):
            if not consent:
                st.error("Se requiere la autorización de datos (Ley 1581) antes de registrar contactos.")
            else:
                payload = dict(data) | {"venta_id": pending_id("prospect", "VTA"), "consentimiento": True}
                if attempt(ctx, lambda: pipeline.submit_prospect(ctx.store, ctx.user, payload, diagnose=diagnose), clear="prospect", ok="Prospecto registrado"):
                    _close(ctx, WIZARD)
    if st.button("Cancelar", key="wz_cancel"):
        _close(ctx, WIZARD)


# --- Tarea, reunión, pago y persona ---------------------------------------------------------------------------

@st.dialog("Nueva tarea o reunión", width="large")
def activity_dialog(ctx, day=None):
    """Una sola puerta para crear: tarea (con fecha límite) o reunión (con hora)."""
    kind = st.segmented_control("Tipo", ["Tarea", "Reunión"], default="Tarea", key="ac_kind", label_visibility="collapsed")
    if kind == "Reunión":
        _event_form(ctx, day=day)
    else:
        _task_form(ctx)


@st.dialog("Nueva tarea", width="large")
def task_dialog(ctx, sale_id=""):
    _task_form(ctx, sale_id)


@st.dialog("Agendar reunión", width="large")
def event_dialog(ctx, sale_id="", day=None):
    _event_form(ctx, sale_id, day)


def _task_form(ctx, sale_id=""):
    people = _people(ctx, only_self=not auth.is_leader(ctx.user))
    sales = ctx.data["2_Clientes_Ventas"]
    sale_ids = [""] + [text(v) for v in sales["venta_id"]]
    title = st.text_input("¿Qué hay que hacer?", placeholder="Ej. Lista de 15 pymes con inventario físico, cargadas en el CRM", key="tk_title")
    left, right = st.columns(2, gap="medium")
    assignee = left.selectbox("Responsable", list(people), format_func=people.get, index=list(people).index(ctx.user["id"]) if ctx.user["id"] in people else 0, key="tk_who")
    priority = right.selectbox("Prioridad", PRIORITIES, index=1, key="tk_prio")
    due = left.date_input("Fecha límite", value=today() + timedelta(days=3), key="tk_due", format="DD/MM/YYYY")
    hours = right.number_input("Horas estimadas", min_value=0.0, max_value=500.0, step=0.5, key="tk_hours")
    sale = st.selectbox("Venta relacionada (opcional)", sale_ids, index=sale_ids.index(sale_id) if sale_id in sale_ids else 0,
                        format_func=lambda v: sale_label(sales, v), key="tk_sale")
    description = st.text_area("Detalle (opcional)", key="tk_desc", height=100, placeholder="Contexto, entregable y criterio de listo.")
    if st.button("Crear tarea", type="primary", key="tk_save"):
        fields = {"id": pending_id("task", "TASK"), "titulo": title, "descripcion": description, "asignado_a_id": assignee, "venta_id": sale,
                  "prioridad": priority, "fecha_limite": due, "horas_estimadas": hours}
        if attempt(ctx, lambda: actions.create_task(ctx.store, ctx.user, fields), clear="task", ok="Tarea creada"):
            _close(ctx)


def _event_form(ctx, sale_id="", day=None):
    people, directory = _people(ctx, only_self=not auth.is_leader(ctx.user)), _people(ctx)
    sales = ctx.data["2_Clientes_Ventas"]
    sale_ids = [""] + [text(v) for v in sales["venta_id"]]
    kind = st.selectbox("Tipo de reunión", EVENT_TYPES, format_func=shown, key="ev_kind")
    minutes = actions.EVENT_MINUTES.get(kind, 60)
    sale = st.selectbox("Venta (opcional)", sale_ids, index=sale_ids.index(sale_id) if sale_id in sale_ids else 0,
                        format_func=lambda v: sale_label(sales, v), key="ev_sale")
    default_title = f"{kind.split(' (')[0]} · {text(sales[sales['venta_id'].map(text) == sale].iloc[0]['empresa_nombre'])}" if sale else kind
    title = st.text_input("Título", value=default_title, key=f"ev_title_{kind}_{sale}")
    left, right = st.columns(2)
    owner = left.selectbox("Responsable", list(people), format_func=people.get, index=list(people).index(ctx.user["id"]) if ctx.user["id"] in people else 0, key="ev_owner")
    modality = right.selectbox("Modalidad", EVENT_MODALITIES, key="ev_mod")
    day = left.date_input("Fecha", value=day or pipeline.default_meeting_start(today(), days=1).date(), key="ev_day", format="DD/MM/YYYY")
    start_time = right.time_input("Hora de inicio", value=time(10, 0), step=timedelta(minutes=15), key="ev_time")
    st.caption(f"Duración sugerida: {minutes} min (se calcula sola según el tipo).")
    place = st.text_input("Lugar o enlace", key="ev_place")
    guests = st.multiselect("Invitados del equipo", [k for k in directory if k != owner], format_func=directory.get, key="ev_guests")
    sync = st.checkbox("Crear también en Google Calendar (invitación, recordatorios y Meet)", key="ev_sync") if integrations.google_ready(ctx) else False
    if st.button("Agendar", type="primary", key="ev_save"):
        fields = {"id": pending_id("event", "EVT"), "tipo": kind, "titulo": title, "responsable_id": owner, "venta_id": sale,
                  "inicio": datetime.combine(day, start_time), "modalidad": modality, "lugar": place, "invitados": guests}
        row = attempt(ctx, lambda: actions.create_event(ctx.store, ctx.user, fields), clear="event", ok="Reunión agendada")
        if row:
            if sync:
                integrations.sync_event(ctx, row, [owner] + guests)
            _close(ctx)


@st.dialog("Registrar pago recibido", width="large")
def payment_dialog(ctx, sale_id=""):
    sales, payments = ctx.data["2_Clientes_Ventas"], ctx.data["8_Pagos"]
    ids = [text(v) for v in sales["venta_id"]]
    if not ids:
        st.info("Todavía no hay ventas.")
        return
    st.caption("Registra solo pagos que ya entraron a la cuenta del CEO, con soporte escrito. SAVA Care no comisiona.")
    sale_id = st.selectbox("Venta", ids, index=ids.index(sale_id) if sale_id in ids else 0, format_func=lambda v: sale_label(sales, v), key="pay_sale")
    sale = sales[sales["venta_id"].map(text) == sale_id].iloc[0]
    max_installments = rules.MAX_INSTALLMENTS.get(text(sale["producto"]), 1)
    installments = st.select_slider("Cuotas pactadas del pago único", options=list(range(1, max_installments + 1)), key=f"pay_n_{sale_id}") if max_installments > 1 else 1
    suggestion = actions.suggest_payment(sale, payments, installments)
    st.caption(f"Falta por cobrar: {cop(suggestion['pendiente'])} · próxima cuota sugerida: {cop(suggestion['monto'])}")
    left, right = st.columns(2)
    concept = left.selectbox("Concepto", PAYMENT_CONCEPTS, index=PAYMENT_CONCEPTS.index(suggestion["concepto"]), key=f"pay_c_{sale_id}")
    amount = right.number_input("Monto recibido (COP)", min_value=0.0, step=10000.0, value=float(suggestion["monto"]), key=f"pay_a_{sale_id}_{installments}")
    paid_on = left.date_input("Fecha de pago", value=today(), key="pay_date", format="DD/MM/YYYY")
    method = right.selectbox("Medio de pago", catalog.PAYMENT_METHODS, index=0, key="pay_method")
    notes = st.text_input("Notas (soporte, cuota…)", key="pay_notes")
    if st.button("Registrar pago", type="primary", key="pay_save"):
        fields = {"id": pending_id("payment", "PAG"), "venta_id": sale_id, "concepto": concept, "monto": amount, "fecha": paid_on,
                  "notas": sales_desk.method_note(method, notes)}
        if attempt(ctx, lambda: actions.register_payment(ctx.store, ctx.user, fields), clear="payment", ok="Pago registrado"):
            _close(ctx)


SALE_STATE = "_sale_desk"
OTHER_LABEL = "Otro valor (fuera del catálogo)"


def _plan_label(parameters, key):
    if key == sales_desk.OTHER_PLAN:
        return OTHER_LABEL
    plan = catalog.PLAN_BY_KEY[key]
    try:
        q = catalog.quote_plan(parameters, key)
    except ValueError:
        return f"{plan.name} · falta precio"
    if key == "nfc":
        return f"{plan.name} · {cop(catalog.price(parameters, 'precio.nfc_cop') or 0)} c/u"
    if key == "care":
        return f"{plan.name} · {cop(q['mensualidad_cop'])}/mes"
    return f"{plan.name} · {cop(q['pago_inicial_cop'])} al empezar"


@st.dialog("Nueva venta", width="large")
def sale_dialog(ctx, plan_key=None):
    """Registrar una venta en un solo paso: (opcional) datos del cliente → plan → dinero recibido."""
    parameters = _parameters(ctx)
    missing = catalog.missing_prices(parameters)
    if missing:
        st.warning("Faltan precios de la lista vigente. Ve a Ajustes → Parámetros y precios → «Actualizar lista de precios».")
    st.markdown("**1 · Cliente**")
    with_client = st.toggle("Registrar los datos del cliente", value=True, key="sd_client",
                            help="Apágalo para registrar solo la venta y el pago (por ejemplo, una venta de mostrador).")
    client, description = None, ""
    if with_client:
        left, right = st.columns(2)
        client = {"empresa_nombre": left.text_input("Negocio o cliente", key="sd_company"),
                  "contacto_nombre": right.text_input("Persona de contacto", key="sd_contact"),
                  "telefono": left.text_input("Teléfono / WhatsApp", key="sd_phone"),
                  "correo_cliente": right.text_input("Correo", key="sd_email"),
                  "ciudad": left.selectbox("Ciudad", ("Buga", "Tuluá", "Cali", "Otra"), key="sd_city"),
                  "segmento": right.selectbox("Tamaño", SEGMENTS, key="sd_segment")}
        client["consentimiento"] = st.checkbox("El cliente autorizó el tratamiento de sus datos (Ley 1581 de 2012)", key="sd_consent")
    else:
        description = st.text_input("Descripción (opcional)", placeholder="Ej. Venta de mostrador, etiquetas NFC para feria…", key="sd_desc")
        st.caption("No se guardan datos personales. Si luego quieres el cliente, complétalo en la tabla de ventas con su autorización.")

    st.markdown("**2 · Plan o producto**")
    keys = [p.key for p in catalog.PLANS] + [sales_desk.OTHER_PLAN]
    plan = st.radio("Plan", keys, index=keys.index(plan_key) if plan_key in keys else 0, format_func=lambda k: _plan_label(parameters, k),
                    key="sd_plan", label_visibility="collapsed")
    fields = {"plan": plan}
    meta = catalog.PLAN_BY_KEY.get(plan)
    left, right = st.columns(2)
    if plan == sales_desk.OTHER_PLAN:
        fields["concepto_otro"] = left.selectbox("Concepto", PAYMENT_CONCEPTS, index=PAYMENT_CONCEPTS.index("Desarrollo a la medida"), key="sd_oconcept")
        fields["valor_otro"] = int(right.number_input("Valor de la venta (COP)", min_value=0, step=10000, key="sd_ovalue"))
        fields["descripcion"] = description or st.text_input("¿Qué se vendió?", key="sd_odesc")
    else:
        if meta.setup_optional:
            fields["con_setup"] = left.checkbox(f"Agregar SAVA Setup ({cop(catalog.price(parameters, 'precio.setup_cop') or 0)})", key=f"sd_setup_{plan}")
        if plan != "care":
            nfc_default = 2 if plan == "nfc" else 0
            fields["nfc_cantidad"] = int(right.number_input("Etiquetas SAVA NFC", min_value=0, max_value=50, value=nfc_default, step=1, key=f"sd_nfc_{plan}"))
            if fields["nfc_cantidad"] >= 2:
                fields["nfc_promo"] = right.checkbox("Promoción: sigue a @savasoftware (2 por "
                                                     f"{cop(catalog.price(parameters, 'precio.nfc_promo_par_cop') or 0)})", key=f"sd_promo_{plan}")
        else:
            fields["care_meses"] = int(right.number_input("Mensualidades que paga ahora", min_value=1, max_value=12, value=1, key="sd_care_months"))
        if meta.max_installments > 1:
            fields["cuotas"] = left.select_slider("Cuotas de la entrada", options=list(range(1, meta.max_installments + 1)), key=f"sd_inst_{plan}")
    fields["descripcion"] = fields.get("descripcion") or description
    try:
        quote = sales_desk.build_quote(parameters, fields)
    except Exception as exc:  # falta un precio o un valor: se muestra y no se registra
        st.error(str(exc))
        quote = None
    if quote:
        lines = " · ".join(f"{line['detalle']} {cop(line['monto'])}" for line in quote["lineas"])
        st.caption(lines + (f" · {quote['notas'][0]}" if quote["notas"] else ""))
        m1, m2, m3 = st.columns(3)
        m1.metric("Pago al empezar", cop(quote["pago_inicial_cop"]))
        m2.metric("Mensualidad Care", cop(quote["mensualidad_cop"]) if quote["mensualidad_cop"] else "—")
        m3.metric("Mensualidades restantes", quote["mensualidades_restantes"] or "—")

    st.markdown("**3 · Dinero recibido**")
    installments = int(fields.get("cuotas") or 1)
    first = quote["pago_inicial_cop"] if quote else 0
    if quote and installments > 1:  # primera cuota de la entrada + primer mes de Care
        entry = quote["pago_inicial_cop"] - (quote["mensualidad_cop"] if meta and meta.care_required else 0)
        first = rules.installment_plan(entry, installments)[0]["monto"] + (quote["mensualidad_cop"] if meta and meta.care_required else 0)
    left, right = st.columns(2)
    received = int(left.number_input("Monto recibido hoy (COP)", min_value=0, step=10000, value=int(first),
                                     key=f"sd_amount_{plan}_{first}", help="Pon 0 si aún no ha pagado: la venta queda por cobrar."))
    method = right.selectbox("Medio de pago", catalog.PAYMENT_METHODS, index=0, key="sd_method")
    paid_on = left.date_input("Fecha", value=today(), key="sd_date", format="DD/MM/YYYY")
    people = _people(ctx)
    seller = right.selectbox("Vendió", list(people), format_func=people.get,
                             index=list(people).index(ctx.user["id"]) if ctx.user["id"] in people else 0, key="sd_seller",
                             help="Si vende la dirección no hay comisión de vendedor.")
    notes = st.text_input("Notas (opcional)", key="sd_notes", placeholder="Soporte de la transferencia, cuota, acuerdo…")
    st.caption("El pago va siempre a la cuenta de la dirección, con soporte escrito: nadie recibe efectivo.")
    if quote and received < quote["pago_inicial_cop"]:
        st.caption(f"Quedará por cobrar {cop(quote['pago_inicial_cop'] - received)} del pago al empezar.")
    st.caption("SAVA no emite factura electrónica DIAN: si el cliente la necesita, va por su facturador.")
    if st.button("Registrar venta", type="primary", key="sd_save", disabled=quote is None, icon=":material/point_of_sale:"):
        payload = fields | {"venta_id": pending_id("sale_desk", "VTA"), "pago_id": pending_id("sale_desk_pay", "PAG"),
                            "cliente": client, "vendedor_id": seller, "monto_recibido": received, "medio": method,
                            "fecha": paid_on, "notas": notes}
        result = attempt(ctx, lambda: sales_desk.register_sale(ctx.store, ctx.user, payload), clear="sale_desk", ok="Venta registrada")
        if result:
            st.session_state.pop("_pending_sale_desk_pay", None)
            _close(ctx, SALE_STATE)


@st.dialog("Agregar persona", width="large")
def person_dialog(ctx):
    parameters = _parameters(ctx)
    left, right = st.columns(2)
    name = left.text_input("Nombre completo", key="pp_name")
    email = right.text_input("Correo de Google (inicio de sesión)", key="pp_mail")
    role = left.selectbox("Rol", ROLES, index=1, key="pp_role")
    area = right.text_input("Área", key="pp_area")
    contract = left.text_input("Contrato CPS", placeholder="SAVA-CPS-2026-007", key="pp_contract")
    start = right.date_input("Fecha de inicio", value=today(), key="pp_start", format="DD/MM/YYYY")
    fee = left.number_input("Honorarios al mes (COP)", min_value=0.0, step=10000.0, value=float(to_number(parameters.get("contratista.honorarios_mes_cop")) or 130000.0), key="pp_fee")
    hours = right.number_input("Horas/mes base", min_value=0.0, max_value=300.0, value=float(to_number(parameters.get("contratista.horas_mes_base")) or 10.0), key="pp_hours")
    if st.button("Agregar persona", type="primary", key="pp_save"):
        fields = {"id": pending_id("user", "USR"), "nombre": name, "correo": email, "rol": role, "area": area, "contrato": contract,
                  "honorarios": fee, "horas": hours, "inicio": start}
        if attempt(ctx, lambda: actions.add_person(ctx.store, ctx.user, fields), clear="user", ok="Persona agregada"):
            _close(ctx)


# --- Acciones rápidas del embudo ----------------------------------------------------------------------------

@st.dialog("Acción rápida", width="large")
def advance_dialog(ctx, sale_id, action):
    sales = ctx.data["2_Clientes_Ventas"]
    sale = sales[sales["venta_id"].map(text) == sale_id].iloc[0]
    meta = pipeline.ACTIONS[action]
    theme.info_card(meta["label"], f"{text(sale['empresa_nombre'])} · hoy: {shown(sale['etapa_embudo'])}", accent="#1D4ED8")
    parameters, options = _parameters(ctx), {}
    people = _people(ctx)
    seller = text(sale["vendedor_id"]) or ctx.user["id"]
    if action == "diagnostico":
        day = st.date_input("Fecha de la visita", value=pipeline.default_meeting_start(today()).date(), key="ad_day", format="DD/MM/YYYY")
        options["when"] = datetime.combine(day, st.time_input("Hora", value=time(10, 0), step=timedelta(minutes=15), key="ad_time"))
        st.caption("Se agenda una reunión de 30 min a nombre del vendedor.")
    elif action == "propuesta":
        options["assignee_id"] = st.selectbox("¿Quién prepara la demo con los productos del prospecto?", list(people), format_func=people.get,
                                              index=list(people).index(seller) if seller in people else 0, key="ad_demo")
        st.caption("Se crea la tarea «Preparar demo (48 h)» y la propuesta queda guardada en Documentos. También puedes bajarla ya:")
        try:
            content = build_proposal(sale, parameters, person_name(ctx.data["1_Usuarios"], seller), today().strftime("%d/%m/%Y"))
            st.download_button(":material/download: Descargar propuesta (.docx)", content, file_name=f"Propuesta SAVA - {text(sale['empresa_nombre'])[:40]}.docx", key="ad_doc",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        except Exception as exc:  # la propuesta nunca bloquea la acción
            st.caption(f"No se pudo generar la propuesta ({type(exc).__name__}).")
        if integrations.google_ready(ctx) and st.button("Crear también en Google Docs", key="ad_gdoc"):
            integrations.create_proposal_doc(ctx, sale)
    elif action == "cerrar":
        order = payroll.month_closes(ctx.data, today().strftime("%Y-%m")) + 1
        st.success(f"Será la venta n.º {order} del mes: 10 % de comisión para quien vende y 5 % de bono para cada contratista.")
        for level, message in rules.sale_issues(dict(sale) | {"etapa_embudo": "5. Cierre"}, parameters, True):
            (st.error if level == "error" else st.warning)(message)
        if truthy(sale["incluye_setup"]):
            options["installer_id"] = st.selectbox("Instalador (Setup)", list(people), format_func=people.get, index=list(people).index(seller) if seller in people else 0, key="ad_inst")
            options["setup_date"] = st.date_input("Fecha límite de la instalación", value=today() + timedelta(days=7), key="ad_setup", format="DD/MM/YYYY")
            st.caption(f"Se crea la tarea de instalación ({rules.setup_hours(parameters):.0f} h, hora extra autorizada) y el seguimiento a los 7 días.")
        st.caption("Luego registra el pago recibido: la comisión se calcula sobre lo cobrado.")
    elif action == "instalar":
        options["installer_id"] = st.selectbox("Instalador", list(people), format_func=people.get, index=list(people).index(seller) if seller in people else 0, key="ad_inst2")
        day = st.date_input("Fecha de la instalación", value=pipeline.default_meeting_start(today(), days=2).date(), key="ad_iday", format="DD/MM/YYYY")
        options["when"] = datetime.combine(day, st.time_input("Hora", value=time(9, 0), step=timedelta(minutes=30), key="ad_itime"))
    confirmed = True
    if action == "perdida":
        st.warning("La venta saldrá del embudo activo y quedará registrada como perdida.")
        confirmed = st.checkbox("Confirmo marcar esta venta como perdida", key=f"ad_loss_confirm_{sale_id}")
    if st.button(f"Confirmar · {meta['label']}", type="primary", key="ad_ok", disabled=not confirmed):
        effects = attempt(ctx, lambda: pipeline.advance_sale(ctx.store, ctx.user, sale_id, action, today(), options))
        if effects and action == "propuesta":
            try:  # la propuesta queda guardada sola en los documentos de la venta
                editors.store_proposal(ctx, sale, build_proposal(sale, parameters, person_name(ctx.data["1_Usuarios"], seller), today().strftime("%d/%m/%Y")))
            except Exception:  # nunca bloquea el avance de la venta
                pass
        if effects:
            st.toast(" · ".join(effects[:3]), icon=":material/check_circle:")
            if action == "cerrar":
                st.balloons()
            _close(ctx)
