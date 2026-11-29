import base64
import json
import urllib.error
import urllib.parse
import urllib.request

from sava_app.schema import load_workbook_bytes, serialize_workbook, validate_workbook


class StoreError(RuntimeError):
    def __init__(self, message, not_found=False):
        super().__init__(message)
        self.not_found = not_found


class WorkbookData(dict):
    def __init__(self, sheets, sha):
        super().__init__(sheets)
        self.sha = sha


class GitHubWorkbookStore:
    """Excel remoto exclusivamente: descarga y edición en memoria, escritura por Contents API."""

    API = "https://api.github.com"
    PRIVATE_REPOSITORY = "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE"

    def __init__(self, token, repository, path, opener=None):
        if not token or not repository or not path:
            raise ValueError("Se requieren token, repositorio privado y ruta del workbook.")
        if repository != self.PRIVATE_REPOSITORY:
            raise ValueError("El almacenamiento solo puede apuntar al repositorio privado de datos de SAVA.")
        self._token = token
        self.repository = repository
        self.path = path.strip("/")
        self._opener = opener or urllib.request.urlopen
        self._repository_url = (
            f"{self.API}/repos/{urllib.parse.quote(repository, safe='/')}"
        )
        self._url = (
            f"{self.API}/repos/{urllib.parse.quote(repository, safe='/')}/contents/"
            f"{urllib.parse.quote(self.path, safe='/')}"
        )

    def _request(self, method, payload=None, url=None, workbook_request=True):
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "SAVA-internal-workspace",
        }
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url or self._url, data=data, headers=headers, method=method)
        try:
            response = self._opener(request, timeout=20)
            with response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                if workbook_request:
                    raise StoreError("No se encontró el workbook privado configurado.", not_found=True) from exc
                raise StoreError("GitHub no encontró el repositorio de datos configurado.") from exc
            if exc.code in (409, 422):
                raise StoreError(f"GitHub rechazó la actualización por conflicto (HTTP {exc.code}).") from exc
            raise StoreError(f"La API de GitHub respondió HTTP {exc.code}.") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise StoreError(f"No fue posible comunicarse con GitHub: {exc}") from exc

    def verify_private_repository(self):
        _, response = self._request("GET", url=self._repository_url, workbook_request=False)
        if response.get("private") is not True:
            raise StoreError("El repositorio de datos no es privado; se bloqueó el acceso para proteger la información.")

    def load(self):
        _, response = self._request("GET")
        try:
            encoded = "".join(str(response["content"]).split())
            content = base64.b64decode(encoded, validate=True)
            return WorkbookData(load_workbook_bytes(content), response["sha"])
        except (KeyError, ValueError) as exc:
            raise StoreError(f"El workbook remoto está dañado o tiene un formato no válido: {exc}") from exc

    def create(self, workbook_bytes):
        payload = {
            "message": "Inicializar estructura de trabajo SAVA",
            "content": base64.b64encode(workbook_bytes).decode("ascii"),
        }
        self._request("PUT", payload)

    def update_sheet(self, sheet_name, mutator):
        return self.update_workbook(lambda workbook: {
            **workbook,
            sheet_name: mutator(workbook[sheet_name].copy()),
        })

    def update_workbook(self, mutator):
        for attempt in range(2):
            workbook = self.load()
            sha = workbook.sha
            sheets = mutator({name: frame.copy() for name, frame in workbook.items()})
            try:
                validate_workbook(sheets)
            except ValueError as exc:
                raise StoreError(f"El cambio no cumple el esquema del workbook: {exc}") from exc
            payload = {
                "message": "Actualizar datos del espacio SAVA",
                "sha": sha,
                "content": base64.b64encode(serialize_workbook(sheets)).decode("ascii"),
            }
            try:
                self._request("PUT", payload)
                return
            except StoreError as exc:
                if attempt == 1 or "conflicto" not in str(exc):
                    raise
        raise StoreError("No se pudo guardar después de reintentar el conflicto.")
