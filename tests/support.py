"""Soporte de pruebas: workbook sintético y un GitHub falso que simula la Contents API.

Todos los datos son ficticios (dominio example.test). No hay red ni credenciales reales.
"""
import base64
import io
import json
import urllib.error
import urllib.parse

import pandas as pd

from sava_app.github_store import PRIVATE_REPOSITORY, GitHubWorkbookStore, git_blob_sha
from sava_app.schema import SHEET_SCHEMAS, create_empty_workbook, load_workbook_bytes, serialize_workbook

BRANCH = "rama-de-prueba"
WORKBOOK_PATH = "data/sava_company.xlsx"
TOKEN = "FAKE-TEST-TOKEN-0123456789-abcdef"

LEADER = {"id": "USR-L1", "nombre": "Lider Ejemplo", "email": "lider@example.test", "rol": "Lider", "area": ""}
EMP1 = {"id": "USR-E1", "nombre": "Empleado Uno", "email": "uno@example.test", "rol": "Empleado", "area": "Ventas"}
EMP2 = {"id": "USR-E2", "nombre": "Empleado Dos", "email": "dos@example.test", "rol": "Empleado", "area": "Soporte"}


def frame(sheet, rows):
    return pd.DataFrame([{c: r.get(c, "") for c in SHEET_SCHEMAS[sheet]} for r in rows], columns=SHEET_SCHEMAS[sheet]).astype(object)


