"""Orquestación del arranque (sin Streamlit): verificar repo, cargar, autenticar y autorizar.

Devuelve un ``Outcome`` con un estado explícito; la app muestra pantallas claras y nunca un
traceback. Separado de ``app.py`` para poder probarlo offline.
"""
import time
from dataclasses import dataclass

from sava_app.auth import resolve_user
from sava_app.data import DataError, bootstrap_admin
from sava_app.github_store import StoreError
from sava_app.session import get_workbook

VERIFY_KEY = "_sava_repo_verified"
VERIFY_TTL_SECONDS = 300


@dataclass
class Outcome:
    status: str  # ready | bootstrap | denied | missing_workbook | schema_error | error
    message: str = ""
    workbook: object = None
    user: dict = None


def open_session(store, config, email, state, force=False, clock=time.monotonic):
    try:
        verified = state.get(VERIFY_KEY)
        if force or verified is None or clock() - verified > VERIFY_TTL_SECONDS:
            store.verify_private_repository()
            state[VERIFY_KEY] = clock()
        workbook = get_workbook(state, store, email, force=force, clock=clock)
    except StoreError as exc:
        state.pop(VERIFY_KEY, None)
        if exc.not_found and "workbook" in str(exc):
            return Outcome(
                "missing_workbook",
                f"No existe `{config.workbook_path}` en la rama `{config.branch}` del repositorio privado. "
                "Verifica la ruta/rama en Secrets; la app NO crea un segundo workbook.",
            )
        if exc.schema:
            return Outcome("schema_error", f"El workbook no coincide con el contrato de datos de esta versión: {exc}")
        return Outcome("error", f"No se pudo abrir la base privada: {exc}")
    except ValueError as exc:
        return Outcome("schema_error", f"El workbook no coincide con el contrato de datos de esta versión: {exc}")

    try:
        user, needs_registration = resolve_user(workbook["1_Usuarios"], email, config.admin_email)
    except ValueError as exc:
        return Outcome("error", f"Configuración de acceso inválida: {exc}")
    if needs_registration:
        return Outcome("bootstrap", workbook=workbook)
    if user is None:
        return Outcome("denied", "Tu cuenta no está registrada y habilitada. Pide a una persona líder que te agregue.")
    return Outcome("ready", workbook=workbook, user=user)


def register_admin(store, config, email, display_name):
    """Alta del primer Líder. Re-valida el correo contra Secrets en el servidor."""
    try:
        bootstrap_admin(store, config.admin_email, email, display_name)
    except (StoreError, DataError) as exc:
        return False, str(exc)
    return True, ""
