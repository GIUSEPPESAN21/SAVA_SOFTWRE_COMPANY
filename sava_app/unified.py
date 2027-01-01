"""Ventas y tareas en un solo registro (sin Streamlit).

Una actividad de la lista es, a la vez, la tarea por hacer, el pronóstico de venta y el prospecto:

* una **tarea** o **reunión** enlazada a una venta (``venta_id``) muestra el negocio, la etapa y el valor pronosticado de esa venta;
* un **negocio visitado** de la prospección por WhatsApp (``13_Prospeccion``) aparece como actividad con su próximo paso, aunque
  todavía no tenga tarea ni venta;
* una **venta abierta** sin nada pendiente aparece con «Definir el próximo paso», para que ningún pronóstico quede olvidado.

No cambia el contrato de datos: se apoya en los enlaces que ya existen (``3_Tareas.venta_id``, ``6_Calendario_Eventos.venta_id`` y
``13_Prospeccion.venta_id``). Por eso los datos que ya están en el libro se ven unificados desde el primer momento, sin migración
que escriba nada; los enlaces que faltan se crean, en UN commit, la primera vez que alguien programa el próximo paso de un negocio.
Todo el dinero es entero en COP y las fechas son de Colombia (America/Bogota, UTC-5).
"""
from datetime import date, datetime, timedelta

from sava_app import auth, outreach, pipeline, rules
from sava_app.data import DataError, append_unique, replace_values, write_multi
from sava_app.schema import ANONYMOUS_SEGMENT, CLOSED_STAGES, OUTREACH_SHEET, SEGMENTS, shown, text, to_number, today_cot, truthy

TASK, EVENT, PROSPECT, SALE = "tarea", "reunion", "prospecto", "venta"
LOST = "Perdido"
# Próximo paso sugerido según el estado del negocio visitado (lo que toca hacer con él).
PROSPECT_STEP = {
    "Por escribir": "Escribir por WhatsApp",
    "Enviado": "Hacer seguimiento por WhatsApp",
    "Respondió": "Responder y agendar la visita",
    "Interesado": "Agendar la visita y definir el pronóstico",
    "Sin respuesta": "Intentar otro contacto o cerrar",
    "En el embudo": "Definir el próximo paso",
}
HIDDEN_PROSPECT_STATES = ("No contactar",)  # pidió que no le escriban: no vuelve a la lista de pendientes
SALE_STEP = "Definir el próximo paso"
MEETING_MINUTES = 30


def money(value):
    """Valor en COP como entero (o None si está vacío)."""
    number = to_number(value)
    return int(round(number)) if number is not None else None


def is_open_sale(sale):
    stage = text(sale.get("etapa_embudo"))
    return bool(stage) and stage not in CLOSED_STAGES and stage != LOST


def stage_short(stage):
    """«4. Demo 48h y Propuesta» -> «Demo 48h y Propuesta»."""
    stage = shown(stage)
    return stage.split(". ", 1)[-1] if stage[:1].isdigit() else stage


def _day(value):
    raw = text(value)[:10]
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


# --- Lectura: una lista con todo -------------------------------------------------------------------------------------

def business_index(data):
    """venta_id -> datos del negocio (nombre, etapa, valor, teléfono) y prospecto enlazado."""
    prospects = {text(r["venta_id"]): r for _, r in data[OUTREACH_SHEET].iterrows() if text(r["venta_id"])}
    index = {}
    for _, sale in data["2_Clientes_Ventas"].iterrows():
        sale_id = text(sale["venta_id"])
        prospect = prospects.get(sale_id)
        index[sale_id] = {
            "venta_id": sale_id, "negocio": text(sale["empresa_nombre"]), "etapa": text(sale["etapa_embudo"]),
            "valor": money(sale["valor_unico_cop"]), "abierta": is_open_sale(sale), "producto": text(sale["producto"]),
            "telefono": text(sale["telefono"]), "vendedor_id": text(sale["vendedor_id"]),
            "prospecto_id": text(prospect["prospecto_id"]) if prospect is not None else "",
        }
    return index


