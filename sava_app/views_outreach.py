"""Ventas → WhatsApp: registrar negocios visitados, enviar el mensaje con un clic y seguir la respuesta."""
import re
from datetime import datetime, time
from html import escape

import streamlit as st

from sava_app import auth, outreach, outreach_ai, tables, theme
from sava_app.data import new_id
from sava_app.schema import COT, OUTREACH_SHEET, QUALIFICATION_QUESTIONS, text, to_number, truthy
from sava_app.ui import attempt, long_date, pending_id, person_name, view_switch

STATE_TONES = {"Por escribir": "info", "Enviado": "warning", "Respondió": "success", "Interesado": "success", "En el embudo": "success",
               "Sin respuesta": "neutral", "No contactar": "danger"}
PAGE = 10


def _md(value):
    """Texto de la hoja dentro de Markdown: sin que un asterisco o un corchete cambie el formato."""
    return re.sub(r"([\\`*_{}\[\]<>#$~|])", r"\\\1", value)


def _now():
    return datetime.now(COT)


def outreach_view(ctx):
    frame = ctx.data[OUTREACH_SHEET]
    with st.container(horizontal=True, horizontal_alignment="center", key="wa-top"):
        if st.button("Agregar negocio", icon=":material/add_business:", key="wa_add", type="primary"):
            business_dialog(ctx)
        if st.button("Pegar lista", icon=":material/content_paste:", key="wa_paste"):
            paste_dialog(ctx)
    if frame.empty:
        theme.empty_state("Aún no hay negocios visitados", "Agrega el primero o pega tu lista. El mensaje sale listo y tú lo envías con un clic.", "forum")
        return
    view = view_switch(["Por enviar", "Respuestas", "Negocios"], "wa_view")
    {"Por enviar": _queue, "Respuestas": _waiting, "Negocios": _all}[view](ctx, frame)


def _sender(ctx):
    return lambda row: person_name(ctx.data["1_Usuarios"], row["responsable_id"])


def _title(row):
    place = f" · {text(row['ciudad'])}" if text(row["ciudad"]) else ""
    return text(row["negocio_nombre"]), f"{text(row['giro'])}{place} · mensaje {outreach.step_of(row)} de {outreach.MAX_UNANSWERED}"


# --- Enviar con un clic ------------------------------------------------------------------------------------------------

def _register(ctx, prospect_id, message, sent):
    attempt(ctx, lambda: outreach.mark_sent(ctx.store, ctx.user, prospect_id, message, sent, _now()), ok="WhatsApp abierto y envío registrado")


def _message(ctx, row):
    return text(row["mensaje"]) or outreach_ai.template_draft(row, _sender(ctx)(row))["mensaje"]


def send_button(ctx, row, open_now):
    """Argumentos del botón que abre WhatsApp con el mensaje escrito y registra el envío; None si hoy no se le escribe."""
    if not outreach.is_due(row, _now().date()):
        return None
    prospect_id, sent, message = text(row[outreach.KEY]), int(to_number(row["mensajes_enviados"]) or 0), _message(ctx, row)
    blocked = bool(outreach.message_issues(message))
    return {"label": text(row["telefono"]), "url": outreach.whatsapp_link(row["telefono"], message), "icon": ":material/send:",
            "key": f"wa_send_{prospect_id}_{sent}", "on_click": _register, "args": (ctx, prospect_id, message, sent), "disabled": blocked or not open_now,
            "help": "Corrige el mensaje antes de enviarlo" if blocked else "Abre WhatsApp con el mensaje listo" if open_now else "Fuera del horario permitido"}


