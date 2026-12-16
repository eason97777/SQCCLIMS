"""Independent layout, measurement attribution and append-only corrections."""
from datetime import datetime
import json
from uuid import uuid4

from app.db import db_session
from app.errors import ConflictError
from app.features.processing import fetch_processing_source
from app.validation import now_iso, parse_float, rows_dict


SOURCES = ("test_data_id", "parsed_record_id", "characterization_file_id")
TARGETS = ("site_id", "chip_id", "step_id", "sample_step_id")


def _id(value, required=False):
    if not required and value in (None, ""):
        return None
    text = str(value)
    if not text.isascii() or not text.isdecimal() or len(text) > 19 or not 0 < int(text) < 2**63:
        raise ValueError("需要有效的记录编号")
    return int(text)


def _text(data, key, required=False):
    value = data.get(key, "")
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"请核对 {key}")
    return value.strip()


def _number(data, key, required=False):
    value = data.get(key)
    if isinstance(value, bool) or isinstance(value, (list, dict)):
        raise ValueError(f"请核对 {key}")
    result = parse_float(str(value) if value is not None else None, key)
    if required and result is None:
        raise ValueError(f"缺少 {key}")
    return result


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("位置及形状须为对象")
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def _find(conn, sql, *args):
    row = conn.execute(sql, args).fetchone()
    if row is None:
        raise LookupError("记录不存在或不属于当前样品")
    return dict(row)


def _insert(conn, table, row):
    # Both the table and column lists are fixed by the call sites below.
    columns = ", ".join(row)
    bindings = ", ".join(":" + key for key in row)
    cursor = conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({bindings})", row)
    return dict(row, id=cursor.lastrowid)


def _definition(data):
    if not isinstance(data, dict):
        raise ValueError("测点须为对象")
    fields = {key: _text(data, key) for key in ("die_code", "cell", "instance", "purpose", "metric")}
    return dict(fields, layer=_text(data, "layer", True), name=_text(data, "name", True),
                x=_number(data, "x", True), y=_number(data, "y", True))


def _site(conn, map_id, data):
    fields = _definition(data)
    return _insert(conn, "map_sites", dict(fields, map_id=map_id, created_at=now_iso(),
                                           geometry_json=_object(data.get("geometry", {}))))


def list_layouts():
    with db_session() as conn:
        layouts = rows_dict(conn.execute("SELECT * FROM layout_library ORDER BY id DESC"))
        for layout in layouts:
            layout["sites"] = json.loads(layout.pop("sites_json"))
        return layouts


def create_layout(payload):
    fields = {key: _text(payload, key, True) for key in ("version", "origin", "orientation", "unit", "operator")}
    sites = payload.get("sites", [])
    if not isinstance(sites, list):
        raise ValueError("测点须为列表")
    sites = [_definition(site) for site in sites]
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM layout_library WHERE version=?", (fields["version"],)).fetchone():
            raise ConflictError("版图版本已存在，请另存为新版本")
        row = _insert(conn, "layout_library", dict(fields, created_at=now_iso(),
                      sites_json=json.dumps(sites, ensure_ascii=False, allow_nan=False)))
        del row["sites_json"]
        return dict(row, sites=sites)