def enrich(rows, data):
    """Agrega negocio, etapa y pronóstico de la venta enlazada a las filas de tareas y reuniones (``views_agenda.item_rows``)."""
    index = business_index(data)
    tasks = {text(r["tarea_id"]): text(r["venta_id"]) for _, r in data["3_Tareas"].iterrows()}
    events = {text(r["evento_id"]): text(r["venta_id"]) for _, r in data["6_Calendario_Eventos"].iterrows()}
    out = []
    for row in rows:
        sale_id = (tasks if row["clase"] == TASK else events).get(row["id"], "")
        business = index.get(sale_id, {})
        out.append(row | {
            "venta_id": sale_id, "negocio": business.get("negocio", ""), "etapa": stage_short(business.get("etapa", "")),
            "etapa_full": business.get("etapa", ""), "valor": business.get("valor") if business else None,
            "abierta": business.get("abierta", False), "telefono": business.get("telefono", ""),
            "prospecto_id": business.get("prospecto_id", ""),
        })
    return out


def pending_sale_ids(data):
    """Ventas que ya tienen algo por hacer: una tarea sin completar o una reunión programada."""
    busy = {text(r["venta_id"]) for _, r in data["3_Tareas"].iterrows() if text(r["venta_id"]) and text(r["estado"]) != "Completada"}
    busy |= {text(r["venta_id"]) for _, r in data["6_Calendario_Eventos"].iterrows() if text(r["venta_id"]) and text(r["estado"]) == "Programada"}
    return busy


def business_items(data, today, people=None):
    """Negocios sin una tarea pendiente: prospectos de WhatsApp y ventas abiertas, como actividades por programar.

    ``people``: {user_id: nombre}. Cada fila tiene la misma forma que las tareas (titulo, resp_id, dia, hecho…), así la lista
    las ordena y agrupa juntas.
    """
    people = people or {}
    busy, items = pending_sale_ids(data), []
    linked = set()
    for _, row in data[OUTREACH_SHEET].iterrows():
        state, sale_id = text(row["estado"]), text(row["venta_id"])
        if sale_id:
            linked.add(sale_id)
        if state in HIDDEN_PROSPECT_STATES or (sale_id and sale_id in busy):
            continue
        if sale_id:  # ya es venta: la representa la venta (abajo), con su pronóstico
            continue
        follow = _day(row["proximo_contacto"])
        due = follow or (today if outreach.is_due(row, today) else None)
        owner = text(row["responsable_id"])
        items.append({
            "id": text(row["prospecto_id"]), "clase": PROSPECT, "titulo": PROSPECT_STEP.get(state, SALE_STEP), "negocio": text(row["negocio_nombre"]),
            "detalle": " · ".join(p for p in (text(row["negocio_nombre"]), text(row["giro"]), text(row["ciudad"])) if p)[:110],
            "resp_id": owner, "resp": people.get(owner, "Sin asignar"), "creador": owner, "dia": due, "hora": "", "hecho": False, "done": False,
            "etiqueta": "Prospecto", "estado": state, "etapa": f"Prospecto · {state}", "etapa_full": "", "valor": None, "abierta": True,
            "late": bool(due) and due < today, "venta_id": "", "prospecto_id": text(row["prospecto_id"]), "telefono": text(row["telefono"]),
        })
    for _, sale in data["2_Clientes_Ventas"].iterrows():
        sale_id = text(sale["venta_id"])
        if not is_open_sale(sale) or sale_id in busy:
            continue
        owner = text(sale["vendedor_id"])
        items.append({
            "id": sale_id, "clase": SALE, "titulo": SALE_STEP, "negocio": text(sale["empresa_nombre"]),
            "detalle": " · ".join(p for p in (text(sale["empresa_nombre"]), text(sale["producto"])) if p)[:110],
            "resp_id": owner, "resp": people.get(owner, "Sin asignar"), "creador": owner, "dia": None, "hora": "", "hecho": False, "done": False,
            "etiqueta": "Pronóstico", "estado": text(sale["etapa_embudo"]), "etapa": stage_short(sale["etapa_embudo"]),
            "etapa_full": text(sale["etapa_embudo"]), "valor": money(sale["valor_unico_cop"]), "abierta": True, "late": False,
            "venta_id": sale_id, "prospecto_id": "", "telefono": text(sale["telefono"]),
        })
    return items


