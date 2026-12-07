"""Flujo comercial de punta a punta (sin Streamlit): prospecto -> diagnóstico -> demo/propuesta -> cierre -> instalación -> Care.

Cada acción es UNA operación coherente: en un único commit cambia la etapa, crea las tareas/reuniones que siguen y deja la
bitácora. Los IDs son deterministas (``TSK-<venta>-DIAG``…), así que reintentar o pulsar dos veces no duplica nada. Comisiones,
indicadores del CEO y estado del cliente se derivan de estos mismos datos (``payroll`` y ``insights`` los calculan en vivo).
"""
from datetime import datetime, time, timedelta

from sava_app import auth, rules
from sava_app.data import DataError, append_unique, replace_values, write_multi
from sava_app.schema import CLOSED_STAGES, NON_PROGRAM_PRODUCTS, SALE_STAGES, text, to_number, today_cot, truthy

STAGE_ORDER = tuple(stage for stage in SALE_STAGES if stage != "Perdido")
ACTIONS = {
    "diagnostico": {"label": "Pasar a Diagnóstico", "target": "3. Diagnóstico 30m", "icon": ":material/search:"},
    "propuesta": {"label": "Generar propuesta", "target": "4. Demo 48h y Propuesta", "icon": ":material/description:"},
    "cerrar": {"label": "Cerrar venta", "target": "5. Cierre", "icon": ":material/check_circle:"},
    "instalar": {"label": "Programar Setup", "target": "6. Instalación", "icon": ":material/build:"},
    "care": {"label": "Activar SAVA Care", "target": "7. SAVA Care", "icon": ":material/favorite:"},
    "perdida": {"label": "Perdida", "target": "Perdido", "icon": ":material/close:"},
}
LEADER_ONLY = {"cerrar", "instalar", "care"}  # el cierre y lo que sigue lo confirma la dirección (los pagos van a su cuenta)


def stage_index(stage):
    return STAGE_ORDER.index(stage) if stage in STAGE_ORDER else -1


def available_actions(sale, is_leader):
    """Acciones rápidas que tienen sentido para la etapa actual de la venta."""
    stage = text(sale.get("etapa_embudo"))
    if stage == "Perdido":
        return []
    number = stage_index(stage)
    keys = []
    if number in (0, 1):
        keys.append("diagnostico")
    elif number == 2:
        keys.append("propuesta")
    elif number == 3:
        keys.append("cerrar")
    elif number == 4:
        if truthy(sale.get("incluye_setup")):
            keys.append("instalar")
        if truthy(sale.get("incluye_care")):
            keys.append("care")
    elif number == 5 and truthy(sale.get("incluye_care")):
        keys.append("care")
    if 0 <= number < 4:
        keys.append("perdida")
    return [k for k in keys if is_leader or k not in LEADER_ONLY]


def _task(task_id, title, description, assignee, creator, sale_id, today, due, hours=0, priority="Media", extra=False):
    return {
        "tarea_id": task_id, "titulo": title[:200], "descripcion": description[:500], "estado": "Pendiente", "prioridad": priority,
        "asignado_a_id": assignee, "creado_por_id": creator, "venta_id": sale_id, "fecha_asignacion": today.isoformat(),
        "fecha_limite": due.isoformat(), "horas_estimadas": hours or "", "es_hora_extra": bool(extra),
        "comentarios": "Creada automáticamente por el flujo comercial.",
    }


def _event(event_id, kind, title, sale_id, owner, start, minutes, modality="Presencial", place=""):
    return {
        "evento_id": event_id, "tipo_evento": kind, "titulo": title[:200], "venta_id": sale_id, "responsable_id": owner,
        "fecha_inicio_iso": start.isoformat(timespec="minutes"), "fecha_fin_iso": (start + timedelta(minutes=minutes)).isoformat(timespec="minutes"),
        "modalidad": modality, "ubicacion_o_link": place, "estado": "Programada",
    }


def default_meeting_start(today, days=1, hour=10):
    day = today + timedelta(days=days)
    while day.weekday() >= 5:  # sábado/domingo -> lunes
        day += timedelta(days=1)
    return datetime.combine(day, time(hour, 0))


def schedule_diagnosis(sheets, sale, owner, today, when=None):
    """Reunión de diagnóstico de 30 min (idempotente por venta). Devuelve True si la creó."""
    sale_id = text(sale["venta_id"])
    start = when or default_meeting_start(today)
    before = len(sheets["6_Calendario_Eventos"])
    sheets["6_Calendario_Eventos"] = append_unique(sheets["6_Calendario_Eventos"], "evento_id", _event(
        f"EVT-{sale_id}-DIAG", "Diagnóstico Cliente (30m)", f"Diagnóstico · {text(sale['empresa_nombre'])}", sale_id, owner, start, 30,
        place=text(sale.get("ciudad", ""))))
    return len(sheets["6_Calendario_Eventos"]) > before


