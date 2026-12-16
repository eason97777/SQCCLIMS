"""Assemble a clean source bundle and record a reviewed local Windows build."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[1]
SERVICE_FILES = ("install-source-service.ps1", "uninstall-source-service.ps1",
                 "run-source-service.ps1", "start-hidden.vbs")


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def stage(target, root=ROOT):
    """Use an allowlist. Never copy local databases, env files or Python caches."""
    target = Path(target).resolve()
    if target.exists() and any(target.iterdir()):
        raise ValueError("Staging requires a fresh directory. Do not stage over a live installation.")
    files = ["server.py", "requirements.txt", "frontend/dist/index.html",
             "app/http/handler.py", "app/features/processing.py", "parsers/resistance_csv_parser.py",
             "templates/cd_sem_template.csv", "migrations/001_baseline_marker.sql"]
    if not all((root / name).is_file() for name in files):
        raise ValueError("Incomplete source or frontend build. Run npm run build first.")
    if not any((root / "frontend/dist/assets").glob("*.js")):
        raise ValueError("Missing compiled frontend JavaScript")
    dest = {root / name: target / "app" / name for name in files}
    for folder, pattern in (("app", "*.py"), ("parsers", "*.py"), ("migrations", "*.sql"),
                            ("templates", "*.csv"), ("frontend/dist", "*")):
        for path in (root / folder).rglob(pattern):
            if path.is_file() and not any(x.startswith(".") for x in path.relative_to(root).parts):
                if folder == "frontend/dist" and path.suffix.lower() not in {
                    ".html", ".js", ".css", ".svg", ".png", ".jpg", ".webp", ".woff", ".woff2", ".ico"
                }:
                    raise ValueError(f"Review unexpected frontend asset: {path.name}")
                dest[path] = target / "app" / path.relative_to(root)
    for name in SERVICE_FILES:
        dest[root / "packaging" / name] = target / name
    dest[root / "tools/open-local.ps1"] = target / "tools/open-local.ps1"
    for src, out in dest.items():
        if not src.is_file() or src.resolve() != src.absolute():
            raise ValueError(f"Missing or linked input: {src.name}")
        out.parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(src, out)
    return len(dest)


def check_bundle(root=ROOT):
    with tempfile.TemporaryDirectory() as temp:
        count = stage(Path(temp), root)
        subprocess.run([sys.executable, "-B", "-c",
                        "import server; from pathlib import Path; "
                        "assert Path(server.__file__).resolve().parent == Path.cwd().resolve()"],
                       cwd=Path(temp) / "app", check=True)
        print(f"Staged backend import passed ({count} files)")


def validate_version(version):
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("Expected a single MAJOR.MINOR.PATCH release version")


def clean_revision(root=ROOT):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Build official candidates from a clean checkout")
    return git("rev-parse", "HEAD")


def release_record(root, output, version, revision):
    validate_version(version)
    artifacts = [output / f"SQCCLIMS_{kind}_{version}.exe" for kind in ("Setup", "Update")]
    if any(not p.is_file() or p.stat().st_size == 0 for p in artifacts):
        raise ValueError("Both fresh Setup and Update artifacts of the requested version are required.")
    sql = sorted((root / "migrations").glob("*.sql"))
    if not sql:
        raise ValueError("Missing migration files")
    return {
        "version": version, "revision": revision, "built_at": datetime.now(timezone.utc).isoformat(),
        "state": "candidate", "last_migration": sql[-1].name,
        "migration_checksums": {p.name: hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest()
                                for p in sql},
        "artifacts": {p.name: {"bytes": p.stat().st_size, "sha256": digest(p)} for p in artifacts},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("stage").add_argument("target", type=Path)
    sub.add_parser("check")
    sub.add_parser("revision")
    record = sub.add_parser("record")
    record.add_argument("version")
    record.add_argument("output", type=Path)
    record.add_argument("revision")
    args = parser.parse_args()
    if args.action == "stage":
        print(f"Staged {stage(args.target)} files")
    elif args.action == "check":
        check_bundle()
    elif args.action == "revision":
        print(clean_revision())
    else:
        if args.revision != clean_revision():
            raise ValueError("Source changed during build")
        data = release_record(ROOT, args.output, args.version, args.revision)
        with (args.output / f"SQCCLIMS_{args.version}.json").open("x", encoding="utf-8") as out:
            json.dump(data, out, indent=2)


if __name__ == "__main__":
    main()
