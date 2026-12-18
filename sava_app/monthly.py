"""Cierre mensual: archiva el detalle del mes y deja en el libro activo solo lo esencial.

Qué se ARCHIVA (a ``archivo/AAAA-MM.xlsx`` en el repo privado, con las mismas hojas/columnas del contrato):
tareas completadas, reuniones terminadas, filas de bitácora, pagos y metas del mes (y anteriores),
ventas «Perdido» antiguas sin referencias, y los documentos/enlaces de esas ventas.

Qué se CONSERVA: parámetros, usuarios, datos confidenciales cifrados, clientes y ventas vivas,
tareas abiertas, reuniones futuras, liquidaciones y ``11_Cierres_Mensuales`` (un resumen compacto
por mes, con el ancla de la cadena de hashes de la bitácora). Los archivos de ``documentos/`` no se tocan.

Seguridad: (1) se genera y sube el archivo, (2) se RELEE y se verifica contra el plan, (3) solo si los
datos no cambiaron entre tanto se purga y se registra el cierre en UN commit. Si algo difiere, se aborta
sin borrar nada.
"""
import hashlib
import pandas as pd

from sava_app import payroll
from sava_app.data import DataError, append_audit, append_unique, cot_now, new_id, replace_values, write_multi
from sava_app.schema import (
    CLOSED_STAGES, SHEET_SCHEMAS, load_workbook_bytes, serialize_workbook, text, to_number, today_cot,
)

ARCHIVE_KEYS = {
    "2_Clientes_Ventas": "venta_id", "3_Tareas": "tarea_id", "4_Documentos_Venta": "doc_id",
    "5_Workspace_Google": "ws_doc_id", "6_Calendario_Eventos": "evento_id", "7_Log_Trazabilidad": "log_id",
    "8_Pagos": "pago_id", "9_Metas": "meta_id",
}


def previous_period(today=None):
    today = today or today_cot()
    year, month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    return f"{year:04d}-{month:02d}"


def archive_path(period):
    return f"archivo/{period}.xlsx"


def _row_digest(row, columns):
    return hashlib.sha1("\x1f".join(text(row[c]) for c in columns).encode("utf-8")).hexdigest()[:16]


def plan_close(workbook, period):
    """Qué filas se archivan (``archivar``: hoja -> DataFrame) sin modificar nada."""
    wb = {name: frame.reset_index(drop=True) for name, frame in workbook.items()}
    pick = {}
    tasks = wb["3_Tareas"]
    pick["3_Tareas"] = tasks[(tasks["estado"].map(text) == "Completada")
                             & tasks["fecha_completada"].map(lambda v: bool(text(v)) and text(v)[:7] <= period).astype(bool)]
    events = wb["6_Calendario_Eventos"]
    pick["6_Calendario_Eventos"] = events[events["fecha_fin_iso"].map(lambda v: bool(text(v)) and text(v)[:7] <= period).astype(bool)]
    log = wb["7_Log_Trazabilidad"]
    pick["7_Log_Trazabilidad"] = log[log["timestamp_cot"].map(lambda v: bool(text(v)) and text(v)[:7] <= period).astype(bool)]
    pay = wb["8_Pagos"]
    pick["8_Pagos"] = pay[pay["fecha_pago"].map(lambda v: bool(text(v)) and text(v)[:7] <= period).astype(bool)]
    goals = wb["9_Metas"]
    pick["9_Metas"] = goals[goals["periodo"].map(lambda v: bool(text(v)) and text(v) <= period).astype(bool)]

    archived_tasks = {text(v) for v in pick["3_Tareas"]["tarea_id"]}
    ws = wb["5_Workspace_Google"]
    ws_base = ws[ws["tarea_id"].map(lambda v: text(v) in archived_tasks and bool(text(v))).astype(bool)]
    sales = wb["2_Clientes_Ventas"]
    candidates = {text(s["venta_id"]) for _, s in sales.iterrows()
                  if text(s["etapa_embudo"]) == "Perdido" and text(s["fecha_creacion"]) and text(s["fecha_creacion"])[:7] <= period}
    kept_tasks = tasks[~tasks["tarea_id"].map(text).isin(archived_tasks)]
    kept_events = events[~events["evento_id"].map(text).isin({text(v) for v in pick["6_Calendario_Eventos"]["evento_id"]})]
    kept_pay = pay[~pay["pago_id"].map(text).isin({text(v) for v in pick["8_Pagos"]["pago_id"]})]
    kept_ws = ws[~ws["ws_doc_id"].map(text).isin({text(v) for v in ws_base["ws_doc_id"]})]
    for frame_, column in ((kept_tasks, "venta_id"), (kept_events, "venta_id"), (kept_pay, "venta_id"), (kept_ws, "venta_id")):
        candidates -= {text(v) for v in frame_[column] if text(v)}
    # una venta con enlaces que apuntan a tareas vivas tampoco se archiva
    candidates -= {text(r["venta_id"]) for _, r in kept_ws.iterrows() if text(r["tarea_id"]) and text(r["venta_id"]) in candidates}
    pick["2_Clientes_Ventas"] = sales[sales["venta_id"].map(text).isin(candidates)]
    docs = wb["4_Documentos_Venta"]
    pick["4_Documentos_Venta"] = docs[docs["venta_id"].map(text).isin(candidates)]
    ws_extra = ws[ws["venta_id"].map(text).isin(candidates) & ~ws["ws_doc_id"].map(text).isin({text(v) for v in ws_base["ws_doc_id"]})]
    pick["5_Workspace_Google"] = pd.concat([ws_base, ws_extra]) if len(ws_extra) else ws_base
    return {name: frame.copy() for name, frame in pick.items()}