def _queue(ctx, frame):
    now = _now()
    due = outreach.queue(frame, now.date())
    missing = sum(1 for _, r in frame.iterrows() if not truthy(r["autorizacion_datos_1581"]) and text(r["estado"]) == "Por escribir")
    if missing:
        st.caption(f"{missing} {'negocio' if missing == 1 else 'negocios'} sin autorización de datos: agrégala en «Negocios» para poder escribirles.")
    if not due:
        theme.empty_state("Nada por enviar hoy", "Los recordatorios aparecen aquí solos a los tres días.", "done_all")
        return
    open_now = outreach.can_write_now(now)
    if not open_now:
        when = outreach.next_window(now)
        st.info(f"Fuera del horario permitido por la Ley 2300 de 2023. Los botones se activan el {long_date(when)} a las {when.hour}:00.")
    pending = [r for r in due if text(r["mensaje_origen"]) not in ("IA", "Editado")]
    if ctx.config.gemini and pending:
        count = min(len(pending), outreach_ai.BATCH_LIMIT)
        if st.button(f"Personalizar {count} con IA", icon=":material/auto_awesome:", key="wa_ai_all"):
            _personalize(ctx, pending)
    for left, right in zip(due[:PAGE:2], [*due[1:PAGE:2], None] if len(due[:PAGE]) % 2 else due[1:PAGE:2]):
        for column, row in zip(st.columns(2, gap="medium"), (left, right)):
            if row is not None:
                with column:
                    _card(ctx, row, open_now)
    if len(due) > PAGE:
        st.caption(f"Se muestran {PAGE} de {len(due)}. Al enviar aparecen los siguientes.")


def _personalize(ctx, rows):
    with st.spinner("La IA está leyendo cada negocio…"):
        drafts, notes = outreach_ai.prepare(rows, _sender(ctx), ctx.config.gemini)
    for note in notes:
        st.warning(note + " Quedó el mensaje de plantilla.")
    ready = {k: v for k, v in drafts.items() if v["origen"] == "IA"}
    if ready and attempt(ctx, lambda: outreach.save_drafts(ctx.store, ctx.user, ready), ok=f"{len(ready)} mensaje(s) personalizados") and not notes:
        st.rerun()


def _bubble(message):
    """El mensaje tal como se verá en WhatsApp: escapado y con sus saltos de línea."""
    return escape(message.strip()).replace("\n", "<br>")


def _card(ctx, row, open_now):
    prospect_id = text(row[outreach.KEY])
    name, meta = _title(row)
    message = _message(ctx, row)
    with st.container(border=True, key=f"wacard-{prospect_id}"):
        st.markdown(f"**{_md(name)}**")
        st.caption(meta)
        st.markdown(f'<div class="wa-bubble">{_bubble(message)}</div>', unsafe_allow_html=True)
        for issue in outreach.message_issues(message):
            st.warning(issue)
        with st.container(horizontal=True, vertical_alignment="center", key=f"wagocard-{prospect_id}"):
            st.link_button(**send_button(ctx, row, open_now) | {"label": "Enviar por WhatsApp", "type": "primary"})
            if st.button("Cambiar mensaje", key=f"wa_msg_{prospect_id}", icon=":material/edit:", type="tertiary"):
                message_dialog(ctx, row, message)
        if text(row["estado"]) == "Respondió":
            _answer_buttons(ctx, row, ("Interesado", "No contactar"))


@st.dialog("Mensaje de WhatsApp", width="large")
def message_dialog(ctx, row, message):
    prospect_id = text(row[outreach.KEY])
    fallback = outreach_ai.template_draft(row, _sender(ctx)(row))
    st.caption(f"{text(row['negocio_nombre'])} · Problema probable: {text(row['analisis']) or fallback['analisis']}")
    st.caption(f"Qué ofrecer: {outreach.advice(row)[1]}")
    edited = st.text_area("Mensaje", value=message, height=300, key=f"wa_text_{prospect_id}")
    issues = outreach.message_issues(edited)
    for issue in issues:
        st.warning(issue)
    with st.container(horizontal=True):
        if st.button("Guardar mensaje", type="primary", key="wa_text_save", disabled=bool(issues)):
            draft = {"mensaje": edited, "origen": "Editado", "analisis": text(row["analisis"]) or fallback["analisis"]}
            if attempt(ctx, lambda: outreach.save_drafts(ctx.store, ctx.user, {prospect_id: draft}), ok="Mensaje guardado"):
                st.rerun()
        if ctx.config.gemini and st.button("Escribirlo con IA", key=f"wa_ai_{prospect_id}", icon=":material/auto_awesome:"):
            _personalize(ctx, [row])


# --- Respuestas y paso al embudo --------------------------------------------------------------------------------

