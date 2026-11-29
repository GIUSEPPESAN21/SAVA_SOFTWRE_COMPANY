import unittest

from sava_app import auth
from sava_app.data import append_unique, write_change
from sava_app.github_store import PRIVATE_REPOSITORY, GitHubWorkbookStore, StoreError, git_blob_sha
from sava_app.schema import serialize_workbook, validate_workbook
from support import BRANCH, EMP1, LEADER, TOKEN, WORKBOOK_PATH, FakeGitHub, make_store, serialized_sample


def add_param(key, value="v"):
    return lambda sheets: {**sheets, "0_Parametros": append_unique(
        sheets["0_Parametros"], "clave", {"clave": key, "valor": value, "descripcion": "t"})}


class ConstructionTests(unittest.TestCase):
    def test_only_the_private_repo_branch_and_workbook_path_are_accepted(self):
        with self.assertRaisesRegex(ValueError, "solo puede apuntar"):
            GitHubWorkbookStore(TOKEN, "owner/otro", WORKBOOK_PATH, BRANCH)
        for bad_branch in ("", "../main", "a..b", "x.lock"):
            with self.assertRaises(ValueError):
                GitHubWorkbookStore(TOKEN, PRIVATE_REPOSITORY, WORKBOOK_PATH, bad_branch)
        for bad_path in ("../data/x.xlsx", "data/x.csv", "otro/x.xlsx", "data/../x.xlsx", "/etc/passwd"):
            with self.assertRaises(ValueError):
                GitHubWorkbookStore(TOKEN, PRIVATE_REPOSITORY, bad_path, BRANCH)

    def test_public_repository_is_blocked(self):
        store = make_store(FakeGitHub(serialized_sample(), private=False))
        with self.assertRaisesRegex(StoreError, "no es privado"):
            store.verify_private_repository()

    def test_token_without_write_permission_is_reported(self):
        store = make_store(FakeGitHub(serialized_sample(), push=False))
        with self.assertRaisesRegex(StoreError, "no escribir"):
            store.verify_private_repository()

    def test_missing_branch_is_reported_before_touching_data(self):
        store = make_store(FakeGitHub(serialized_sample(), branch="otra-rama"))
        with self.assertRaisesRegex(StoreError, "rama de datos"):
            store.verify_private_repository()