def manifest(archived):
    return {name: sorted((text(row[ARCHIVE_KEYS[name]]), _row_digest(row, SHEET_SCHEMAS[name]))
                         for _, row in frame.iterrows()) for name, frame in archived.items()}


def build_archive_bytes(workbook, archived, liquidation, period):
    sheets = {name: pd.DataFrame(columns=columns) for name, columns in SHEET_SCHEMAS.items()}
    for name, frame in archived.items():
        sheets[name] = frame.reset_index(drop=True)
    params = workbook["0_Parametros"]
    sheets["0_Parametros"] = params[~params["clave"].map(text).str.startswith("meta_personal.")].reset_index(drop=True)
    sheets["12_Liquidaciones"] = pd.DataFrame(liquidation_rows(period, liquidation, "Calculada", cot_now()), columns=SHEET_SCHEMAS["12_Liquidaciones"])
    return serialize_workbook(sheets)


def liquidation_rows(period, liquidation, state, stamp):
    return [{
        "liq_id": f"LIQ-{period}-{row['user_id']}", "periodo": period, "user_id": row["user_id"],
        "honorarios_cop": row["honorarios_cop"], "comision_cop": row["comision_cop"],
        "bono_equipo_cop": row["bono_equipo_cop"], "horas_extra_cop": row["horas_extra_cop"],
        "total_cop": row["total_cop"], "estado": state, "pagado_en": "", "notas": "",
    } for row in liquidation["filas"]]


def preview(workbook, period):
    """Resumen para mostrar antes de cerrar (sin escribir)."""
    archived = plan_close(workbook, period)
    counts = {name: len(frame) for name, frame in archived.items() if len(frame)}
    try:
        liquidation = payroll.liquidate(workbook, period)
        error = ""
    except payroll.PayrollError as exc:
        liquidation, error = None, str(exc)
    return {"periodo": period, "filas_a_archivar": counts, "liquidacion": liquidation, "error": error,
            "ya_cerrado": period in {text(v) for v in workbook["11_Cierres_Mensuales"]["periodo"]}}


