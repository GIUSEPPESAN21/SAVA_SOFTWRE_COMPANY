"""Shell de la aplicación: navegación por rol, documentos y datos propios.

Las secciones grandes viven en ``views_home`` (inicio y buscador), ``views_sales`` (ventas), ``views_calendar`` (calendario) y
``views_master`` (perfil maestro: auditoría, equipo, liquidación, administración).
"""
import re
from html import escape
from math import ceil

import streamlit as st

from sava_app import auth, editors, integrations, motivation, personal, tables, theme
from sava_app.crypto import PERSONAL_FIELDS, CryptoError, UnreadableError
from sava_app.data import append_unique, cot_now, write_audit, write_change
from sava_app.github_store import StoreError
from sava_app.google_workspace import GoogleWorkspace
from sava_app.schema import (
    DOC_TEMPLATE,
    INSTITUTIONAL_DOC_TYPES, text,
)
from sava_app.ui import (
    Context, attempt, authorize_fresh, cop, form_key, kpi_row, pending_id, view_switch, sale_label, today,
)
from sava_app.views_calendar import calendar_view
from sava_app.views_home import command_center, my_day, render_search
from sava_app.views_master import (
    UNREADABLE_NOTE, admin_view, audit_view, payroll_view, replace_unreadable_ok, team_view,
)
from sava_app.views_sales import sales_view

__all__ = ["Context", "render_app"]

SECTIONS_EMPLOYEE = ["Mi día", "Ventas y clientes", "Calendario", "Documentos", "Mi cuenta"]
SECTIONS_LEADER = ["Centro de mando", "Ventas y clientes", "Calendario", "Documentos", "Liquidación", "Equipo", "Administración"]
# nombre corto en el menú y en el encabezado (la clave interna no cambia)
SHORT = {"Centro de mando": "Inicio", "Mi día": "Inicio", "Ventas y clientes": "Ventas",
         "Liquidación": "Finanzas", "Administración": "Ajustes"}
DOCUMENT_TYPES = ("Contrato", "Propuesta", "Cotización", "Autorización de datos", "Otro")
INSTITUTIONAL_LABEL = "— Sin venta (documento de la empresa) —"
UPLOAD_EXTENSIONS = ("docx", "xlsx")
EDITABLE_EXTENSIONS = (".txt", ".md")
# sección -> (icono del menú, emoji del encabezado, etiqueta superior, subtítulo)
NAV = {
    "Centro de mando": ("space_dashboard", "🧭", "Dirección", "Todo el negocio de un vistazo"),
    "Mi día": ("today", "☀️", "Mi espacio", "Lo que importa hoy"),
    "Calendario": ("calendar_month", "📅", "Trabajo", "Todo lo de Ventas, por mes, semana o día"),
    "Ventas y clientes": ("storefront", "🤝", "Comercial", "Clientes, WhatsApp y dinero"),
    "Documentos": ("folder_open", "📁", "Archivos", "Word y Excel con editor dentro de la app"),
    "Liquidación": ("payments", "💰", "Finanzas", "Honorarios, comisiones y reparto"),
    "Mi liquidación": ("payments", "💰", "Finanzas", "Tu pago del mes, claro y detallado"),
    "Equipo": ("groups", "👥", "Personas", "Personas, accesos y datos"),
    "Auditoría": ("fact_check", "🛡️", "Seguridad", "Quién hizo qué, con cadena de verificación"),
    "Administración": ("tune", "⚙️", "Sistema", "Precios, metas y respaldo"),
    "Mis datos": ("badge", "🔐", "Mi perfil", "Tus datos confidenciales, cifrados"),
    "Mi cuenta": ("account_circle", "👤", "Personal", "Tu pago del mes y tus datos confidenciales"),
}


def _nav_label(section):
    return f":material/{NAV[section][0]}:  {SHORT.get(section, section)}"


