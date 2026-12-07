"""Operaciones de escritura reutilizables (sin Streamlit): tarea, reunión, pago y persona.

Las vistas y los diálogos llaman a estas funciones; así la lógica y la autorización viven en UN solo lugar, se prueban sin
interfaz y no se repiten en cada formulario. Todas son idempotentes (el ID lo fija quien llama) y re-autorizan contra el
workbook fresco.
"""
from datetime import timedelta
from math import ceil

from sava_app import auth, rules
from sava_app.data import DataError, append_unique, replace_values, write_change, write_multi
from sava_app.schema import ONE_TIME_CONCEPTS, text, to_number, today_cot

PRODUCT_CONCEPT = {
    "SAVA Stock (Licencia)": "Licencia", "SAVA Stock (Suscripción)": "Entrada suscripción", "SAVA Flow": "Entrada Flow",
    "SAVA Setup": "SAVA Setup", "SAVA Care": "SAVA Care", "SAVA Basic": "Entrada Basic", "SAVA NFC": "SAVA NFC",
}
# Duración sugerida por tipo de reunión (minutos): evita digitar la hora de fin.
EVENT_MINUTES = {
    "Diagnóstico Cliente (30m)": 30, "Demo Cliente (48h)": 60, "Instalación SAVA Setup": 240,
    "Sesión Quincenal Equipo": 120, "Privada Interna": 30,
}


def create_task(store, user, fields):
    """Crea una tarea. ``fields``: id, titulo, descripcion, asignado_a_id, venta_id, prioridad, fecha_limite, horas_estimadas."""
    today = today_cot()
    row = {
        "tarea_id": fields["id"], "titulo": text(fields["titulo"])[:200], "descripcion": text(fields.get("descripcion"))[:2000],
        "estado": "Pendiente", "prioridad": fields.get("prioridad", "Media"), "asignado_a_id": fields["asignado_a_id"],
        "creado_por_id": user["id"], "venta_id": text(fields.get("venta_id")), "fecha_asignacion": today.isoformat(),
        "fecha_limite": fields["fecha_limite"].isoformat() if fields.get("fecha_limite") else "",
        "fecha_completada": "", "horas_estimadas": fields.get("horas_estimadas") or "", "es_hora_extra": False, "comentarios": "",
    }
    if not row["titulo"]:
        raise DataError("Escribe un título para la tarea.")
    return write_change(
        store, user, "3_Tareas", lambda frame: append_unique(frame, "tarea_id", row), "crear tarea", row["tarea_id"], "Tarea creada",
        check=lambda sheets, fresh: auth.check_create_task(sheets, fresh, row["asignado_a_id"], row["venta_id"]))


def create_event(store, user, fields):
    """Crea una reunión. ``fields``: id, tipo, titulo, responsable_id, venta_id, inicio (datetime), fin (datetime|None), modalidad, lugar, invitados."""
    start = fields["inicio"]
    end = fields.get("fin") or start + timedelta(minutes=EVENT_MINUTES.get(fields["tipo"], 60))
    if end <= start:
        raise DataError("La hora de finalización debe ser posterior al inicio.")
    if not text(fields.get("titulo")):
        raise DataError("Escribe el título de la reunión.")
    row = {
        "evento_id": fields["id"], "tipo_evento": fields["tipo"], "titulo": text(fields["titulo"])[:200], "venta_id": text(fields.get("venta_id")),
        "responsable_id": fields["responsable_id"], "fecha_inicio_iso": start.isoformat(timespec="minutes"),
        "fecha_fin_iso": end.isoformat(timespec="minutes"), "modalidad": fields.get("modalidad", "Virtual"),
        "ubicacion_o_link": text(fields.get("lugar"))[:500], "google_event_id": "", "estado": "Programada", "notas_resultado": "",
        "participantes_ids": ",".join(fields.get("invitados") or []),
    }
    write_change(
        store, user, "6_Calendario_Eventos", lambda frame: append_unique(frame, "evento_id", row), "agendar reunión", row["evento_id"],
        f"Tipo: {row['tipo_evento']}", check=lambda sheets, fresh: auth.check_event(sheets, fresh, row["responsable_id"], row["venta_id"]))
    return row


