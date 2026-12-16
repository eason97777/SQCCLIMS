"""Reproducible stage and chip reports with explicit selection and source identities."""
from collections import defaultdict
from datetime import datetime
import hashlib
import json

from app.db import db_session
from app.errors import ConflictError
from app.features.processing import fetch_processing_source, summarize_values
from app.validation import now_iso, rows_dict


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _instant(text):
    if text:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if not stamp.tzinfo:
            raise ValueError("请提供带时区的时间")
        return stamp


def _request(body):
    ids = body.get("sample_ids")
    if (not isinstance(ids, list) or not ids or any(type(i) is not int or not 0 < i < 2**63 for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("请明确选择样品，不得重复")
    opts = {"sample_ids": sorted(ids)}
    for name in ("question", "operator", "metric_name", "unit", "design", "channel",
                 "device_id", "condition_key", "source", "since", "until", "fab_parameter",
                 "evidence_metric", "evidence_unit", "fab_method_id", "fab_unit", "revision_reason",
                 "inline_metric", "inline_unit", "offline_metric", "offline_unit"):
        val = body.get(name, "")
        if not isinstance(val, str):
            raise ValueError(f"请核对 {name}")
        opts[name] = val.strip()
    opts["source"] = opts["source"] or "manual"
    if opts["source"] not in ("manual", "parsed", "observation", "chip"):
        raise ValueError("请选择有效来源")
    required = ["question", "operator", "metric_name", "unit"]
    kinds = body.get("required_kinds", [])
    if not isinstance(kinds, list) or any(k not in ("inline", "offline") for k in kinds):
        raise ValueError("请核对表征场景")
    opts["required_kinds"] = sorted(set(kinds))
    for kind in opts["required_kinds"]:
        for suffix in ("metric", "unit"):
            key = kind + "_" + suffix
            opts[key] = opts[key] or opts["evidence_" + suffix]
    scopes = body.get("scopes", ["chip"])
    if not isinstance(scopes, list) or not scopes or any(
            scope not in ("chip", "site", "die", "wafer", "region", "witness") for scope in scopes):
        raise ValueError("请明确选择证据适用范围")
    opts["scopes"] = sorted(set(scopes))
    opts["require_position"] = body.get("require_position", False)
    if type(opts["require_position"]) is not bool:
        raise ValueError("位置要求必须是布尔值")
    if opts["fab_method_id"] and not (opts["fab_method_id"].isascii() and opts["fab_method_id"].isdigit()):
        raise ValueError("请核对方法版本编号")
    if (opts["fab_method_id"] or opts["fab_unit"]) and not opts["fab_parameter"]:
        raise ValueError("限定方法或单位时请指定工艺参数")
    if opts["source"] == "chip":
        required.extend(["design", "channel", "condition_key"])
    elif kinds or opts["fab_parameter"] or opts["require_position"]:
        raise ValueError("工艺与表征配对仅用于 Chip 联合分析")
    if any(not opts[k] for k in required):
        raise ValueError("请填写问题、操作人、指标、单位和所需可比条件")
    start, end = _instant(opts["since"]), _instant(opts["until"])
    if start and end and start >= end:
        raise ValueError("开始时间必须早于截止时间")
    choices = body.get("selected_results", {})
    if not isinstance(choices, dict) or any(not k.isdecimal() or type(v) is not int or v < 1
                                            for k, v in choices.items()):
        raise ValueError("请按 Chip 编号选择结果")
    opts["selected_results"] = choices
    return opts


def _within(opts, value):
    if not (opts["since"] or opts["until"]):
        return True
    try:
        t = _instant(value)
    except ValueError:
        return False
    return bool(t and (not opts["since"] or _instant(opts["since"]) <= t)
                and (not opts["until"] or t < _instant(opts["until"])))


def _active_parsed(conn, sid, cache):
    if sid not in cache:
        cache[sid] = {r["source_row_id"]: r for r in fetch_processing_source(conn, sid)
                      if r["source"] == "parsed" and r["input_file_id"]}
    return cache[sid]


def _evidence(conn, ids):
    # Select the latest revision before checking state, including withdrawals.
    rows = conn.execute("""
        SELECT o.*, s.layer, s.die_code, s.cell, s.x, s.y, w.version AS map_version,
               r.raw_data_id, r.parsed_data_id, r.record_index, p.parser_version
        FROM observations o
        LEFT JOIN map_sites s ON s.id=o.site_id
        LEFT JOIN wafer_maps w ON w.id=s.map_id
        LEFT JOIN parsed_records r ON r.id=o.parsed_record_id
        LEFT JOIN parsed_data p ON p.id=r.parsed_data_id
        WHERE o.id IN (SELECT MAX(id) FROM observations GROUP BY link_uid)
        AND o.state='confirmed' ORDER BY o.id""")
    active = {}
    for row in rows:
        if row["sample_id"] not in ids:
            continue
        item = dict(row)
        if row["parsed_record_id"]:
            sid = row["source_sample_id"]
            if row["parsed_record_id"] not in _active_parsed(conn, sid, active):
                continue
            source = active[sid][row["parsed_record_id"]]
            item.update(input_file_id=source["input_file_id"], sha256=source["sha256"])
            key = f"parsed:{row['parsed_record_id']}"
        elif row["test_data_id"]:
            key = f"manual:{row['test_data_id']}"
        else:
            key = f"image:{row['characterization_file_id']}:{row['locator_json']}:{row['metric']}"
        yield dict(item, source_key=key)


def _stage(conn, opts, evidence):
    if opts["source"] in ("observation", "parsed"):
        seen = set()
        for item in evidence:
            if opts["source"] == "parsed" and not item["parsed_record_id"]:
                continue
            if item["metric"] != opts["metric_name"] or item["unit"] != opts["unit"]:
                continue
            if item["defect_state"] in ("failed","uncovered") or item["value"] is None or not _within(opts, item["observed_at"]):
                continue
            key = (item["sample_id"], item["source_key"])
            if key not in seen:
                seen.add(key)
                yield dict(item, key=item["source_key"], included=True)
    else:
        for sid in opts["sample_ids"]:
            for m in fetch_processing_source(conn, sid, opts["metric_name"]):
                if m["source"] != opts["source"] or not _within(opts, m["measured_at"]):
                    continue
                if m["unit"] == opts["unit"]:
                    yield dict(m, value=m["numeric_value"], included=True,
                               key=f"{m['source']}:{m['source_row_id']}")


def _steps_at(conn, sid, cid, tested_at):
    """Only actual times strictly before the test establish prior treatment."""
    target_time = _instant(tested_at)
    records = rows_dict(conn.execute("""
        SELECT * FROM research_steps WHERE sample_id=? AND (chip_id IS NULL OR chip_id=?)
        ORDER BY id""", (sid, cid)))
    for mes in conn.execute("""
            SELECT m.id AS sample_step_id, m.step_name AS name, m.performed_at, m.method_id, m.chip_id,
                   m.chip_ids_json, m.layer_name, m.operator, p.id AS record_id, p.details_json
            FROM mes_sample_steps m JOIN mes_record_links l ON l.sample_step_id=m.id AND l.completion=1
            JOIN process_records p ON p.id=l.process_record_id AND p.sample_id=m.sample_id
            WHERE m.sample_id=? AND m.status='completed' AND p.status='submitted' ORDER BY m.id""", (sid,)):
        step = dict(mes)
        targets = json.loads(step.pop("chip_ids_json")) or ([step["chip_id"]] if step["chip_id"] else [])
        if targets and cid not in targets:
            continue
        detail = json.loads(step["details_json"])
        params = detail.get("parameters")
        step.update(chip_ids=targets, parameters_json=_json(params if isinstance(params, dict) else detail))
        records.append(step)
    prior, uncertain = [], []
    for row in records:
        when = _instant(row["performed_at"])
        if not when or when == target_time:
            uncertain.append(row)
        elif when < target_time:
            prior.append(row)
    prior.sort(key=lambda r: _instant(r["performed_at"]))
    return prior, uncertain


def _fab_check(steps, opts):
    # A name-only presence query on one sample is not proof of cross-route equivalence.
    param = opts["fab_parameter"]
    if not param:
        return []
    if len(opts["sample_ids"]) > 1 and not (opts["fab_method_id"] and opts["fab_unit"]):
        return ["fab_unverified"]
    found = matches = 0
    for step in steps:
        field = json.loads(step["parameters_json"]).get(param)
        if field is None or field == "" or (isinstance(field, dict) and field.get("value") in (None, "")):
            continue
        found += 1
        if opts["fab_method_id"] and str(step.get("method_id")) != opts["fab_method_id"]:
            continue
        if opts["fab_unit"] and (not isinstance(field, dict) or field.get("unit") != opts["fab_unit"]):
            continue
        matches += 1
        step["fab_match"] = True
    if matches > 1:
        return ["fab_ambiguous"]
    if not matches:
        return ["fab_unverified" if found else "fab_missing"]
    return []


def _select_evidence(opts, kind, candidates, steps, selected):
    matches, failures = {}, set()
    for item in candidates:
        if item["kind"] != kind:
            continue
        if item["scope"] not in opts["scopes"]:
            failures.add("scope")
            continue
        if item["value"] is None or not item["unit"] or item["defect_state"] in ("failed", "uncovered"):
            failures.add("incomplete")
            continue
        if any(opts[kind + "_" + field] and opts[kind + "_" + field] != item[field]
               for field in ("metric", "unit")):
            failures.add("conditions")
            continue
        if ((item["test_data_id"] and selected["test_data_id"] == item["test_data_id"])
                or (item["parsed_record_id"] and selected["parsed_record_id"] == item["parsed_record_id"])):
            failures.add("self")
            continue
        if not item["observed_at"] or _instant(item["observed_at"]) >= _instant(selected["tested_at"]):
            failures.add("time")
            continue
        if any(item[key] and not any(s.get(name) == item[key] for s in steps)
               for key, name in (("step_id", "id"), ("sample_step_id", "sample_step_id"))):
            failures.add("step")
            continue
        matches[item["source_key"]] = item
    if matches:
        failures = set() if len(matches) == 1 else {"ambiguous"}
    elif not failures:
        failures.add("missing")
    return list(matches.values()), [kind + "_" + f for f in sorted(failures)]


def _chip_rows(conn, opts, evidence):
    choices = dict(opts["selected_results"])
    by_chip = defaultdict(list)
    for item in evidence:
        by_chip[item["chip_id"]].append(item)
    active = {}
    chips = conn.execute("SELECT * FROM chips WHERE design=? ORDER BY id", (opts["design"],))
    for chip in chips:
        sid, cid = chip["sample_id"], chip["id"]
        if sid not in opts["sample_ids"]:
            continue
        results = rows_dict(conn.execute("""
            SELECT t.*,r.run_uid,r.status,r.invalid_reason,r.tested_at,r.conditions_json,r.condition_key
            FROM chip_results t JOIN chip_runs r ON r.id=t.run_id
            WHERE r.chip_id=? AND t.metric=? AND t.unit=? AND t.channel=? AND r.condition_key=?
            AND t.device_id=? ORDER BY r.tested_at,r.id,t.id
        """, (cid, opts["metric_name"], opts["unit"], opts["channel"], opts["condition_key"], opts["device_id"])))
        results = [r for r in results if _within(opts, r["tested_at"])]
        for r in results:
            r["exclusion"] = ""
            if r["parsed_record_id"]:
                source = _active_parsed(conn, sid, active).get(r["parsed_record_id"])
                if not source:
                    r["exclusion"] = "stale"
                else:
                    r.update(input_file_id=source["input_file_id"], parsed_data_id=source["parsed_data_id"],
                             record_index=source["record_index"])
            if r["device_id"] and not r["channel_ref"]:
                r["exclusion"] = "channel_ref"
            if not r["exclusion"] and (r["status"] != "valid" or r["value"] is None):
                r["exclusion"] = "invalid"
        valid = [r for r in results if not r["exclusion"]]
        chosen = choices.pop(str(cid), None)
        if chosen is not None:
            valid = [r for r in valid if r["id"] == chosen]
            if not valid:
                raise ConflictError("所选结果与当前范围或有效状态不符")
        reasons = []
        if opts["require_position"] and not all(chip[k] for k in ("wafer_uid", "die_code", "mapping_ref")):
            reasons.append("position_missing")
        if chip["selection"] in ("unselected", "unable"):
            reasons.append(chip["selection"])
        if not results:
            reasons.append("missing")
        elif not valid:
            reasons.append("no_valid_result")
        elif len(valid) > 1:
            reasons.append("choose_result")
        selected = valid[0] if len(valid) == 1 else None
        for row in results:
            if not row["exclusion"] and row is not selected:
                row["exclusion"] = "not_chosen" if selected else "choose_result"
        steps, uncertain, linked = [], [], []
        if selected:
            steps, uncertain = _steps_at(conn, sid, cid, selected["tested_at"])
            reasons.extend(_fab_check(steps, opts))
            for kind in opts["required_kinds"]:
                matches, failures = _select_evidence(opts, kind, by_chip[cid], steps, selected)
                linked.extend(matches)
                reasons.extend(failures)
        yield dict(key=f"chip:{cid}", sample_id=sid, chip=dict(chip), candidates=results,
                   value=selected["value"] if selected else None, result_id=selected["id"] if selected else None,
                   included=not reasons, reasons=reasons, evidence=linked, steps=steps, uncertain_steps=uncertain)
    if choices:
        raise ConflictError("结果选择包含范围之外的 Chip")


def _build(conn, opts, prior):
    ids = opts["sample_ids"]
    samples = []
    for sid in ids:
        sample = conn.execute("SELECT id,sample_uid,sample_code,sample_display_code FROM samples WHERE id=?",
                              (sid,)).fetchone()
        if not sample:
            raise LookupError("所选样品已不存在")
        samples.append(dict(sample))
    chip_mode = opts["source"] == "chip"
    evidence = list(_evidence(conn, ids)) if opts["source"] in ("chip", "observation", "parsed") else []
    rows = list((_chip_rows if chip_mode else _stage)(conn, opts, evidence))
    groups = defaultdict(list)
    for r in rows:
        if r["included"]:
            groups[r["sample_id"]].append(r["value"])
    for sample in samples:
        values = groups[sample["id"]]
        sample["stats"] = summarize_values(values) if values else None
    counts = dict(candidates=len(rows), included=sum(r["included"] for r in rows))
    if chip_mode:
        counts.update(
            selected=sum(r["chip"]["selection"] in ("selected", "unable") for r in rows),
            unknown=sum(r["chip"]["selection"] == "unknown" for r in rows),
            attempted=sum(any(c["status"] != "unknown" for c in r["candidates"]) for r in rows),
            valid=sum(any(c["exclusion"] in ("", "choose_result", "not_chosen") for c in r["candidates"]) for r in rows),
            wafers=len({r["chip"]["wafer_uid"] for r in rows if r["included"] and r["chip"]["wafer_uid"]}),
            sources=len({e["source_key"] for r in rows if r["included"] for e in r["evidence"]}))
    else:
        counts["sources"] = len({r["key"] for r in rows})
    def identities(items):
        return {f"{r['sample_id']}/{r['key']}": r for r in items}
    old, new = identities(prior.get("rows", [])), identities(rows)
    before, now = {s["id"] for s in prior.get("samples", [])}, set(ids)
    changes = dict(added=sorted(now-before), removed=sorted(before-now), retained=sorted(now & before))
    return dict(version="research-v2", samples=samples, rows=rows, counts=counts, sample_changes=changes,
                added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()),
                changed=sorted(key for key in new.keys() & old.keys() if new[key] != old[key]))


def _read(conn, rid):
    row = conn.execute("SELECT * FROM research_reports WHERE id=?", (rid,)).fetchone()
    if not row:
        raise LookupError("找不到报告")
    item = dict(row)
    item["request"] = json.loads(item.pop("request_json"))
    item["result"] = json.loads(item.pop("result_json"))
    return item


def create_report(body):
    opts = _request(body)
    previous = body.get("previous_id")
    if previous is not None and (type(previous) is not int or not 0 < previous < 2**63):
        raise ValueError("无效的历史报告")
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        metric_id = body.get("metric_definition_id")
        if metric_id not in (None, ""):
            if type(metric_id) is not int or not 0 < metric_id < 2**63:
                raise ValueError("指标定义编号无效")
            metric = conn.execute("SELECT * FROM metric_definitions WHERE id=? AND name=? AND unit=?",
                                  (metric_id,opts["metric_name"],opts["unit"])).fetchone()
            if not metric:
                raise ValueError("指标名称或单位与所选定义不一致")
            opts.update(metric_definition_id=metric_id, metric_definition=dict(metric))
        prior = _read(conn, previous) if previous else {}
        result = _build(conn, opts, prior.get("result", {}))
        if prior:
            result["rule_changes"] = sorted(k for k in opts if k not in ("operator", "revision_reason")
                                            and prior["request"].get(k) != opts[k])
            result["previous_digest"] = prior["input_digest"]
        request_json = _json(dict(opts, previous_id=previous))
        result_json = _json(result)
        digest = hashlib.sha256((request_json + result_json).encode()).hexdigest()
        rid = conn.execute("""INSERT INTO research_reports
            (created_at,operator,question,request_json,result_json,input_digest) VALUES (?,?,?,?,?,?)""",
            (now_iso(), opts["operator"], opts["question"], request_json, result_json, digest)).lastrowid
        conn.executemany("INSERT INTO research_report_samples(report_id,sample_id) VALUES (?,?)",
                         [(rid, sid) for sid in opts["sample_ids"]])
        return _read(conn, rid)


def get_report(rid):
    with db_session() as conn:
        return _read(conn, rid)


def list_reports():
    with db_session() as conn:
        return rows_dict(conn.execute(
            "SELECT id,question,created_at,operator,input_digest FROM research_reports ORDER BY id DESC"))