def render_app(ctx, refresh):
    theme.inject()
    user = ctx.user
    sections = SECTIONS_LEADER if auth.is_leader(user) else SECTIONS_EMPLOYEE
    with st.sidebar:
        theme.sidebar_brand(user["nombre"], "Perfil maestro · Líder" if auth.is_leader(user) else f"Equipo · {user.get('area') or 'Colaborador'}")
        query = st.text_input("Buscar", placeholder="Buscar en todo…", label_visibility="collapsed")
        with st.container(key="nav-leader" if auth.is_leader(user) else "nav-employee"):
            section = st.radio("Navegación", sections, label_visibility="collapsed", format_func=_nav_label)
        st.markdown("<div style='height:.8rem'></div>", unsafe_allow_html=True)
        with st.container(key="sidefoot"):
            foot = st.columns(2, gap="small")
            if foot[0].button(":material/refresh: Actualizar", key="nav_refresh", use_container_width=True, help="Vuelve a leer los datos del repositorio"):
                refresh()
                st.rerun()
            if foot[1].button(":material/logout: Salir", key="nav_logout", use_container_width=True):
                if getattr(st.user, "is_logged_in", False):
                    st.logout()
                st.session_state.clear()  # sesión abierta con la clave maestra: no hay cuenta de Google que cerrar
                st.rerun()
    theme.daily_message(motivation.message_for(today()))
    icon, _emoji, kicker, subtitle = NAV[section]
    if section not in ("Centro de mando", "Mi día"):
        with st.container(key="pagehead"):
            head = st.columns([3, 3, 3], vertical_alignment="center")
            head[0].markdown(theme.page_side_html(icon, kicker), unsafe_allow_html=True)
            head[1].markdown(theme.page_title_html(icon, kicker, SHORT.get(section, section), subtitle), unsafe_allow_html=True)
            ctx.actions = head[2].container(key="pageactions")
    if query.strip():
        render_search(ctx, query)
    {
        "Centro de mando": command_center, "Mi día": my_day, "Calendario": calendar_view,
        "Ventas y clientes": sales_view, "Documentos": documents_view,
        "Liquidación": payroll_view, "Mi liquidación": my_payroll_view, "Equipo": team_view,
        "Auditoría": audit_view, "Administración": admin_view, "Mis datos": my_data_view, "Mi cuenta": my_account_view,
    }[section](ctx)
    theme.footer()


# --- Documentos ----------------------------------------------------------------------

def documents_view(ctx):
    """Documentos en tarjetas (solo Word y Excel) con editor dentro de la app; Google Workspace queda como opción."""
    docs = ctx.data["4_Documentos_Venta"]
    if len(docs):
        docs = docs[docs["nombre_archivo"].map(lambda v: text(v).lower().endswith((".docx", ".xlsx")))]
        docs = docs[[_visible(r, ctx.user) for _, r in docs.iterrows()]]
    opened = st.session_state.get("doc_open")
    if opened and len(docs) and opened in set(docs["doc_id"].map(text)):
        _doc_editor(ctx, docs[docs["doc_id"].map(text) == opened].iloc[0])
        return
    _doc_gallery(ctx, docs)
    if auth.is_leader(ctx.user):
        with st.expander("Subir un documento Word o Excel", icon=":material/upload_file:"):
            _upload_form(ctx)
    else:
        st.caption("Aquí tienes las plantillas de cotización y venta. Descárgalas y complétalas; "
                   "solo la dirección gestiona y cambia documentos.")
    if integrations.google_ready(ctx):
        with st.expander("Google Workspace", icon=":material/cloud:"):
            _google_section(ctx)


def _visible(document, user):
    try:
        auth.check_document_access(document, user)
        return True
    except auth.AccessError:
        return False


def _doc_title(name):
    stem = re.sub(r"\.(docx|xlsx)$", "", text(name), flags=re.I)
    return re.sub(r"^SAVA( SOFTWARE)? - ", "", stem)


def _doc_gallery(ctx, docs):
    if docs.empty:
        theme.empty_state("Aún no hay documentos", "Sube un Word o Excel, o genera una propuesta desde Ventas.", "folder_open")
        return
    groups = {"Plantillas de venta": [], "Ventas y propuestas": [], "Cobro y facturación": [], "Contratos del equipo": [], "Empresa": []}
    for _, row in docs.sort_values("nombre_archivo").iterrows():
        name = text(row["nombre_archivo"])
        key = ("Plantillas de venta" if text(row["tipo_documento"]) == DOC_TEMPLATE else "Ventas y propuestas" if text(row["venta_id"])
               else "Cobro y facturación" if any(w in name.lower() for w in ("cobro", "factura"))
               else "Contratos del equipo" if "contrato" in name.lower() and "plantilla" not in name.lower() else "Empresa")
        groups[key].append(row)
    for title, rows in groups.items():
        if not rows:
            continue
        theme.section(title, f"{len(rows)} {'documento' if len(rows) == 1 else 'documentos'}")
        grid = st.columns(3)
        for n, row in enumerate(rows):
            excel = text(row["nombre_archivo"]).lower().endswith(".xlsx")
            meta = f"{'Excel' if excel else 'Word'} · {text(row['tamano_kb']) or '—'} KB · {tables.date_text(text(row['fecha_subida'])[:10])}"
            with grid[n % 3].container(border=True):
                st.markdown(f'<div class="doc-card"><div class="ic {"x" if excel else "w"}"><span class="msi">{"table_chart" if excel else "description"}</span></div>'
                            f'<div><div class="t">{escape(_doc_title(row["nombre_archivo"]))}</div><div class="m">{escape(meta)}</div></div></div>',
                            unsafe_allow_html=True)
                if st.button("Abrir", key=f"open-{text(row['doc_id'])}", icon=":material/open_in_new:", use_container_width=True):
                    st.session_state["doc_open"] = text(row["doc_id"])
                    st.rerun()


