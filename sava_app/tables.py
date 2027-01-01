"""Listas y tablas de la app: filas de lectura (pastillas de estado, avatares, moneda COP, avance, fechas legibles) con sus
acciones a la derecha.

``rich_table`` solo muestra. ``data_list`` muestra y deja actuar: cada fila tiene «Editar», que abre un formulario corto en una
ventana. ``sheet_grid`` es la única cuadrícula: se usa para editar documentos de Excel. Todo texto se escapa antes de ir al HTML.
"""
import re
from datetime import date, datetime
from html import escape

import streamlit as st

from sava_app import goals as goal_rules
from sava_app import theme
from sava_app.schema import shown as shown_text, text, to_number

STAGE_EMOJI = {
    "1. Prospecto nuevo": "🔵", "2. Contacto": "🟣", "3. Diagnóstico 30m": "🟡", "4. Demo 48h y Propuesta": "🟠",
    "5. Cierre": "🟢", "6. Instalación": "🛠️", "7. SAVA Care": "💙", "Perdido": "⚫",
}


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
    if kind == "whatsapp":  # value = enlace wa.me; el texto visible es el número
        label = text(row.get(column.get("label_key", "telefono"))) or "Escribir"
        return (f'<a class="sv-wa" href="{escape(text(value), quote=True)}" target="_blank" rel="noopener noreferrer">'
                f'<span class="msi" aria-hidden="true">chat</span>{escape(label)}</a>')
    if kind == "due":
        cls = "due-late" if row.get("late") else ("due-today" if row.get("due_today") else "due-ok")
        return f'<span class="sv-due {cls}">{escape(date_text(value))}</span>'
    if kind == "pill":
        label = text(value)
        tone = column.get("tones", {}).get(label, column.get("tone", "neutral"))
        shown = re.sub(r"^\d+\.\s*", "", shown_text(label)) if column.get("strip_prefix") else shown_text(label)  # «4. Demo 48h…» -> «Demo 48h…»
        return theme.pill_html(shown, tone, column.get("icons", {}).get(label, ""), title=shown_text(label))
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
        return f'<span class="strong sv-title" title="{escape(shown_text(value))}">{escape(shown_text(value))}</span>'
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
    rich_table(columns, rows, empty=("Aún no hay metas este mes", "Las define una persona líder en Ajustes → Metas del equipo."), icon="🎯")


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


