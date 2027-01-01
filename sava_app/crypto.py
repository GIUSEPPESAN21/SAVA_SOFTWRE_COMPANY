"""Cifrado a nivel de campo para datos confidenciales del personal (cédula, dirección, celular,
medio de pago…). Se guarda un único JSON cifrado por persona en ``10_Personal_Confidencial``.

* Cifrado autenticado Fernet (AES-128-CBC + HMAC-SHA256). Quien tenga acceso al repositorio sin la
  clave ve solo texto cifrado.
* La clave vive únicamente en Secrets (``security.data_key``). Si se pierde, los datos NO se pueden
  recuperar: guarda una copia fuera de la nube. Admite rotación con ``previous_data_keys``.
* Límite honesto: el servidor de la app descifra en memoria para mostrar los datos a quien está
  autorizado; esto protege contra fugas del repositorio/Excel, no contra un servidor comprometido.
"""
import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

CRYPTO_VERSION = "fernet-v1"
PERSONAL_FIELDS = (
    ("cedula", "Cédula (C.C.)"),
    ("lugar_expedicion", "Lugar de expedición"),
    ("direccion", "Dirección"),
    ("ciudad", "Ciudad"),
    ("celular", "Celular"),
    ("correo_personal", "Correo personal"),
    ("medio_pago", "Medio de pago (Nequi, Daviplata o banco)"),
    ("numero_pago", "Número de cuenta o celular de pago"),
    ("arl", "Afiliación a ARL (entidad y fecha)"),
    ("contacto_emergencia", "Contacto de emergencia"),
)
_FIELD_KEYS = tuple(key for key, _ in PERSONAL_FIELDS)


class CryptoError(RuntimeError):
    """Cifrado desactivado, clave incorrecta o dato corrupto (sin revelar contenido)."""


class UnreadableError(CryptoError):
    """La ficha existe pero no abre con las claves configuradas (se guardó con otra clave o está dañada)."""


def generate_key():
    return Fernet.generate_key().decode("ascii")


def valid_key(key):
    try:
        Fernet(key.encode("ascii"))
        return True
    except Exception:
        return False


def _fernet(key, previous=()):
    if not key:
        raise CryptoError("Los datos confidenciales están desactivados: falta security.data_key en Secrets.")
    try:
        return MultiFernet([Fernet(k.encode("ascii")) for k in (key, *previous)])
    except Exception:
        raise CryptoError("La clave de cifrado configurada no es válida.") from None


def encrypt_fields(key, fields):
    """Cifra solo los campos conocidos (descarta cualquier otra clave) y devuelve el token."""
    clean = {k: str(fields.get(k, "")).strip()[:300] for k in _FIELD_KEYS if str(fields.get(k, "")).strip()}
    payload = json.dumps(clean, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return _fernet(key).encrypt(payload).decode("ascii")


def decrypt_fields(key, token, previous=()):
    try:
        raw = _fernet(key, previous).decrypt(str(token).encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
    except CryptoError:
        raise
    except (InvalidToken, ValueError, UnicodeError):
        raise UnreadableError("No se pudo descifrar: clave incorrecta o dato corrupto.") from None
    return {k: str(data.get(k, "")) for k in _FIELD_KEYS}


def rotate(key, previous, token):
    """Re-cifra un token con la clave vigente (tras rotar la clave)."""
    return _fernet(key, previous).rotate(str(token).encode("ascii")).decode("ascii")
