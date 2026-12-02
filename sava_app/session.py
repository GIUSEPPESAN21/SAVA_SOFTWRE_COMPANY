"""Caché de lectura POR SESIÓN (``st.session_state``), nunca compartida entre usuarios.

No se usa ``st.cache_data``/``st.cache_resource`` para datos del workbook porque son globales al
proceso y mezclarían usuarios. El caché guarda la identidad con la que se cargó: si cambia el
correo autenticado, se descarta. Tras cada escritura propia se guarda lo recién escrito (sin volver a
descargarlo); los cambios de otras
personas aparecen al expirar el TTL o al pulsar «Actualizar datos».
"""
import time

from sava_app.schema import validate_workbook

CACHE_KEY = "_sava_workbook_cache"
CACHE_TTL_SECONDS = 30


def get_workbook(state, store, identity, force=False, clock=time.monotonic):
    entry = state.get(CACHE_KEY)
    if (
        not force and entry is not None
        and entry["identity"] == identity
        and clock() - entry["loaded_at"] < CACHE_TTL_SECONDS
    ):
        return entry["workbook"]
    workbook = store.load()
    validate_workbook(workbook)
    state[CACHE_KEY] = {"identity": identity, "workbook": workbook, "loaded_at": clock()}
    return workbook


def remember(state, identity, workbook, clock=time.monotonic):
    """Tras un guardado propio: el workbook recién escrito pasa a ser la caché (ahorra una descarga)."""
    state[CACHE_KEY] = {"identity": identity, "workbook": workbook, "loaded_at": clock()}


def invalidate(state):
    state.pop(CACHE_KEY, None)