def apply_stage(sheets, actor, sale_id, target, today=None, options=None):
    """Cambia la etapa de una venta y crea lo que sigue, sobre ``sheets``. Devuelve mensajes de lo hecho."""
    today, options = today or today_cot(), options or {}
    sales = sheets["2_Clientes_Ventas"]
    match = sales[sales["venta_id"].map(text) == sale_id]
    if match.empty:
        raise DataError("La venta ya no existe.")
    sale = match.iloc[0]
    current = text(sale["etapa_embudo"])
    if target == current:
        return ["La venta ya estaba en esa etapa."]
    if target != "Perdido" and current != "Perdido" and stage_index(current) >= stage_index(target):
        return [f"La venta ya está en una etapa posterior ({current})."]
    auth.check_edit_sale(sheets, actor, sale_id, {"etapa_embudo": target})
    parameters = rules.read_parameters(sheets["0_Parametros"])
    candidate = dict(sale) | {"etapa_embudo": target}
    errors = [m for level, m in rules.sale_issues(candidate, parameters, auth.is_leader(actor)) if level == "error"]
    if target in CLOSED_STAGES and errors:
        raise DataError(errors[0])

    company, seller = text(sale["empresa_nombre"]), text(sale["vendedor_id"]) or actor["id"]
    changes, effects = {"etapa_embudo": target}, [f"Etapa: {target}"]
    tasks, events = sheets["3_Tareas"], sheets["6_Calendario_Eventos"]

    def add_task(row):
        nonlocal tasks
        before = len(tasks)
        tasks = append_unique(tasks, "tarea_id", row)
        if len(tasks) > before:
            effects.append(f"Tarea creada: {row['titulo']}")

    if target == "3. Diagnóstico 30m":
        sheets["6_Calendario_Eventos"] = events
        if schedule_diagnosis(sheets, sale, seller, today, options.get("when")):
            effects.append("Reunión de diagnóstico agendada")
        events = sheets["6_Calendario_Eventos"]
    elif target == "4. Demo 48h y Propuesta":
        add_task(_task(f"TSK-{sale_id}-DEMO", f"Preparar demo con los productos de {company} (48 h)",
                       "Cargar 10 a 20 productos reales del prospecto antes de la demo.", options.get("assignee_id") or seller, actor["id"],
                       sale_id, today, today + timedelta(days=2), priority="Alta"))
    elif target == "5. Cierre":
        month = today.strftime("%Y-%m")
        closed = sales[(sales["fecha_cierre"].map(text).str.startswith(month)) & (sales["venta_id"].map(text) != sale_id)
                       & ~sales["producto"].map(text).isin(NON_PROGRAM_PRODUCTS)]
        if not text(sale["fecha_cierre"]):
            if text(sale["producto"]) in NON_PROGRAM_PRODUCTS:  # Setup, NFC o Care solos: no suben el escalón del mes
                changes.update({"fecha_cierre": today.isoformat(), "orden_cierre_mes": max(1, len(closed))})
                effects.append("Cierre registrado (no suma al escalón: no es un programa)")
            else:
                changes.update({"fecha_cierre": today.isoformat(), "orden_cierre_mes": len(closed) + 1})
                effects.append(f"Cierre registrado: venta n.º {len(closed) + 1} del mes (define el escalón de comisión)")
        if truthy(sale["incluye_setup"]):
            add_task(_task(f"TSK-{sale_id}-SETUP", f"Instalación SAVA Setup · {company}",
                           "Instalación en el negocio, carga del inventario y capacitación de hasta 10 personas.",
                           options.get("installer_id") or seller, actor["id"], sale_id, today,
                           options.get("setup_date") or today + timedelta(days=7), hours=rules.setup_hours(parameters), priority="Alta", extra=True))
        if options.get("follow_up", True):
            add_task(_task(f"TSK-{sale_id}-CARE7", f"Llamada a los 7 días y pedir testimonio · {company}",
                           "Seguimiento posventa: confirmar que el programa funciona, pedir testimonio y referidos.", seller, actor["id"],
                           sale_id, today, today + timedelta(days=7)))
    elif target == "6. Instalación":
        setup_id = f"TSK-{sale_id}-SETUP"
        if (tasks["tarea_id"].map(text) == setup_id).any():
            tasks = replace_values(tasks, "tarea_id", setup_id, {"estado": "En progreso"})
        when = options.get("when") or default_meeting_start(today, days=2, hour=9)
        before = len(events)
        events = append_unique(events, "evento_id", _event(f"EVT-{sale_id}-SETUP", "Instalación SAVA Setup", f"Instalación · {company}", sale_id,
                                                           options.get("installer_id") or seller, when, 240, place=text(sale.get("ciudad", ""))))
        if len(events) > before:
            effects.append("Instalación agendada en el calendario")
    sheets["3_Tareas"], sheets["6_Calendario_Eventos"] = tasks, events
    sheets["2_Clientes_Ventas"] = replace_values(sheets["2_Clientes_Ventas"], "venta_id", sale_id, changes)
    return effects


