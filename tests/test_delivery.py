"""Repository handoff invariants and negative checks for release candidates."""
import hashlib
from pathlib import Path
import re
import tempfile
import unittest

from scripts import release, work_status

ROOT = Path(__file__).resolve().parents[1]


def validate_board(text):
    rows = text.split("## Active work", 1)[1].split("###", 1)[0]
    items = {}
    owners = {}
    for line in rows.splitlines():
        if not re.match(r"^\| [A-Z]", line):
            continue
        key, state, owner, branch, needs, evidence, next_step = (
            part.strip() for part in line.strip("|").split("|")
        )
        if key in items or not all((owner, branch, needs, evidence, next_step)):
            raise ValueError(f"Duplicate task or empty handoff field: {key}")
        if state not in {"执行中", "阻塞", "待确认", "待评审", "已合入"}:
            raise ValueError(f"Unknown state: {state}")
        if state in {"执行中", "阻塞", "待评审"}:
            if branch in {"-", "main"} or owner == "待认领" or owners.setdefault(branch, owner) != owner:
                raise ValueError(f"Check branch and owner: {key}")
        if state == "已合入" and not re.search(r"\b[0-9a-f]{7,40}\b", evidence):
            raise ValueError(f"Missing merge evidence: {key}")
        items[key] = set() if needs == "-" else set(needs.split(","))
    if not items:
        raise ValueError("No assignments found")
    done = set()
    while len(done) < len(items):
        ready = {k for k, deps in items.items() if deps <= done} - done
        if not ready:
            raise ValueError(f"Missing or cyclic dependencies: {sorted(set(items) - done)}")
        done.update(ready)


class HandoffTests(unittest.TestCase):
    def test_active_assignments(self):
        board = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
        validate_board(board)

    def test_bad_handoffs_are_rejected(self):
        valid = "## Active work\n| A | 执行中 | A1 | feat/demo | - | input | review |\n"
        for invalid in (valid + "| B | 执行中 | A2 | feat/demo | - | input | review |",
                        valid.replace("| - |", "| MISSING |"), valid.replace("| - |", "| A |"),
                        valid.replace("执行中", "已合入")):
            with self.assertRaises(ValueError):
                validate_board(invalid)

    def test_overlapping_work(self):
        conflicts = list(work_status.overlaps({
            "a": {"tests/smoke_test.py", "migrations/009_a.sql"},
            "b": {"tests/smoke_test.py", "migrations/009_b.sql"},
        }))
        self.assertEqual(len(conflicts), 2)
        self.assertIn("009", conflicts[-1])

    def test_requirements_and_entrypoints(self):
        self.assertEqual((ROOT / "AGENTS.md").read_bytes(), (ROOT / "CLAUDE.md").read_bytes())
        doc = (ROOT / "FRS.md").read_text(encoding="utf-8")
        modules = re.findall(r"^\| \*\*FR-(\d+) ", doc, re.M)
        ids = re.findall(r"^- \*\*FR-(\d+\.\d+)\*\*", doc, re.M)
        self.assertEqual(len(modules), len(set(modules)))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(modules), {n.split(".")[0] for n in ids})
        coverage = doc.split("## 附录 C", 1)[1].split("## 附录 D", 1)[0]
        self.assertTrue(set(modules) <= set(re.findall(r"FR-(\d+)", coverage)))
        self.assertIn("13.7", ids)
        self.assertIn("示例，非交付要求", doc)
        specs = [p for p in (ROOT / "specs").iterdir() if p.is_dir() and re.match(r"^\d+-", p.name)]
        self.assertEqual(len(specs), len({int(p.name.split("-")[0]) for p in specs}))
        for directory in specs:
            for name in ("spec.md", "plan.md", "tasks.md"):
                self.assertTrue((directory / name).is_file(), directory)
            self.assertIn("Constitution Check", (directory / "plan.md").read_text(encoding="utf-8"))
        for path in ("AGENTS.md", "PRODUCT.md", "FRS.md", "ROADMAP.md",
                     "PROJECT_STATUS.md", "MANAGEMENT.md", "specs/README.md"):
            doc = (ROOT / path).read_text(encoding="utf-8")
            for link in re.findall(r"\]\(([^)]+)\)", doc):
                if not link.startswith(("http", "#")):
                    self.assertTrue(((ROOT / path).parent / link.split("#")[0]).exists(), (path, link))


class ReleaseTests(unittest.TestCase):
    def test_versions_are_supplied_by_one_build(self):
        folder = ROOT / "packaging/installer"
        for kind in ("Setup", "Update"):
            script = (folder / f"SQCCLIMS_{kind}.iss").read_text(encoding="utf-8")
            self.assertNotIn("#define MyAppVersion", script)
            self.assertIn("AppVersion={#MyAppVersion}", script)
            self.assertIn(f"OutputBaseFilename=SQCCLIMS_{kind}_" + "{#MyAppVersion}", script)
        self.assertIn("/DMyAppVersion=$ReleaseVersion",
                      (folder / "build-installer.ps1").read_text(encoding="utf-8"))
        for bad in ("", "0.1", "1.2.3.4", "01.2.3", "../1.0.0"):
            with self.assertRaises(ValueError):
                release.validate_version(bad)

    def test_candidate_requires_both_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            (output / "SQCCLIMS_Setup_0.0.1.exe").write_bytes(b"fixture")
            (output / "SQCCLIMS_Update_0.0.2.exe").write_bytes(b"fixture")
            with self.assertRaises(ValueError):
                release.release_record(ROOT, output, "0.0.1", "test")
            (output / "SQCCLIMS_Update_0.0.1.exe").write_bytes(b"fixture")
            record = release.release_record(ROOT, output, "0.0.1", "test")
            self.assertEqual(record["state"], "candidate")
            self.assertEqual(len(record["artifacts"]), 2)
            self.assertEqual(record["artifacts"]["SQCCLIMS_Setup_0.0.1.exe"]["sha256"],
                             hashlib.sha256(b"fixture").hexdigest())

    def test_staging_rejects_incomplete_or_occupied_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                release.stage(root / "out", root)
            (root / "keep").write_text("keep")
            with self.assertRaises(ValueError):
                release.stage(root)
            self.assertEqual((root / "keep").read_text(), "keep")
