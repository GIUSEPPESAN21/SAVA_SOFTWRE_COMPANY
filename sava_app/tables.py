"""Tablas modernas: tabla rica en HTML (pastillas de estado, avatares, moneda COP, barras de progreso, fechas legibles),
filtros tipo píldora y edición en línea opcional.

``rich_table_html`` y ``diff_rows`` son puras y se prueban sin Streamlit. Todo texto de la hoja se escapa antes de ir al HTML.
``editable_table`` edita en un formulario normal (sin cuadrícula ni modo «Editar en lote»).
"""
import re
from datetime import date, datetime
from html import escape

import pandas as pd
import streamlit as st

from sava_app import goals as goal_rules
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


_WIDTHS = {
    "stack": "28%", "title": "26%", "strong": "22%", "person": "16%", "pill": "11%",
    "date": "10%", "due": "11%", "number": "8%", "progress": "12%", "money": "12%",
    "muted": "14%", "text": "14%",
}


def _cell_html(column, value, row=None):
    row = row or {}
    kind = column.get("kind", "text")
    empty = value is None or (isinstance(value, float) and value != value) or text(value) == ""
    if kind == "person":
        return theme.person_html(text(value))
    if kind == "progress":
        return theme.bar_html(0 if empty else number_or_none(value) or 0, column.get("tone", "info")) if not empty else '<span class="muted">—</span>'
    if kind == "stack":
        title = text(value)
        extra = text(row.get(column.get("extra", "detalle"), ""))
        if not title and not extra:
            return '<span class="muted">—</span>'
        sub = f'<span class="sub">{escape(extra)}</span>' if extra else ""
        return f'<div class="sv-stack"><span class="sv-title" title="{escape(title)}">{escape(title)}</span>{sub}</div>'
    if empty:
        return '<span class="muted">—</span>'
    if kind == "due":
        cls = "due-late" if row.get("late") else ("due-today" if row.get("due_today") else "due-ok")
        return f'<span class="sv-due {cls}">{escape(date_text(value))}</span>'
    if kind == "pill":
        label = text(value)
        tone = column.get("tones", {}).get(label, column.get("tone", "neutral"))
        shown = re.sub(r"^\d+\.\s*", "", label) if column.get("strip_prefix") else label  # «4. Demo 48h…» -> «Demo 48h…»
        return theme.pill_html(shown, tone, column.get("icons", {}).get(label, ""), title=label)
    if kind == "money":
        return f'<span class="money">{escape(money_text(value))}</span>'
    if kind == "number":
        number = number_or_none(value)
        suffix = column.get("suffix", "")
        shown = f"{number:,.0f}".replace(",", ".") if number is not None and float(number).is_integer() else text(value)
        return escape(shown + suffix if number is not None else text(value))
    if kind == "date":
        return escape(date_text(value))
    if kind == "strong":
        return f'<span class="strong sv-title" title="{escape(text(value))}">{escape(text(value))}</span>'
    if kind == "muted":
        return f'<span class="muted">{escape(text(value))}</span>'
    return escape(text(value))


def _col_width(column):
    return column.get("width") or _WIDTHS.get(column.get("kind", "text"), "12%")


def _row_class(row):
    names = []
    if row.get("late"):
        names.append("is-late")
    if text(row.get("estado")) == "Completada" or row.get("done"):
        names.append("is-done")
    return " ".join(names)


