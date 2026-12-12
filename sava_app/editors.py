"""Editores en el mismo lugar: metas del mes, documentos Word/Excel dentro de la app y propuestas guardadas solas.

Word: cada línea del editor es un párrafo («# » título, «## » subtítulo, «### » sección, «- » viñeta). Al guardar solo se
reescriben los párrafos que cambiaron (difflib), así se conservan tablas, imágenes, encabezados y estilos del original.
Excel: la hoja se edita celda a celda en la tabla visual; solo se escriben las celdas cambiadas (las fórmulas se respetan).
"""
import difflib
import re
from html import escape
from io import BytesIO
from math import ceil

import streamlit as st

from sava_app import actions, auth, tables
from sava_app import goals as goal_rules
from sava_app.data import upsert_row, cot_now, replace_values, write_change
from sava_app.github_store import StoreError, git_blob_sha
from sava_app.schema import text
from sava_app.ui import attempt, authorize_fresh, today

WORD_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_HEADINGS = (("### ", "Heading 3"), ("## ", "Heading 2"), ("# ", "Heading 1"), ("- ", "List Bullet"))


# --- Metas ---------------------------------------------------------------------------------------------------------

def goals_editor(ctx, goals, state_key, with_person=True):
    """Metas del mes editables en la tabla: la dirección cambia objetivos (de todo el equipo y los suyos) y cada persona
    reporta su avance en las metas manuales. Lo automático (ventas, cierres) se calcula solo."""
    leader, me = auth.is_leader(ctx.user), ctx.user["id"]
    rows = [{"id": g["meta_id"], "persona": g.get("Persona", ""), "indicador": g["Indicador"], "objetivo": g["Objetivo"],
             "logrado": g["Logrado"], "avance": g["Avance %"], "auto": g["automatico"], "owner": g["user_id"],
             "ritmo": g.get("Ritmo", ""), "paso": goal_rules.next_step_text(g), "detalle": goal_rules.projection_text(g)} for g in goals]

    def can_edit(row):
        allowed = {"objetivo"} if leader else set()
        if not row["auto"] and (leader or row["owner"] == me):
            allowed.add("logrado")
        return allowed or False

    columns = ([{"key": "persona", "label": "Persona", "kind": "person", "w": 2}] if with_person else []) + [
        {"key": "indicador", "label": "Indicador", "kind": "strong", "w": 2.6},
        {"key": "objetivo", "label": "Objetivo", "kind": "number", "w": 1.1, "edit": "number", "max": 1e10},
        {"key": "logrado", "label": "Logrado", "kind": "number", "w": 1.1, "edit": "number", "max": 1e10},
        {"key": "avance", "label": "Avance", "kind": "progress", "tone": "info", "w": 1.4},
        {"key": "ritmo", "label": "Ritmo", "kind": "pill", "tones": goal_rules.STATUS_TONES, "w": 1.2},
        {"key": "paso", "label": "Para cumplir", "kind": "stack", "w": 2.4}] + (
        [{"key": "_del", "label": "", "w": 0.8, "edit": "delete"}] if leader else [])
    changes = tables.inline_table(rows, columns, state_key, can_edit=can_edit,
                                  empty=("Aún no hay metas este mes", "La dirección las define en Administración → Metas del equipo."), icon="flag")
    removed = [rid for rid, cols in changes.items() if cols.get("__delete__")]
    if removed:
        labels = {r["id"]: f"{r['persona']} · {r['indicador']}" for r in rows}
        if attempt(ctx, lambda: actions.delete_rows(
                ctx.store, ctx.user, "9_Metas", "meta_id", removed, lambda sheets, fresh, rid: auth.check_leader(fresh), "eliminar meta", labels),
                ok="Meta eliminada"):
            st.rerun()
    changes = {rid: cols for rid, cols in changes.items() if not cols.get("__delete__")}
    if changes:
        owners, stamp = {r["id"]: r["owner"] for r in rows}, today().isoformat()
        mapped = {rid: {**cols, "actualizado_en": stamp} for rid, cols in changes.items()}
        if attempt(ctx, lambda: actions.apply_inline_changes(
                ctx.store, ctx.user, "9_Metas", "meta_id", mapped,
                lambda sheets, fresh, rid, cols: auth.check_meta_write(sheets, fresh, owners[rid], cols), "editar metas"), ok="Meta actualizada"):
            st.rerun()


