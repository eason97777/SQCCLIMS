"""Read-only checks for a Subagents table and an optional worker checkout."""
import argparse
from pathlib import Path
import re
import subprocess
from typing import NamedTuple

READERS = {"architect", "reviewer"}
WRITERS = {
    "backend": r"(?:app/features|parsers)/[^/]+\.py",
    "frontend": r"frontend/src/.+",
    "tester": r"tests/test_[^/]+\.py",
}
STATES = {"queued", "running", "blocked", "returned", "accepted"}


class Job(NamedTuple):
    task: str
    role: str
    state: str
    needs: tuple
    branch: str
    files: tuple
    evidence: str


def waiting(job, jobs):
    return [key for key in job.needs if jobs[key].state != "accepted"]


def _names(field):
    return () if field == "-" else tuple(s.strip() for s in field.split(","))


def _ownership(job, branches, paths):
    if job.role in READERS:
        if job.files or job.branch != "-":
            raise ValueError(f"{job.task}: read-only role")
        return
    if job.role not in WRITERS or not job.files:
        raise ValueError(f"{job.task}: unknown role or missing files")
    if (not re.fullmatch(r"(feat|fix|chore)/[a-z0-9][a-z0-9_-]*", job.branch)
            or job.branch in branches):
        raise ValueError(f"{job.task}: invalid or shared branch {job.branch}")
    branches.add(job.branch)
    for path in job.files:
        if (not re.fullmatch(WRITERS[job.role], path)
                or not re.fullmatch(r"[\w./@+-]+", path)
                or any(not p or p.startswith(".") for p in path.split("/"))
                or Path(path).name.casefold() in {"agents.md", "agents.override.md", "claude.md"}):
            raise ValueError(f"{job.task}: disallowed file {path}")
        key = path.casefold()
        if key in paths:
            raise ValueError(f"{job.task} and {paths[key]} share {path}")
        paths[key] = job.task


def parse(text):
    sections = re.split(r"^## Subagents[ \t]*$", text, flags=re.M)
    if len(sections) != 2:
        raise ValueError("Expected one Subagents section")
    section = re.split(r"^#{1,2} ", sections[1], maxsplit=1, flags=re.M)[0]
    lines = [line.strip() for line in section.splitlines() if line.strip()]
    if len(lines) < 4 or not re.fullmatch(r"Base: [0-9a-f]{40}", lines[0]):
        raise ValueError("Expected full Base SHA and assignment table")
    if (lines[1] != "| Task | Role | State | Needs | Branch | Files | Evidence |"
            or not re.fullmatch(r"\|(?: *:?-+:? *\|){7}", lines[2])):
        raise ValueError("Invalid Subagents header")
    tasks = set(re.findall(r"^- \[[ xX]\] (T\d{3,})\b", text, re.M))
    jobs, paths, branches = {}, {}, set()
    for line in lines[3:]:
        row = [s.strip() for s in line[1:-1].split("|")]
        if not (line.startswith("|") and line.endswith("|") and len(row) == 7 and all(row)):
            raise ValueError(f"Invalid assignment: {line}")
        key, role, state, needs, branch, files, evidence = row
        if key not in tasks or key in jobs or state not in STATES:
            raise ValueError(f"Unknown or duplicate task or state: {key} {state}")
        if state in {"returned", "accepted", "blocked"} and evidence == "-":
            raise ValueError(f"{key}: missing evidence")
        job = Job(key, role, state, _names(needs), branch, _names(files), evidence)
        if len(set(job.needs)) != len(job.needs):
            raise ValueError(f"{key}: duplicate dependency")
        _ownership(job, branches, paths)
        jobs[key] = job
    done = set()
    ancestors = {}
    while len(done) < len(jobs):
        ready = {k for k, job in jobs.items() if set(job.needs) <= done} - done
        if not ready:
            raise ValueError(f"Missing or cyclic dependencies: {sorted(set(jobs) - done)}")
        for key in ready:
            deps = set(jobs[key].needs)
            ancestors[key] = deps.union(*(ancestors[dep] for dep in deps))
        done.update(ready)
    writers = {key for key, job in jobs.items() if job.role in WRITERS}
    for job in jobs.values():
        if job.role == "reviewer" and not writers <= ancestors[job.task]:
            raise ValueError(f"{job.task}: combined review must depend on all writers")
        if job.state not in {"queued", "blocked"} and waiting(job, jobs):
            raise ValueError(f"{job.task}: prerequisites not accepted")
    return lines[0].split()[1], jobs


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).rstrip("\n")


def audit(root, base, job):
    """Compare the worker's tracked, staged and non-ignored untracked paths."""
    if job.role in READERS or git(root, "branch", "--show-current") != job.branch:
        raise ValueError(f"{job.task}: wrong worker branch")
    if git(root, "rev-parse", "HEAD") != base:
        raise ValueError(f"{job.task}: baseline changed")
    for path in job.files:
        target = root / path
        if target.resolve() != target or (target.exists() and not target.is_file()):
            raise ValueError(f"{job.task}: expected a regular file at {path}")
    changed = set()
    for args in (("diff", "--no-renames", "--name-only", "-z", base),
                 ("diff", "--cached", "--no-renames", "--name-only", "-z", base),
                 ("ls-files", "--others", "--exclude-standard", "-z")):
        changed.update(filter(None, git(root, *args).split("\0")))
    extra = changed.difference(job.files)
    if extra:
        raise ValueError(f"{job.task}: outside assignment: {sorted(extra)}")
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", type=Path)
    parser.add_argument("--audit", nargs=2, metavar=("TASK", "WORKTREE"))
    args = parser.parse_args()
    try:
        base, jobs = parse(args.tasks.read_text(encoding="utf-8"))
        print("Base", base)
        for job in jobs.values():
            needs = waiting(job, jobs)
            status = job.state
            if status == "queued":
                status = "waiting for " + ", ".join(needs) if needs else "ready"
            print(job.task, job.role, status, job.branch, job.evidence)
        if args.audit:
            key, path = args.audit
            root = Path(path).resolve()
            lead = Path(__file__).resolve().parents[1]
            trees = git(lead, "worktree", "list", "--porcelain", "-z").split("\0")
            if root == lead or f"worktree {root.as_posix()}" not in trees:
                raise ValueError("Expected a separate registered worktree")
            if key not in jobs or jobs[key].state not in {"running", "returned", "blocked"}:
                raise ValueError("Expected an active worker task")
            changed = audit(root, base, jobs[key])
            print("Paths within scope:", sorted(changed))
            if not changed:
                print("No visible changes. Verify the handoff before accepting.")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
