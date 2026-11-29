"""Google Docs y Sheets mediante OAuth (APIs oficiales).

Requiere: Google Docs API y Google Sheets API activadas en el proyecto de Google Cloud, un
refresh token con los scopes ``documents`` y ``spreadsheets`` y permiso de la cuenta autorizada
sobre cada archivo. Es UNA identidad compartida configurada por el administrador: no es coedición
por empleado ni sincronización en tiempo real. Sin credenciales válidas la función queda
desactivada con un error visible; nunca se simula un éxito.

Google Calendar: crea/actualiza/elimina eventos (scope mínimo ``calendar.events``) con invitados,
recordatorios y enlace de Google Meet; las invitaciones las envía Google (``sendUpdates=all``).
Gmail NO está integrado: la app no envía correos por sí misma.
"""
import re
from urllib.parse import urlparse

from sava_app.github_store import StoreError

SCOPES = (
    "https://www.googleapis.com/auth/documents",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/calendar.events",
)
TIMEZONE = "America/Bogota"
HTTP_TIMEOUT_SECONDS = 20
API_RETRIES = 2  # reintentos del cliente ante 429/5xx y fallos de conexión
MAX_ROWS, MAX_COLUMNS = 50, 26
_FILE_ID = re.compile(r"[A-Za-z0-9_-]{5,200}")


