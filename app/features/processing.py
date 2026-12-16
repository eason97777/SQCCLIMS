import json
import math

from app.db import db_session
from app.features.samples import sample_exists
from app.validation import positive_id, now_iso, optional_text, parse_float, row_dict, rows_dict


ACTIVE_BATCHES_SQL = """
-- Only a verified file reference identifies a repeat parse. Never
-- deduplicate by numeric value, filename or file content alone.
WITH batches AS (
    SELECT p.id, p.raw_data_id, p.sample_id, p.parser_version, f.id AS file_id, f.sha256
    FROM parsed_data p
    JOIN raw_data d ON d.id=p.raw_data_id AND d.sample_id=p.sample_id
    LEFT JOIN raw_data_files f
      ON f.raw_data_id = p.raw_data_id
     AND f.id = CASE WHEN json_valid(p.summary_json)
                     THEN json_extract(p.summary_json, '$.source_file.file_id') END
    WHERE p.parsed_status = 'success'
), active AS (
    SELECT *, max(id) OVER (
        PARTITION BY sample_id, raw_data_id, file_id
    ) AS latest_id
    FROM batches
)
"""


def fetch_processing_source(conn, sample_id=None, metric_name=None, *, counts_only=False):
    where = ["(m.source = 'manual' OR (a.id IS NOT NULL AND (a.file_id IS NULL OR a.id = a.latest_id)))"]
    args = []
    if sample_id:
        where.append("m.sample_id = ?")
        args.append(sample_id)
    if metric_name:
        where.append("m.metric_name = ?")
        args.append(metric_name)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    sql = f"""
            {ACTIVE_BATCHES_SQL}
            SELECT
                a.id AS parsed_data_id,
                CASE WHEN pr.raw_data_id=a.raw_data_id THEN a.file_id END AS input_file_id,
                a.raw_data_id,
                a.parser_version, a.sha256,
                pr.record_index,
                m.source,
                CASE WHEN m.source='manual' THEN td.entry_source ELSE 'parsed' END AS entry_source,
                m.source_row_id,
                m.sample_id,
                m.metric_name,
                m.data_type,
                m.numeric_value,
                m.unit,
                CASE WHEN m.source = 'manual' THEN m.measured_at ELSE '' END AS measured_at,
                m.created_at,
                s.sample_uid,
                s.sample_display_code,
                s.sample_code,
                s.name AS sample_name
            FROM measurements m
            JOIN samples s ON s.id = m.sample_id
            LEFT JOIN test_data td ON m.source='manual' AND td.id=m.source_row_id
            LEFT JOIN parsed_records pr ON m.source = 'parsed' AND pr.id = m.source_row_id
            LEFT JOIN active a ON a.id = pr.parsed_data_id AND a.sample_id = m.sample_id
            {where_sql}
            """
    if counts_only:
        return dict(conn.execute(f"""
            SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE source='manual') AS manual,
                   COUNT(*) FILTER (WHERE source='parsed') AS parsed,
                   COUNT(*) FILTER (WHERE unit='') AS unit_unknown FROM ({sql})
        """, args).fetchone())
    return rows_dict(conn.execute(sql + " ORDER BY m.metric_name, m.measured_at, m.source, m.source_row_id", args))


