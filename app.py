import streamlit as st

from sava_app.auth import resolve_user
from sava_app.branding import BRAND_NAME, ICON_PATH, load_logo
from sava_app.data import append_row, new_id
from sava_app.github_store import GitHubWorkbookStore, StoreError
from sava_app.schema import create_empty_workbook, validate_workbook
from sava_app.views import render_app


st.set_page_config(
    page_title=f"{BRAND_NAME} · Espacio de trabajo",
    page_icon=str(ICON_PATH),
    layout="wide",
    initial_sidebar_state="expanded",
)


def _secret(section, key, default=""):
    try:
        return st.secrets.get(section, {}).get(key, default)
    except Exception:
        return default


def _show_login():
    st.image(load_logo(), width=250)
    st.title(BRAND_NAME)
    st.caption("Espacio interno de trabajo")
    st.write("Inicia sesión con la cuenta corporativa autorizada para acceder.")
    if not getattr(st.user, "is_logged_in", False):
        if st.button("Iniciar sesión", type="primary"):
            try:
                st.login()
            except Exception as exc:
                st.error(f"El inicio de sesión no está configurado: {exc}")
        st.info("El administrador debe configurar OIDC en Streamlit Cloud antes de habilitar el acceso.")
        return False
    return True


if not _show_login():
    st.stop()

email = (getattr(st.user, "email", "") or "").strip().lower()
if not email:
    st.error("La identidad autenticada no incluye un correo electrónico verificable.")
    st.stop()
if getattr(st.user, "email_verified", False) is not True:
    st.error("OIDC debe confirmar el correo verificado antes de conceder acceso.")
    st.stop()

token = _secret("github", "database_token")
admin_email = (_secret("app", "admin_email") or "").strip().lower()
repository = _secret("github", "database_repository", "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE")
workbook_path = _secret("github", "workbook_path", "data/sava_company.xlsx")

if not token:
    st.error("Falta `github.database_token` en Streamlit Secrets; no se puede conectar al almacenamiento privado.")
    st.stop()
if not admin_email:
    st.error("Falta `app.admin_email` en Streamlit Secrets para proteger la inicialización y recuperación de acceso.")
    st.stop()
if repository != "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE":
    st.error("Por protección de datos, la app solo puede conectarse al repositorio privado configurado para SAVA.")
    st.stop()

store = GitHubWorkbookStore(token, repository, workbook_path)
try:
    store.verify_private_repository()
    workbook = store.load()
    validate_workbook(workbook)
except StoreError as exc:
    if exc.not_found and email == admin_email:
        st.title("Preparación inicial del espacio SAVA")
        st.warning("El workbook aún no existe. Solo se crearán las ocho hojas y sus encabezados, sin registros personales.")
        if st.button("Crear estructura vacía", type="primary"):
            try:
                store.create(create_empty_workbook())
                st.success("Estructura creada en el repositorio privado. Recarga la página para continuar.")
            except StoreError as create_error:
                st.error(f"No se pudo crear el workbook: {create_error}")
        st.stop()
    st.error(f"No se pudo abrir la base privada: {exc}")
    st.stop()
except ValueError as exc:
    st.error(f"El esquema del workbook no coincide con esta versión de la aplicación: {exc}")
    st.stop()

try:
    user, needs_registration = resolve_user(workbook["1_Usuarios"], email, admin_email)
except ValueError as exc:
    st.error(f"Configuración de acceso inválida: {exc}")
    st.stop()
if user is None and not needs_registration:
    st.error("Tu cuenta OIDC no está registrada y habilitada. Pide a una persona líder que te agregue.")
    st.stop()
if needs_registration:
    if not st.session_state.get("bootstrap_admin_confirmed"):
        st.title("Registro del administrador")
        st.info("El correo coincide con el administrador configurado. Registra esta identidad en el workbook privado.")
        if st.button("Registrar mi cuenta como líder", type="primary"):
            st.session_state["bootstrap_admin_confirmed"] = True
            st.rerun()
        st.stop()

    def add_admin(frame):
        return append_row(frame, {
            "usuario_id": new_id("USR"),
            "nombre": getattr(st.user, "name", "") or email.split("@")[0],
            "email": email,
            "rol": "lider",
            "activo": True,
            "metas_json": "[]",
        })

    try:
        store.update_sheet("1_Usuarios", add_admin)
        st.session_state.pop("bootstrap_admin_confirmed", None)
        st.rerun()
    except StoreError as exc:
        st.error(f"No se pudo registrar la cuenta de líder: {exc}")
        st.stop()

try:
    render_app(st, store, workbook, user)
except StoreError as exc:
    st.error(f"No se pudo guardar el cambio: {exc}")