STATE_LABEL = {"Respondió": "Respondió", "Interesado": "Le interesa", "Sin respuesta": "Cerrar sin respuesta", "No contactar": "No escribir más"}


def _answer_buttons(ctx, row, states):
    prospect_id = text(row[outreach.KEY])
    for column, state in zip(st.columns(len(states)), states):
        if column.button(STATE_LABEL[state], key=f"wa_{state}_{prospect_id}", use_container_width=True):
            if attempt(ctx, lambda: outreach.set_state(ctx.store, ctx.user, prospect_id, state), ok=STATE_LABEL[state]):  # noqa: B023 - se ejecuta aquí
                st.rerun()


def _waiting(ctx, frame):
    active = [r for _, r in frame.iterrows() if text(r["estado"]) in ("Enviado", "Respondió", "Interesado") and (to_number(r["mensajes_enviados"]) or 0) >= 1]
    if not active:
        theme.empty_state("Nadie pendiente de respuesta", "Cuando registres un envío, aparecerá aquí.", "mark_chat_read")
        return
    for row in sorted(active, key=lambda r: (text(r["estado"]) != "Interesado", text(r["ultimo_envio"]))):
        with st.container(border=True):
            name, _ = _title(row)
            st.markdown(f"**{_md(name)}**")
            st.caption(f"{text(row['estado'])} · último mensaje {text(row['ultimo_envio'])[:10]} · {text(row['telefono'])}")
            state = text(row["estado"])
            if state == "Interesado":
                if st.button("Pasar al embudo", key=f"wa_deal_{text(row[outreach.KEY])}", type="primary", icon=":material/trending_up:"):
                    deal_dialog(ctx, row)
            elif state == "Respondió":
                _answer_buttons(ctx, row, ("Interesado", "Sin respuesta", "No contactar"))
            else:
                _answer_buttons(ctx, row, ("Respondió", "Interesado", "Sin respuesta", "No contactar"))
                if outreach.can_undo(row, _now().date()) and st.button("No alcancé a enviarlo", key=f"wa_undo_{text(row[outreach.KEY])}",
                                                                       icon=":material/undo:", type="tertiary"):
                    if attempt(ctx, lambda: outreach.undo_sent(ctx.store, ctx.user, text(row[outreach.KEY]), _now().date()), ok="Volvió a «Por enviar»"):  # noqa: B023
                        st.rerun()


@st.dialog("Pasar al embudo", width="large")
def deal_dialog(ctx, row):
    st.write(f"**{_md(text(row['negocio_nombre']))}** queda como prospecto, con el precio de lista.")
    product = st.radio("Le interesa", ("SAVA NFC", "SAVA Basic", "SAVA Stock (Suscripción)"), key="wa_product")
    visit = st.checkbox("Agendar visita gratis de 30 minutos en su local", value=product != "SAVA NFC", key=f"wa_visit_{product}")
    when = None
    if visit:
        left, right = st.columns(2)
        day = left.date_input("Día", value=outreach.next_visit_day(_now().date()), format="DD/MM/YYYY", key="wa_visit_day")
        hour = right.time_input("Hora", value=time(9, 0), key="wa_visit_hour")
        when = datetime.combine(day, hour)
    if st.button("Guardar", type="primary", key="wa_deal_save"):
        if attempt(ctx, lambda: outreach.to_pipeline(ctx.store, ctx.user, row, product, when), ok="Quedó en el embudo"):
            st.rerun()


# --- Registro ---------------------------------------------------------------------------------------------------------------

