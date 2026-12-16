import hashlib
import json

from app.db import db_session
from app.errors import ConflictError
from app.features.mes import (STANDARD_STAGES, check_flow_revision, check_parameters, flow_time,
                              complete_mes_step_from_process_record, get_current_mes_step, get_latest_mes_route)
from app.migrations import extract_process_layer_name, normalize_process_layer_name
from app.validation import normalize_sample_text, now_iso, optional_text, row_dict, rows_dict


def process_record_payload(row):
    if row is None:
        return None
    record = row_dict(row)
    details_json = record.pop("details_json", "{}") or "{}"
    try:
        record["details"] = json.loads(details_json)
    except json.JSONDecodeError:
        record["details"] = {}
    record["sample"] = {
        "id": record.pop("sample_id"),
        "sample_uid": record.pop("sample_uid"),
        "sample_display_code": record.pop("sample_display_code"),
        "sample_code": record.pop("sample_code", ""),
        "name": record.pop("name", ""),
        "category": record.pop("category", ""),
        "batch": record.pop("batch", ""),
        "owner": record.pop("owner", ""),
        "status": record.pop("sample_status", ""),
    }
    return record

def find_process_sample(conn, query_text):
    query_text = normalize_sample_text(query_text)
    if not query_text:
        raise ValueError("sample query is required")

    matches = conn.execute(
        "SELECT * FROM samples WHERE sample_display_code = ? OR sample_uid = ? LIMIT 2",
        (query_text, query_text),
    ).fetchall()
    if not matches:
        matches = conn.execute(
            "SELECT * FROM samples WHERE sample_code = ? OR name = ? LIMIT 2",
            (query_text, query_text),
        ).fetchall()
    if not matches:
        like = f"%{query_text}%"
        matches = conn.execute(
            """SELECT * FROM samples WHERE sample_display_code LIKE ?
               OR sample_uid LIKE ? OR sample_code LIKE ? OR name LIKE ? LIMIT 2""",
            (like, like, like, like),
        ).fetchall()
    if len(matches) > 1:
        raise ValueError("匹配多个样品，请选择完整样品编号或 UID")
    return matches[0] if matches else None


def search_process_samples(query_params):
    query_text = normalize_sample_text(query_params.get("query", [""])[0])
    stage = normalize_sample_text(query_params.get("stage", [""])[0])
    with db_session() as conn:
        conn.execute("BEGIN")
        if not query_text:
            rows = conn.execute(
                """
                SELECT * FROM samples
                ORDER BY updated_at DESC, id DESC
                LIMIT 20
                """
            ).fetchall()
            filtered = [row for row in rows if not stage or sample_available_for_process_stage(conn, row["id"], stage)]
            return rows_dict(filtered[:5])

        like = f"%{query_text}%"
        rows = conn.execute(
            """
            SELECT * FROM samples
            WHERE sample_display_code LIKE ?
               OR sample_uid LIKE ?
               OR sample_code LIKE ?
               OR name LIKE ?
            ORDER BY updated_at DESC, id DESC
            LIMIT 30
            """,
            (like, like, like, like),
        )
        filtered = [row for row in rows.fetchall() if not stage or sample_available_for_process_stage(conn, row["id"], stage)]
        return rows_dict(filtered[:8])

def search_process_field_suggestions(query_params):
    field = normalize_sample_text(query_params.get("field", [""])[0])
    query_text = normalize_sample_text(query_params.get("query", [""])[0])
    allowed_fields = {
        "substrate_type": "substrate_type",
        "resistance_type": "resistance_type",
        "wafer_thickness": "wafer_thickness",
    }
    column = allowed_fields.get(field)
    if not column:
        raise ValueError("unsupported process field")

    args = []
    where = [f"{column} != ''"]
    if query_text:
        where.append(f"{column} LIKE ?")
        args.append(f"%{query_text}%")

    with db_session() as conn:
        rows = conn.execute(
            f"""
            SELECT DISTINCT {column} AS value
            FROM process_records
            WHERE {' AND '.join(where)}
            ORDER BY updated_at DESC
            LIMIT 20
            """,
            args,
        ).fetchall()
        return [row["value"] for row in rows]

