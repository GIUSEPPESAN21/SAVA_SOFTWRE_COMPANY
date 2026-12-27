"""Almacén remoto sobre la GitHub Contents API (repositorio PRIVADO de datos de SAVA).

Garantías y límites (no es una base de datos transaccional):
* Lee y escribe el Excel con ``BytesIO``; nunca guarda datos de negocio en disco local.
* Cada intento relee el archivo, usa el ``sha`` vigente y reaplica la mutación sobre esa versión.
  Las mutaciones son idempotentes (ver ``sava_app.data``), por lo que reintentar tras un 409 o
  tras un timeout cuyo resultado se desconoce no duplica filas.
* Un 409 persistente tras ``MAX_ATTEMPTS`` se informa explícitamente; no se promete atomicidad
  multiusuario: la última escritura exitosa gana sobre la versión que releyó.
* El token jamás se incluye en mensajes, URLs ni logs.
"""
import base64
import hashlib
import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from sava_app.schema import (
    SCHEMA_VERSION,
    SCHEMA_VERSION_V1,
    SCHEMA_VERSION_V2,
    detect_version,
    frames_equal,
    is_safe_repo_path,
    load_workbook_bytes,
    serialize_workbook,
    purge_erased_accounts, upgrade_to_current,
    validate_workbook,
)

PRIVATE_REPOSITORY = "GIUSEPPESAN21/SAVA_SOFTWARE_COMPANY_DATABASE"
SANDBOX_REPOSITORY = "GIUSEPPESAN21/SAVA_SANDBOX_DATABASE"  # repo privado de pruebas con datos ficticios
ALLOWED_REPOSITORIES = (PRIVATE_REPOSITORY, SANDBOX_REPOSITORY)
MAX_ATTEMPTS = 5  # con retroceso aleatorio entre intentos para desincronizar escritores simultáneos
READ_ATTEMPTS = 3  # una lectura que falla por la red o por un error temporal de GitHub se repite sola antes de avisar
READ_BACKOFF = (0.4, 1.2)  # segundos entre reintentos de lectura (cortos: la persona está esperando)
MAX_FILE_BYTES = 5 * 1024 * 1024  # tope por documento subido desde la app
MAX_ARCHIVE_BYTES = 25 * 1024 * 1024  # tope por archivo mensual de cierre
_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")
_WORKBOOK_PATH = re.compile(r"data/[A-Za-z0-9][A-Za-z0-9._-]{0,100}\.xlsx")


class StoreError(RuntimeError):
    def __init__(self, message, not_found=False, conflict=False, rate_limited=False,
                 ambiguous=False, status=None, schema=False):
        super().__init__(message)
        self.not_found = not_found
        self.conflict = conflict
        self.rate_limited = rate_limited
        self.ambiguous = ambiguous  # timeout/red: se desconoce si la escritura se aplicó
        self.status = status
        self.schema = schema  # el archivo remoto no cumple el contrato de datos
        self.network = False  # fallo de red o tiempo agotado (una lectura así se reintenta sola)


class WorkbookData(dict):
    def __init__(self, sheets, sha, legacy="", etag=None):
        super().__init__(sheets)
        self.sha = sha
        self.legacy = legacy  # versión anterior ("contrato-maestro-v1"/"v2") si el archivo remoto se actualizó en memoria; "" si está al día
        self.etag = etag  # ETag de la respuesta de GitHub: permite preguntar «¿cambió?» sin volver a descargarlo


class SaveResult:
    def __init__(self, status, attempts, sha=None):
        self.status = status  # "saved" | "already_applied" | "unchanged"
        self.attempts = attempts
        self.sha = sha


def _transient(error):
    """¿Vale la pena repetir la lectura? Red, GitHub 5xx o límite de solicitudes (no 401/403/404/422 ni datos dañados)."""
    status = getattr(error, "status", None) or 0
    return bool(getattr(error, "network", False) or status >= 500 or getattr(error, "rate_limited", False))


def valid_branch(branch):
    return bool(_BRANCH.fullmatch(branch or "")) and ".." not in branch and not branch.endswith((".lock", "/"))


def valid_workbook_path(path):
    return bool(_WORKBOOK_PATH.fullmatch(path or ""))


def git_blob_sha(content):
    return hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()  # noqa: S324 - formato Git