def advance_sale(store, user, sale_id, action, today=None, options=None):
    """Acción rápida de un clic: UN commit con el cambio de etapa, lo que sigue y la bitácora."""
    if action not in ACTIONS:
        raise DataError("Acción desconocida.")
    if action in LEADER_ONLY and not auth.is_leader(user):
        raise auth.AccessError("Esa acción la confirma una persona líder.")
    effects = []

    def mutate(sheets, fresh_user):
        effects.extend(apply_stage(sheets, fresh_user, sale_id, ACTIONS[action]["target"], today, options))

    write_multi(store, user, mutate, f"flujo: {ACTIONS[action]['label']}", sale_id, f"Acción: {ACTIONS[action]['label']}",
                modulo="2_Clientes_Ventas")
    return effects


def build_prospect_row(parameters, data, today):
    """Fila de ``2_Clientes_Ventas`` con precios, Care y valores calculados automáticamente."""
    product = data["producto"]
    q = rules.quote(parameters, product, bool(data.get("incluye_setup")), bool(data.get("incluye_care")), data.get("cuotas", 1))
    answers = list(data.get("calificacion") or [])
    unique = to_number(data.get("valor_unico_cop"))
    return {
        "venta_id": data["venta_id"], "empresa_nombre": text(data["empresa_nombre"])[:200], "contacto_nombre": text(data.get("contacto_nombre"))[:200],
        "telefono": text(data.get("telefono"))[:40], "correo_cliente": text(data.get("correo_cliente"))[:200], "ciudad": text(data.get("ciudad"))[:100],
        "segmento": data.get("segmento", ""), "cumple_filtro_3de4": sum(1 for a in answers if a) >= 3 if answers else "",
        "etapa_embudo": data.get("etapa_embudo") or "1. Prospecto nuevo", "producto": product, "incluye_setup": bool(data.get("incluye_setup")),
        "incluye_care": q["incluye_care"], "valor_unico_cop": unique if unique is not None else q["pago_unico_cop"],
        "valor_mensual_cop": q["mensualidad_cop"], "forma_pago": text(data.get("forma_pago"))[:100] or _payment_text(q),
        "monto_recaudado_cop": 0, "orden_cierre_mes": "", "autorizacion_datos_1581": bool(data.get("consentimiento")),
        "fecha_creacion": today.isoformat(), "fecha_cierre": "", "vendedor_id": data["vendedor_id"], "covendedor_id": "",
    }


def _payment_text(q):
    if len(q["cuotas"]) <= 1:
        return "Pago único"
    return f"{len(q['cuotas'])} cuotas de $" + f"{q['cuotas'][0]['monto']:,.0f}".replace(",", ".")


def submit_prospect(store, user, data, today=None, diagnose=False, when=None):
    """Crea el prospecto (y, si se pide, su reunión de diagnóstico) en un único commit. Devuelve (venta_id, mensajes)."""
    today = today or today_cot()
    messages = []

    def mutate(sheets, fresh_user):
        auth.check_create_sale(fresh_user, data["vendedor_id"])
        parameters = rules.read_parameters(sheets["0_Parametros"])
        payload = dict(data)
        if diagnose:
            payload["etapa_embudo"] = "3. Diagnóstico 30m"
        if not auth.is_leader(fresh_user):
            payload.pop("valor_unico_cop", None)  # el precio de lista lo calcula el sistema; los descuentos los aprueba la dirección
        row = build_prospect_row(parameters, payload, today)
        if not (to_number(row["valor_unico_cop"]) or 0) and payload.get("producto") != "SAVA Care":
            # nunca guardar en silencio una venta en $0 porque falte la lista de precios
            raise DataError(f"Falta el precio de lista de «{payload.get('producto')}» en Parámetros (Administración → Cargar parámetros base).")
        errors = [m for level, m in rules.sale_issues(row, parameters, auth.is_leader(fresh_user)) if level == "error"]
        if errors:
            raise DataError(errors[0])
        before = len(sheets["2_Clientes_Ventas"])
        sheets["2_Clientes_Ventas"] = append_unique(sheets["2_Clientes_Ventas"], "venta_id", row)
        if len(sheets["2_Clientes_Ventas"]) > before:
            messages.append("Prospecto registrado a tu nombre")
        if diagnose and schedule_diagnosis(sheets, row, data["vendedor_id"], today, when):
            messages.append("Diagnóstico agendado")

    write_multi(store, user, mutate, "crear prospecto", data["venta_id"], "Prospecto con precios automáticos", modulo="2_Clientes_Ventas")
    return data["venta_id"], messages