# --- Guardar documentos ------------------------------------------------------------------------------------------

def safe_filename(name):
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "documento"
    return stem[-80:]


def store_document(ctx, doc_id, sale_id, doc_type, filename, content, notes=""):
    """Sube (o reemplaza) un archivo y su fila en 4_Documentos_Venta con un id estable: repetir no duplica nada."""
    path = f"documentos/{sale_id or 'institucional'}/{doc_id}__{safe_filename(filename)}"
    row = {"doc_id": doc_id, "venta_id": sale_id, "tipo_documento": doc_type, "nombre_archivo": filename[:150],
           "ruta_repo_privado": path, "tamano_kb": max(1, ceil(len(content) / 1024)), "subido_por_id": ctx.user["id"],
           "fecha_subida": cot_now(), "notas": notes[:500]}
    try:
        authorize_fresh(ctx, lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id))
        ctx.store.put_document(path, content, f"Guardar {doc_type.lower()}", overwrite=True)
    except (StoreError, auth.AccessError) as exc:
        st.error(f"No se pudo guardar el documento: {exc}")
        return False
    return bool(attempt(ctx, lambda: write_change(
        ctx.store, ctx.user, "4_Documentos_Venta", lambda frame: upsert_row(frame, "doc_id", doc_id, row), "guardar documento", doc_id,
        f"{doc_type}; {row['tamano_kb']} KB", check=lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id))))


def store_proposal(ctx, sale, content):
    """La propuesta comercial queda guardada sola en los documentos de la venta (una por venta, se actualiza)."""
    if not auth.is_leader(ctx.user):  # el equipo descarga la propuesta; guardarla en Documentos es de la dirección
        return False
    sale_id = text(sale["venta_id"])
    return store_document(ctx, f"DOC-PROP-{sale_id.split('-')[-1]}", sale_id, "Propuesta",
                          f"Propuesta SAVA - {text(sale['empresa_nombre'])[:40]}.docx", content, "Generada por la app con la lista de precios oficial.")


def can_write(document, user):
    """Solo la dirección gestiona y cambia documentos."""
    return auth.is_leader(user)


def update_document(ctx, document, content):
    """Guarda una nueva versión editada en la app (solo la dirección o quien subió el archivo)."""
    doc_id, path = text(document["doc_id"]), text(document["ruta_repo_privado"])

    def check(sheets, fresh):
        auth.check_document_row(sheets, fresh, doc_id)
        docs = sheets["4_Documentos_Venta"]
        row = docs[docs["doc_id"].map(text) == doc_id].iloc[0]
        if not can_write(row, fresh):
            raise auth.AccessError("Solo la dirección o quien subió el documento puede editarlo.")

    try:
        authorize_fresh(ctx, check)
        ctx.store.put_document(path, content, "Editar documento en la app", overwrite=True)
    except (StoreError, auth.AccessError) as exc:
        st.error(f"No se pudo guardar: {exc}")
        return False
    return bool(attempt(ctx, lambda: write_change(
        ctx.store, ctx.user, "4_Documentos_Venta",
        lambda frame: replace_values(frame, "doc_id", doc_id, {"tamano_kb": max(1, ceil(len(content) / 1024)), "fecha_subida": cot_now()}),
        "editar documento", doc_id, f"sha {git_blob_sha(content)[:8]}", check=check), ok="Nueva versión guardada"))


# --- Word ------------------------------------------------------------------------------------------------------------

def _markup(paragraph):
    style = (paragraph.style.name if paragraph.style is not None else "") or ""
    body = paragraph.text.replace("\n", " ")
    if style.startswith("Title") or style == "Heading 1":
        return "# " + body
    if style == "Heading 2":
        return "## " + body
    if style.startswith("Heading"):
        return "### " + body
    if "List" in style:
        return "- " + body
    return body


