"""Repository handoff invariants and negative checks for release candidates."""
import hashlib
from pathlib import Path
import re
import tempfile
import unittest

from scripts import release, work_status
from scripts.lead import summary, validate_board

ROOT = Path(__file__).resolve().parents[1]


class HandoffTests(unittest.TestCase):
    def test_active_assignments(self):
        board = (ROOT / "PROJECT_STATUS.md").read_text(encoding="utf-8")
        items = validate_board(board)
        frs = (ROOT / "FRS.md").read_text(encoding="utf-8")
        modules = re.findall(r"^\| \*\*FR-(\d+) ", frs, re.M)
        cases = frs.split("## 附录 C", 1)[1].split("## 附录 D", 1)[0]
        scenarios = set(re.findall(r"^\| ([A-Z]) ", cases, re.M))
        assigned = []
        mapped = set()
        for key, scope in re.findall(r"^\| ([A-Z0-9_-]+) \| (FR-[^|]+)\|", board, re.M):
            assigned.extend(re.findall(r"FR-(\d+)", scope))
            case_list = re.search(r"产品场景 ([A-Z](?:、[A-Z])*)", items[key].evidence)
            self.assertIsNotNone(case_list, key)
            mapped.update(case_list[1].split("、"))
        self.assertCountEqual(assigned, modules)
        self.assertEqual(mapped, scenarios)

    def test_bad_handoffs_are_rejected(self):
        valid = "## Active work\n| A | 执行中 | A1 | feat/demo | - | input | review |\n"
        for invalid in (valid + "| B | 待评审 | A2 | feat/demo | - | input | review |",
                        valid.replace("| - |", "| MISSING |"), valid.replace("| - |", "| A |"),
                        valid.replace("执行中", "已合入")):
            with self.assertRaises(ValueError):
                validate_board(invalid)

    def test_resume_before_candidates(self):
        board = """## Active work
| A | 可认领 | 待认领 | - | B | scope | audit |
| B | 待确认 | 待认领 | - | - | D01 | confirm |
| C | 可认领 | 待认领 | - | - | scope | check |
| D | 执行中 | Lead | feat/resume | - | scope | continue |
"""
        lines = list(summary(validate_board(board)))
        self.assertTrue(lines[0].startswith("执行中 D "))
        self.assertTrue(lines[1].startswith("待确认 B "))
        self.assertIn("前置未合入 B", lines[2])
        self.assertTrue(lines[3].startswith("可认领 C "))
        merged = board.replace("待确认", "已合入").replace("D01", "abc1234")
        self.assertTrue(list(summary(validate_board(merged)))[1].startswith("可认领 A "))
        for invalid in (board.replace("可认领 | 待认领 | - | B", "待评审 | Lead | feat/a | B"),
                        board.replace("可认领 | 待认领 | - | -", "执行中 | Lead | feat/c | -"),
                        board.replace("D | 执行中", "d | 执行中"),
                        board.replace("待确认", "approved"), board.replace(" | confirm", "")):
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
