"""Explicit Chip identities and atomic imports from existing performance files."""
import csv
import hashlib
import json
import re
from datetime import datetime, timezone

import app.config as config
from app.archive import verify_archived_uploads
from app.db import db_session
from app.errors import ConflictError
from app.features.spatial import invalidate_chip_mapping
from app.storage import resolve_data_path
from app.validation import now_iso, parse_float, rows_dict


FORMAT = "chip_csv_v1"
CHIP_FIELDS = ("wafer_uid", "die_code", "mapping_ref", "package_uid", "selection")
REQUIRED = {"chip_uid", "run_uid", "channel", "condition_key", "tested_at", "metric", "value", "unit"}
OPTIONAL = {"device_id", "status", "valid", "invalid_reason", "quality_status"}


def _id(value):
    if not re.fullmatch(r"[1-9][0-9]{0,18}", str(value)) or int(value) >= 2**63:
        raise ValueError("需要有效的记录编号")
    return int(value)


def _text(data, field, default=None):
    value = data.get(field, default)
    if not isinstance(value, str) or (default is None and not value.strip()):
        raise ValueError(f"请核对 {field}")
    return value.strip()


def _chip(conn, row):
    item = dict(row)
    changes = rows_dict(conn.execute(
        "SELECT * FROM chip_revisions WHERE chip_id=? ORDER BY revision DESC", (item["id"],)
    ))
    for change in changes:
        change["previous"] = json.loads(change.pop("previous_json"))
    return dict(item, revision=changes[0]["revision"] if changes else 0, revisions=changes)


def get_chips(query):
    sample = query.get("sample_id", [""])[0]
    uid = query.get("chip_uid", [""])[0].strip()
    if not sample and not uid:
        raise ValueError("请指定样品或 Chip 编号")
    sid = _id(sample) if sample else None
    with db_session() as conn:
        return [_chip(conn, r) for r in conn.execute(
            """SELECT * FROM chips WHERE (? IS NULL OR sample_id=?) AND (?='' OR chip_uid=?)
               ORDER BY chip_uid""", (sid, sid, uid, uid)
        )]


