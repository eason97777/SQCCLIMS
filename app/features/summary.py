
from app.db import db_session
from app.features.processing import ACTIVE_BATCHES_SQL, fetch_processing_source
from app.validation import row_dict, rows_dict


def get_summary():
    with db_session() as conn:
        conn.execute("BEGIN")
        counts = dict(conn.execute("""
            SELECT (SELECT COUNT(*) FROM chips) AS chip_count,
                   (SELECT COUNT(*) FROM chip_runs) AS chip_run_count,
                   (SELECT COUNT(*) FROM chip_results) AS chip_result_count,
                   (SELECT COUNT(*) FROM research_reports) AS research_report_count,
                   (SELECT COUNT(*) FROM raw_data_files) + (SELECT COUNT(*) FROM characterization_files)
                      + (SELECT COUNT(*) FROM performance_dataset_files) AS original_count
        """).fetchone())
        counts["last_report"] = row_dict(conn.execute("""
            SELECT id, question, json_extract(result_json,'$.counts.candidates') AS candidates,
                   json_extract(result_json,'$.counts.included') AS included,
                   json_extract(request_json,'$.sample_ids[0]') AS sample_id
            FROM research_reports ORDER BY id DESC LIMIT 1""").fetchone())
        sample_count = conn.execute("SELECT COUNT(*) AS count FROM samples").fetchone()["count"]
        data_count = conn.execute("SELECT COUNT(*) AS count FROM test_data").fetchone()["count"]
        result_count = conn.execute("SELECT COUNT(*) AS count FROM processing_results").fetchone()["count"]
        metric_count = conn.execute("SELECT COUNT(DISTINCT metric_name) AS count FROM test_data").fetchone()["count"]
        counts["measurement_counts"] = fetch_processing_source(conn, counts_only=True)
        status_counts = rows_dict(
            conn.execute(
                """
                SELECT status, COUNT(*) AS count
                FROM samples
                GROUP BY status
                ORDER BY count DESC, status
                """
            ).fetchall()
        )
        recent_data = rows_dict(
            conn.execute(
                """
                SELECT td.id, td.test_name, td.metric_name, td.numeric_value, td.unit,
                       td.measured_at, s.sample_uid, s.sample_display_code, s.sample_code, s.name AS sample_name
                FROM test_data td
                JOIN samples s ON s.id = td.sample_id
                ORDER BY td.measured_at DESC, td.id DESC
                LIMIT 8
                """
            ).fetchall()
        )
        latest_result = row_dict(
            conn.execute(
                """
                SELECT id, job_name, method, created_at
                FROM processing_results
                ORDER BY created_at DESC, id DESC
                LIMIT 1
                """
            ).fetchone()
        )
    return {
        **counts,
        "sample_count": sample_count,
        "data_count": data_count,
        "result_count": result_count,
        "metric_count": metric_count,
        "status_counts": status_counts,
        "recent_data": recent_data,
        "latest_result": latest_result,
    }


