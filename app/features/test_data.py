from app.deletion import require_delete_checkpoint, clear_research_dependencies
from app.db import db_session, record_deletion
from app.validation import now_iso, optional_text, parse_float, require_text, row_dict, rows_dict


def get_test_data(query_params):
    sample_id = query_params.get("sample_id", [""])[0].strip()
    query = query_params.get("query", [""])[0].strip()
    where = []
    args = []
    if sample_id:
        where.append("td.sample_id = ?")
        args.append(sample_id)
    if query:
        like = f"%{query}%"
        where.append(
            "(s.sample_display_code LIKE ? OR s.sample_uid LIKE ? OR s.sample_code LIKE ? OR s.name LIKE ? OR td.test_name LIKE ? OR td.metric_name LIKE ? OR td.operator LIKE ?)"
        )
        args.extend([like, like, like, like, like, like, like])

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    sql = f"""
        SELECT
            td.*,
            s.sample_uid,
            s.sample_display_code,
            s.sample_code,
            s.name AS sample_name,
            s.batch AS sample_batch
        FROM test_data td
        JOIN samples s ON s.id = td.sample_id
        {where_sql}
        ORDER BY td.measured_at DESC, td.id DESC
        LIMIT 1000
    """
    with db_session() as conn:
        return rows_dict(conn.execute(sql, args).fetchall())


def resolve_test_sample_id(conn, payload):
    """A project code can name several samples. Never choose the first one."""
    if not isinstance(payload, dict):
        raise ValueError("测试记录必须为对象")
    raw_id = payload.get("sample_id")
    for field in ("sample_uid", "sample_code"):
        if payload.get(field) is not None and not isinstance(payload[field], str):
            raise ValueError(f"{field} 必须为文本")
    uid = optional_text(payload, "sample_uid")
    code = optional_text(payload, "sample_code")
    if raw_id not in ("", None):
        digits = str(raw_id).strip()
        if not digits.isascii() or not digits.isdecimal() or len(digits) > 19:
            raise ValueError("sample_id 必须为正整数")
        sample_id = int(digits)
        if not 0 < sample_id <= 2**63 - 1:
            raise ValueError("sample_id 超出有效范围")
        row = conn.execute(
            "SELECT id, sample_uid, sample_code FROM samples WHERE id = ?", (sample_id,)
        ).fetchone()
    elif uid:
        row = conn.execute(
            "SELECT id, sample_uid, sample_code FROM samples WHERE sample_uid = ?", (uid,)
        ).fetchone()
    elif code:
        matches = conn.execute(
            "SELECT id FROM samples WHERE sample_code = ? LIMIT 2", (code,)
        ).fetchall()
        if len(matches) > 1:
            raise ValueError("项目编号对应多个样品，请提供 sample_id 或 sample_uid")
        if not matches:
            raise ValueError("未找到该项目编号对应的样品")
        return matches[0]["id"]
    else:
        raise ValueError("请提供 sample_id、sample_uid 或唯一对应样品的 sample_code")

    if row is None:
        raise ValueError("未找到指定的样品")
    if (uid and uid != row["sample_uid"]) or (code and code != row["sample_code"]):
        raise ValueError("样品标识与项目编号或其他标识不一致")
    return row["id"]


def normalize_test_record(conn, payload):
    sample_id = resolve_test_sample_id(conn, payload)

    measured_at = optional_text(payload, "measured_at")
    value = parse_float(payload.get("numeric_value"), "numeric_value")
    if value is None:
        raise ValueError("numeric_value is required")

    return {
        "sample_id": sample_id,
        "test_name": require_text(payload, "test_name"),
        "metric_name": require_text(payload, "metric_name"),
        "numeric_value": value,
        "unit": optional_text(payload, "unit"),
        "measured_at": measured_at,
        "operator": optional_text(payload, "operator"),
        "environment": optional_text(payload, "environment"),
        "raw_note": optional_text(payload, "raw_note"),
        "created_at": now_iso(),
    }

def create_test_data(payload):
    with db_session() as conn:
        # Keep identity resolution and insertion in the same write transaction.
        conn.execute("BEGIN IMMEDIATE")
        record = normalize_test_record(conn, payload)
        cursor = conn.execute(
            """
            INSERT INTO test_data (
                sample_id, test_name, metric_name, numeric_value, unit,
                measured_at, operator, environment, raw_note, created_at
            )
            VALUES (
                :sample_id, :test_name, :metric_name, :numeric_value, :unit,
                :measured_at, :operator, :environment, :raw_note, :created_at
            )
            """,
            record,
        )
        return row_dict(
            conn.execute(
                """
                SELECT td.*, s.sample_uid, s.sample_display_code, s.sample_code, s.name AS sample_name, s.batch AS sample_batch
                FROM test_data td
                JOIN samples s ON s.id = td.sample_id
                WHERE td.id = ?
                """,
                (cursor.lastrowid,),
            ).fetchone()
        )

def bulk_create_test_data(payload):
    records = payload.get("records")
    if not isinstance(records, list):
        raise ValueError("records must be a list")

    inserted = []
    errors = []
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for index, raw in enumerate(records, start=1):
            try:
                record = normalize_test_record(conn, raw)
                cursor = conn.execute(
                    """
                    INSERT INTO test_data (
                        sample_id, test_name, metric_name, numeric_value, unit,
                        measured_at, operator, environment, raw_note, created_at, entry_source
                    )
                    VALUES (
                        :sample_id, :test_name, :metric_name, :numeric_value, :unit,
                        :measured_at, :operator, :environment, :raw_note, :created_at, 'bulk'
                    )
                    """,
                    record,
                )
                inserted.append(cursor.lastrowid)
            except ValueError as exc:
                errors.append({"row": index, "message": str(exc)})

    return {"inserted": len(inserted), "errors": errors}

def delete_test_data(record_id, impact_digest=None):
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM test_data WHERE id = ?", (record_id,)).fetchone()
        if row is None:
            raise LookupError("test data not found")
        require_delete_checkpoint()
        clear_research_dependencies(conn, "test_data", record_id, impact_digest)
        record_deletion(conn, "test_data", row)
        cursor = conn.execute("DELETE FROM test_data WHERE id = ?", (record_id,))
        if cursor.rowcount == 0:
            raise LookupError("test data not found")
    return {"deleted": record_id}
