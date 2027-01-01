"""Prospección por WhatsApp de los negocios visitados (sin Streamlit): registro, mensaje, reglas de envío y resultados.

La app PREPARA el mensaje y abre WhatsApp con el texto escrito (enlace ``wa.me``); una persona lo revisa y pulsa enviar. No usa la
API de pago de Meta ni automatiza WhatsApp Web, que va contra sus términos y arriesga el número (ver ``docs/AGENTE_WHATSAPP.md``).

Reglas que viven aquí y no en la interfaz:
* sin autorización de datos no se guarda teléfono ni contacto (Ley 1581 de 2012, Plan de Empresa 9.5);
* solo se escribe en el horario de la Ley 2300 de 2023 y nunca en domingo o festivo;
* máximo dos mensajes sin respuesta, con tres días entre ellos; «No contactar» es definitivo.
"""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import quote

from sava_app import auth, pipeline
from sava_app.data import DataError, append_unique, cot_now, replace_values, write_multi
from sava_app.schema import CLOSED_STAGES, COT, OUTREACH_SHEET, OUTREACH_STATES, SEGMENTS, filter_rows, text, to_number, truthy

KEY = "prospecto_id"
MAX_UNANSWERED = 2          # mensajes sin respuesta antes de dejar de insistir
DAYS_BETWEEN = 3            # días entre el primer mensaje y el recordatorio
MAX_CHARS = 700
OPT_OUT = "Si prefieres que no te escriba, respóndeme NO y listo."
CONSENT_CHANNELS = ("De palabra, en la visita", "Nos escribió primero", "Por escrito o formulario")
WAITING, WON_STATES = ("Enviado",), ("Interesado", "En el embudo")
ANSWERED = ("Respondió",) + WON_STATES
MANUAL_STATES = ("Respondió", "Interesado", "Sin respuesta", "No contactar")


@dataclass(frozen=True)
class Trade:
    """Guion por actividad: qué problema suele haber, qué resuelve la NFC y cómo se pasa al inventario."""
    problem: str      # hipótesis interna para quien vende; se confirma preguntando, no se afirma al cliente
    question: str     # pregunta que hace visible el problema
    nfc: str          # qué abre la etiqueta en ese negocio
    bridge: str       # segundo mensaje: inventario y ventas
    stock: bool       # True = comercio con inventario (nicho principal de Estrategia e Identidad 2026)


