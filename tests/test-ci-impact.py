#!/usr/bin/env python3
"""Exercise CI impact decisions against real Git changes and mocked evidence."""
import importlib.util
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("ci_impact", ROOT / ".github/scripts/ci-impact.py")
ci = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci)
REPO = "dillacorn/awtarchy"
OLD, HEAD, BASE = "1" * 40, "2" * 40, "3" * 40
NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
SOUND = "config/quickshell/awtarchy/ScreenshotSoundSettings.qml"


def event():
    return {"action": "synchronize", "pull_request": {
        "draft": True, "state": "open", "number": 448,
        "head": {"sha": HEAD, "ref": "test/example", "repo": {"full_name": REPO}},
        "base": {"sha": BASE, "ref": "main", "repo": {"full_name": REPO}},
    }}


def run():
    return {"path": ci.WORKFLOW, "event": "pull_request", "status": "completed",
            "conclusion": "success", "head_branch": "test/example",
            "head_sha": OLD, "head_repository": {"full_name": REPO},
            "id": 101, "run_attempt": 1, "updated_at": "2026-11-28T11:00:00Z",
            "pull_requests": [{"number": 448,
                              "head": {"sha": OLD, "repo": {"name": "awtarchy"}},
                              "base": {"sha": BASE, "repo": {"name": "awtarchy"}}}]}


def jobs(conclusion="success"):
    return {"total_count": 1, "jobs": [{
        "name": "validate", "head_sha": OLD, "run_id": 101, "run_attempt": 1,
        "status": "completed", "conclusion": "success",
        "steps": [{"name": ci.FULL_STEP, "status": "completed", "conclusion": conclusion}],
    }]}


class Evidence(unittest.TestCase):
    def decide(self, *, payload=None, candidate=None, evidence=None, scope="sound",
               event_name="pull_request", token="read-only"):
        def request(repo, token, suffix):
            if "/jobs?" in suffix:
                return evidence if evidence is not None else jobs()
            return {"workflow_runs": [candidate if candidate is not None else run()]}
        with patch.object(ci, "ancestor", return_value=True), \
             patch.object(ci, "git", return_value=b"same-tree\n"), \
             patch.object(ci, "classify", return_value=scope):
            return ci.plan(payload if payload is not None else event(), REPO, token,
                           event_name, request=request, now=NOW)

    def test_exact_full_baseline(self):
        self.assertEqual(self.decide()[:2], ("focused", "sound"))

    def test_non_full_step_never_reused(self):
        for conclusion in ("skipped", "failure", "cancelled", None):
            self.assertEqual(self.decide(evidence=jobs(conclusion))[0], "full")
        doc = jobs()
        doc["jobs"][0]["steps"] = []
        self.assertEqual(self.decide(evidence=doc)[0], "full")
        doc = jobs()
        doc["jobs"][0]["run_attempt"] = 2
        self.assertEqual(self.decide(evidence=doc)[0], "full")

    def test_untrusted_or_stale_baseline(self):
        for field, value in (("head_sha", HEAD), ("updated_at", "2026-11-26T11:00:00Z"),
                             ("path", "other.yml"), ("conclusion", "failure"),
                             ("head_repository", {"full_name": "other/awtarchy"})):
            candidate = run()
            candidate[field] = value
            self.assertEqual(self.decide(candidate=candidate)[0], "full")
        candidate = run()
        candidate["pull_requests"][0]["base"]["sha"] = HEAD
        self.assertEqual(self.decide(candidate=candidate)[0], "full")

    def test_ready_main_manual_and_fork_always_full(self):
        for name in ("push", "workflow_dispatch"):
            self.assertEqual(self.decide(event_name=name)[0], "full")
        for action in ("opened", "ready_for_review", "reopened"):
            payload = event()
            payload["action"] = action
            self.assertEqual(self.decide(payload=payload)[0], "full")
        payload = event()
        payload["pull_request"]["draft"] = False
        self.assertEqual(self.decide(payload=payload)[0], "full")
        payload = event()
        payload["pull_request"]["head"]["repo"]["full_name"] = "other/awtarchy"
        self.assertEqual(self.decide(payload=payload)[0], "full")
        self.assertEqual(self.decide(token="")[0], "full")
        self.assertEqual(self.decide(scope=None)[0], "full")

    def test_ancestry_and_checkout_must_match(self):
        with patch.object(ci, "ancestor", return_value=False):
            self.assertEqual(ci.plan(event(), REPO, "token", "pull_request")[0], "full")
        with patch.object(ci, "ancestor", return_value=True), \
             patch.object(ci, "git", side_effect=[b"merge", b"head"]):
            self.assertEqual(ci.plan(event(), REPO, "token", "pull_request")[0], "full")

    def test_missing_evidence_falls_back(self):
        with patch.object(ci, "ancestor", return_value=True), \
             patch.object(ci, "git", return_value=b"tree"):
            result = ci.plan(event(), REPO, "token", "pull_request",
                             request=lambda *args: {"workflow_runs": []}, now=NOW)
        self.assertEqual(result[0], "full")