def close_month(store, user, period, today=None):
    """Ejecuta el cierre de ``period``. ``user`` debe ser un Líder activo (o el actor del sistema).

    Devuelve un dict con el resumen. Lanza DataError/PayrollError/StoreError si algo no cuadra.
    """
    today = today or today_cot()
    if period >= f"{today.year:04d}-{today.month:02d}":
        raise DataError("Solo se puede cerrar un mes ya terminado.")
    workbook = store.load()
    info = preview(workbook, period)
    if info["ya_cerrado"]:
        raise DataError(f"El periodo {period} ya está cerrado.")
    if info["error"]:
        raise DataError(info["error"])
    archived = plan_close(workbook, period)
    liquidation = info["liquidacion"]
    content = build_archive_bytes(workbook, archived, liquidation, period)
    path = archive_path(period)
    store.put_archive(path, content)
    # Verificación por relectura: el archivo remoto debe contener exactamente lo planeado.
    remote = load_workbook_bytes(store.get_archive(path))
    expected = manifest(archived)
    if manifest({name: remote[name] for name in ARCHIVE_KEYS}) != expected:
        raise DataError("La verificación del archivo remoto falló; no se borró nada. Reintenta.")

    def mutate(sheets, fresh_user):
        if any(text(p) == period for p in sheets["11_Cierres_Mensuales"]["periodo"]):
            raise DataError(f"El periodo {period} ya está cerrado.")
        fresh = plan_close(sheets, period)
        if manifest(fresh) != expected:
            raise DataError("Los datos cambiaron mientras se cerraba el mes; no se borró nada. Reintenta.")
        archived_log = fresh["7_Log_Trazabilidad"]
        last_hash = next((text(h) for h in reversed(list(archived_log["integridad_hash"])) if text(h)), "")
        # Si no se archivó ninguna fila de bitácora, el ancla NO cambia: sigue siendo la del cierre anterior (o vacía),
        # porque las filas que quedan siguen encadenadas a ese mismo punto. Usar el hash de la última fila actual rompería
        # la verificación aunque nadie haya alterado nada.
        earlier = sheets["11_Cierres_Mensuales"].sort_values("periodo")
        previous_anchor = next((text(h) for h in reversed(list(earlier["hash_log_final"])) if text(h)), "")
        for name, frame in fresh.items():
            keep = ~sheets[name][ARCHIVE_KEYS[name]].map(text).isin({text(v) for v in frame[ARCHIVE_KEYS[name]]})
            sheets[name] = sheets[name][keep].reset_index(drop=True)
        stamp = cot_now()
        summary = liquidation["resumen"]
        sheets["11_Cierres_Mensuales"] = append_unique(sheets["11_Cierres_Mensuales"], "periodo", {
            "periodo": period, "ventas_cerradas": summary["ventas_cerradas"],
            "ventas_pago_unico_cop": summary["ventas_pago_unico_cop"], "recaudo_total_cop": summary["recaudo_total_cop"],
            "ingreso_care_cop": summary["ingreso_care_cop"], "comisiones_cop": summary["comision_cop"],
            "bono_equipo_cop": summary["bono_equipo_cop"], "honorarios_cop": summary["honorarios_cop"],
            "horas_extra_cop": summary["horas_extra_cop"], "reserva_cop": summary["reserva_cop"],
            "ceo_60_cop": summary["joseph_cop"], "tareas_completadas": len(fresh["3_Tareas"]), "archivo_ruta": path,
            "hash_log_final": last_hash or previous_anchor, "cerrado_por_id": user["id"], "cerrado_en": stamp,
        })
        for row in liquidation_rows(period, liquidation, "Calculada", stamp):
            sheets["12_Liquidaciones"] = append_unique(sheets["12_Liquidaciones"], "liq_id", row)
        sheets["0_Parametros"] = _update_reserve(sheets["0_Parametros"], summary, period)

    counts = {name: len(frame) for name, frame in archived.items() if len(frame)}
    detail = "Archivadas: " + ", ".join(f"{n.split('_', 1)[1]}={c}" for n, c in counts.items()) if counts else "Sin filas a archivar"
    write_multi(store, user, mutate, "cerrar mes", period, f"{period}. {detail}", modulo="11_Cierres_Mensuales",
                check=None if user.get("system") else _leader_check)
    return {"periodo": period, "archivo": path, "filas_archivadas": counts, "resumen": liquidation["resumen"],
            "bytes_archivo": len(content)}


def _leader_check(sheets, fresh_user):
    from sava_app.auth import check_leader
    check_leader(fresh_user)


def mark_paid(store, user, period, user_id=None):
    """Marca como Pagada(s) la(s) liquidación(es) del periodo (todas o la de ``user_id``)."""
    def mutate(sheets, fresh_user):
        frame = sheets["12_Liquidaciones"]
        mask = (frame["periodo"].map(text) == period) & (frame["estado"].map(text) == "Calculada")
        if user_id:
            mask &= frame["user_id"].map(text) == user_id
        if not mask.any():
            raise DataError("No hay liquidaciones pendientes para marcar como pagadas.")
        frame = frame.astype(object)
        frame.loc[mask, "estado"] = "Pagada"
        frame.loc[mask, "pagado_en"] = cot_now()[:10]
        sheets["12_Liquidaciones"] = frame

    return write_multi(store, user, mutate, "marcar liquidación pagada", period,
                       f"Periodo {period}" + (f", persona {user_id}" if user_id else ""),
                       modulo="12_Liquidaciones", check=_leader_check)


def audit_only(sheets, user_id, modulo, entity_id, action, detail):
    append_audit(sheets, user_id, modulo, entity_id, action, detail, new_id("LOG"), cot_now())


# --- Cierre asistido: pre-validaciones y resumen ejecutivo ---------------------------------------------------------

