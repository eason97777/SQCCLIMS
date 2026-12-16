#!/usr/bin/env python3
"""Create a synthetic two-project lab in a NEW directory. Never modify an existing lab."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def add_sources(sample_id):
    """Synthetic captures in a disposable lab. No instrument data is required."""
    import struct
    import zlib
    from app.features import characterization, raw_data, parsing, spatial, history, processing, test_data
    base = dict(sample_id=sample_id, operator="模拟组")
    history.add_history(dict(base, action="metric", name="CD", unit="nm", definition="模拟线宽",
                             expected_revision=0, reason="示范指标定义"))
    def chunk(name, payload):
        return (struct.pack(">I",len(payload)) + name + payload
                + struct.pack(">I", zlib.crc32(name + payload)))
    image = bytearray()
    for y in range(256):
        image.append(0)
        for x in range(512):
            image.append(210 if 15 < y < 241 and (x % 64 < 18 or (x-225)**2+(y-110)**2<81) else 48)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR",struct.pack(">IIBBBBB",512,256,8,0,0,0,0))
           + chunk(b"IDAT",zlib.compress(image)) + chunk(b"IEND",b""))
    photo = characterization.create_characterization_files(dict(base,category="模拟图像",technique="光学"),
                       [dict(filename="模拟标记.png",content=png,mime_type="image/png")])
    sites = spatial.get_spatial({"sample_id":[str(sample_id)]})["sites"]
    first = sites[0]
    shared = test_data.create_test_data(dict(base, test_name="WAT", metric_name="Rs", unit="ohm", numeric_value=0,
                                             measured_at="2026-01-02T10:00:00Z"))
    for site in sites[:2]:
        spatial.add_spatial(dict(base,action="observation",test_data_id=shared["id"],site_id=site["id"],
                                 mapping_ref="合成共享结构 R1", scope="region", purpose="WAT", kind="inline",
                                 observed_at="2026-01-02T10:00:00Z",state="confirmed"))
    for site, state in zip(sites[1:5], ("clear", "uncovered", "failed", "unknown")):
        spatial.add_spatial(dict(base,action="observation",characterization_file_id=photo["ids"][0],
                                 site_id=site["id"],kind="offline",scope="site",state="confirmed",defect_state=state,
                                 mapping_ref="合成光学检查",locator={"x":site["id"]/10,"y":0.25},purpose="缺陷演示"))
    spatial.add_spatial(dict(base, action="observation",characterization_file_id=photo["ids"][0],
                         site_id=first["id"],kind="offline",scope="site",state="confirmed",defect_state="defect",
                         mapping_ref="合成图像示例",locator={"x":225/512,"y":110/256},
                         observed_at="2026-01-02T16:00:00Z",purpose="缺陷演示"))
    spatial.create_layout(dict(version="DEMO-GDS-2",origin="0,0",orientation="XY",unit="um",operator="模拟组",
                        sites=[dict(name=f"P{i}", layer="L1", cell="Gate", instance=str(i), purpose="WAT",
                                    metric="R",x=i*25,y=10) for i in range(4)]))
    rows = [["A1"] + [str(i) for i in range(12)]]
    rows += [["R"+str(i)] + [str(i+j) for j in range(12)] for i in range(12)]
    rows[1][2:4] = ["NA","111"]
    for kind, filename, content in (
            ("resistance","电阻.csv","\n".join(",".join(row) for row in rows).encode()),
            ("cd_sem","CD.csv",(ROOT/"templates"/"cd_sem_template.csv").read_bytes())):
        raw = raw_data.create_raw_data(dict(base,data_type=kind,raw_data_name=filename))
        raw_data.upload_raw_data_files(raw["id"],[dict(filename=filename,content=content)])
        parsing.parse_raw_data(raw["id"])
    processing.run_processing(dict(sample_id=sample_id, method="stats", job_name="模拟阶段统计"))


def create(target):
    target.mkdir(parents=True, exist_ok=False)
    os.environ["LIMS_DATA_DIR"] = str(target)
    os.environ["LIMS_ARCHIVE_DIR"] = str(target / "archive")
    sys.path.insert(0, str(ROOT))
    from app import config
    from app.features import chips, history, mes, performance, reports, samples, spatial, test_data
    from app.migrations import init_db, run_migrations

    config.configure_paths(target)
    init_db()
    run_migrations()
    ids = []
    for index, code in enumerate(("DEMO-A", "DEMO-B")):
        sid = samples.create_sample(dict(sample_code=code, name="模拟片", batch="01", category="CD"))["id"]
        ids.append(sid)
        template = mes.create_mes_route_template(dict(project_code=code, route_name="模拟工艺路线"))
        layer = mes.create_mes_route_layer(template["id"], dict(layer_name="L1"))["layers"][0]
        for stage in ("光刻","检测"):
            mes.create_mes_route_step(layer["id"],dict(step_name=stage,default_instruction="演示标准表单"))
        data = dict(sample_id=sid, operator="模拟数据")
        history.add_history(dict(data, action="profile", expected_revision=0, physical_uid=code + "-W1",
                                 purpose="合成线宽分布对照", batch_ref="BATCH-01", design="DEMO-V1", owner="模拟组", kind="wafer"))
        if index == 0:
            method = history.add_history(dict(data, action="method", name="光刻", instruction="模拟工艺",
                       parameters={"演示参数":{"value":1,"unit":"1"}}, expected_revision=0))
        step = history.add_history(dict(data, action="step", method_id=method["id"], name="光刻", instruction="模拟工艺",
                                        parameters={"演示参数": {"value": index+1, "unit": "1"}},
                                        request_uid=code, performed_at="2026-01-01T08:00:00Z"))
        layout = spatial.add_spatial(dict(data, action="map", version="DEMO-1", origin="0,0",
                                          orientation="XY", unit="um"))
        for i in range(1, 10):
            die = f"D{i:02d}"
            site = spatial.add_spatial(dict(data, action="site", map_id=layout["id"], layer="L1",
                                            cell="Demo", instance=f"Demo/{i}", name=die, die_code=die,
                                            x=((i-1) % 3 - 1) * 50, y=((i-1) // 3 - 1) * 50))
            width = test_data.create_test_data(dict(data, test_name="合成测量", metric_name="CD",
                                                    numeric_value=95 + index * 4 + (i * 7) % 9, unit="nm",
                                                    measured_at="2026-01-02T08:00:00Z"))
            chip = chips.create_chip(dict(data, chip_uid=f"{code}-C{i}", design="DEMO-V1", die_code=die,
                                          wafer_uid=code + "-W1", mapping_ref="DEMO-1",
                                          selection="selected" if i <= 3 else "unselected"))
            spatial.add_spatial(dict(data, action="observation", step_id=step["id"], site_id=site["id"],
                                     test_data_id=width["id"], chip_id=chip["id"], mapping_ref="DEMO-1",
                                     observed_at="2026-01-02T08:00:00Z", kind="inline", state="confirmed",
                                     scope="chip", technique="模拟表征"))
    first = reports.create_report(dict(sample_ids=ids, operator="模拟数据", question="终测前的线宽分布",
                                       metric_name="CD", unit="nm", source="observation"))
    csv = "chip_uid,run_uid,channel,condition_key,tested_at,metric,value,unit,status,invalid_reason\n"
    for i in (1, 2, 3):
        csv += f"DEMO-A-C{i},R1,Q0,K1,2026-01-03T08:00:00Z,score,{10+i},1,valid,\n"
    csv += "DEMO-A-C1,R2,Q0,K1,2026-01-05T08:00:00Z,score,,1,invalid,模拟仪器中断\n"
    dataset = performance.create_performance_dataset(dict(sample_id=ids[0], test_type="模拟性能"),
                                                      [dict(filename="demo/runs.csv", content=csv.encode())])
    file_id = performance.get_performance_dataset_files(dataset["id"])[0]["id"]
    payload = dict(operator="demo", performance_file_id=file_id, format="chip_csv_v1", conditions={"K1": {"profile": "demo"}})
    preview = chips.preview_import(payload)
    chips.commit_import(dict(payload, expected_sha256=preview["sha256"]))
    final = reports.create_report(dict(sample_ids=ids, operator="模拟数据", question="选测对象的工程参数与线宽",
                                       previous_id=first["id"], source="chip", condition_key="K1",
                                       design="DEMO-V1", channel="Q0", metric_name="score", unit="1",
                                       required_kinds=["inline"], evidence_metric="CD", evidence_unit="nm",
                                       fab_method_id=str(method["id"]), fab_unit="1", fab_parameter="演示参数"))
    for n, sid in enumerate(ids):
        flow = mes.get_sample_flow({"sample_id":[str(sid)]})
        base = dict(sample_id=sid, operator="模拟组")
        if n == 0:
            calibration = history.add_history(dict(base, action="method", name="台阶仪校准",
                        instruction="记录标准片读数", parameters={"高度":{"value":20,"unit":"nm"}},expected_revision=0))
        custom = dict(step_name=calibration["name"],layer_name="检查",form_kind="custom",
                      method_id=calibration["id"], parameters=calibration["parameters"])
        standard = dict(step_name="检测" if n else "光刻", layer_name="L1", form_kind="standard")
        mes.save_sample_flow(dict(base, expected_revision=flow["revision"],reason="演示不同样品路线",
                                  steps=[standard, custom] if n else [custom,standard,custom]))
    add_sources(ids[0])
    history.add_history(dict(sample_id=ids[0],action="relation",related_id=ids[1],operator="模拟组",
                        state="confirmed",relation="同批对照片",expected_revision=0,reason="合成对照"))
    # A sibling shares a project and method library, but no executable steps.
    sibling = samples.create_sample(dict(sample_code="DEMO-A", name="模拟片", category="CD", batch="02"))
    history.add_history(dict(sample_id=sibling["id"], operator="模拟组", action="profile", expected_revision=0,
                             kind="piece", physical_uid="DEMO-A-P2", origin="DEMO-A-W1", batch_ref="BATCH-02"))
    history.add_history(dict(sample_id=sibling["id"], operator="模拟组", action="relation", related_id=ids[0],
                             state="confirmed", relation="切片来自原片", expected_revision=0,reason="合成切片示例"))
    print("Demo report counts", final["result"]["counts"])
    print("Demo directory", target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        create(args.directory.expanduser().resolve())
    except FileExistsError:
        parser.error("Choose a new directory. Existing data will not be overwritten.")