def rich_table_html(columns, rows, limit=500):
    """columns: [{'key','label','kind'(text|strong|stack|muted|pill|money|number|date|due|person|progress),'tones','tone','icons','align','width','extra'}]; rows: [dict]."""
    def classes(column):
        kind = column.get("kind")
        return " ".join(name for name, on in (("num", kind in ("money", "number") or column.get("align") == "right"),
                                              ("nw", kind in ("date", "due", "money", "pill", "number", "person") or bool(column.get("nowrap")))) if on)
    colgroup = "".join(f'<col style="width:{escape(_col_width(c))}">' for c in columns)
    head = "".join(f'<th class="{"num" if "num" in classes(c) else ""}" title="{escape(c["label"])}">{escape(c["label"])}</th>' for c in columns)
    body = []
    for row in rows[:limit]:
        cells = "".join(f'<td class="{classes(c)}">{_cell_html(c, row.get(c["key"]), row)}</td>' for c in columns)
        cls = _row_class(row)
        attr = f' class="{cls}"' if cls else ""
        body.append(f"<tr{attr}>{cells}</tr>")
    min_width = max(420, min(1120, 125 * len(columns)))  # tablas angostas caben en su columna; las anchas se desplazan en vez de aplastarse
    return (f'<div class="sv-table-wrap"><table class="sv-table" style="min-width:{min_width}px"><colgroup>{colgroup}</colgroup>'
            f'<thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>')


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
             "avance": g["Avance %"], "ritmo": g.get("Ritmo", ""), "paso": goal_rules.next_step_text(g),
             "detalle": goal_rules.projection_text(g)} for g in goals]
    columns = ([{"key": "persona", "label": "Persona", "kind": "person"}] if with_person else []) + [
        {"key": "indicador", "label": "Indicador", "kind": "strong", "width": "16%"},
        {"key": "logro", "label": "Logrado / objetivo", "kind": "text", "width": "13%"},
        {"key": "avance", "label": "Avance", "kind": "progress", "tone": "info", "width": "15%"},
        {"key": "ritmo", "label": "Ritmo", "kind": "pill", "tones": goal_rules.STATUS_TONES, "width": "12%"},
        {"key": "paso", "label": "Para cumplir", "kind": "stack", "width": "28%"}]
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


def _row_label_column(view, key_column, config):
    for column in view.columns:
        if column != key_column and config.get(column, 0) is not None and view[column].map(lambda v: isinstance(v, str)).all():
            return column
    return key_column


def _field(column, current, conf, key):
    """Un campo de formulario a partir de la configuración de la columna (texto, número, fecha, lista o casilla)."""
    tc = (conf or {}).get("type_config") or {}
    kind, label = tc.get("type", "text"), (conf or {}).get("label") or column
    missing = current is None or (not isinstance(current, (list, tuple)) and pd.isna(current))
    if kind == "selectbox":
        options = list(tc.get("options") or [])
        return st.selectbox(label, options, index=options.index(current) if current in options else None, key=key, placeholder="Elige…")
    if kind == "number":
        step, low, high = tc.get("step"), tc.get("min_value"), tc.get("max_value")
        integral = (step is None or float(step).is_integer()) and (missing or float(current).is_integer())
        cast = int if integral else float
        args = {"step": cast(step or 1), "format": "%d" if integral else "%g"}
        args.update({k: cast(v) for k, v in (("min_value", low), ("max_value", high)) if v is not None})
        return st.number_input(label, value=None if missing else cast(current), key=key, **args)
    if kind == "date":
        value = None if missing else (current.date() if isinstance(current, datetime) else current)
        return st.date_input(label, value=value if isinstance(value, date) else None, key=key, format="DD/MM/YYYY")
    if kind == "checkbox":
        return st.checkbox(label, value=bool(current) and not missing, key=key)
    return st.text_input(label, value="" if missing else str(current), max_chars=tc.get("max_chars"), key=key)


def editable_table(frame, key_column, editable, config, state_key, order=None, height=None, all_rows=False):
    """Edición en modo normal (sin cuadrícula): eliges una fila, cambias sus campos en un formulario y guardas.

    Con ``all_rows`` muestra un formulario con todas las filas (p. ej. parámetros). Devuelve {id: {columna: nuevo}}
    solo cuando la persona pulsa «Guardar cambios» y algo cambió.
    """
    columns = order or list(frame.columns)
    view = frame[columns].reset_index(drop=True)
    if view.empty:
        return {}
    label_column = _row_label_column(view, key_column, config)
    labels = [text(v) or text(k) for v, k in zip(view[label_column], view[key_column])]
    if all_rows:
        positions = list(range(len(view)))
    else:
        pick = st.selectbox(":material/edit: Editar", list(range(len(view))), index=None, format_func=lambda i: labels[i],
                            placeholder="Busca y elige una fila para editarla…", key=f"{state_key}_pick")
        if pick is None:
            return {}
        positions = [pick]
    new_values = {}
    with st.form(f"{state_key}_form", border=not all_rows):
        if all_rows:
            grid = st.columns(2)
            for n, position in enumerate(positions):
                row_id = text(view.iloc[position][key_column])
                with grid[n % 2]:
                    for column in editable:
                        conf = dict(config.get(column) or {}, label=labels[position])
                        new_values[(position, column)] = _field(column, view.iloc[position][column], conf, f"{state_key}_{row_id}_{column}")
        else:
            position = positions[0]
            row_id = text(view.iloc[position][key_column])
            grid = st.columns(min(3, len(editable)))
            for n, column in enumerate(editable):
                with grid[n % len(grid)]:
                    new_values[(position, column)] = _field(column, view.iloc[position][column], config.get(column), f"{state_key}_{row_id}_{column}")
        submitted = st.form_submit_button(":material/save: Guardar cambios", type="primary")
    if not submitted:
        return {}
    changes = {}
    for (position, column), after in new_values.items():
        if _normalize(view.iloc[position][column]) != _normalize(after):
            changes.setdefault(text(view.iloc[position][key_column]), {})[column] = after
    if not changes:
        st.info("No hay cambios para guardar.")
    return changes


