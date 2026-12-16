#!/usr/bin/env python3
"""Local and CI handoff gates. The smoke test remains the backend green light."""
from pathlib import Path, PurePosixPath
import argparse
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run(*argv, cwd=ROOT):
    print("+", *argv, flush=True)
    subprocess.run(argv, cwd=cwd, check=True)


def check_tracked_inputs():
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")
    for name in filter(None, files):
        path = PurePosixPath(name)
        if (path.parts[0] in {"data", "testdata"} or path.suffix.lower() in {".db", ".sqlite", ".sqlite3"}
                or path.name == ".env" or name.startswith(("packaging/output/", "packaging/staging/"))):
            raise ValueError(f"Unexpected runtime input in Git: {name}")


def check_migrations(base):
    """An existing migration must never change, including during parallel development."""
    if not re.fullmatch("[0-9a-f]{7,40}", base):
        raise ValueError("Supply a commit SHA")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True)
    previous = {p for p in git("ls-tree", "-r", "--name-only", base, "migrations").splitlines()
                if p.endswith(".sql")}
    last = max((int(Path(p).name.split("_")[0]) for p in previous), default=0)
    changed = set(git("diff", "--name-only", base, "--", "migrations").splitlines())
    if previous & changed:
        raise ValueError(f"Historical migration changed: {sorted(previous & changed)}")
    for file in (ROOT / "migrations").glob("*.sql"):
        if file.relative_to(ROOT).as_posix() not in previous and int(file.name.split("_")[0]) <= last:
            raise ValueError(f"Migration must follow {last}: {file.name}")
    print(f"Migration history matches {base}, latest baseline prefix {last}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="Run npm ci before frontend checks")
    parser.add_argument("--migration-base", help="Only check migrations against this commit SHA")
    args = parser.parse_args()
    if args.migration_base:
        check_migrations(args.migration_base)
        return
    if (ROOT / ".git").exists():
        check_tracked_inputs()
    npm = shutil.which("npm")
    if not npm:
        parser.error("npm required")
    python = sys.executable
    run(python, "tests/smoke_test.py")
    run(python, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py")
    if args.install:
        run(npm, "ci", cwd=ROOT / "frontend")
    run(npm, "run", "build", cwd=ROOT / "frontend")
    run(npm, "run", "lint:check", cwd=ROOT / "frontend")
    run(python, "scripts/release.py", "check")
    if (ROOT / ".git").exists():
        run("git", "diff", "--check")
        run("git", "diff", "--cached", "--check")
    print("Local gates passed. Check business scenarios and release sign-off separately.")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode)