def _map(conn, sid, operator, data):
    template = _id(data.get("template_id"))
    library_id = _id(data.get("library_id"))
    if library_id:
        if template or data.get("correction"):
            raise ValueError("请选择独立版图或样品版图之一")
        source = _find(conn, "SELECT * FROM layout_library WHERE id=?", library_id)
        fields = {key: source[key] for key in ("version", "origin", "orientation", "unit")}
        fields["version"] = _text(data, "version") or source["version"]
        if any(key in data and fields[key] != data[key] for key in ("origin", "orientation", "unit")):
            raise ValueError("坐标系或单位不同，请先核对版图")
    else:
        fields = {key: _text(data, key, True) for key in ("version", "origin", "orientation", "unit")}
    if template:
        # Reuse only site definitions. Never transfer observations or silently convert axes.
        source = _find(conn, "SELECT * FROM wafer_maps WHERE id=?", template)
        if any(source[k] != fields[k] for k in ("origin", "orientation", "unit")):
            raise ValueError("坐标系或单位不同，请先核对版图")
    correction = data.get("correction")
    changed = set()
    if correction is not None:
        if not template or source["sample_id"] != sid or not isinstance(correction, dict):
            raise ValueError("请选择本样品的原版图和测点")
        selected = correction.get("site_ids", [correction.get("site_id")])
        if not isinstance(selected, list) or not selected:
            raise ValueError("请指定要配置的测点")
        changed = {_id(i, True) for i in selected}
        if len(changed) != len(selected):
            raise ValueError("测点不可重复")
        if len(changed) > 1 and set(correction) - {"site_ids", "purpose", "metric", "name", "reason"}:
            raise ValueError("批量设置仅可修改名称、用途和指标")
        for key in changed:
            _find(conn, "SELECT id FROM map_sites WHERE id=? AND map_id=?", key, template)
    layout = _insert(conn, "wafer_maps", dict(fields, sample_id=sid, operator=operator, created_at=now_iso()))
    if library_id:
        for site in json.loads(source["sites_json"]):
            _site(conn, layout["id"], dict(site, geometry={"library_id": library_id, "version": source["version"]}))
    if template:
        for site in conn.execute("SELECT * FROM map_sites WHERE map_id=? ORDER BY id", (template,)):
            values = dict(site)
            geometry = json.loads(site["geometry_json"])
            if site["id"] in changed:
                for field in ("name", "layer", "cell", "instance", "die_code", "x", "y", "purpose", "metric"):
                    if field in correction:
                        values[field] = correction[field]
                geometry["correction"] = dict(version=source["version"], site_id=site["id"],
                                              reason=_text(correction, "reason", True))
            _site(conn, layout["id"], dict(values, geometry=geometry))
    return layout


def _active_records(conn, sid):
    return {r["source_row_id"] for r in fetch_processing_source(conn, sid)
            if r["source"] == "parsed" and r["input_file_id"]}


def _source(conn, row):
    if sum(row[key] is not None for key in SOURCES) != 1:
        raise ValueError("请选择一份原图、一条手录数据或一条解析记录")
    if row["characterization_file_id"]:
        file = _find(conn, "SELECT sample_id FROM characterization_files WHERE id=?", row["characterization_file_id"])
        if row["value"] is not None and (row["locator_json"] == "{}" or not row["metric"]):
            raise ValueError("图像派生数值须有指标和原图定位")
        return file["sample_id"]

    if row["test_data_id"]:
        source = _find(conn, "SELECT * FROM test_data WHERE id=?", row["test_data_id"])
    else:
        source = _find(conn, """
            SELECT m.*, p.parsed_status, f.id AS file_id
            FROM measurements m JOIN parsed_records r ON r.id=m.source_row_id
            JOIN parsed_data p ON p.id=r.parsed_data_id AND p.sample_id=m.sample_id
            JOIN raw_data d ON d.id=p.raw_data_id AND d.id=r.raw_data_id AND d.sample_id=m.sample_id
            LEFT JOIN raw_data_files f ON f.raw_data_id=d.id
                 AND f.id=CASE WHEN json_valid(p.summary_json)
                          THEN json_extract(p.summary_json, '$.source_file.file_id') END
            WHERE m.source='parsed' AND r.id=?
        """, row["parsed_record_id"])
        if row["state"] == "confirmed" and (not source["file_id"] or source["parsed_status"] != "success"
                                            or row["parsed_record_id"] not in _active_records(conn, source["sample_id"])):
            raise ValueError("缺原件依据或解析未成功，仅可待核验")
    if row["value"] is not None and row["value"] != source["numeric_value"]:
        raise ValueError("数值与来源不符")
    if row["metric"] and row["metric"] != source["metric_name"]:
        raise ValueError("指标与来源不符")
    if source["unit"] and row["unit"] and row["unit"] != source["unit"]:
        raise ValueError("单位与来源不符")
    if not source["unit"] and row["unit"] and not json.loads(row["locator_json"]).get("unit_ref"):
        raise ValueError("补充单位须注明 unit_ref 依据")
    row.update(value=source["numeric_value"], metric=source["metric_name"], unit=source["unit"] or row["unit"])
    return source["sample_id"]