def _parse_line(line, doc):
    names = {s.name for s in doc.styles}
    for prefix, style in _HEADINGS:
        if line.startswith(prefix):
            return line[len(prefix):], (style if style in names else None)
    return line, None


def docx_lines(content):
    from docx import Document
    return [_markup(p) for p in Document(BytesIO(content)).paragraphs]


def docx_apply(content, new_text):
    """Aplica el texto editado al .docx original cambiando solo los párrafos que cambiaron."""
    from docx import Document
    doc = Document(BytesIO(content))
    paragraphs = list(doc.paragraphs)
    old, new = [_markup(p) for p in paragraphs], new_text.replace("\r\n", "\n").split("\n")
    for tag, i1, i2, j1, j2 in reversed(difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes()):
        if tag == "equal":
            continue
        olds, news = paragraphs[i1:i2], new[j1:j2]
        for paragraph, line in zip(olds, news):
            body, style = _parse_line(line, doc)
            if paragraph.text != body:
                paragraph.text = body
            if style and paragraph.style.name != style:
                paragraph.style = doc.styles[style]
        anchor = paragraphs[i2] if i2 < len(paragraphs) else None
        for line in news[len(olds):]:
            body, style = _parse_line(line, doc)
            if anchor is not None:
                anchor.insert_paragraph_before(body, style)
            else:
                doc.add_paragraph(body, style)
        for paragraph in olds[len(news):]:
            paragraph._element.getparent().remove(paragraph._element)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def page_html(new_text):
    """Vista de hoja: cómo se verá el documento mientras se edita."""
    out, bullets = [], []

    def flush():
        if bullets:
            out.append("<ul>" + "".join(f"<li>{escape(b)}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    for line in new_text.split("\n"):
        for prefix, tag in (("### ", "h3"), ("## ", "h2"), ("# ", "h1")):
            if line.startswith(prefix):
                flush()
                out.append(f"<{tag}>{escape(line[len(prefix):])}</{tag}>")
                break
        else:
            if line.startswith("- "):
                bullets.append(line[2:])
            elif line.strip():
                flush()
                out.append(f"<p>{escape(line)}</p>")
            else:
                flush()
    flush()
    return f'<div class="doc-page">{"".join(out) or "<p><i>Documento vacío</i></p>"}</div>'


# --- Excel -----------------------------------------------------------------------------------------------------------

def _col_letter(index):
    letters = ""
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def xlsx_sheet(content, sheet=None, max_rows=200, max_cols=10):
    """(nombres de hojas, hoja elegida, filas para la tabla visual, columnas)."""
    from openpyxl import load_workbook
    wb = load_workbook(BytesIO(content))
    name = sheet if sheet in wb.sheetnames else wb.sheetnames[0]
    ws = wb[name]
    cols = min(ws.max_column or 1, max_cols)
    rows = []
    for r in range(1, min(ws.max_row or 1, max_rows) + 1):
        values = {f"c{c}": ws.cell(row=r, column=c).value for c in range(1, cols + 1)}
        if any(v not in (None, "") for v in values.values()):
            rows.append({"id": str(r), "fila": r, **{k: ("" if v is None else v) for k, v in values.items()}})
    columns = [{"key": "fila", "label": "#", "kind": "muted", "w": 0.45}] + [
        {"key": f"c{c}", "label": _col_letter(c), "w": 1.4, "edit": "text", "max_chars": 500} for c in range(1, cols + 1)]
    return wb.sheetnames, name, rows, columns


def _coerce(value):
    value = text(value)
    if value.startswith("="):
        return value
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if re.fullmatch(r"-?\d+[.,]\d+", value):
        return float(value.replace(",", "."))
    return value or None


def xlsx_apply(content, sheet, changes):
    from openpyxl import load_workbook
    wb = load_workbook(BytesIO(content))
    ws = wb[sheet]
    for row_id, cols in changes.items():
        for key, value in cols.items():
            ws.cell(row=int(row_id), column=int(key[1:])).value = _coerce(value)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
