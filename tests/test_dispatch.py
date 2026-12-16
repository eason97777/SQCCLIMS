"""Parallel delivery boundaries. All Git operations use disposable repositories."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts import dispatch

ROOT = Path(__file__).resolve().parents[1]
PLAN = (ROOT / "specs/011-subagent-delivery/example.md").read_text(encoding="utf-8")


class DispatchTests(unittest.TestCase):
    def test_parallel_and_recovery(self):
        _, jobs = dispatch.parse(PLAN)
        self.assertEqual(dispatch.waiting(jobs["T005"], jobs), ["T003", "T004"])
        returned = PLAN.replace("running", "returned").replace(" | - |\n", " | evidence |\n")
        _, jobs = dispatch.parse(returned)
        self.assertEqual(dispatch.waiting(jobs["T005"], jobs), ["T003", "T004"])
        _, jobs = dispatch.parse(returned.replace("returned", "accepted"))
        self.assertFalse(dispatch.waiting(jobs["T005"], jobs))

    def test_reject_invalid_assignments(self):
        for old, new in (
            ("T003,T004", "T003,T999"), ("T003,T004", "T005"),
            ("reviewer | queued", "reviewer | running"),
            ("T003,T004", "T003"),
            ("T003,T004", "-"),
            ("T003,T004", "T003,T003,T004"),
            ("feat/ui", "feat/api"), ("feat/api", "main"),
            ("frontend/src/demo.ts", "frontend/src/../shared.ts"),
            ("frontend/src/demo.ts", "frontend/src/.git/config"),
            ("frontend/src/demo.ts", "frontend/src/AGENTS.md"),
            ("app/features/demo.py", "app/http/handler.py"),
            ("tests/test_demo.py", "tests/smoke_test.py"),
            ("app/features/demo.py", "app/features/*.py"),
            (" | - | - | contract", " | feat/read | app/features/demo.py | contract"),
            ("contract v1", "-"), ("T004 | frontend", "T003 | frontend"),
            ("frontend | running | T002 | feat/ui | frontend/src/demo.ts",
             "backend | running | T002 | feat/ui | app/features/Demo.py"),
            ("T004 | frontend", "T004 | unknown"),
            ("T004 | frontend", "T009 | frontend"), ("Base:", "Missing:"),
            ("tester | accepted", "tester | blocked"),
        ):
            with self.subTest(change=new), self.assertRaises(ValueError):
                dispatch.parse(PLAN.replace(old, new))

    def test_audit_real_git_changes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

            git("init", "-q")
            git("checkout", "-qb", "feat/api")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "--allow-empty", "-qm", "baseline")
            base = git("rev-parse", "HEAD")
            _, jobs = dispatch.parse(PLAN)
            path = root / "app/features/demo.py"
            path.parent.mkdir(parents=True)
            path.write_text("pass\n", encoding="utf-8")
            job = jobs["T003"]
            self.assertEqual(dispatch.audit(root, base, job), {"app/features/demo.py"})
            with self.assertRaisesRegex(ValueError, "baseline"):
                dispatch.audit(root, "0" * 40, job)
            with self.assertRaisesRegex(ValueError, "branch"):
                dispatch.audit(root, base, jobs["T004"])
            (root / "extra.py").touch()
            with self.assertRaisesRegex(ValueError, "extra.py"):
                dispatch.audit(root, base, job)
            git("add", "extra.py")
            with self.assertRaisesRegex(ValueError, "extra.py"):
                dispatch.audit(root, base, job)

    def test_writers_blocked_until_test_is_received(self):
        paused = PLAN.replace("running", "queued").replace("tester | accepted", "tester | blocked")
        _, jobs = dispatch.parse(paused)
        for key in ("T003", "T004"):
            self.assertEqual(dispatch.waiting(jobs[key], jobs), ["T002"])
        _, jobs = dispatch.parse(paused.replace("tester | blocked", "tester | accepted"))
        for key in ("T003", "T004"):
            self.assertFalse(dispatch.waiting(jobs[key], jobs))

    def test_role_definitions(self):
        try:
            import tomllib
        except ImportError:
            self.skipTest("TOML checks require Python 3.11+ as used by CI")
        for role in dispatch.READERS | set(dispatch.WRITERS):
            name = "sqc_" + role
            path = ROOT / ".codex/agents" / (name + ".toml")
            data = tomllib.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["name"], name)
            self.assertTrue(data["description"].strip())
            self.assertTrue(data["developer_instructions"].strip())

    def test_registered_subtasks(self):
        for path in (ROOT / "specs").glob("*/tasks.md"):
            text = path.read_text(encoding="utf-8")
            if any(line.rstrip() == "## Subagents" for line in text.splitlines()):
                with self.subTest(path=path):
                    dispatch.parse(text)
