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
        self.common = dict(INPUT_DPI=1600, SENS_MULT=.4, YX_RATIO=1.18125, ANGLE_ROTATION=-1.)
        # These fixtures must behave identically from CI or a real terminal.
        terminal = patch.object(m, "interactive_terminal", return_value=False)
        terminal.start()
        self.addCleanup(terminal.stop)

    def test_proton_mouse_help(self):
        with patch("builtins.print") as output:
            m.proton_mouse_help()
        lines = "\n".join(call.args[0] for call in output.call_args_list)
        self.assertIn("PROTON_ENABLE_WAYLAND=1 WAYLANDDRV_RAWINPUT=0 gamemoderun %command%", lines)
        self.assertIn("GE-Proton", lines)
        self.assertIn("GameMode is optional", lines)
        self.assertIn("native Wayland backend", lines)
        self.assertIn("Heroic: game Settings > Advanced > Environment Variables", lines)
        self.assertIn("PROTON_ENABLE_WAYLAND = 1", lines)
        self.assertIn("WAYLANDDRV_RAWINPUT = 0", lines)
        self.assertIn("Outside Steam, do not use %command% or gamemoderun as an environment variable", lines)

    def test_hardware_mouse_help(self):
        with patch("builtins.print") as output:
            m.hardware_mouse_help(self.common)
        lines = "\n".join(call.args[0] for call in output.call_args_list)
        self.assertIn("X 1600 DPI, Y 1890 DPI, rotation -1 degrees (Y/X 1.18125)", lines)
        self.assertIn("Maccel Y/X 1 and rotation 0", lines)
        old = dict(self.common, YX_RATIO=1.18, ANGLE_ROTATION=-.8)
        with patch("builtins.print") as output:
            m.hardware_mouse_help(old)
        self.assertIn("Y 1888 DPI, rotation -0.8 degrees (Y/X 1.18)",
                      "\n".join(call.args[0] for call in output.call_args_list))
        self.assertEqual(m.curve("no-accel", old), m.curve("no-accel", self.common))
        self.assertEqual(old["YX_RATIO"], 1.18)
        self.assertEqual(old["ANGLE_ROTATION"], -.8)
        with patch("builtins.print") as output:
            m.hardware_mouse_help({"INPUT_DPI": 1600})
        self.assertNotIn("Your profile:", "\n".join(call.args[0] for call in output.call_args_list))
        neutral = dict(self.common, YX_RATIO=1, ANGLE_ROTATION=0)
        with patch("builtins.print") as output:
            m.hardware_mouse_help(neutral)
        output.assert_not_called()
        with patch("builtins.print") as output:
            m.hardware_mouse_help(dict(self.common, INPUT_DPI=800, YX_RATIO=1.25, ANGLE_ROTATION=2))
        lines = "\n".join(call.args[0] for call in output.call_args_list)
        self.assertIn("X 800 DPI, Y 1000 DPI, rotation 2 degrees", lines)
        self.assertNotIn("1890", lines)

    def test_shipped_compositor_mouse_guides(self):
        paths = (
            ("config/hypr/hyprland.lua", "--"),
            ("compositors/sway/config", "#"),
            ("compositors/umbriel/config.toml", "#"),
        )
        for path, marker in paths:
            with self.subTest(path=path):
                body = (ROOT / path).read_text()
                for line in (
                    "  - Y/X Ratio:         1.18125   -- 1890 / 1600",
                    "  - Angle Rotation:    -1",
                    "  Hardware X DPI:      1600",
                    "  Hardware Y DPI:      1890",
                    "  Sensor rotation:     -1 degree",
                    "  - 16:10 stretched:   1.3125   -- Y DPI 2100; 1728x1080 stretched to 1920x1080",
                    "  - 4:3 stretched:     1.575    -- Y DPI 2520; 1440x1080 stretched to 1920x1080",
                    "  PROTON_ENABLE_WAYLAND=1 WAYLANDDRV_RAWINPUT=0 gamemoderun %command%",
                    "  Heroic: game Settings > Advanced > Environment Variables:",
                    "  PROTON_ENABLE_WAYLAND = 1",
                    "  WAYLANDDRV_RAWINPUT = 0",
                    "  Outside Steam, do not use %command% or gamemoderun as an environment variable.",
                ):
                    self.assertIn(marker + " " + line + "\n", body)
                self.assertNotIn(marker + "   - Y/X Ratio:         1.18\n", body)
                self.assertNotIn(marker + "   - Angle Rotation:    -0.8\n", body)
        self.assertIn("Sway has no custom curve support", (ROOT / paths[1][0]).read_text())
        for width, ratio, y_dpi in ((1920, 1.18125, 1890),
                                     (1728, 1.3125, 2100), (1440, 1.575, 2520)):
            self.assertAlmostEqual(1890 / 1600 * 1920 / width, ratio)
            self.assertAlmostEqual(1600 * ratio, y_dpi)

    def test_linear_jump(self):
        values = dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)
        step, points, base, cap = m.curve("linear", values)
        old_step, old_points, _, _ = m.curve("linear", values, legacy=True)
        self.assertEqual(old_step, 1)
        self.assertAlmostEqual(old_points[24], 6)
        self.assertAlmostEqual(old_points[25], 8.375)
        self.assertEqual(base, .25)
        self.assertEqual(cap, 1.34)
        self.assertAlmostEqual(m.gain_at(step, points, 0), .25)
        self.assertAlmostEqual((points[-1]-points[-2])/step, .335)
        self.assertLessEqual(len(points), 64)
        # Independent dense sweep of the Maccel driver formula.
        def error(s, p):
            peak = 0.
            for i in range(10001):
                raw = 23 + i / 5000
                normalized = raw * .625
                expected = .25 * (1 + min(.34, 1000*max(0., normalized-15)**2/normalized))
                peak = max(peak, abs(m.gain_at(s, p, raw)/expected-1))
            return peak
        self.assertGreater(error(old_step, old_points), .22)
        self.assertLess(error(step, points), .12)
        self.assertLess(step, old_step)
        native, summary, details = m.editor_comparison(
            {"mode": "linear", "values": values}, (m.custom_profile(step, points), 0.))
        self.assertEqual(native["ACCEL"], "625 coefficient")
        self.assertEqual(native["OFFSET"], "24 counts/ms")
        self.assertEqual(native["SENS_MULT"], "0.25x multiplier")
        self.assertEqual(native["OUTPUT_CAP"], "0.335x fast")
        self.assertNotIn("YX_RATIO", native)
        self.assertNotIn("ANGLE_ROTATION", native)
        self.assertIn("Separate X/Y DPI: 1600 / 1890 (not supported by libinput)", details)
        self.assertIn("Sensor rotation: -1 deg (not supported by libinput)", details)
        self.assertIn("Suggested values assume equal original X/Y DPI and zero hardware rotation.", details)
        self.assertIn("Set supported corrections in mouse software; Awtarchy does not apply them.", details)
        self.assertIn("64 pts", summary)
        self.assertIn("sampled error", summary)
        self.assertEqual(m.curve("linear", values)[1], points)
        points[1] = 999
        self.assertNotEqual(m.curve("linear", values)[1][1], 999)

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
            old_step, old_points, _, _ = m.curve(mode, dict(self.common, **p), legacy=True)
            samples = m.curve_samples(m.maccel_model(mode, dict(self.common, **p)))
            self.assertLessEqual(m.sampled_curve_error(step, points, samples),
                                 m.sampled_curve_error(old_step, old_points, samples)+1e-6)

    def test_editor_comparisons_all_modes(self):
        for mode in (*m.EDITOR_MODES, "saved"):
            with self.subTest(mode=mode):
                if mode == "saved":
                    draft = {"mode": "saved", "source": "custom 1 0 0.25 0.5", "speed": 0.,
                             "values": {"INPUT_DPI": 1600., "GAIN_SCALE": 1., "VELOCITY_SCALE": 1.}}
                else:
                    draft = m.editor_defaults(mode)
                result = m.editor_result(draft)
                native, summary, details = m.editor_comparison(draft, result)
                self.assertEqual(set(m.editor_fields(draft)), set(native))
                self.assertIn("libinput", " ".join(details))
                if mode in m.MODES:
                    self.assertIn("sampled error", summary)
                    self.assertIn("firmware", " ".join(details))
                if result[0].startswith("custom "):
                    state = m.native_point_draft(draft, result)
                    self.assertEqual(m.native_point_result(state), result)
                    self.assertEqual(m.native_point_saved(state, draft), draft)

    def test_conversion_accuracy_warning_policy(self):
        # Exact constant gain, including firmware Y/X and rotation assumptions.
        draft = {"mode": "no-accel", "values": dict(self.common)}
        exact_result = m.editor_result(draft)
        accuracy = m.conversion_accuracy(draft, exact_result)
        self.assertTrue(accuracy["exact"])
        self.assertIsNone(accuracy["warning"])
        self.assertIn("1:1 scalar model", m.accuracy_summary(accuracy))
        self.assertNotIn("WARNING", " ".join(m.editor_comparison(draft, exact_result)[2]))
        for mode, values in (
            ("linear", dict(ACCEL=0, OFFSET=15, OUTPUT_CAP=1.34)),
            ("linear", dict(ACCEL=1000, OFFSET=15, OUTPUT_CAP=1)),
            ("natural", dict(DECAY_RATE=.5, OFFSET=5, LIMIT=1)),
        ):
            constant = {"mode": mode, "values": dict(self.common, **values)}
            self.assertTrue(m.conversion_accuracy(constant, m.editor_result(constant))["exact"])
        near_result = ("custom 1 0 0.25125 0.5025", 0.)
        near = m.conversion_accuracy(draft, near_result)
        self.assertFalse(near["exact"])
        self.assertAlmostEqual(near["directional"], .005)
        self.assertIsNone(near["warning"])
        self.assertIn("Near 1:1", m.accuracy_summary(near))
        # A point error beyond the two original constant-model probes
        # must not masquerade as an exact match.
        changed = ("custom 1 0 0.25 0.53 0.75 1", 0.)
        inaccurate = m.conversion_accuracy(draft, changed)
        self.assertFalse(inaccurate["exact"])
        self.assertGreater(inaccurate["scalar"], .05)
        self.assertTrue(inaccurate["warning"].startswith("WARNING:"))
        # The sharp reference curve has a substantial error even after fitting.
        linear = {"mode": "linear", "values": dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)}
        result = m.editor_result(linear)
        accuracy = m.conversion_accuracy(linear, result)
        self.assertGreater(accuracy["scalar"], .10)
        self.assertGreater(accuracy["directional"], accuracy["scalar"])
        _, summary, details = m.editor_comparison(linear, result)
        self.assertIn("Approximate match", summary)
        self.assertNotIn("WARNING", " ".join(details))
        self.assertIn("Sampled directional gain error: 34.000%", details)
        # Native-only modes cannot claim a Maccel match.
        for mode in ("flat", "adaptive"):
            direct = m.editor_defaults(mode)
            self.assertIsNone(m.conversion_accuracy(direct, m.editor_result(direct)))
        saved = {"mode": "saved", "source": changed[0], "speed": 0.,
                 "values": {"INPUT_DPI": 1600., "GAIN_SCALE": 1., "VELOCITY_SCALE": 1.}}
        self.assertIsNone(m.conversion_accuracy(saved, changed))
        saved["reference"] = draft
        self.assertEqual(m.conversion_accuracy(saved, changed), inaccurate)
        saved["reference"] = {"mode": "linear", "values": {}}
        self.assertIsNone(m.conversion_accuracy(saved, changed))

    def test_native_point_validation_and_reference(self):
        draft = m.editor_defaults("no-accel")
        state = m.native_point_draft(draft, m.editor_result(draft))
        state["step"] = 2.
        saved = m.native_point_saved(state, draft)
        self.assertEqual(saved["mode"], "saved")
        self.assertEqual(saved["reference"], draft)
        self.assertEqual(m.editor_result(saved), ("custom 2 0 1", 0.))
        self.assertEqual(m.editor_result(draft), ("custom 1 0 1", 0.))
        for invalid in (
            dict(state, step=0), dict(state, step=float("nan")),
            dict(state, points=[1., 2.]), dict(state, points=[0., 2., 1.]),
            dict(state, points=[0.] * 65), dict(state, points=[0.]),
            dict(state, speed=2),
        ):
            with self.assertRaises(ValueError):
                m.native_point_result(invalid)

    def test_legacy_reference_metadata_preserved(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            path = root / m.RELATIVE["umbriel"]
            path.parent.mkdir(parents=True)
            (root / m.ENTRY["umbriel"]).write_text((ROOT / "compositors/umbriel/native-config.toml").read_text())
            draft = {"mode": "linear", "values": dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)}
            legacy = m.editor_result(draft, legacy=True)
            original = m.render("umbriel", (ROOT / "compositors/umbriel/config.toml").read_text(), *legacy)
            path.write_text(original)
            with patch.dict(m.os.environ, XDG_STATE_HOME=str(root / "state")), \
                 patch.object(m, "module_loaded", return_value=False), \
                 patch.object(m, "current", return_value="umbriel"), \
                 patch.object(m, "live_matches", return_value=True), \
                 patch.object(m, "reload_and_verify"), patch.object(m, "validate"):
                m.state_dir().mkdir(mode=0o700, parents=True)
                native = m.profile_spec("umbriel", *legacy)
                m.record_path("umbriel").write_text(json.dumps({
                    "version": 1, "config": str(path), "native": native, "applied": native, "editor": draft,
                }))
                self.assertEqual(m.draft_from_saved(root, "umbriel"), draft)
                self.assertNotEqual(m.editor_result(draft), legacy)
                m.login(root)
                self.assertEqual(path.read_text(), original)
                self.assertEqual(m.read_record(root, "umbriel")[1]["editor"], draft)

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
        with patch.object(m, "read_parameter", side_effect=read), patch.object(m, "command", return_value="maccel-cli 0.5.6"), patch("builtins.input", return_value="-1") as prompt:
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
        self.assertIn("slow 400", summary)
        self.assertNotIn("peak", summary)
        self.assertIn("fast 536", summary)
        _, peaked = m.editor_graph("custom 1 0 0.25 1 1.25", 1600, 50, 8)
        self.assertIn("peak 800", peaked)
        self.assertIn("fast 400", peaked)
        self.assertTrue(any("*" in row for row in rows))
        self.assertAlmostEqual(m.gain_at(1., [0., .25, 1.], 1.5), .625/1.5)
        self.assertAlmostEqual(m.gain_at(1., [0., .25, 1.], 3.), 1.75/3)
        jump = m.editor_defaults("jump", draft)
        self.assertEqual(jump["values"]["JUMP_SPEED"], 20.)
        self.assertEqual(m.FIELD_INFO["JUMP_SPEED"][0], "Offset (counts/ms)")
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
            with patch.object(curses, "getmouse", return_value=(0, 45, 20, 0, curses.BUTTON1_CLICKED)):
                result = m.editor_screen(Screen([curses.KEY_MOUSE, "s"]), draft, False)
            self.assertEqual(m.editor_result(result), ("flat", .1))
            self.assertEqual(m.editor_screen(Screen([curses.KEY_RIGHT, "\x1b"]), m.editor_defaults("flat"), False), ("revert", None))
            for key in ("q", "b"):
                self.assertIsNone(m.editor_screen(Screen([key]), m.editor_defaults("flat"), False))
            with patch.object(curses, "getmouse", return_value=(0, 37, 26, 0, curses.BUTTON1_CLICKED)):
                self.assertIsNone(m.editor_screen(Screen([curses.KEY_MOUSE]), m.editor_defaults("flat"), False))
            result = m.editor_screen(Screen([curses.KEY_RIGHT, "s"]), m.editor_defaults("flat"), False)
            self.assertEqual(m.editor_result(result), ("adaptive", 0.))
            self.assertEqual(m.editor_screen(Screen(["S"]), draft, False), ("targets", draft))
            with patch.object(curses, "getmouse", return_value=(0, 11, 26, 0, curses.BUTTON1_CLICKED)):
                self.assertEqual(m.editor_screen(Screen([curses.KEY_MOUSE]), draft, False), ("targets", draft))
            with patch.object(curses, "getmouse", side_effect=[
                (0, 2, 4, 0, curses.BUTTON1_CLICKED),
                (0, 2, 6, 0, curses.BUTTON1_CLICKED),
            ]):
                self.assertEqual(m.pick_rows(Screen([curses.KEY_MOUSE, curses.KEY_MOUSE]),
                                             "Targets", ["hyprland", "umbriel"], 0, True), [0, 1])
            self.assertIsNone(m.pick_rows(Screen(["\x1b"]), "Targets", ["hyprland"], 0, True))

            # Toggle into actual native values, change the step, toggle back
            # and re-enter. The original reference remains untouched.
            draft = m.editor_defaults("no-accel")
            result = m.editor_screen(Screen(["t", curses.KEY_RIGHT, "t", "t", "s"]), draft)
            self.assertEqual(m.editor_result(result), ("custom 1.01 0 1", 0.))
            action, advanced = m.editor_screen(Screen(["t", "S"]), draft)
            self.assertEqual(action, "targets")
            self.assertEqual(m.editor_result(advanced), m.editor_result(draft))
            self.assertEqual(result["reference"], draft)
            # Reopening starts on the stored native draft, not regenerated.
            reopened = m.editor_screen(Screen(["s"]), result)
            self.assertEqual(m.editor_result(reopened), m.editor_result(result))
            regenerated = m.editor_screen(Screen(["r", "s"]), result)
            self.assertEqual(m.editor_result(regenerated), m.editor_result(draft))
            self.assertEqual(m.editor_screen(Screen(["t", "\x1b"]), draft), ("revert", None))
            for key in ("q", "b"):
                self.assertIsNone(m.editor_screen(Screen(["t", key]), draft))
            with patch.object(curses, "getmouse", return_value=(0, 48, 25, 0, curses.BUTTON1_CLICKED)):
                self.assertIsNone(m.editor_screen(Screen(["t", curses.KEY_MOUSE]), draft))
            changed_point = m.editor_screen(
                Screen(["t", curses.KEY_DOWN, curses.KEY_DOWN, curses.KEY_RIGHT, "s"]), draft)
            self.assertEqual(m.editor_result(changed_point), ("custom 1 0 1.01", 0.))
            # Both toggle controls are clickable.
            with patch.object(curses, "getmouse", side_effect=[
                (0, 5, 27, 0, curses.BUTTON1_CLICKED),
                (0, 12, 25, 0, curses.BUTTON1_CLICKED),
            ]):
                same = m.editor_screen(Screen([curses.KEY_MOUSE, curses.KEY_MOUSE, "s"]), draft)
            self.assertEqual(same, draft)


    def test_editor_read_only_firmware_and_adaptive_layout(self):
        import curses
        class Screen:
            def __init__(self, height, width, keys):
                self.height, self.width = height, width
                self.keys = iter(keys)
                self.frames = []
            def getmaxyx(self):
                return self.height, self.width
            def erase(self):
                self.rows = [[" "] * self.width for _ in range(self.height)]
            def addnstr(self, y, x, text, n, *attrs):
                self.assert_position(y, x)
                for i, ch in enumerate(text[:n]):
                    self.rows[y][x+i] = ch
            def assert_position(self, y, x):
                assert 0 <= y < self.height and 0 <= x < self.width
            def refresh(self):
                self.frames.append(["".join(row).rstrip() for row in self.rows])
            def get_wch(self):
                return next(self.keys)
        def linear():
            return {"mode": "linear", "values": dict(self.common, ACCEL=1000, OFFSET=15, OUTPUT_CAP=1.34)}
        with patch.object(curses, "mousemask"), patch.object(curses, "mouseinterval"), \
             patch.object(curses, "curs_set"), patch.object(m, "module_loaded", return_value=False):
            for height, width in ((24, 60), (28, 90), (36, 147)):
                with self.subTest(height=height, width=width):
                    draft = linear()
                    original = dict(draft["values"])
                    self.assertEqual(m.editor_fields(draft),
                                     ("INPUT_DPI", "SENS_MULT", "ACCEL", "OFFSET", "OUTPUT_CAP"))
                    screen = Screen(height, width, [curses.KEY_MOUSE, "s"])
                    # Click where a plus button would have been on the
                    # read-only firmware value row. It must do nothing.
                    with patch.object(curses, "getmouse", return_value=(
                            0, (26+12+2 if width >= 80 else 20+11+2)+5, height-8, 0, curses.BUTTON1_CLICKED)):
                        result = m.editor_screen(screen, draft)
                    self.assertEqual(result["values"], original)
                    frame = screen.frames[0]
                    firmware_row = height-9
                    self.assertEqual(frame[firmware_row], "Optional mouse correction (from Maccel)")
                    self.assertEqual(frame[firmware_row+1], "Separate X/Y DPI: 1600 / 1890 (not supported by libinput)")
                    self.assertEqual(frame[firmware_row+2], "Sensor rotation: -1 deg (not supported by libinput)")
                    self.assertEqual(frame[firmware_row-1], "")
                    self.assertEqual(frame[firmware_row+3], "")
                    self.assertEqual(frame[height-5], "")
                    self.assertEqual(frame[height-4], "")
                    self.assertIn("[Esc] Revert [q/b] Back", frame[height-2])
                    self.assertTrue(any("Maccel setting" in row and "Maccel input" in row
                                        and "Libinput equiv" in row for row in frame))
                    self.assertFalse(any("WARNING:" in row or "sampled error" in row
                                         or "Approximate match" in row for row in frame))
                    self.assertFalse(any("Largest tested difference" in row or "Right: calculated" in row
                                         or "If original hardware" in row or "Set in mouse software" in row
                                         for row in frame))
                    self.assertIn("Estimated X DPI: slow 400 | fast 536", frame)
                    self.assertFalse(any("Native step" in row or "raw model" in row or "tail gain" in row
                                         for row in frame))
                    self.assertEqual(sum("[-] [+]" in row for row in frame), 5)
                    if height == 36:
                        self.assertTrue(any("*" in row for row in frame))
            # Neutral users do not see an unnecessary hardware recommendation.
            draft = m.editor_defaults("no-accel")
            screen = Screen(24, 60, ["s"])
            self.assertEqual(m.editor_screen(screen, draft), draft)
            frame = "\n".join(screen.frames[0])
            self.assertNotIn("Optional mouse correction", frame)
            self.assertNotIn("1890", frame)
            self.assertNotIn("WARNING:", frame)
            self.assertNotIn("exact mathematical curve", frame)
            self.assertIn("Estimated X DPI: slow 1000 | fast 1000", frame)
            # The displayed values come from the reference, not fixed examples.
            other = {"mode": "no-accel", "values": dict(self.common, INPUT_DPI=800,
                     YX_RATIO=1.25, ANGLE_ROTATION=2)}
            screen = Screen(28, 90, ["s"])
            self.assertEqual(m.editor_screen(screen, other), other)
            self.assertIn("Separate X/Y DPI: 800 / 1000 (not supported by libinput)", screen.frames[0])
            self.assertIn("Sensor rotation: 2 deg (not supported by libinput)", screen.frames[0])
            self.assertNotIn("1890", "\n".join(screen.frames[0]))
            for ratio, rotation, expected in (
                (1.25, 0, "Separate X/Y DPI: 800 / 1000 (not supported by libinput)"),
                (1., 2, "Sensor rotation: 2 deg (not supported by libinput)"),
            ):
                other["values"].update(YX_RATIO=ratio, ANGLE_ROTATION=rotation)
                self.assertEqual(m.firmware_reference_lines(other),
                                 ["Optional mouse correction (from Maccel)", expected])
                screen = Screen(24, 60, ["s"])
                self.assertEqual(m.editor_screen(screen, other), other)
                self.assertIn(expected, screen.frames[0])
            # The numerical comparison is still available in Details.
            _, _, details = m.editor_comparison(linear(), m.editor_result(linear()))
            self.assertTrue(any("Sampled directional gain error: 34.000%" in line for line in details))
            self.assertNotIn("WARNING:", "\n".join(details))
            self.assertTrue(any("Approximate match" in line for line in details))
            # Keyboard navigation skips firmware fields entirely.
            draft = linear()
            screen = Screen(28, 90, [curses.KEY_DOWN, curses.KEY_DOWN,
                                     curses.KEY_DOWN, curses.KEY_RIGHT, "s"])
            result = m.editor_screen(screen, draft)
            self.assertAlmostEqual(result["values"]["ACCEL"], 1000.05)
            self.assertEqual(result["values"]["YX_RATIO"], self.common["YX_RATIO"])
            self.assertEqual(result["values"]["ANGLE_ROTATION"], self.common["ANGLE_ROTATION"])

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



    def test_mouse_shortcut_loaded_missing_and_failed(self):
        body = launcher.split("\nmouse_shortcut() {", 1)[1].split("\nmouse_management_menu() {", 1)[0]
        script = """
set -euo pipefail
log() { printf '%s\\n' "$*"; }
mouse_maccel_loaded() { [[ $MODE != absent ]]; }
mouse_maccel_available() { mouse_maccel_loaded && [[ $MODE != missing-command ]]; }
maccel() { printf 'maccel %s\\n' "$*"; [[ $MODE == working ]]; }
mouse_management_menu() { printf 'manager:%s\\n' "$*"; }
mouse_shortcut() {""" + body + "\nmouse_shortcut\n"
        user = {"user": "nobody"} if os.geteuid() == 0 else {}
        for mode, expected in (
            ("working", ["maccel tui"]),
            ("absent", ["manager: native"]),
            ("missing-command", ["manager:Maccel command unavailable; native profiles can be edited for later use. native"]),
            ("failed", ["maccel tui", "manager:Maccel could not open; use the mouse manager. native"]),
        ):
            with self.subTest(mode=mode):
                result = subprocess.run(["/bin/bash", "-c", script], env=dict(os.environ, MODE=mode),
                                        capture_output=True, text=True, timeout=10, **user)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), expected)

    def test_installed_desktop_toggle_is_local(self):
        import runpy
        desktop = (ROOT / "local/share/applications/maccel.desktop").read_text()
        self.assertIn("Exec=awtarchy mouse toggle\n", desktop)
        command = ("foot", "--app-id", "maccel", "awtarchy", "mouse", "shortcut")
        for name in ("sway", "umbriel"):
            utilities = runpy.run_path(str(ROOT / "compositors" / name / "toggle-utility.py"))["UTILITIES"]
            self.assertEqual(utilities["maccel"][:2], (("maccel",), command))
        self.assertIn('foot --app-id maccel awtarchy mouse shortcut',
                      (ROOT / "config/hypr/hyprland.lua").read_text())
        handler = (ROOT / "config/hypr/scripts/launch_handler.sh").read_text()
        preflight = handler.split("# -------- match hints --------", 1)[0]
        for app, command_line, expected_line in (
            ("maccel", "foot --app-id maccel maccel", "foot --app-id maccel awtarchy mouse shortcut"),
            ("maccel", "foot --app-id maccel custom-mouse", "foot --app-id maccel custom-mouse"),
            ("other", "foot --app-id maccel maccel", "foot --app-id maccel maccel"),
        ):
            result = subprocess.run(["/bin/bash", "-c", preflight + '\n'+ 'printf "%s\\n" "$LAUNCH_STR"',
                                     "test", app, command_line], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), expected_line)
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            root.chmod(0o755)
            executable = root / "awtarchy"
            executable.write_text(launcher)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            for name in ("bash", "python3"):
                path = bin_dir / name
                path.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
                path.chmod(0o755)
            for name in ("curl", "wget", "git", "gh"):
                path = bin_dir / name
                path.write_text('#!/bin/sh\nprintf "unexpected network or repository access\\n" >&2\nexit 99\n')
                path.chmod(0o755)
            config = root / "config"
            user = {"user": "nobody"} if os.geteuid() == 0 else {}
            expected = {
                "Hyprland": [str(config / "hypr/scripts/launch_handler.sh"), "maccel",
                             "foot --app-id maccel awtarchy mouse shortcut"],
                "sway": [str(config / "sway/awtarchy/scripts/toggle-utility.py"), "maccel"],
                "umbriel": [str(config / "umbriel/awtarchy/scripts/toggle-utility.py"), "maccel"],
            }
            for name, argv in expected.items():
                with self.subTest(name=name):
                    env = dict(os.environ, HOME=tmp, USER="nobody", XDG_CONFIG_HOME=str(config),
                               XDG_CURRENT_DESKTOP=name, PATH=str(bin_dir)+":/usr/bin:/bin")
                    result = subprocess.run(["/bin/bash", str(executable), "mouse", "toggle"],
                                            env=env, capture_output=True, text=True, timeout=10, **user)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines(), argv)
                    self.assertEqual(result.stderr, "")

    def test_native_editor_opens_current_and_retains_cancelled_target_draft(self):
        root = pathlib.Path("/fixture")
        draft = m.editor_defaults("flat")
        updated = m.editor_defaults("adaptive")
        with patch.object(m, "target", return_value=root), \
             patch.object(m, "current", return_value="umbriel"), \
             patch.object(m, "draft_from_saved", return_value=draft) as load, \
             patch.object(m, "choose_rows") as choose, \
             patch.object(m, "edit_native", side_effect=[("targets", updated), updated, None]) as edit, \
             patch.object(m, "save_editor", side_effect=[False, True]) as save:
            m.native_editor(root)
            load.assert_called_once_with(root, "umbriel")
            choose.assert_not_called()
            self.assertEqual(edit.call_args_list[0].args[0], draft)
            self.assertEqual(edit.call_args_list[1].args[0], updated)
            self.assertEqual(edit.call_args_list[2].args[0], updated)
            self.assertEqual(edit.call_args_list[2].kwargs["notice"], "Profile saved.")
            self.assertEqual(save.call_count, 2)

    def test_editor_session_repeated_saves_revert_and_back(self):
        from copy import deepcopy
        root = pathlib.Path("/fixture")
        original = m.editor_defaults("flat")
        saved = deepcopy(original)
        saved["values"]["SPEED"] = .2
        frames = []
        def editor(draft, **kwargs):
            frames.append((deepcopy(draft), kwargs["notice"]))
            if len(frames) == 1:
                draft["values"]["SPEED"] = .2
                return draft
            if len(frames) == 2:
                draft["values"]["SPEED"] = .7
                return ("revert", None)
            if len(frames) == 3:
                return ("targets", draft)
            return None
        with patch.object(m, "edit_native", side_effect=editor), \
             patch.object(m, "save_editor", return_value=True) as save:
            m.editor_session(root, original, preferred="hyprland", custom=False)
        self.assertEqual(save.call_count, 2)
        self.assertEqual(frames[1], (saved, "Profile saved."))
        self.assertEqual(frames[2], (saved, "Unsaved changes discarded."))
        self.assertEqual(frames[3], (saved, "Profile saved."))

    def test_quick_save_never_falls_back_to_another_compositor(self):
        root = pathlib.Path("/fixture")
        draft = m.editor_defaults("flat")
        with patch.object(m, "current", return_value="hyprland"), \
             patch.object(m, "target", side_effect=ValueError("invalid target")), \
             patch.object(m, "select_targets") as choose, patch.object(m, "apply") as apply:
            with self.assertRaisesRegex(ValueError, "invalid target"):
                m.save_editor(root, draft)
            choose.assert_not_called()
            apply.assert_not_called()
        with patch.object(m, "current", return_value="hyprland"), \
             patch.object(m, "interactive_terminal", return_value=True), \
             patch.object(m, "select_targets", return_value=["umbriel"]) as choose, \
             patch.object(m, "apply") as apply:
            m.save_editor(root, ("targets", draft))
            choose.assert_called_once_with(root, "flat", preferred="hyprland")
            apply.assert_called_once_with(root, ["umbriel"], "flat", 0., editor=draft, editor_confirmed=True)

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

    def test_editor_one_key_save_current_and_cancel(self):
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
                        m.save_editor(root, ("targets", draft))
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
                with patch("builtins.input", side_effect=AssertionError("unexpected prompt")) as prompt:
                    m.save_editor(root, draft)
                prompt.assert_not_called()
                self.assertEqual(m.read_setting("umbriel", path.read_text()),
                                 m.profile_spec("umbriel", profile, speed))
                self.assertEqual(m.read_record(root, "umbriel")[1]["native"],
                                 m.profile_spec("umbriel", profile, speed))
                reload.assert_called_once_with("umbriel", *m.profile_spec("umbriel", profile, speed))


if __name__ == "__main__":
    unittest.main()