PAY = "tu cliente acerca el celular y se le abre tu página de pago, con el nombre de tu negocio y tu llave"
TRADES = {
    "Ferretería": Trade(
        "Muchas referencias pequeñas: se agota lo que más rota y nadie lo nota hasta que lo piden.",
        "cuando un cliente te va a pagar por transferencia, ¿te toca dictarle la llave o buscarle el QR?", PAY,
        "¿cómo te das cuenta hoy de que se está acabando una referencia, antes de que un cliente la pida?", True),
    "Droguería": Trade(
        "Productos que se agotan o se vencen sin aviso, y pagos por transferencia que frenan la fila.",
        "cuando hay fila y alguien paga por transferencia, ¿cuánto se demora mientras le dictas la llave?", PAY,
        "¿cómo controlas hoy qué producto se está agotando y qué toca pedir?", True),
    "Agro y veterinaria": Trade(
        "Clientes que recompran cada cierto tiempo, pero no quedan conectados con el negocio.",
        "cuando un cliente necesita volver a pedir concentrado o insumos, ¿tiene tu WhatsApp a la mano?",
        "tu cliente acerca el celular y se le abre tu WhatsApp, listo para hacer el próximo pedido",
        "¿llevas en cuaderno o en Excel lo que entra y lo que sale de la bodega?", True),
    "Repuestos y motos": Trade(
        "Se pierde la venta cuando no se sabe rápido si la referencia está y dónde.",
        "cuando un cliente te va a pagar por transferencia, ¿te toca dictarle la llave o buscarle el QR?", PAY,
        "cuando te piden una referencia, ¿cuánto te demoras en saber si la tienes?", True),
    "Celulares y accesorios": Trade(
        "Mucha competencia cerca: el cliente compra una vez y no queda siguiendo al negocio.",
        "la gente que te compra un accesorio, ¿queda siguiéndote en Instagram o se va y ya?",
        "tu cliente acerca el celular y se le abre tu Instagram, o tu página de pago con tu llave",
        "entre forros, cargadores y vidrios, ¿cómo sabes cuáles se están agotando y cuáles no se mueven?", True),
    "Ropa y calzado": Trade(
        "El cliente que entra y no compra se pierde; tallas y colores se agotan sin control.",
        "la gente que entra, mira y se va, ¿queda siguiéndote en Instagram?",
        "tu cliente acerca el celular en el mostrador o el probador y se le abre tu Instagram o tu WhatsApp",
        "¿cómo llevas hoy las tallas y los colores que te quedan de cada prenda?", True),
    "Minimercado y tienda": Trade(
        "La caja no cuadra y los productos de alta rotación se agotan en hora pico.",
        "en hora pico, cuando te pagan por transferencia, ¿te toca parar para dictar la llave?", PAY,
        "al cerrar el día, ¿la caja te cuadra a la primera o te toca buscar la diferencia?", True),
    "Estanco y licorera": Trade(
        "Ventas rápidas de noche, varios medios de pago y un cuadre difícil al cierre.",
        "en una noche movida, cuando te pagan por transferencia, ¿te toca parar para dictar la llave?", PAY,
        "al cerrar la noche, ¿sabes cuántas unidades salieron y si la caja cuadra?", True),
    "Papelería y miscelánea": Trade(
        "Cientos de artículos baratos: nadie sabe qué hay hasta que lo buscan.",
        "cuando un cliente te va a pagar por transferencia, ¿te toca dictarle la llave o buscarle el QR?", PAY,
        "con tantos artículos pequeños, ¿cómo sabes qué se está acabando?", True),
    "Restaurante y comidas": Trade(
        "La carta en papel o PDF se desactualiza, y pedir o pagar depende de que pase el mesero.",
        "cuando cambias un precio o se te acaba un plato, ¿cómo se entera la gente que ya está sentada?",
        "el cliente acerca el celular en la mesa y se le abre tu carta al día, y desde ahí te puede pedir por WhatsApp",
        "¿cómo controlas hoy los insumos que se gastan y lo que se vende en el día?", False),
    "Cafetería y panadería": Trade(
        "Clientes frecuentes que no quedan conectados: nadie les avisa novedades.",
        "tus clientes de todos los días, ¿se enteran cuando sacas algo nuevo?",
        "tu cliente acerca el celular mientras paga y se le abre tu Instagram o tu carta del día",
        "¿cómo controlas hoy lo que se vende en el día y lo que sobra?", False),
    "Barbería y belleza": Trade(
        "El cliente se va contento, pero no deja la próxima cita ni sigue la cuenta donde están los trabajos.",
        "cuando un cliente sale contento, ¿deja apartada la próxima cita o toca esperar a que se acuerde?",
        "tu cliente acerca el celular antes de salir y se le abre tu WhatsApp para apartar la próxima cita, o tu Instagram",
        "¿vendes también productos? ¿Cómo llevas la cuenta de lo que tienes y lo que se vende?", False),
    "Otro": Trade(
        "Por confirmar en la conversación: cómo cobra, cómo lo encuentran y cómo controla lo que vende.",
        "cuando un cliente te va a pagar o quiere seguirte, ¿te toca dictarle la llave o el usuario?",
        "tu cliente acerca el celular y se le abre lo que tú elijas: tu página de pago, tu Instagram o tu WhatsApp",
        "¿cómo llevas hoy la cuenta de lo que tienes y lo que vendes?", False),
}
TRADE_NAMES = tuple(TRADES)
_ALIASES = {
    "ferret": "Ferretería", "drog": "Droguería", "farmac": "Droguería", "agro": "Agro y veterinaria", "veterin": "Agro y veterinaria",
    "repuest": "Repuestos y motos", "moto": "Repuestos y motos", "celular": "Celulares y accesorios", "accesor": "Celulares y accesorios",
    "ropa": "Ropa y calzado", "calzado": "Ropa y calzado", "zapat": "Ropa y calzado", "minimer": "Minimercado y tienda",
    "supermer": "Minimercado y tienda", "tienda": "Minimercado y tienda", "estanco": "Estanco y licorera", "licor": "Estanco y licorera",
    "papeler": "Papelería y miscelánea", "miscel": "Papelería y miscelánea", "restaur": "Restaurante y comidas", "comida": "Restaurante y comidas",
    "asadero": "Restaurante y comidas", "pizz": "Restaurante y comidas", "caf": "Cafetería y panadería", "panader": "Cafetería y panadería",
    "barber": "Barbería y belleza", "peluquer": "Barbería y belleza", "belleza": "Barbería y belleza", "salon": "Barbería y belleza",
    "salón": "Barbería y belleza",
}