def forecast(data, today):
    """Pronóstico de ventas a partir de los mismos registros: abierto, con próximo paso este mes, prospectos y atrasos."""
    sales = data["2_Clientes_Ventas"]
    open_sales = [s for _, s in sales.iterrows() if is_open_sale(s)]
    month_ids = set()
    for _, task in data["3_Tareas"].iterrows():
        due = _day(task["fecha_limite"])
        if text(task["venta_id"]) and text(task["estado"]) != "Completada" and due and (due.year, due.month) == (today.year, today.month):
            month_ids.add(text(task["venta_id"]))
    for _, event in data["6_Calendario_Eventos"].iterrows():
        start = _day(event["fecha_inicio_iso"])
        if text(event["venta_id"]) and text(event["estado"]) == "Programada" and start and (start.year, start.month) == (today.year, today.month):
            month_ids.add(text(event["venta_id"]))
    prospects = data[OUTREACH_SHEET]
    unlinked = [r for _, r in prospects.iterrows() if not text(r["venta_id"]) and text(r["estado"]) not in HIDDEN_PROSPECT_STATES]
    return {
        "abiertas": len(open_sales),
        "valor_abierto": sum(money(s["valor_unico_cop"]) or 0 for s in open_sales),
        "valor_mes": sum(money(s["valor_unico_cop"]) or 0 for s in open_sales if text(s["venta_id"]) in month_ids),
        "ventas_mes": sum(1 for s in open_sales if text(s["venta_id"]) in month_ids),
        "prospectos": len(unlinked),
        "por_escribir": sum(1 for r in unlinked if outreach.is_due(r, today)),
    }


# --- Escritura: una actividad = tarea + pronóstico + prospecto, en un commit -----------------------------------------------

def _sale_row(sheets, fresh_user, data, today):
    """Fila nueva de venta con precio de lista (o el valor que fije la dirección), validada como en ``pipeline.submit_prospect``."""
    auth.check_create_sale(fresh_user, data["vendedor_id"])
    parameters = rules.read_parameters(sheets["0_Parametros"])
    payload = dict(data)
    if not auth.is_leader(fresh_user):
        payload.pop("valor_unico_cop", None)  # el pronóstico de lista lo calcula el sistema; los descuentos los aprueba la dirección
    row = pipeline.build_prospect_row(parameters, payload, today)
    if not (money(row["valor_unico_cop"]) or 0) and payload.get("producto") != "SAVA Care":
        raise DataError(f"Falta el precio de lista de «{payload.get('producto')}» en Parámetros (Ajustes → Cargar parámetros base).")
    errors = [m for level, m in rules.sale_issues(row, parameters, auth.is_leader(fresh_user)) if level == "error"]
    if errors:
        raise DataError(errors[0])
    return row


def _segment(consent):
    """Sin autorización de la Ley 1581 la venta se guarda sin datos personales (solo el nombre del negocio), como «sin cliente»."""
    return SEGMENTS[0] if consent else ANONYMOUS_SEGMENT


def link_prospect(sheets, fresh_user, prospect_id, product, value=None, today=None):
    """Convierte un negocio visitado en pronóstico de venta (si aún no lo es) y devuelve su ``venta_id``.

    Usa el mismo ID que «Pasar al embudo» (``VTA-<prospecto>``), así que hacer las dos cosas nunca duplica la venta. El estado de
    WhatsApp del negocio no cambia: se le puede seguir escribiendo desde la cola de WhatsApp.
    """
    today = today or today_cot()
    row = auth.check_outreach(sheets, fresh_user, prospect_id)
    current = text(row["venta_id"])
    if current:
        return current
    sale_id = f"VTA-{prospect_id}"
    sales = sheets["2_Clientes_Ventas"]
    if not (sales["venta_id"].map(text) == sale_id).any():
        if not product:
            raise DataError("Elige el producto para calcular el pronóstico de venta.")
        consent = truthy(row["autorizacion_datos_1581"])
        sale = _sale_row(sheets, fresh_user, {
            "venta_id": sale_id, "empresa_nombre": text(row["negocio_nombre"]), "contacto_nombre": text(row["contacto_nombre"]) if consent else "",
            "telefono": text(row["telefono"]) if consent else "", "ciudad": text(row["ciudad"]), "segmento": _segment(consent),
            "producto": product, "calificacion": [bool(a) for a in outreach.answers_of(row)], "consentimiento": consent,
            "vendedor_id": text(row["responsable_id"]) or fresh_user["id"], "valor_unico_cop": value,
            "etapa_embudo": "2. Contacto" if text(row["estado"]) in ("Respondió", "Interesado") else "1. Prospecto nuevo",
        }, today)
        sheets["2_Clientes_Ventas"] = append_unique(sales, "venta_id", sale)
    sheets[OUTREACH_SHEET] = replace_values(sheets[OUTREACH_SHEET], "prospecto_id", prospect_id, {"venta_id": sale_id})
    return sale_id


