"""Acciones de la interfaz conectadas con Google Workspace (propuesta -> Doc, evento -> Calendar, venta -> Sheets).

Toda llamada a Google es opcional: si falla, lo ya guardado en la app NO se pierde y se avisa con un mensaje claro. Nada se
captura dos veces: los datos salen de lo que ya está en la venta.
"""
import streamlit as st

from sava_app import rules
from sava_app.data import append_unique, cot_now, replace_values, write_change
from sava_app.github_store import StoreError
from sava_app.google_workspace import GoogleWorkspace
from sava_app.proposals import proposal_text
from sava_app.schema import text
from sava_app.ui import attempt, person_name


def google_ready(ctx):
    return bool(ctx.config.google)


def _client(ctx):
    return GoogleWorkspace.from_config(ctx.config.google)


def sync_event(ctx, row, attendee_ids):
    """Crea el evento en Google Calendar (con invitados, recordatorios y Meet) y guarda su ID. Local primero, Google después."""
    users = ctx.data["1_Usuarios"]
    emails = []
    for uid in dict.fromkeys(attendee_ids):
        match = users[users["user_id"].map(text) == uid]
        if not match.empty and "@" in text(match.iloc[0]["correo"]) and not text(match.iloc[0]["correo"]).endswith("@sava.invalid"):
            emails.append(text(match.iloc[0]["correo"]))
    try:
        event_id, _, meet = _client(ctx).create_event(
            row["titulo"], row["fecha_inicio_iso"] + ":00", row["fecha_fin_iso"] + ":00", emails, row["ubicacion_o_link"],
            "Agendada desde el espacio de trabajo de SAVA SOFTWARE", meet=row["modalidad"] == "Virtual", request_id=row["evento_id"])
    except StoreError as exc:
        st.warning(f"La reunión quedó en el calendario de SAVA, pero no se creó en Google: {exc}")
        return False
    return bool(attempt(ctx, lambda: write_change(
        ctx.store, ctx.user, "6_Calendario_Eventos",
        lambda f: replace_values(f, "evento_id", row["evento_id"], {"google_event_id": event_id, "ubicacion_o_link": row["ubicacion_o_link"] or meet}),
        "sincronizar Google Calendar", row["evento_id"], "Evento creado en Google Calendar"), ok="Evento creado en Google Calendar"))


def create_proposal_doc(ctx, sale):
    """Propuesta -> Google Doc en un clic, vinculada al cliente; y fila en la hoja de ventas si está configurada."""
    parameters = rules.read_parameters(ctx.data["0_Parametros"])
    seller = person_name(ctx.data["1_Usuarios"], sale["vendedor_id"]) if text(sale["vendedor_id"]) else ctx.user["nombre"]
    body = proposal_text(sale, parameters, seller, cot_now()[:10])
    title = f"Propuesta SAVA - {text(sale['empresa_nombre'])[:60]}"
    try:
        google = _client(ctx)
        doc_id, url = google.create_doc(title, body)
    except StoreError as exc:
        st.error(str(exc))
        return None
    stamp, sale_id = cot_now(), text(sale["venta_id"])
    row = {"ws_doc_id": f"GWS-{sale_id}-PROP", "tipo": "docs", "titulo": title, "google_file_id": doc_id, "url_edicion": url,
           "venta_id": sale_id, "tarea_id": "", "creado_por_id": ctx.user["id"], "fecha_creacion": stamp, "ultima_actualizacion": stamp}
    saved = attempt(ctx, lambda: write_change(
        ctx.store, ctx.user, "5_Workspace_Google", lambda f: append_unique(f, "ws_doc_id", row), "crear propuesta en Google Docs", row["ws_doc_id"],
        "Propuesta generada desde la venta"), ok="Propuesta creada en Google Docs")
    sheet_id = ctx.config.google.get("sales_spreadsheet_id")
    if sheet_id:
        try:
            google.append_row(sheet_id, "A1", [stamp[:10], text(sale["empresa_nombre"]), text(sale["producto"]), text(sale["valor_unico_cop"]),
                                              seller, url])
        except StoreError as exc:
            st.warning(f"La propuesta se creó, pero no se registró en la hoja de ventas: {exc}")
    return url if saved else None