def match_trade(value):
    """Actividad del guion a partir de lo que escriba la persona («ferreteria» -> «Ferretería»)."""
    raw = text(value).lower()
    for name in TRADE_NAMES:
        if raw == name.lower():
            return name
    return next((name for alias, name in _ALIASES.items() if alias in raw), "Otro")


# --- Teléfono y enlace ---------------------------------------------------------------------------------------

def normalize_phone(value):
    """Diez dígitos de Colombia (celular 3XX o fijo 60X), o "" si viene vacío. Lanza DataError si no es válido."""
    raw = text(value)
    if raw.endswith(".0"):  # Excel guardó el número como decimal
        raw = raw[:-2]
    digits = re.sub(r"\D", "", raw)
    if not digits:
        if raw:
            raise DataError(f"El teléfono «{raw[:20]}» no tiene números.")
        return ""
    if len(digits) == 12 and digits.startswith("57"):
        digits = digits[2:]
    if not re.fullmatch(r"3\d{9}|60\d{8}", digits):
        raise DataError("El teléfono debe tener 10 dígitos de Colombia (por ejemplo 300 123 4567).")
    return digits


def whatsapp_link(phone, message):
    return f"https://wa.me/57{normalize_phone(phone)}?text={quote(message, safe='')}"


# --- Horario permitido (Ley 2300 de 2023, art. 3 y 5) ----------------------------------------------------------

def _easter(year):
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year, f // 31, f % 31 + 1)


def colombia_holidays(year):
    """Festivos de Colombia: fijos, trasladados a lunes (Ley 51 de 1983) y los que dependen de la Pascua."""
    fixed = {date(year, m, d) for m, d in ((1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25))}
    moved = [date(year, m, d) for m, d in ((1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11))]
    easter = _easter(year)
    return (fixed | {d + timedelta(days=-d.weekday() % 7) for d in moved}
            | {easter + timedelta(days=n) for n in (-3, -2, 43, 64, 71)})


def _hours(day):
    if day.weekday() == 6 or day in colombia_holidays(day.year):
        return None
    return (8, 15) if day.weekday() == 5 else (7, 19)


def can_write_now(now):
    hours = _hours(now.date())
    return bool(hours) and hours[0] <= now.hour < hours[1]


def next_window(now):
    """Próximo momento en que se puede escribir (``now`` si ya se puede)."""
    if can_write_now(now):
        return now
    for offset in range(0, 15):
        day = now.date() + timedelta(days=offset)
        hours = _hours(day)
        if hours:
            start = datetime(day.year, day.month, day.day, hours[0], tzinfo=now.tzinfo)
            if start > now:
                return start
    raise DataError("No se encontró un horario permitido en los próximos días.")


def next_visit_day(today):
    """Próximo lunes, miércoles o viernes hábil: los días de visita gratis de Joseph."""
    day = today + timedelta(days=1)
    while day.weekday() not in (0, 2, 4) or day in colombia_holidays(day.year):
        day += timedelta(days=1)
    return day


# --- Mensaje ---------------------------------------------------------------------------------------------------

def step_of(row):
    """1 = primer mensaje; 2 = segundo (inventario y visita gratis)."""
    return 1 if (to_number(row.get("mensajes_enviados")) or 0) < 1 else 2


def _first_name(name):
    return text(name).split(" ")[0] if text(name) else ""