class GitChanges(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.previous = os.getcwd()
        os.chdir(self.temp.name)
        self.addCleanup(os.chdir, self.previous)
        self.git("init", "-q")
        self.git("config", "user.name", "CI Fixture")
        self.git("config", "user.email", "ci@example.invalid")
        for path in (SOUND, "config/yazi/init.lua", "config/foot/foot.ini",
                     "config/hypr/scripts/quickshell_cursor_theme.sh",
                     "config/quickshell/awtarchy/QuickSettings.qml",
                     "config/quickshell/awtarchy-lock/shell.qml",
                     "local/bin/awtarchy", ci.HISTORY):
            self.write(path, b"original\n")
        self.old = self.commit()

    def git(self, *args):
        return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode().strip()

    def write(self, path, data):
        file = Path(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def test_narrow_sound_and_exact_history_append(self):
        body = b"changed sound UI\n"
        self.write(SOUND, body)
        line = hashlib.sha256(body).hexdigest() + "\t.config/" + SOUND.removeprefix("config/") + "\n"
        self.write(ci.HISTORY, b"original\n# history\n" + line.encode())
        self.assertEqual(ci.classify(self.old, self.commit()), "sound")

    def test_consecutive_focused_edits_keep_verified_history(self):
        installed = "." + SOUND
        history = b"original\n"
        for body in (b"first sound UI\n", b"second sound UI\n", b"third sound UI\n"):
            self.write(SOUND, body)
            history += (hashlib.sha256(body).hexdigest() + "\t" + installed + "\n").encode()
            self.write(ci.HISTORY, history)
            self.assertEqual(ci.classify(self.old, self.commit()), "sound")

    def test_history_must_include_current_digest(self):
        body = b"first sound UI\n"
        self.write(SOUND, body)
        entry = (hashlib.sha256(body).hexdigest() + "\t." + SOUND + "\n").encode()
        self.write(ci.HISTORY, b"original\n" + entry)
        self.commit()
        self.write(SOUND, b"second sound UI\n")
        self.assertIsNone(ci.classify(self.old, self.commit()))

    def test_incorrect_history_hash_runs_full(self):
        self.write(SOUND, b"changed\n")
        self.write(ci.HISTORY, b"original\n" + ("0" * 64 + "\t." + SOUND + "\n").encode())
        self.assertIsNone(ci.classify(self.old, self.commit()))

    def test_history_removal_runs_full(self):
        self.write(SOUND, b"changed\n")
        self.write(ci.HISTORY, b"rewritten\n")
        self.assertIsNone(ci.classify(self.old, self.commit()))

    def test_other_known_leaf_scopes(self):
        for path, scope in (("config/yazi/init.lua", "yazi"),
                            ("config/foot/foot.ini", "foot"),
                            ("config/hypr/scripts/quickshell_cursor_theme.sh", "cursor")):
            old = self.git("rev-parse", "HEAD")
            self.write(path, b"changed\n")
            self.assertEqual(ci.classify(old, self.commit()), scope)

    def test_mixed_or_shared_changes_run_full(self):
        self.write(SOUND, b"changed\n")
        sound_commit = self.commit()
        for path in ("config/quickshell/awtarchy/QuickSettings.qml",
                     "config/quickshell/awtarchy-lock/shell.qml", "local/bin/awtarchy",
                     "config/yazi/init.lua"):
            self.git("reset", "--hard", sound_commit)
            self.write(path, b"changed\n")
            self.assertIsNone(ci.classify(self.old, self.commit()))

    def test_added_removed_or_mode_changed_runs_full(self):
        self.write("config/yazi/new.lua", b"new\n")
        self.assertIsNone(ci.classify(self.old, self.commit()))
        self.git("reset", "--hard", self.old)
        Path(SOUND).unlink()
        self.assertIsNone(ci.classify(self.old, self.commit()))
        self.git("reset", "--hard", self.old)
        Path(SOUND).chmod(0o755)
        self.assertIsNone(ci.classify(self.old, self.commit()))

    def test_every_focused_command_exists(self):
        for commands in ci.FOCUSED_TESTS.values():
            for command in commands:
                self.assertTrue((ROOT / command[-1]).is_file(), command)


if __name__ == "__main__":
    unittest.main()
