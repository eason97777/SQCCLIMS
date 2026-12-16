"""Centralized deletion helpers (Data_Flow.md "Deletion & Data-Safety Policy").

The DB cascade removes child *rows* but cannot touch files on disk, so file
cleanup is centralized here (Principle 2): collect an entity's file paths (and
its descendants') BEFORE the row delete, then remove them from the live store
AFTER the row delete succeeds. The append-only archive (Principle 4) must
be verified before removing live files.

This module also provides read-only cascade-preview helpers (Principle 3) that
report a delete's blast radius without deleting anything.

Paths are read from ``app.config`` at call time.
"""
import app.config as config
from app.archive import verify_archived_uploads
from app.backup import backup_database
from app.errors import ConflictError
from app.storage import output_paths_from_job_output, resolve_data_path


def require_delete_checkpoint(upload_paths=()):
    """Caller holds BEGIN IMMEDIATE. The backup reads the committed DB via a separate connection."""
    verify_archived_uploads(upload_paths)
    if not backup_database():
        raise ConflictError("未能生成可用的数据库备份，已取消删除。请检查备份目录和可用空间。")


def _live_store_roots():
    return (config.UPLOAD_DIR.resolve(), config.OUTPUT_DIR.resolve())


def _is_under_live_store(target):
    return any(root in target.resolve().parents for root in _live_store_roots())


def collect_sample_file_paths(conn, sample_id):
    """Return (uploads, generated outputs) as resolved paths for the sample and its
    descendants (raw data files, characterization files, performance dataset
    files, and parsed-data generated outputs)."""
    storage_values = []

    for row in conn.execute(
        """
        SELECT rdf.file_path AS storage
        FROM raw_data_files rdf
        JOIN raw_data rd ON rd.id = rdf.raw_data_id
        WHERE rd.sample_id = ?
        """,
        (sample_id,),
    ).fetchall():
        storage_values.append(row["storage"])

    for row in conn.execute(
        "SELECT storage_path AS storage FROM characterization_files WHERE sample_id = ?",
        (sample_id,),
    ).fetchall():
        storage_values.append(row["storage"])

    for row in conn.execute(
        """
        SELECT pdf.storage_path AS storage
        FROM performance_dataset_files pdf
        JOIN performance_datasets pd ON pd.id = pdf.dataset_id
        WHERE pd.sample_id = ?
        """,
        (sample_id,),
    ).fetchall():
        storage_values.append(row["storage"])

    # Only uploaded originals require archived copies. Generated charts
    # and reports have separate cleanup and must not be treated as uploads.
    uploads = [resolve_data_path(v) for v in storage_values]
    storage_values = []

    for row in conn.execute(
        """
        SELECT output_file_path AS storage
        FROM parsed_data
        WHERE sample_id = ? AND output_file_path != ''
        """,
        (sample_id,),
    ).fetchall():
        storage_values.append(row["storage"])

    paths = []
    for value in storage_values:
        if not value:
            continue
        paths.append(resolve_data_path(value))
    return uploads, paths


def collect_job_output_paths(job_rows):
    """Return resolved live-store paths for the visualization outputs referenced
    by the given ``processing_jobs`` rows (each must expose ``output_json``).
    Mirrors the extraction used by ``delete_output_files_for_jobs`` so sample /
    raw-data deletes don't orphan generated chart/report files."""
    paths = []
    seen = set()
    for job in job_rows:
        for raw_path in output_paths_from_job_output(job["output_json"]):
            target = resolve_data_path(raw_path)
            if target in seen:
                continue
            seen.add(target)
            paths.append(target)
    return paths


def collect_sample_job_output_paths(conn, sample_id):
    """Return resolved live-store paths for visualization outputs owned by the
    sample's ``processing_jobs`` rows."""
    job_rows = conn.execute(
        "SELECT output_json FROM processing_jobs WHERE sample_id = ?",
        (sample_id,),
    ).fetchall()
    return collect_job_output_paths(job_rows)


