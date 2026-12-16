#!/usr/bin/env python3
"""Regression smoke test for the SQCCLIMS backend.

Runs the server against throwaway temp directories for the default API
checks and an authenticated MES workflow. Never uses the lab database.

This is the loop's green-light oracle during the repo restructure: run it
before any change to capture a baseline, and after every change to prove
that no endpoint or core behaviour regressed.

Usage:
    python3 tests/smoke_test.py                 # auto-detect entrypoint
    python3 tests/smoke_test.py --server PATH    # explicit entrypoint
    python3 tests/smoke_test.py --port 8765      # fixed port

Exit code 0 = PASS, non-zero = FAIL.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path
from threading import Barrier

HERE = Path(__file__).resolve().parent
APP_ROOT = HERE.parent  # the SQCCLIMS app dir that contains server.py / app/


def find_entrypoint(explicit: str | None) -> Path:
    """Locate the server entrypoint, tolerating the restructure.

    Before the restructure the entrypoint is server.py; after it there may
    be a thin server.py or a run.py / app/main.py. We accept any of them so
    the same harness works across the whole loop.
    """
    if explicit:
        p = Path(explicit).resolve()
        if not p.exists():
            sys.exit(f"entrypoint not found: {p}")
        return p
    for candidate in ("server.py", "run.py", "main.py", "app/main.py"):
        p = APP_ROOT / candidate
        if p.exists():
            return p
    sys.exit("could not find a server entrypoint (looked for server.py/run.py/main.py)")


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http_get(url: str, timeout: float = 5.0):
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8")
        return resp.status, body


def http_post(url: str, payload: dict, timeout: float = 5.0):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8")
        return resp.status, body


def http_delete(url: str, timeout: float = 5.0):
    headers = {}
    if "/mes-route-steps/" not in url:
        _, preview = http_get(url + "/delete-preview")
        headers["X-Impact-Digest"] = json.loads(preview)["impact_digest"]
    req = urllib.request.Request(url, method="DELETE", headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8")
        return resp.status, body


def http_post_status(url: str, payload: dict, timeout: float = 10.0):
    """POST returning (status, body) even on a 4xx/5xx response, so the
    concurrency case can assert on contention/error status codes."""
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


# GET endpoints that must answer 200 with a JSON body on an empty database.
READ_ENDPOINTS = [
    "/api/summary",
    "/api/project-handoff",
    "/api/samples",
    "/api/test-data",
    "/api/raw-data",
    "/api/parsed-data",
    "/api/processing-jobs",
    "/api/mes-route-templates",
    "/api/characterization-files",
    "/api/performance-datasets",
    "/api/process-results",
]


def split_sql_statements(sql: str):
    """Yield complete SQL statements, honouring sqlite3.complete_statement so
    multi-line CTE/UPDATE statements stay intact. Mirrors the app's
    iter_sql_statements without importing app internals."""
    buffer: list[str] = []
    for line in sql.splitlines():
        buffer.append(line)
        candidate = "\n".join(buffer).strip()
        if candidate and sqlite3.complete_statement(candidate):
            yield candidate
            buffer = []
    remainder = "\n".join(buffer).strip()
    if remainder:
        yield remainder


def check_legacy_duplicate_migration() -> tuple[list[str], list[str]]:
    """003-concurrency-safety AC-006: seed duplicate sample_uids in a scratch DB,
    apply migrations/006_*.sql, and assert the duplicates are renumbered (earliest
    UID of each set preserved, all UIDs distinct, unique index created)."""
    passes: list[str] = []
    failures: list[str] = []
    mig = APP_ROOT / "migrations" / "006_samples_uid_unique.sql"
    if not mig.exists():
        return passes, [f"migration not found: {mig}"]
    try:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE samples (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "sample_uid TEXT NOT NULL DEFAULT '', created_at TEXT)"
        )
        seed = [
            ("SMP-2026-000001", "2026-01-01T10:00"),  # earliest -> keep
            ("SMP-2026-000001", "2026-01-02T10:00"),  # dup -> renumber
            ("SMP-2026-000001", "2026-01-03T10:00"),  # dup -> renumber
            ("SMP-2026-000002", "2026-01-04T10:00"),  # no dup
            ("", "2026-01-01T00:00"),                  # blank legacy
            ("", "2026-01-02T00:00"),                  # blank legacy (no collide)
        ]
        for uid, ca in seed:
            conn.execute("INSERT INTO samples (sample_uid, created_at) VALUES (?, ?)", (uid, ca))
        conn.commit()

        conn.execute("BEGIN")
        for stmt in split_sql_statements(mig.read_text(encoding="utf-8")):
            conn.execute(stmt)
        conn.execute("COMMIT")

        uids = [r["sample_uid"] for r in conn.execute(
            "SELECT sample_uid FROM samples WHERE sample_uid != '' ORDER BY id")]
        earliest = conn.execute("SELECT sample_uid FROM samples WHERE id = 1").fetchone()["sample_uid"]
        has_index = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_samples_uid_unique'"
        ).fetchone() is not None

        if len(uids) == len(set(uids)):
            passes.append("legacy-duplicate migration: all sample_uids distinct after renumber")
        else:
            failures.append(f"legacy-duplicate migration left duplicates: {uids}")
        if earliest == "SMP-2026-000001":
            passes.append("legacy-duplicate migration: earliest UID preserved")
        else:
            failures.append(f"earliest UID changed to {earliest} (expected SMP-2026-000001)")
        if has_index:
            passes.append("legacy-duplicate migration: idx_samples_uid_unique created")
        else:
            failures.append("idx_samples_uid_unique not created")
        conn.close()
    except Exception as exc:  # noqa: BLE001
        failures.append(f"legacy-duplicate migration raised {type(exc).__name__}: {exc}")
    return passes, failures


def check_measurements_view() -> tuple[list[str], list[str]]:
    """004 Phase 1 (AC-004/AC-006): apply migrations/007_measurements_view.sql to a
    scratch DB seeded with manual (test_data) and parsed (parsed_records) rows and
    assert the `measurements` view UNIONs both sources, derives the parsed
    metric_name per data_type (cd_sem composed from side/direction/row_group;
    resistance -> literal), excludes NULL numeric_value, and disambiguates the
    overlapping source ids via (source, source_row_id)."""
    passes: list[str] = []
    failures: list[str] = []
    mig = APP_ROOT / "migrations" / "007_measurements_view.sql"
    if not mig.exists():
        return passes, [f"migration not found: {mig}"]
    try:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE test_data (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "sample_id INTEGER, test_name TEXT, metric_name TEXT, numeric_value REAL, "
            "unit TEXT, measured_at TEXT, created_at TEXT)"
        )
        conn.execute(
            "CREATE TABLE parsed_records (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "sample_id INTEGER, data_type TEXT, numeric_value REAL, side TEXT, "
            "direction TEXT, row_group TEXT, created_at TEXT)"
        )
        conn.execute(
            "INSERT INTO test_data (sample_id, test_name, metric_name, numeric_value, "
            "unit, measured_at, created_at) VALUES (1, 'resistance', 'Rs', 12.5, 'ohm', 't', 't')"
        )
        conn.executemany(
            "INSERT INTO parsed_records (sample_id, data_type, numeric_value, side, "
            "direction, row_group, created_at) VALUES (?, ?, ?, ?, ?, ?, 't')",
            [
                (1, "resistance", 34.0, "", "", ""),      # id=1: overlaps the manual id
                (1, "cd_sem", 5.0, "left", "x", "row1"),  # id=2: composed metric label
                (1, "cd_sem", None, "left", "x", "row2"), # id=3: NULL value -> excluded
            ],
        )
        conn.commit()

        conn.execute("BEGIN")
        for stmt in split_sql_statements(mig.read_text(encoding="utf-8")):
            conn.execute(stmt)
        conn.execute("COMMIT")

        rows = list(conn.execute(
            "SELECT source, source_row_id, metric_name, numeric_value "
            "FROM measurements ORDER BY source, source_row_id"))
        got = [(r["source"], r["source_row_id"], r["metric_name"], r["numeric_value"]) for r in rows]

        if ("manual", 1, "Rs", 12.5) in got:
            passes.append("measurements view: manual (test_data) row unioned")
        else:
            failures.append(f"measurements view missing manual row: {got}")

        parsed_metrics = sorted(m for s, _, m, _ in got if s == "parsed")
        if parsed_metrics == ["cd_sem/left/x row1", "resistance"]:
            passes.append("measurements view: parsed metric_name derived (cd_sem composed, resistance literal)")
        else:
            failures.append(f"measurements view parsed metric_name wrong: {parsed_metrics}")

        if len(got) == 3 and all(v is not None for _, _, _, v in got):
            passes.append("measurements view: NULL numeric_value excluded")
        else:
            failures.append(f"measurements view did not exclude NULL numeric_value: {got}")

        idents = {(s, i) for s, i, _, _ in got}
        if ("manual", 1) in idents and ("parsed", 1) in idents:
            passes.append("measurements view: overlapping ids disambiguated by source")
        else:
            failures.append(f"measurements view identity not disambiguated: {idents}")
        conn.close()
    except Exception as exc:  # noqa: BLE001
        failures.append(f"measurements view check raised {type(exc).__name__}: {exc}")
    return passes, failures


def check_artifacts_view() -> tuple[list[str], list[str]]:
    """004 Phase 2a (AC-007): apply migrations/008_artifacts_view.sql to a scratch
    DB seeded with a raw_data row and a performance_datasets row, and assert the
    `artifacts` view UNIONs both, maps the performance branch into raw_data's shape
    (PERF-<id> code, total_bytes->total_size, storage_dir->storage_path,
    collected_at->measured_at, orphan fields -> json_object metadata_json), and
    disambiguates the overlapping ids via (source, source_row_id)."""
    passes: list[str] = []
    failures: list[str] = []
    mig = APP_ROOT / "migrations" / "008_artifacts_view.sql"
    if not mig.exists():
        return passes, [f"migration not found: {mig}"]
    try:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE samples (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                     "sample_uid TEXT, sample_display_code TEXT)")
        conn.execute(
            "CREATE TABLE raw_data (id INTEGER PRIMARY KEY AUTOINCREMENT, sample_id INTEGER, "
            "sample_uid TEXT, sample_display_code TEXT, raw_data_code TEXT, raw_data_name TEXT, "
            "data_type TEXT, data_category TEXT, source_type TEXT, instrument TEXT, operator TEXT, "
            "measured_at TEXT, parser_status TEXT, status TEXT, file_count INTEGER, total_size INTEGER, "
            "storage_path TEXT, metadata_json TEXT, notes TEXT, created_at TEXT, updated_at TEXT)"
        )
        conn.execute(
            "CREATE TABLE performance_datasets (id INTEGER PRIMARY KEY AUTOINCREMENT, sample_id INTEGER, "
            "aliquot_code TEXT, dataset_name TEXT, test_type TEXT, data_format TEXT, source_folder_name TEXT, "
            "storage_dir TEXT, file_count INTEGER, total_bytes INTEGER, collected_at TEXT, operator TEXT, "
            "status TEXT, notes TEXT, created_at TEXT)"
        )
        conn.execute("INSERT INTO samples (sample_uid, sample_display_code) VALUES ('SMP-2026-000001', 'WFR-1')")
        conn.execute("INSERT INTO raw_data (sample_id, raw_data_code, raw_data_name, data_type, "
                     "data_category, file_count, total_size, created_at, updated_at) "
                     "VALUES (1, 'RD-1', 'res', 'resistance', 'electrical', 2, 1024, 't', 't')")
        conn.execute("INSERT INTO performance_datasets (sample_id, aliquot_code, dataset_name, test_type, "
                     "data_format, source_folder_name, storage_dir, file_count, total_bytes, collected_at, "
                     "operator, status, notes, created_at) "
                     "VALUES (1, 'AQ-9', 'perf-run', 'iv', 'csv', 'fld', 'perf/x', 3, 2048, '2026-07-02', "
                     "'ana', 'p', 'n', 't')")
        conn.commit()

        conn.execute("BEGIN")
        for stmt in split_sql_statements(mig.read_text(encoding="utf-8")):
            conn.execute(stmt)
        conn.execute("COMMIT")

        rows = {r["source"]: dict(r) for r in conn.execute(
            "SELECT source, source_row_id, raw_data_code, data_type, total_size, "
            "storage_path, measured_at, metadata_json FROM artifacts")}

        rd = rows.get("raw_data", {})
        if rd.get("raw_data_code") == "RD-1" and rd.get("source_row_id") == 1:
            passes.append("artifacts view: raw_data branch projected 1:1")
        else:
            failures.append(f"artifacts view raw_data branch wrong: {rd}")

        pf = rows.get("performance", {})
        if (pf.get("raw_data_code") == "PERF-1" and pf.get("data_type") == "performance"
                and pf.get("total_size") == 2048 and pf.get("storage_path") == "perf/x"
                and pf.get("measured_at") == "2026-07-02"):
            passes.append("artifacts view: performance branch mapped into raw_data shape")
        else:
            failures.append(f"artifacts view performance mapping wrong: {pf}")

        try:
            md = json.loads(pf.get("metadata_json") or "{}")
        except (TypeError, ValueError):
            md = {}
        if md == {"aliquot_code": "AQ-9", "test_type": "iv", "data_format": "csv", "source_folder_name": "fld"}:
            passes.append("artifacts view: performance orphan fields folded into metadata_json")
        else:
            failures.append(f"artifacts view metadata_json fold wrong: {md}")

        idents = {(r["source"], r["source_row_id"]) for r in conn.execute(
            "SELECT source, source_row_id FROM artifacts")}
        if ("raw_data", 1) in idents and ("performance", 1) in idents:
            passes.append("artifacts view: overlapping ids disambiguated by source")
        else:
            failures.append(f"artifacts view identity not disambiguated: {idents}")
        conn.close()
    except Exception as exc:  # noqa: BLE001
        failures.append(f"artifacts view check raised {type(exc).__name__}: {exc}")
    return passes, failures


def upload_fixture(url, fields, filename, data, token=None):
    boundary = "sqcclims-smoke-boundary"
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'
             for key, value in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{filename}"'
                 f'\r\nContent-Type: text/csv\r\n\r\n{data}\r\n--{boundary}--\r\n')
    req = urllib.request.Request(url, data="".join(parts).encode(), method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.loads(response.read())


def check_handoff_downloads(base, passes):
    """A viewer can retrieve the exact source bytes for a scoped sample."""
    api = base + "/api/"

    def call(path, payload=None, token="read"):
        return urllib.request.urlopen(urllib.request.Request(
            api + path, data=json.dumps(payload).encode() if payload else None,
            headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        ), timeout=10)

    with call("samples", dict(sample_code="FILES", name="demo", category="CD", batch="01"), "write") as res:
        sid = json.load(res)["id"]
    with call("raw-data", dict(sample_id=sid, raw_data_name="CD", data_type="generic_file"), "write") as res:
        rid = json.load(res)["id"]
    for path, fields, source, name in (
        ("characterization-files", {"sample_id": sid, "category": "image"}, "characterization-files", "表征.csv"),
        (f"raw-data/{rid}/files", {}, "raw-data-files", "原始.csv"),
    ):
        result = upload_fixture(api + path, fields, name, "CD,0", token="write")
        file_id = result["ids"][0] if "ids" in result else result["files"][0]["id"]
        if source == "characterization-files":
            with call(f"{source}/{file_id}/delete-preview") as preview:
                if json.load(preview)["report_ids"]:
                    raise AssertionError("unrelated characterization file has report dependencies")
        with call(f"{source}/{file_id}/download") as res:
            if res.read() != b"CD,0" or urllib.parse.quote(name) not in res.headers["Content-Disposition"]:
                raise AssertionError(f"{source} original content or filename changed")
        passes.append(f"viewer retrieves {source} with original UTF-8 filename and zero value")


def check_reparse_and_recovery(base, root, passes, failures):
    _, sample = http_post(base + "/api/samples", {
        "sample_code": "TRACE", "name": "trace", "category": "demo", "batch": "01",
    })
    sid = json.loads(sample)["id"]
    _, raw = http_post(base + "/api/raw-data", {
        "sample_id": sid, "raw_data_name": "test", "data_type": "resistance",
    })
    rid = json.loads(raw)["id"]
    path = f"{base}/api/raw-data/{rid}"
    csv = "\n".join([",".join(["A1"] + [str(i) for i in range(12)])] +
                    [",".join([f"R{i}"] + ["12.5"] * 12) for i in range(12)])
    upload_fixture(path + "/files", {}, "points.csv", csv)

    # Same file twice, then a separate file containing the same values.
    for index, expected in enumerate((144, 144, 288)):
        if index == 2:
            upload_fixture(path + "/files", {}, "next.csv", csv)
        http_post(path + "/parse", {})
        _, body = http_post(base + "/api/process", {"method": "stats", "sample_id": sid})
        result = json.loads(json.loads(body)["result_json"])
        if (result["source_count"] != expected or len(result["parsed_data_ids"]) != expected // 144
                or result["unverified_batch_ids"]):
            failures.append(f"parse round {index + 1}: {result}")
            return
    _, batches = http_get(base + f"/api/parsed-data?raw_data_id={rid}")
    _, jobs = http_get(base + f"/api/processing-jobs?raw_data_id={rid}")
    versions = {row["id"]: row["parser_version"] for row in json.loads(batches)}
    all_jobs = json.loads(jobs)
    if (len(versions) != 3 or len(all_jobs) != 3 or
            any(versions[j["parsed_data_id"]] != j["script_version"] for j in all_jobs)):
        failures.append("missing parse history or inconsistent parser versions")
        return
    passes.append("same file reparse counted once, independent file retained, job versions match")

    _, other_raw = http_post(base + "/api/raw-data", {
        "sample_id": sid, "raw_data_name": "single", "data_type": "generic_file",
    })
    single = upload_fixture(base + f"/api/raw-data/{json.loads(other_raw)['id']}/files",
                            {}, "single.csv", "test,3")
    file_id = single["files"][0]["id"]
    _, removed = http_delete(base + f"/api/raw-data-files/{file_id}")
    if json.loads(removed)["deleted_file_id"] != file_id:
        failures.append("unexpected single-file delete response")
        return
    passes.append("verified single-file cleanup")

    _, snapshot = http_get(base + "/api/project-handoff")
    before = {item["sample_id"]: item for item in json.loads(snapshot)}
    fields = {"sample_id": sid}
    perf = upload_fixture(base + "/api/performance-datasets", dict(fields, test_type="demo"),
                          "perf.csv", "value,1")
    char = upload_fixture(base + "/api/characterization-files", dict(fields, category="image"), "sample.csv", "value,2")
    _, handoff = http_get(base + "/api/project-handoff")
    after = {item["sample_id"]: item for item in json.loads(handoff)}
    row = after.pop(sid)
    previous = before.pop(sid)
    if before != after or row != dict(previous, performance_count=1, characterization_count=1):
        failures.append("late uploads changed unrelated handoff records or counts")
    counts = (row["raw_count"], row["raw_file_count"], row["characterization_count"],
              row["performance_count"], row["manual_count"])
    if counts != (2, 2, 1, 1, 0):
        failures.append(f"handoff source counts after reparse and file deletion: {counts}")
    else:
        passes.append("handoff separates empty archives, files and performance folders after reparse")
    manifest = root / "archive" / "manifest.jsonl"
    offline = manifest.with_suffix(".offline")
    manifest.rename(offline)
    try:
        try:
            http_delete(base + f"/api/samples/{sid}")
            failures.append("sample delete succeeded without a verified archive")
            return
        except urllib.error.HTTPError as error:
            if error.code != 409:
                raise
    finally:
        offline.rename(manifest)
    for route in (f"performance-datasets/{perf['id']}", f"characterization-files/{char['ids'][0]}",
                  f"raw-data/{rid}", f"samples/{sid}"):
        http_delete(base + "/api/" + route)
    passes.append("missing archive blocks deletion; restored manifest permits verified cleanup")


def check_template_checkpoint(base, passes, failures):
    _, response = http_get(base + "/api/mes-route-templates/by-project?project_code=JJtest")
    step_id = json.loads(response)["layers"][0]["steps"][0]["id"]
    _, changed = http_delete(base + f"/api/mes-route-steps/{step_id}")
    if any(step["id"] == step_id for layer in json.loads(changed)["layers"]
           for step in layer["steps"]):
        failures.append("template step still present after removal")
    else:
        passes.append("template step removal on disposable database")


def check_test_data_identity(base, passes, failures):
    """A shared project code must never silently assign a test to the first sample."""
    sample = {"sample_code": "SHARED", "name": "identity", "category": "test"}
    _, first_body = http_post(base + "/api/samples", dict(sample, batch="01"))
    first = json.loads(first_body)
    data = {"sample_code": "SHARED", "test_name": "test", "metric_name": "score",
            "numeric_value": 10}
    status, body = http_post(base + "/api/test-data", data)
    if status == 201 and json.loads(body)["sample_id"] == first["id"]:
        passes.append("unique project code still resolves to one sample")
    else:
        failures.append("unique project code did not resolve")

    _, second_body = http_post(base + "/api/samples", dict(sample, batch="02"))
    second = json.loads(second_body)
    status, body = http_post_status(base + "/api/test-data", data)
    if status == 400 and "sample_uid" in json.loads(body)["error"]:
        passes.append("ambiguous project requires an explicit sample")
    else:
        failures.append(f"ambiguous project accepted or unclear error: {status} {body}")

    specific = dict(data, sample_uid=second["sample_uid"])
    conflict = dict(specific, sample_id=first["id"])
    status, body = http_post(base + "/api/test-data/bulk", {"records": [specific, data, conflict]})
    response = json.loads(body)
    errors = response["errors"]
    _, listed = http_get(base + "/api/test-data?query=SHARED")
    ids = sorted(row["sample_id"] for row in json.loads(listed))
    if (status == 201 and response["inserted"] == 1
            and [e["row"] for e in errors] == [2, 3] and all(e["message"] for e in errors)
            and ids == sorted([first["id"], second["id"]])):
        passes.append("bulk import reports rejected rows and stores only the intended samples")
    else:
        failures.append(f"unexpected bulk result: {response}, persisted samples: {ids}")


def wait_until_ready(url: str, proc: subprocess.Popen, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        if proc.poll() is not None:
            out = (proc.stdout.read() if proc.stdout else "") or ""
            raise SystemExit(f"server exited early (code {proc.returncode}):\n{out}")
        try:
            status, _ = http_get(url, timeout=2.0)
            if status == 200:
                return
        except (urllib.error.URLError, ConnectionError, OSError) as exc:
            last_err = exc
            time.sleep(0.4)
    raise SystemExit(f"server did not become ready within {timeout}s (last: {last_err})")


@contextmanager
def smoke_server(entrypoint: Path, port: int, tmp: str, *, auth: bool):
    env = dict(os.environ, LIMS_DATA_DIR=tmp, LIMS_ARCHIVE_DIR=str(Path(tmp) / "archive"),
               LIMS_HOST="127.0.0.1", PORT=str(port), LIMS_ENABLE_MOCK="0" if auth else "1",
               LIMS_AUTH_ENABLED="1" if auth else "0", LIMS_AUTH_DISABLED="0" if auth else "1",
               LIMS_API_TOKENS="read:viewer,write:operator,delete:admin")
    base = f"http://127.0.0.1:{port}"
    print(f"[smoke] {entrypoint} on {base}, auth={auth}, data={tmp}")
    proc = subprocess.Popen(
        [sys.executable, str(entrypoint), "--host", "127.0.0.1", "--port", str(port), "--data-dir", tmp],
        cwd=str(APP_ROOT), env=env, stdout=subprocess.DEVNULL, stderr=None, text=True,
    )
    try:
        wait_until_ready(base + ("/api/auth/me" if auth else "/api/summary"), proc)
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()


def check_mes_steps(base, conn, root, passes):
    """Use real HTTP calls against a temporary, authenticated JJtest database."""
    def request(path, data=None, role="write", method=None, expect=(200, 201)):
        headers = {"Authorization": "Bearer " + role, "Content-Type": "application/json"}
        if method == "DELETE" and role == "delete":
            headers["X-Impact-Digest"] = request(path + "/delete-preview", role="read")["impact_digest"]
        req = urllib.request.Request(
            base + "/api/" + path, method=method,
            data=None if data is None else json.dumps(data).encode(),
            headers=headers,
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                status, body = response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            status, body = exc.code, json.loads(exc.read())
        if expect is None:
            return status
        if status not in expect:
            raise AssertionError(f"{path}: {status}, {body}")
        return body

    def require(ok, label):
        if not ok:
            raise AssertionError(label)
        passes.append(label)

    def sample(batch):
        return request("samples", dict(sample_code="JJtest", name="smoke", category="demo", batch=batch))

    def query(obj, step):
        return urllib.parse.urlencode(dict(query=obj["sample_uid"], stage=step["step_name"]))

    def submit(obj, step):
        return dict(sample_id=obj["id"], sample_step_id=step["id"], stage=step["step_name"],
                    layer_name=step["layer_name"], status="submitted", details={"notes": "test"})

    def route_for(obj):
        return request(f"samples/{obj['id']}/mes-route", role="read")

    first = sample("01")
    sid = first["id"]
    legacy = request("process-records", dict(sample_id=sid, stage="检测", layer_name="CPW",
                                             status="submitted"))
    route = request("mes-sample-routes", {"sample_id": sid})
    steps = route["steps"]
    post = "process-records"
    initial = submit(first, steps[0])
    request(post, initial, role="read", expect=(403,))
    request(post, initial, role="unknown", expect=(401,))
    request(post, {k: v for k, v in initial.items() if k != "sample_step_id"}, expect=(400,))
    request(post, dict(initial, layer_name="CPW"), expect=(409,))
    require(route_for(first)["current_sample_step_id"] == steps[0]["id"],
            "MES rejects missing step, wrong layer and unauthorized submits")
    draft = request(post, dict(initial, status="draft"))
    request("project-handoff", role="unknown", expect=(401,))
    pending = request("project-handoff", role="read")
    require(len(pending) == 1 and pending[0]["sample_id"] == sid
            and (pending[0]["draft_count"], pending[0]["unlinked_count"], pending[0]["linked_count"])
            == (1, 1, 0), "viewer sees drafts separately from unlinked submissions")
    final = dict(initial, id=draft["id"])
    request(post, final, method="PUT")
    request(post, final, method="PUT")
    request(post, dict(final, status="draft"), method="PUT", expect=(409,))
    require(route_for(first)["current_sample_step_id"] == steps[1]["id"],
            "MES draft and identical PUT replay complete only one step")

    current = request("project-handoff", role="read")[0]
    require((current["draft_count"], current["unlinked_count"], current["linked_count"])
            == (0, 1, 1) and route_for(first)["current_sample_step_id"] == steps[1]["id"],
            "handoff counts a replayed completion once without advancing the route")

    for step in steps[1:5]:
        request(post, submit(first, step))
    q = query(first, steps[5])
    count = conn.execute("SELECT COUNT(*) FROM mes_step_events").fetchone()[0]
    for _ in range(2):
        route_for(first)
        request("process-records/sample-suggestions?" + q, role="read")
        lookup = request("process-records/sample-lookup?" + q, role="read")
    require(lookup["sample_step_id"] == steps[5]["id"] and lookup["record"] is None
            and lookup["record_no"] == 3 and lookup["legacy_records"][0]["id"] == legacy["id"]
            and count == conn.execute("SELECT COUNT(*) FROM mes_step_events").fetchone()[0],
            "MES reads never advance repeated detection or bind legacy records")
    request(post, dict(submit(first, steps[2]), details={"notes": "changed"}), expect=(409,))
    request(post, dict(submit(first, steps[5]), id=legacy["id"]), method="PUT", expect=(409,))
    second = submit(first, steps[5])
    request(post, second)
    request(post, second)
    require(route_for(first)["current_sample_step_id"] == steps[6]["id"],
            "second CPW detection activates UBM lithography exactly once")
    for step in steps[6:]:
        request(post, submit(first, step))
    require(route_for(first)["status"] == "completed"
            and any(s["step_name"] == "氧化" for s in steps),
            "whole JJtest route including oxidation can finish")
    preview = request(f"samples/{sid}/delete-preview", role="read")
    require(preview["mes_record_links"] == len(steps), "delete preview includes MES links")

    other = sample("02")
    second_route = request("mes-sample-routes", {"sample_id": other["id"]})
    active = second_route["steps"][0]
    payload = submit(other, active)
    request(post, dict(payload, sample_step_id=steps[0]["id"]), expect=(409,))
    request("process-records/sample-lookup?query=JJtest", expect=(400,))
    advance = f"mes-sample-routes/{second_route['id']}/advance"
    skip = {"action": "skip", "expected_sample_step_id": active["id"]}
    request(advance, {"action": "skip"}, expect=(400,))
    # Simulate a failed event write. The process record and pointer must roll back.
    conn.execute("""CREATE TRIGGER smoke_rollback BEFORE INSERT ON mes_step_events
                    WHEN NEW.event_type = 'step_completed'
                    BEGIN SELECT RAISE(ABORT, 'test rollback'); END""")
    conn.commit()
    try:
        request(post, payload, expect=(409,))
    finally:
        conn.execute("DROP TRIGGER smoke_rollback")
        conn.commit()
    require(route_for(other)["current_sample_step_id"] == active["id"] and
            conn.execute("SELECT COUNT(*) FROM process_records WHERE sample_id=?", (other["id"],)).fetchone()[0] == 0,
            "MES abort rolls back the record, event and route pointer")
    gate = Barrier(2)
    def race(path, data):
        gate.wait(timeout=10)
        return request(path, data, expect=None)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(race, post, payload), pool.submit(race, advance, skip)]
        statuses = sorted(job.result() for job in jobs)
    require(statuses in ([200, 409], [201, 409]) and
            route_for(other)["current_sample_step_id"] == second_route["steps"][1]["id"],
            "MES submit versus skip race has one winner")
    request(advance, skip, expect=(409,))
    request(f"samples/{sid}", role="write", method="DELETE", expect=(403,))
    request(f"samples/{sid}", role="delete", method="DELETE")
    require(not conn.execute("PRAGMA foreign_key_check").fetchall() and
            conn.execute("SELECT COUNT(*) FROM mes_record_links WHERE sample_step_id=?",
                         (steps[5]["id"],)).fetchone()[0] == 0 and any((root / "backups").glob("*.db")),
            "admin delete removes linked steps and preserves referential integrity")


def check_research(base, passes):
    """Synthetic A-I handoff across roles, scopes, original files and report revisions."""
    def call(path, body=None, role="read", method=None, digest=None, expected=None):
        headers = {"Authorization": "Bearer " + role, "Content-Type": "application/json"}
        if digest:
            headers["X-Impact-Digest"] = digest
        req = urllib.request.Request(base + "/api/" + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                if expected:
                    raise AssertionError(f"{path} unexpectedly succeeded")
                if path.endswith("/download"):
                    return res.read()
                return json.load(res)
        except urllib.error.HTTPError as exc:
            if exc.code != expected:
                raise AssertionError(f"{path} {exc.code} {exc.read()}") from exc

    def post(path, **body):
        return call(path, body, role="write")

    def check(ok, label):
        if not ok:
            raise AssertionError(label)
        passes.append(label)

    sid = post("samples", sample_code="LAB", name="demo", category="CD", batch="01")["id"]
    fields = dict(sample_id=sid, operator="demo")
    scope = f"?sample_id={sid}"
    call("research-history", fields, expected=403)
    call("spatial" + scope, role="unknown", expected=401)
    chip = post("chips", **fields, chip_uid="C1", design="v1", selection="selected")
    cid = chip["id"]
    step = post("research-history", **fields, action="step", name="Lab", request_uid="step-one",
                instruction="Inspect", performed_at="2026-01-01T12:00:00Z", parameters={"dose": 0})
    history = call("research-history" + scope)
    check(history["steps"][0]["id"] == step["id"] and call("chips" + scope)[0]["id"] == cid,
          "research history and chip identity are scoped and role gated")
    layout = post("spatial", **fields, action="map", version="v1", origin="0", orientation="XY", unit="um")
    site = post("spatial", **fields, action="site", map_id=layout["id"], layer="L", name="A", x=0, y=1)
    value = post("test-data", **fields, test_name="demo", metric_name="CD", numeric_value=0, unit="nm")
    evidence = post("spatial", **fields, action="observation", step_id=step["id"], site_id=site["id"],
                    test_data_id=value["id"], kind="inline", scope="chip", chip_id=cid, state="confirmed",
                    observed_at="2026-01-02T12:00:00Z", mapping_ref="lab")
    records = call("spatial" + scope + f"&site_id={site['id']}&step_id={step['id']}")["observations"]
    check(records[0]["id"] == evidence["id"] and records[0]["value"] == 0 and
          call("measurements" + scope)["counts"]["manual"] == 1, "step and site intersect on the same zero")
    raw = post("raw-data", **fields, data_type="generic_file")
    check(raw["raw_data_name"] == raw["raw_data_code"] and not raw["measured_at"], "archive auto-name and unknown time")
    call("process", dict(method="qc", sample_id=sid, parameters={"metric_name": "CD", "unit": "nm"}), role="write")
    summary = call("summary")
    check(summary["chip_count"] == 1 and summary["measurement_counts"]["manual"] == summary["data_count"],
          "dashboard separates physical chips and manual measurements")
    first = post("research-reports", sample_ids=[sid], operator="demo", question="CD", metric_name="CD", unit="nm")
    csv = ("chip_uid,run_uid,channel,condition_key,tested_at,metric,value,unit,valid,invalid_reason\n"
           "C1,R1,Q0,K1,2026-01-03T08:00:00Z,score,10,au,1,")
    perf = upload_fixture(base + "/api/performance-datasets", dict(fields, test_type="Q"),
                          "demo.csv", csv, token="write")
    file_id = call(f"performance-datasets/{perf['id']}/files")[0]["id"]
    file_path = f"performance-files/{file_id}/download"
    call(file_path, role="unknown", expected=401)
    check(call(file_path) == csv.encode(), "performance original requires authorization and matches input")
    audit = call(f"samples/{sid}/archive-status")
    check(audit["verified"] == 1 and audit["empty_archives"] == 1, "archive verification excludes empty records")
    data = dict(operator="demo", performance_file_id=file_id, format="chip_csv_v1", conditions={"K1": {"profile": "demo"}})
    preview = post("chip-test-imports/preview", **data)
    call("chip-test-imports", dict(data, expected_sha256="old"), role="write", expected=409)
    created = post("chip-test-imports", **data, expected_sha256=preview["sha256"])
    duplicate = post("chip-test-imports", **data, expected_sha256=preview["sha256"])
    results = call(f"chips/{cid}/results")
    check(preview["ready"] == created["inserted"] == duplicate["duplicate"] == len(results) == 1,
          "preview, hash conflict, atomic import and replay")
    report = post("research-reports", sample_ids=[sid], design="v1", condition_key="K1", channel="Q0",
                  metric_name="score", unit="au", source="chip", operator="demo", question="after",
                  required_kinds=["inline"], fab_parameter="dose", previous_id=first["id"])
    check(report["result"]["counts"]["included"] == 1 and call(f"research-reports/{first['id']}") == first
          and call("research-reports")[0]["id"] == report["id"], "chip report reuses evidence and keeps stage history")
    check(call(f"samples/{sid}/delete-preview")["report_ids"] == [first["id"], report["id"]]
          and call(f"performance-datasets/{perf['id']}/delete-preview")["report_ids"] == [report["id"]],
          "sample and dataset previews list only dependent reports")
    path = f"test-data/{value['id']}"
    impact = call(path + "/delete-preview")
    call(path, method="DELETE", role="delete", expected=409)
    call(path, method="DELETE", role="delete", digest=impact["impact_digest"])
    call(f"research-reports/{report['id']}", expected=404)
    check(impact["report_ids"] == [first["id"], report["id"]] and len(call(f"chips/{cid}/results")) == 1,
          "preview accounts for stage and chip reports, deletion preserves unrelated results")
    sample = call("samples?query=LAB")[0]
    updated_sample = call(f"samples/{sid}", dict(sample, owner="line-team", status="测试中"),
                          role="write", method="PUT")
    matches = call("samples?" + urllib.parse.urlencode({"query": "line-team", "status": "测试中"}))
    check(updated_sample["sample_uid"] == sample["sample_uid"] and [s["id"] for s in matches] == [sid],
          "sample update retains UID and combines owner and status filters")
    for endpoint in ("research-history"+scope, "measurements"+scope, "project-handoff", "chips"+scope,
                     "research-reports", f"samples/{sid}/archive-status", f"samples/{sid}/delete-preview"):
        call(endpoint, role="unknown", expected=401)
        call(endpoint, role="read")
    for endpoint in ("spatial", "research-history", "research-reports", "chips",
                     "chip-test-imports/preview", "chip-test-imports", "process-records"):
        call(endpoint, {}, role="unknown", expected=401)
        call(endpoint, {}, role="read", expected=403)
    passes.append("viewer, writer and anonymous research role boundaries")
    for endpoint in ("sample-flow", "layout-library", f"chips/{cid}/results"):
        call(endpoint, role="unknown", expected=401)
        call(endpoint, {}, expected=403)
    layout_definition = post("layout-library", operator="lab", version="L2", origin="0", orientation="XY",
                             unit="um", sites=[dict(layer="L", name="P", x=1, y=0)])
    check(call("layout-library")[0] == layout_definition, "layout library before sample binding")
    call("sample-flow", {}, role="unknown", expected=401)
    flow = call("sample-flow" + scope)
    method = post("research-history", **fields, name="Inspect", action="method",
                  expected_revision=0, instruction="demo", parameters={"CD":{"value":0,"unit":"nm"}})
    custom = dict(step_name="Inspect", layer_name="L", form_kind="custom", method_id=method["id"],
                  parameters=method["parameters"], chip_ids=[cid])
    edit = dict(**fields, expected_revision=flow["revision"], reason="demo", steps=[custom,custom])
    updated = post("sample-flow", **edit)
    call("sample-flow", edit, role="write", expected=409)
    start, next_step = updated["route"]["steps"]
    submit = dict(**fields, stage="Inspect", sample_step_id=start["id"], layer_name="L",
                  status="submitted", details={"parameters":custom["parameters"]}, flow_revision=updated["revision"])
    record = post("process-records", **submit)
    check(post("process-records", **submit)["id"] == record["id"] and
          call("sample-flow"+scope)["route"]["current_sample_step_id"] == next_step["id"],
          "custom flow submission idempotent, stale reorder refused")
    revised = post("sample-flow", **fields, action="backfill_time", sample_step_id=start["id"],
                   reason="timestamp", expected_revision=call("sample-flow"+scope)["revision"],
                   performed_at="2026-04-01T00:00:00Z")
    check(len(revised["revisions"]) == 2, "sample flow time supplement is revisioned")
    value = post("test-data", **fields, test_name="demo", metric_name="Q", numeric_value=0, unit="1")
    link = dict(**fields, source="manual", source_row_id=value["id"], channel="1", device_id="D",
                condition_key="K2", conditions={"K2":{"setting":"demo"}}, run_uid="R2", status="valid",
                tested_at="2026-04-02T00:00:00Z")
    call(f"chips/{cid}/results", link, role="write", expected=400)
    added = post(f"chips/{cid}/results", **link, channel_ref="setup")
    check(added["value"] == 0 and added["test_data_id"] == value["id"], "link existing measurement with channel evidence")
    request = dict(**fields, action="metric", name="Q", unit="1", definition="demo", reason="initial", expected_revision=0)
    post("research-history", **request)
    call("research-history", request, role="write", expected=409)
    check(call("research-history"+scope)["metrics"][0]["definition"] == "demo", "metric definition version checks")


def run() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--server", default=None, help="path to server entrypoint")
    parser.add_argument("--port", type=int, default=None, help="fixed port (default: random free port)")
    args = parser.parse_args()

    entrypoint = find_entrypoint(args.server)
    port = args.port or free_port()

    failures: list[str] = []
    passes: list[str] = []

    # In-process migration check (no server needed): AC-006 legacy-duplicate
    # renumber + unique index.
    mig_passes, mig_failures = check_legacy_duplicate_migration()
    passes.extend(mig_passes)
    failures.extend(mig_failures)

    # 004 Phase 1: the measurements read model (in-process; no server needed).
    mv_passes, mv_failures = check_measurements_view()
    passes.extend(mv_passes)
    failures.extend(mv_failures)

    # 004 Phase 2a: the artifacts read model (in-process; no server needed).
    av_passes, av_failures = check_artifacts_view()
    passes.extend(av_passes)
    failures.extend(av_failures)

    with tempfile.TemporaryDirectory(prefix="sqcclims-smoke-") as tmp:
        with smoke_server(entrypoint, port, tmp, auth=False) as base:
            # 1) Read endpoints --------------------------------------------
            for path in READ_ENDPOINTS:
                try:
                    status, body = http_get(base + path)
                    json.loads(body)  # must be valid JSON
                    if status == 200:
                        passes.append(f"GET {path} -> 200")
                    else:
                        failures.append(f"GET {path} -> {status} (expected 200)")
                except Exception as exc:  # noqa: BLE001 - report any failure
                    failures.append(f"GET {path} raised {type(exc).__name__}: {exc}")

            # 2) Create round-trip: a sample -------------------------------
            created_id = None
            try:
                payload = {
                    "sample_code": "SMOKE",
                    "name": "smoke-sample",
                    "category": "test",
                    "batch": "B1",
                }
                status, body = http_post(base + "/api/samples", payload)
                if status in (200, 201):
                    created = json.loads(body)
                    created_id = created.get("id")
                    passes.append(f"POST /api/samples -> {status}")
                else:
                    failures.append(f"POST /api/samples -> {status} (expected 200/201)")
            except Exception as exc:  # noqa: BLE001
                failures.append(f"POST /api/samples raised {type(exc).__name__}: {exc}")

            # 3) Verify the sample is listed -------------------------------
            try:
                status, body = http_get(base + "/api/samples")
                rows = json.loads(body)
                count = len(rows) if isinstance(rows, list) else len(rows.get("items", []))
                if count >= 1:
                    passes.append("GET /api/samples reflects created sample")
                else:
                    failures.append("created sample not reflected in /api/samples list")
            except Exception as exc:  # noqa: BLE001
                failures.append(f"sample readback raised {type(exc).__name__}: {exc}")

            # 3b) 004 Phase 1: Analysis (/api/process) reads the measurements view.
            # Require both sources in the persisted result, not just a count key.
            if created_id is not None:
                try:
                    http_post(base + "/api/test-data", {
                        "sample_id": created_id, "test_name": "resistance",
                        "metric_name": "Rs", "numeric_value": "12.5", "unit": "ohm",
                    })
                    _, raw = http_post(base + "/api/raw-data", {
                        "sample_id": created_id, "raw_data_name": "smoke", "data_type": "resistance",
                    })
                    http_post(base + "/api/parsed-data/mock", {
                        "raw_data_id": json.loads(raw)["id"], "records": [{"numeric_value": 25}],
                    })
                    status, body = http_post(base + "/api/process", {
                        "method": "stats", "sample_id": created_id,
                    })
                    result_row = json.loads(body)
                    result = json.loads(result_row.get("result_json", "{}"))
                    groups = {g["metric_name"]: g["mean"] for g in result.get("groups", [])}
                    if (status in (200, 201) and result.get("source_count") == 2
                            and groups == {"Rs": 12.5, "resistance": 25}):
                        passes.append("POST /api/process includes both manual and parsed measurements")
                    else:
                        failures.append(f"/api/process view-backed path -> {status} / {result}")
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"/api/process check raised {type(exc).__name__}: {exc}")

            # 4) Cascade-preview endpoint ----------------------------------
            if created_id is not None:
                try:
                    status, body = http_get(base + f"/api/samples/{created_id}/delete-preview")
                    preview = json.loads(body)
                    if status == 200 and "files_total" in preview and "parsed_records" in preview:
                        passes.append("GET /api/samples/{id}/delete-preview -> 200 with counts")
                    else:
                        failures.append(f"delete-preview -> {status} / unexpected body {preview}")
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"delete-preview raised {type(exc).__name__}: {exc}")

            # 5) Delete round-trip (exercises backup + file cleanup + audit)
            if created_id is not None:
                try:
                    status, body = http_delete(base + f"/api/samples/{created_id}")
                    if status in (200, 204):
                        passes.append(f"DELETE /api/samples/{{id}} -> {status}")
                        # confirm it is gone from the list
                        _, lb = http_get(base + "/api/samples")
                        rows = json.loads(lb)
                        items = rows if isinstance(rows, list) else rows.get("items", [])
                        if not any(r.get("id") == created_id for r in items):
                            passes.append("deleted sample no longer listed")
                        else:
                            failures.append("deleted sample still appears in list")
                    else:
                        failures.append(f"DELETE /api/samples/{{id}} -> {status} (expected 200/204)")
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"DELETE raised {type(exc).__name__}: {exc}")

            try:
                check_test_data_identity(base, passes, failures)
            except Exception as exc:
                failures.append(f"test data identity check raised {type(exc).__name__}: {exc}")

            try:
                check_reparse_and_recovery(base, Path(tmp), passes, failures)
            except Exception as exc:
                failures.append(f"reparse and recovery check raised {type(exc).__name__}: {exc}")

            # Run after any route tests that need the unmodified JJtest template.
            try:
                check_template_checkpoint(base, passes, failures)
            except Exception as exc:
                failures.append(f"template checkpoint check raised {type(exc).__name__}: {exc}")

            # 6) Concurrency case (003-concurrency-safety AC-001/002/003) ---
            # Fire N simultaneous POST /api/samples with distinct identities;
            # assert every response is 2xx (zero 500s/503s) and every returned
            # sample_uid is DISTINCT. Exercises busy_timeout + BEGIN IMMEDIATE +
            # the UID-collision retry loop and the unique index.
            try:
                n = 10

                def create_one(i):
                    payload = {
                        "sample_code": "CONC",
                        "name": "conc-sample",
                        "category": "test",
                        "batch": f"C{i:03d}",  # distinct -> distinct display code
                    }
                    return http_post_status(base + "/api/samples", payload)

                with ThreadPoolExecutor(max_workers=n) as pool:
                    results = list(pool.map(create_one, range(n)))

                statuses = [s for s, _ in results]
                bad = [s for s in statuses if s not in (200, 201)]
                uids = []
                for s, b in results:
                    if s in (200, 201):
                        try:
                            uids.append(json.loads(b).get("sample_uid"))
                        except Exception:  # noqa: BLE001
                            pass

                if bad:
                    failures.append(
                        f"concurrent POST /api/samples: {len(bad)}/{n} non-2xx "
                        f"(statuses={statuses})"
                    )
                else:
                    passes.append(f"concurrent POST /api/samples: all {n} -> 2xx")

                if len(uids) == n and len(set(uids)) == n and all(uids):
                    passes.append(f"concurrent creates yielded {n} DISTINCT sample_uids")
                else:
                    failures.append(
                        f"concurrent sample_uids not all-distinct/present: "
                        f"{len(set(uids))} distinct of {len(uids)} (n={n})"
                    )
            except Exception as exc:  # noqa: BLE001
                failures.append(f"concurrency case raised {type(exc).__name__}: {exc}")

    with tempfile.TemporaryDirectory(prefix="sqcclims-mes-") as tmp:
        with smoke_server(entrypoint, args.port or free_port(), tmp, auth=True) as base:
            try:
                with closing(sqlite3.connect(Path(tmp) / "sample_testing.db")) as conn:
                    check_mes_steps(base, conn, Path(tmp), passes)
            except Exception as exc:  # noqa: BLE001
                failures.append(f"MES step identity: {type(exc).__name__}: {exc}")

            try:
                check_handoff_downloads(base, passes)
            except Exception as exc:
                failures.append(f"handoff downloads: {type(exc).__name__}: {exc}")

            try:
                check_research(base, passes)
            except Exception as exc:
                failures.append(f"research: {type(exc).__name__}: {exc}")

    # Report -----------------------------------------------------------------
    print("\n=== SMOKE RESULTS ===")
    for p in passes:
        print(f"  PASS  {p}")
    for f in failures:
        print(f"  FAIL  {f}")
    print(f"\n{len(passes)} passed, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(run())