def create_chip(payload):
    sid = _id(payload.get("sample_id"))
    uid, design, operator = (_text(payload, k) for k in ("chip_uid", "design", "operator"))
    reason = _text(payload, "reason", "")
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM samples WHERE id=?", (sid,)).fetchone():
            raise LookupError("找不到样品")
        row = conn.execute("SELECT * FROM chips WHERE chip_uid=?", (uid,)).fetchone()
        if row and (row["sample_id"] != sid or row["design"] != design):
            raise ConflictError("Chip 编号已属于其他样品或设计。跨项目重号请使用带项目限定的唯一实物编号。")
        old = _chip(conn, row) if row else {"selection": "unknown"}
        data = {k: _text(payload, k, old.get(k, "")) for k in CHIP_FIELDS}
        if data["selection"] not in ("unknown", "unselected", "selected", "unable"):
            raise ValueError("请核对选测状态")
        if data["die_code"] and not (data["wafer_uid"] and data["mapping_ref"]):
            raise ValueError("确认 Die 需要晶圆编号和映射依据")
        data.update(sample_id=sid, chip_uid=uid, design=design, operator=operator,
                    reason=reason, created_at=now_iso())
        if row:
            if all(data[k] == old[k] for k in CHIP_FIELDS) and (not reason or reason == old["reason"]):
                return old
            expected = payload.get("expected_revision")
            if type(expected) is not int or expected != old["revision"]:
                raise ConflictError("编号已有不同记录，请刷新后基于当前版本更正")
            if not reason:
                raise ValueError("请提供更正依据")
            if data["wafer_uid"] != old["wafer_uid"] and old["die_code"] and not (
                    "die_code" in payload and "mapping_ref" in payload):
                raise ValueError("更正晶圆时请同时核对 Die 与映射依据")
            if any(data[k] != old[k] for k in ("wafer_uid", "die_code", "mapping_ref")):
                invalidate_chip_mapping(conn, row["id"], operator, reason)
            conn.execute(
                """INSERT INTO chip_revisions(chip_id, revision, previous_json, operator, reason, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (row["id"], expected + 1, json.dumps(dict(row), ensure_ascii=False), operator, reason,
                 data["created_at"]),
            )
            conn.execute(
                """UPDATE chips SET wafer_uid=:wafer_uid,die_code=:die_code,mapping_ref=:mapping_ref,
                   package_uid=:package_uid,selection=:selection,reason=:reason,operator=:operator
                   WHERE chip_uid=:chip_uid""", data,
            )
        else:
            if payload.get("expected_revision") is not None:
                raise ConflictError("原 Chip 已不存在，请刷新核对")
            conn.execute(
                """INSERT INTO chips(sample_id,chip_uid,design,wafer_uid,die_code,mapping_ref,
                   package_uid,selection,reason,operator,created_at)
                   VALUES (:sample_id,:chip_uid,:design,:wafer_uid,:die_code,:mapping_ref,
                   :package_uid,:selection,:reason,:operator,:created_at)""", data,
            )
        return _chip(conn, conn.execute("SELECT * FROM chips WHERE chip_uid=?", (uid,)).fetchone())


def get_chip_results(chip_id, query):
    cid = _id(chip_id)
    where, args = ["r.chip_id=?"], [cid]
    for key in ("metric", "channel", "device_id", "condition_key"):
        if query.get(key):
            where.append(key + "=?")
            args.append(query[key][0])
    with db_session() as conn:
        if not conn.execute("SELECT 1 FROM chips WHERE id=?", (cid,)).fetchone():
            raise LookupError("找不到 Chip")
        rows = rows_dict(conn.execute(
            """SELECT t.*, r.chip_id,r.run_uid,r.condition_key,r.conditions_json,r.tested_at,
                      r.status,r.invalid_reason,f.original_filename,f.relative_path,f.dataset_id
               FROM chip_runs r JOIN chip_results t ON t.run_id=r.id
               JOIN performance_dataset_files f ON f.id=t.performance_file_id WHERE """
            + " AND ".join(where) + " ORDER BY r.tested_at,r.id,t.id", args,
        ))
        for item in rows:
            item["conditions"] = json.loads(item.pop("conditions_json"))
        return rows


def _file(conn, file_id):
    row = conn.execute(
        """SELECT f.*,d.sample_id,d.storage_dir FROM performance_dataset_files f
           JOIN performance_datasets d ON d.id=f.dataset_id WHERE f.id=?""", (_id(file_id),)
    ).fetchone()
    if row is None:
        raise LookupError("找不到性能文件")
    target = resolve_data_path(row["storage_path"])
    directory = resolve_data_path(row["storage_dir"])
    if (config.UPLOAD_DIR / "performance").resolve() not in directory.parents or directory not in target.parents:
        raise ValueError("性能文件路径无效")
    if not target.is_file():
        raise LookupError("性能原件已丢失")
    return dict(row), target


def performance_file(file_id):
    with db_session() as conn:
        return _file(conn, file_id)


def _parse_row(data, conditions):
    for key in REQUIRED - {"value"}:
        _text(data, key)
    condition = conditions.get(data["condition_key"])
    if not isinstance(condition, dict) or not condition:
        raise ValueError("测试条件未确认")
    data["conditions_json"] = json.dumps(condition, sort_keys=True, ensure_ascii=False, allow_nan=False)
    try:
        timestamp = data["tested_at"]
        when = datetime.fromisoformat(timestamp[:-1] + "+00:00" if timestamp.endswith("Z") else timestamp)
        if when.tzinfo is None:
            raise ValueError
        data["tested_at"] = when.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        raise ValueError("tested_at 需要带时区的 ISO 时间") from None
    valid = data.get("valid", "")
    status = data.get("status") or {"0": "invalid", "1": "valid"}.get(valid)
    if status not in ("valid", "invalid", "failed", "unknown"):
        raise ValueError("请提供有效 status 或 valid")
    if valid and valid != ("1" if status == "valid" else "0"):
        raise ValueError("valid 与 status 冲突")
    if status in ("failed", "invalid") and not data.get("invalid_reason"):
        raise ValueError("失败或无效轮次须说明原因")
    if status == "valid" and data.get("invalid_reason"):
        raise ValueError("有效轮次不能有无效原因")
    if data.get("quality_status") and status != "valid":
        raise ValueError("仅有效结果可标记质量结论")
    data["status"] = status
    data["raw_value"] = data["value"]
    data["value"] = parse_float(data["value"], "value")
    if status == "valid" and data["value"] is None:
        raise ValueError("有效轮次缺少数值")
    for key in ("device_id", "invalid_reason", "quality_status"):
        data.setdefault(key, "")


def _inspect(conn, payload, commit):
    if payload.get("format") != FORMAT or not isinstance(payload.get("conditions"), dict):
        raise ValueError("需要 chip_csv_v1 格式和已确认的 conditions")
    file, path = _file(conn, payload.get("performance_file_id"))
    if "sample_id" in payload and _id(payload["sample_id"]) != file["sample_id"]:
        raise ValueError("文件不属于所选样品")
    content = path.read_bytes()
    sha = hashlib.sha256(content).hexdigest()
    if commit and payload.get("expected_sha256") != sha:
        raise ConflictError("原件摘要已变化，请重新预览")
    if conn.execute("SELECT 1 FROM chip_results WHERE performance_file_id=? AND sha256<>? LIMIT 1",
                    (file["id"], sha)).fetchone():
        raise ConflictError("已导入的原件内容发生变化，请核验归档副本")
    summary = dict(sha256=sha, rows_total=0, ready=0, duplicate=0, errors=[], items=[], parser_version=FORMAT)
    try:
        lines = content.decode("utf-8-sig").splitlines()
        header = next(csv.reader(lines[:1], strict=True), [])
        if (len(set(header)) != len(header) or not REQUIRED.issubset(header)
                or not {"valid", "status"}.intersection(header) or set(header) - REQUIRED - OPTIONAL):
            raise ValueError
    except (UnicodeDecodeError, csv.Error, ValueError):
        summary["errors"].append(dict(row=1, code="header", message="请核对 UTF-8 编码与 CSV 列名"))
        return summary

    runs, seen = {}, set()
    for number, line in enumerate(lines[1:], 2):
        summary["rows_total"] += 1
        try:
            fields = next(csv.reader([line], strict=True))
            if len(fields) != len(header):
                raise ValueError("列数不符或存在跨行字段")
            data = dict(zip(header, (field.strip() for field in fields)))
            _parse_row(data, payload["conditions"])
            chip = conn.execute("SELECT id FROM chips WHERE sample_id=? AND chip_uid=?",
                                (file["sample_id"], data["chip_uid"])).fetchone()
            if not chip:
                raise ValueError("该样品下找不到指定 Chip，请核对归属")
            run_key = (chip["id"], data["run_uid"])
            run = (data["condition_key"], data["conditions_json"], data["tested_at"],
                   data["status"], data["invalid_reason"])
            previous = conn.execute(
                "SELECT conditions_json FROM chip_runs WHERE condition_key=? LIMIT 1", (run[0],)
            ).fetchone()
            if previous and previous[0] != run[1]:
                raise ConflictError("同一条件键对应不同条件")
            stored = conn.execute(
                """SELECT id,condition_key,conditions_json,tested_at,status,invalid_reason
                   FROM chip_runs WHERE chip_id=? AND run_uid=?""", run_key,
            ).fetchone()
            if (stored and tuple(stored)[1:] != run) or runs.setdefault(run_key, run) != run:
                raise ConflictError("同一轮次的时间、状态或条件不一致")
            result_key = (data["channel"], data["metric"], data["device_id"])
            if run_key + result_key in seen:
                raise ConflictError("同一轮次、器件、通道及指标出现多次")
            seen.add(run_key + result_key)
            existing = stored and conn.execute(
                """SELECT performance_file_id,sha256,source_row FROM chip_results
                   WHERE run_id=? AND channel=? AND metric=? AND device_id=?""",
                (stored["id"], *result_key),
            ).fetchone()
            if existing and tuple(existing) != (file["id"], sha, number):
                raise ConflictError("该结果已存在于另一来源位置或版本")
            data.update(chip_id=chip["id"], performance_file_id=file["id"], sha256=sha,
                        source_row=number, parser_version=FORMAT, duplicate=bool(existing))
            summary["duplicate" if existing else "ready"] += 1
            summary["items"].append(data)
        except (csv.Error, ValueError, ConflictError) as exc:
            code = "conflict" if isinstance(exc, ConflictError) else "invalid"
            summary["errors"].append(dict(row=number, code=code, message=str(exc)))
    if not summary["rows_total"]:
        summary["errors"].append(dict(row=2, code="empty", message="缺少数据行"))
    if commit and not summary["errors"] and summary["ready"]:
        try:
            verify_archived_uploads([path])
        except ConflictError:
            raise ConflictError("原件归档未核验，已取消导入") from None
    return summary


def preview_import(payload):
    with db_session() as conn:
        conn.execute("BEGIN")
        return _inspect(conn, payload, False)


def commit_import(payload):
    operator = _text(payload, "operator")
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        summary = _inspect(conn, payload, True)
        if summary["errors"]:
            err = summary["errors"][0]
            error = ConflictError if err["code"] == "conflict" else ValueError
            raise error(f"第 {err['row']} 行：{err['message']}")
        ids, runs = [], set()
        for item in summary["items"]:
            if item["duplicate"]:
                continue
            item["operator"] = operator
            item["created_at"] = now_iso()
            conn.execute(
                """INSERT INTO chip_runs(chip_id,run_uid,condition_key,conditions_json,tested_at,
                   status,invalid_reason,created_at) VALUES (:chip_id,:run_uid,:condition_key,
                   :conditions_json,:tested_at,:status,:invalid_reason,:created_at)
                   ON CONFLICT(chip_id,run_uid) DO NOTHING""", item,
            )
            item["run_id"] = conn.execute(
                "SELECT id FROM chip_runs WHERE chip_id=:chip_id AND run_uid=:run_uid", item
            ).fetchone()[0]
            runs.add(item["run_id"])
            result = conn.execute(
                """INSERT INTO chip_results(run_id,channel,device_id,metric,value,unit,performance_file_id,
                   sha256,source_row,parser_version,raw_value,quality_status,created_at,operator)
                   VALUES (:run_id,:channel,:device_id,:metric,:value,:unit,:performance_file_id,
                   :sha256,:source_row,:parser_version,:raw_value,:quality_status,:created_at,:operator)""", item,
            )
            ids.append(result.lastrowid)
        return dict(inserted=len(ids), duplicate=summary["duplicate"], run_count=len(runs), result_ids=ids)