def get_project_handoff():
    """Aggregate each source before joining so unrelated records never multiply."""
    with db_session() as conn:
        return rows_dict(conn.execute(
            f"""
            {ACTIVE_BATCHES_SQL}, process AS (
                SELECT r.sample_id,
                       SUM(r.status = 'draft') AS draft_count,
                       SUM(r.status = 'submitted' AND l.completion IS 1) AS linked_count,
                       SUM(r.status = 'submitted' AND l.completion IS NOT 1) AS unlinked_count
                FROM process_records r
                LEFT JOIN mes_record_links l ON l.process_record_id = r.id
                GROUP BY r.sample_id
            ), raw AS (
                SELECT d.sample_id, COUNT(DISTINCT d.id) AS raw_count, COUNT(f.id) AS raw_file_count
                FROM raw_data d
                LEFT JOIN raw_data_files f ON f.raw_data_id = d.id
                GROUP BY d.sample_id
            ), characterization AS (
                SELECT sample_id, COUNT(*) AS file_count FROM characterization_files GROUP BY sample_id
            ), manual AS (
                SELECT sample_id, COUNT(*) AS row_count FROM test_data GROUP BY sample_id
            ), performance AS (
                SELECT sample_id, COUNT(*) AS dataset_count FROM performance_datasets GROUP BY sample_id
            )
            SELECT s.id AS sample_id, s.sample_code, s.sample_uid, s.sample_display_code,
                   s.name, s.category, s.batch,
                   COALESCE((SELECT batch_ref FROM research_profiles WHERE sample_id=s.id
                             ORDER BY revision DESC LIMIT 1), '') AS batch_ref,
                   (SELECT COUNT(*) FROM research_steps WHERE sample_id=s.id) AS research_step_count,
                   (SELECT COUNT(*) FROM wafer_maps WHERE sample_id=s.id) AS map_count,
                   (SELECT COUNT(*) FROM chips WHERE sample_id=s.id) AS chip_count,
                   (SELECT COUNT(*) FROM chip_runs r JOIN chips c ON c.id=r.chip_id
                    WHERE c.sample_id=s.id) AS run_count,
                   (SELECT COUNT(*) FROM observations o
                    LEFT JOIN parsed_records pr ON pr.id=o.parsed_record_id
                    LEFT JOIN active a ON a.id=pr.parsed_data_id AND a.sample_id=pr.sample_id
                    WHERE o.sample_id=s.id AND o.state<>'withdrawn'
                    AND (o.state='pending' OR (pr.id IS NOT NULL AND (a.file_id IS NULL OR a.id<>a.latest_id)))
                    AND o.revision=(SELECT MAX(v.revision) FROM observations v WHERE v.link_uid=o.link_uid))
                    AS pending_count,
                   COALESCE(process.draft_count, 0) AS draft_count,
                   COALESCE(process.linked_count, 0) AS linked_count,
                   COALESCE(process.unlinked_count, 0) AS unlinked_count,
                   COALESCE(raw.raw_count, 0) AS raw_count,
                   COALESCE(raw.raw_file_count, 0) AS raw_file_count,
                   COALESCE(characterization.file_count, 0) AS characterization_count,
                   COALESCE(manual.row_count, 0) AS manual_count,
                   COALESCE(performance.dataset_count, 0) AS performance_count
            FROM samples s
            LEFT JOIN process ON process.sample_id = s.id
            LEFT JOIN raw ON raw.sample_id = s.id
            LEFT JOIN characterization ON characterization.sample_id = s.id
            LEFT JOIN manual ON manual.sample_id = s.id
            LEFT JOIN performance ON performance.sample_id = s.id
            ORDER BY s.sample_code, s.batch, s.id
            """
        ).fetchall())


def archive_status(sample_id):
    """Verify existing originals on demand. Never treat an empty folder as verified."""
    from app.archive import verify_archived_uploads
    from app.errors import ConflictError
    from app.storage import resolve_data_path

    with db_session() as conn:
        if not conn.execute("SELECT 1 FROM samples WHERE id=?", (sample_id,)).fetchone():
            raise LookupError("找不到样品")
        sources = conn.execute("""
            SELECT 'raw_data' AS source,f.id,f.original_filename,f.file_path AS path
              FROM raw_data_files f JOIN raw_data r ON r.id=f.raw_data_id WHERE r.sample_id=?
            UNION ALL SELECT 'performance',f.id,f.original_filename,f.storage_path
              FROM performance_dataset_files f JOIN performance_datasets d ON d.id=f.dataset_id WHERE d.sample_id=?
            UNION ALL SELECT 'characterization',id,original_filename,storage_path
              FROM characterization_files WHERE sample_id=?""", (sample_id,)*3).fetchall()
        empty = conn.execute("""
            SELECT (SELECT COUNT(*) FROM raw_data r WHERE sample_id=? AND NOT EXISTS
                        (SELECT 1 FROM raw_data_files WHERE raw_data_id=r.id))
                 + (SELECT COUNT(*) FROM characterization_collections c WHERE sample_id=? AND NOT EXISTS
                        (SELECT 1 FROM characterization_files WHERE collection_id=c.id))
                 + (SELECT COUNT(*) FROM performance_datasets d WHERE sample_id=? AND NOT EXISTS
                        (SELECT 1 FROM performance_dataset_files WHERE dataset_id=d.id))""", (sample_id,)*3).fetchone()[0]
    failures = []
    for row in sources:
        try:
            verify_archived_uploads([resolve_data_path(row["path"])])
        except (ConflictError, OSError, ValueError):
            failures.append({"source": row["source"], "id": row["id"], "name": row["original_filename"]})
    return {"live_files": len(sources), "empty_archives": empty,
            "verified": len(sources) - len(failures), "failures": failures}
