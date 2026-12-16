import hashlib
import json
from datetime import datetime, timezone

from app.db import db_session, record_deletion
from app.deletion import require_delete_checkpoint
from app.errors import ConflictError
from app.validation import positive_id, normalize_sample_text, now_iso, optional_text, row_dict, rows_dict


def mes_route_template_payload(conn, template_id):
    template = conn.execute(
        "SELECT * FROM mes_route_templates WHERE id = ?",
        (template_id,),
    ).fetchone()
    if not template:
        return None

    layers = rows_dict(
        conn.execute(
            """
            SELECT * FROM mes_route_layers
            WHERE route_template_id = ?
            ORDER BY sequence_no ASC, id ASC
            """,
            (template_id,),
        ).fetchall()
    )
    steps_by_layer = {}
    if layers:
        layer_ids = [layer["id"] for layer in layers]
        placeholders = ",".join("?" for _ in layer_ids)
        step_rows = rows_dict(
            conn.execute(
                f"""
                SELECT * FROM mes_route_steps
                WHERE route_layer_id IN ({placeholders})
                ORDER BY route_layer_id ASC, sequence_no ASC, id ASC
                """,
                layer_ids,
            ).fetchall()
        )
        for step in step_rows:
            steps_by_layer.setdefault(step["route_layer_id"], []).append(step)

    for layer in layers:
        layer["steps"] = steps_by_layer.get(layer["id"], [])

    payload = row_dict(template)
    payload["layers"] = layers
    return payload

def find_mes_route_template(conn, project_code, version=None, status="active"):
    project_code = normalize_sample_text(project_code)
    version = normalize_sample_text(version)
    status = normalize_sample_text(status)
    if not project_code:
        raise ValueError("project_code is required")

    where = ["project_code = ?"]
    args = [project_code]
    if version:
        where.append("version = ?")
        args.append(version)
    if status:
        where.append("status = ?")
        args.append(status)

    return conn.execute(
        f"""
        SELECT * FROM mes_route_templates
        WHERE {' AND '.join(where)}
        ORDER BY updated_at DESC, id DESC
        LIMIT 1
        """,
        args,
    ).fetchone()

def get_mes_route_templates(query_params):
    project_code = normalize_sample_text(query_params.get("project_code", [""])[0])
    status = normalize_sample_text(query_params.get("status", [""])[0])
    args = []
    where = ["rt.status <> 'internal'"]
    if project_code:
        where.append("project_code = ?")
        args.append(project_code)
    if status:
        where.append("status = ?")
        args.append(status)
    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    with db_session() as conn:
        return rows_dict(
            conn.execute(
                f"""
                SELECT
                    rt.*,
                    COUNT(DISTINCT rl.id) AS layer_count,
                    COUNT(rs.id) AS step_count
                FROM mes_route_templates rt
                LEFT JOIN mes_route_layers rl ON rl.route_template_id = rt.id
                LEFT JOIN mes_route_steps rs ON rs.route_layer_id = rl.id
                {where_sql}
                GROUP BY rt.id
                ORDER BY rt.updated_at DESC, rt.id DESC
                """,
                args,
            ).fetchall()
        )

def get_mes_route_template_detail(template_id):
    with db_session() as conn:
        payload = mes_route_template_payload(conn, template_id)
        if not payload:
            raise LookupError("MES route template not found")
        return payload

def get_mes_route_template_by_project(query_params):
    project_code = query_params.get("project_code", [""])[0]
    version = query_params.get("version", [""])[0]
    status = query_params.get("status", ["active"])[0] or "active"
    with db_session() as conn:
        template = find_mes_route_template(conn, project_code, version, status)
        if not template:
            raise LookupError("MES route template not found")
        return mes_route_template_payload(conn, template["id"])

