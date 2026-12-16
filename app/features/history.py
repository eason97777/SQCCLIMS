"""Append-only research records. Plans and methods never advance MES."""
import json
from datetime import datetime, timezone

from app.db import db_session
from app.errors import ConflictError
from app.validation import now_iso, rows_dict


def _number(value, field, minimum=1):
    raw = str(value)
    if not raw.isascii() or not raw.isdigit() or len(raw) > 19 or not minimum <= int(raw) < 2**63:
        raise ValueError(f"{field} 无效")
    return int(raw)


def _text(data, key, required=False):
    value = data.get(key, "")
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"{key} 需要有效文本")
    return value.strip()


def _utc(value):
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
        if dt.tzinfo is None:
            raise ValueError
        return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (ValueError, OverflowError):
        raise ValueError("请提供带时区的完整日期和时间") from None


def _row(row):
    item = dict(row)
    for key in ("parameters", "steps"):
        if key + "_json" in item:
            item[key] = json.loads(item.pop(key + "_json"))
    return item


def _sample(conn, sid):
    row = conn.execute("SELECT sample_code FROM samples WHERE id=?", (sid,)).fetchone()
    if row is None:
        raise LookupError("找不到该样品")
    return row["sample_code"]


def _chip(conn, sid, value):
    if value in ("", None):
        return None
    cid = _number(value, "chip_id")
    if not conn.execute("SELECT 1 FROM chips WHERE id=? AND sample_id=?", (cid, sid)).fetchone():
        raise ValueError("Chip 与样品不匹配")
    return cid


def _operation(conn, sid, item, *, planned=False):
    if not isinstance(item, dict):
        raise ValueError("工步必须为对象")
    name = _text(item, "name", True)
    instruction = _text(item, "instruction")
    method_id = None
    if item.get("method_id") not in (None, ""):
        method_id = _number(item["method_id"], "method_id")
        method = conn.execute("SELECT * FROM research_methods WHERE id=?", (method_id,)).fetchone()
        if not method or name != method["name"]:
            raise ValueError("请核对模板版本及工步名称")
        instruction = instruction or method["instruction"]
    if not planned and not instruction:
        raise ValueError("请填写操作说明")
    params = item.get("parameters", {})
    if not isinstance(params, dict) or any(not key.strip() for key in params):
        raise ValueError("参数请按名称填写")
    if method_id:
        from app.features.mes import _parameters, check_parameters
        if instruction != method["instruction"]:
            raise ValueError("说明与所选方法版本不符")
        definition = _parameters(json.loads(method["parameters_json"]), legacy=True)
        params = _parameters(params, legacy=True)
        if planned and not params:
            params = definition
        check_parameters(definition, params, plan=planned)
    return dict(name=name, instruction=instruction, parameters=params, method_id=method_id,
                chip_id=_chip(conn, sid, item.get("chip_id")))


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True)


