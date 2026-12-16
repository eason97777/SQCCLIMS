#!/usr/bin/env python3
"""Create a synthetic two-project lab in a NEW directory. Never modify an existing lab."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]


def create(target):
    target.mkdir(parents=True, exist_ok=False)
    os.environ["LIMS_DATA_DIR"] = str(target)
    os.environ["LIMS_ARCHIVE_DIR"] = str(target / "archive")
    sys.path.insert(0, str(ROOT))
    from app import config
    from app.features import chips, history, performance, reports, samples, spatial, test_data
    from app.migrations import init_db, run_migrations

    config.configure_paths(target)
    init_db()
    run_migrations()
    ids = []
    for index, code in enumerate(("DEMO-A", "DEMO-B")):
        sid = samples.create_sample(dict(sample_code=code, name="模拟片", batch="01", category="CD"))["id"]
        ids.append(sid)
        data = dict(sample_id=sid, operator="模拟数据")
        history.add_history(dict(data, action="profile", expected_revision=0, physical_uid=code + "-W1",
                                 purpose="合成线宽分布对照", batch_ref="BATCH-01", design="DEMO-V1", owner="模拟组", kind="wafer"))
        step = history.add_history(dict(data, action="step", name="光刻", instruction="模拟工艺",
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
                                       fab_parameter="演示参数"))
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