class ReadWriteTests(unittest.TestCase):
    def test_load_reads_from_the_configured_branch_and_returns_sha(self):
        fake = FakeGitHub(serialized_sample())
        loaded = make_store(fake).load()
        validate_workbook(loaded)
        self.assertEqual(loaded.sha, fake.sha())
        self.assertEqual(fake.requests[0], ("GET", WORKBOOK_PATH, BRANCH, None))

    def test_put_sends_branch_and_current_sha_and_keeps_contract(self):
        fake = FakeGitHub(serialized_sample())
        before = fake.sha()
        result = make_store(fake).update_workbook(add_param("clave.nueva"))
        self.assertEqual(result.status, "saved")
        self.assertEqual(fake.requests[-1], ("PUT", WORKBOOK_PATH, BRANCH, before))
        self.assertIn("clave.nueva", fake.workbook()["0_Parametros"]["clave"].tolist())
        validate_workbook(fake.workbook())

    def test_no_change_means_no_commit(self):
        fake = FakeGitHub(serialized_sample())
        result = make_store(fake).update_workbook(lambda sheets: sheets)
        self.assertEqual(result.status, "unchanged")
        self.assertEqual(fake.puts, 0)

    def test_409_rereads_and_reapplies_keeping_the_concurrent_change(self):
        fake = FakeGitHub(serialized_sample())

        def other_person_writes(f):
            workbook = f.workbook()
            workbook["0_Parametros"] = append_unique(workbook["0_Parametros"], "clave",
                                                     {"clave": "concurrente", "valor": "ok", "descripcion": ""})
            f.files[WORKBOOK_PATH] = serialize_workbook(workbook)

        fake.on_put.append(other_person_writes)
        result = make_store(fake).update_workbook(add_param("mi.cambio"))
        keys = fake.workbook()["0_Parametros"]["clave"].tolist()
        self.assertEqual(result.attempts, 2)
        self.assertIn("concurrente", keys)
        self.assertIn("mi.cambio", keys)

    def test_persistent_409_fails_explicitly_after_max_attempts_without_corrupting(self):
        fake = FakeGitHub(serialized_sample())

        def always_conflict(f):
            workbook = f.workbook()
            workbook["0_Parametros"] = append_unique(workbook["0_Parametros"], "clave",
                                                     {"clave": f"x{f.puts}", "valor": "x", "descripcion": ""})
            f.files[WORKBOOK_PATH] = serialize_workbook(workbook)

        original_call = fake.__call__  # cada PUT encuentra antes una escritura ajena: conflicto continuo

        def conflicting(request, timeout):
            if request.method == "PUT":
                fake.on_put.append(always_conflict)
            return original_call(request, timeout)

        with self.assertRaisesRegex(StoreError, "tras 5 intentos") as caught:
            GitHubWorkbookStore(TOKEN, PRIVATE_REPOSITORY, WORKBOOK_PATH, BRANCH, opener=conflicting, sleep=lambda _: None).update_workbook(
                add_param("nunca"))
        self.assertTrue(caught.exception.conflict)
        validate_workbook(fake.workbook())
        self.assertNotIn("nunca", fake.workbook()["0_Parametros"]["clave"].tolist())

    def test_timeout_after_write_applied_is_detected_by_reread_without_duplicating(self):
        fake = FakeGitHub(serialized_sample())
        fake.put_faults.append("timeout_applied")
        result = make_store(fake).update_workbook(add_param("una.vez"))
        self.assertEqual(result.status, "already_applied")
        self.assertEqual(fake.workbook()["0_Parametros"]["clave"].tolist().count("una.vez"), 1)

    def test_timeout_before_write_applied_is_retried(self):
        fake = FakeGitHub(serialized_sample())
        fake.put_faults.append("timeout_not_applied")
        result = make_store(fake).update_workbook(add_param("reintento"))
        self.assertEqual(result.status, "saved")
        self.assertEqual(fake.workbook()["0_Parametros"]["clave"].tolist().count("reintento"), 1)

    def test_422_and_auth_errors_are_not_retried_blindly(self):
        for code in (422, 401, 403):
            with self.subTest(code=code):
                fake = FakeGitHub(serialized_sample())
                fake.put_faults.append(code)
                with self.assertRaises(StoreError) as caught:
                    make_store(fake).update_workbook(add_param(f"x{code}"))
                self.assertEqual(fake.puts, 1)
                self.assertFalse(caught.exception.conflict)

    def test_rate_limit_is_explicit_with_wait_time(self):
        fake = FakeGitHub(serialized_sample())
        fake.put_faults.append(429)
        with self.assertRaisesRegex(StoreError, "límite de solicitudes.*7 s") as caught:
            make_store(fake).update_workbook(add_param("x"))
        self.assertTrue(caught.exception.rate_limited)

    def test_token_never_appears_in_errors(self):
        for fault in (401, 403, 422, 500, "timeout_not_applied"):
            fake = FakeGitHub(serialized_sample())
            fake.put_faults.extend([fault] * 5)
            try:
                make_store(fake).update_workbook(add_param("x"))
            except StoreError as exc:
                self.assertNotIn(TOKEN, str(exc))
                self.assertNotIn("FAKE-TEST-TOKEN", str(exc))

    def test_invalid_change_is_blocked_before_any_put(self):
        fake = FakeGitHub(serialized_sample())

        def break_it(sheets):
            sheets["3_Tareas"].loc[0, "asignado_a_id"] = "USR-404"
            return sheets

        with self.assertRaisesRegex(StoreError, "contrato de datos"):
            make_store(fake).update_workbook(break_it)
        self.assertEqual(fake.puts, 0)

    def test_large_workbook_is_read_through_the_blob_api(self):
        fake = FakeGitHub(serialized_sample(), inline_limit=10)  # fuerza content vacío como >1 MB
        loaded = make_store(fake).load()
        validate_workbook(loaded)

    def test_corrupt_remote_file_is_a_visible_error(self):
        fake = FakeGitHub(b"esto no es un xlsx")
        with self.assertRaisesRegex(StoreError, "dañado|formato"):
            make_store(fake).load()

    def test_missing_workbook_is_not_found_and_never_created(self):
        fake = FakeGitHub()
        with self.assertRaises(StoreError) as caught:
            make_store(fake).load()
        self.assertTrue(caught.exception.not_found)
        self.assertEqual(fake.puts, 0)