def pre_checks(workbook, period):
    """Revisión previa al cierre: lista de ('error'|'warning'|'info', mensaje). Los errores indican datos que faltan."""
    from sava_app.rules import missing_parameters
    from sava_app.actions import pending_amount
    issues = []
    missing = missing_parameters(workbook["0_Parametros"])
    if missing:
        issues.append(("error", f"Faltan {len(missing)} parámetros comerciales (Administración → Cargar parámetros base)."))
    sales = workbook["2_Clientes_Ventas"]
    closed_here = sales[sales["fecha_cierre"].map(text).str.startswith(period)]
    for _, sale in closed_here.iterrows():
        name = text(sale["empresa_nombre"])
        if not text(sale["vendedor_id"]):
            issues.append(("error", f"{name}: venta cerrada sin vendedor registrado (no causaría comisión)."))
        if pending_amount(sale, workbook["8_Pagos"]) > 0:
            issues.append(("warning", f"{name}: aún falta cobrar parte del pago único; esa parte se liquidará cuando entre."))
    pagos = workbook["8_Pagos"]
    closed_ids = {text(v) for v in sales[sales["etapa_embudo"].map(text).isin(CLOSED_STAGES)]["venta_id"]}
    for _, pay in pagos[pagos["fecha_pago"].map(text).str.startswith(period).astype(bool)].iterrows():
        if text(pay["venta_id"]) not in closed_ids and text(pay["concepto"]) != "SAVA Care":
            issues.append(("warning", f"Pago {text(pay['pago_id'])}: la venta {text(pay['venta_id'])} no está cerrada; no causa comisión."))
    tasks = workbook["3_Tareas"]
    due = tasks[(tasks["estado"].map(text) != "Completada") & tasks["fecha_limite"].map(lambda v: bool(text(v)) and text(v)[:7] <= period).astype(bool)]
    if len(due):
        issues.append(("warning", f"Hay {len(due)} tarea(s) abierta(s) con fecha límite dentro del periodo; seguirán abiertas tras el cierre."))
    liquidations = workbook["12_Liquidaciones"]
    unpaid = liquidations[(liquidations["estado"].map(text) == "Calculada") & (liquidations["periodo"].map(text) < period)]
    if len(unpaid):
        issues.append(("info", f"Hay {len(unpaid)} liquidación(es) de meses anteriores sin marcar como pagadas."))
    closed_periods = {text(p) for p in workbook["11_Cierres_Mensuales"]["periodo"]}
    earlier = [p for p in {text(t["fecha_completada"])[:7] for _, t in tasks.iterrows() if text(t["fecha_completada"])} if p < period and p not in closed_periods]
    if earlier:
        issues.append(("info", f"Hay meses anteriores sin cerrar ({', '.join(sorted(earlier))}); conviene cerrarlos en orden."))
    return issues


def executive_summary(workbook, period):
    """Resumen ejecutivo determinista del mes (texto Markdown listo para revisar). None si faltan parámetros."""
    try:
        result = payroll.liquidate(workbook, period)
    except payroll.PayrollError:
        return None
    s = result["resumen"]
    cop = lambda v: "$" + f"{v:,.0f}".replace(",", ".")  # noqa: E731
    top = sorted(result["filas"], key=lambda r: r["total_cop"], reverse=True)[:3]
    lines = [
        f"**Resumen de {period}**",
        f"- Ventas de pago único: **{cop(s['ventas_pago_unico_cop'])}** en **{s['ventas_cerradas']}** {'cierre' if s['ventas_cerradas'] == 1 else 'cierres'}; SAVA Care del mes: {cop(s['ingreso_care_cop'])}.",
        f"- Recibido en el mes: **{cop(s['recaudo_total_cop'])}**. Pago al equipo: **{cop(s['equipo_cop'])}** (honorarios {cop(s['honorarios_cop'])}, "
        f"comisiones {cop(s['comision_cop'])}, bono {cop(s['bono_equipo_cop'])}, horas extra {cop(s['horas_extra_cop'])}).",
        f"- Reserva de nómina apartada: **{cop(s['reserva_cop'])}**" + (f"; faltaron {cop(s['falta_cop'])} para pagar al equipo" if s["falta_cop"] else "") + ".",
        f"- Reparto: SAVA 25 % **{cop(s['sava_cop'])}**, Joseph 75 % **{cop(s['joseph_cop'])}**.",
    ]
    if top and top[0]["total_cop"]:
        lines.append("- Mayores pagos del mes: " + ", ".join(f"{r['nombre']} ({cop(r['total_cop'])})" for r in top) + ".")
    return "\n".join(lines)


def _update_reserve(params, summary, period):
    """Al cerrar el mes, la reserva de nómina suma lo apartado y resta lo que se usó para cubrir faltantes."""
    current = {text(r["clave"]): r for _, r in params.iterrows()}
    saldo = to_number(current["reserva.saldo_cop"]["valor"]) if "reserva.saldo_cop" in current else 0
    # Lo que faltó y Joseph ya había pagado de su bolsillo (anticipo de honorarios) no sale de la reserva.
    uncovered = max(0, int(summary["falta_cop"]) - int(summary.get("por_recuperar_cop", 0)))
    new = max(0, int(round(saldo or 0)) + int(summary["reserva_cop"]) - uncovered)
    row = {"clave": "reserva.saldo_cop", "valor": str(new),
           "descripcion": f"Reserva de nómina ya apartada (COP). Actualizada al cerrar {period}."}
    if "reserva.saldo_cop" in current:
        return replace_values(params, "clave", "reserva.saldo_cop", {"valor": row["valor"], "descripcion": row["descripcion"]})
    return append_unique(params, "clave", row)
