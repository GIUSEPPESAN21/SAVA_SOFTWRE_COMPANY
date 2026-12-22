"""Herramientas de línea de comandos (sin Streamlit): ``python -m sava_app.cli <comando>``.

Comandos:
  genkey                 genera una clave Fernet para ``security.data_key``
  migrate                persiste la migración v1 -> v2 del workbook (idempotente)
  verify                 valida el contrato de datos y la cadena de hashes de la bitácora
  close --period AAAA-MM cierra un mes (archiva y deja lo esencial); --dry-run solo muestra el plan
  auto-close             cierra el mes anterior si el parámetro cierre.automatico = true (lo usa GitHub Actions)

Variables de entorno: SAVA_GITHUB_TOKEN, SAVA_DB_REPOSITORY, SAVA_DB_BRANCH, SAVA_WORKBOOK_PATH.
El token nunca se imprime.
"""
import argparse
import os
import sys

from sava_app import monthly
from sava_app.crypto import generate_key
from sava_app.data import DataError, verify_log_chain
from sava_app.github_store import PRIVATE_REPOSITORY, GitHubWorkbookStore, StoreError
from sava_app.payroll import PayrollError
from sava_app.rules import read_parameters
from sava_app.schema import ROLE_LEADER, SYSTEM_USER_ID, text, today_cot, truthy, validate_workbook

SYSTEM_ACTOR = {"id": SYSTEM_USER_ID, "nombre": "Sistema", "email": "", "rol": ROLE_LEADER, "area": "", "system": True}


def store_from_env(environ=None):
    environ = os.environ if environ is None else environ
    token = environ.get("SAVA_GITHUB_TOKEN", "")
    if not token:
        raise SystemExit("Falta SAVA_GITHUB_TOKEN.")
    return GitHubWorkbookStore(
        token, environ.get("SAVA_DB_REPOSITORY", PRIVATE_REPOSITORY), environ.get("SAVA_WORKBOOK_PATH", "data/sava_company.xlsx"),
        environ.get("SAVA_DB_BRANCH", "giuseppesan21-private-database-workbook"))


def run(argv, store=None, out=print):
    from sava_app.seed import _utf8_console
    _utf8_console()
    parser = argparse.ArgumentParser(prog="sava_app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("genkey")
    sub.add_parser("migrate")
    sub.add_parser("verify")
    sub.add_parser("auto-close")
    close = sub.add_parser("close")
    close.add_argument("--period", required=True)
    close.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.command == "genkey":
        out(generate_key())
        out("Guárdala en Secrets como [security] data_key y haz una copia FUERA de la nube: sin ella no se pueden recuperar los datos cifrados.")
        return 0
    store = store or store_from_env()
    try:
        store.verify_private_repository(require_push=False)
        if args.command == "migrate":
            result = store.update_workbook(lambda sheets: sheets)
            out(f"Migración: {result.status} (intentos: {result.attempts}).")
        elif args.command == "verify":
            workbook = store.load()
            validate_workbook(workbook)
            ok, verified, message = verify_log_chain(workbook)
            out(f"Contrato válido. Bitácora: {message} Filas verificadas: {verified}. Migración pendiente: {workbook.legacy or 'no'}.")
            return 0 if ok else 2
        elif args.command == "close":
            return _close(store, args.period, args.dry_run, out)
        elif args.command == "auto-close":
            workbook = store.load()
            if not truthy(read_parameters(workbook["0_Parametros"]).get("cierre.automatico")):
                out("Cierre automático desactivado (cierre.automatico != true). No se hizo nada.")
                return 0
            period = monthly.previous_period(today_cot())
            info = monthly.preview(workbook, period)
            if info["ya_cerrado"]:
                out(f"El periodo {period} ya estaba cerrado.")
                return 0
            has_data = bool(info["filas_a_archivar"]) or any(text(p)[:7] == period for p in workbook["8_Pagos"]["fecha_pago"])
            if not has_data:
                out(f"El periodo {period} no tiene actividad; no se cierra.")
                return 0
            return _close(store, period, False, out)
    except (StoreError, DataError, PayrollError) as exc:
        out(f"ERROR: {exc}")
        return 1
    return 0


def _close(store, period, dry_run, out):
    if dry_run:
        info = monthly.preview(store.load(), period)
        out(f"Plan de cierre {period}: archivar {info['filas_a_archivar'] or 'nada'}; ya cerrado: {info['ya_cerrado']}; "
            f"error: {info['error'] or 'ninguno'}")
        return 0
    result = monthly.close_month(store, SYSTEM_ACTOR, period)
    out(f"Mes {result['periodo']} cerrado. Archivo {result['archivo']} ({result['bytes_archivo']} bytes). Archivado: {result['filas_archivadas']}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