def _doc_editor(ctx, document):
    doc_id, path, filename = text(document["doc_id"]), text(document["ruta_repo_privado"]), text(document["nombre_archivo"])
    content = st.session_state.get(f"_doc_{doc_id}")
    if content is None:
        try:
            content = st.session_state[f"_doc_{doc_id}"] = ctx.store.get_document(path)
        except StoreError as exc:
            st.error(str(exc))
            content = None
    head = st.columns([6, 1.6, 1.3], vertical_alignment="center")
    head[0].markdown(f"#### {escape(_doc_title(filename))}")
    if content is not None:
        head[1].download_button("Descargar", content, file_name=filename, icon=":material/download:", use_container_width=True, key=f"dl-{doc_id}",
                                mime=editors.EXCEL_MIME if filename.lower().endswith(".xlsx") else editors.WORD_MIME)
    if head[2].button("Cerrar", icon=":material/close:", use_container_width=True, key=f"close-{doc_id}"):
        st.session_state.pop("doc_open", None)
        st.rerun()
    if content is None:
        return
    writable = editors.can_write(document, ctx.user)
    if filename.lower().endswith(".xlsx"):
        _excel_editor(ctx, document, content, writable)
        return
    try:
        lines = editors.docx_lines(content)
    except Exception as exc:
        st.error(f"No se pudo leer el documento Word ({type(exc).__name__}).")
        return
    left, right = st.columns(2)
    with left, st.container(key=f"docedit-{doc_id}"):
        new_text = st.text_area("Contenido", value="\n".join(lines), height=560, key=f"docx-{doc_id}", label_visibility="collapsed", disabled=not writable)
        st.caption("Cada línea es un párrafo · «# » título · «## » subtítulo · «- » viñeta. Tablas, imágenes y estilos del original se conservan.")
        if writable and st.button("Guardar nueva versión", type="primary", icon=":material/save:", key=f"save-{doc_id}"):
            new_content = editors.docx_apply(content, new_text)
            if editors.update_document(ctx, document, new_content):
                st.session_state[f"_doc_{doc_id}"] = new_content
                st.session_state.pop(f"docx-{doc_id}", None)
                st.rerun()
    right.markdown(editors.page_html(new_text), unsafe_allow_html=True)


def _excel_editor(ctx, document, content, writable):
    doc_id = text(document["doc_id"])
    try:
        sheets, sheet, rows, columns = editors.xlsx_sheet(content, st.session_state.get(f"xl-sheet-{doc_id}"))
    except Exception as exc:
        st.error(f"No se pudo leer el Excel ({type(exc).__name__}).")
        return
    if len(sheets) > 1:
        st.segmented_control("Hoja", sheets, default=sheet, key=f"xl-sheet-{doc_id}", label_visibility="collapsed")
    changes = tables.sheet_grid(rows, columns, f"xl_{doc_id}_{sheet}", can_edit=lambda row: writable, page_size=30,
                                  empty=("Hoja vacía", ""), icon="table_chart")
    st.caption("Cambia una celda y se guarda como nueva versión del Excel (las fórmulas se escriben empezando con «=»).")
    if changes and writable:
        new_content = editors.xlsx_apply(content, sheet, changes)
        if editors.update_document(ctx, document, new_content):
            st.session_state[f"_doc_{doc_id}"] = new_content
            st.rerun()


def _upload_form(ctx):
    data, user = ctx.data, ctx.user
    sales = data["2_Clientes_Ventas"]
    options = ([""] if auth.is_leader(user) else []) + [text(value) for value in sales["venta_id"]]
    if not options:
        st.caption("Registra una venta para adjuntarle documentos.")
        return
    with st.form(form_key("doc")):
        cols = st.columns(2)
        sale_id = cols[0].selectbox("Venta", options, format_func=lambda v: sale_label(sales, v) if v else INSTITUTIONAL_LABEL)
        types = (DOCUMENT_TYPES + INSTITUTIONAL_DOC_TYPES) if auth.is_leader(user) else DOCUMENT_TYPES
        doc_type = cols[1].selectbox("Tipo", types, help="«Institucional (equipo)» lo ve todo el equipo; «Institucional (dirección)» solo la dirección.")
        upload = st.file_uploader("Archivo Word o Excel", type=list(UPLOAD_EXTENSIONS))
        notes = st.text_input("Notas (opcional)")
        if st.form_submit_button("Subir", type="primary", icon=":material/upload:"):
            if upload is None:
                st.error("Selecciona un archivo.")
            elif not sale_id and doc_type not in INSTITUTIONAL_DOC_TYPES:
                st.error("Un documento sin venta debe ser de tipo institucional.")
            else:
                _store_new_document(ctx, sale_id, doc_type, upload.name, upload.getvalue(), notes)


