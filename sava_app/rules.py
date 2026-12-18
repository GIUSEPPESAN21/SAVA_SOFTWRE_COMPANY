"""Reglas de negocio deterministas (sin IA ni servicios de pago).

Los valores comerciales NO se codifican en la lógica: se leen de ``0_Parametros``. Este módulo
define las claves esperadas y los valores base documentados (``PARAMETER_DEFAULTS``) solo para
poder cargarlos una vez, de forma auditada y versionada, o para detectar los que faltan.
No se calculan comisiones ni pagos: el contrato actual no tiene ``vendedor_id`` ni un registro
de pagos/cuotas (ver ``docs/migracion_propuesta.md``).
"""
from sava_app.catalog import PRICE_LIST_V4
from sava_app.schema import ANONYMOUS_SEGMENT, CLOSED_STAGES, ROLE_EMPLOYEE, normalize_role, text, to_number, today_cot, truthy

PARAMETERS_VERSION = "2026-12-18"  # fecha de la lista vigente (Plan de Empresa 2026 y otrosí N.º 2)

# clave -> (valor, descripción)
PARAMETER_DEFAULTS = {
    "parametros.version": (PARAMETERS_VERSION, "Fecha en que se cargó el conjunto vigente de parámetros comerciales."),
    **PRICE_LIST_V4,
    "comision.vendedor_pct": ("10", "Comisión de quien vende un programa o Setup (contratista), sin escalón. Otrosí N.º 2."),
    "comision.bono_integrante_pct": ("5", "Bono de equipo para CADA contratista sobre lo vendido; el 5 % de Joseph queda en la empresa."),
    "reparto.sava_pct": ("25", "Parte de SAVA en lo que queda tras pagar al equipo y completar la reserva; el resto es de Joseph."),
    "reserva.saldo_cop": ("0", "Reserva de nómina ya apartada (COP). Se aparta lo que falte para tener un mes de honorarios."),
    "contratista.horas_mes_base": ("10", "Horas mensuales base por contratista."),
    "contratista.hora_extra_cop": ("13000", "Valor de la hora extra autorizada (instalaciones y soporte, COP)."),
    "tope.uvt_cantidad": ("3500", "Tope en UVT."),
    "tope.uvt_valor_cop": ("52374", "Valor de la UVT 2026 (COP)."),
    "tope.alerta_pct": ("80", "Porcentaje del tope en el que se emite la alerta preventiva."),
    "contratista.honorarios_mes_cop": ("130000", "Honorarios mensuales por contratista desde enero de 2027 (COP). Otrosí N.º 2."),
    "contratista.honorarios_mes_cop.2026-12": ("170000", "Honorarios de diciembre de 2026 por contratista (COP). Otrosí N.º 2."),
    "nfc.bono_equipo_pct": ("50", "Parte de cada venta de SAVA NFC que va al bono del equipo (el resto queda para SAVA)."),
    "meta.ventas_mes_cop": ("1220000", "Meta de ventas del mes (diciembre 2026: 2 SAVA Basic + 9 SAVA NFC, COP)."),
    "meta.cierres_mes": ("2", "Meta de cierres de programas del mes (diciembre 2026: 2 SAVA Basic)."),
    "cierre.automatico": ("false", "true = GitHub Actions cierra el mes anterior solo; false = lo cierra un líder."),
    "setup.horas_estimadas": ("12", "Horas-persona estimadas de una instalación SAVA Setup (Plan de Empresa: 6 a 12)."),
}
# Claves que ya no rigen (escalón 10/13 %, reparto 60/40 y SAVA Flow en pausa): se retiran al actualizar parámetros.
RETIRED_PARAMETERS = (
    "comision.cerrador_1_2_pct", "comision.bono_grupal_1_2_pct", "comision.cerrador_3_mas_pct", "comision.bono_grupal_3_mas_pct",
    "reparto.ceo_pct", "reparto.bolsa_equipo_pct", "precio.flow_desde_cop",
)
REQUIRED_PARAMETERS = tuple(PARAMETER_DEFAULTS)
CARE_REQUIRED_PRODUCTS = ("SAVA Stock (Suscripción)", "SAVA Care", "SAVA Basic")

