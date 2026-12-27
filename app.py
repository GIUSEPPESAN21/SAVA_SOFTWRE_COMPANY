import streamlit as st

from sava_app import flow, session
from sava_app.auth import AccessError, is_leader, scope_workbook
from sava_app import theme
from sava_app.branding import BRAND_NAME, ICON_PATH, load_logo
from sava_app.config import SETUP_EXAMPLE, load_config
from sava_app.data import DataError
from sava_app.github_store import GitHubWorkbookStore, StoreError
from sava_app.schema import workbook_warnings
from sava_app.insights import compute_live
from sava_app.ui import Context
from sava_app.views import render_app

st.set_page_config(
    page_title=f"{BRAND_NAME} · Espacio de trabajo",
    page_icon=str(ICON_PATH),
    layout="wide",
    initial_sidebar_state="expanded",
)


def _header(subtitle):
    theme.inject()
    st.image(load_logo(), width=230)
    st.title(BRAND_NAME)
    st.caption(subtitle)


def _show_setup(problems):
    _header("Espacio interno de trabajo")
    st.warning("Configuración pendiente: faltan o son inválidos los siguientes Secrets (solo se muestran los nombres).")
    for problem in problems:
        st.markdown(f"- `{problem}`")
    st.write("Configúralos en **Settings → Secrets** de Streamlit Cloud (o en `.streamlit/secrets.toml` local, "
             "que no se versiona). El token de GitHub debe ser fine-grained, limitado al repositorio privado de datos, "
             "con `Contents: Read and write` y `Metadata: Read-only`.")
    with st.expander("Plantilla de Secrets (reemplaza los marcadores)"):
        st.code(SETUP_EXAMPLE, language="toml")


def _require_login():
    """Portada de acceso: tarjeta de marca a la izquierda y panel de ingreso a la derecha, a la misma altura.

    El inicio de sesión con Google (OIDC) es el mismo de siempre; solo cambia la presentación.
    """
    theme.inject()
    with st.container(key="login-page"):
        left, right = st.columns([1.15, 1], gap="large", vertical_alignment="center")
        with left:
            theme.login_hero()
        with right, st.container(key="login-panel"):
            st.markdown(theme.login_panel_html(BRAND_NAME), unsafe_allow_html=True)
            if st.button("Iniciar sesión", type="primary", icon=":material/login:", use_container_width=True):
                try:
                    st.login()
                except ModuleNotFoundError:
                    st.error("Falta la dependencia Authlib en el despliegue (requirements.txt); reinicia la app tras actualizarla.")
                except Exception as exc:  # nunca se muestra el mensaje: podría contener valores de Secrets
                    st.error(f"El inicio de sesión OIDC no está configurado correctamente ({type(exc).__name__}); "
                             "revisa la sección [auth] de Secrets y las URIs de redirección en Google Cloud.")
            st.markdown('<p class="sv-login-help">¿Sin acceso? Pide a la dirección que te agregue con tu correo de Google.</p>',
                        unsafe_allow_html=True)
    theme.footer()


config, problems = load_config(st.secrets)
if problems:
    _show_setup(problems)
    st.stop()

if not getattr(st.user, "is_logged_in", False):
    _require_login()
    st.stop()

email = (getattr(st.user, "email", "") or "").strip().lower()
if not email:
    st.error("La identidad autenticada no incluye un correo electrónico verificable.")
    st.stop()
if getattr(st.user, "email_verified", False) is not True:
    st.error("OIDC debe confirmar el correo verificado antes de conceder acceso.")
    st.stop()

try:
    store = GitHubWorkbookStore(config.token, config.repository, config.workbook_path, config.branch)
except ValueError as exc:
    st.error(f"Configuración de almacenamiento inválida: {exc}")
    st.stop()

outcome = flow.open_session(store, config, email, st.session_state)
if outcome.status in ("error", "schema_error", "missing_workbook"):
    _header("Espacio interno de trabajo")
    st.error(outcome.message)
    if st.button("Reintentar"):
        session.invalidate(st.session_state)
        st.rerun()
    st.stop()
if outcome.status == "denied":
    _header("Acceso no autorizado")
    st.error(outcome.message)
    st.stop()
if outcome.status == "bootstrap":
    _header("Registro del administrador")
    st.info("Tu correo coincide con el administrador configurado en Secrets. Registra esta identidad como Líder.")
    if st.button("Registrar mi cuenta como líder", type="primary"):
        done, error = flow.register_admin(store, config, email, getattr(st.user, "name", ""))
        if done:
            session.invalidate(st.session_state)
            st.rerun()
        st.error(f"No se pudo registrar la cuenta de líder: {error}")
    st.stop()


def _refresh():
    session.invalidate(st.session_state)
    st.session_state.pop(flow.VERIFY_KEY, None)


store.hint = outcome.workbook  # escritura optimista sobre la versión ya cargada (un solo viaje a GitHub)


def _after_write():
    if store.saved is not None:
        session.remember(st.session_state, email, store.saved)
    else:
        session.invalidate(st.session_state)


context = Context(
    store=store, user=outcome.user, data=scope_workbook(outcome.workbook, outcome.user),
    config=config, invalidate=_after_write,
    warnings=workbook_warnings(outcome.workbook) if is_leader(outcome.user) else [],
    live=compute_live(outcome.workbook, outcome.user),
)
try:
    render_app(context, _refresh)
except (StoreError, AccessError, DataError) as exc:
    st.error(f"No se pudo completar la operación: {exc}")