def remove_files(paths):
    """Unlink each existing path, guarded by root confinement: only paths under
    the upload/output dirs are removed."""
    removed = 0
    for target in paths:
        resolved = target if hasattr(target, "is_file") else resolve_data_path(target)
        if not _is_under_live_store(resolved):
            continue
        if resolved.is_file():
            resolved.unlink(missing_ok=True)
            removed += 1
    return removed


def _count(conn, sql, args):
    return conn.execute(sql, args).fetchone()["count"]


def sample_delete_preview(sample_id):
    from app.db import db_session

    with db_session() as conn:
        conn.execute("BEGIN")
        sample = conn.execute(
            "SELECT id, sample_display_code FROM samples WHERE id = ?",
            (sample_id,),
        ).fetchone()
        if sample is None:
            raise LookupError("sample not found")

        uploads, outputs = collect_sample_file_paths(conn, sample_id)
        files_total = len(uploads) + len(outputs)
        return {
            **_research_impact(conn, "samples", sample_id),
            "sample_display_code": sample["sample_display_code"],
            "test_data": _count(
                conn, "SELECT COUNT(*) AS count FROM test_data WHERE sample_id = ?", (sample_id,)
            ),
            "process_records": _count(
                conn, "SELECT COUNT(*) AS count FROM process_records WHERE sample_id = ?", (sample_id,)
            ),
            "mes_record_links": _count(
                conn,
                """SELECT COUNT(*) AS count FROM mes_record_links l
                   JOIN process_records p ON p.id = l.process_record_id
                   WHERE p.sample_id = ?""",
                (sample_id,),
            ),
            "raw_data": _count(
                conn, "SELECT COUNT(*) AS count FROM raw_data WHERE sample_id = ?", (sample_id,)
            ),
            "raw_data_files": _count(
                conn,
                """
                SELECT COUNT(*) AS count
                FROM raw_data_files rdf
                JOIN raw_data rd ON rd.id = rdf.raw_data_id
                WHERE rd.sample_id = ?
                """,
                (sample_id,),
            ),
            "parsed_data": _count(
                conn, "SELECT COUNT(*) AS count FROM parsed_data WHERE sample_id = ?", (sample_id,)
            ),
            "parsed_records": _count(
                conn, "SELECT COUNT(*) AS count FROM parsed_records WHERE sample_id = ?", (sample_id,)
            ),
            "characterization_files": _count(
                conn, "SELECT COUNT(*) AS count FROM characterization_files WHERE sample_id = ?", (sample_id,)
            ),
            "performance_datasets": _count(
                conn, "SELECT COUNT(*) AS count FROM performance_datasets WHERE sample_id = ?", (sample_id,)
            ),
            "files_total": files_total,
        }


def raw_data_delete_preview(raw_data_id):
    from app.db import db_session

    with db_session() as conn:
        conn.execute("BEGIN")
        raw_data = conn.execute(
            "SELECT id, raw_data_code FROM raw_data WHERE id = ?",
            (raw_data_id,),
        ).fetchone()
        if raw_data is None:
            raise LookupError("raw data not found")

        file_rows = conn.execute(
            "SELECT file_path FROM raw_data_files WHERE raw_data_id = ?",
            (raw_data_id,),
        ).fetchall()
        output_rows = conn.execute(
            """
            SELECT output_file_path
            FROM parsed_data
            WHERE raw_data_id = ? AND output_file_path != ''
            """,
            (raw_data_id,),
        ).fetchall()

        paths = []
        for row in file_rows:
            if row["file_path"]:
                paths.append(resolve_data_path(row["file_path"]))
        for row in output_rows:
            if row["output_file_path"]:
                paths.append(resolve_data_path(row["output_file_path"]))
        files_total = sum(
            1 for p in paths if _is_under_live_store(p) and p.is_file()
        )

        return {
            **_research_impact(conn, "raw_data", raw_data_id),
            "raw_data_code": raw_data["raw_data_code"],
            "raw_data_files": len(file_rows),
            "parsed_data": _count(
                conn, "SELECT COUNT(*) AS count FROM parsed_data WHERE raw_data_id = ?", (raw_data_id,)
            ),
            "parsed_records": _count(
                conn, "SELECT COUNT(*) AS count FROM parsed_records WHERE raw_data_id = ?", (raw_data_id,)
            ),
            "files_total": files_total,
        }