def pending_amount(sale, payments):
    """Lo que falta por cobrar del pago único de la venta (valor pactado menos los pagos recibidos que no son mensualidad de Care)."""
    paid = 0.0
    for _, payment in payments.iterrows():
        if text(payment["venta_id"]) == text(sale["venta_id"]) and text(payment["concepto"]) in ONE_TIME_CONCEPTS:
            paid += to_number(payment["monto_cop"]) or 0.0
    return max(0.0, (to_number(sale["valor_unico_cop"]) or 0.0) - paid)


def suggest_payment(sale, payments, installments=1):
    """Sugiere concepto y monto del próximo pago: la cuota (exacta) de lo que falta por cobrar."""
    pending = pending_amount(sale, payments)
    plan = rules.installment_plan(pending, installments)
    return {"concepto": PRODUCT_CONCEPT.get(text(sale["producto"]), "Entrada suscripción"), "pendiente": pending,
            "monto": plan[0]["monto"] if plan else 0, "cuotas": plan}


def register_payment(store, user, fields):
    """Registra un pago recibido y suma el recaudo de la venta, en UN commit. Idempotente por ``pago_id``."""
    amount = to_number(fields["monto"])
    if not amount or amount <= 0:
        raise DataError("El monto debe ser mayor que 0.")
    row = {"pago_id": fields["id"], "venta_id": fields["venta_id"], "fecha_pago": fields["fecha"].isoformat(), "monto_cop": amount,
           "concepto": fields["concepto"], "registrado_por_id": user["id"], "notas": text(fields.get("notas"))[:300]}

    def mutate(sheets, fresh_user):
        sales = sheets["2_Clientes_Ventas"]
        if not (sales["venta_id"].map(text) == row["venta_id"]).any():
            raise DataError("La venta ya no existe.")
        before = len(sheets["8_Pagos"])
        sheets["8_Pagos"] = append_unique(sheets["8_Pagos"], "pago_id", row)
        if len(sheets["8_Pagos"]) > before:  # idempotente: un reintento no suma dos veces
            current = to_number(sales[sales["venta_id"].map(text) == row["venta_id"]].iloc[0]["monto_recaudado_cop"]) or 0.0
            sheets["2_Clientes_Ventas"] = replace_values(sales, "venta_id", row["venta_id"], {"monto_recaudado_cop": current + amount})

    return write_multi(store, user, mutate, "registrar pago", row["pago_id"], f"{row['concepto']}", modulo="8_Pagos",
                       check=lambda sheets, fresh: auth.check_register_payment(fresh))


def add_person(store, user, fields):
    """Alta de una persona del equipo. ``fields``: id, nombre, correo, rol, area, contrato, honorarios, horas, inicio."""
    email = text(fields["correo"]).lower()
    if not text(fields["nombre"]) or "@" not in email:
        raise DataError("Indica nombre y un correo válido.")

    def add(frame):
        if frame["correo"].map(lambda v: text(v).lower()).eq(email).any():
            raise DataError("Ese correo ya está registrado.")
        return append_unique(frame, "user_id", {
            "user_id": fields["id"], "nombre_completo": text(fields["nombre"])[:150], "contrato_cps": text(fields.get("contrato"))[:50],
            "rol": fields["rol"], "area": text(fields.get("area"))[:100], "correo": email, "password_hash": "",
            "horas_mes_base": fields.get("horas") or "", "activo": True, "honorarios_mes_cop": fields.get("honorarios") or "",
            "fecha_inicio": fields["inicio"].isoformat() if fields.get("inicio") else "", "fecha_baja": ""})

    return write_change(store, user, "1_Usuarios", add, "agregar usuario", fields["id"], f"Rol: {fields['rol']}",
                        check=lambda sheets, fresh: auth.check_leader(fresh))