def _store_new_document(ctx, sale_id, doc_type, original_name, content, notes):
    user = ctx.user
    doc_id = pending_id("doc", "DOC")
    path = f"documentos/{sale_id or 'institucional'}/{doc_id}__{editors.safe_filename(original_name)}"
    row = {"doc_id": doc_id, "venta_id": sale_id, "tipo_documento": doc_type, "nombre_archivo": original_name[:150],
           "ruta_repo_privado": path, "tamano_kb": max(1, ceil(len(content) / 1024)), "subido_por_id": user["id"],
           "fecha_subida": cot_now(), "notas": notes.strip()[:500]}
    # Orden deliberado: primero el archivo, luego sus metadatos (reintento idempotente por doc_id), con
    # autorización contra el workbook FRESCO antes de tocar el repositorio.
    try:
        authorize_fresh(ctx, lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id))
        ctx.store.put_document(path, content)
    except (StoreError, auth.AccessError) as exc:
        st.error(f"No se pudo subir el archivo: {exc}")
        return
    if attempt(ctx, lambda: write_change(
        ctx.store, user, "4_Documentos_Venta", lambda frame: append_unique(frame, "doc_id", row), "subir documento", doc_id,
        f"Tipo: {doc_type}; {row['tamano_kb']} KB", check=lambda sheets, fresh: auth.check_attach_document(sheets, fresh, sale_id),
    ), clear="doc", ok="Documento guardado en el repositorio privado"):
        st.rerun()
    else:
        st.warning("El archivo se subió pero sus metadatos no se guardaron; reintenta con el mismo archivo.")


def _google_section(ctx):
    data, user = ctx.data, ctx.user
    workspace, sales = data["5_Workspace_Google"], data["2_Clientes_Ventas"]
    if not ctx.config.google:
        st.info(ctx.config.google_issue or "Google Workspace está desactivado: configura la sección [google] en Secrets "
                "(OAuth, APIs activadas y permisos). Mientras tanto no se edita nada en Google.")
    if auth.is_leader(user):
        with st.form("link-google"):
            kind = st.selectbox("Tipo", ["docs", "sheets"])
            title = st.text_input("Título")
            url = st.text_input("Enlace de edición")
            sale_id = st.selectbox("Venta (opcional)", [""] + [text(v) for v in sales["venta_id"]], format_func=lambda v: sale_label(sales, v))
            if st.form_submit_button("Vincular archivo"):
                try:
                    file_id = GoogleWorkspace.document_id(url) if kind == "docs" else GoogleWorkspace.spreadsheet_id(url)
                except StoreError as exc:
                    st.error(str(exc))
                else:
                    ws_id, stamp = pending_id("ws", "GWS"), cot_now()
                    row = {"ws_doc_id": ws_id, "tipo": kind, "titulo": (title.strip() or "Sin título")[:200], "google_file_id": file_id,
                           "url_edicion": url.strip(), "venta_id": sale_id, "tarea_id": "", "creado_por_id": user["id"],
                           "fecha_creacion": stamp, "ultima_actualizacion": stamp}
                    if attempt(ctx, lambda: write_change(
                        ctx.store, user, "5_Workspace_Google", lambda f: append_unique(f, "ws_doc_id", row), "vincular Google", ws_id,
                        f"Tipo: {kind}", check=lambda s, fresh: auth.check_leader(fresh)), clear="ws", ok="Archivo vinculado"):
                        st.rerun()
    if workspace.empty:
        st.caption("No hay archivos de Google vinculados visibles para ti.")
        return
    labels = {text(r["ws_doc_id"]): f"{text(r['titulo'])} ({text(r['tipo'])})" for _, r in workspace.iterrows()}
    ws_id = st.selectbox("Archivo vinculado", list(labels), format_func=labels.get)
    link = workspace[workspace["ws_doc_id"].map(text) == ws_id].iloc[0]
    if text(link["url_edicion"]):
        st.link_button("Abrir en Google", text(link["url_edicion"]))
    if ctx.config.google:
        _google_editor(ctx, link)