def performance_dataset_delete_preview(dataset_id):
    """Read-only cascade preview for a performance dataset delete. Does not
    delete anything. ``files`` is the number of dataset files that will be
    removed."""
    from app.db import db_session

    with db_session() as conn:
        conn.execute("BEGIN")
        dataset = conn.execute(
            "SELECT id, dataset_name FROM performance_datasets WHERE id = ?",
            (dataset_id,),
        ).fetchone()
        if dataset is None:
            raise LookupError("performance dataset not found")

        files = _count(
            conn,
            "SELECT COUNT(*) AS count FROM performance_dataset_files WHERE dataset_id = ?",
            (dataset_id,),
        )
        return {
            **_research_impact(conn, "performance_datasets", dataset_id),
            "dataset_name": dataset["dataset_name"],
            "files": files,
        }


def raw_data_file_delete_preview(file_id):
    """Read-only cascade preview for a single raw-data-file delete. Does not
    delete anything. Reports what ``delete_raw_data_file`` would cascade-remove
    for the file's parent raw_data (parsed_data, parsed_records, and files on
    disk: the source file plus the parent's visualization outputs)."""
    from app.db import db_session

    with db_session() as conn:
        conn.execute("BEGIN")
        file_record = conn.execute(
            "SELECT id, raw_data_id, original_filename, file_path FROM raw_data_files WHERE id = ?",
            (file_id,),
        ).fetchone()
        if file_record is None:
            raise LookupError("raw data file not found")
        raw_data_id = file_record["raw_data_id"]

        paths = []
        if file_record["file_path"]:
            paths.append(resolve_data_path(file_record["file_path"]))

        job_rows = conn.execute(
            "SELECT output_json FROM processing_jobs WHERE raw_data_id = ?",
            (raw_data_id,),
        ).fetchall()
        paths.extend(collect_job_output_paths(job_rows))

        files_total = sum(
            1 for p in paths if _is_under_live_store(p) and p.is_file()
        )
        return {
            **_research_impact(conn, "raw_data_files", file_id),
            "original_filename": file_record["original_filename"],
            "parsed_data": _count(
                conn, "SELECT COUNT(*) AS count FROM parsed_data WHERE raw_data_id = ?", (raw_data_id,)
            ),
            "parsed_records": _count(
                conn, "SELECT COUNT(*) AS count FROM parsed_records WHERE raw_data_id = ?", (raw_data_id,)
            ),
            "files_total": files_total,
        }


def research_preview(entity, key):
    from app.db import db_session
    with db_session() as conn:
        conn.execute("BEGIN")
        return _research_impact(conn, entity, key)