def sample_workbook():
    workbook = load_workbook_bytes(create_empty_workbook())
    workbook["0_Parametros"] = frame("0_Parametros", [
        {"clave": "precio.care_mensual_cop", "valor": "85000", "descripcion": "Care"},
        {"clave": "meta_personal.USR-E1.01", "valor": "Meta de Uno", "descripcion": "meta"},
        {"clave": "meta_personal.USR-E2.01", "valor": "Meta de Dos", "descripcion": "meta"},
    ])
    workbook["1_Usuarios"] = frame("1_Usuarios", [
        {"user_id": "USR-L1", "nombre_completo": "Lider Ejemplo", "contrato_cps": "CPS-L", "rol": "Lider",
         "area": "Dirección", "correo": "lider@example.test", "password_hash": "$2b$12$hashdeprueba",
         "horas_mes_base": 160, "activo": True},
        {"user_id": "USR-E1", "nombre_completo": "Empleado Uno", "contrato_cps": "CPS-1", "rol": "Empleado",
         "area": "Ventas", "correo": "uno@example.test", "horas_mes_base": 10, "activo": True},
        {"user_id": "USR-E2", "nombre_completo": "Empleado Dos", "contrato_cps": "CPS-2", "rol": "Empleado",
         "area": "Soporte", "correo": "dos@example.test", "horas_mes_base": 10, "activo": True},
    ])
    workbook["2_Clientes_Ventas"] = frame("2_Clientes_Ventas", [
        {"venta_id": "VTA-1", "empresa_nombre": "Negocio Uno", "contacto_nombre": "Decisor Uno",
         "telefono": "3000000001", "correo_cliente": "cliente1@example.test", "ciudad": "Buga",
         "segmento": "Pyme (<=10)", "etapa_embudo": "4. Demo 48h y Propuesta", "producto": "SAVA Stock (Suscripción)",
         "valor_unico_cop": 950000, "valor_mensual_cop": 90000, "monto_recaudado_cop": 475000,
         "autorizacion_datos_1581": True, "fecha_creacion": "2026-11-01"},
        {"venta_id": "VTA-2", "empresa_nombre": "Negocio Dos", "contacto_nombre": "Decisor Dos",
         "telefono": "3000000002", "correo_cliente": "cliente2@example.test", "ciudad": "Tuluá",
         "segmento": "Empresa (>10)", "etapa_embudo": "5. Cierre", "producto": "SAVA Stock (Licencia)",
         "valor_unico_cop": 4000000, "valor_mensual_cop": 0, "monto_recaudado_cop": 4000000,
         "autorizacion_datos_1581": True, "fecha_creacion": "2026-11-02", "fecha_cierre": "2026-11-20"},
    ])
    workbook["3_Tareas"] = frame("3_Tareas", [
        {"tarea_id": "TSK-1", "titulo": "Tarea de Uno", "estado": "En progreso", "prioridad": "Alta",
         "asignado_a_id": "USR-E1", "creado_por_id": "USR-L1", "venta_id": "VTA-1",
         "fecha_asignacion": "2026-11-03", "fecha_limite": "2026-12-01", "horas_estimadas": 3,
         "horas_reales": 2, "es_hora_extra": False},
        {"tarea_id": "TSK-2", "titulo": "Tarea de Dos", "estado": "Pendiente", "prioridad": "Media",
         "asignado_a_id": "USR-E2", "creado_por_id": "USR-L1", "venta_id": "VTA-2",
         "fecha_asignacion": "2026-11-03", "fecha_limite": "2026-12-02", "es_hora_extra": False},
    ])
    workbook["4_Documentos_Venta"] = frame("4_Documentos_Venta", [
        {"doc_id": "DOC-1", "venta_id": "VTA-1", "tipo_documento": "Propuesta", "nombre_archivo": "p1.txt",
         "ruta_repo_privado": "documentos/VTA-1/DOC-1__p1.txt", "tamano_kb": 1, "subido_por_id": "USR-E1",
         "fecha_subida": "2026-11-04T10:00:00-05:00"},
        {"doc_id": "DOC-2", "venta_id": "VTA-2", "tipo_documento": "Contrato", "nombre_archivo": "c2.pdf",
         "ruta_repo_privado": "documentos/VTA-2/DOC-2__c2.pdf", "tamano_kb": 12, "subido_por_id": "USR-L1",
         "fecha_subida": "2026-11-05T10:00:00-05:00"},
    ])
    workbook["5_Workspace_Google"] = frame("5_Workspace_Google", [
        {"ws_doc_id": "GWS-1", "tipo": "docs", "titulo": "Doc de Uno", "google_file_id": "abcDEF12345",
         "url_edicion": "https://docs.google.com/document/d/abcDEF12345/edit", "venta_id": "VTA-1",
         "tarea_id": "TSK-1", "creado_por_id": "USR-L1"},
        {"ws_doc_id": "GWS-2", "tipo": "sheets", "titulo": "Hoja de Dos", "google_file_id": "zzzSHEET9999",
         "url_edicion": "https://docs.google.com/spreadsheets/d/zzzSHEET9999/edit", "venta_id": "VTA-2",
         "tarea_id": "TSK-2", "creado_por_id": "USR-L1"},
    ])
    workbook["6_Calendario_Eventos"] = frame("6_Calendario_Eventos", [
        _event("EVT-PRIV2", "Privada Interna", "Privada de Dos", "", "USR-E2"),
        _event("EVT-TEAM", "Sesión Quincenal Equipo", "Sesión de equipo", "", "USR-L1"),
        _event("EVT-CLI1", "Diagnóstico Cliente (30m)", "Diagnóstico Uno", "VTA-1", "USR-L1"),
        _event("EVT-CLI2", "Diagnóstico Cliente (30m)", "Diagnóstico Dos", "VTA-2", "USR-L1"),
        _event("EVT-UNK", "Tipo Desconocido", "Tipo no reconocido", "", "USR-L1"),
        _event("EVT-PRIV1", "Privada Interna", "Privada de Uno", "", "USR-E1"),
    ])
    return workbook


def _event(event_id, kind, title, sale_id, owner):
    return {"evento_id": event_id, "tipo_evento": kind, "titulo": title, "venta_id": sale_id,
            "responsable_id": owner, "fecha_inicio_iso": "2026-12-03T09:00", "fecha_fin_iso": "2026-12-03T10:00",
            "modalidad": "Virtual", "estado": "Programada"}


class Response(io.BytesIO):
    def __init__(self, value, status=200, headers=None):
        super().__init__(json.dumps(value).encode("utf-8"))
        self.status = status
        self.headers = headers or {}


def http_error(url, code, headers=None):
    return urllib.error.HTTPError(url, code, "error", headers or {}, io.BytesIO(b"{}"))