def next_installment_label(sale, payments):
    """Texto corto para tarjetas: cuánto falta por cobrar."""
    pending = pending_amount(sale, payments)
    return "Pagado" if pending <= 0 else f"Falta ${ceil(pending):,}".replace(",", ".")


# --- Edición en línea (tablas editables) -----------------------------------------------------------------

def task_columns(cols, today=None):
    """Traduce cambios de la tabla de tareas a columnas del contrato (fecha de cierre automática al completar)."""
    today = today or today_cot()
    out = dict(cols)
    if "titulo" in out:
        out["titulo"] = text(out["titulo"]).strip()[:200]
        if not out["titulo"]:
            raise DataError("El título de la tarea no puede quedar vacío.")
    if "estado" in out:
        out["fecha_completada"] = today.isoformat() if out["estado"] == "Completada" else ""
    return out


def apply_inline_changes(store, user, sheet, key, changes, row_check, action, normalize=None):
    """Guarda en UN commit las diferencias de una tabla editable.

    ``changes``: {id_de_fila: {columna: nuevo_valor}}. ``row_check(sheets, usuario_fresco, id, columnas)`` autoriza cada fila
    contra el workbook fresco; si alguna falla no se guarda nada.
    """
    if not changes:
        return None

    def mutate(sheets, fresh_user):
        for row_id, cols in changes.items():
            row_check(sheets, fresh_user, row_id, cols)
            sheets[sheet] = replace_values(sheets[sheet], key, row_id, normalize(cols) if normalize else cols)

    return write_multi(store, user, mutate, action, f"{len(changes)} fila(s)", f"Edición en línea: {', '.join(sorted({c for v in changes.values() for c in v}))}",
                       modulo=sheet)


def _drop(sheets, sheet, key, ids, cascade):
    """Quita filas; lo que dependía de ellas se elimina (cascade) o queda sin vínculo, sin perder esas filas."""
    from sava_app.schema import _FOREIGN_KEYS
    ids = set(ids)
    for child_sheet, child_column in cascade.get(sheet, ()):
        child = sheets[child_sheet]
        gone = [text(v) for v in child[child[child_column].map(text).isin(ids)][child.columns[0]]]
        if gone:
            _drop(sheets, child_sheet, child.columns[0], gone, cascade)
    frame = sheets[sheet]
    sheets[sheet] = frame[~frame[key].map(text).isin(ids)].reset_index(drop=True)
    for child_sheet, child_column, parent_sheet, parent_column in _FOREIGN_KEYS:
        if parent_sheet == sheet and parent_column == key and child_sheet in sheets:
            child = sheets[child_sheet].astype(object)
            child.loc[child[child_column].map(text).isin(ids), child_column] = ""
            sheets[child_sheet] = child


SALE_CASCADE = {"2_Clientes_Ventas": (("8_Pagos", "venta_id"), ("3_Tareas", "venta_id"), ("6_Calendario_Eventos", "venta_id"),
                                      ("4_Documentos_Venta", "venta_id"))}


def delete_rows(store, user, sheet, key, ids, row_check, action, labels=None, cascade=None):
    """Elimina filas en UN commit, autorizando cada una contra el workbook fresco; la bitácora guarda qué se borró."""
    ids = [i for i in ids if i]
    if not ids:
        return None

    def mutate(sheets, fresh_user):
        for row_id in ids:
            row_check(sheets, fresh_user, row_id)
        _drop(sheets, sheet, key, ids, cascade or {})

    names = "; ".join((labels or {}).get(i, i) for i in ids)
    return write_multi(store, user, mutate, action, ", ".join(ids)[:200], f"Eliminado: {names}"[:300], modulo=sheet)