class GoogleWorkspace:
    def __init__(self, docs_service, sheets_service, calendar_service=None):
        self.docs = docs_service
        self.sheets = sheets_service
        self.calendar = calendar_service

    @classmethod
    def from_config(cls, config):
        """``config`` = dict con client_id, client_secret y refresh_token (o vacío = desactivado)."""
        if not config or not all(config.get(key) for key in ("client_id", "client_secret", "refresh_token")):
            raise StoreError(
                "La integración de Google está desactivada: configura client_id, client_secret y "
                "refresh_token OAuth en Streamlit Secrets."
            )
        try:
            import httplib2
            from google.oauth2.credentials import Credentials
            from google_auth_httplib2 import AuthorizedHttp
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise StoreError("Faltan las dependencias de Google API; instala requirements.txt.") from exc
        credentials = Credentials(
            None, refresh_token=config["refresh_token"], token_uri="https://oauth2.googleapis.com/token",
            client_id=config["client_id"], client_secret=config["client_secret"], scopes=list(SCOPES),
        )

        def service(name, version):
            http = AuthorizedHttp(credentials, http=httplib2.Http(timeout=HTTP_TIMEOUT_SECONDS))
            return build(name, version, http=http, cache_discovery=False)

        return cls(service("docs", "v1"), service("sheets", "v4"), service("calendar", "v3"))

    # --- Identificadores ----------------------------------------------------------------
    @staticmethod
    def _file_id(url, kind, label):
        parsed = urlparse(str(url).strip())
        match = re.fullmatch(rf"/{kind}/d/([A-Za-z0-9_-]+)(?:/.*)?", parsed.path)
        if parsed.scheme != "https" or parsed.netloc != "docs.google.com" or not match:
            raise StoreError(f"El enlace no parece ser una URL válida de {label}.")
        return match.group(1)

    @classmethod
    def document_id(cls, url):
        return cls._file_id(url, "document", "Google Docs")

    @classmethod
    def spreadsheet_id(cls, url):
        return cls._file_id(url, "spreadsheets", "Google Sheets")

    @staticmethod
    def valid_file_id(file_id):
        return bool(_FILE_ID.fullmatch(str(file_id or "")))

    # --- Ejecución con errores legibles ---------------------------------------------------
    @staticmethod
    def _execute(request, what):
        try:
            return request.execute(num_retries=API_RETRIES)
        except StoreError:
            raise
        except Exception as exc:  # HttpError, TimeoutError, errores de OAuth/transporte
            status = getattr(getattr(exc, "resp", None), "status", None)
            raise StoreError(_friendly_error(exc, status, what)) from None

    # --- Docs ---------------------------------------------------------------------------
    def read_doc(self, doc_id):
        document = self._execute(self.docs.documents().get(documentId=doc_id), "leer el documento")
        chunks = []
        for item in document.get("body", {}).get("content", []):
            for element in item.get("paragraph", {}).get("elements", []):
                chunks.append(element.get("textRun", {}).get("content", ""))
        return document.get("title", "Google Doc"), "".join(chunks)

    def replace_doc_text(self, doc_id, text):
        document = self._execute(self.docs.documents().get(documentId=doc_id), "leer el documento")
        end_index = max((item.get("endIndex", 1) for item in document.get("body", {}).get("content", [])), default=1)
        requests = []
        if end_index > 2:
            requests.append({"deleteContentRange": {"range": {"startIndex": 1, "endIndex": end_index - 1}}})
        if text:
            requests.append({"insertText": {"location": {"index": 1}, "text": text}})
        if requests:
            self._execute(
                self.docs.documents().batchUpdate(documentId=doc_id, body={"requests": requests}),
                "actualizar el documento",
            )

    def create_doc(self, title, body_text):
        """Crea un Google Doc nuevo con ``body_text``. Devuelve (id, url)."""
        created = self._execute(self.docs.documents().create(body={"title": title[:200]}), "crear el documento")
        doc_id = created["documentId"]
        if body_text:
            self._execute(self.docs.documents().batchUpdate(
                documentId=doc_id, body={"requests": [{"insertText": {"location": {"index": 1}, "text": body_text}}]}),
                "escribir el documento")
        return doc_id, f"https://docs.google.com/document/d/{doc_id}/edit"

    # --- Calendar -----------------------------------------------------------------------
    @staticmethod
    def event_body(summary, start_iso, end_iso, attendees=(), location="", description="", meet=False, request_id=""):
        body = {
            "summary": summary[:200], "location": location[:500], "description": description[:2000],
            "start": {"dateTime": start_iso, "timeZone": TIMEZONE},
            "end": {"dateTime": end_iso, "timeZone": TIMEZONE},
            "attendees": [{"email": email} for email in attendees if email],
            "reminders": {"useDefault": False, "overrides": [
                {"method": "popup", "minutes": 30}, {"method": "email", "minutes": 24 * 60}]},
        }
        if meet:
            body["conferenceData"] = {"createRequest": {
                "requestId": request_id or "sava-meet", "conferenceSolutionKey": {"type": "hangoutsMeet"}}}
        return body

    def create_event(self, summary, start_iso, end_iso, attendees=(), location="", description="", meet=False, request_id=""):
        """Crea el evento (con ``requestId`` estable = idempotente). Devuelve (event_id, html_link, meet_link)."""
        if self.calendar is None:
            raise StoreError("Google Calendar no está disponible: vuelve a generar el refresh token con el scope calendar.events.")
        body = self.event_body(summary, start_iso, end_iso, attendees, location, description, meet, request_id)
        event = self._execute(self.calendar.events().insert(
            calendarId="primary", body=body, sendUpdates="all", conferenceDataVersion=1 if meet else 0), "crear el evento")
        return event.get("id", ""), event.get("htmlLink", ""), event.get("hangoutLink", "")

    def delete_event(self, event_id):
        if self.calendar is None:
            raise StoreError("Google Calendar no está disponible.")
        self._execute(self.calendar.events().delete(calendarId="primary", eventId=event_id, sendUpdates="all"), "eliminar el evento")

    # --- Sheets -------------------------------------------------------------------------
    def read_sheet(self, spreadsheet_id, range_name="A1:Z50"):
        response = self._execute(
            self.sheets.spreadsheets().values().get(spreadsheetId=spreadsheet_id, range=range_name),
            "leer la hoja de cálculo",
        )
        return response.get("values", [])

    def append_row(self, spreadsheet_id, range_name, values):
        """Agrega una fila al final de una hoja (como VALORES, nunca fórmulas)."""
        self._execute(
            self.sheets.spreadsheets().values().append(
                spreadsheetId=spreadsheet_id, range=range_name, valueInputOption="RAW", insertDataOption="INSERT_ROWS",
                body={"values": [[str(v)[:500] for v in values]]}),
            "registrar la fila en la hoja de cálculo")

    def replace_sheet_values(self, spreadsheet_id, range_name, values):
        if len(values) > MAX_ROWS or any(len(row) > MAX_COLUMNS for row in values):
            raise StoreError(f"El editor admite hasta {MAX_ROWS} filas y {MAX_COLUMNS} columnas por operación.")
        rectangular = [list(row) + [""] * (MAX_COLUMNS - len(row)) for row in values]
        rectangular.extend([[""] * MAX_COLUMNS for _ in range(MAX_ROWS - len(rectangular))])
        self._execute(
            self.sheets.spreadsheets().values().update(
                spreadsheetId=spreadsheet_id, range=range_name, valueInputOption="RAW",
                body={"values": rectangular},
            ),
            "actualizar la hoja de cálculo",
        )


def _friendly_error(exc, status, what):
    if status == 429:
        return f"Google aplicó un límite de cuota al {what}. Reintenta en unos minutos."
    if status == 401:
        return f"Google rechazó las credenciales OAuth al {what}; el refresh token pudo expirar o revocarse."
    if status == 403:
        return (f"Google denegó el permiso para {what}: verifica que la API esté activada, que los scopes "
                "documents/spreadsheets estén concedidos y que la cuenta autorizada tenga acceso al archivo.")
    if status == 404:
        return f"Google no encontró el archivo al {what}; revisa el enlace y los permisos de la cuenta."
    if isinstance(exc, (TimeoutError, OSError)):
        return f"Google no respondió a tiempo al {what}. Intenta de nuevo."
    return f"No se pudo {what} en Google ({type(exc).__name__}). Revisa OAuth, permisos y cuota."