def _validate_links(conn, row):
    sid, chip = row["sample_id"], row["chip_id"]
    if row["step_id"] and row["sample_step_id"]:
        raise ValueError("只能指定一个实际工步")
    if row["step_id"]:
        step = _find(conn, "SELECT chip_id FROM research_steps WHERE id=? AND sample_id=?", row["step_id"], sid)
        if step["chip_id"] and step["chip_id"] != chip:
            raise ValueError("追加工艺只适用于所选 Chip")
    if row["sample_step_id"]:
        step = _find(conn, """SELECT chip_id,chip_ids_json FROM mes_sample_steps
                              WHERE id=? AND sample_id=? AND status='completed'""", row["sample_step_id"], sid)
        targets = json.loads(step["chip_ids_json"]) or ([step["chip_id"]] if step["chip_id"] else [])
        if targets and chip not in targets:
            raise ValueError("请指定该工步实际处理的 Chip")
    if chip:
        target = _find(conn, "SELECT die_code FROM chips WHERE id=? AND sample_id=?", chip, sid)
    if row["site_id"]:
        site = _find(conn, """SELECT s.die_code FROM map_sites s JOIN wafer_maps w ON s.map_id=w.id
                              WHERE s.id=? AND w.sample_id=?""", row["site_id"], sid)
    if chip and row["site_id"] and row["state"] == "confirmed" and row["scope"] in ("chip", "die"):
        if site["die_code"] and site["die_code"] != target["die_code"]:
            raise ValueError("Chip 与测点的 Die 不符，请核对映射")
    if row["scope"] == "site" and not row["site_id"]:
        raise ValueError("直接测点须指定位置")
    if row["scope"] == "chip" and not chip:
        raise ValueError("单颗结果须指定 Chip")
    if row["scope"] == "witness":
        if row["source_sample_id"] == sid or not (row["step_id"] or row["sample_step_id"]):
            raise ValueError("见证片须有不同来源实物和目标工步")
    elif row["source_sample_id"] != sid:
        raise ValueError("跨实物引用须声明见证片及依据")
    if row["state"] == "confirmed" and not row["mapping_ref"]:
        raise ValueError("确认前请注明归属依据")


def _observe(conn, sid, operator, data):
    prev = {}
    if data["action"] == "revise":
        prev = _find(conn, """SELECT * FROM observations WHERE sample_id=? AND link_uid=?
                               ORDER BY revision DESC LIMIT 1""", sid, _text(data, "link_uid", True))
        if prev["revision"] != _id(data.get("expected_revision"), True):
            raise ConflictError("记录已变更，请刷新后重新核对")
    fields = {**prev, **data}
    row = {key: _id(fields.get(key)) for key in SOURCES + TARGETS}
    if prev and any(prev[key] != row[key] for key in SOURCES):
        raise ValueError("不能更换原件，请撤销后另建关联")
    for key, default, allowed in (
        ("kind", "unknown", ("inline", "offline", "unknown")),
        ("scope", "wafer", ("site", "chip", "die", "wafer", "region", "witness")),
        ("state", "pending", ("confirmed", "pending", "withdrawn")),
        ("defect_state", "unknown", ("clear", "defect", "uncovered", "failed", "unknown")),
    ):
        row[key] = _text(fields, key) or default
        if row[key] not in allowed:
            raise ValueError(f"请核对 {key}")
    if not prev and row["state"] == "withdrawn":
        raise ValueError("只能撤销已有记录")
    for key in ("metric", "unit", "technique", "instrument", "purpose", "mapping_ref", "observed_at"):
        row[key] = _text(fields, key)
    if row["observed_at"]:
        instant = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
        if instant.tzinfo is None:
            raise ValueError("实测时间须有时区")
    row.update(sample_id=sid, operator=operator, value=_number(fields, "value"),
               locator_json=_object(data.get("locator", json.loads(prev.get("locator_json", "{}")))),
               reason=_text(data, "reason", bool(prev)), revision=prev.get("revision", 0) + 1,
               link_uid=prev.get("link_uid") or uuid4().hex, created_at=now_iso())
    row["source_sample_id"] = _source(conn, row)
    declared = _id(data.get("source_sample_id"))
    if declared and declared != row["source_sample_id"]:
        raise ValueError("来源样品与原件不符")
    _validate_links(conn, row)
    # A source may represent several targets. Replaying the same association is a no-op.
    if row["state"] != "withdrawn":
        duplicate = conn.execute("""
            SELECT * FROM observations o WHERE sample_id=:sample_id
              AND link_uid != :link_uid AND state != 'withdrawn'
              AND revision=(SELECT MAX(revision) FROM observations WHERE link_uid=o.link_uid)
              AND chip_id IS :chip_id AND site_id IS :site_id AND step_id IS :step_id
              AND sample_step_id IS :sample_step_id AND test_data_id IS :test_data_id
              AND parsed_record_id IS :parsed_record_id AND characterization_file_id IS :characterization_file_id
              AND (:characterization_file_id IS NULL OR (locator_json=:locator_json AND metric=:metric))
        """, row).fetchone()
        if duplicate:
            if not prev and all(duplicate[k] == v for k, v in row.items()
                                if k not in ("link_uid", "revision", "created_at")):
                return dict(duplicate)
            raise ConflictError("相同来源与目标已有记录，请从原记录修订")
    return _insert(conn, "observations", row)