class GitHubWorkbookStore:
    API = "https://api.github.com"
    PRIVATE_REPOSITORY = PRIVATE_REPOSITORY

    def __init__(self, token, repository, path, branch, opener=None, sleep=None):
        if not token or not repository or not path or not branch:
            raise ValueError("Se requieren token, repositorio privado, rama y ruta del workbook.")
        if repository not in ALLOWED_REPOSITORIES:
            raise ValueError("El almacenamiento solo puede apuntar al repositorio privado de datos de SAVA.")
        if not valid_branch(branch):
            raise ValueError("El nombre de la rama de datos no es válido.")
        path = path.strip("/")
        if not valid_workbook_path(path):
            raise ValueError("La ruta del workbook debe ser data/<nombre>.xlsx dentro del repositorio privado.")
        self._token = token
        self.repository = repository
        self.branch = branch
        self.path = path
        self._opener = opener or urllib.request.urlopen
        self._sleep = sleep or time.sleep
        self._repo_url = f"{self.API}/repos/{urllib.parse.quote(repository, safe='/')}"

    # --- HTTP ---------------------------------------------------------------------------
    def _contents_url(self, path):
        return f"{self._repo_url}/contents/{urllib.parse.quote(path, safe='/')}"

    def _scrub(self, message):
        return str(message).replace(self._token, "***")

    def _request(self, method, url, payload=None, what="recurso", extra_headers=None, meta=None):
        """Como ``_request_once``, pero una lectura (GET) se reintenta sola ante fallos pasajeros: red caída un instante,
        tiempo de espera agotado, GitHub 5xx o un límite de solicitudes con espera corta. Así la app no se queda «trabada»
        por un corte de un segundo. Las escrituras NO se repiten aquí: ``update_workbook`` ya las reintenta con control de versión."""
        if method != "GET":
            return self._request_once(method, url, payload, what, extra_headers, meta)
        for number in range(1, READ_ATTEMPTS + 1):
            try:
                return self._request_once(method, url, payload, what, extra_headers, meta)
            except StoreError as exc:
                if number == READ_ATTEMPTS or not _transient(exc):
                    raise
                self._sleep(READ_BACKOFF[min(number - 1, len(READ_BACKOFF) - 1)])

    def _request_once(self, method, url, payload=None, what="recurso", extra_headers=None, meta=None):
        """``meta`` (dict opcional) recibe el ETag de la respuesta. Un 304 (sin cambios) devuelve ``(304, None)``."""
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "SAVA-internal-workspace",
        }
        headers.update(extra_headers or {})
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            response = self._opener(request, timeout=20)
            with response:
                if meta is not None:
                    received = getattr(response, "headers", None)
                    meta["etag"] = received.get("ETag") if hasattr(received, "get") else None
                return response.status, json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code == 304 and method == "GET":
                return 304, None
            raise self._http_error(exc, what) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            error = StoreError(
                f"No fue posible comunicarse con GitHub ({type(exc).__name__}). Intenta de nuevo.",
                ambiguous=method != "GET",
            )
            error.network = True
            raise error from None
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise StoreError("GitHub devolvió una respuesta no válida.") from None

    def _http_error(self, exc, what):
        code = exc.code
        headers = getattr(exc, "headers", None) or {}
        get = headers.get if hasattr(headers, "get") else (lambda *_: None)
        if code == 404:
            return StoreError(f"GitHub no encontró {what}.", not_found=True, status=404)
        if code == 409:
            return StoreError("GitHub rechazó la actualización por conflicto de versión (HTTP 409).",
                              conflict=True, status=409)
        if code == 429 or (code == 403 and (get("Retry-After") or get("X-RateLimit-Remaining") == "0")):
            wait = get("Retry-After")
            suffix = f" Reintenta en unos {wait} s." if wait else " Reintenta más tarde."
            return StoreError("GitHub aplicó un límite de solicitudes." + suffix, rate_limited=True, status=code)
        if code in (401, 403):
            return StoreError(
                "GitHub rechazó el token (HTTP %d). Revisa que no haya expirado y tenga "
                "Contents: Read and write + Metadata: Read-only solo sobre el repo privado." % code,
                status=code,
            )
        if code == 422:
            return StoreError("GitHub rechazó la solicitud por datos no válidos (HTTP 422).", status=422)
        if code >= 500:
            return StoreError(f"GitHub no está disponible temporalmente (HTTP {code}).", status=code)
        return StoreError(f"La API de GitHub respondió HTTP {code}.", status=code)

    # --- Repositorio --------------------------------------------------------------------
    def verify_private_repository(self, require_push=True):
        _, repo = self._request("GET", self._repo_url, what="el repositorio de datos configurado")
        if repo.get("private") is not True:
            raise StoreError("El repositorio de datos no es privado; se bloqueó el acceso para proteger la información.")
        permissions = repo.get("permissions")
        # El GITHUB_TOKEN de Actions informa push=false aunque el workflow tenga contents: write; la CLI lo omite.
        if require_push and isinstance(permissions, dict) and permissions.get("push") is False:
            raise StoreError("El token puede leer pero no escribir en el repositorio privado (falta Contents: Read and write).")
        self._request(
            "GET", f"{self._repo_url}/branches/{urllib.parse.quote(self.branch, safe='')}",
            what=f"la rama de datos configurada ({self.branch})",
        )

    # --- Workbook -----------------------------------------------------------------------
    def _decode(self, response):
        content = response.get("content")
        if isinstance(content, str) and content.strip() and response.get("encoding", "base64") == "base64":
            return base64.b64decode("".join(content.split()), validate=True)
        blob_sha = response.get("sha")  # archivos > 1 MB: la Contents API no devuelve el contenido
        if not blob_sha:
            raise StoreError("GitHub no devolvió el contenido del archivo.")
        _, blob = self._request("GET", f"{self._repo_url}/git/blobs/{blob_sha}", what="el contenido del archivo")
        return base64.b64decode("".join(str(blob.get("content", "")).split()), validate=True)

    def _read(self, path, what):
        url = f"{self._contents_url(path)}?ref={urllib.parse.quote(self.branch, safe='')}"
        _, response = self._request("GET", url, what=what)
        if isinstance(response, list):
            raise StoreError("La ruta configurada es una carpeta, no un archivo.")
        try:
            return self._decode(response), response["sha"]
        except (KeyError, ValueError) as exc:
            raise StoreError(f"El archivo remoto está dañado o tiene un formato no válido ({type(exc).__name__}).") from None

    def load(self):
        return self._load()

    def load_if_changed(self, previous):
        """Pregunta a GitHub si el libro cambió desde ``previous`` (petición condicional con su ETag).

        Si no cambió, GitHub responde 304 sin contenido (no consume el límite de solicitudes) y se devuelve ``previous``
        tal cual: ni descarga ni lectura del Excel. Si cambió, o no hay ETag, es una carga normal.
        """
        etag = getattr(previous, "etag", None)
        if not etag or getattr(previous, "legacy", False):
            return self._load()
        return self._load(etag=etag, previous=previous)

    def _load(self, etag=None, previous=None):
        url = f"{self._contents_url(self.path)}?ref={urllib.parse.quote(self.branch, safe='')}"
        meta = {}
        status, response = self._request("GET", url, what="el workbook privado configurado",
                                         extra_headers={"If-None-Match": etag} if etag else None, meta=meta)
        if status == 304 and previous is not None:
            return previous
        if status == 304 or response is None:  # 304 sin versión previa: se pide de nuevo sin condición
            return self._load()
        if isinstance(response, list):
            raise StoreError("La ruta configurada es una carpeta, no un archivo.")
        try:
            content, sha = self._decode(response), response["sha"]
        except (KeyError, ValueError) as exc:
            raise StoreError(f"El archivo remoto está dañado o tiene un formato no válido ({type(exc).__name__}).") from None
        try:
            raw = load_workbook_bytes(content)
            upgraded, changed = upgrade_to_current(raw)
            legacy = {"v1": SCHEMA_VERSION_V1, "v2": SCHEMA_VERSION_V2}[detect_version(raw)] if changed else ""
            return WorkbookData(purge_erased_accounts(upgraded), sha, legacy=legacy, etag=meta.get("etag"))
        except ValueError as exc:
            raise StoreError(f"El workbook remoto está dañado o tiene un formato no válido: {exc}", schema=True) from None

    def _put(self, path, content, message, sha):
        payload = {
            "message": message, "branch": self.branch,
            "content": base64.b64encode(content).decode("ascii"),
        }
        if sha:
            payload["sha"] = sha
        _, response = self._request("PUT", self._contents_url(path), payload, what="el archivo a actualizar")
        return (response.get("content") or {}).get("sha")

    def update_sheet(self, sheet_name, mutator):
        return self.update_workbook(lambda workbook: {**workbook, sheet_name: mutator(workbook[sheet_name].copy())})

    hint = None    # WorkbookData que la sesión ya tiene (con su SHA): ahorra la relectura en el caso normal
    saved = None   # último workbook escrito por esta sesión (se reutiliza como caché, sin volver a descargarlo)

    def update_workbook(self, mutator):
        """Lee-modifica-escribe con control optimista: el PUT lleva el SHA de la versión sobre la que se
        validó y autorizó el cambio; si otra persona escribió antes, GitHub responde 409 y se relee."""
        last_error = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            hint, self.hint = (self.hint if attempt == 1 and getattr(self.hint, "sha", None) else None), None
            loaded = hint if hint is not None else self.load()
            baseline = {name: frame.copy() for name, frame in loaded.items()}
            sheets = {name: frame.copy() for name, frame in loaded.items()}
            if loaded.legacy:  # el primer guardado persiste la migración a la versión vigente y la deja en la bitácora
                from sava_app.data import migration_audit
                migration_audit(sheets, loaded.legacy, SCHEMA_VERSION)
            sheets = mutator(sheets)
            try:
                validate_workbook(sheets)
            except ValueError as exc:
                raise StoreError(f"El cambio no cumple el contrato de datos: {exc}") from None
            if frames_equal(baseline, sheets):
                return SaveResult("already_applied" if attempt > 1 else "unchanged", attempt, loaded.sha)
            try:
                new_sha = self._put(
                    self.path, serialize_workbook(sheets), "Actualizar datos del espacio SAVA", loaded.sha
                )
                if new_sha:
                    self.saved = self.hint = WorkbookData(sheets, new_sha)
                return SaveResult("saved", attempt, new_sha)
            except StoreError as exc:
                if not (exc.conflict or exc.ambiguous):
                    raise
                last_error = exc
                if attempt < MAX_ATTEMPTS:
                    self._sleep(random.uniform(0.25, 0.9) * attempt)  # backoff con jitter
        raise StoreError(
            "No se pudo confirmar el guardado tras %d intentos por ediciones simultáneas o fallos de red "
            "(%s). Recarga la página y revisa antes de repetir el cambio." % (MAX_ATTEMPTS, last_error),
            conflict=True,
        )

    # --- Archivos de documentos (siempre en el repo privado, bajo documentos/) -----------
    def put_document(self, path, content, message="Guardar documento de venta", overwrite=False,
                     prefix="documentos/", max_bytes=MAX_FILE_BYTES):
        """Guarda el archivo. Idempotente: mismo contenido = sin cambios. Una ruta existente con
        contenido distinto solo se reemplaza con ``overwrite=True`` (ediciones explícitas)."""
        if not is_safe_repo_path(path, prefix=prefix):
            raise StoreError("La ruta del documento no es válida.")
        if len(content) > max_bytes:
            raise StoreError("El documento supera el límite de %d MB de la app." % (max_bytes // (1024 * 1024)))
        for _ in range(2):
            try:
                existing_sha = self._file_sha(path)
                if existing_sha == git_blob_sha(content):
                    return existing_sha
                if existing_sha and not overwrite:
                    raise StoreError("Ya existe un archivo distinto en esa ruta; no se sobrescribió.")
                return self._put(path, content, message, existing_sha)
            except StoreError as exc:
                if not exc.conflict:
                    raise
        raise StoreError("Conflicto al guardar el documento; recarga y reintenta.", conflict=True)

    def _file_sha(self, path):
        url = f"{self._contents_url(path)}?ref={urllib.parse.quote(self.branch, safe='')}"
        try:
            _, response = self._request("GET", url, what="el documento")
        except StoreError as exc:
            if exc.not_found:
                return None
            raise
        return response.get("sha") if isinstance(response, dict) else None

    def get_document(self, path, prefix="documentos/"):
        if not is_safe_repo_path(path, prefix=prefix):
            raise StoreError("La ruta del documento no es válida.")
        content, _ = self._read(path, "el documento")
        return content

    def put_archive(self, path, content):
        """Archivo mensual de cierre bajo archivo/ (reemplazable: se regenera si el cierre se reintenta)."""
        return self.put_document(path, content, "Archivar cierre mensual", overwrite=True,
                                 prefix="archivo/", max_bytes=MAX_ARCHIVE_BYTES)

    def get_archive(self, path):
        return self.get_document(path, prefix="archivo/")

    def file_exists(self, path):
        return self._file_sha(path) is not None