def _business_sale(sheets, fresh_user, business, fields, today):
    """venta_id al que queda enlazada la actividad, creando la venta o el enlace del prospecto si hace falta."""
    kind, ref = text(business.get("kind")), text(business.get("id"))
    if kind == SALE:
        auth.check_sale_access(sheets, fresh_user, ref)
        if not (sheets["2_Clientes_Ventas"]["venta_id"].map(text) == ref).any():
            raise DataError("Esa venta ya no existe.")
        return ref
    if kind == PROSPECT:
        return link_prospect(sheets, fresh_user, ref, fields.get("producto"), fields.get("valor"), today)
    if kind == "nuevo":
        name = text(business.get("nombre"))[:200]
        if not name:
            raise DataError("Escribe el nombre del negocio.")
        if not fields.get("producto"):
            raise DataError("Elige el producto para calcular el pronóstico de venta.")
        consent = bool(fields.get("consentimiento"))
        phone = outreach.normalize_phone(fields.get("telefono")) if consent else ""
        sale_id = f"VTA-{fields['id']}"
        if not (sheets["2_Clientes_Ventas"]["venta_id"].map(text) == sale_id).any():
            sale = _sale_row(sheets, fresh_user, {
                "venta_id": sale_id, "empresa_nombre": name, "contacto_nombre": text(fields.get("contacto"))[:200] if consent else "",
                "telefono": phone, "ciudad": text(fields.get("ciudad"))[:100], "segmento": _segment(consent), "producto": fields["producto"],
                "consentimiento": consent, "vendedor_id": fields["resp_id"], "valor_unico_cop": fields.get("valor"),
            }, today)
            sheets["2_Clientes_Ventas"] = append_unique(sheets["2_Clientes_Ventas"], "venta_id", sale)
        return sale_id
    return ""


