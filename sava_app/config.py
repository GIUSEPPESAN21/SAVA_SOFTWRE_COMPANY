"""Lectura y validación de Secrets sin trazas ni filtraciones.

``load_config`` nunca lanza por secrets ausentes o mal formados: devuelve la lista de problemas
(solo nombres de claves, jamás valores) para mostrar una pantalla de configuración clara.
"""
import re
from dataclasses import dataclass, field

from sava_app.github_store import ALLOWED_REPOSITORIES, PRIVATE_REPOSITORY, valid_branch, valid_workbook_path

DEFAULT_BRANCH = "giuseppesan21-private-database-workbook"
DEFAULT_WORKBOOK_PATH = "data/sava_company.xlsx"
PROTECTED_BRANCHES = ("main", "master")
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")

SETUP_EXAMPLE = """# Opcional: clave maestra de SAVA (10+ caracteres); entra con ?maestra=1. Va antes de cualquier [sección].
# MASTER_PASSWORD = "..."

[github]
database_token = "TOKEN_FINE_GRAINED_SOLO_REPO_PRIVADO"
database_repository = "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE"
database_branch = "giuseppesan21-private-database-workbook"
workbook_path = "data/sava_company.xlsx"

[app]
admin_email = "CORREO_DEL_ADMINISTRADOR"

[security]
# Clave Fernet para cifrar datos confidenciales del personal. Genérala con:
#   python -m sava_app.cli genkey
# GUARDA UNA COPIA FUERA DE LA NUBE: si se pierde, esos datos no se pueden recuperar.
data_key = "CLAVE_FERNET_44_CARACTERES"

[auth]
redirect_uri = "https://TU_APP/oauth2callback"
cookie_secret = "SECRETO_ALEATORIO_LARGO"
client_id = "CLIENT_ID_OIDC"
client_secret = "CLIENT_SECRET_OIDC"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

# Opcional (Google Docs/Sheets):
[google]
client_id = "CLIENT_ID_OAUTH"
client_secret = "CLIENT_SECRET_OAUTH"
refresh_token = "REFRESH_TOKEN"

# Opcional (agente de WhatsApp con IA, nivel gratuito de Google AI Studio):
[gemini]
api_key = "CLAVE_DE_AI_STUDIO"
"""


@dataclass(frozen=True)
class AppConfig:
    token: str
    repository: str
    branch: str
    workbook_path: str
    admin_email: str
    google: dict = field(default_factory=dict)  # vacío = integración Google desactivada
    google_issue: str = ""  # por qué Google está desactivado (si estaba parcialmente configurado)
    data_key: str = ""  # vacío = datos confidenciales del personal desactivados
    previous_keys: tuple = ()  # claves anteriores (rotación): solo para descifrar
    gemini: dict = field(default_factory=dict)  # vacío = los mensajes salen de las plantillas, sin IA


def _read(secrets, section):
    """(valor, estado) con estado 'ok' | 'ausente' | 'malformado'. Nunca lanza."""
    try:
        value = secrets[section]
    except Exception as exc:  # KeyError, StreamlitSecretNotFoundError, cualquier fallo del proveedor
        return None, "ausente" if exc.__class__.__name__ in ("KeyError", "StreamlitSecretNotFoundError") else "malformado"
    if not (hasattr(value, "get") and hasattr(value, "keys")):
        return None, "malformado"
    return value, "ok"


def _string(section_value, key):
    try:
        value = section_value.get(key)
    except Exception:
        return None, "malformado"
    if value is None:
        return None, "ausente"
    if not isinstance(value, str) or not value.strip():
        return None, "malformado"
    return value.strip(), "ok"


def load_config(secrets):
    """Devuelve (AppConfig|None, problemas). ``problemas`` vacío significa que se puede arrancar."""
    problems = []

    def require(section_name, key, section_value, validator=None, label=None, default=None):
        value, state = _string(section_value, key) if section_value is not None else (None, "ausente")
        name = label or f"{section_name}.{key}"
        if state == "ausente" and default is not None:
            value, state = default, "ok"
        if state != "ok":
            problems.append(f"{name}: {state}")
            return None
        if validator and not validator(value):
            problems.append(f"{name}: valor no válido")
            return None
        return value

    github, github_state = _read(secrets, "github")
    app, app_state = _read(secrets, "app")
    auth, auth_state = _read(secrets, "auth")
    for name, state in (("github", github_state), ("app", app_state), ("auth", auth_state)):
        if state != "ok":
            problems.append(f"[{name}]: sección {state}")

    token = require("github", "database_token", github, lambda v: len(v) >= 20)
    repository = require("github", "database_repository", github, lambda v: v in ALLOWED_REPOSITORIES,
                         default=PRIVATE_REPOSITORY)
    branch = require("github", "database_branch", github, valid_branch, default=DEFAULT_BRANCH)
    path = require("github", "workbook_path", github, valid_workbook_path, default=DEFAULT_WORKBOOK_PATH)
    admin_email = require("app", "admin_email", app, lambda v: bool(_EMAIL.fullmatch(v)))
    for key, validator in (
        ("redirect_uri", lambda v: v.startswith(("https://", "http://localhost", "http://127.0.0.1"))),
        ("cookie_secret", lambda v: len(v) >= 16),
        ("client_id", None), ("client_secret", None),
        ("server_metadata_url", lambda v: v.startswith("https://")),
    ):
        require("auth", key, auth, validator)

    if branch in PROTECTED_BRANCHES and github_state == "ok":
        allow = github.get("allow_default_branch") is True
        if not allow:
            problems.append(
                f"github.database_branch: la rama '{branch}' está protegida; usa la rama de trabajo "
                "o define allow_default_branch = true tras aprobar el merge"
            )
    if problems:
        return None, problems

    from sava_app.crypto import valid_key
    security, security_state = _read(secrets, "security")
    data_key, previous = "", ()
    if security_state == "malformado":
        return None, ["[security]: sección malformada"]
    if security_state == "ok":
        data_key = _string(security, "data_key")[0] or ""
        if data_key and not valid_key(data_key):
            return None, ["security.data_key: valor no válido (debe ser una clave Fernet de 44 caracteres)"]
        try:
            raw_previous = security.get("previous_data_keys") or []
            previous = tuple(k for k in raw_previous if isinstance(k, str) and valid_key(k))
        except Exception:
            previous = ()

    google, google_issue = {}, ""
    google_section, google_state = _read(secrets, "google")
    if google_state == "malformado":
        google_issue = "[google]: sección malformada; la integración de Google está desactivada."
    elif google_state == "ok":
        values = {key: _string(google_section, key)[0] for key in ("client_id", "client_secret", "refresh_token")}
        if all(values.values()):
            google = values
            sheet_id = _string(google_section, "sales_spreadsheet_id")[0]
            if sheet_id:
                google = {**values, "sales_spreadsheet_id": sheet_id}  # opcional: registro automático de ventas
        else:
            missing = [key for key, value in values.items() if not value]
            google_issue = f"[google]: faltan o son inválidas {missing}; la integración de Google está desactivada."
    gemini = {}
    gemini_section, gemini_state = _read(secrets, "gemini")
    if gemini_state == "ok":
        key, model = _string(gemini_section, "api_key")[0], _string(gemini_section, "model")[0]
        if key:
            gemini = {"api_key": key, **({"model": model} if model else {})}
    return AppConfig(token, repository, branch, path, admin_email.lower(), google, google_issue,
                     data_key, previous, gemini), []
