import re
from urllib.parse import urlparse

from streamlit.errors import StreamlitSecretNotFoundError

from sava_app.github_store import StoreError


class GoogleWorkspace:
    @classmethod
    def from_secrets(cls, secrets):
        try:
            config = secrets.get("google", {})
        except StreamlitSecretNotFoundError as exc:
            raise StoreError(
                "La integración de Google está desactivada: configura OAuth en Streamlit Secrets."
            ) from exc
        return cls(config.get("client_id"), config.get("client_secret"), config.get("refresh_token"))

    def __init__(self, client_id, client_secret, refresh_token):
        if not client_id or not client_secret or not refresh_token:
            raise StoreError(
                "La edición de Google está desactivada: configura client_id, client_secret "
                "y refresh_token OAuth en Streamlit Secrets."
            )
        try:
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise StoreError("Faltan las dependencias de Google API; instala requirements.txt.") from exc
        scopes = [
            "https://www.googleapis.com/auth/documents",
            "https://www.googleapis.com/auth/spreadsheets",
        ]
        credentials = Credentials(
            None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=scopes,
        )
        self.docs = build("docs", "v1", credentials=credentials, cache_discovery=False)
        self.sheets = build("sheets", "v4", credentials=credentials, cache_discovery=False)

    @staticmethod
    def document_id(url):
        parsed = urlparse(str(url))
        match = re.fullmatch(r"/document/d/([A-Za-z0-9_-]+)(?:/.*)?", parsed.path)
        if parsed.scheme != "https" or parsed.netloc != "docs.google.com" or not match:
            raise StoreError("El enlace no parece ser una URL válida de Google Docs.")
        return match.group(1)

    @staticmethod
    def spreadsheet_id(url):
        parsed = urlparse(str(url))
        match = re.fullmatch(r"/spreadsheets/d/([A-Za-z0-9_-]+)(?:/.*)?", parsed.path)
        if parsed.scheme != "https" or parsed.netloc != "docs.google.com" or not match:
            raise StoreError("El enlace no parece ser una URL válida de Google Sheets.")
        return match.group(1)

    def read_doc(self, url):
        doc_id = self.document_id(url)
        document = self.docs.documents().get(documentId=doc_id).execute()
        chunks = []
        for item in document.get("body", {}).get("content", []):
            paragraph = item.get("paragraph")
            if paragraph:
                chunks.extend(
                    element.get("textRun", {}).get("content", "")
                    for element in paragraph.get("elements", [])
                )
        return doc_id, document.get("title", "Google Doc"), "".join(chunks)

    def replace_doc_text(self, doc_id, text):
        document = self.docs.documents().get(documentId=doc_id).execute()
        end_index = max(
            (item.get("endIndex", 1) for item in document.get("body", {}).get("content", [])),
            default=1,
        )
        requests = []
        if end_index > 2:
            requests.append({"deleteContentRange": {"range": {"startIndex": 1, "endIndex": end_index - 1}}})
        if text:
            requests.append({"insertText": {"location": {"index": 1}, "text": text}})
        if requests:
            self.docs.documents().batchUpdate(documentId=doc_id, body={"requests": requests}).execute()

    def read_sheet(self, url, range_name="A1:Z50"):
        spreadsheet_id = self.spreadsheet_id(url)
        response = self.sheets.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id, range=range_name
        ).execute()
        return spreadsheet_id, response.get("values", [])

    def replace_sheet_values(self, spreadsheet_id, range_name, values):
        rectangular = [list(row[:26]) + [""] * max(0, 26 - len(row)) for row in values[:50]]
        rectangular.extend([[""] * 26 for _ in range(50 - len(rectangular))])
        self.sheets.spreadsheets().values().update(
            spreadsheetId=spreadsheet_id,
            range=range_name,
            valueInputOption="USER_ENTERED",
            body={"values": rectangular},
        ).execute()