def _sequence(conn, sid, operator, payload):
    if not all(_text(payload, k) for k in ("program", "program_version", "mapping_ref")):
        raise ValueError("请提供程序、版本及位置对照依据")
    layout = _find(conn, "SELECT * FROM wafer_maps WHERE id=? AND sample_id=?",
                   _id(payload.get("map_id"), True), sid)
    pairs = payload.get("pairs")
    if not isinstance(pairs, list) or not pairs:
        raise ValueError("请逐行指定测点")
    active = {r["source_row_id"]: r for r in fetch_processing_source(conn, sid)
              if r["source"] == "parsed" and r["input_file_id"]}
    seen, mapped, batches = set(), [], set()
    for pair in pairs:
        if not isinstance(pair, dict):
            raise ValueError("无效的测点对照")
        source = _id(pair.get("parsed_record_id"), True)
        site = _id(pair.get("site_id"), True)
        item = active.get(source)
        if (not item or source in seen or item["record_index"] is None
                or str(item["record_index"]) != str(pair.get("record_index"))):
            raise ConflictError("解析版本、序号或来源发生变化，请核对原件")
        batches.add(item["parsed_data_id"])
        if len(batches) != 1:
            raise ValueError("请按单一解析批次核对")
        seen.add(source)
        _find(conn, "SELECT id FROM map_sites WHERE map_id=? AND id=?", layout["id"], site)
        locator = dict(program=payload["program"], program_version=payload["program_version"],
                       map_version=layout["version"], record_index=item["record_index"],
                       file_id=item["input_file_id"], parser_version=item["parser_version"],
                       unit_ref=_text(payload, "unit_ref"))
        mapped.append(_observe(conn, sid, operator, dict(
            action="observation", state="confirmed", parsed_record_id=source, site_id=site,
            kind=_text(payload, "kind"), scope="region", locator=locator,
            unit=_text(payload, "unit"), mapping_ref=payload["mapping_ref"])))
    return {"observations": mapped}


def add_spatial(payload):
    sid = _id(payload.get("sample_id"), True)
    operator = _text(payload, "operator", True)
    action = _text(payload, "action", True)
    with db_session() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _find(conn, "SELECT id FROM samples WHERE id=?", sid)
        if action == "sequence":
            return _sequence(conn, sid, operator, payload)
        if action == "map":
            return _map(conn, sid, operator, payload)
        if action in ("site", "sites"):
            mid = _id(payload.get("map_id"), True)
            _find(conn, "SELECT id FROM wafer_maps WHERE id=? AND sample_id=?", mid, sid)
            if action == "site":
                return _site(conn, mid, payload)
            sites = payload.get("sites")
            if not isinstance(sites, list) or not sites:
                raise ValueError("请选择测点")
            return {"sites": [_site(conn, mid, s) for s in sites]}
        if action in ("observation", "revise"):
            return _observe(conn, sid, operator, payload)
        raise ValueError("未知地图操作")