def summarize_values(values):
    count = len(values)
    total = sum(values)
    mean = total / count
    sorted_values = sorted(values)
    if count % 2:
        median = sorted_values[count // 2]
    else:
        median = (sorted_values[count // 2 - 1] + sorted_values[count // 2]) / 2
    variance = sum((value - mean) ** 2 for value in values) / (count - 1) if count > 1 else 0.0
    sd = math.sqrt(variance)
    cv = sd / mean * 100 if mean else None
    return {
        "count": count,
        "min": min(values),
        "max": max(values),
        "mean": mean,
        "median": median,
        "stddev": sd,
        "cv_percent": cv,
    }

def run_stats(rows):
    groups = {}
    for row in rows:
        key = (row["metric_name"], row["unit"])
        groups.setdefault(key, []).append(row["numeric_value"])
    return {
        "type": "stats",
        "groups": [
            {"metric_name": metric, "unit": unit, **summarize_values(values)}
            for (metric, unit), values in sorted(groups.items())
        ],
    }

def run_qc(rows, parameters):
    metric_name = optional_text(parameters, "metric_name")
    lower = parse_float(parameters.get("lower_limit"), "lower_limit")
    upper = parse_float(parameters.get("upper_limit"), "upper_limit")
    source = [row for row in rows if not metric_name or row["metric_name"] == metric_name]
    if not source:
        return {"type": "qc", "count": 0, "passed": 0, "failed": 0, "failures": [], "limits": {}}

    if len({(r["metric_name"], r["unit"]) for r in source}) != 1 or not source[0]["unit"].strip():
        raise ValueError("质量判定需要单个指标和明确的同一单位")
    if lower is not None and upper is not None and lower > upper:
        raise ValueError("下限不能大于上限")
    values = [row["numeric_value"] for row in source]
    stats = summarize_values(values)
    if lower is None:
        lower = stats["mean"] - 3 * stats["stddev"]
    if upper is None:
        upper = stats["mean"] + 3 * stats["stddev"]

    failures = []
    for row in source:
        value = row["numeric_value"]
        if value < lower or value > upper:
            failures.append(
                {
                    "source": row["source"],
                    "source_row_id": row["source_row_id"],
                    "sample_uid": row["sample_uid"],
                    "sample_display_code": row["sample_display_code"],
                    "sample_code": row["sample_code"],
                    "sample_name": row["sample_name"],
                    "metric_name": row["metric_name"],
                    "value": value,
                    "unit": row["unit"],
                    "measured_at": row["measured_at"],
                    "status": "below" if value < lower else "above",
                }
            )

    passed = len(source) - len(failures)
    return {
        "type": "qc",
        "count": len(source),
        "passed": passed,
        "failed": len(failures),
        "pass_rate": passed / len(source) * 100,
        "limits": {"lower": lower, "upper": upper, "metric_name": metric_name or "全部指标"},
        "failures": failures,
    }

def run_normalize(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["metric_name"], row["unit"]), []).append(row)

    normalized = []
    for (metric_name, unit), metric_rows in sorted(groups.items()):
        values = [row["numeric_value"] for row in metric_rows]
        low = min(values)
        high = max(values)
        span = high - low
        for row in metric_rows:
            normalized.append(
                {
                    "source": row["source"],
                    "source_row_id": row["source_row_id"],
                    "sample_uid": row["sample_uid"],
                    "sample_display_code": row["sample_display_code"],
                    "sample_code": row["sample_code"],
                    "sample_name": row["sample_name"],
                    "metric_name": metric_name,
                    "unit": unit,
                    "raw_value": row["numeric_value"],
                    "normalized_value": 0.0 if span == 0 else (row["numeric_value"] - low) / span,
                    "measured_at": row["measured_at"],
                }
            )
    return {"type": "normalize", "points": normalized[:500], "count": len(normalized)}

def run_processing(payload):
    method = optional_text(payload, "method") or "stats"
    job_name = optional_text(payload, "job_name") or "未命名处理"
    parameters = payload.get("parameters") or {}
    if not isinstance(parameters, dict):
        raise ValueError("parameters must be an object")

    sample_id = payload.get("sample_id")
    if sample_id in ("", None):
        sample_id = None
    else:
        sample_id = positive_id(sample_id)

    metric_name = optional_text(parameters, "metric_name")

    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if sample_id and not sample_exists(conn, sample_id):
            raise ValueError("sample_id not found")
        rows = fetch_processing_source(conn, sample_id=sample_id, metric_name=metric_name)
        unit = optional_text(parameters, "unit")
        if unit:
            rows = [row for row in rows if row["unit"] == unit]
        if not rows:
            raise ValueError("no test data available for processing")

        if method == "stats":
            result = run_stats(rows)
        elif method == "qc":
            result = run_qc(rows, parameters)
        elif method == "normalize":
            result = run_normalize(rows)
        else:
            raise ValueError("unsupported processing method")

        result["source_samples"] = sorted({r["sample_id"] for r in rows})
        result["manual_ids"] = sorted({r["source_row_id"] for r in rows if r["source"] == "manual"})
        result["source_count"] = len(rows)
        result["parsed_data_ids"] = sorted({r["parsed_data_id"] for r in rows if r["source"] == "parsed"})
        result["unverified_batch_ids"] = sorted({
            r["parsed_data_id"] for r in rows if r["source"] == "parsed" and r["input_file_id"] is None
        })
        result["scope"] = {"sample_id": sample_id, "metric_name": metric_name or "", "unit": unit}

        cursor = conn.execute(
            """
            INSERT INTO processing_results (
                job_name, method, sample_id, parameters_json, result_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (job_name, method, sample_id, json.dumps(parameters, ensure_ascii=False), json.dumps(result, ensure_ascii=False), now_iso()),
        )
        return row_dict(
            conn.execute("SELECT * FROM processing_results WHERE id = ?", (cursor.lastrowid,)).fetchone()
        )

def get_processing_results():
    with db_session() as conn:
        return rows_dict(
            conn.execute(
                """
                SELECT pr.*, s.sample_uid, s.sample_display_code, s.sample_code, s.name AS sample_name
                FROM processing_results pr
                LEFT JOIN samples s ON s.id = pr.sample_id
                ORDER BY pr.created_at DESC, pr.id DESC
                LIMIT 100
                """
            ).fetchall()
        )


def get_measurements(query):
    """Use the same active batches and identities as numeric processing."""
    if any(len(v) != 1 for v in query.values()):
        raise ValueError("筛选条件不能重复")
    sid = query.get("sample_id", [""])[0]
    if sid and (not sid.isascii() or not sid.isdigit() or len(sid) > 19 or not 0 < int(sid) < 2**63):
        raise ValueError("样品编号无效")
    source = query.get("source", [""])[0]
    if source not in ("", "manual", "parsed"):
        raise ValueError("未知来源")
    unit = query.get("unit", [""])[0]
    with db_session() as conn:
        rows = fetch_processing_source(conn, sid, query.get("metric_name", [""])[0])
    items = [r for r in rows if (not source or r["source"] == source) and (not unit or r["unit"] == unit)]
    manual = sum(r["source"] == "manual" for r in items)
    return {"items": items, "counts": {"total": len(items), "manual": manual,
                                      "parsed": len(items) - manual,
                                      "unit_unknown": sum(not r["unit"] for r in items)}}