# Avance por etapa del Kanban: cálculo determinista y documentado (no hay % manual en el contrato).
STAGE_PROGRESS = {"Pendiente": 0, "En progreso": 50, "En revisión": 80, "Completada": 100}
CLOSING_STAGE_PREFIX = "5"  # compatibilidad; ver CLOSED_STAGES


def read_parameters(frame):
    """Diccionario clave -> valor (texto) de las filas de parámetros de negocio."""
    return {text(row["clave"]): text(row["valor"]) for _, row in frame.iterrows() if text(row["clave"])}


# Valores que lleva la operación del mes y que «Aplicar parámetros vigentes» no pisa si ya existen.
OPERATIONAL_PARAMETERS = ("reserva.saldo_cop", "meta.ventas_mes_cop", "meta.cierres_mes", "cierre.automatico")


def parameter_changes(frame):
    """Diferencias entre ``0_Parametros`` y los parámetros vigentes: [{clave, actual, nuevo, descripcion}].

    ``nuevo`` vacío significa que la clave ya no rige y se retira.
    """
    current = read_parameters(frame)
    out = []
    for key, (value, description) in PARAMETER_DEFAULTS.items():
        if key == "parametros.version" or (key in OPERATIONAL_PARAMETERS and key in current):
            continue
        if key not in current or (to_number(current[key]) != to_number(value) if to_number(value) is not None else current[key] != value):
            out.append({"clave": key, "actual": current.get(key, ""), "nuevo": value, "descripcion": description})
    out += [{"clave": key, "actual": current[key], "nuevo": "", "descripcion": "Ya no rige: se retira."}
            for key in RETIRED_PARAMETERS if key in current]
    return out


def apply_current_parameters(frame):
    """``0_Parametros`` con los parámetros vigentes: actualiza o agrega cada clave y retira las que ya no rigen."""
    from sava_app.data import append_unique, replace_values
    changes = parameter_changes(frame)
    if not changes:
        return frame
    retired = {c["clave"] for c in changes if not c["nuevo"]}
    frame = frame[~frame["clave"].map(text).isin(retired)].reset_index(drop=True)
    present = {text(k) for k in frame["clave"]}
    updates = [c for c in changes if c["nuevo"]] + [{"clave": "parametros.version", "nuevo": PARAMETERS_VERSION,
                                                      "descripcion": PARAMETER_DEFAULTS["parametros.version"][1]}]
    for change in updates:
        if change["clave"] in present:
            frame = replace_values(frame, "clave", change["clave"], {"valor": change["nuevo"], "descripcion": change["descripcion"]})
        else:
            frame = append_unique(frame, "clave", {"clave": change["clave"], "valor": change["nuevo"], "descripcion": change["descripcion"]})
    return frame


def missing_parameters(frame):
    present = read_parameters(frame)
    return [key for key in REQUIRED_PARAMETERS if key not in present]


def parameter_number(parameters, key):
    return to_number(parameters.get(key))


def tope_cop(parameters):
    uvt, value = parameter_number(parameters, "tope.uvt_cantidad"), parameter_number(parameters, "tope.uvt_valor_cop")
    return None if uvt is None or value is None else uvt * value


def collected_in_year(workbook, year):
    """Recaudo del año = pagos activos del año + recaudo de los meses ya cerrados (archivados).

    Los pagos se archivan al cerrar el mes y su total pasa a ``11_Cierres_Mensuales``, por lo que
    no hay doble conteo.
    """
    total = 0.0
    for _, payment in workbook["8_Pagos"].iterrows():
        if text(payment["fecha_pago"])[:4] == str(year):
            total += to_number(payment["monto_cop"]) or 0.0
    for _, close in workbook["11_Cierres_Mensuales"].iterrows():
        if text(close["periodo"])[:4] == str(year):
            total += to_number(close["recaudo_total_cop"]) or 0.0
    return total


def threshold_alert(workbook, parameters, today=None):
    """Alerta preventiva del tope. Devuelve None si faltan parámetros (no inventa valores)."""
    today = today or today_cot()
    limit, alert_pct = tope_cop(parameters), parameter_number(parameters, "tope.alerta_pct")
    if not limit or alert_pct is None:
        return None
    collected = collected_in_year(workbook, today.year)
    ratio = collected / limit
    if ratio >= 1:
        level = "excedido"
    elif ratio >= alert_pct / 100:
        level = "preventiva"
    else:
        level = "normal"
    return {"recaudado_cop": collected, "tope_cop": limit, "porcentaje": round(ratio * 100, 1), "nivel": level}


