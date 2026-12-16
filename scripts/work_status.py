#!/usr/bin/env python3
"""Read-only coordination check across local Git worktrees, including uncommitted work."""
import argparse
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def git(path, *args):
    return subprocess.check_output(["git", "-C", str(path), *args], text=True)


def collect(root, base):
    work = {}
    for block in git(root, "worktree", "list", "--porcelain", "-z").split("\0\0"):
        entries = dict(row.split(" ", 1) for row in block.split("\0") if " " in row)
        if "worktree" not in entries:
            continue
        path = Path(entries["worktree"])
        branch = entries.get("branch", entries.get("HEAD", "")[:10]).removeprefix("refs/heads/")
        ancestor = git(path, "merge-base", base, "HEAD").strip()
        changed = set(git(path, "diff", "--name-only", "-z", ancestor).split("\0"))
        changed.update(git(path, "ls-files", "--others", "--exclude-standard", "-z").split("\0"))
        work[branch] = {s for s in changed if s and not s.startswith(("data/", "testdata/"))}
    return work


def overlaps(work):
    for a, b in combinations(sorted(work), 2):
        for name in sorted(work[a] & work[b]):
            yield f"{a} + {b}: {name}"
    numbers = defaultdict(set)
    for owner, files in work.items():
        for name in files:
            match = re.match(r"^(migrations|specs)/(\d+)[_-]", name)
            if match:
                numbers[(match[1], int(match[2]))].add((owner, name.split("/")[1]))
    for (kind, number), entries in numbers.items():
        if len({name for _, name in entries}) > 1:
            yield f"{kind} {number:03}: " + ", ".join(f"{owner}/{name}" for owner, name in sorted(entries))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="main")
    parser.add_argument("--strict", action="store_true", help="Exit 1 for any overlap")
    args = parser.parse_args()
    work = collect(ROOT, args.base)
    for branch, paths in work.items():
        print(f"{branch}: {len(paths)} changed paths")
    issues = list(overlaps(work))
    for issue in issues:
        print("REVIEW", issue)
    print(f"{len(issues)} overlaps to review. No worktrees changed.")
    raise SystemExit(1 if issues and args.strict else 0)
