"""Read the SQCCLIMS handoff table. Never claim a task or change a branch."""
import re
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]


class Item(NamedTuple):
    key: str
    state: str
    owner: str
    branch: str
    needs: tuple
    evidence: str
    next_step: str


def validate_board(text):
    sections = re.split(r"^## Active work\s*$", text, flags=re.M)
    if len(sections) != 2:
        raise ValueError("Expected one Active work section")
    rows = re.split(r"^#{1,3} ", sections[1], maxsplit=1, flags=re.M)[0]
    items = {}
    owners = {}
    for line in rows.strip().splitlines():
        if "|" not in line:
            continue
        fields = [part.strip() for part in line.strip().strip("|").split("|")]
        if fields[0] == "工作项" or all(re.fullmatch(r":?-+:?", f) for f in fields):
            continue
        if len(fields) != 7 or not all(fields):
            raise ValueError(f"Expected seven handoff fields: {line}")
        key, state, owner, branch, needs, evidence, next_step = fields
        if key in items or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", key):
            raise ValueError(f"Duplicate or invalid task: {key}")
        if state not in {"可认领", "执行中", "阻塞", "待确认", "待评审", "已合入"}:
            raise ValueError(f"Unknown state: {state}")
        if state in {"执行中", "阻塞", "待评审"}:
            if (not re.fullmatch(r"(feat|fix|chore)/\S+", branch)
                    or owner in {"-", "待认领"} or owners.setdefault(branch, owner) != owner):
                raise ValueError(f"Check branch and owner: {key}")
        if state == "可认领" and (owner, branch) != ("待认领", "-"):
            raise ValueError(f"Candidate already assigned: {key}")
        if state == "已合入" and not re.search(r"\b[0-9a-f]{7,40}\b", evidence):
            raise ValueError(f"Missing merge evidence: {key}")
        deps = () if needs == "-" else tuple(d.strip() for d in needs.split(","))
        items[key] = Item(key, state, owner, branch, deps, evidence, next_step)
    if not items:
        raise ValueError("No assignments found")
    done = set()
    while len(done) < len(items):
        ready = {k for k, item in items.items() if set(item.needs) <= done} - done
        if not ready:
            raise ValueError(f"Missing or cyclic dependencies: {sorted(set(items) - done)}")
        done.update(ready)
    for item in items.values():
        if item.state in {"执行中", "待评审", "已合入"} and pending(item, items):
            raise ValueError(f"Unmerged dependency: {item.key}")
    if sum(item.state == "执行中" for item in items.values()) > 1:
        raise ValueError("Resume the active task before starting another")
    return items


def pending(item, items):
    return [key for key in item.needs if items[key].state != "已合入"]


def summary(items):
    """Prioritize recovery and review over new work, preserving board order."""
    for state in ("执行中", "待评审", "阻塞", "待确认", "可认领"):
        for item in items.values():
            if item.state != state:
                continue
            waiting = pending(item, items)
            label = "等待前置" if waiting and state == "可认领" else state
            detail = f"（前置未合入 {', '.join(waiting)}）" if waiting else ""
            yield f"{label} {item.key} {item.owner} {item.branch}{detail} · {item.evidence} → {item.next_step}"


if __name__ == "__main__":
    try:
        board = validate_board((ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"任务表异常 · {exc}")
    print("只读快照 · 先核实在办分支、main 合入证据和业务决定。候选项不代表授权。")
    print("\n".join(summary(board)) or "表内工作均标记已合入，复核产品验收与发布证据。")