class FakeGitHub:
    """Contents API mínima: una rama, archivos con sha de blob Git, 409 por sha desactualizado."""

    def __init__(self, workbook_bytes=None, files=None, branch=BRANCH, private=True, push=True, inline_limit=1_000_000):
        self.branch = branch
        self.private = private
        self.push = push
        self.inline_limit = inline_limit
        self.files = dict(files or {})
        if workbook_bytes is not None:
            self.files[WORKBOOK_PATH] = workbook_bytes
        self.requests = []   # (método, ruta, rama, sha enviado)
        self.puts = 0
        self.not_modified = 0  # respuestas 304 (petición condicional con ETag, sin cambios)
        self.on_put = []     # callables ejecutados antes de resolver un PUT (simulan otra persona escribiendo)
        self.put_faults = []  # "timeout_not_applied" | "timeout_applied" | 429 | 422 | 401 | 403 | 500

    def sha(self, path=WORKBOOK_PATH):
        return git_blob_sha(self.files[path])

    def workbook(self):
        return load_workbook_bytes(self.files[WORKBOOK_PATH])

    def __call__(self, request, timeout):
        assert timeout, "toda llamada debe llevar timeout"
        url = urllib.parse.urlparse(request.full_url)
        query = urllib.parse.parse_qs(url.query)
        repo = f"/repos/{PRIVATE_REPOSITORY}"
        path = url.path
        if path == repo:
            return Response({"private": self.private, "permissions": {"push": self.push}})
        if path.startswith(f"{repo}/branches/"):
            name = urllib.parse.unquote(path.rsplit("/branches/", 1)[1])
            if name != self.branch:
                raise http_error(request.full_url, 404)
            return Response({"name": name})
        if path.startswith(f"{repo}/git/blobs/"):
            blob = path.rsplit("/", 1)[1]
            for content in self.files.values():
                if git_blob_sha(content) == blob:
                    return Response({"content": base64.encodebytes(content).decode(), "encoding": "base64"})
            raise http_error(request.full_url, 404)
        file_path = urllib.parse.unquote(path.split(f"{repo}/contents/", 1)[1])
        if request.method == "GET":
            self.requests.append(("GET", file_path, query.get("ref", [None])[0], None))
            if query.get("ref", [None])[0] != self.branch or file_path not in self.files:
                raise http_error(request.full_url, 404)
            content = self.files[file_path]
            etag = f'"{git_blob_sha(content)}"'
            if request.get_header("If-none-match") == etag:  # urllib normaliza el nombre de la cabecera
                self.not_modified += 1
                raise http_error(request.full_url, 304)
            inline = base64.encodebytes(content).decode() if len(content) <= self.inline_limit else ""
            return Response({"content": inline, "encoding": "base64" if inline else "none", "sha": git_blob_sha(content)},
                            headers={"ETag": etag})
        payload = json.loads(request.data.decode("utf-8"))
        self.requests.append(("PUT", file_path, payload.get("branch"), payload.get("sha")))
        self.puts += 1
        for hook in list(self.on_put):
            self.on_put.remove(hook)
            hook(self)
        fault = self.put_faults.pop(0) if self.put_faults else None
        if fault == "timeout_not_applied":
            raise TimeoutError("timed out")
        if isinstance(fault, int):
            headers = {"Retry-After": "7"} if fault == 429 else {}
            raise http_error(request.full_url, fault, headers)
        if payload.get("branch") != self.branch:
            raise http_error(request.full_url, 404)
        current = git_blob_sha(self.files[file_path]) if file_path in self.files else None
        if current is not None and payload.get("sha") != current:
            raise http_error(request.full_url, 409)
        if current is None and payload.get("sha"):
            raise http_error(request.full_url, 422)
        if current is not None and not payload.get("sha"):
            raise http_error(request.full_url, 422)
        self.files[file_path] = base64.b64decode(payload["content"])
        if fault == "timeout_applied":
            raise TimeoutError("timed out")
        return Response({"content": {"sha": git_blob_sha(self.files[file_path])}})


def make_store(fake):
    return GitHubWorkbookStore(TOKEN, PRIVATE_REPOSITORY, WORKBOOK_PATH, BRANCH, opener=fake, sleep=lambda _: None)


def serialized_sample():
    return serialize_workbook(sample_workbook())