def sheet_grid(rows, columns, state_key, row_key="id", can_edit=None, page_size=25, empty=("No hay datos todavía", ""), icon="inventory_2"):
    """Cuadrícula para editar documentos de Excel dentro de la app: cada celda es un campo y se guarda apenas cambia.

    Devuelve {id: {columna: nuevo}} una sola vez. Los datos del programa no usan esto, usan ``data_list``.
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


# --- lista de datos con formulario de edición -------------------------------------------------------------------

PENDING = "_list_pending"


def _allowed(can_edit, row, column):
    """True si esa persona puede cambiar esa columna en esa fila."""
    allowed = can_edit(row) if can_edit else True
    return bool(column.get("edit")) and (allowed is True or (isinstance(allowed, (set, frozenset)) and column["key"] in allowed))


def _form_field(column, value, key):
    """Campo del formulario según ``edit``: text, area, money, pct, number, date, select o check."""
    kind, label = column["edit"], column.get("form_label") or column["label"]
    if kind == "select":
        options, current = list(column["options"]), text(value)
        return st.selectbox(label, options, index=options.index(current) if current in options else None, format_func=column.get("format", str),
                            placeholder="Elige…", key=key)
    if kind == "date":
        return st.date_input(label, value=to_date(value.isoformat() if isinstance(value, date) else value), format="DD/MM/YYYY", key=key)
    if kind == "number":
        step = float(column.get("step", 1))
        return st.number_input(label, value=_cmp("number", value), min_value=float(column.get("min", 0)), max_value=float(column.get("max", 1e9)),
                               step=step, format="%.1f" if step < 1 else "%.0f", key=key)
    if kind == "check":
        return st.checkbox(label, value=bool(value), key=key)
    if kind == "area":
        return st.text_area(label, value=text(value), max_chars=column.get("max_chars", 2000), height=100, key=key)
    return st.text_input(label, value=_display(kind, value), max_chars=column.get("max_chars", 250), placeholder=column.get("placeholder", ""), key=key)


def _clean(kind, value):
    if kind in ("money", "pct"):
        return _num(value)
    if kind == "date":
        return value.isoformat()[:10] if hasattr(value, "isoformat") else ""
    return value.strip() if isinstance(value, str) else value


def changed_fields(row, columns, values):
    """{columna: nuevo} solo con lo que cambió de verdad; un número vacío no borra un valor existente."""
    changes = {}
    for column in columns:
        key, kind = column["key"], column["edit"]
        if key not in values:
            continue
        new, old = _clean(kind, values[key]), row.get(key)
        if kind == "check":
            if bool(new) != bool(old):
                changes[key] = bool(new)
        elif _cmp(kind, new) != _cmp(kind, old) and not (kind in ("money", "pct", "number") and new is None and old not in (None, "")):
            changes[key] = new
    return changes


def take_pending(state_key):
    """Lo que se guardó en ``edit_dialog`` y aún no se ha procesado."""
    return st.session_state.get(PENDING, {}).pop(state_key, {})


def _send(state_key, row_id, changes):
    st.session_state.setdefault(PENDING, {}).setdefault(state_key, {})[row_id] = changes
    st.rerun()


@st.dialog("Editar", width="large")
def edit_dialog(state_key, row_id, row, columns, can_delete, title):
    """Formulario de una fila. Lo guardado lo recoge ``data_list`` en la siguiente pasada."""
    st.markdown(f'<div class="sv-form-title">{escape(title)}</div>', unsafe_allow_html=True)
    values, wide = {}, [c for c in columns if c["edit"] == "area" or c.get("wide")]
    for column in [c for c in columns if c.get("wide") and c["edit"] != "area"]:
        values[column["key"]] = _form_field(column, row.get(column["key"]), f"ed_{state_key}_{row_id}_{column['key']}")
    short = [c for c in columns if c not in wide]
    slots = st.columns(2, gap="medium")
    for n, column in enumerate(short):
        with slots[n % 2]:
            values[column["key"]] = _form_field(column, row.get(column["key"]), f"ed_{state_key}_{row_id}_{column['key']}")
    for column in [c for c in columns if c["edit"] == "area"]:
        values[column["key"]] = _form_field(column, row.get(column["key"]), f"ed_{state_key}_{row_id}_{column['key']}")
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        if columns and st.button("Guardar", type="primary", icon=":material/check:", key=f"ed_{state_key}_save"):
            changes = changed_fields(row, columns, values)
            if changes:
                _send(state_key, row_id, changes)
            else:
                st.rerun()
        if can_delete:
            with st.popover("Eliminar", icon=":material/delete:"):
                st.write("Se borra definitivamente y queda registrado en la auditoría.")
                if st.button("Sí, eliminar", key=f"ed_{state_key}_delete", type="primary"):
                    _send(state_key, row_id, {"__delete__": True})


def _row_html(columns, row, template):
    cells = []
    for n, column in enumerate(columns):
        shown = row.get(column.get("display", column["key"]))
        empty = shown is None or shown == "" or (isinstance(shown, float) and shown != shown)
        label = f'<span class="dt-lab">{escape(column["label"])}</span>' if n and column.get("kind") in (None, "text", "muted", "number", "money", "date", "due", "progress") else ""
        cells.append(f'<div{" class=dt-empty" if empty and n else ""}>{label}{_cell_html(column, shown, row)}</div>')
    return f'<div class="dt-row {_row_class(row)}" style="grid-template-columns:{template}">{"".join(cells)}</div>'


def data_list(rows, columns, state_key, row_key="id", can_edit=None, page_size=20, empty=("No hay datos todavía", ""), icon="inventory_2",
              title_key=None, check=None, link=None, head=True, open_row=""):
    """Lista profesional: filas de lectura y, a la derecha, «Editar» (abre un formulario corto).

    ``columns``: specs de ``rich_table`` (key, label, kind…) más ``w`` (ancho relativo), ``edit`` (tipo de campo del formulario),
    ``hidden`` (solo aparece en el formulario) y ``form_label``; ``edit: "delete"`` permite eliminar. ``can_edit(row)`` devuelve True,
    False o el conjunto de claves que esa persona puede cambiar. ``check(row)`` devuelve la ayuda del botón ✓ de un clic (o None).
    ``link(row)`` devuelve los argumentos de ``st.link_button`` (o None). Con ``open_row`` el lápiz no abre este formulario: se
    devuelve {"__open__": True} y quien llama abre el suyo.
    Devuelve {id: {columna: nuevo}} una sola vez; {"__delete__": True} al eliminar y {"__check__": True} al pulsar ✓.
    """
    pending = take_pending(state_key)
    if not rows:
        theme.empty_state(empty[0], empty[1], icon)
        return {}
    shown = [c for c in columns if not c.get("hidden") and c.get("edit") != "delete"]
    forms = [c for c in columns if c.get("edit") and c["edit"] != "delete"]
    remove = next((c for c in columns if c.get("edit") == "delete"), None)
    limit = st.session_state.get(f"{state_key}__limit", page_size)
    template = " ".join(f"minmax(0,{c.get('w', 1)}fr)" for c in shown)
    actions = {text(r[row_key]): ([c for c in forms if _allowed(can_edit, r, c)], bool(remove and _allowed(can_edit, r, remove))) for r in rows[:limit]}
    editable = bool(open_row) or any(fields or drop for fields, drop in actions.values())
    pad = f"padding-right:{(48 if editable else 0) + (150 if link else 0) + 14}px;" + (f"padding-left:{14 + 48}px;" if check else "")
    changes = {row_id: cols for row_id, cols in pending.items() if row_id in {text(r[row_key]) for r in rows}}
    with st.container(key=f"dt-{state_key}"):
        if head:
            st.markdown(f'<div class="dt-head" style="grid-template-columns:{template};{pad}">' + "".join(f"<span>{escape(c['label'])}</span>" for c in shown)
                        + "</div>", unsafe_allow_html=True)
        for row in rows[:limit]:
            row_id = text(row[row_key])
            fields, can_delete = actions[row_id]
            with st.container(key=f"dr-{state_key}-{row_id}", horizontal=True, vertical_alignment="center"):
                if check:
                    tip = check(row)
                    if st.button("", icon=":material/check:" if tip else ":material/check_circle:", key=f"ck_{state_key}_{row_id}", help=tip or None,
                                 disabled=not tip, type="secondary" if tip else "tertiary"):
                        changes[row_id] = {"__check__": True}
                st.markdown(_row_html(shown, row, template), unsafe_allow_html=True)
                if link:
                    spec = link(row)
                    with st.container(key=f"wago-{state_key}-{row_id}" if spec else f"nolink-{state_key}-{row_id}", width=150):
                        if spec:
                            st.link_button(**spec, use_container_width=True)
                        else:  # reserva el ancho para que las columnas queden alineadas con el encabezado
                            st.markdown("&nbsp;")
                if open_row:
                    if st.button("", icon=":material/edit:", key=f"ed_{state_key}_{row_id}", help=open_row, type="tertiary"):
                        changes[row_id] = {"__open__": True}
                elif fields or can_delete:
                    if st.button("", icon=":material/edit:", key=f"ed_{state_key}_{row_id}", help="Editar", type="tertiary"):
                        edit_dialog(state_key, row_id, row, fields, can_delete, text(row.get(title_key or shown[0].get("display", shown[0]["key"]))))
        if len(rows) > limit and st.button(f"Ver más ({len(rows) - limit} restantes)", key=f"{state_key}__more", type="tertiary", use_container_width=True):
            st.session_state[f"{state_key}__limit"] = limit + page_size
            st.rerun()
    return changes


def split_changes(changes):
    """(editados, eliminados, marcados con ✓) a partir de lo que devuelve ``data_list``."""
    removed = [i for i, cols in changes.items() if cols.get("__delete__")]
    checked = [i for i, cols in changes.items() if cols.get("__check__")]
    return {i: cols for i, cols in changes.items() if i not in removed and i not in checked}, removed, checked


def goal_status_html(goals):
    """Franja con el conteo de metas por ritmo (Atrasada, En riesgo, En ritmo, Cumplida) para ver el mes de un vistazo."""
    counts = goal_rules.summary(goals)
    pills = [theme.pill_html(f"{counts[status]} {status.lower() if counts[status] == 1 else _plural(status)}", goal_rules.STATUS_TONES[status])
             for status in goal_rules.STATUS_ORDER if counts.get(status)]
    return f'<div class="sv-goal-strip">{" ".join(pills)}</div>' if pills else ""


def _plural(status):
    return {"Cumplida": "cumplidas", "En ritmo": "en ritmo", "En riesgo": "en riesgo", "Atrasada": "atrasadas", "Por empezar": "por empezar"}[status]