def template_message(row, sender, step=None):
    """Mensaje sin IA. ``sender`` es quien firma; nunca lleva precios: se dan cuando el cliente responde."""
    step = step or step_of(row)
    trade = TRADES.get(text(row["giro"]), TRADES["Otro"])
    business, contact = text(row["negocio_nombre"]), _first_name(row.get("contacto_nombre"))
    hello = f"Hola, {contact}." if contact else "Hola."
    who = f"Soy {_first_name(sender)}, de SAVA Software, en Buga."
    if step == 1:
        met = ("Gracias por escribirnos." if text(row.get("autorizacion_medio")) == CONSENT_CHANNELS[1]
               else f"Estuve en {business} y me quedó una pregunta:")
        return (f"{hello} {who} {met}\n\n{trade.question[0].upper() + trade.question[1:]}\n\n"
                f"Hacemos SAVA NFC, una etiqueta para tu negocio: {trade.nfc}. Sin descargar nada.\n\n"
                f"¿Te muestro cómo quedaría con el nombre de {business}?\n\n{OPT_OUT}")
    return (f"{hello} {who}\n\nTe dejo otra pregunta sobre {business}: {trade.bridge}\n\n"
            "Hacemos un programa que lleva tu inventario y tus ventas, y trabaja junto a tu facturador. "
            "Lo vemos en una visita gratis de 30 minutos en tu local.\n\n¿Qué día te queda mejor esta semana o la próxima?\n\n" + OPT_OUT)


_CLIENT_MESSAGES = (
    (("1. Prospecto nuevo", "2. Contacto"), "Quería saber qué pensaste de lo que hablamos para {b}. ¿Te queda bien que te visite 30 minutos esta semana o la próxima?"),
    (("3. Diagnóstico 30m",), "Te escribo por la visita gratis de 30 minutos en {b}. ¿Seguimos con lo acordado o prefieres otro día?"),
    (("4. Demo 48h y Propuesta",), "¿Pudiste ver la propuesta para {b}? Si te quedó alguna duda, la resolvemos por aquí."),
    (("5. Cierre", "6. Instalación"), "Te escribo para coordinar la instalación en {b}. ¿Qué día te queda mejor?"),
    (("7. SAVA Care",), "¿Cómo va todo con el programa en {b}? Si necesitas ayuda, cuéntame por aquí."),
)


def client_message(sale, sender):
    """Mensaje preestablecido para un cliente del embudo, según su etapa. Vacío si no se le debe escribir."""
    stage = text(sale["etapa_embudo"])
    body = next((message for stages, message in _CLIENT_MESSAGES if stage in stages), "")
    if not body:
        return ""
    contact = _first_name(sale.get("contacto_nombre"))
    hello = f"Hola, {contact}." if contact else "Hola."
    return f"{hello} Soy {_first_name(sender)}, de SAVA Software.\n\n{body.format(b=text(sale['empresa_nombre']))}"


def client_link(sale, sender, blocked=()):
    """Enlace wa.me de un cliente, o vacío si no hay teléfono válido, no autorizó sus datos o pidió que no le escriban."""
    if not truthy(sale["autorizacion_datos_1581"]):
        return ""
    try:
        phone = normalize_phone(sale["telefono"])
    except DataError:
        return ""
    message = client_message(sale, sender)
    return whatsapp_link(phone, message) if phone and message and phone not in blocked else ""


def blocked_phones(frame):
    """Teléfonos de quienes pidieron que no les escriban."""
    return {text(r["telefono"]) for _, r in frame.iterrows() if text(r["estado"]) == "No contactar" and text(r["telefono"])}