def save_bar(changes, label="Guardar cambios"):  # noqa: ARG001
    """Compatibilidad: el formulario ya trae su propio botón de guardar; True si hay cambios confirmados."""
    return bool(changes)


def _num(value):
    raw = re.sub(r"[^\d,.\-]", "", text(value))
    if not raw:
        return None
    if "," in raw:  # 12,5 -> 12.5 ; 1.234,5 -> 1234.5
        raw = raw.replace(".", "").replace(",", ".")
    elif raw.count(".") > 1 or re.fullmatch(r"-?\d{1,3}(\.\d{3})+", raw):  # 1.234.567 -> miles
        raw = raw.replace(".", "")
    try:
        return float(raw)
    except ValueError:
        return None


def _cmp(kind, value):
    """Forma comparable de un valor según el tipo de campo (evita guardar «cambios» que no lo son)."""
    if kind in ("money", "pct", "number"):
        number = value if isinstance(value, (int, float)) and not isinstance(value, bool) else _num(value)
        return None if number is None or number != number else round(float(number), 4)
    if kind == "date":
        if isinstance(value, (datetime, date)):
            return value.isoformat()[:10]
        return text(value)[:10]
    return text(value).strip()


def _display(kind, value):
    if kind == "money":
        number = _cmp("money", value)
        return "" if number is None else "$ " + f"{number:,.0f}".replace(",", ".")
    if kind == "pct":
        number = _cmp("pct", value)
        return "" if number is None else f"{number:g} %".replace(".", ",")
    return text(value)


def _inline_widget(column, value, key, state_key):
    """Campo sin borde dentro de la celda; al cambiar marca la celda para guardarla."""
    kind = column["edit"]
    common = {"label": column["label"], "key": key, "label_visibility": "collapsed", "on_change": _mark_cell, "args": (state_key, key)}
    if kind == "select":
        options = list(column["options"])
        current = text(value)
        return st.selectbox(index=options.index(current) if current in options else None, options=options,
                            format_func=column.get("format", str), placeholder="—", **common)
    if kind == "date":
        day = value if isinstance(value, date) else to_date(value)
        if isinstance(day, datetime):
            day = day.date()
        return st.date_input(value=day if isinstance(day, date) else None, format="DD/MM/YYYY", **common)
    if kind == "number":
        step = float(column.get("step", 1))
        number = _cmp("number", value)
        return st.number_input(value=number, min_value=float(column.get("min", 0)), max_value=float(column.get("max", 1e9)), step=step,
                               format="%.1f" if step < 1 else "%.0f", **common)
    return st.text_input(value=_display(kind, value), max_chars=column.get("max_chars", 250), placeholder=column.get("placeholder", "—"), **common)


def _mark_cell(state_key, key):
    st.session_state.setdefault("_inline_dirty", {}).setdefault(state_key, set()).add(key)


