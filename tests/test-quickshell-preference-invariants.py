#!/usr/bin/env python3
"""Behavioral regressions for Quickshell preference persistence (#423).

Run against real Bash helpers with a disposable HOME/cache; no compositor,
hardware, privileged operations, or installed user configuration is touched.
Known defects are expected to fail on the unpatched baseline.
"""
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPERS = (
    ROOT / "config/hypr/scripts/quickshell_application_state.sh",
    ROOT / "config/awtarchy/scripts/quickshell_application_state.sh",
)
FLYOUTS = {
    "clipboard": "clipboard_views",
    "notifications": "notification_views",
    "quick-settings": "quick_settings_views",
    "network": "network_views",
    "bluetooth": "bluetooth_views",
    "battery": "battery_views",
}


class PreferenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="awtarchy-state-test-")
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.state = self.home / "cache/awtarchy/quickshell-state.json"
        self.state.parent.mkdir(parents=True)
        self.env = dict(os.environ, HOME=str(self.home),
                        XDG_CACHE_HOME=str(self.home / "cache"),
                        XDG_CONFIG_HOME=str(self.home / "config"),
                        XDG_STATE_HOME=str(self.home / "state"),
                        XDG_RUNTIME_DIR=str(self.home / "run"),
                        HYPR_QUICKSHELL_SCRIPT="/bin/false")

    def seed(self, value):
        self.state.write_text(json.dumps(value) + "\n")

    def read(self):
        return json.loads(self.state.read_text())

    def run_helper(self, helper, *args, success=True):
        p = subprocess.run(["bash", str(helper), *args], env=self.env,
                           capture_output=True, text=True, timeout=15)
        if success:
            self.assertEqual(p.returncode, 0, p.stderr)
        return p

    def test_copy_does_not_promote_legacy_centering(self):
        for helper in HELPERS:
            with self.subTest(helper=helper):
                self.seed({"launcher_sizes": {
                    "legacy": {"centered": True},
                    "saved": {"centered": True, "saved": True, "save_version": 2},
                    "untouched": {"centered": False, "saved": True, "save_version": 2},
                }, "unrelated": {"preserve": True}})
                self.run_helper(helper, "copy-view", "420", "582", "100", "100",
                                "legacy", "saved")
                result = self.read()
                self.assertTrue(result["launcher_sizes"]["legacy"]["saved"])
                self.assertIsNot(result["launcher_sizes"]["legacy"].get("centered"), True)
                self.assertIs(result["launcher_sizes"]["saved"]["centered"], True)
                self.assertIs(result["launcher_sizes"]["untouched"]["centered"], False)
                self.assertEqual(result["unrelated"], {"preserve": True})

    def test_legacy_lock_does_not_promote_unrelated_fields(self):
        for helper in HELPERS:
            with self.subTest(helper=helper):
                self.seed({"launcher_sizes": {"DP-1": {
                    "centered": True, "text_scale": 180, "icon_scale": 150,
                }}, "unrelated": 1})
                self.run_helper(helper, "lock-size", "DP-1", "420", "582")
                record = self.read()["launcher_sizes"]["DP-1"]
                self.assertEqual((record["width"], record["height"]), (420, 582))
                self.assertIsNot(record.get("centered"), True)
                self.assertEqual(record.get("text_scale", 100), 100)
                self.assertEqual(record.get("icon_scale", 100), 100)

    def test_copy_flyouts_isolates_destination_and_privacy(self):
        for helper in HELPERS:
            for role, collection in FLYOUTS.items():
                with self.subTest(helper=helper, role=role):
                    before = {collection: {"DP-1": {"saved": True, "save_version": 2,
                                                   "width": 500, "height": 600},
                                           "DP-2": {"width": 999}},
                              "capture_allowed": {"launcher": True, "network": False},
                              "unrelated": {"keep": 42}}
                    self.seed(before)
                    self.run_helper(helper, "copy-flyout", role, "420", "582", "100", "100", "DP-2")
                    after = self.read()
                    self.assertEqual(after[collection]["DP-1"], before[collection]["DP-1"])
                    self.assertEqual(after[collection]["DP-2"], {
                        "width": 420, "height": 582, "text_scale": 100,
                        "icon_scale": 100, "saved": True, "save_version": 2})
                    self.assertEqual(after["capture_allowed"], before["capture_allowed"])
                    self.assertEqual(after["unrelated"], before["unrelated"])

    def test_concurrent_independent_writes_survive(self):
        self.seed({"unrelated": {"keep": 42}, "capture_allowed": {"network": False}})
        def write(i):
            return self.run_helper(HELPERS[i % len(HELPERS)], "save-view",
                                   f"test-{i}", "420", "582", "100", "100", "false")
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(write, range(12)))
        result = self.read()
        self.assertEqual(set(result["launcher_sizes"]), {f"test-{i}" for i in range(12)})
        self.assertEqual(result["unrelated"], {"keep": 42})
        self.assertEqual(result["capture_allowed"], {"network": False})

    def test_existing_corrupt_state_is_not_overwritten(self):
        for helper in HELPERS:
            for original in (b'{"monitors":', b'[]\n', b''):
                with self.subTest(helper=helper, original=original):
                    self.state.write_bytes(original)
                    p = self.run_helper(helper, "set-clock-date", "DP-1", "true", success=False)
                    self.assertEqual(self.state.read_bytes(), original)
                    self.assertNotEqual(p.returncode, 0)

    def test_invalid_value_does_not_modify_valid_state(self):
        for helper in HELPERS:
            with self.subTest(helper=helper):
                self.seed({"monitors": {"DP-1": {"enabled": True}}, "unrelated": 42})
                before = self.state.read_bytes()
                p = self.run_helper(helper, "save-view", "DP-1", "0", "582",
                                    "100", "100", "false", success=False)
                self.assertNotEqual(p.returncode, 0)
                self.assertEqual(self.state.read_bytes(), before)

    def test_visual_saves_never_change_capture_state(self):
        for helper in HELPERS:
            with self.subTest(helper=helper):
                # The older displayed preference can be true while another
                # component has since protected the surface. Geometry must
                # not write a stale copy of that independent setting.
                capture = {"launcher": False, "clipboard": True,
                           "network": False, "quick_settings": True}
                self.seed({"capture_allowed": capture, "unrelated": 42})
                self.run_helper(helper, "save-view", "DP-1", "420", "582",
                                "100", "100", "false", "keep")
                for role in FLYOUTS:
                    self.run_helper(helper, "save-flyout", role, "DP-1", "420",
                                    "582", "100", "100", "keep")
                    self.assertEqual(self.read()["capture_allowed"], capture)
                self.assertEqual(self.read()["unrelated"], 42)
                # Backward compatibility: an explicit privacy argument still
                # sets the permission for callers that intentionally own it.
                self.run_helper(helper, "save-view", "DP-1", "420", "582",
                                "100", "100", "false", "true")
                self.assertIs(self.read()["capture_allowed"]["launcher"], True)
                self.run_helper(helper, "save-flyout", "clipboard", "DP-1",
                                "420", "582", "100", "100", "false")
                self.assertIs(self.read()["capture_allowed"]["clipboard"], False)

    def test_notification_save_is_one_validated_write(self):
        for helper in HELPERS:
            with self.subTest(helper=helper):
                self.seed({"notification_views": {"DP-2": {"width": 999}},
                           "notification_popup_positions": {"DP-2": "top-left"},
                           "notification_popup_limit": 2,
                           "capture_allowed": {"notifications": False},
                           "unrelated": 42})
                before = self.state.read_bytes()
                args = ("save-flyout", "notifications", "DP-1", "420", "582",
                        "100", "100", "keep")
                bad = self.run_helper(helper, *args, "5", "invalid", success=False)
                self.assertNotEqual(bad.returncode, 0)
                self.assertEqual(self.state.read_bytes(), before)
                bad = self.run_helper(helper, *args, "21", "top-right", success=False)
                self.assertNotEqual(bad.returncode, 0)
                self.assertEqual(self.state.read_bytes(), before)
                # Fault injection at the only state-file rename. A failure
                # must not publish any part of the proposed settings.
                fakebin = self.home / "fakebin"
                fakebin.mkdir(exist_ok=True)
                mv = fakebin / "mv"
                mv.write_text("#!/bin/sh\nprintf 'injected mv failure\\n' >&2\nexit 71\n")
                mv.chmod(0o755)
                old_path = self.env["PATH"]
                self.env["PATH"] = str(fakebin) + os.pathsep + old_path
                try:
                    bad = self.run_helper(helper, *args, "5", "top-right", success=False)
                    self.assertNotEqual(bad.returncode, 0)
                    self.assertIn("injected mv failure", bad.stderr)
                    self.assertEqual(self.state.read_bytes(), before)
                finally:
                    self.env["PATH"] = old_path
                self.run_helper(helper, *args, "5", "top-right")
                after = self.read()
                self.assertEqual(after["notification_views"]["DP-1"]["width"], 420)
                self.assertEqual(after["notification_views"]["DP-2"]["width"], 999)
                self.assertEqual(after["notification_popup_limit"], 5)
                self.assertEqual(after["notification_popup_positions"],
                                 {"DP-1": "top-right", "DP-2": "top-left"})
                self.assertEqual(after["capture_allowed"], {"notifications": False})
                self.assertEqual(after["unrelated"], 42)
                self.run_helper(helper, *args, "5", "automatic")
                self.assertEqual(self.read()["notification_popup_positions"], {"DP-2": "top-left"})

    def test_cross_monitor_copy_is_atomic(self):
        order = ["brightness", "output-volume", "bar", "display-effects",
                 "submap", "wallpaper", "awtarchy", "smtty", "scheduler",
                 "numlock", "title-bars"]
        for helper in HELPERS:
            for role, command, collection, options in (
                ("notifications", "copy-flyout-with-popup-position",
                 "notification_views", ["top-right"]),
                ("quick-settings", "copy-flyout-with-layout",
                 "quick_settings_views", [json.dumps(order), '["scheduler"]']),
            ):
                with self.subTest(helper=helper, role=role):
                    self.seed({collection: {"DP-1": {"width": 900}},
                               "capture_allowed": {"notifications": False},
                               "notification_popup_positions": {"DP-1": "bottom-left"},
                               "quick_settings_layouts": {"DP-1": {"order": order}},
                               "unrelated": 42})
                    before = self.state.read_bytes()
                    args = [command, "420", "582", "100", "100"]
                    invalid = ["invalid"] if role == "notifications" else ["[]", "[]"]
                    bad = self.run_helper(helper, *args, *invalid, "DP-2", "DP-3", success=False)
                    self.assertNotEqual(bad.returncode, 0)
                    self.assertEqual(self.state.read_bytes(), before)
                    fakebin = self.home / "fakebin"
                    fakebin.mkdir(exist_ok=True)
                    mv = fakebin / "mv"
                    mv.write_text("#!/bin/sh\nprintf 'injected copy failure\\n' >&2\nexit 71\n")
                    mv.chmod(0o755)
                    old_path = self.env["PATH"]
                    self.env["PATH"] = str(fakebin) + os.pathsep + old_path
                    try:
                        bad = self.run_helper(helper, *args, *options, "DP-2", "DP-3", success=False)
                        self.assertNotEqual(bad.returncode, 0)
                        self.assertIn("injected copy failure", bad.stderr)
                        self.assertEqual(self.state.read_bytes(), before)
                    finally:
                        self.env["PATH"] = old_path
                    self.run_helper(helper, *args, *options, "DP-2", "DP-3")
                    after = self.read()
                    self.assertEqual(after[collection]["DP-1"], {"width": 900})
                    for monitor in ("DP-2", "DP-3"):
                        self.assertEqual(after[collection][monitor]["width"], 420)
                        if role == "notifications":
                            self.assertEqual(after["notification_popup_positions"][monitor], "top-right")
                        else:
                            self.assertEqual(after["quick_settings_layouts"][monitor]["order"], order)
                            self.assertEqual(after["quick_settings_layouts"][monitor]["hidden"], ["scheduler"])
                    self.assertEqual(after["capture_allowed"], {"notifications": False})
                    self.assertEqual(after["unrelated"], 42)
                    self.assertEqual(after["notification_popup_positions"]["DP-1"], "bottom-left")
                    self.assertEqual(after["quick_settings_layouts"]["DP-1"], {"order": order})

    def test_fish_and_bash_troubleshooting_wrapper(self):
        # The outer command is pasteable into either shell. Bash syntax is
        # inside the quoted child program, not interpreted by the login shell.
        command = """bash -c '
value="$(printf example)"
python3 - <<"PY"
print("diagnostic")
PY
printf "%s\\n" "$value"
'"""
        for shell in ("bash", "fish"):
            with self.subTest(shell=shell):
                self.assertIsNotNone(shutil.which(shell), f"{shell} required")
                result = subprocess.run([shell, "-c", command], env=self.env,
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, "diagnostic\nexample\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