def search_process_layers(query_params):
    try:
        sample_id = int(query_params.get("sample_id", ["0"])[0] or 0)
    except ValueError:
        sample_id = 0
    query_text = normalize_sample_text(query_params.get("query", [""])[0])
    if sample_id <= 0:
        return []

    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT layer_name, details_json, updated_at, created_at, id
            FROM process_records
            WHERE sample_id = ?
            ORDER BY updated_at DESC, created_at DESC, id DESC
            """,
            (sample_id,),
        ).fetchall()

    candidates = {}
    for row in rows:
        names = [row["layer_name"]]
        try:
            details = json.loads(row["details_json"] or "{}")
        except json.JSONDecodeError:
            details = {}
        if isinstance(details, dict):
            names.extend([details.get("layer"), details.get("processLayer")])
        for raw_name in names:
            layer = normalize_process_layer_name(raw_name)
            if layer == "默认图层":
                continue
            if query_text and query_text.lower() not in layer.lower():
                continue
            previous = candidates.get(layer)
            sort_key = (row["updated_at"] or "", row["created_at"] or "", row["id"])
            if previous is None or sort_key > previous:
                candidates[layer] = sort_key

    limit = 20 if query_text else 5
    return [
        layer
        for layer, _ in sorted(candidates.items(), key=lambda item: (item[1], item[0]), reverse=True)[:limit]
    ]

def record_by_id(conn, record_id):
    return conn.execute(
        """SELECT pr.*, s.sample_code, s.name, s.category, s.batch, s.owner,
                  s.status AS sample_status, link.sample_step_id
           FROM process_records pr JOIN samples s ON s.id = pr.sample_id
           LEFT JOIN mes_record_links link ON link.process_record_id = pr.id
           WHERE pr.id = ?""", (record_id,)
    ).fetchone()


def sample_available_for_process_stage(conn, sample_id, stage):
    step = get_current_mes_step(conn, sample_id)
    return step["step_name"] == stage if step else get_latest_mes_route(conn, sample_id) is None


def positive_id(value, label):
    text = str(value).strip()
    if not text.isascii() or not text.isdecimal() or len(text) > 19 or not 0 < int(text) < 2**63:
        raise ValueError(f"{label} must be a positive integer")
    return int(text)


def next_record_no(conn, sample_id, stage, layer):
    return conn.execute(
        """SELECT COALESCE(MAX(record_no),0)+1 FROM process_records
           WHERE sample_id=? AND stage=? AND layer_name=?""", (sample_id, stage, layer)
    ).fetchone()[0]


def lookup_process_sample(query_params):
    stage = query_params.get("stage", ["发料"])[0].strip() or "发料"
    with db_session() as conn:
        conn.execute("BEGIN")
        sample = find_process_sample(conn, query_params.get("query", [""])[0])
        if not sample:
            raise ValueError("未找到对应的建档样品")
        sid = sample["id"]
        step = get_current_mes_step(conn, sid)
        legacy = []
        if step:
            if step["step_name"] != stage:
                raise ValueError(f"该样品当前应在{step['step_name']}段填写")
            layer = step["layer_name"]
            row = conn.execute(
                """SELECT r.id, r.record_no FROM process_records r
                   JOIN mes_record_links l ON l.process_record_id=r.id
                   WHERE l.sample_step_id=? AND r.sample_id=? AND r.status='draft'
                   ORDER BY r.id DESC LIMIT 1""", (step["id"], sid)
            ).fetchone()
            number = row["record_no"] if row else next_record_no(conn, sid, stage, layer)
            old = conn.execute(
                """SELECT r.id FROM process_records r LEFT JOIN mes_record_links l ON l.process_record_id=r.id
                   WHERE r.sample_id=? AND r.stage=? AND r.layer_name=? AND l.process_record_id IS NULL
                   ORDER BY r.record_no""", (sid, stage, layer)
            ).fetchall()
            legacy = [process_record_payload(record_by_id(conn, r["id"])) for r in old]
        else:
            if get_latest_mes_route(conn, sid):
                raise ConflictError("该样品当前没有可提交的工步，请核对路线")
            layer = normalize_process_layer_name(query_params.get("layer_name", [""])[0])
            number = positive_id(query_params.get("record_no", ["1"])[0], "record_no")
            row = conn.execute(
                """SELECT id FROM process_records WHERE sample_id=? AND stage=?
                   AND layer_name=? AND record_no=?""", (sid, stage, layer, number)
            ).fetchone()
        return {
            "sample": row_dict(sample), "layer_name": layer, "record_no": number,
            "sample_step_id": step["id"] if step else None,
            "step_sequence_no": step["step_sequence_no"] if step else None,
            "record": process_record_payload(record_by_id(conn, row["id"])) if row else None,
            "legacy_records": legacy,
        }


def save_process_record(payload, *, update=False):
    sid = positive_id(payload.get("sample_id"), "sample_id")
    record_id = payload.get("id")
    if record_id is not None:
        record_id = positive_id(record_id, "id")
    if update and record_id is None:
        raise ValueError("更新草稿需要记录编号")
    step_id = payload.get("sample_step_id")
    if step_id is not None:
        step_id = positive_id(step_id, "sample_step_id")
    stage = optional_text(payload, "stage") or "发料"
    status = optional_text(payload, "status") or "draft"
    if not step_id and stage not in STANDARD_STAGES:
        raise ValueError("unsupported process stage")
    if status not in {"draft", "submitted"}:
        raise ValueError("unsupported process status")
    details = payload.get("details", {})
    if not isinstance(details, dict):
        raise ValueError("details must be an object")
    details_json = json.dumps(details, ensure_ascii=False, sort_keys=True, allow_nan=False)
    layer = optional_text(payload, "layer_name") or extract_process_layer_name(details_json)
    number = payload.get("record_no")
    if number is not None:
        number = positive_id(number, "record_no")
    fields = tuple(optional_text(payload, k) for k in ("substrate_type", "resistance_type", "wafer_thickness"))
    fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        sample = conn.execute("SELECT * FROM samples WHERE id=?", (sid,)).fetchone()
        if not sample:
            raise ValueError("未找到对应的建档样品")
        existing = record_by_id(conn, record_id) if record_id else None
        if record_id and not existing:
            raise LookupError("process record id not found")
        route = get_latest_mes_route(conn, sid)
        if route and step_id is None:
            raise ValueError("该样品已绑定工艺路线，请重新查询并提交 sample_step_id")
        if step_id:
            completed = conn.execute(
                "SELECT * FROM mes_record_links WHERE sample_step_id=? AND completion=1", (step_id,)
            ).fetchone()
            if completed:
                if completed["submission_sha256"] == fingerprint:
                    return process_record_payload(record_by_id(conn, completed["process_record_id"]))
                raise ConflictError("该工步已经提交，不能覆盖或重复推进")
            step = get_current_mes_step(conn, sid)
            if not step or step["id"] != step_id or step["step_name"] != stage or step["layer_name"] != layer:
                raise ConflictError("样品、图层或工步已变化，请重新查询")
            if step["form_kind"] and not payload.get("flow_revision"):
                raise ConflictError("请重新核对当前路线版本")
            check_flow_revision(conn, sid, payload)
            operator = payload.get("operator", "")
            if not isinstance(operator, str):
                raise ValueError("操作人应为文本")
            operator = operator.strip()
            if (step["form_kind"] or "flow_revision" in payload) and not operator:
                raise ValueError("请填写实际操作人")
            operator = operator or sample["owner"] or ""
            performed_at = flow_time(payload.get("performed_at", ""))
            if step["form_kind"] == "custom" or stage not in STANDARD_STAGES:
                check_parameters(json.loads(step["parameters_json"]), details.get("parameters", {}),
                                 draft=status == "draft")
            if any(optional_text(details, key) not in ("", layer) for key in ("layer", "processLayer")):
                raise ConflictError("表单图层与当前工步不一致")
            if record_id and not update:
                raise ValueError("请使用 PUT 更新已关联的草稿")
            if not existing:
                draft = conn.execute("SELECT 1 FROM mes_record_links WHERE sample_step_id=?", (step_id,)).fetchone()
                if draft:
                    raise ConflictError("此工步已有草稿，请重新查询")
                available = next_record_no(conn, sid, stage, layer)
                if number is not None and number != available:
                    raise ConflictError("记录次数已变化，请重新查询")
                number = available
        elif not existing:
            number = number or 1
            old = conn.execute(
                "SELECT id FROM process_records WHERE sample_id=? AND stage=? AND layer_name=? AND record_no=?",
                (sid, stage, layer, number)
            ).fetchone()
            if old:
                existing = record_by_id(conn, old["id"])
        if existing:
            if (existing["sample_id"] != sid or existing["stage"] != stage
                    or existing["sample_step_id"] != step_id or existing["layer_name"] != layer
                    or (number is not None and existing["record_no"] != number)):
                raise ConflictError("记录与当前样品或工步不一致")
            if step_id and existing["status"] != "draft":
                raise ConflictError("只能更新未提交的草稿")
            number = existing["record_no"]
        label = optional_text(payload, "record_label") or f"第{number}次记录"
        timestamp = now_iso()
        values = (sample["sample_uid"], sample["sample_display_code"], label, *fields, details_json, status, timestamp)
        if existing:
            record_id = existing["id"]
            conn.execute(
                """UPDATE process_records SET sample_uid=?,sample_display_code=?,record_label=?,
                   substrate_type=?,resistance_type=?,wafer_thickness=?,details_json=?,status=?,updated_at=?
                   WHERE id=?""", (*values, record_id)
            )
        else:
            record_id = conn.execute(
                """INSERT INTO process_records(sample_uid,sample_display_code,record_label,
                   substrate_type,resistance_type,wafer_thickness,details_json,status,updated_at,
                   sample_id,stage,layer_name,record_no,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (*values, sid, stage, layer, number, timestamp)
            ).lastrowid
            if step_id:
                conn.execute(
                    """INSERT INTO mes_record_links(process_record_id,sample_step_id,linked_at,operator)
                       VALUES (?,?,?,?)""", (record_id, step_id, timestamp, operator)
                )
        if step_id:
            conn.execute("UPDATE mes_sample_steps SET operator=?,performed_at=?,updated_at=? WHERE id=?",
                         (operator, performed_at, timestamp, step_id))
            if existing:
                conn.execute("UPDATE mes_record_links SET operator=? WHERE process_record_id=?",
                             (operator, record_id))
        if step_id and status == "submitted":
            conn.execute(
                """UPDATE mes_record_links SET completion=1,submission_sha256=?
                   WHERE process_record_id=? AND sample_step_id=?""", (fingerprint, record_id, step_id)
            )
            complete_mes_step_from_process_record(conn, sid, step_id, operator=operator)
        return process_record_payload(record_by_id(conn, record_id))
