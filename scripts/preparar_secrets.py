"""Prepara un archivo de Secrets LOCAL con las claves que se pueden generar solas.

    python scripts/preparar_secrets.py

Genera `security.data_key` (cifrado de datos del personal) y `auth.cookie_secret` y escribe
`.streamlit/secrets.toml` (ignorado por Git) con marcadores para lo que debes pegar tú: el token de GitHub,
el cliente OIDC y el administrador. NO imprime ninguna clave. No sobrescribe un archivo existente.

IMPORTANTE: haz una copia de `security.data_key` FUERA de la nube (gestor de contraseñas). Si se pierde,
los datos confidenciales cifrados no se pueden recuperar.
"""
import secrets
import sys
from pathlib import Path

from cryptography.fernet import Fernet

TARGET = Path(__file__).resolve().parent.parent / ".streamlit" / "secrets.toml"

TEMPLATE = '''[github]
database_token = "PEGA_AQUI_EL_TOKEN_FINE_GRAINED"        # solo repo privado; Contents: RW + Metadata: R
database_repository = "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE"
database_branch = "giuseppesan21-private-database-workbook"
workbook_path = "data/sava_company.xlsx"

[app]
admin_email = "PEGA_AQUI_TU_CORREO_DE_ADMINISTRADOR"

[security]
data_key = "{data_key}"

[auth]
redirect_uri = "https://PEGA_TU_SUBDOMINIO.streamlit.app/oauth2callback"
cookie_secret = "{cookie_secret}"
client_id = "PEGA_AQUI_EL_CLIENT_ID_DE_GOOGLE"
client_secret = "PEGA_AQUI_EL_CLIENT_SECRET_DE_GOOGLE"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"

# Opcional (Google Docs/Sheets/Calendar). Genera el refresh_token con scripts/google_oauth_token.py
# [google]
# client_id = "..."
# client_secret = "..."
# refresh_token = "..."
'''


def main():
    if TARGET.exists():
        print(f"Ya existe {TARGET}; no se sobrescribe. Bórralo o renómbralo si quieres regenerarlo.")
        return 1
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_text(TEMPLATE.format(data_key=Fernet.generate_key().decode("ascii"), cookie_secret=secrets.token_urlsafe(48)),
                      encoding="utf-8")
    print(f"Creado {TARGET} (ignorado por Git).")
    print("Siguiente: reemplaza los marcadores PEGA_AQUI_* y copia el contenido a Settings > Secrets en Streamlit Cloud.")
    print("Y guarda una copia de security.data_key en tu gestor de contraseñas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
