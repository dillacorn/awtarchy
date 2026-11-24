#!/usr/bin/env python3
"""Exercise actual component progress helpers with disposable state (#425)."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "local/share/awtarchy/awtarchy-runtime.sh"
COMMAND = ROOT / "local/bin/awtarchy"


def function(path, name):
    source = path.read_text()
    marker = "\n" + name + "() {\n"
    start = source.index(marker) + 1
    end = source.index("\n}\n", start) + 3
    return source[start:end]


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="awtarchy-component-")
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name)
        self.script = "\n".join((
            "set -euo pipefail",
            function(RUNTIME, "state_value"),
            function(RUNTIME, "record_component_update"),
            function(COMMAND, "component_version_status"),
            'STATE_DIR="$1"; shift',
            '"$@"',
        ))
        self.a = "a" * 40
        self.b = "b" * 40

    def call(self, *args, success=True):
        result = subprocess.run(
            ["bash", "-c", self.script, "fixture", str(self.state), *args],
            capture_output=True, text=True, timeout=5)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result.stdout

    def record(self, component, phase, tag, revision, **kwargs):
        return self.call("record_component_update", component, phase, tag, revision, **kwargs)

    def status(self, component, tag, **kwargs):
        return self.call("component_version_status", component, tag, str(self.state), **kwargs)

    def read(self, component):
        return dict(line.split("=", 1) for line in
                    (self.state / f"{component}-component-update").read_text().splitlines())

    def test_failed_or_interrupted_update_keeps_previous_revision(self):
        for component in ("sway", "umbriel"):
            with self.subTest(component=component):
                self.assertIn("not recorded", self.status(component, "v4.4.5", success=False))
                self.record(component, "current", "v4.4.5", self.a)
                self.assertIn(self.a, self.status(component, "v4.4.5"))
                self.record(component, "pending", "v4.4.6", self.b)
                self.assertEqual(self.read(component)["applied_revision"], self.a)
                self.assertEqual(self.read(component)["attempted_revision"], self.b)
                self.assertIn("Incomplete", self.status(component, "v4.4.6", success=False))
                self.record(component, "review-required", "v4.4.6", self.b)
                self.assertIn("last successful v4.4.5", self.status(component, "v4.4.6", success=False))
                self.record(component, "current", "v4.4.6", self.b)
                self.assertIn(self.b, self.status(component, "v4.4.6"))

    def test_independent_components_and_git_testing(self):
        self.record("sway", "current", "v4.4.5", self.a)
        sway = (self.state / "sway-component-update").read_bytes()
        label = "test/branch@" + self.b
        self.record("umbriel", "pending", label, self.b)
        self.assertIn(label, self.status("umbriel", label, success=False))
        self.assertEqual((self.state / "sway-component-update").read_bytes(), sway)
        self.record("umbriel", "current", label, self.b)
        self.assertIn(label, self.status("umbriel", label))
        self.assertIn("differs", self.status("sway", label, success=False))

    def test_bad_targets_and_symlinks_are_not_overwritten(self):
        self.record("sway", "current", "v4.4.5", self.a)
        original = (self.state / "sway-component-update").read_bytes()
        self.record("sway", "pending", "v4.4.6", "invalid", success=False)
        self.record("sway", "invalid", "v4.4.6", self.b, success=False)
        self.record("sway", "pending", "bad\nlabel", self.b, success=False)
        self.assertEqual((self.state / "sway-component-update").read_bytes(), original)
        outside = self.state / "personal"
        outside.write_text("do not change")
        (self.state / "umbriel-component-update").symlink_to(outside)
        self.record("umbriel", "pending", "v4.4.6", self.b, success=False)
        self.assertEqual(outside.read_text(), "do not change")

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS") == "true" and os.geteuid() != 0,
                         "root handoff fixture runs only on hosted non-root CI")
    def test_root_update_preserves_desktop_user_ownership(self):
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
        self.record("sway", "current", "v4.4.5", self.a)
        target = self.state / "sway-component-update"
        for phase in ("pending", "current"):
            result = subprocess.run(
                ["sudo", "-n", "env", "TARGET_USER=" + user,
                 "bash", "-c", self.script, "fixture", str(self.state),
                 "record_component_update", "sway", phase, "v4.4.6", self.b],
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(target.stat().st_uid, os.getuid())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.read("sway")["state"], phase)
        self.assertIn(self.b, self.status("sway", "v4.4.6"))
        # Normal-user retries also accept the record from the root-run update.
        self.record("sway", "pending", "v4.4.7", self.a)
        self.assertEqual(self.read("sway")["applied_revision"], self.b)

    def test_component_staging_follows_primary_rollback_and_stamp(self):
        # Ordering invariant complements the real state helper tests above.
        source = RUNTIME.read_text()
        start = source.index("  if ! confirm_live_update_result; then")
        end = source.index("\nmain \"$@\"\n}", start)
        body = source[start:end]
        staging = body.index("  # Independent component updates run")
        self.assertLess(body.index("remove_quickshell_update_legacy_files"), staging)
        self.assertLess(body.index("commit_baseline"), staging)
        self.assertLess(body.index('write_version_stamp "$source_label"'), staging)
        self.assertNotIn("rollback_quickshell_update", body[staging:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