def sale_values(parameters, product, setup, care):
    """(pago_unico, mensualidad, care_obligatorio) según la lista oficial de precios (0_Parametros).

    SAVA Care es obligatorio con SAVA Basic y la suscripción; la licencia ya trae 12 meses incluidos.
    """
    price = {
        "SAVA Stock (Licencia)": parameter_number(parameters, "precio.stock_licencia_cop"),
        "SAVA Stock (Suscripción)": parameter_number(parameters, "precio.stock_suscripcion_cop"),
        "SAVA Setup": parameter_number(parameters, "precio.setup_cop"),
        "SAVA Basic": parameter_number(parameters, "precio.basic_cop"),
        "SAVA NFC": parameter_number(parameters, "precio.nfc_cop"),
    }.get(product) or 0.0
    if setup and product not in ("SAVA Setup", "SAVA Stock (Licencia)"):  # la licencia ya incluye SAVA Setup
        price += parameter_number(parameters, "precio.setup_cop") or 0.0
    forced = product in CARE_REQUIRED_PRODUCTS
    monthly = (parameter_number(parameters, "precio.care_mensual_cop") or 0.0) if (care or forced) else 0.0
    return price, monthly, forced


def task_progress(state):
    return STAGE_PROGRESS.get(text(state), 0)


def summarize(tasks, users, ventas, today=None):
    today = today or today_cot()
    states = tasks["estado"].map(text)
    open_tasks = tasks[states != "Completada"]
    overdue = sum(
        bool(text(value)) and text(value)[:10] < today.isoformat() for value in open_tasks["fecha_limite"]
    )
    progress = sum(task_progress(value) for value in states) / len(tasks) if len(tasks) else 0
    return {
        "total_tareas": len(tasks),
        "tareas_abiertas": len(open_tasks),
        "tareas_vencidas": int(overdue),
        "avance_promedio": round(progress),
        "personas_activas": int(sum(truthy(value) for value in users["activo"])),
        "ventas_en_embudo": int(sum(
            text(stage) not in CLOSED_STAGES and text(stage) != "Perdido" for stage in ventas["etapa_embudo"]
        )),
        "ventas_cerradas": int(sum(text(stage) in CLOSED_STAGES for stage in ventas["etapa_embudo"])),
    }


def personal_progress(tasks, users):
    result = []
    for _, person in users[users["activo"].map(truthy)].iterrows():
        assigned = tasks[tasks["asignado_a_id"].map(text) == text(person["user_id"])]
        states = assigned["estado"].map(text)
        result.append({
            "Persona": text(person["nombre_completo"]),
            "Tareas": len(assigned),
            "Abiertas": int((states != "Completada").sum()),
            "Avance promedio": round(
                sum(task_progress(value) for value in states) / len(assigned)
            ) if len(assigned) else 0,
        })
    return result


def hours_usage(tasks, users, parameters, month_prefix):
    """Horas reales por persona en el mes (YYYY-MM) frente a su cupo; avisa al 80 %.

    El mes de una tarea es el de ``fecha_completada`` o, si no hay, el de ``fecha_asignacion``.
    Las horas marcadas como extra (``es_hora_extra``) se reportan aparte: solo cuentan si un
    líder las autorizó.
    """
    default_base = parameter_number(parameters, "contratista.horas_mes_base")
    rows = []
    for _, person in users[users["activo"].map(truthy)].iterrows():
        if normalize_role(person["rol"]) != ROLE_EMPLOYEE:
            continue  # el cupo de 10 h/mes es de contratistas, no de la dirección
        base = to_number(person["horas_mes_base"])
        base = default_base if base is None else base
        regular = extra = 0.0
        mine = tasks[tasks["asignado_a_id"].map(text) == text(person["user_id"])]
        for _, task in mine.iterrows():
            reference = text(task["fecha_completada"]) or text(task["fecha_asignacion"])
            hours = to_number(task["horas_reales"]) or 0.0
            if reference[:7] != month_prefix:
                continue
            if truthy(task["es_hora_extra"]):
                extra += hours
            else:
                regular += hours
        rows.append({
            "id": text(person["user_id"]), "Persona": text(person["nombre_completo"]),
            "Horas base": base, "Horas del mes": regular, "Horas extra autorizadas": extra,
            "Alerta": bool(base) and regular >= 0.8 * base,
        })
    return rows