def message_issues(message):
    """Motivos por los que un mensaje NO puede salir (vacío = listo). Vale para plantilla, IA y texto editado a mano."""
    body = text(message)
    low = body.lower()
    issues = []
    if not body:
        return ["El mensaje está vacío."]
    if len(body) > MAX_CHARS:
        issues.append(f"Es muy largo: {len(body)} caracteres (máximo {MAX_CHARS}).")
    if "sava" not in low:
        issues.append("Debe decir que escribes de SAVA Software.")
    if not re.search(r"\bNO\b", body):
        issues.append("Debe ofrecer la salida: «" + OPT_OUT + "»")
    if "$" in body or re.search(r"\d{2,3}\.\d{3}|\d+\s*(mil|pesos|cop)\b", low):
        issues.append("No lleva precios: se dan cuando el cliente responde.")
    if re.search(r"\bdian\b|factura(ci[oó]n)? electr[oó]nica", low):
        issues.append("No menciones factura electrónica: SAVA no la emite.")
    if re.search(r"\d\s*%", body):
        issues.append("No uses porcentajes sin una fuente.")
    if re.search(r"[{}\[\]]", body):
        issues.append("Quedó un espacio sin completar ({ } o [ ]).")
    return issues


# --- Calificación y cola -----------------------------------------------------------------------------------------

def pack_answers(answers):
    """[True, False, True, None] -> «SNS-» (las 4 preguntas del Plan de Empresa, 4.3)."""
    return "".join("-" if a is None else "S" if a else "N" for a in (list(answers) + [None] * 4)[:4])


def answers_of(row):
    return [{"S": True, "N": False}.get(c) for c in (text(row.get("filtro_4")) + "----")[:4]]


def advice(row):
    """Qué ofrecer y con qué prioridad: (prioridad, texto). Prioridad 0 = primero."""
    answers = answers_of(row)
    yes = sum(1 for a in answers if a)
    trade = TRADES.get(text(row["giro"]), TRADES["Otro"])
    if yes >= 3:
        return 0, ("NFC para abrir y visita gratis para SAVA Stock" if answers[3] is not False
                   else "NFC para abrir y SAVA Basic si no alcanza para la entrada de Stock")
    if trade.stock:
        return 1, "NFC para abrir; confirma las 4 preguntas antes de hablar de SAVA Stock"
    return 2, "NFC para abrir; después, inventario o una web a la medida, según lo que responda"


def _day(value):
    raw = text(value)[:10]
    return date.fromisoformat(raw) if raw else None


def is_due(row, today):
    state, sent = text(row["estado"]), int(to_number(row["mensajes_enviados"]) or 0)
    if not text(row["telefono"]) or not truthy(row["autorizacion_datos_1581"]):
        return False
    if state == "Por escribir":
        return True
    if state == "Respondió":
        return sent < 2 and _day(row["ultimo_envio"]) != today
    if state == "Enviado" and sent < MAX_UNANSWERED:
        follow = _day(row["proximo_contacto"])
        return follow is None or follow <= today
    return False


def queue(frame, today):
    """Negocios a los que toca escribir hoy, del más prometedor al menos."""
    due = [row for _, row in filter_rows(frame, lambda r: is_due(r, today)).iterrows()]
    return sorted(due, key=lambda r: (text(r["estado"]) != "Respondió", advice(r)[0], text(r["fecha_creacion"]), text(r["negocio_nombre"])))


def results(frame, sales):
    """Por actividad: contactados, respondieron, interesados y ventas cerradas (de la venta enlazada)."""
    closed = {text(s["venta_id"]) for _, s in sales.iterrows() if text(s["etapa_embudo"]) in CLOSED_STAGES}
    table = {}
    for _, row in frame.iterrows():
        if (to_number(row["mensajes_enviados"]) or 0) < 1:
            continue
        item = table.setdefault(text(row["giro"]), {"giro": text(row["giro"]), "contactados": 0, "respondieron": 0, "interesados": 0, "ventas": 0})
        item["contactados"] += 1
        item["respondieron"] += text(row["estado"]) in ANSWERED
        item["interesados"] += text(row["estado"]) in WON_STATES
        item["ventas"] += text(row["venta_id"]) in closed and bool(text(row["venta_id"]))
    return sorted(table.values(), key=lambda i: (-i["ventas"], -i["interesados"], -i["contactados"], i["giro"]))


# --- Registro ------------------------------------------------------------------------------------------------------