class WriteChangeAuthorizationTests(unittest.TestCase):
    def test_write_change_reauthorizes_against_fresh_workbook(self):
        fake = FakeGitHub(serialized_sample())
        store = make_store(fake)

        def deactivate(f):
            workbook = f.workbook()
            workbook["1_Usuarios"].loc[workbook["1_Usuarios"]["user_id"] == "USR-E1", "activo"] = False
            f.files[WORKBOOK_PATH] = serialize_workbook(workbook)

        fake.on_put.clear()
        deactivate(fake)  # la sesión de EMP1 aún "cree" que está activa
        with self.assertRaises(auth.AccessError):
            write_change(store, EMP1, "0_Parametros", lambda frame: frame, "x", "e", "d")
        self.assertEqual(fake.puts, 0)

    def test_audit_row_is_written_in_the_same_commit_with_contract_fields_and_no_pii(self):
        fake = FakeGitHub(serialized_sample())
        write_change(make_store(fake), LEADER, "0_Parametros",
                     lambda frame: append_unique(frame, "clave", {"clave": "k", "valor": "v", "descripcion": ""}),
                     "crear parámetro", "k", "Contacto persona@example.test cambió")
        log = fake.workbook()["7_Log_Trazabilidad"]
        self.assertEqual(len(log), 1)
        row = log.iloc[0]
        self.assertEqual(row["usuario_id"], LEADER["id"])
        self.assertEqual(row["modulo"], "0_Parametros")
        self.assertTrue(str(row["timestamp_cot"]).endswith("-05:00"))
        self.assertNotIn("@", str(row["detalle_cambio"]))
        self.assertFalse(bool(row["correo_enviado"]))
        self.assertEqual(fake.puts, 1)  # dato + bitácora en un único commit

    def test_retried_write_does_not_duplicate_audit_rows(self):
        fake = FakeGitHub(serialized_sample())
        fake.put_faults.append("timeout_applied")
        write_change(make_store(fake), LEADER, "0_Parametros",
                     lambda frame: append_unique(frame, "clave", {"clave": "k2", "valor": "v", "descripcion": ""}),
                     "crear parámetro", "k2", "detalle")
        self.assertEqual(len(fake.workbook()["7_Log_Trazabilidad"]), 1)
        self.assertEqual(fake.workbook()["0_Parametros"]["clave"].tolist().count("k2"), 1)


class DocumentFileTests(unittest.TestCase):
    PATH = "documentos/VTA-1/DOC-9__nota.txt"

    def test_put_and_get_round_trip_on_the_configured_branch(self):
        fake = FakeGitHub(serialized_sample())
        store = make_store(fake)
        store.put_document(self.PATH, b"hola")
        self.assertEqual(store.get_document(self.PATH), b"hola")
        self.assertEqual([r for r in fake.requests if r[0] == "PUT"][-1][2], BRANCH)

    def test_same_content_is_idempotent_and_different_content_needs_overwrite(self):
        fake = FakeGitHub(serialized_sample())
        store = make_store(fake)
        store.put_document(self.PATH, b"uno")
        puts = fake.puts
        store.put_document(self.PATH, b"uno")
        self.assertEqual(fake.puts, puts)
        with self.assertRaisesRegex(StoreError, "Ya existe"):
            store.put_document(self.PATH, b"dos")
        store.put_document(self.PATH, b"dos", overwrite=True)
        self.assertEqual(store.get_document(self.PATH), b"dos")

    def test_paths_outside_documentos_and_oversized_files_are_refused(self):
        store = make_store(FakeGitHub(serialized_sample()))
        for bad in ("data/sava_company.xlsx", "documentos/../data/sava_company.xlsx", "/documentos/a"):
            with self.assertRaises(StoreError):
                store.put_document(bad, b"x")
            with self.assertRaises(StoreError):
                store.get_document(bad)
        with self.assertRaisesRegex(StoreError, "5 MB"):
            store.put_document(self.PATH, b"x" * (5 * 1024 * 1024 + 1))

    def test_git_blob_sha_matches_git(self):
        self.assertEqual(git_blob_sha(b"hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")


if __name__ == "__main__":
    unittest.main()
