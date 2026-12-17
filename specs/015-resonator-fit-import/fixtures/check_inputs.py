"""Read-only checks of example inputs. This is not the application parser or a fit."""
import argparse
import csv
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
METRICS = ("Qi", "Qc", "f0", "fit_TLS0", "Qother", "nc", "beta")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def single_photon(row, kelvin):
    thermal = math.tanh(6.62607015e-34 * row["f0"] / (2 * 1.380649e-23 * kelvin))
    scale = math.sqrt(1 + (1 / row["nc"]) ** row["beta"])
    return 1 / (1 / row["Qother"] + thermal / (row["fit_TLS0"] * scale))


def check(root, kelvin, expected):
    require(math.isfinite(kelvin) and kelvin > 0, "Invalid model temperature")
    with (root / "Qn-fit.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    dips = {row["dip_name"] for row in rows}
    require(rows and len(dips) == len(rows), "Empty table or duplicate Dip")
    if expected:
        require(dips == set(expected["dips"]), "Unexpected synthetic Dip list")
    powers = scans = samples = above_one = 0
    differences = []
    for row in rows:
        name = row["dip_name"]
        paths = [p for p in (root / "fit_res").glob("*.json")
                 if p.name.startswith(name + "_")]
        require(len(paths) == 1, "Expected one matching JSON per Dip")
        points = read(paths[0])
        require(points, "Empty power series")
        if expected:
            reference = expected["dips"][name]
            bare = read(root / "raw_only" / paths[0].name)
            require(len(bare) == len(points) == reference["points"], "Power count")
        values = {key: float(row[key]) for key in METRICS}
        require(all(math.isfinite(v) for v in values.values()), "Non-finite metric")
        prediction = single_photon(values, kelvin)
        differences.append(abs(prediction / values["Qi"] - 1))
        photons = []
        for index, point in enumerate(points):
            require(point["info"]["exp_args"]["dip_name"] == name, "Dip mismatch")
            require(point["info"]["chip"]["name"] == row["chip_name"], "Chip mismatch")
            require(point["iter_data"], "No scans")
            if expected:
                raw = bare[index]
                require(set(raw) == {"info", "measure_args", "iteration", "iter_data"}
                        and all(raw[key] == point[key] for key in raw), "Raw-only mismatch")
            powers += 1
            photons.append(float(point["photo_num"]))
            for freq, signal in point["iter_data"]:
                require(len(freq) == len(signal) > 0, "Unpaired frequency and S21 data")
                require(all(math.isfinite(float(v)) for v in freq)
                        and all(math.isfinite(abs(complex(v))) for v in signal), "Bad sample")
                scans += 1
                samples += len(freq)
        above_one += min(photons) > 1
        if expected:
            require(math.isclose(prediction, reference["single_photon_Qi"], rel_tol=1e-12)
                    and differences[-1] < 1e-12, "Synthetic model check")
            coverage = "interpolated" if min(photons) < 1 < max(photons) else "extrapolated"
            require(reference["coverage"] == coverage, "Unexpected model coverage")
    print(f"dips={len(rows)} powers={powers} scans={scans} samples={samples}")
    print(f"min_n_above_one={above_one} max_relative_replay_difference={max(differences):.3g}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local", type=Path, help="Local reference folder containing Qn-fit.csv")
    parser.add_argument("--model-k", type=float, help="Explicit replay temperature in kelvin")
    args = parser.parse_args()
    if (args.local is None) != (args.model_k is None):
        parser.error("Use --local and --model-k together")
    if args.local:
        check(args.local, args.model_k, None)
    else:
        check(HERE, read(HERE / "profile.json")["temperature_K"], read(HERE / "expected.json"))