def _research_impact(conn, entity, key):
    """Match immutable input identities, including withdrawn revisions and excluded candidates."""
    import hashlib
    import json

    if entity not in {"samples", "raw_data", "raw_data_files", "performance_datasets",
                      "characterization_files", "test_data"}:
        raise ValueError("未知删除对象")
    row = conn.execute(f"SELECT * FROM {entity} WHERE id=?", (key,)).fetchone()
    if not row:
        raise LookupError("找不到删除对象")
    affected = {}
    raw_id = None
    if entity in ("raw_data", "raw_data_files"):
        raw_id = key if entity == "raw_data" else row["raw_data_id"]
        obs = conn.execute("""SELECT * FROM observations WHERE parsed_record_id IN
                              (SELECT r.id FROM parsed_records r JOIN parsed_data p ON p.id=r.parsed_data_id WHERE p.raw_data_id=?)""", (raw_id,))
    elif entity == "samples":
        for table in ("chips", "research_steps", "research_profiles", "research_plans", "mes_flow_revisions", "wafer_maps"):
            affected[table] = [r[0] for r in conn.execute(
                f"SELECT id FROM {table} WHERE sample_id=? ORDER BY id", (key,))]
        for table, parent, fk in (("chip_runs", "chips", "chip_id"), ("chip_revisions", "chips", "chip_id"),
                                  ("map_sites", "wafer_maps", "map_id")):
            affected[table] = [r[0] for r in conn.execute(
                f"SELECT id FROM {table} WHERE {fk} IN (SELECT id FROM {parent} WHERE sample_id=?) ORDER BY id",
                (key,))]
        obs = conn.execute("SELECT * FROM observations WHERE sample_id=? OR source_sample_id=?", (key, key))
    elif entity == "test_data":
        obs = conn.execute("SELECT * FROM observations WHERE test_data_id=?", (key,))
    elif entity == "characterization_files":
        obs = conn.execute("SELECT * FROM observations WHERE characterization_file_id=?", (key,))
    else:
        obs = []
    links = list(obs)
    samples = {n for r in links for n in (r["sample_id"], r["source_sample_id"])}
    if entity == "samples":
        relations = conn.execute("""SELECT id,sample_id,related_id FROM sample_relations
                                 WHERE sample_id=? OR related_id=? ORDER BY id""", (key,key)).fetchall()
        samples.update(n for r in relations for n in (r["sample_id"],r["related_id"]))
        affected["sample_relations"] = [r["id"] for r in relations]
    obs_ids = {r["id"] for r in links}
    affected["observations"] = sorted(obs_ids)
    result_ids, orphan_runs = _result_impact(conn, entity, key, raw_id)
    affected["chip_results"] = sorted(result_ids)
    if result_ids:
        affected["chip_result_revisions"] = [r["id"] for r in conn.execute(
            "SELECT id,result_id FROM chip_result_revisions ORDER BY id") if r["result_id"] in result_ids]
    if entity != "samples":
        affected["chip_runs"] = sorted(orphan_runs)

    def depends(item):
        if entity == "test_data" and item["key"] == f"manual:{key}":
            return True
        if raw_id and item.get("raw_data_id") == raw_id:
            return True
        if item.get("link_uid") and item["id"] in obs_ids:
            return True
        return (any(e["id"] in obs_ids for e in item.get("evidence", []))
                or any(c["id"] in result_ids for c in item.get("candidates", [])))

    report_ids = []
    for r in conn.execute("SELECT id,result_json FROM research_reports ORDER BY id"):
        snapshot = json.loads(r["result_json"])
        participants = {s["id"] for s in snapshot["samples"]}
        if (entity == "samples" and key in participants) or any(depends(i) for i in snapshot["rows"]):
            report_ids.append(r["id"])
            samples.update(participants)
    affected["research_reports"] = report_ids
    batches = {r[0] for r in conn.execute("SELECT id FROM parsed_data WHERE raw_data_id=?", (raw_id,))} if raw_id else set()
    processing_ids = []
    for r in conn.execute("SELECT id,sample_id,result_json FROM processing_results ORDER BY id"):
        saved = json.loads(r["result_json"])
        scope = saved.get("source_samples", [])
        if ((entity == "samples" and (r["sample_id"] == key or key in scope))
                or (entity == "test_data" and key in saved.get("manual_ids", []))
                or batches.intersection(saved.get("parsed_data_ids", []))):
            processing_ids.append(r["id"])
            samples.update(scope)
    affected["processing_results"] = processing_ids
    counts = {k: len(v) for k, v in affected.items() if v}
    if counts:
        sid = key if entity == "samples" else row["sample_id"] if entity != "raw_data_files" else None
        if sid:
            samples.add(sid)
    # Freeze the original cascade as well as research dependencies. Counting alone
    # cannot distinguish two different records replacing each other.
    original = {}
    if entity == "samples":
        for table in ("test_data", "raw_data", "process_records", "performance_datasets",
                      "characterization_files", "characterization_collections", "processing_jobs",
                      "parsed_data", "mes_sample_routes", "mes_sample_steps", "mes_step_events"):
            original[table] = [r[0] for r in conn.execute(
                f"SELECT id FROM {table} WHERE sample_id=? ORDER BY id", (key,))]
        original["raw_files"] = [r[0] for r in conn.execute("""SELECT id FROM raw_data_files
            WHERE raw_data_id IN (SELECT id FROM raw_data WHERE sample_id=?) ORDER BY id""", (key,))]
        original["performance_files"] = [r[0] for r in conn.execute("""SELECT id FROM performance_dataset_files
            WHERE dataset_id IN (SELECT id FROM performance_datasets WHERE sample_id=?) ORDER BY id""", (key,))]
    if raw_id:
        for table in ("processing_jobs", "raw_data_files", "parsed_data"):
            original[table] = [r[0] for r in conn.execute(
                f"SELECT id FROM {table} WHERE raw_data_id=? ORDER BY id", (raw_id,))]
    if entity == "performance_datasets":
        original["files"] = [r[0] for r in conn.execute(
            "SELECT id FROM performance_dataset_files WHERE dataset_id=? ORDER BY id", (key,))]
    payload = json.dumps([entity, key, dict(row), affected, original], sort_keys=True)
    return {"processing_ids": processing_ids, "affected_counts": counts, "sample_ids": sorted(samples), "report_ids": report_ids,
            "impact_digest": hashlib.sha256(payload.encode()).hexdigest() if counts or original else ""}