def inline_table(rows, columns, state_key, row_key="id", can_edit=None, page_size=25, empty=("No hay datos todavía", ""), icon="inventory_2"):
    """Tabla visual que se edita en el mismo lugar (sin modo aparte): cada celda editable es un campo sin borde y se guarda
    apenas cambia.

    ``columns``: specs de ``rich_table`` (key, label, kind…) más ``w`` (ancho relativo) y, si se edita, ``edit``
    («text», «money», «pct», «number», «date», «select» con ``options``). ``can_edit(row)`` devuelve True, False o el
    conjunto de claves de columna que esa persona puede cambiar en esa fila. Devuelve {id: {columna: nuevo}} una sola vez.
    """
    if not rows:
        theme.empty_state(empty[0], empty[1], icon)
        return {}
    limit = st.session_state.get(f"{state_key}__limit", page_size)
    widths = [column.get("w", 1) for column in columns]
    template = " ".join(f"{w}fr" for w in widths)
    cells, deleted = {}, []
    with st.container(border=True, key=f"itbl-{state_key}"):
        st.markdown(f'<div class="it-head" style="grid-template-columns:{template}">'
                    + "".join(f'<span class="{"num" if c.get("kind") in ("money", "number") else ""}">{escape(c["label"])}</span>' for c in columns)
                    + "</div>", unsafe_allow_html=True)
        for row in rows[:limit]:
            row_id = text(row[row_key])
            allowed = can_edit(row) if can_edit else True
            line = st.columns(widths, gap="small", vertical_alignment="center")
            for slot, column in zip(line, columns):
                editable = column.get("edit") and (allowed is True or (isinstance(allowed, (set, frozenset)) and column["key"] in allowed))
                if editable and column["edit"] == "delete":
                    with slot.popover("", icon=":material/delete:", help="Eliminar"):
                        st.caption("¿Eliminar definitivamente? Queda registrado en la auditoría.")
                        if st.button("Eliminar", type="primary", key=f"it_{state_key}_{row_id}_del", use_container_width=True):
                            deleted.append(row_id)
                elif editable:
                    key = f"it_{state_key}_{row_id}_{column['key']}"
                    cells[key] = (row_id, column, row.get(column["key"]))
                    with slot:
                        _inline_widget(column, row.get(column["key"]), key, state_key)
                else:
                    if column.get("edit") != "delete":
                        shown = row.get(column.get("display", column["key"]))
                        slot.markdown(f'<div class="it-cell">{_cell_html(column, shown, row)}</div>', unsafe_allow_html=True)
        if len(rows) > limit:
            if st.button(f"Ver más ({len(rows) - limit} restantes)", key=f"{state_key}__more"):
                st.session_state[f"{state_key}__limit"] = limit + page_size
                st.rerun()
    dirty = st.session_state.get("_inline_dirty", {}).pop(state_key, set())
    changes = {}
    for key in dirty:
        if key not in cells:
            continue
        row_id, column, original = cells[key]
        kind = column["edit"]
        new = st.session_state.pop(key, None)  # el campo vuelve a leer el dato guardado en la siguiente pasada
        if kind in ("money", "pct"):
            new = _num(new)
        changed = _cmp(kind, new) != _cmp(kind, original)
        if kind == "date":
            new = new.isoformat()[:10] if hasattr(new, "isoformat") else text(new)[:10]
        if changed and not (kind in ("money", "pct", "number") and new is None and original not in (None, "")):
            changes.setdefault(row_id, {})[column["key"]] = new
    for row_id in deleted:
        changes[row_id] = {"__delete__": True}
    return changes


def show_dataframe(frame, config=None, height=None):
    options = {"height": height} if height else {}
    st.dataframe(frame, hide_index=True, column_config=config or {}, **options)


def as_frame(rows, columns):
    return pd.DataFrame(rows, columns=columns)


def goal_status_html(goals):
    """Franja con el conteo de metas por ritmo (Atrasada, En riesgo, En ritmo, Cumplida) para ver el mes de un vistazo."""
    counts = goal_rules.summary(goals)
    pills = [theme.pill_html(f"{counts[status]} {status.lower() if counts[status] == 1 else _plural(status)}", goal_rules.STATUS_TONES[status])
             for status in goal_rules.STATUS_ORDER if counts.get(status)]
    return f'<div class="sv-goal-strip">{" ".join(pills)}</div>' if pills else ""


def _plural(status):
    return {"Cumplida": "cumplidas", "En ritmo": "en ritmo", "En riesgo": "en riesgo", "Atrasada": "atrasadas", "Por empezar": "por empezar"}[status]