def _google_editor(ctx, link):
    file_id, kind, ws_id = text(link["google_file_id"]), text(link["tipo"]), text(link["ws_doc_id"])
    if not GoogleWorkspace.valid_file_id(file_id):
        st.error("El identificador de Google del registro no es válido.")
        return
    key = f"_google_{ws_id}"
    try:
        google = GoogleWorkspace.from_config(ctx.config.google)
    except StoreError as exc:
        st.error(str(exc))
        return
    if st.button("Cargar contenido de Google", key=f"gload-{ws_id}"):
        try:
            if kind == "docs":
                _, body = google.read_doc(file_id)
                st.session_state[key] = body
            else:
                st.session_state[key] = "\n".join("\t".join(str(c) for c in row) for row in google.read_sheet(file_id))
        except StoreError as exc:
            st.error(str(exc))
    if key not in st.session_state:
        return
    edited = st.text_area("Contenido (se reemplaza al guardar)" if kind == "docs"
                          else "Celdas A1:Z50 (TSV; se reemplazan como VALORES, no como fórmulas)",
                          value=st.session_state[key], height=240, key=f"gedit-{ws_id}")
    if st.button("Guardar en Google", key=f"gsave-{ws_id}"):
        try:
            if kind == "docs":
                google.replace_doc_text(file_id, edited)
            else:
                google.replace_sheet_values(file_id, "A1:Z50", [line.split("\t") for line in edited.splitlines()])
        except StoreError as exc:
            st.error(str(exc))
            return
        st.session_state[key] = edited
        attempt(ctx, lambda: write_audit(ctx.store, ctx.user, "5_Workspace_Google", "editar Google", ws_id, f"Tipo: {kind}"))
        st.success("Google confirmó la actualización.")
    st.caption("No es coedición en tiempo real: la app lee y reemplaza de forma explícita con una cuenta OAuth compartida.")


# --- Equipo: liquidación propia y datos confidenciales propios -----------------------------------

def my_account_view(ctx):
    """Mi cuenta: el pago del mes y los datos confidenciales en un solo lugar."""
    if view_switch(["Mi pago", "Mis datos"], "acct_view") == "Mi pago":
        my_payroll_view(ctx)
    else:
        my_data_view(ctx)


def my_payroll_view(ctx):
    rows = (ctx.live.get("liquidacion") or {}).get("filas", [])
    st.subheader(f"Periodo {ctx.live.get('periodo', '')}")
    if ctx.live.get("error"):
        st.info("La liquidación del mes aún no está disponible.")
    elif rows:
        row = rows[0]
        kpi_row([("Honorarios", cop(row["honorarios_cop"]), None), ("Comisión", cop(row["comision_cop"]), None),
                 ("Bono de equipo", cop(row["bono_equipo_cop"]), None), ("Horas extra", cop(row["horas_extra_cop"]), None)])
        kpi_row([("Total estimado del mes", cop(row["total_cop"]), None)])
        st.caption("Estimado con los pagos recibidos hasta hoy. Comisión y bono según la cláusula séptima de tu contrato; "
                   "se pagan en el mes en que el cliente paga y en proporción a lo recibido.")
    history = ctx.data["12_Liquidaciones"]
    if not history.empty:
        st.subheader("Meses anteriores")
        tables.liquidation_table(history.sort_values("periodo", ascending=False), ctx.data["1_Usuarios"])


def my_data_view(ctx):
    user, key = ctx.user, ctx.config.data_key
    st.subheader("Mis datos confidenciales")
    st.caption("Los necesita SAVA para tu contrato y tus pagos (Ley 1581 de 2012). Se guardan cifrados; solo tú y las personas líderes pueden verlos.")
    if not key:
        st.warning("El cifrado aún no está configurado (falta security.data_key en Secrets). Pídele a la dirección que lo active.")
        return
    unreadable = False
    try:
        current = personal.read_personal(ctx.data, key, ctx.config.previous_keys, user["id"], user)
    except UnreadableError:
        current, unreadable = {}, True
        st.warning(UNREADABLE_NOTE)
    except (CryptoError, auth.AccessError) as exc:
        st.error(str(exc))
        return
    with st.form("my-confidential"):
        values = {k: st.text_input(label, value=current.get(k, ""), key=f"my-{k}") for k, label in PERSONAL_FIELDS}
        blocked = replace_unreadable_ok(unreadable, values, "my")
        if st.form_submit_button("Guardar (cifrado)"):
            if blocked:
                st.error(blocked)
            elif attempt(ctx, lambda: personal.save_personal(ctx.store, user, key, user["id"], values), ok="Datos guardados"):
                st.rerun()