def clear_research_dependencies(conn, entity, key, expected):
    """Run inside the owner's locked transaction after backup, before parent cascade."""
    from app.db import record_deletion
    impact = _research_impact(conn, entity, key)
    if impact["impact_digest"] != (expected or ""):
        raise ConflictError("关联证据或报告范围未确认或已变化，请重新预览")
    for rid in impact["processing_ids"]:
        saved = conn.execute("SELECT * FROM processing_results WHERE id=?", (rid,)).fetchone()
        record_deletion(conn, "processing_results", saved)
        conn.execute("DELETE FROM processing_results WHERE id=?", (rid,))
    for rid in impact["report_ids"]:
        report = conn.execute("SELECT * FROM research_reports WHERE id=?", (rid,)).fetchone()
        record_deletion(conn, "research_reports", report)
        conn.execute("DELETE FROM research_reports WHERE id=?", (rid,))
    if entity != "samples" and impact["affected_counts"].get("chip_runs"):
        raw_id = conn.execute("SELECT raw_data_id FROM raw_data_files WHERE id=?", (key,)).fetchone()[0] if entity == "raw_data_files" else key
        for rid in _result_impact(conn, entity, key, raw_id)[1]:
            row = conn.execute("SELECT * FROM chip_runs WHERE id=?", (rid,)).fetchone()
            record_deletion(conn, "chip_runs", row)
            conn.execute("DELETE FROM chip_runs WHERE id=?", (rid,))


def _result_impact(conn, entity, key, raw_id):
    where = {
        "samples": "c.sample_id=?",
        "performance_datasets": "f.dataset_id=?",
        "test_data": "t.test_data_id=?",
        "raw_data": "p.raw_data_id=?",
        "raw_data_files": "p.raw_data_id=?",
    }.get(entity)
    if not where:
        return set(), set()
    rows = conn.execute(f"""SELECT t.id,t.run_id FROM chip_results t
        JOIN chip_runs r ON r.id=t.run_id JOIN chips c ON c.id=r.chip_id
        LEFT JOIN performance_dataset_files f ON f.id=t.performance_file_id
        LEFT JOIN parsed_records pr ON pr.id=t.parsed_record_id
        LEFT JOIN parsed_data p ON p.id=pr.parsed_data_id WHERE {where}""",
        (raw_id if entity in ("raw_data","raw_data_files") else key,)).fetchall()
    ids = {r["id"] for r in rows}
    runs = {r["run_id"] for r in rows}
    if entity != "samples":
        runs = {rid for rid in runs if all(row[0] in ids for row in
                conn.execute("SELECT id FROM chip_results WHERE run_id=?", (rid,)))}
    return ids, runs