def _business_form(key, row=None):
    """Campos del negocio. Devuelve el diccionario que esperan ``add_businesses`` y ``edit_business``."""
    row = {} if row is None else row
    name = st.text_input("Negocio", value=text(row.get("negocio_nombre")), key=f"{key}_name")
    left, right = st.columns(2)
    trade = left.selectbox("Actividad", outreach.TRADE_NAMES, key=f"{key}_trade",
                           index=outreach.TRADE_NAMES.index(outreach.match_trade(row.get("giro"))) if row is not None and text(row.get("giro")) else 0)
    city = right.text_input("Ciudad", value=text(row.get("ciudad")) or "Buga", key=f"{key}_city")
    visited = st.date_input("Fecha de la visita", value=outreach._day(row.get("fecha_visita")) or _now().date(), format="DD/MM/YYYY", key=f"{key}_day")
    note = st.text_area("Qué viste en el local", value=text(row.get("observacion")), key=f"{key}_note", height=90,
                        placeholder="Ej. Dicta la llave a cada cliente y anota las ventas en un cuaderno.",
                        help="La IA usa esta nota. No escribas datos personales.")
    st.markdown("**Calificación**")
    before = outreach.answers_of(row) if text(row.get("filtro_4")) else [None] * 4
    options = ("Sin dato", "Sí", "No")
    answers = [{"Sí": True, "No": False}.get(st.radio(q, options, horizontal=True, key=f"{key}_q{i}", index=0 if a is None else 1 if a else 2))
               for i, (q, a) in enumerate(zip(QUALIFICATION_QUESTIONS, before))]
    consent = st.checkbox("Autorizó que SAVA guarde sus datos y le escriba por WhatsApp", value=truthy(row.get("autorizacion_datos_1581")), key=f"{key}_ok")
    phone = contact = medium = ""
    if consent:
        medium = st.selectbox("¿Cómo autorizó?", outreach.CONSENT_CHANNELS, key=f"{key}_how",
                              index=max(0, list(outreach.CONSENT_CHANNELS).index(text(row.get("autorizacion_medio"))) if text(row.get("autorizacion_medio")) else 0))
        left, right = st.columns(2)
        phone = left.text_input("WhatsApp", value=text(row.get("telefono")), placeholder="300 123 4567", key=f"{key}_phone")
        contact = right.text_input("Nombre de quien atiende (opcional)", value=text(row.get("contacto_nombre")), key=f"{key}_contact")
    else:
        st.caption("Sin autorización se guarda el negocio, pero no el teléfono ni el nombre de la persona (Ley 1581 de 2012).")
    return {"negocio_nombre": name, "giro": trade, "ciudad": city, "fecha_visita": visited, "observacion": note, "respuestas": answers,
            "consentimiento": consent, "autorizacion_medio": medium, "telefono": phone, "contacto_nombre": contact}


@st.dialog("Agregar negocio visitado", width="large")
def business_dialog(ctx):
    fields = _business_form("wa_new")
    if st.button("Guardar negocio", type="primary", key="wa_new_save"):
        fields["id"] = pending_id("outreach", "PRW")
        if attempt(ctx, lambda: outreach.add_businesses(ctx.store, ctx.user, [fields]), clear="outreach", ok="Negocio guardado"):
            st.rerun()


@st.dialog("Editar negocio", width="large")
def edit_dialog(ctx, row):
    prospect_id = text(row[outreach.KEY])
    stopped = text(row["estado"]) == "No contactar"
    if stopped:
        st.info("Este negocio pidió que no le escriban. Solo se conserva su teléfono para no volver a registrarlo.")
    fields = {} if stopped else _business_form(f"wa_edit_{prospect_id}", row)
    if not stopped and st.button("Guardar cambios", type="primary", key="wa_edit_save"):
        if attempt(ctx, lambda: outreach.edit_business(ctx.store, ctx.user, prospect_id, fields), ok="Cambios guardados"):
            st.rerun()
    with st.container(horizontal=True):
        if not stopped and st.button("No escribir más", key="wa_block", icon=":material/block:"):
            if attempt(ctx, lambda: outreach.set_state(ctx.store, ctx.user, prospect_id, "No contactar"), ok="No se le escribirá más"):
                st.rerun()
        with st.popover("Eliminar", icon=":material/delete:"):
            st.write("Borra el negocio y su teléfono. No se puede deshacer desde la app.")
            if st.button("Sí, eliminar", key="wa_delete", type="primary"):
                if attempt(ctx, lambda: outreach.delete_business(ctx.store, ctx.user, prospect_id), ok="Datos eliminados"):
                    st.rerun()


