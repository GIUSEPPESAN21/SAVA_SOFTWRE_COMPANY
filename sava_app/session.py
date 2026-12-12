"""Caché de lectura POR SESIÓN (``st.session_state``), nunca compartida entre usuarios.

No se usa ``st.cache_data``/``st.cache_resource`` para datos del workbook porque son globales al
proceso y mezclarían usuarios. El caché guarda la identidad con la que se cargó: si cambia el
correo autenticado, se descarta. Tras cada escritura propia se guarda lo recién escrito (sin volver a
descargarlo); los cambios de otras
personas aparecen al expirar el TTL o al pulsar «Actualizar datos». Al expirar el TTL se pregunta a GitHub con el ETag
si el libro cambió: si no cambió (lo normal), no se descarga ni se vuelve a leer.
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
    previous = entry["workbook"] if entry is not None and entry["identity"] == identity and not force else None
    if previous is not None and hasattr(store, "load_if_changed"):
        workbook = store.load_if_changed(previous)  # 304 de GitHub: el mismo objeto, sin descargar ni leer el Excel
    else:
        workbook = store.load()
    if workbook is not previous:
        validate_workbook(workbook)
    state[CACHE_KEY] = {"identity": identity, "workbook": workbook, "loaded_at": clock()}
    return workbook


def remember(state, identity, workbook, clock=time.monotonic):
    """Tras un guardado propio: el workbook recién escrito pasa a ser la caché (ahorra una descarga)."""
    state[CACHE_KEY] = {"identity": identity, "workbook": workbook, "loaded_at": clock()}


def invalidate(state):
    state.pop(CACHE_KEY, None)
