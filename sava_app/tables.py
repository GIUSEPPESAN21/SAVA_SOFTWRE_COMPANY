"""Tablas modernas: tabla rica en HTML (pastillas de estado, avatares, moneda COP, barras de progreso, fechas legibles),
filtros tipo píldora y edición en línea opcional.

``rich_table_html`` y ``diff_rows`` son puras y se prueban sin Streamlit. Todo texto de la hoja se escapa antes de ir al HTML.
``editable_table`` solo conecta ``diff_rows`` a ``st.data_editor`` (modo «Editar en tabla»).
"""
from datetime import date, datetime
from html import escape

import pandas as pd
import streamlit as st

from sava_app import theme
from sava_app.schema import text, to_number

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


# --- tabla rica (HTML) ------------------------------------------------------------------------------------

MONTHS_SHORT_ES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
STAGE_TONES = {
    "1. Prospecto nuevo": "violet", "2. Contacto": "info", "3. Diagnóstico 30m": "warning", "4. Demo 48h y Propuesta": "orange",
    "5. Cierre": "success", "6. Instalación": "teal", "7. SAVA Care": "info", "Perdido": "neutral",
}
EVENT_TONES = {"Programada": "info", "Realizada": "success", "Cancelada": "neutral"}


def money_text(value):
    """1350000 -> «$ 1.350.000» (puntos de miles, sin decimales); vacío -> «—»."""
    number = number_or_none(value)
    if number is None:
        return "—"
    return "$ " + f"{number:,.0f}".replace(",", ".")


def date_text(value):
    """ISO/datetime/date -> «20 nov 2026»; vacío o inválido -> «—»."""
    day = value if isinstance(value, date) and not isinstance(value, datetime) else (value.date() if isinstance(value, datetime) else to_date(value))
    return f"{day.day} {MONTHS_SHORT_ES[day.month - 1]} {day.year}" if day else "—"


def _cell_html(column, value):
    kind = column.get("kind", "text")
    empty = value is None or (isinstance(value, float) and value != value) or text(value) == ""
    if kind == "person":
        return theme.person_html(text(value))
    if kind == "progress":
        return theme.bar_html(0 if empty else number_or_none(value) or 0, column.get("tone", "info")) if not empty else '<span class="muted">—</span>'
    if empty:
        return '<span class="muted">—</span>'
    if kind == "pill":
        label = text(value)
        tone = column.get("tones", {}).get(label, column.get("tone", "neutral"))
        return theme.pill_html(label, tone, column.get("icons", {}).get(label, ""))
    if kind == "money":
        return f'<span class="money">{escape(money_text(value))}</span>'
    if kind == "number":
        number = number_or_none(value)
        return escape(f"{number:,.0f}".replace(",", ".") if number is not None and float(number).is_integer() else text(value))
    if kind == "date":
        return escape(date_text(value))
    if kind == "strong":
        return f'<span class="strong">{escape(text(value))}</span>'
    if kind == "muted":
        return f'<span class="muted">{escape(text(value))}</span>'
    return escape(text(value))


def rich_table_html(columns, rows, limit=500):
    """columns: [{'key','label','kind'(text|strong|muted|pill|money|number|date|person|progress),'tones','tone','icons','align'}]; rows: [dict]."""
    def classes(column):
        kind = column.get("kind")
        return " ".join(name for name, on in (("num", kind in ("money", "number") or column.get("align") == "right"),
                                              ("nw", kind in ("date", "money", "pill", "number", "person"))) if on)
    head = "".join(f'<th class="{"num" if "num" in classes(c) else ""}">{escape(c["label"])}</th>' for c in columns)
    body = []
    for row in rows[:limit]:
        cells = "".join(f'<td class="{classes(c)}">{_cell_html(c, row.get(c["key"]))}</td>' for c in columns)
        body.append(f"<tr>{cells}</tr>")
    return f'<div class="sv-table-wrap"><table class="sv-table"><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def rich_table(columns, rows, empty=("No hay datos todavía", ""), limit=500, icon="📭"):
    """Dibuja la tabla rica; sin filas muestra un estado vacío amable en vez de una grilla en blanco."""
    if not rows:
        theme.empty_state(empty[0], empty[1], icon)
        return
    st.markdown(rich_table_html(columns, rows, limit), unsafe_allow_html=True)
    if len(rows) > limit:
        st.caption(f"Mostrando {limit} de {len(rows)} filas.")


def _thousands(value):
    number = number_or_none(value)
    return "" if number is None else (f"{number:,.0f}".replace(",", ".") if float(number).is_integer() else f"{number:,.1f}".replace(",", "."))


def goal_table(goals, with_person=True):
    """Metas del mes (lista de dicts de ``payroll.goal_progress``) como tabla rica con barra de avance."""
    rows = [{"persona": g.get("Persona", ""), "indicador": g["Indicador"], "logro": f"{_thousands(g['Logrado'])} / {_thousands(g['Objetivo'])}",
             "avance": g["Avance %"]} for g in goals]
    columns = ([{"key": "persona", "label": "Persona", "kind": "person"}] if with_person else []) + [
        {"key": "indicador", "label": "Indicador", "kind": "strong"}, {"key": "logro", "label": "Logrado / objetivo", "kind": "text"},
        {"key": "avance", "label": "Avance", "kind": "progress", "tone": "info"}]
    rich_table(columns, rows, empty=("Aún no hay metas este mes", "Las define una persona líder en Administración → Metas del equipo."), icon="🎯")


def liquidation_table(liq, users):
    """Liquidaciones guardadas (hoja 12) como tabla rica; ``users`` resuelve los nombres."""
    names = {text(r["user_id"]): text(r["nombre_completo"]) for _, r in users.iterrows()}
    rows = [{"periodo": text(r["periodo"]), "persona": names.get(text(r["user_id"]), text(r["user_id"])), "honorarios": to_number(r["honorarios_cop"]),
             "comision": to_number(r["comision_cop"]), "bono": to_number(r["bono_equipo_cop"]), "extra": to_number(r["horas_extra_cop"]),
             "total": to_number(r["total_cop"]), "estado": text(r["estado"]), "pagado": text(r["pagado_en"])} for _, r in liq.iterrows()]
    rich_table([
        {"key": "periodo", "label": "Periodo", "kind": "muted"}, {"key": "persona", "label": "Persona", "kind": "person"},
        {"key": "honorarios", "label": "Honorarios", "kind": "money"}, {"key": "comision", "label": "Comisión", "kind": "money"},
        {"key": "bono", "label": "Bono equipo", "kind": "money"}, {"key": "extra", "label": "Horas extra", "kind": "money"},
        {"key": "total", "label": "Total", "kind": "money"},
        {"key": "estado", "label": "Estado", "kind": "pill", "tones": {"Calculada": "warning", "Pagada": "success"}}, {"key": "pagado", "label": "Pagado el", "kind": "date"}],
        rows, empty=("Sin liquidaciones guardadas", ""), icon="💰")


def edit_toggle(key, label="✏️ Editar en tabla"):
    """Interruptor para pasar de la tabla de lectura a la edición en línea."""
    return st.toggle(label, key=key, help="Cambia celdas directamente y guarda todo junto.")


# --- columnas (modo edición) -----------------------------------------------------------------------------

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