@st.dialog("Pegar lista de negocios", width="large")
def paste_dialog(ctx):
    st.caption(f"Un negocio por línea, separado por punto y coma o copiado de Excel: {outreach.LIST_HELP}")
    raw = st.text_area("Lista", key="wa_list", height=220, placeholder="Ferretería Ejemplo; 300 123 4567; ferretería; Buga; sí; anota ventas en cuaderno")
    items, errors = outreach.parse_list(raw, lambda: new_id("PRW"))
    for error in errors[:8]:
        st.warning(error)
    if items:
        ready = sum(1 for i in items if i["consentimiento"] and i["telefono"])
        st.write(f"{len(items)} negocio(s): {ready} listos para escribir y {len(items) - ready} sin autorización o sin teléfono.")
    st.caption("Marca «sí» solo en quienes te autorizaron. En los demás no se guarda el teléfono.")
    if st.button("Guardar lista", type="primary", key="wa_list_save", disabled=not items or bool(errors)):
        if attempt(ctx, lambda: outreach.add_businesses(ctx.store, ctx.user, items), ok=f"{len(items)} negocio(s) guardados"):
            st.rerun()


# --- Lista y resultados ---------------------------------------------------------------------------------------------------------

def _all(ctx, frame):
    now = _now()
    open_now = outreach.can_write_now(now)
    by_id = {text(r[outreach.KEY]): r for _, r in frame.iterrows()}
    rows = [{"id": key, "negocio": text(r["negocio_nombre"]), "detalle": " · ".join(p for p in (text(r["giro"]), text(r["ciudad"])) if p),
             "estado": text(r["estado"]), "datos": "Autorizó" if truthy(r["autorizacion_datos_1581"]) else "Falta autorización",
             "quien": person_name(ctx.data["1_Usuarios"], r["responsable_id"])} for key, r in by_id.items()]
    columns = [{"key": "negocio", "label": "Negocio", "kind": "stack", "extra": "detalle", "w": 3},
               {"key": "estado", "label": "Estado", "kind": "pill", "tones": STATE_TONES, "w": 1.4},
               {"key": "datos", "label": "Datos", "kind": "pill", "tones": {"Autorizó": "success", "Falta autorización": "warning"}, "w": 1.6}]
    if auth.is_leader(ctx.user):
        columns.append({"key": "quien", "label": "Responsable", "kind": "person", "w": 2})
    chosen = tables.data_list(rows, columns, "wa", link=lambda r: send_button(ctx, by_id[r["id"]], open_now), open_row="Abrir")
    if chosen:
        edit_dialog(ctx, by_id[next(iter(chosen))])
    if not open_now:
        when = outreach.next_window(now)
        st.caption(f"Los envíos se activan el {long_date(when)} a las {when.hour}:00 (Ley 2300 de 2023).")
    _results(ctx, frame)


def _results(ctx, frame):
    rows = outreach.results(frame, ctx.data["2_Clientes_Ventas"])
    if not rows:
        return
    theme.section("Resultados", "qué actividad responde mejor")
    total = {k: sum(r[k] for r in rows) for k in ("contactados", "respondieron", "interesados", "ventas")}
    theme.stat_strip([("Contactados", total["contactados"], ""), ("Respondieron", total["respondieron"], ""),
                      ("Interesados", total["interesados"], "ok"), ("Ventas", total["ventas"], "ok")])
    tables.rich_table([{"key": "giro", "label": "Actividad", "kind": "strong"}, {"key": "contactados", "label": "Contactados", "kind": "number"},
                       {"key": "respondieron", "label": "Respondieron", "kind": "number"}, {"key": "interesados", "label": "Interesados", "kind": "number"},
                       {"key": "ventas", "label": "Ventas", "kind": "number"}], rows)
    rate = 100 * total["interesados"] / total["contactados"]
    st.caption(f"Interesados: {total['interesados']} de {total['contactados']} ({rate:.1f} %). Referencia: las llamadas en frío de diciembre de 2026 "
               "lograron 4 de 129 (3,1 %) y ninguna visita.".replace(f"{rate:.1f}", f"{rate:.1f}".replace(".", ",")))
    if total["contactados"] < 30:
        st.caption("Con menos de 30 contactados todavía no se puede decir qué actividad responde mejor.")