def _clean(fields, owner_id, stamp):
    """Fila lista para guardar. Sin autorización se descartan teléfono y contacto, aunque vengan escritos."""
    name = text(fields.get("negocio_nombre"))[:150]
    if not name:
        raise DataError("Escribe el nombre del negocio.")
    consent = bool(fields.get("consentimiento"))
    medium = text(fields.get("autorizacion_medio"))
    if consent and medium not in CONSENT_CHANNELS:
        raise DataError("Indica cómo te dio la autorización de datos.")
    visited = fields.get("fecha_visita")
    return {
        KEY: fields["id"], "negocio_nombre": name, "contacto_nombre": text(fields.get("contacto_nombre"))[:120] if consent else "",
        "telefono": normalize_phone(fields.get("telefono")) if consent else "", "ciudad": text(fields.get("ciudad"))[:80],
        "giro": match_trade(fields.get("giro")), "observacion": text(fields.get("observacion"))[:500],
        "filtro_4": pack_answers(fields.get("respuestas") or []), "fecha_visita": visited.isoformat() if visited else "",
        "autorizacion_datos_1581": consent, "autorizacion_medio": medium if consent else "",
        "autorizacion_fecha": stamp[:10] if consent else "", "estado": "Por escribir", "analisis": "", "mensaje": "", "mensaje_origen": "",
        "mensajes_enviados": 0, "ultimo_envio": "", "proximo_contacto": "", "responsable_id": owner_id, "venta_id": "",
        "fecha_creacion": stamp[:10],
    }


def _reject_duplicate(sheets, row, own_id=""):
    phone = row["telefono"]
    if not phone:
        return
    for _, other in sheets[OUTREACH_SHEET].iterrows():
        if text(other["telefono"]) == phone and text(other[KEY]) != own_id:
            detail = " y pidió que no le escriban" if text(other["estado"]) == "No contactar" else ""
            raise DataError(f"Ese teléfono ya está en la lista{detail}.")
    for _, sale in sheets["2_Clientes_Ventas"].iterrows():
        digits = re.sub(r"\D", "", text(sale["telefono"]))[-10:]
        if digits == phone and text(sale["etapa_embudo"]) in CLOSED_STAGES:
            raise DataError("Ese teléfono es de un cliente de SAVA: no se le escribe como prospecto.")


def add_businesses(store, user, items, owner_id=None):
    """Registra uno o varios negocios en UN commit (idempotente por ``id``). Devuelve cuántos quedaron con teléfono."""
    owner = owner_id or user["id"]
    stamp = cot_now()
    rows = [_clean(item, owner, stamp) for item in items]
    if not rows:
        raise DataError("No hay negocios para guardar.")

    def mutate(sheets, fresh_user):
        auth.check_create_sale(fresh_user, owner)  # misma regla que las ventas: cada quien registra a su nombre
        known = {text(v) for v in sheets[OUTREACH_SHEET][KEY]}
        for row in rows:
            if row[KEY] in known:
                continue
            _reject_duplicate(sheets, row)
            sheets[OUTREACH_SHEET] = append_unique(sheets[OUTREACH_SHEET], KEY, row)

    write_multi(store, user, mutate, "registrar negocio visitado", rows[0][KEY], f"{len(rows)} negocio(s)", modulo=OUTREACH_SHEET)
    return sum(1 for row in rows if row["telefono"])


def edit_business(store, user, prospect_id, fields):
    """Corrige datos o agrega la autorización que faltaba. No cambia el historial de envíos."""
    stamp = cot_now()

    def mutate(sheets, fresh_user):
        current = auth.check_outreach(sheets, fresh_user, prospect_id)
        row = _clean({**fields, "id": prospect_id}, text(current["responsable_id"]), stamp)
        _reject_duplicate(sheets, row, prospect_id)
        keep = ("negocio_nombre", "contacto_nombre", "telefono", "ciudad", "giro", "observacion", "filtro_4", "fecha_visita",
                "autorizacion_datos_1581", "autorizacion_medio", "autorizacion_fecha")
        changes = {k: row[k] for k in keep}
        if row["autorizacion_datos_1581"] and truthy(current["autorizacion_datos_1581"]) and text(current["autorizacion_fecha"]):
            changes["autorizacion_fecha"] = text(current["autorizacion_fecha"])
        changes.update({"mensaje": "", "mensaje_origen": "", "analisis": ""})  # el mensaje se rehace con los datos nuevos
        sheets[OUTREACH_SHEET] = replace_values(sheets[OUTREACH_SHEET], KEY, prospect_id, changes)

    return write_multi(store, user, mutate, "editar negocio visitado", prospect_id, "Datos del negocio", modulo=OUTREACH_SHEET)