def create_activity(store, user, fields, today=None):
    """Crea, en UN commit, la tarea (o reunión, si trae hora) y, si se indica un negocio, su pronóstico de venta y el enlace.

    ``fields``: id (fijo por formulario: reintentar no duplica), titulo, resp_id, dia (date | None), hora (time | None),
    negocio {kind: "venta"|"prospecto"|"nuevo"|"", id, nombre}, producto, valor (COP, solo la dirección), telefono, contacto,
    consentimiento (Ley 1581), ciudad, prioridad, descripcion. Devuelve {"venta_id", "clase", "id"}.
    """
    today = today or today_cot()
    title = text(fields.get("titulo"))[:200]
    if not title:
        raise DataError("Escribe qué hay que hacer.")
    if fields.get("valor") is not None and (money(fields["valor"]) or 0) < 0:
        raise DataError("El pronóstico no puede ser negativo.")
    if fields.get("valor") is not None:
        fields = fields | {"valor": money(fields["valor"])}
    hour = fields.get("hora")
    if hour and not fields.get("dia"):
        raise DataError("Una reunión necesita fecha.")
    result = {"venta_id": "", "clase": EVENT if hour else TASK, "id": fields["id"]}

    def mutate(sheets, fresh_user):
        sale_id = _business_sale(sheets, fresh_user, fields.get("negocio") or {}, fields, today)
        result["venta_id"] = sale_id
        owner = text(fields["resp_id"])
        if hour:
            auth.check_event(sheets, fresh_user, owner, sale_id)
            start = datetime.combine(fields["dia"], hour)
            sheets["6_Calendario_Eventos"] = append_unique(sheets["6_Calendario_Eventos"], "evento_id", {
                "evento_id": fields["id"], "tipo_evento": fields.get("tipo") or "Privada Interna", "titulo": title, "venta_id": sale_id,
                "responsable_id": owner, "fecha_inicio_iso": start.isoformat(timespec="minutes"),
                "fecha_fin_iso": (start + timedelta(minutes=MEETING_MINUTES)).isoformat(timespec="minutes"),
                "modalidad": fields.get("modalidad") or "Presencial", "ubicacion_o_link": text(fields.get("lugar"))[:500], "google_event_id": "",
                "estado": "Programada", "notas_resultado": "", "participantes_ids": "",
            })
        else:
            auth.check_create_task(sheets, fresh_user, owner, sale_id)
            due = fields.get("dia")
            sheets["3_Tareas"] = append_unique(sheets["3_Tareas"], "tarea_id", {
                "tarea_id": fields["id"], "titulo": title, "descripcion": text(fields.get("descripcion"))[:2000], "estado": "Pendiente",
                "prioridad": fields.get("prioridad") or "Media", "asignado_a_id": owner, "creado_por_id": fresh_user["id"], "venta_id": sale_id,
                "fecha_asignacion": today.isoformat(), "fecha_limite": due.isoformat() if due else "", "fecha_completada": "",
                "horas_estimadas": "", "horas_reales": "", "es_hora_extra": False, "comentarios": "",
            })

    write_multi(store, user, mutate, "crear actividad de venta", fields["id"], "Tarea, pronóstico y prospecto en un registro", modulo="3_Tareas")
    return result


def set_forecast(store, user, sale_id, value):
    """Cambia el valor pronosticado de una venta abierta (solo la dirección, como cualquier cifra de la venta)."""
    amount = money(value)
    if amount is None or amount < 0:
        raise DataError("Escribe un pronóstico en pesos, sin decimales.")

    def mutate(sheets, fresh_user):
        auth.check_edit_sale(sheets, fresh_user, sale_id, {"valor_unico_cop": amount})
        sales = sheets["2_Clientes_Ventas"]
        match = sales[sales["venta_id"].map(text) == sale_id]
        if match.empty:
            raise DataError("Esa venta ya no existe.")
        if not is_open_sale(match.iloc[0]):
            raise DataError("El pronóstico solo se cambia en ventas abiertas; una venta cerrada se corrige en Clientes.")
        sheets["2_Clientes_Ventas"] = replace_values(sales, "venta_id", sale_id, {"valor_unico_cop": amount})

    return write_multi(store, user, mutate, "cambiar pronóstico", sale_id, f"Pronóstico {amount}", modulo="2_Clientes_Ventas")


def business_options(data, user):
    """Negocios a los que se puede enlazar una actividad nueva: {clave: (etiqueta, {kind, id})}.

    Ventas abiertas visibles y negocios visitados aún sin venta (de esa persona, o todos para la dirección).
    """
    leader, options = auth.is_leader(user), {}
    for _, sale in data["2_Clientes_Ventas"].iterrows():
        if is_open_sale(sale):
            options[f"v:{text(sale['venta_id'])}"] = (f"{text(sale['empresa_nombre'])} · {stage_short(sale['etapa_embudo'])}",
                                                      {"kind": SALE, "id": text(sale["venta_id"])})
    for _, row in data[OUTREACH_SHEET].iterrows():
        if text(row["venta_id"]) or text(row["estado"]) in HIDDEN_PROSPECT_STATES:
            continue
        if leader or text(row["responsable_id"]) == user["id"]:
            options[f"p:{text(row['prospecto_id'])}"] = (f"{text(row['negocio_nombre'])} · prospecto", {"kind": PROSPECT, "id": text(row["prospecto_id"])})
    return dict(sorted(options.items(), key=lambda item: item[1][0].lower()))
