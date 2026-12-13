#!/usr/bin/env python3
"""Pure conversion, config preservation, and failure-path tests."""
import types
import subprocess
import os
import math
import pathlib
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
launcher = (ROOT / "local/bin/awtarchy").read_text()
source = launcher.split("3<<'PY_MOUSE_MANAGER'\n", 1)[1].split("\nPY_MOUSE_MANAGER\n", 1)[0]
m = types.ModuleType("mouse_manager")
exec(compile(source, "awtarchy:mouse_manager", "exec"), m.__dict__)


class MouseManager(unittest.TestCase):
    def setUp(self):
        self.common = dict(INPUT_DPI=1600, SENS_MULT=.4, YX_RATIO=1.18, ANGLE_ROTATION=-.8)

    def test_linear_jump(self):
        step, points, base, cap = m.curve("linear", dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34))
        self.assertEqual(step, 1)
        self.assertEqual(base, .25)
        self.assertEqual(cap, 1.34)
        self.assertAlmostEqual(points[24], 6)
        self.assertAlmostEqual(points[25], 8.375)
        self.assertAlmostEqual(points[-1] - points[-2], .335)
        self.assertLessEqual(len(points), 64)

    def test_no_accel_and_validation(self):
        self.assertEqual(m.curve("no-accel", self.common)[:2], (1., [0., .25]))
        for cap in (0, -1):
            with self.assertRaises(ValueError):
                m.curve("linear", dict(self.common, ACCEL=10, OFFSET=15, OUTPUT_CAP=cap))
        with self.assertRaises(ValueError):
            m.curve("no-accel", dict(self.common, INPUT_DPI=float("nan")))

    def test_other_modes(self):
        for mode, p in (
            ("natural", dict(DECAY_RATE=.5, OFFSET=5, LIMIT=1.5)),
            ("synchronous", dict(GAMMA=1, SMOOTH=.1, MOTIVITY=1.5, SYNC_SPEED=10)),
        ):
            step, points, base, cap = m.curve(mode, dict(self.common, **p))
            self.assertLessEqual(len(points), 64)
            self.assertTrue(all(math.isfinite(x) and x >= 0 for x in points))
            self.assertAlmostEqual((points[-1]-points[-2])/step, base*cap)

    def test_interactive_transport(self):
        function = launcher.split("run_mouse_manager() {\n", 1)[1].split("\nPY_MOUSE_MANAGER\n}", 1)[0]
        script = "have() { command -v \"$1\" >/dev/null; }\nrun_mouse_manager() {\n" + function + "\nPY_MOUSE_MANAGER\n}\nrun_mouse_manager native"
        if os.geteuid() != 0:
            result = subprocess.run(["bash", "-c", script], input="\n", text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Native profile", result.stdout)

    def test_saved_partial_profile(self):
        values = dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)
        def read(name, saved):
            if name == "MODE":
                return 0
            if name == "ANGLE_ROTATION":
                raise FileNotFoundError(name)
            return values[name]
        with patch.object(m, "read_parameter", side_effect=read), patch.object(m, "command", return_value="maccel-cli 0.5.6"), patch("builtins.input", return_value="-0.8") as prompt:
            self.assertEqual(m.import_profile(True, complete_missing=True), ("linear", values))
            prompt.assert_called_once()

    def test_native_render(self):
        profile = "custom 1 0 0.25 0.5"
        path = ROOT / "compositors/umbriel/config.toml"
        body = path.read_text()
        result = m.render("umbriel", body, profile, 0)
        a, b = tomllib.loads(body), tomllib.loads(result)
        a["input"]["mouse"].update(accel_profile=profile, sensitivity=0)
        self.assertEqual(a, b)
        self.assertEqual(m.render("umbriel", result, profile, 0), result)
        self.assertEqual(tomllib.loads(m.render("umbriel", result, "flat", 0))["input"]["mouse"]["accel_profile"], "flat")
        hypr = (ROOT / "config/hypr/hyprland.lua").read_text()
        result = m.render("hyprland", hypr, profile, 0)
        self.assertIn('accel_profile = "'+profile+'"', result)
        self.assertIn("force_no_accel = 0,", result)
        self.assertIn("force_no_accel = 1,", m.render("hyprland", result, "flat", 0, True))
        sway = (ROOT / "compositors/sway/config").read_text()
        self.assertIn("pointer_accel -0.3", m.render("sway", sway, "adaptive", -.3))
        with self.assertRaises(ValueError):
            m.render("sway", sway, profile, 0)

    def test_saved_data_not_executed(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = pathlib.Path(tmp)
            path = folder / "set_last_SENS_MULT_value.sh"
            path.write_text("echo 1073741824 > /sys/module/maccel/parameters/SENS_MULT;")
            with patch.object(m, "RESETS", folder):
                self.assertEqual(m.read_parameter("SENS_MULT", True), .25)
                path.write_text("echo 1073741824 > /sys/module/maccel/parameters/SENS_MULT; touch unexpected")
                with self.assertRaises(ValueError):
                    m.read_parameter("SENS_MULT", True)

    def test_cancel_loaded_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            entry = root / m.ENTRY["umbriel"]
            managed = root / m.RELATIVE["umbriel"]
            managed.parent.mkdir(parents=True)
            entry.write_text((ROOT / "compositors/umbriel/native-config.toml").read_text())
            original = (ROOT / "compositors/umbriel/config.toml").read_bytes()
            managed.write_bytes(original)
            profile = "custom 1 0 0.25"
            with patch.object(m, "module_loaded", return_value=True), patch("builtins.input", return_value="n"):
                m.apply(root, ["umbriel"], profile, 0)
            with patch.object(m, "module_loaded", return_value=False), patch("builtins.input", return_value="n"):
                m.apply(root, ["umbriel"], profile, 0)
            self.assertEqual(managed.read_bytes(), original)
            with patch.object(m, "module_loaded", return_value=False), patch("builtins.input", return_value="y"), \
                 patch.object(m, "validate"), patch.object(m, "current", return_value="umbriel"), \
                 patch.object(m, "reload_and_verify", side_effect=ValueError("test failure")), \
                 patch.object(m, "command", return_value=""), patch.dict(m.os.environ, XDG_STATE_HOME=str(root / "state")):
                with self.assertRaisesRegex(ValueError, "test failure"):
                    m.apply(root, ["umbriel"], profile, 0)
            self.assertEqual(managed.read_bytes(), original)
            self.assertEqual(list((root / "state").rglob("umbriel.original"))[0].read_bytes(), original)
            self.assertEqual(len(list((root / "state").rglob("manifest.json"))), 1)
            self.assertFalse((root / "state/awtarchy/mouse-manager/umbriel.json").exists())

    def test_kernel_switch_preserves_saved_profile(self):
        for name in m.COMPOSITORS:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = pathlib.Path(tmp)
                entry = root / m.ENTRY[name]
                path = root / m.RELATIVE[name]
                path.parent.mkdir(parents=True)
                entry.parent.mkdir(parents=True, exist_ok=True)
                if name == "hyprland":
                    original = (ROOT / "config/hypr/hyprland.lua").read_text()
                elif name == "umbriel":
                    entry.write_text((ROOT / "compositors/umbriel/native-config.toml").read_text())
                    original = (ROOT / "compositors/umbriel/config.toml").read_text()
                else:
                    entry.write_text("include awtarchy/config/config\n")
                    original = (ROOT / "compositors/sway/config").read_text()
                path.write_text(original)
                profile = "adaptive" if name == "sway" else "custom 1 0 0.25"
                speed = -.4 if name == "sway" else 0
                expected = m.profile_spec(name, profile, speed)
                with patch.dict(m.os.environ, XDG_STATE_HOME=str(root / "state")), \
                     patch.object(m, "validate"), patch.object(m, "current", return_value=name), \
                     patch.object(m, "reload_and_verify"), patch("builtins.input", return_value="y"), \
                     patch.object(m, "live_matches", return_value=True):
                    with patch.object(m, "module_loaded", return_value=True):
                        m.apply(root, [name], profile, speed)
                        self.assertEqual(m.read_setting(name, path.read_text()), m.baseline_for(name))
                        self.assertEqual(m.read_record(root, name)[1]["native"], expected)
                    with patch.object(m, "module_loaded", return_value=False):
                        m.login(root)
                        self.assertEqual(m.read_setting(name, path.read_text()), expected)
                    # Unrelated edits survive both switching directions.
                    suffix = "\n-- preserved\n" if name == "hyprland" else "\n# preserved\n"
                    path.write_text(path.read_text() + suffix)
                    with patch.object(m, "module_loaded", return_value=True):
                        m.login(root)
                        self.assertEqual(m.read_setting(name, path.read_text()), m.baseline_for(name))
                    with patch.object(m, "module_loaded", return_value=False):
                        m.login(root)
                        self.assertEqual(m.read_setting(name, path.read_text()), expected)
                        self.assertTrue(path.read_text().endswith(suffix))
                        before = path.read_bytes()
                        backups = len(list(m.state_dir().glob("backup-*")))
                        m.login(root)
                        self.assertEqual(path.read_bytes(), before)
                        self.assertEqual(len(list(m.state_dir().glob("backup-*"))), backups)
                        with patch.object(m, "live_matches", return_value=False):
                            with self.assertRaisesRegex(ValueError, "Active mouse profile could not be confirmed"):
                                m.login(root)
                        self.assertEqual(path.read_bytes(), before)
                        self.assertEqual(len(list(m.state_dir().glob("backup-*"))), backups)

    def test_adopt_existing_native_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = root / m.RELATIVE["umbriel"]
            path.parent.mkdir(parents=True)
            (root / m.ENTRY["umbriel"]).write_text((ROOT / "compositors/umbriel/native-config.toml").read_text())
            profile = "custom 1 0 0.25"
            path.write_text(m.render("umbriel", (ROOT / "compositors/umbriel/config.toml").read_text(), profile, 0))
            with patch.dict(m.os.environ, XDG_STATE_HOME=str(root / "state")), \
                 patch.object(m, "current", return_value="umbriel"), patch.object(m, "validate"), \
                 patch.object(m, "reload_and_verify"), patch.object(m, "live_matches", return_value=True):
                with patch.object(m, "module_loaded", return_value=False):
                    m.login(root)
                    self.assertFalse(m.state_dir().exists())
                with patch.object(m, "module_loaded", return_value=True):
                    m.login(root)
                    self.assertEqual(m.read_record(root, "umbriel")[1]["native"], (profile, 0., False))
                with patch.object(m, "module_loaded", return_value=False):
                    m.login(root)
                    self.assertEqual(m.read_setting("umbriel", path.read_text()), (profile, 0., False))


    def test_editor_import_graph_and_jump(self):
        imported = dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)
        draft = {"mode": "linear", "values": imported}
        profile, speed = m.editor_result(draft)
        self.assertEqual(profile, m.custom_profile(*m.curve("linear", imported)[:2]))
        self.assertEqual(speed, 0)
        rows, summary = m.editor_graph(profile, 1600, 50, 8)
        self.assertIn("first 400", summary)
        self.assertIn("max 536", summary)
        self.assertTrue(any("*" in row for row in rows))
        self.assertAlmostEqual(m.gain_at(1., [0., .25, 1.], 1.5), .625/1.5)
        self.assertAlmostEqual(m.gain_at(1., [0., .25, 1.], 3.), 1.75/3)
        jump = m.editor_defaults("jump", draft)
        jump["values"].update(JUMP_SPEED=24, OUTPUT_CAP=1.34)
        profile, _ = m.editor_result(jump)
        step, *points = map(float, profile.split()[1:])
        self.assertAlmostEqual(m.gain_at(step, points, 20), .25)
        self.assertAlmostEqual(m.gain_at(step, points, 30), .335)
        jump["values"]["JUMP_SPEED"] = 0
        with self.assertRaises(ValueError):
            m.editor_result(jump)

    def test_legacy_editor_roundtrip(self):
        profile = "custom 1 0 0.25 0.5 0.75"
        draft = {"mode": "saved", "source": profile, "speed": 0.,
                 "values": {"INPUT_DPI": 1600., "GAIN_SCALE": 1., "VELOCITY_SCALE": 1.}}
        self.assertEqual(m.editor_result(draft), (profile, 0.))
        draft["values"].update(GAIN_SCALE=2., VELOCITY_SCALE=2.)
        self.assertEqual(m.editor_result(draft), ("custom 2 0 1 2 3", 0.))
        draft["values"]["GAIN_SCALE"] = 100
        with self.assertRaises(ValueError):
            m.editor_result(draft)

    def test_editor_metadata_survives_kernel_switch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = root / m.RELATIVE["umbriel"]
            path.parent.mkdir(parents=True)
            (root / m.ENTRY["umbriel"]).write_text((ROOT / "compositors/umbriel/native-config.toml").read_text())
            path.write_text((ROOT / "compositors/umbriel/config.toml").read_text())
            draft = {"mode": "linear", "values": dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)}
            profile, speed = m.editor_result(draft)
            with patch.dict(m.os.environ, XDG_STATE_HOME=str(root / "state")), \
                 patch.object(m, "validate"), patch.object(m, "current", return_value="umbriel"), \
                 patch.object(m, "reload_and_verify"), patch.object(m, "live_matches", return_value=True), \
                 patch("builtins.input", return_value="y"):
                with patch.object(m, "module_loaded", return_value=True):
                    m.apply(root, ["umbriel"], profile, speed, editor=draft)
                    self.assertEqual(m.draft_from_saved(root, "umbriel"), draft)
                with patch.object(m, "module_loaded", return_value=False):
                    m.login(root)
                    self.assertEqual(m.draft_from_saved(root, "umbriel"), draft)
                    path.write_text(m.render("umbriel", path.read_text(), "custom 1 0 0.5", 0))
                    m.login(root)
                    self.assertEqual(m.draft_from_saved(root, "umbriel")["mode"], "saved")
                    self.assertNotIn("editor", m.read_record(root, "umbriel")[1])

    def test_editor_keyboard_mouse_and_cancel(self):
        import curses
        class Screen:
            def __init__(self, keys):
                self.keys = iter(keys)
            def getmaxyx(self):
                return 28, 90
            def erase(self):
                pass
            def addnstr(self, *args):
                pass
            def refresh(self):
                pass
            def get_wch(self):
                return next(self.keys)
        with patch.object(curses, "mousemask"), patch.object(curses, "mouseinterval"), \
             patch.object(curses, "curs_set"), patch.object(m, "module_loaded", return_value=False):
            draft = m.editor_defaults("flat")
            result = m.editor_screen(Screen([curses.KEY_DOWN, curses.KEY_RIGHT, "s"]), draft, False)
            self.assertEqual(m.editor_result(result), ("flat", .1))
            draft = m.editor_defaults("flat")
            with patch.object(curses, "getmouse", return_value=(0, 85, 22, 0, curses.BUTTON1_CLICKED)):
                result = m.editor_screen(Screen([curses.KEY_MOUSE, "s"]), draft, False)
            self.assertEqual(m.editor_result(result), ("flat", .1))
            self.assertIsNone(m.editor_screen(Screen([curses.KEY_RIGHT, "\x1b"]), m.editor_defaults("flat"), False))
            result = m.editor_screen(Screen([curses.KEY_RIGHT, "s"]), m.editor_defaults("flat"), False)
            self.assertEqual(m.editor_result(result), ("adaptive", 0.))


    def test_preview_transaction_restores_and_preserves_overrides(self):
        expected = {"accel_profile": "flat", "sensitivity": 0.}
        desired = {"accel_profile": "custom 1 0 0.25", "sensitivity": -.1}
        live = {key: (value, False) for key, value in expected.items()}
        calls = []
        def read(key):
            return live[key]
        def write(key, value):
            calls.append(("set", key))
            live[key] = (value, True)
        def unset(key):
            calls.append(("unset", key))
            live[key] = (expected[key], False)
        def wait():
            self.assertEqual(live, {key: (value, True) for key, value in desired.items()})
        with patch.object(m, "module_loaded", return_value=False):
            m.preview_transaction(read, write, unset, expected, desired, lambda: False, wait, lambda _: None)
            self.assertEqual(live, {key: (value, False) for key, value in expected.items()})
            self.assertEqual(calls, [("set", "accel_profile"), ("set", "sensitivity"),
                                     ("unset", "sensitivity"), ("unset", "accel_profile")])
            calls.clear()
            live["sensitivity"] = (.4, True)
            with self.assertRaisesRegex(ValueError, "runtime overrides"):
                m.preview_transaction(read, write, unset, expected, desired, lambda: False, wait, lambda _: None)
            self.assertEqual(calls, [])
            self.assertEqual(live["sensitivity"], (.4, True))
            live["sensitivity"] = (0., False)
            def failed_write(key, value):
                write(key, value)
                if key == "sensitivity":
                    raise ValueError("IPC failed after application")
            with self.assertRaisesRegex(ValueError, "IPC failed"):
                m.preview_transaction(read, failed_write, unset, expected, desired, lambda: False, wait, lambda _: None)
            self.assertEqual(live, {key: (value, False) for key, value in expected.items()})
            def foreign_change():
                live["sensitivity"] = (.7, True)
            with self.assertRaisesRegex(m.PreviewRollbackError, "another override preserved"):
                m.preview_transaction(read, write, unset, expected, desired, lambda: False, foreign_change, lambda _: None)
            self.assertEqual(live["sensitivity"], (.7, True))
            self.assertEqual(live["accel_profile"], ("flat", False))
            live["sensitivity"] = (0., False)
            calls.clear()
            m.preview_transaction(read, write, unset, expected, desired, lambda: True, wait, lambda _: None)
            self.assertEqual(calls, [])
        with patch.object(m, "module_loaded", return_value=True):
            with self.assertRaisesRegex(ValueError, "Maccel"):
                m.preview_transaction(read, write, unset, expected, desired, lambda: False, wait, lambda _: None)
            self.assertEqual(calls, [])



    def test_legacy_profile_recovers_only_exact_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = root / m.RELATIVE["umbriel"]
            path.parent.mkdir(parents=True)
            (root / m.ENTRY["umbriel"]).write_text((ROOT / "compositors/umbriel/native-config.toml").read_text())
            p = dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)
            draft = {"mode": "linear", "values": p}
            profile, speed = m.editor_result(draft)
            stock = (ROOT / "compositors/umbriel/config.toml").read_text()
            path.write_text(m.render("umbriel", stock, profile, speed))
            with patch.dict(m.os.environ, XDG_STATE_HOME=str(root / "state")), \
                 patch.object(m.shutil, "which", return_value="/fixture/maccel"), \
                 patch.object(m, "module_loaded", return_value=False), \
                 patch.object(m, "import_profile", return_value=("linear", p)) as imported:
                self.assertEqual(m.draft_from_saved(root, "umbriel"), draft)
                imported.assert_called_once_with(True)
                path.write_text(m.render("umbriel", stock, "custom 1 0 0.5", 0))
                self.assertEqual(m.draft_from_saved(root, "umbriel")["mode"], "saved")
                imported.side_effect = FileNotFoundError("saved source unavailable")
                self.assertEqual(m.draft_from_saved(root, "umbriel")["source"], "custom 1 0 0.5")

    def test_preview_worker_cancels_and_restores_on_parent_loss(self):
        import curses
        import signal
        import time
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            marker = root / "preview-state"
            class Screen:
                def __init__(self, cancel):
                    self.cancel = cancel
                def timeout(self, _):
                    pass
                def getmaxyx(self):
                    return 25, 80
                def move(self, *args):
                    pass
                def clrtoeol(self):
                    pass
                def addnstr(self, *args):
                    pass
                def refresh(self):
                    pass
                def get_wch(self):
                    time.sleep(.02)
                    if self.cancel and marker.exists():
                        return "\x1b"
                    raise curses.error()
            def preview(_root, _result, cancelled, wait, announce):
                marker.write_text("active")
                announce("active")
                wait()
                marker.write_text("restored after cancellation" if cancelled() else "restored after timeout")
            def await_marker(value):
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    if marker.exists() and marker.read_text() == value:
                        return True
                    time.sleep(.02)
                return False
            with patch.object(m, "preview_umbriel", side_effect=preview), \
                 patch.object(m, "module_loaded", return_value=False):
                self.assertIn("restored", m.timed_preview(Screen(True), root, ("flat", 0)))
                self.assertEqual(marker.read_text(), "restored after cancellation")
                marker.unlink()
                pid = os.fork()
                if pid == 0:
                    try:
                        m.timed_preview(Screen(False), root, ("flat", 0))
                    finally:
                        os._exit(1)
                try:
                    self.assertTrue(await_marker("active"), "preview worker never became active")
                finally:
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
                self.assertTrue(await_marker("restored after cancellation"),
                                "preview worker did not restore on editor death")



    def test_editor_target_defaults_and_explicit_selection(self):
        root = pathlib.Path("/fixture")
        profile = "custom 1 0 0.25"
        with patch.object(m, "target", return_value=root), \
             patch.object(m, "current", return_value="umbriel"):
            for answer, preferred, expected in (
                ("", "umbriel", ["umbriel"]),
                ("", "hyprland", ["hyprland"]),
                ("q", "umbriel", []),
                ("a", "umbriel", [n for n in m.COMPOSITORS if n != "sway"]),
                ("", None, []),
                ("", "sway", []),
            ):
                with self.subTest(answer=answer, preferred=preferred), \
                     patch("builtins.input", return_value=answer):
                    self.assertEqual(m.select_targets(root, profile, preferred), expected)
            available = [n for n in m.COMPOSITORS if n != "sway"]
            other = available.index("hyprland") + 1
            with patch("builtins.input", return_value=str(other)):
                self.assertEqual(m.select_targets(root, profile, "umbriel"), ["hyprland"])
        with patch.object(m, "target", return_value=root), \
             patch.object(m, "current", return_value="sway"), \
             patch("builtins.input", return_value=""):
            self.assertEqual(m.select_targets(root, profile, "sway"), [])
            self.assertEqual(m.select_targets(root, "flat", "sway"), ["sway"])

    def test_editor_enter_save_current_and_cancel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = root / m.RELATIVE["umbriel"]
            path.parent.mkdir(parents=True)
            (root / m.ENTRY["umbriel"]).write_text((ROOT / "compositors/umbriel/native-config.toml").read_text())
            original = (ROOT / "compositors/umbriel/config.toml").read_bytes()
            path.write_bytes(original)
            draft = m.editor_defaults("flat")
            draft["values"]["SPEED"] = -.3
            profile, speed = m.editor_result(draft)
            with patch.dict(m.os.environ, XDG_STATE_HOME=str(root / "state")), \
                 patch.object(m, "module_loaded", return_value=False), \
                 patch.object(m, "current", return_value="umbriel"), \
                 patch.object(m, "validate"), patch.object(m, "reload_and_verify") as reload:
                for answers in (["q"], ["", "n"], ["", "q"]):
                    with patch("builtins.input", side_effect=answers):
                        m.save_editor(root, draft)
                    self.assertEqual(path.read_bytes(), original)
                    self.assertFalse(m.state_dir().exists())
                with patch("builtins.input", return_value=""):
                    m.apply(root, ["umbriel"], profile, speed)
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse(m.state_dir().exists())
                with patch.object(m, "current", return_value="hyprland"), \
                     patch("builtins.input", side_effect=["", ""]):
                    m.save_editor(root, draft, preferred="umbriel")
                self.assertEqual(path.read_bytes(), original)
                self.assertFalse(m.state_dir().exists())
                with patch("builtins.input", side_effect=["", "d", ""]) as prompt:
                    m.save_editor(root, draft)
                self.assertEqual(prompt.call_count, 3)
                self.assertEqual(m.read_setting("umbriel", path.read_text()),
                                 m.profile_spec("umbriel", profile, speed))
                self.assertEqual(m.read_record(root, "umbriel")[1]["native"],
                                 m.profile_spec("umbriel", profile, speed))
                reload.assert_called_once_with("umbriel", *m.profile_spec("umbriel", profile, speed))


if __name__ == "__main__":
    unittest.main()