def add_history(payload):
    sid = _number(payload.get("sample_id"), "sample_id")
    action = _text(payload, "action", True)
    operator = _text(payload, "operator", True)
    reason = _text(payload, "reason")
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _sample(conn, sid)
        if action == "step":
            table = "research_steps"
            values = _operation(conn, sid, payload)
            values.update(sample_id=sid, operator=operator, reason=reason,
                          request_uid=_text(payload, "request_uid", True),
                          performed_at=_utc(_text(payload, "performed_at")),
                          parameters_json=_json(values.pop("parameters")))
            existing = conn.execute("SELECT * FROM research_steps WHERE request_uid=?",
                                    (values["request_uid"],)).fetchone()
            if existing:
                if any(existing[k] != value for k, value in values.items()):
                    raise ConflictError("提交编号已使用且内容不同，请先核对原记录")
                return _row(existing)
        else:
            expected = _number(payload.get("expected_revision"), "expected_revision", 0)
            values = dict(sample_id=sid, reason=reason)
            if action == "relation":
                other = _number(payload.get("related_id"), "related_id")
                _sample(conn, other)
                state = _text(payload, "state", True)
                if other == sid or not reason or state not in ("confirmed", "withdrawn") or (not expected and state == "withdrawn"):
                    raise ValueError("请核对关联样品、状态和依据")
                latest = conn.execute("""SELECT MAX(revision) FROM sample_relations
                    WHERE min(sample_id,related_id)=? AND max(sample_id,related_id)=?""",
                    sorted((sid, other))).fetchone()[0] or 0
                if latest != expected:
                    raise ConflictError("实物关系已变化，请刷新核对")
                rid = conn.execute("""INSERT INTO sample_relations(sample_id,related_id,relation,state,
                         operator,reason,revision,created_at) VALUES (?,?,?,?,?,?,?,?)""",
                    (sid,other,_text(payload,"relation",True),state,operator,reason,latest+1,now_iso())).lastrowid
                return dict(conn.execute("SELECT * FROM sample_relations WHERE id=?", (rid,)).fetchone())
            if action == "metric":
                name, unit = _text(payload,"name",True), _text(payload,"unit",True)
                latest = conn.execute("SELECT MAX(revision) FROM metric_definitions WHERE name=? AND unit=?",
                                      (name,unit)).fetchone()[0] or 0
                if latest != expected:
                    raise ConflictError("指标版本已变化，请刷新核对")
                rid = conn.execute("""INSERT INTO metric_definitions
                    (name,unit,definition,operator,reason,revision,created_at) VALUES (?,?,?,?,?,?,?)""",
                    (name,unit,_text(payload,"definition",True),operator,_text(payload,"reason",True),
                     latest+1,now_iso())).lastrowid
                return dict(conn.execute("SELECT * FROM metric_definitions WHERE id=?", (rid,)).fetchone())
            if action == "profile":
                table = "research_profiles"
                kind = _text(payload, "kind") or "unknown"
                if kind not in ("wafer", "piece", "chip", "unknown"):
                    raise ValueError("实物类型无效")
                values["kind"] = kind
                for key in ("purpose", "owner", "physical_uid", "origin", "aliases", "design", "group_name", "batch_ref"):
                    values[key] = _text(payload, key)
            elif action == "plan":
                table = "research_plans"
                steps = payload.get("steps")
                if not isinstance(steps, list):
                    raise ValueError("计划必须为有序工步列表")
                values["steps_json"] = _json([_operation(conn, sid, op, planned=True) for op in steps])
            elif action == "method":
                table = "research_methods"
                if payload.get("method_id") not in (None, "") or payload.get("chip_id") not in (None, ""):
                    raise ValueError("方法定义不能绑定其他方法或具体 Chip")
                op = _operation(conn, sid, payload)
                from app.features.mes import _parameters
                op["parameters"] = _parameters(op["parameters"], legacy=True)
                values = dict(name=op["name"], instruction=op["instruction"],
                              parameters_json=_json(op["parameters"]))
            else:
                raise ValueError("未识别的履历操作")
            # All identifiers here and below come from the fixed branches above.
            key = "name" if action == "method" else "sample_id"
            latest = conn.execute(f"SELECT MAX(revision) FROM {table} WHERE {key}=?",
                                  (values[key],)).fetchone()[0] or 0
            if latest != expected:
                raise ConflictError("已有更新，请刷新后核对版本")
            if expected and not reason:
                raise ValueError("变更请填写原因")
            values.update(operator=operator, revision=expected + 1, reason=reason)

        values["created_at"] = now_iso()
        fields = ", ".join(values)
        params = ", ".join(":" + key for key in values)
        rid = conn.execute(f"INSERT INTO {table} ({fields}) VALUES ({params})", values).lastrowid
        return _row(conn.execute(f"SELECT * FROM {table} WHERE id=?", (rid,)).fetchone())