LIST_HELP = "Negocio; teléfono; actividad; ciudad; ¿autorizó? (sí/no); nota"


def parse_list(raw, new_id):
    """Lista pegada, un negocio por línea separado por «;» o tabulador. Devuelve (items, errores por línea)."""
    items, errors, seen = [], [], set()
    for number, line in enumerate(text(raw).splitlines(), start=1):
        if not line.strip():
            continue
        cells = [c.strip() for c in re.split(r"[;\t]", line)] + [""] * 6
        name, phone, trade, city, consent = cells[:5]
        if name.lower() in ("negocio", "nombre"):  # encabezado pegado desde Excel
            continue
        agreed = consent.lower() in ("si", "sí", "s", "x", "true", "1")
        try:
            clean_phone = normalize_phone(phone)
        except DataError as exc:
            errors.append(f"Línea {number}: {exc}")
            continue
        if not name:
            errors.append(f"Línea {number}: falta el nombre del negocio.")
            continue
        if agreed and clean_phone and clean_phone in seen:
            errors.append(f"Línea {number}: el teléfono está repetido en la lista.")
            continue
        seen.add(clean_phone)
        items.append({"id": new_id(), "negocio_nombre": name, "telefono": clean_phone, "giro": trade, "ciudad": city, "consentimiento": agreed,
                      "autorizacion_medio": CONSENT_CHANNELS[0] if agreed else "", "observacion": "; ".join(c for c in cells[5:] if c)})
    return items, errors


# --- Envío y seguimiento -----------------------------------------------------------------------------------------------

def save_drafts(store, user, drafts):
    """Guarda borradores en UN commit. ``drafts``: {id: {mensaje, origen, analisis}}."""
    def mutate(sheets, fresh_user):
        for prospect_id, draft in drafts.items():
            auth.check_outreach(sheets, fresh_user, prospect_id)
            sheets[OUTREACH_SHEET] = replace_values(sheets[OUTREACH_SHEET], KEY, prospect_id, {
                "mensaje": text(draft["mensaje"]), "mensaje_origen": draft["origen"], "analisis": text(draft.get("analisis"))[:600]})

    return write_multi(store, user, mutate, "preparar mensaje", next(iter(drafts), ""), f"{len(drafts)} mensaje(s)", modulo=OUTREACH_SHEET)


def mark_sent(store, user, prospect_id, message, sent_before, now=None):
    """Registra que la persona YA envió el mensaje. ``sent_before`` = envíos que veía en pantalla: un doble clic no cuenta dos veces."""
    now = now or datetime.now(COT)
    issues = message_issues(message)
    if issues:
        raise DataError(issues[0])

    def mutate(sheets, fresh_user):
        row = auth.check_outreach(sheets, fresh_user, prospect_id)
        sent = int(to_number(row["mensajes_enviados"]) or 0)
        if sent != sent_before:
            raise DataError("Ese envío ya estaba registrado.")
        if not is_due(row, now.date()):
            raise DataError("A ese negocio no se le puede escribir hoy.")
        sheets[OUTREACH_SHEET] = replace_values(sheets[OUTREACH_SHEET], KEY, prospect_id, {
            "estado": "Respondió" if text(row["estado"]) == "Respondió" else "Enviado", "mensajes_enviados": sent + 1,
            "ultimo_envio": now.isoformat(timespec="seconds"), "proximo_contacto": (now.date() + timedelta(days=DAYS_BETWEEN)).isoformat(),
            "mensaje": "", "mensaje_origen": "", "analisis": text(row["analisis"])})

    return write_multi(store, user, mutate, "enviar WhatsApp", prospect_id, f"Mensaje {sent_before + 1}, enviado a mano", modulo=OUTREACH_SHEET)


