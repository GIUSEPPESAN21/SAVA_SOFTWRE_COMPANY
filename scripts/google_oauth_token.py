r"""Obtiene el refresh token de Google (Docs, Sheets y Calendar) para pegarlo en Secrets.

    python -m pip install google-auth-oauthlib
    python scripts/google_oauth_token.py "C:\ruta\client_secret_XXXX.json"

Antes, en https://console.cloud.google.com/ (proyecto de SAVA):
  1. APIs y servicios > Biblioteca: activa Google Docs API, Google Sheets API y Google Calendar API.
  2. Pantalla de consentimiento OAuth: tipo Externo (o Interno si usas Workspace), agrega tu correo como usuario de prueba.
  3. Credenciales > ID de cliente de OAuth. Sirve un cliente "Aplicación de escritorio" o un cliente "Web" al que le
     agregues la URI de redirección  http://localhost:8080/  (puerto fijo: debe coincidir exactamente).
Al ejecutar el script se abre el navegador, inicias sesión con la CUENTA que será la identidad compartida de la app
(debe tener acceso a los documentos y ser organizadora de los eventos) y aceptas los permisos.
El refresh token se muestra UNA vez en la consola: pégalo en Secrets ([google] refresh_token) y no lo compartas.
"""
import getpass
import sys

from sava_app.google_workspace import SCOPES


def main():
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        print("Falta google-auth-oauthlib: python -m pip install google-auth-oauthlib")
        return 1
    import json
    if len(sys.argv) > 1:  # lee el JSON descargado de Google (el secreto no pasa por la consola)
        with open(sys.argv[1], encoding="utf-8") as handle:
            raw = json.load(handle)
        info = raw.get("installed") or raw.get("web") or {}
        client_id, client_secret = info.get("client_id", ""), info.get("client_secret", "")
    else:
        client_id = input("client_id de Google: ").strip()
        client_secret = getpass.getpass("client_secret (no se muestra): ").strip()
    if not client_id or not client_secret:
        print("Se requieren client_id y client_secret.")
        return 1
    config = {"installed": {
        "client_id": client_id, "client_secret": client_secret, "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost:8080/"]}}
    flow = InstalledAppFlow.from_client_config(config, scopes=list(SCOPES))
    credentials = flow.run_local_server(port=8080, access_type="offline", prompt="consent")
    if not credentials.refresh_token:
        print("Google no devolvió refresh_token. Revoca el acceso previo de la app en tu cuenta y repite.")
        return 1
    print("\nScopes concedidos:", ", ".join(credentials.scopes or SCOPES))
    print("\nrefresh_token (pégalo en Secrets, sección [google]):\n")
    print(credentials.refresh_token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