def _instant(value):
    if value:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("时间须包含时区")
        return stamp


def get_spatial(query):
    if any(len(v) != 1 for v in query.values()):
        raise ValueError("筛选字段不能重复")
    sid = _id(query.get("sample_id", [None])[0], True)
    filters = {k: _id(query[k][0], True) for k in SOURCES + TARGETS if k in query}
    step = query.get("step", [""])[0]
    if step:
        if step[0] not in ("R", "M") or "step_id" in filters or "sample_step_id" in filters:
            raise ValueError("请选择一种工步身份")
        filters["step_id" if step[0] == "R" else "sample_step_id"] = _id(step[1:], True)
    if query.get("metric"):
        filters["metric"] = query["metric"][0]
    start, end = (_instant(query.get(key, [""])[0]) for key in ("since", "until"))
    if start and end and start >= end:
        raise ValueError("开始时间须早于截止时间")
    with db_session() as conn:
        conn.execute("BEGIN")
        _find(conn, "SELECT id FROM samples WHERE id=?", sid)
        maps = rows_dict(conn.execute("SELECT * FROM wafer_maps WHERE sample_id=? ORDER BY id DESC", (sid,)))
        sites = rows_dict(conn.execute("""SELECT s.* FROM map_sites s JOIN wafer_maps m ON m.id=s.map_id
                                          WHERE m.sample_id=? ORDER BY s.id""", (sid,)))
        rows = rows_dict(conn.execute("""
            SELECT o.*, p.id AS parsed_data_id, p.parser_version, r.record_index, p.raw_data_id,
                   f.id AS input_file_id, f.original_filename
            FROM observations o
            LEFT JOIN parsed_records r ON o.parsed_record_id=r.id AND o.source_sample_id=r.sample_id
            LEFT JOIN parsed_data p ON p.id=r.parsed_data_id AND p.raw_data_id=r.raw_data_id
                                   AND p.sample_id=o.source_sample_id
            LEFT JOIN raw_data_files f ON f.raw_data_id=p.raw_data_id
                 AND f.id=CASE WHEN json_valid(p.summary_json)
                          THEN json_extract(p.summary_json, '$.source_file.file_id') END
            WHERE o.sample_id=? ORDER BY o.id DESC""", (sid,)))
        active = {source: _active_records(conn, source) for source in
                  {r["source_sample_id"] for r in rows if r["parsed_record_id"]}}
    # Filter after resolving revisions. Moving a point must not resurrect its previous assignment.
    latest = {}
    for row in rows:
        latest.setdefault(row["link_uid"], row)
    current = [r for r in latest.values() if r["state"] != "withdrawn"
               and all(r[k] == value for k, value in filters.items())]
    if start or end:
        current = [r for r in current if (stamp := _instant(r["observed_at"]))
                   and (not start or stamp >= start) and (not end or stamp < end)]
    current = [dict(r, state="pending", stale=True) if r["parsed_record_id"]
               and r["parsed_record_id"] not in active[r["source_sample_id"]] else r for r in current]
    keys = {(r["test_data_id"], r["parsed_record_id"], r["characterization_file_id"],
             r["locator_json"] if r["characterization_file_id"] else "", r["metric"]) for r in current}
    return {"maps": maps, "sites": sites, "observations": current, "history": rows,
            "independent_count": len(keys)}


def invalidate_chip_mapping(conn, chip_id, operator, reason):
    """A changed physical mapping needs fresh confirmation, without mutating history."""
    latest = conn.execute(
        """SELECT * FROM observations WHERE chip_id=? AND state='confirmed'
           AND id IN (SELECT MAX(id) FROM observations GROUP BY link_uid)""", (chip_id,)).fetchall()
    for record in latest:
        data = dict(record)
        del data["id"]
        data.update(revision=data["revision"] + 1, state="pending", reason="实物归属更正 · " + reason,
                    operator=operator, created_at=now_iso())
        _insert(conn, "observations", data)