# --- Cotización, cuotas y validaciones de negocio ---------------------------------------------------------

MAX_INSTALLMENTS = {  # Plan Comercial: suscripción 1 pago o 2 cuotas; licencia hasta 3 cuotas
    "SAVA Stock (Licencia)": 3, "SAVA Stock (Suscripción)": 2, "SAVA Setup": 1, "SAVA Care": 1,
    "SAVA Basic": 1, "SAVA NFC": 1,
}
DEFAULT_SETUP_HOURS = 12.0


def split_exact(total, parts):
    """Reparte ``total`` (COP) en ``parts`` enteros que suman EXACTAMENTE round(total).

    Los pesos sobrantes van, uno a uno, a las primeras posiciones (orden determinista).
    """
    if parts <= 0:
        return []
    whole = int(round(total))
    base, remainder = divmod(whole, parts)
    return [base + (1 if index < remainder else 0) for index in range(parts)]


def installment_plan(total, installments):
    """Cuotas exactas de ``total``: [{'n': 1, 'monto': ...}, ...]. La suma siempre es el total."""
    installments = max(1, int(installments or 1))
    return [{"n": index, "monto": amount} for index, amount in enumerate(split_exact(total, installments), start=1)]


def setup_hours(parameters):
    value = parameter_number(parameters, "setup.horas_estimadas")
    return value if value else DEFAULT_SETUP_HOURS


def quote(parameters, product, setup, care, installments=1):
    """Cotización completa y automática: pago único, mensualidad, Care obligatorio, cuotas y horas de Setup."""
    one_time, monthly, forced = sale_values(parameters, product, setup, care)
    installments = min(max(1, int(installments or 1)), MAX_INSTALLMENTS.get(product, 1))
    return {
        "pago_unico_cop": one_time, "mensualidad_cop": monthly, "care_obligatorio": forced,
        "incluye_care": bool(care or forced), "cuotas": installment_plan(one_time, installments),
        "horas_setup": setup_hours(parameters) if (setup or product == "SAVA Setup") else 0.0,
        "max_cuotas": MAX_INSTALLMENTS.get(product, 1),
    }


def is_anonymous(sale):
    """Venta registrada sin cliente: no guarda datos personales, así que no requiere autorización de la Ley 1581."""
    no_personal_data = not any(text(sale.get(k)) for k in ("contacto_nombre", "telefono", "correo_cliente"))
    return text(sale.get("segmento")) == ANONYMOUS_SEGMENT and no_personal_data


def sale_issues(sale, parameters, is_leader=False):
    """Validaciones de negocio de una venta: lista de ('error'|'warning', mensaje). Errores bloquean el guardado."""
    issues = []
    product = text(sale.get("producto"))
    care = truthy(sale.get("incluye_care"))
    if product in CARE_REQUIRED_PRODUCTS and not care:
        issues.append(("error", "SAVA Care es obligatorio con SAVA Basic y la suscripción."))
    if not truthy(sale.get("autorizacion_datos_1581")) and not is_anonymous(sale):
        issues.append(("error", "Falta la autorización de tratamiento de datos (Ley 1581 de 2012)."))
    qualification = sale.get("cumple_filtro_3de4")
    if text(qualification) and not truthy(qualification):
        issues.append(("warning", "No cumple 3 de las 4 preguntas de calificación: aún no debería pasar a diagnóstico."))
    one_time, _, _ = sale_values(parameters, product, truthy(sale.get("incluye_setup")), care)
    agreed = to_number(sale.get("valor_unico_cop"))
    if one_time and agreed is not None and agreed < one_time:
        level = "warning" if is_leader else "error"
        issues.append((level, "El valor está por debajo de la lista oficial: los descuentos solo los aprueba la dirección."))
    stage = text(sale.get("etapa_embudo"))
    if stage in CLOSED_STAGES and not text(sale.get("vendedor_id")):
        issues.append(("error", "Una venta cerrada necesita vendedor registrado antes del cierre (si no, no causa comisión)."))
    return issues