def get_history(query):
    def param(key):
        items = query.get(key, [""])
        if len(items) != 1:
            raise ValueError(f"{key} 只能指定一次")
        return items[0]

    sid = _number(param("sample_id"), "sample_id")
    at = _utc(param("at"))
    step_id = _number(param("step_id"), "step_id") if param("step_id") else None
    with db_session() as conn:
        conn.execute("BEGIN")
        project = _sample(conn, sid)
        cid = _chip(conn, sid, param("chip_id"))
        members = rows_dict(conn.execute(
            """SELECT s.id, s.sample_uid, s.sample_display_code, s.status, p.id AS profile_id,
                      p.purpose, p.owner, p.physical_uid, p.design, p.group_name
               FROM samples s LEFT JOIN research_profiles p ON p.id=(
                   SELECT id FROM research_profiles WHERE sample_id=s.id ORDER BY revision DESC LIMIT 1
               ) WHERE s.sample_code=? ORDER BY s.id""", (project,)))
        project_info = {"sample_code": project, "samples": members}
        for field in ("purpose", "owner"):
            row = conn.execute(f"""SELECT p.{field} FROM research_profiles p
                JOIN samples s ON p.sample_id=s.id WHERE s.sample_code=? AND p.{field}<>''
                ORDER BY p.id DESC LIMIT 1""", (project,)).fetchone()
            project_info[field] = row[0] if row else ""
        result = {"project": project_info}
        result["relations"] = rows_dict(conn.execute("""SELECT * FROM sample_relations
            WHERE sample_id=? OR related_id=? ORDER BY id DESC""",(sid,sid)))
        result["metrics"] = rows_dict(conn.execute("SELECT * FROM metric_definitions ORDER BY id DESC"))
        for field in ("profiles", "plans"):
            result[field] = [_row(r) for r in conn.execute(
                f"SELECT * FROM research_{field} WHERE sample_id=? ORDER BY revision DESC", (sid,))]
        result["methods"] = [_row(r) for r in conn.execute(
            "SELECT * FROM research_methods ORDER BY name, revision DESC")]

        steps = [_row(r) for r in conn.execute(
            """SELECT * FROM research_steps WHERE sample_id=?
               AND (? IS NULL OR chip_id IS NULL OR chip_id=?)
               AND (? IS NULL OR id=?) ORDER BY performed_at, id""", (sid, cid, cid, step_id, step_id))]
        if step_id and not steps:
            raise LookupError("当前范围没有该工步")
        if step_id and steps[0]["chip_id"]:
            cid = steps[0]["chip_id"]

        # Missing and simultaneous timestamps cannot establish precedence.
        result["steps"], result["undated_steps"] = [], []
        for step in steps:
            when = _utc(step["performed_at"])
            if not when or when == at:
                result["undated_steps"].append(step)
            elif not at or when < at:
                result["steps"].append(step)
        result["chips"] = rows_dict(conn.execute(
            "SELECT * FROM chips WHERE sample_id=? AND (? IS NULL OR id=?) ORDER BY id", (sid, cid, cid)))
        runs = rows_dict(conn.execute(
            """SELECT r.id, r.chip_id, c.chip_uid, r.run_uid, r.tested_at, r.status
               FROM chip_runs r JOIN chips c ON c.id=r.chip_id
               WHERE c.sample_id=? AND (? IS NULL OR c.id=?) ORDER BY r.tested_at, r.id""", (sid, cid, cid)))
        start = _utc(steps[0]["performed_at"]) if step_id else ""
        result["runs"] = [r for r in runs if (not at or _utc(r["tested_at"]) <= at)
                          and (not step_id or (start and _utc(r["tested_at"]) > start))]
        mes_id = _number(param("sample_step_id"), "sample_step_id") if param("sample_step_id") else None
        if mes_id and step_id:
            raise ValueError("请只选择一个工步")
        mes = rows_dict(conn.execute(
            """SELECT m.id,m.layer_name,m.step_name,m.completed_at,m.performed_at,m.chip_ids_json,
                      m.chip_id,m.method_id,m.status,m.operator,p.id AS record_id,p.details_json
               FROM mes_sample_steps m
               LEFT JOIN mes_record_links l ON l.sample_step_id=m.id AND l.completion=1
               LEFT JOIN process_records p ON p.id=l.process_record_id AND p.sample_id=m.sample_id
               WHERE m.sample_id=? AND m.status!='removed' AND (? IS NULL OR m.id=?)
               ORDER BY m.sample_route_id,m.layer_sequence_no,m.step_sequence_no""", (sid, mes_id, mes_id)))
        result["mes_steps"], result["undated_mes"] = [], []
        for item in mes:
            targets = json.loads(item.pop("chip_ids_json")) or ([item["chip_id"]] if item["chip_id"] else [])
            item["chip_ids"] = targets
            if cid and targets and cid not in targets:
                continue
            when = _utc(item["performed_at"])
            if mes_id:
                if not item["record_id"]:
                    raise ValueError("只能反查实际执行的工步")
                result["chips"] = [c for c in result["chips"] if not targets or c["id"] in targets]
                result["runs"] = [r for r in result["runs"] if when and _utc(r["tested_at"]) > when
                                  and (not targets or r["chip_id"] in targets)]
            if not at or (item["record_id"] and when and when < at):
                result["mes_steps"].append(item)
            elif item["record_id"] and (not when or when == at):
                result["undated_mes"].append(item)
        if mes_id and not result["mes_steps"] and not result["undated_mes"]:
            raise LookupError("当前范围没有该执行工步")
        return result