def can_undo(row, today):
    """El envío se registra al abrir WhatsApp; si no se mandó, se puede corregir ese mismo día."""
    return text(row["estado"]) == "Enviado" and _day(row["ultimo_envio"]) == today


def undo_sent(store, user, prospect_id, today):
    """«No lo envié»: quita el último envío registrado hoy y el negocio vuelve a la lista de hoy."""
    def mutate(sheets, fresh_user):
        row = auth.check_outreach(sheets, fresh_user, prospect_id)
        if not can_undo(row, today):
            raise DataError("Solo se corrige un envío registrado hoy.")
        sent = max(0, int(to_number(row["mensajes_enviados"]) or 0) - 1)
        sheets[OUTREACH_SHEET] = replace_values(sheets[OUTREACH_SHEET], KEY, prospect_id, {
            "estado": "Enviado" if sent else "Por escribir", "mensajes_enviados": sent, "ultimo_envio": "",
            "proximo_contacto": today.isoformat() if sent else ""})

    return write_multi(store, user, mutate, "corregir envío de WhatsApp", prospect_id, "No se envió", modulo=OUTREACH_SHEET)


def set_state(store, user, prospect_id, state):
    if state not in MANUAL_STATES or state not in OUTREACH_STATES:
        raise DataError("Estado no reconocido.")

    def mutate(sheets, fresh_user):
        row = auth.check_outreach(sheets, fresh_user, prospect_id)
        if text(row["estado"]) == "No contactar":
            raise DataError("Ese negocio pidió que no le escriban; no se puede reactivar.")
        changes = {"estado": state, "proximo_contacto": ""}
        if state == "No contactar":  # se conserva solo el teléfono, para no volver a registrarlo por error
            changes.update({"contacto_nombre": "", "mensaje": "", "analisis": "", "observacion": ""})
        sheets[OUTREACH_SHEET] = replace_values(sheets[OUTREACH_SHEET], KEY, prospect_id, changes)

    return write_multi(store, user, mutate, "estado de prospección", prospect_id, state, modulo=OUTREACH_SHEET)


def delete_business(store, user, prospect_id):
    """Borra el negocio y sus datos (derecho de supresión, Ley 1581). La venta enlazada, si existe, no se toca."""
    def mutate(sheets, fresh_user):
        auth.check_outreach(sheets, fresh_user, prospect_id)
        frame = sheets[OUTREACH_SHEET]
        sheets[OUTREACH_SHEET] = frame[frame[KEY].map(text) != prospect_id].reset_index(drop=True)

    return write_multi(store, user, mutate, "eliminar negocio visitado", prospect_id, "Datos eliminados", modulo=OUTREACH_SHEET)


def to_pipeline(store, user, row, product, diagnose_at=None, include_setup=False):
    """Interesado -> prospecto del embudo comercial, con precio de lista y, si se pide, la visita gratis agendada."""
    prospect_id = text(row[KEY])
    sale_id = f"VTA-{prospect_id}"
    data = {
        "venta_id": sale_id, "empresa_nombre": text(row["negocio_nombre"]), "contacto_nombre": text(row["contacto_nombre"]),
        "telefono": text(row["telefono"]), "ciudad": text(row["ciudad"]), "segmento": SEGMENTS[0], "producto": product,
        "calificacion": [bool(a) for a in answers_of(row)], "consentimiento": truthy(row["autorizacion_datos_1581"]),
        "vendedor_id": text(row["responsable_id"]), "incluye_setup": include_setup,
    }
    # Dos escrituras idempotentes: el ID de la venta es fijo, así que repetir tras un fallo no crea otra.
    pipeline.submit_prospect(store, user, data, diagnose=diagnose_at is not None, when=diagnose_at)

    def mutate(sheets, fresh_user):
        auth.check_outreach(sheets, fresh_user, prospect_id)
        sheets[OUTREACH_SHEET] = replace_values(sheets[OUTREACH_SHEET], KEY, prospect_id, {"estado": "En el embudo", "venta_id": sale_id, "proximo_contacto": ""})

    write_multi(store, user, mutate, "pasar al embudo", prospect_id, sale_id, modulo=OUTREACH_SHEET)
    return sale_id
