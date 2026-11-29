"""Tablas modernas: estados con color, moneda COP, barras de progreso, fechas legibles, filtros tipo píldora y edición en línea.

La lógica de diferencias es pura (``diff_rows``) y se prueba sin Streamlit; ``editable_table`` solo la conecta a ``st.data_editor``.
"""
from datetime import date, datetime

import pandas as pd
import streamlit as st

from sava_app.schema import text

STAGE_EMOJI = {
    "1. Prospecto nuevo": "🔵", "2. Contacto": "🟣", "3. Diagnóstico 30m": "🟡", "4. Demo 48h y Propuesta": "🟠",
    "5. Cierre": "🟢", "6. Instalación": "🛠️", "7. SAVA Care": "💙", "Perdido": "⚫",
}
TASK_EMOJI = {"Pendiente": "⚪", "En progreso": "🔵", "En revisión": "🟠", "Completada": "🟢"}
PRIORITY_EMOJI = {"Urgente": "🔴", "Alta": "🟠", "Media": "🔵", "Baja": "⚪"}
EVENT_EMOJI = {"Programada": "🗓️", "Realizada": "✅", "Cancelada": "✖️"}


def with_emoji(value, mapping):
    value = text(value)
    return f"{mapping.get(value, '')} {value}".strip()


def strip_emoji(value, mapping):
    """Inversa de ``with_emoji``: devuelve el valor del contrato."""
    value = text(value)
    for known in mapping:
        if value.endswith(known):
            return known
    return value


# --- columnas -------------------------------------------------------------------------------------------

def money_column(label, help=None):  # noqa: A002
    """Moneda COP: formato localizado del navegador (1.350.000) y orden numérico real."""
    try:
        return st.column_config.NumberColumn(label, format="localized", help=help)
    except Exception:  # Streamlit sin formatos predefinidos
        return st.column_config.NumberColumn(label, format="%d", help=help)


def progress_column(label, maximum=100):
    return st.column_config.ProgressColumn(label, min_value=0, max_value=maximum, format="%d%%")


def date_column(label, editable=False):
    return st.column_config.DateColumn(label, format="DD/MM/YYYY") if editable else st.column_config.DateColumn(label, format="DD/MM/YYYY")


def select_column(label, options, help=None):  # noqa: A002
    return st.column_config.SelectboxColumn(label, options=list(options), help=help, required=True)


def to_date(value):
    """str ISO/datetime -> date (o None); las celdas vacías no rompen la tabla."""
    value = text(value)
    if not value:
        return None
    try:
        return datetime.fromisoformat(value[:10]).date()
    except ValueError:
        return None


def number_or_none(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else number


# --- filtros --------------------------------------------------------------------------------------------

def pill_filter(label, options, key, default=None):
    """Filtro rápido tipo píldora (selección múltiple). Sin selección = todo."""
    options = list(options)
    try:
        selected = st.pills(label, options, selection_mode="multi", default=default, key=key)
    except (AttributeError, TypeError):  # versiones sin st.pills
        selected = st.multiselect(label, options, default=default or [], key=key)
    return list(selected or [])


# --- edición en línea -----------------------------------------------------------------------------------

def _normalize(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()[:10]
    if value is None or (isinstance(value, float) and value != value):
        return ""
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def diff_rows(original, edited, key, editable):
    """Diferencias fila a fila: {id: {columna: nuevo}} solo en columnas editables. Alineación por posición (filas fijas)."""
    changes = {}
    for position in range(min(len(original), len(edited))):
        row_id = text(original.iloc[position][key])
        for column in editable:
            before, after = _normalize(original.iloc[position][column]), _normalize(edited.iloc[position][column])
            if before != after:
                changes.setdefault(row_id, {})[column] = after
    return changes


def editable_table(frame, key_column, editable, config, state_key, order=None, height=None):
    """Muestra una tabla editable y devuelve {id: {columna: nuevo}} con lo que cambió la persona."""
    columns = order or list(frame.columns)
    view = frame[columns].reset_index(drop=True)
    disabled = [c for c in columns if c not in editable]
    options = {"height": height} if height else {}
    edited = st.data_editor(view, column_config=config, disabled=disabled, hide_index=True, key=state_key, num_rows="fixed", **options)
    return diff_rows(view, edited, key_column, editable)


def save_bar(changes, label="Guardar cambios"):
    """Barra de guardado: True cuando la persona confirma los cambios pendientes."""
    if not changes:
        st.caption("Edita una celda para modificarla; los cambios se guardan juntos.")
        return False
    columns = sorted({c for v in changes.values() for c in v})
    st.info(f"{len(changes)} fila(s) con cambios en: {', '.join(columns)}")
    return st.button(f"{label} ({len(changes)})", type="primary")


def show_dataframe(frame, config=None, height=None):
    options = {"height": height} if height else {}
    st.dataframe(frame, hide_index=True, column_config=config or {}, **options)


def as_frame(rows, columns):
    return pd.DataFrame(rows, columns=columns)
