import logging
import time

import streamlit as st

from sava_app import flow, maestra, session
from sava_app.auth import AccessError, is_leader, scope_workbook
from sava_app import theme
from sava_app.branding import BRAND_NAME, ICON_PATH, load_logo
from sava_app.config import SETUP_EXAMPLE, load_config
from sava_app.data import DataError, write_audit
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
    """Portada: marca a la izquierda e ingreso a la derecha. El inicio de sesión con Google (OIDC) no cambia."""
    theme.inject()
    with st.container(key="login-page"):
        brand, access = st.columns([1.45, 1], gap=None)
        brand.markdown(theme.login_hero_html(), unsafe_allow_html=True)
        with access:
            st.markdown(theme.login_panel_html(), unsafe_allow_html=True)
            with st.container(key="login-go"):
                clicked = st.button("Iniciar sesión con Google", type="primary", use_container_width=True)
            if clicked:
                try:
                    st.login()
                except ModuleNotFoundError:
                    st.error("Falta la dependencia Authlib en el despliegue (requirements.txt); reinicia la app tras actualizarla.")
                except Exception as exc:  # nunca se muestra el mensaje: podría contener valores de Secrets
                    st.error(f"El inicio de sesión OIDC no está configurado correctamente ({type(exc).__name__}); "
                             "revisa la sección [auth] de Secrets y las URIs de redirección en Google Cloud.")
            st.markdown('<p class="sv-login-help">¿Sin acceso? Pide a la dirección que agregue tu correo de Google.</p>', unsafe_allow_html=True)


MAESTRA_KEY = "_sava_maestra"
MAESTRA_ANOTAR = "_sava_maestra_anotar"  # falta dejar esta entrada en la bitácora


@st.cache_resource(show_spinner=False)
def _freno_maestra():
    return maestra.Freno(10, 900)  # 10 fallos en 15 minutos en todo el servidor; Google sigue funcionando


def _clave_maestra():
    try:
        return maestra.vigente(st.secrets.get("MASTER_PASSWORD"))
    except Exception:
        return ""


def _entro_con_maestra():
    """Sesión abierta con la clave maestra: solo esta pestaña, 30 minutos sin uso, y muere si la clave cambia."""
    marca, uso = st.session_state.get(MAESTRA_KEY, ("", 0.0))
    if not marca:
        return False
    if not maestra.sesion_sirve(marca, _clave_maestra(), uso, time.time()):
        st.session_state.clear()
        return False
    st.session_state[MAESTRA_KEY] = (marca, time.time())
    return True


def _pantalla_maestra():
    """Solo sale con ?maestra=1 y el secreto puesto; la portada normal no la menciona."""
    _header("Espacio interno de trabajo")
    with st.form("maestra"):
        ingresada = st.text_input("Clave", type="password")
        enviado = st.form_submit_button("Entrar", type="primary")
    if enviado:
        freno = _freno_maestra()
        if not freno.abierto():
            st.error("Demasiados intentos. Espera 15 minutos o entra con Google.")
        elif maestra.coincide(ingresada, _clave_maestra()):
            logging.getLogger("sava.acceso").warning("Ingreso con la clave maestra")
            st.session_state[MAESTRA_KEY] = (maestra.marca(_clave_maestra()), time.time())
            st.session_state[MAESTRA_ANOTAR] = True
            st.query_params.clear()
            st.rerun()
        else:
            freno.fallo()
            st.error("Clave incorrecta.")


config, problems = load_config(st.secrets)
if problems:
    _show_setup(problems)
    st.stop()

con_google = bool(getattr(st.user, "is_logged_in", False))
if not con_google and not _entro_con_maestra():
    if "maestra" in st.query_params and _clave_maestra():
        _pantalla_maestra()
    else:
        _require_login()
    st.stop()

email = (getattr(st.user, "email", "") or "").strip().lower() if con_google else config.admin_email
if not email:
    st.error("La identidad autenticada no incluye un correo electrónico verificable.")
    st.stop()
if con_google and getattr(st.user, "email_verified", False) is not True:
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


if st.session_state.pop(MAESTRA_ANOTAR, False):
    try:
        write_audit(store, outcome.user, "acceso", "ingreso de soporte SAVA", outcome.user["id"], "Entró con la clave maestra")
        _after_write()
        if store.saved is not None:
            store.hint = store.saved
    except Exception:  # la bitácora nunca impide entrar
        logging.getLogger("sava.acceso").exception("No se pudo anotar el ingreso de soporte")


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