def create_mes_route_template(payload):
    project_code = optional_text(payload, "project_code")
    route_name = optional_text(payload, "route_name")
    version = optional_text(payload, "version") or "v1.0"
    status = optional_text(payload, "status") or "active"
    if status == "internal":
        raise ValueError("该状态仅供系统内部使用")
    description = optional_text(payload, "description")
    if not project_code:
        raise ValueError("project_code is required")

    timestamp = now_iso()
    with db_session() as conn:
        existing = find_mes_route_template(conn, project_code, version, "")
        if existing:
            return mes_route_template_payload(conn, existing["id"])

        cursor = conn.execute(
            """
            INSERT INTO mes_route_templates (
                project_code, route_name, version, status, description, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_code,
                route_name or f"{project_code} standard wafer route",
                version,
                status,
                description,
                timestamp,
                timestamp,
            ),
        )
        return mes_route_template_payload(conn, cursor.lastrowid)

def create_mes_route_layer(template_id, payload):
    layer_name = optional_text(payload, "layer_name")
    layer_type = optional_text(payload, "layer_type") or "process_layer"
    note = optional_text(payload, "note")
    if not layer_name:
        raise ValueError("layer_name is required")

    timestamp = now_iso()
    with db_session() as conn:
        template = conn.execute(
            "SELECT * FROM mes_route_templates WHERE id = ?",
            (template_id,),
        ).fetchone()
        if not template or template["status"] == "internal":
            raise LookupError("MES route template not found")

        sequence_no = int(payload.get("sequence_no") or 0)
        if sequence_no <= 0:
            row = conn.execute(
                """
                SELECT COALESCE(MAX(sequence_no), 0) + 1 AS next_sequence_no
                FROM mes_route_layers
                WHERE route_template_id = ?
                """,
                (template_id,),
            ).fetchone()
            sequence_no = row["next_sequence_no"]

        conn.execute(
            """
            INSERT INTO mes_route_layers (
                route_template_id, layer_name, layer_type, sequence_no,
                default_status, note, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, 'pending', ?, ?, ?)
            """,
            (template_id, layer_name, layer_type, sequence_no, note, timestamp, timestamp),
        )
        conn.execute(
            "UPDATE mes_route_templates SET updated_at = ? WHERE id = ?",
            (timestamp, template_id),
        )
        return mes_route_template_payload(conn, template_id)

def create_mes_route_step(layer_id, payload):
    step_name = optional_text(payload, "step_name")
    step_type = optional_text(payload, "step_type") or "process_step"
    default_instruction = optional_text(payload, "default_instruction")
    is_required = 1 if payload.get("is_required", 1) in (1, "1", True, "true") else 0
    if not step_name:
        raise ValueError("step_name is required")

    timestamp = now_iso()
    with db_session() as conn:
        layer = conn.execute(
            "SELECT * FROM mes_route_layers WHERE id = ?",
            (layer_id,),
        ).fetchone()
        if not layer:
            raise LookupError("MES route layer not found")

        sequence_no = int(payload.get("sequence_no") or 0)
        if sequence_no <= 0:
            row = conn.execute(
                """
                SELECT COALESCE(MAX(sequence_no), 0) + 1 AS next_sequence_no
                FROM mes_route_steps
                WHERE route_layer_id = ?
                """,
                (layer_id,),
            ).fetchone()
            sequence_no = row["next_sequence_no"]

        conn.execute(
            """
            INSERT INTO mes_route_steps (
                route_layer_id, step_name, step_type, sequence_no, is_required,
                default_instruction, default_status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
            """,
            (
                layer_id,
                step_name,
                step_type,
                sequence_no,
                is_required,
                default_instruction,
                timestamp,
                timestamp,
            ),
        )
        conn.execute(
            "UPDATE mes_route_layers SET updated_at = ? WHERE id = ?",
            (timestamp, layer_id),
        )
        conn.execute(
            "UPDATE mes_route_templates SET updated_at = ? WHERE id = ?",
            (timestamp, layer["route_template_id"]),
        )
        return mes_route_template_payload(conn, layer["route_template_id"])

def mes_sample_route_payload(conn, sample_route_id):
    route = conn.execute(
        """
        SELECT
            sr.*,
            s.sample_uid,
            s.sample_display_code,
            s.sample_code,
            s.name,
            s.category,
            s.batch,
            CASE WHEN rt.status='internal' THEN s.sample_code ELSE rt.project_code END AS project_code,
            rt.route_name,
            rt.version AS template_version
        FROM mes_sample_routes sr
        JOIN samples s ON s.id = sr.sample_id
        JOIN mes_route_templates rt ON rt.id = sr.route_template_id
        WHERE sr.id = ?
        """,
        (sample_route_id,),
    ).fetchone()
    if not route:
        return None

    steps = rows_dict(
        conn.execute(
            """
            SELECT *
            FROM mes_sample_steps
            WHERE sample_route_id = ? AND status <> 'removed'
            ORDER BY layer_sequence_no ASC, step_sequence_no ASC, id ASC
            """,
            (sample_route_id,),
        ).fetchall()
    )
    payload = row_dict(route)
    payload["steps"] = steps
    return payload

def create_mes_sample_route(payload):
    sample_id = positive_id(payload.get("sample_id"))
    project_code = optional_text(payload, "project_code")
    template_id = positive_id(payload["route_template_id"], "template") if payload.get("route_template_id") not in (None, "") else 0
    version = optional_text(payload, "version")
    if sample_id <= 0:
        raise ValueError("sample_id is required")

    with db_session() as conn:
        # Serialize the existing-route check with creation and process submits.
        conn.execute("BEGIN IMMEDIATE")
        timestamp = now_iso()
        sample = conn.execute("SELECT * FROM samples WHERE id = ?", (sample_id,)).fetchone()
        if not sample:
            raise LookupError("sample not found")

        template = (
            conn.execute("SELECT * FROM mes_route_templates WHERE id = ?", (template_id,)).fetchone()
            if template_id > 0
            else find_mes_route_template(conn, project_code or sample["sample_code"], version, "active")
        )
        if not template or template["status"] == "internal":
            raise LookupError("MES route template not found")

        existing = conn.execute(
            """
            SELECT id FROM mes_sample_routes
            WHERE sample_id = ? AND route_template_id = ? AND route_version = ?
            LIMIT 1
            """,
            (sample_id, template["id"], template["version"]),
        ).fetchone()
        latest = get_latest_mes_route(conn, sample_id)
        if latest:
            if existing and latest["id"] == existing["id"]:
                return mes_sample_route_payload(conn, latest["id"])
            if latest["status"] == "in_progress" or existing:
                raise ConflictError("已有路线，请在样品 Flow 中编排后续工步")

        layers = conn.execute(
            """
            SELECT * FROM mes_route_layers
            WHERE route_template_id = ?
            ORDER BY sequence_no ASC, id ASC
            """,
            (template["id"],),
        ).fetchall()
        if not layers:
            raise ValueError("MES route template has no layers")

        route_cursor = conn.execute(
            """
            INSERT INTO mes_sample_routes (
                sample_id, route_template_id, route_version, status, created_at, updated_at
            )
            VALUES (?, ?, ?, 'not_started', ?, ?)
            """,
            (sample_id, template["id"], template["version"], timestamp, timestamp),
        )
        sample_route_id = route_cursor.lastrowid
        first_step_id = None

        for layer in layers:
            steps = conn.execute(
                """
                SELECT * FROM mes_route_steps
                WHERE route_layer_id = ?
                ORDER BY sequence_no ASC, id ASC
                """,
                (layer["id"],),
            ).fetchall()
            for step in steps:
                status = "active" if first_step_id is None else "pending"
                cursor = conn.execute(
                    """
                    INSERT INTO mes_sample_steps (
                        sample_route_id, sample_id, route_layer_id, route_step_id,
                        layer_name, step_name, layer_sequence_no, step_sequence_no,
                        status, instruction, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sample_route_id,
                        sample_id,
                        layer["id"],
                        step["id"],
                        layer["layer_name"],
                        step["step_name"],
                        layer["sequence_no"],
                        step["sequence_no"],
                        status,
                        step["default_instruction"] or "",
                        timestamp,
                        timestamp,
                    ),
                )
                if first_step_id is None:
                    first_step_id = cursor.lastrowid

        if first_step_id is None:
            raise ValueError("MES route template has no steps")

        conn.execute(
            """
            UPDATE mes_sample_routes
            SET current_sample_step_id = ?, status = 'in_progress', updated_at = ?
            WHERE id = ?
            """,
            (first_step_id, timestamp, sample_route_id),
        )
        conn.execute(
            """
            INSERT INTO mes_step_events (
                sample_route_id, sample_step_id, sample_id, event_type,
                from_status, to_status, operator, note, event_at
            )
            VALUES (?, ?, ?, 'route_created', '', 'active', '', '', ?)
            """,
            (sample_route_id, first_step_id, sample_id, timestamp),
        )
        return mes_sample_route_payload(conn, sample_route_id)

def get_latest_mes_route(conn, sample_id):
    # A completed latest route must never fall back to an older open version.
    return conn.execute(
        """
        SELECT * FROM mes_sample_routes
        WHERE sample_id = ?
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (sample_id,),
    ).fetchone()

def get_current_mes_step(conn, sample_id):
    route = get_latest_mes_route(conn, sample_id)
    if not route or route["status"] != "in_progress":
        return None
    return conn.execute(
        """
        SELECT * FROM mes_sample_steps
        WHERE id = ? AND sample_route_id = ? AND sample_id = ? AND status = 'active'
        """,
        (route["current_sample_step_id"], route["id"], sample_id),
    ).fetchone()

def get_mes_sample_route_by_sample(sample_id):
    with db_session() as conn:
        # Read the pointer and its steps from the same snapshot.
        conn.execute("BEGIN")
        row = get_latest_mes_route(conn, sample_id)
        if not row:
            raise LookupError("MES sample route not found")
        return mes_sample_route_payload(conn, row["id"])

def update_mes_route_step(step_id, payload):
    default_instruction = optional_text(payload, "default_instruction")
    timestamp = now_iso()

    with db_session() as conn:
        step = conn.execute(
            """
            SELECT rs.*, rl.route_template_id
            FROM mes_route_steps rs
            JOIN mes_route_layers rl ON rl.id = rs.route_layer_id
            WHERE rs.id = ?
            """,
            (step_id,),
        ).fetchone()
        if not step:
            raise LookupError("MES route step not found")

        conn.execute(
            """
            UPDATE mes_route_steps
            SET default_instruction = ?, updated_at = ?
            WHERE id = ?
            """,
            (default_instruction, timestamp, step_id),
        )
        conn.execute(
            """
            UPDATE mes_route_templates
            SET updated_at = ?
            WHERE id = ?
            """,
            (timestamp, step["route_template_id"]),
        )
        return mes_route_template_payload(conn, step["route_template_id"])

def delete_mes_route_step(step_id):
    timestamp = now_iso()
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        step = conn.execute(
            """
            SELECT rs.*, rl.route_template_id
            FROM mes_route_steps rs
            JOIN mes_route_layers rl ON rl.id = rs.route_layer_id
            WHERE rs.id = ?
            """,
            (step_id,),
        ).fetchone()
        if not step:
            raise LookupError("MES route step not found")

        step_row = conn.execute("SELECT * FROM mes_route_steps WHERE id = ?", (step_id,)).fetchone()
        require_delete_checkpoint()
        record_deletion(conn, "mes_route_steps", step_row)
        conn.execute("DELETE FROM mes_route_steps WHERE id = ?", (step_id,))
        siblings = conn.execute(
            """
            SELECT id
            FROM mes_route_steps
            WHERE route_layer_id = ?
            ORDER BY sequence_no ASC, id ASC
            """,
            (step["route_layer_id"],),
        ).fetchall()
        for index, sibling in enumerate(siblings, start=1):
            conn.execute(
                "UPDATE mes_route_steps SET sequence_no = ?, updated_at = ? WHERE id = ?",
                (index, timestamp, sibling["id"]),
            )
        conn.execute(
            "UPDATE mes_route_layers SET updated_at = ? WHERE id = ?",
            (timestamp, step["route_layer_id"]),
        )
        conn.execute(
            "UPDATE mes_route_templates SET updated_at = ? WHERE id = ?",
            (timestamp, step["route_template_id"]),
        )
        return mes_route_template_payload(conn, step["route_template_id"])

def advance_mes_sample_route_step(conn, current_step, action, operator="", note=""):
    """Advance one verified step in the caller's write transaction."""
    sample_route_id = current_step["sample_route_id"]
    sample_id = current_step["sample_id"]
    current_step_id = current_step["id"]
    to_status = "skipped" if action == "skip" else "completed"
    event_type = "step_skipped" if action == "skip" else "step_completed"
    timestamp = now_iso()

    updated = conn.execute(
        """
        UPDATE mes_sample_steps
        SET status = ?, operator = ?, note = ?, completed_at = ?, updated_at = ?
        WHERE id = ? AND sample_route_id = ? AND status = 'active'
        """,
        (to_status, operator, note or current_step["note"], timestamp, timestamp, current_step_id, sample_route_id),
    )
    if updated.rowcount != 1:
        raise ConflictError("当前工步已变化，请刷新路线")
    conn.execute(
        """
        INSERT INTO mes_step_events (
            sample_route_id, sample_step_id, sample_id, event_type,
            from_status, to_status, operator, note, event_at
        )
        VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)
        """,
        (sample_route_id, current_step_id, sample_id, event_type, to_status, operator, note, timestamp),
    )

    next_step = conn.execute(
        """
        SELECT id FROM mes_sample_steps
        WHERE sample_route_id = ? AND sample_id = ?
          AND status='pending' AND (layer_sequence_no, step_sequence_no) > (?, ?)
        ORDER BY layer_sequence_no, step_sequence_no
        LIMIT 1
        """,
        (sample_route_id, sample_id, current_step["layer_sequence_no"], current_step["step_sequence_no"]),
    ).fetchone()
    if next_step:
        activated = conn.execute(
            """
            UPDATE mes_sample_steps
            SET status = 'active', started_at = COALESCE(started_at, ?), updated_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (timestamp, timestamp, next_step["id"]),
        )
        if activated.rowcount != 1:
            raise ConflictError("下一工步状态异常，请核查路线")
        conn.execute(
            """
            INSERT INTO mes_step_events (
                sample_route_id, sample_step_id, sample_id, event_type,
                from_status, to_status, operator, note, event_at
            )
            VALUES (?, ?, ?, 'step_activated', 'pending', 'active', ?, '', ?)
            """,
            (sample_route_id, next_step["id"], sample_id, operator, timestamp),
        )

    advanced = conn.execute(
        """
        UPDATE mes_sample_routes
        SET current_sample_step_id = ?, status = ?, updated_at = ?
        WHERE id = ? AND current_sample_step_id = ? AND status = 'in_progress'
        """,
        (
            next_step["id"] if next_step else None,
            "in_progress" if next_step else "completed",
            timestamp,
            sample_route_id,
            current_step_id,
        ),
    )
    if advanced.rowcount != 1:
        raise ConflictError("当前路线已变化，请刷新路线")

def advance_mes_sample_route(sample_route_id, payload):
    action = optional_text(payload, "action")
    if action != "skip":
        raise ValueError("样品建档页仅允许工程师跳过工步，完成状态由工艺记录提交触发")

    expected = optional_text(payload, "expected_sample_step_id")
    expected = _flow_id(expected)
    operator = optional_text(payload, "operator")
    note = optional_text(payload, "note")
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        route = conn.execute(
            "SELECT sample_id FROM mes_sample_routes WHERE id = ?",
            (sample_route_id,),
        ).fetchone()
        if not route:
            raise LookupError("MES sample route not found")
        step = get_current_mes_step(conn, route["sample_id"])
        if not step or step["sample_route_id"] != sample_route_id or step["id"] != expected:
            raise ConflictError("待跳过的工步已变化，请刷新路线")
        if step["form_kind"] and not payload.get("flow_revision"):
            raise ConflictError("请重新核对当前路线版本")
        check_flow_revision(conn, route["sample_id"], payload)
        if conn.execute("SELECT 1 FROM mes_record_links WHERE sample_step_id=?", (step["id"],)).fetchone():
            raise ConflictError("当前工步已有草稿，不能跳过")
        if "flow_revision" in payload or step["form_kind"]:
            operator = _flow_text(payload, "operator")
            note = _flow_text(payload, "note")
        advance_mes_sample_route_step(conn, step, "skip", operator=operator, note=note)
        return mes_sample_route_payload(conn, sample_route_id)

def complete_mes_step_from_process_record(conn, sample_id, sample_step_id, operator=""):
    step = get_current_mes_step(conn, sample_id)
    if not step or step["id"] != sample_step_id:
        raise ConflictError("待提交的工步已变化，请刷新路线")
    advance_mes_sample_route_step(
        conn,
        step,
        "complete",
        operator=operator,
        note="工艺记录提交后自动完成",
    )


STANDARD_STAGES = {"发料", "光刻", "检测", "刻蚀", "镀膜", "湿法", "氧化", "MBE"}


def flow_time(value):
    if value == "":
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError
        return dt.astimezone(timezone.utc).isoformat()
    except (AttributeError, TypeError, ValueError, OverflowError):
        raise ValueError("操作时间应包含日期、时间和时区") from None


def _flow_id(value):
    raw = str(value)
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 19 or not 0 < int(raw) < 2**63:
        raise ValueError("无效的实物、工步或方法编号")
    return int(raw)


def _flow_text(data, key, required=True):
    value = data.get(key, "")
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"请填写有效的 {key}")
    return value.strip()


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _flow_route(conn, sid):
    route = get_latest_mes_route(conn, sid)
    if not route:
        return None
    route = mes_sample_route_payload(conn, route["id"])
    records = {}
    for row in conn.execute("""
            SELECT r.*, l.sample_step_id FROM process_records r
            JOIN mes_record_links l ON r.id=l.process_record_id
            JOIN mes_sample_steps m ON m.id=l.sample_step_id
            WHERE r.sample_id=? AND m.sample_route_id=? ORDER BY r.id""", (sid, route["id"])):
        record = dict(row)
        record["details"] = json.loads(record.pop("details_json"))
        records[row["sample_step_id"]] = record
    for step in route["steps"]:
        name = step["step_name"]
        step["form_kind"] = step["form_kind"] or ("standard" if name in STANDARD_STAGES else "custom")
        step["parameters"] = json.loads(step.pop("parameters_json"))
        step["chip_ids"] = json.loads(step.pop("chip_ids_json"))
        step["record"] = records.get(step["id"])
    return route


def _revision(conn, sid, route):
    # ID prevents an ABA edit, even when multiple writes share the same wall clock second.
    latest = conn.execute("SELECT MAX(id) FROM mes_flow_revisions WHERE sample_id=?", (sid,)).fetchone()[0]
    return hashlib.sha256(_json([sid, latest, route]).encode()).hexdigest()


def check_flow_revision(conn, sid, payload):
    if "flow_revision" in payload and payload["flow_revision"] != _revision(conn, sid, _flow_route(conn, sid)):
        raise ConflictError("样品路线或草稿已变更，请重新核对")


def _flow_payload(conn, sid):
    route = _flow_route(conn, sid)
    methods, invalid = [], []
    for row in conn.execute("SELECT * FROM research_methods ORDER BY name, revision DESC"):
        method = dict(row)
        try:
            method["parameters"] = _parameters(json.loads(method.pop("parameters_json")), legacy=True)
        except ValueError:
            invalid.append(method["id"])
        else:
            methods.append(method)
    revisions = rows_dict(conn.execute(
        "SELECT * FROM mes_flow_revisions WHERE sample_id=? ORDER BY id DESC", (sid,)))
    for item in revisions:
        item["snapshot"] = json.loads(item.pop("snapshot_json"))
    return dict(route=route, revision=_revision(conn, sid, route), methods=methods, invalid_method_ids=invalid,
                revisions=revisions)


def get_sample_flow(query):
    values = query.get("sample_id", [])
    if len(values) != 1:
        raise ValueError("请选择一个样品")
    sid = _flow_id(values[0])
    with db_session() as conn:
        conn.execute("BEGIN")
        if not conn.execute("SELECT 1 FROM samples WHERE id=?", (sid,)).fetchone():
            raise LookupError("样品不存在")
        return _flow_payload(conn, sid)


def _parameters(params, legacy=False):
    if not isinstance(params, dict):
        raise ValueError("参数必须按名称填写")
    result = {}
    for name, field in params.items():
        if legacy and not isinstance(field, dict):
            field = {"value": field}
        if not isinstance(name, str) or not name.strip() or name != name.strip() or not isinstance(field, dict):
            raise ValueError("请核对参数名称和定义")
        value = field.get("value")
        if type(value) not in (str, int, float):
            raise ValueError("参数值应为文本或数值")
        result[name] = {"value": value, "unit": _flow_text(field, "unit", False)}
    return result


def check_parameters(definition, params, *, draft=False, plan=False):
    items = _parameters(params)
    if items.keys() - definition.keys() or (not draft and items.keys() != definition.keys()):
        raise ValueError("参数名与定义不一致")
    for name, field in items.items():
        expected = definition[name]
        if field["unit"] != expected["unit"]:
            raise ValueError(f"请核对 {name} 的单位")
        value = field["value"]
        if isinstance(value, str) and not value.strip():
            if draft or (plan and isinstance(expected["value"], str)):
                continue
            raise ValueError(f"请填写实际参数 {name}")
        if isinstance(expected["value"], str) != isinstance(value, str):
            raise ValueError(f"请核对 {name} 的参数类型")


def _new_step(conn, sid, item):
    name = _flow_text(item, "step_name")
    kind = _flow_text(item, "form_kind")
    if kind not in ("standard", "custom") or (kind == "standard" and name not in STANDARD_STAGES):
        raise ValueError("未知工步表单")
    params = _parameters(item.get("parameters", {}))
    instruction = _flow_text(item, "instruction", False)
    method_id = item.get("method_id")
    if method_id is not None:
        method_id = _flow_id(method_id)
        method = conn.execute("SELECT * FROM research_methods WHERE id=?", (method_id,)).fetchone()
        if not method or name != method["name"] or kind != "custom":
            raise ValueError("工步与方法版本不符")
        instruction = instruction or method["instruction"]
        if instruction != method["instruction"]:
            raise ValueError("方法说明已变更，请另存版本")
        definition = _parameters(json.loads(method["parameters_json"]), legacy=True)
        check_parameters(definition, params, plan=True)
    if kind == "custom" and not instruction:
        raise ValueError("请填写自定义工步的操作说明")
    ids = item.get("chip_ids", [])
    if not isinstance(ids, list):
        raise ValueError("请明确工步的作用对象")
    ids = [_flow_id(i) for i in ids]
    if item.get("chip_id") is not None:
        target = _flow_id(item["chip_id"])
        if "chip_ids" in item and ids != [target]:
            raise ValueError("工步作用对象冲突")
        ids = [target]
    if len(ids) != len(set(ids)):
        raise ValueError("不能重复选择同一颗 Chip")
    for cid in ids:
        if not conn.execute("SELECT 1 FROM chips WHERE id=? AND sample_id=?", (cid, sid)).fetchone():
            raise ValueError("Chip 与样品不匹配")
    return dict(step_name=name, layer_name=_flow_text(item, "layer_name"), form_kind=kind,
                parameters_json=_json(params), method_id=method_id, instruction=instruction,
                chip_id=ids[0] if len(ids) == 1 else None, chip_ids_json=_json(ids))


def _blank_route(conn, sid, timestamp):
    # Legacy routes require a template FK. This empty internal marker has no steps.
    conn.execute("""INSERT OR IGNORE INTO mes_route_templates
        (project_code,route_name,version,status,created_at,updated_at)
        VALUES ('','样品自定义路线','sample-flow','internal',?,?)""", (timestamp, timestamp))
    marker = conn.execute("""SELECT id FROM mes_route_templates
                             WHERE project_code='' AND version='sample-flow' AND status='internal'""").fetchone()
    return conn.execute("""INSERT INTO mes_sample_routes
        (sample_id,route_template_id,route_version,created_at,updated_at) VALUES (?,?,'sample-flow',?,?)""",
        (sid, marker["id"], timestamp, timestamp)).lastrowid


def _snapshot(steps):
    fields = ("id", "status", "step_name", "layer_name", "form_kind", "instruction",
              "method_id", "chip_id", "chip_ids", "parameters", "performed_at")
    return [{key: step[key] for key in fields} for step in steps]


def save_sample_flow(payload):
    sid = _flow_id(payload.get("sample_id"))
    operator = _flow_text(payload, "operator")
    reason = _flow_text(payload, "reason")
    requested = payload.get("steps")
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM samples WHERE id=?", (sid,)).fetchone():
            raise LookupError("样品不存在")
        route = _flow_route(conn, sid)
        if payload.get("expected_revision") != _revision(conn, sid, route):
            raise ConflictError("路线已变化，请刷新核对")
        timestamp = now_iso()
        steps = route["steps"] if route else []
        event = "flow_revised"
        if payload.get("action") == "backfill_time":
            event = "time_recorded"
            current = _flow_id(payload.get("sample_step_id"))
            step = next((s for s in steps if s["id"] == current), None)
            if not step or step["status"] != "completed" or step["performed_at"]:
                raise ConflictError("仅可为本路线已完成且缺少时间的工步补录实际时间")
            rid = route["id"]
            actual = flow_time(_flow_text(payload, "performed_at"))
            conn.execute("UPDATE mes_sample_steps SET performed_at=?, updated_at=? WHERE id=?",
                         (actual, timestamp, current))
        else:
            if payload.get("action") or not isinstance(requested, list) or not all(isinstance(r, dict) for r in requested):
                raise ValueError("请提交按顺序排列的工步")
            rid = route["id"] if route else _blank_route(conn, sid, timestamp)
            if not route and not requested:
                raise ValueError("新建路线至少需要一个工步")
            editable = {s["id"]: s for s in steps if s["status"] in ("active", "pending")}
            fixed = [s for s in steps if s["id"] not in editable]
            ids = [_flow_id(r["id"]) for r in requested if "id" in r]
            if len(set(ids)) != len(ids) or set(ids) - editable.keys():
                raise ConflictError("请仅引用本样品未执行的工步，重复操作须新增实例")
            if any("id" in r and len(r) != 1 for r in requested):
                raise ValueError("移动已有工步只需提交 id，修改定义请用新实例替换")
            for step in editable.values():
                if step["record"] and (not requested or requested[0].get("id") != step["id"]):
                    raise ConflictError("当前工步已有草稿，不能移除或调整位置")

            # Park the editable tail on unique negative keys until the new order is final.
            # Omitted instances stay in the DB and never participate in advancement.
            conn.execute("""UPDATE mes_sample_steps SET layer_sequence_no=-id,status='removed',updated_at=?
                         WHERE sample_route_id=? AND status IN ('active','pending')""", (timestamp, rid))
            layer_no = fixed[-1]["layer_sequence_no"] if fixed else 0
            sequence = 0
            last_layer = None
            current = None
            for item in requested:
                existing = editable[_flow_id(item["id"])] if "id" in item else None
                step = existing or _new_step(conn, sid, item)
                if step["layer_name"] != last_layer:
                    layer_no += 1
                    last_layer = step["layer_name"]
                    sequence = 0
                sequence += 1
                status = "pending" if current else "active"
                if existing:
                    key = step["id"]
                    conn.execute("""UPDATE mes_sample_steps SET layer_sequence_no=?,step_sequence_no=?,
                                 status=?,updated_at=? WHERE id=?""", (layer_no, sequence, status, timestamp, key))
                else:
                    key = conn.execute("""INSERT INTO mes_sample_steps
                        (sample_route_id, sample_id, layer_sequence_no, step_sequence_no, status, layer_name,
                         step_name, instruction, form_kind, parameters_json, method_id, chip_id, chip_ids_json,
                         created_at, updated_at) VALUES (:rid,:sid,:layer_no,:sequence,:status,:layer_name,
                         :step_name,:instruction,:form_kind,:parameters_json,:method_id,:chip_id,:chip_ids_json,
                         :timestamp,:timestamp)""",
                        dict(step, rid=rid, sid=sid, layer_no=layer_no, sequence=sequence,
                             status=status, timestamp=timestamp)).lastrowid
                current = current or key
            conn.execute("""UPDATE mes_sample_routes SET current_sample_step_id=?, status=?, updated_at=?
                            WHERE id=?""", (current, "in_progress" if current else "completed", timestamp, rid))
        after = _flow_route(conn, sid)
        snapshot = {"before": _snapshot(steps), "after": _snapshot(after["steps"])}
        conn.execute("""INSERT INTO mes_flow_revisions
            (sample_id,route_id,operator,reason,snapshot_json,created_at) VALUES (?,?,?,?,?,?)""",
            (sid, rid, operator, reason, _json(snapshot), timestamp))
        conn.execute("""INSERT INTO mes_step_events
            (sample_route_id,sample_id,sample_step_id,event_type,operator,note,event_at)
            VALUES (?,?,?,?,?,?,?)""", (rid, sid, current, event, operator, reason, timestamp))
        return _flow_payload(conn, sid)
