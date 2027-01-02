#!/usr/bin/env python3
"""Isolated tests for the data-only theme library; no network or real HOME."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
import urllib.error
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("theme_engine", ROOT / "config/awtarchy/scripts/theme_engine.py")
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)

COLORS = dict(background="#201430", foreground="#e1d6f8", accent="#ab92fc",
              red="#bf2d2d", green="#87ff5f", yellow="#e6bb85", blue="#ab92fc",
              magenta="#ce67f0", cyan="#a4d2ec", muted="#a1a0ad")
REPO = "https://github.com/Example/omarchy-example-theme"
SHA = "a" * 40


def entry():
    return dict(source=REPO, name="Example", commit=SHA, colors=COLORS)


class ThemeEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        env = {key: str(self.home / leaf) for key, leaf in (
            ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"),
            ("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"))}
        env.update(HOME=str(self.home), NVIM_APPNAME="nvim", VIMINIT="", EXINIT="")
        self.env = patch.dict(os.environ, env)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.library = engine.Library()

    def test_local_details_survive_update_and_keep_identity(self):
        item = self.library.install(entry())
        ident = item["id"]
        self.library.set_local_details(ident, name="Local name")
        updated = dict(entry(), commit="b" * 40, name="New upstream name")
        self.library.install(updated, update=True)
        row = self.library.installed_catalog([])[0]
        self.assertEqual(row["name"], ident)
        self.assertEqual(row["display_name"], "Local name")
        self.assertEqual(self.library.item(ident)["name"], "New upstream name")
        self.library.set_local_details(ident, name="")
        self.assertEqual(self.library.installed_catalog([])[0]["display_name"], "New upstream name")
        with self.assertRaises(ValueError):
            self.library.set_local_details("not-installed", name="No")

    def test_canonical_and_legacy_roles(self):
        rendered = engine.render(COLORS)
        self.assertEqual(rendered["borders"]["active"], "ab92fcff")
        self.assertEqual(set(rendered["palette"]), set(engine.PALETTE_KEYS))
        self.assertEqual(len(rendered["foot"]), 18)
        legacy = dict(background="#101010", foreground="#eeeeee",
                      **{f"color{i}": f"#{i:02x}1122" for i in range(16)})
        self.assertEqual(engine.render(legacy)["foot"]["bright7"], "0f1122")
        self.assertEqual(engine.render(legacy)["borders"]["active"], "041122ff")
        with self.assertRaises(ValueError):
            engine.render(dict(COLORS, accent='"; touch bad; #'))
        with self.assertRaises(ValueError):
            engine.render({"background": "#111111"})

    def test_native_terminal_preview_lease(self):
        import subprocess
        import sys
        palette = engine.render(COLORS)["foot"]
        updated = dict(palette, background="123456")
        self.assertEqual(engine.terminal_preview_palette(palette), palette)
        for invalid in ({}, dict(palette, background="bad"), dict(palette, extra="ffffff")):
            with self.assertRaises(ValueError):
                engine.terminal_preview_palette(invalid)
        # Use the real controller, with a fake Foot process speaking its
        # private socket protocol. No native desktop or user PTY is touched.
        fake = self.home / "bin"
        fake.mkdir()
        log = self.home / "preview.log"
        executable = fake / "foot"
        executable.write_text(
            "#!" + sys.executable + "\n"
            "import json, os, socket, sys\n"
            "from pathlib import Path\n"
            "assert '--app-id=awtarchy-theme-preview' in sys.argv\n"
            "config = Path(next(x.split('=', 1)[1] for x in sys.argv if x.startswith('--config=')))\n"
            "assert '[colors-dark]' in config.read_text()\n"
            "with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:\n"
            "    s.connect(sys.argv[-1])\n"
            "    with s.makefile('rb') as stream, open(os.environ['PREVIEW_LOG'], 'w') as out:\n"
            "        out.write(str(config.parent) + '\\n')\n"
            "        for line in stream:\n"
            "            out.write(line.decode())\n")
        executable.chmod(0o700)
        env = dict(os.environ, WAYLAND_DISPLAY="wayland-test",
                   PATH=str(fake) + os.pathsep + os.environ.get("PATH", ""),
                   PREVIEW_LOG=str(log))
        for populated in (False, True):
            with self.subTest(populated=populated):
                if populated:
                    self.library.install(entry())
                    before = self.library.path.read_bytes()
                else:
                    self.assertFalse(self.library.path.exists())
                result = subprocess.run(
                    [sys.executable, str(ROOT / "config/awtarchy/scripts/theme_engine.py"),
                     "preview-terminal", json.dumps(palette)],
                    input=json.dumps(updated) + "\n", env=env, capture_output=True,
                    text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = log.read_text().splitlines()
                self.assertEqual([json.loads(line) for line in lines[1:]], [palette, updated])
                self.assertFalse(Path(lines[0]).exists())
                if populated:
                    self.assertEqual(self.library.path.read_bytes(), before)
                else:
                    self.assertFalse(self.library.path.exists())
                self.assertFalse((self.home / "config/foot/foot.ini").exists())

    def test_preview_cancellation_before_window_connects(self):
        import subprocess
        import sys
        import time
        fake = self.home / "bin"
        fake.mkdir()
        log = self.home / "preview-started"
        executable = fake / "foot"
        executable.write_text(
            "#!" + sys.executable + "\n"
            "import os, sys, time\n"
            "from pathlib import Path\n"
            "config = Path(next(x.split('=', 1)[1] for x in sys.argv if x.startswith('--config=')))\n"
            "Path(os.environ['PREVIEW_LOG']).write_text(str(config.parent))\n"
            "time.sleep(30)\n")
        executable.chmod(0o700)
        env = dict(os.environ, WAYLAND_DISPLAY="wayland-test",
                   PATH=str(fake) + os.pathsep + os.environ.get("PATH", ""),
                   PREVIEW_LOG=str(log))
        palette = engine.render(COLORS)["foot"]
        process = subprocess.Popen(
            [sys.executable, str(ROOT / "config/awtarchy/scripts/theme_engine.py"),
             "preview-terminal", json.dumps(palette)], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, env=env)
        try:
            deadline = time.monotonic() + 5
            while not log.exists() and time.monotonic() < deadline:
                time.sleep(.025)
            self.assertTrue(log.exists(), "Fake Foot did not start")
            process.stdin.close()
            process.stdin = None
            _, error = process.communicate(timeout=5)
            self.assertEqual(process.returncode, 0, error)
            self.assertFalse(Path(log.read_text()).exists())
        finally:
            if process.poll() is None:
                process.terminate()
                process.communicate(timeout=5)

    def test_preview_uses_font_and_application_palette_without_writes(self):
        config = self.home / "config"
        foot = config / "foot/foot.ini"
        foot.parent.mkdir(parents=True)
        foot.write_bytes((ROOT / "config/foot/foot.ini").read_bytes())
        engine.set_terminal_font("Noto Sans Mono", 16)
        original = foot.read_bytes()
        ident = self.library.install(entry())["id"]
        library_before = self.library.path.read_bytes()
        templates = config / "awtarchy/theme-templates"
        templates.mkdir(parents=True)
        (templates / "btop.json").write_text('{"main_bg":"accent"}')
        preview = engine.preview_bundle(self.library, ident, {"accent": "#123456"})
        self.assertEqual(preview["applications"]["btop"]["main_bg"], "#123456")
        self.assertEqual(preview["applications"]["speedcrunch"]["primary"], "#123456")
        text = engine.terminal_preview_config(preview["foot"])
        self.assertIn("font=Noto Sans Mono:size=16,", text)
        self.assertIn("[colors-dark]", text)
        self.assertNotIn("initial-window-mode=", text)
        self.assertEqual(foot.read_bytes(), original)
        self.assertEqual(self.library.path.read_bytes(), library_before)
        self.assertFalse((config / "btop").exists())
        (templates / "btop.json").write_text('{"main_bg":"invalid"}')
        preview = engine.preview_bundle(self.library, ident, {})
        self.assertIn("error", preview["applications"]["btop"])
        self.assertIn("primary", preview["applications"]["speedcrunch"])
        self.library.set_app("btop", False)
        self.assertNotIn("btop", engine.preview_bundle(self.library, ident, {})["applications"])

    def test_native_border_preview_identity(self):
        import subprocess
        from unittest.mock import Mock
        borders = {"active": "abcdef80", "inactive": "123456ff"}
        pid = 1234
        client = {"pid": pid, "class": "awtarchy-theme-preview", "address": "0x123abc"}
        other = {"pid": 5678, "class": "awtarchy-theme-preview", "address": "0x987"}
        command = engine.hypr_preview_border_command([other, client], pid, borders)
        self.assertIn('window="pid:1234"', command)
        self.assertNotIn("5678", command)
        self.assertIn('prop="active_border_color", value="rgba(abcdef80)"', command)
        self.assertIn('prop="inactive_border_color", value="rgba(123456ff)"', command)
        self.assertIsNone(engine.hypr_preview_border_command([other], pid, borders))
        for rows in ([client, client], [dict(client, **{"class": "foot"})],
                     [dict(client, address="bad")]):
            with self.assertRaises(ValueError):
                engine.hypr_preview_border_command(rows, pid, borders)
        with self.assertRaises(ValueError):
            engine.hypr_preview_border_command([client], pid, dict(borders, active="bad"))
        process = Mock(pid=pid)
        process.poll.return_value = None
        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway",
                                     "HYPRLAND_INSTANCE_SIGNATURE": "test"}), \
                patch.object(engine.subprocess, "run") as run:
            engine.apply_preview_borders(process, borders)
            run.assert_not_called()
        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Hyprland",
                                     "HYPRLAND_INSTANCE_SIGNATURE": "test"}), \
                patch.object(engine.subprocess, "run", side_effect=[
                    subprocess.CompletedProcess([], 0, json.dumps([client]).encode(), b""),
                    subprocess.CompletedProcess([], 0, b"ok", b"")]) as run:
            engine.apply_preview_borders(process, borders)
            self.assertEqual(run.call_args_list[0].args[0], ["hyprctl", "-j", "clients"])
            self.assertEqual(run.call_args_list[1].args[0], ["hyprctl", "eval", command])
        payload = {"foot": engine.render(COLORS)["foot"], "borders": borders}
        self.assertEqual(engine.terminal_preview_payload(payload), payload)
        with self.assertRaises(ValueError):
            engine.terminal_preview_payload(dict(payload, borders={"active": "bad"}))

    def test_repository_url_is_data_only(self):
        self.assertEqual(engine.repository_url(REPO + ".git/"), REPO)
        self.assertEqual(engine.community_id(REPO), engine.community_id(REPO.lower()))
        for bad in ("file:///tmp/repo", "http://github.com/a/b", "https://github.com/a/..",
                    "https://github.com/a/b?x=y", "https://github.com/a/b/tree/main",
                    "https://github.com@evil.test/a/b", "https://github.com/a/b;touch"):
            with self.subTest(url=bad), self.assertRaises(ValueError):
                engine.repository_url(bad)

    def test_library_lifecycle_and_order(self):
        stock = self.home / "config/hypr/themes"
        stock.mkdir(parents=True)
        (stock / "carbon_night").write_text("unchanged")
        original = self.library.install(entry())
        ident = original["id"]
        with self.assertRaises(ValueError):
            self.library.install(entry())
        with self.assertRaises(ValueError):
            self.library.edit(ident, {"accent": "#010203"})
        personal = self.library.duplicate(ident, "My theme")
        self.library.edit(personal["id"], {"accent": "#010203"})
        self.library.install(dict(entry(), colors=dict(COLORS, accent="#123456")), update=True)
        data = self.library.load()
        self.assertEqual(data["themes"][personal["id"]]["colors"]["accent"], "#010203")
        self.assertEqual(data["themes"][ident]["colors"]["accent"], "#123456")
        order = [personal["id"], "carbon_night", ident]
        self.library.reorder(order)
        self.assertEqual(self.library.load()["order"], order)
        with self.assertRaises(ValueError):
            self.library.reorder([ident, ident, personal["id"]])
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        active = state / "active-theme-umbriel"
        active.write_text(ident + "\n")
        with self.assertRaises(ValueError):
            self.library.remove(ident)
        active.unlink()
        self.library.remove(ident)
        self.assertEqual(self.library.load()["order"], order[:-1])
        with self.assertRaises(ValueError):
            self.library.remove("carbon_night")
        self.assertEqual((stock / "carbon_night").read_text(), "unchanged")

    def test_overrides_and_update_eligibility(self):
        ident = self.library.install(entry())["id"]
        latest = dict(entry(), commit="b" * 40, colors=dict(COLORS, accent="#123456"))
        self.assertEqual(self.library.update_plan([latest])[0]["policy"], "automatic")
        self.library.override(ident, {"accent": "#010203"})
        stored = self.library.load()["themes"][ident]
        self.assertEqual(stored["colors"]["accent"], COLORS["accent"])
        self.assertEqual(engine.effective_colors(stored)["accent"], "#010203")
        self.assertEqual(self.library.update_plan([latest])[0]["policy"], "manual")
        duplicate = self.library.duplicate(ident, "Copy with overrides")
        self.assertEqual(duplicate["colors"]["accent"], "#010203")
        with self.assertRaises(ValueError):
            self.library.override(ident, {"accent": "not-a-color"})
        self.library.install(latest, update=True)
        stored = self.library.load()["themes"][ident]
        self.assertEqual(stored["colors"]["accent"], "#123456")
        self.assertEqual(engine.effective_colors(stored)["accent"], "#010203")
        self.assertEqual(self.library.update_plan([latest]), [])
        self.library.reset_overrides(ident)
        stored = self.library.load()["themes"][ident]
        self.assertNotIn("overrides", stored)
        self.assertEqual(engine.effective_colors(stored)["accent"], "#123456")
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        (state / "active-theme-umbriel").write_text(ident + "\n")
        newer = dict(latest, commit="c" * 40)
        before = self.library.path.read_bytes()
        self.assertEqual(self.library.update_plan([newer])[0]["policy"], "active-transaction")
        self.assertEqual(self.library.path.read_bytes(), before)
        self.library.override(ident, {"accent": "#123456"})
        self.assertNotIn("overrides", self.library.load()["themes"][ident])

    def test_automatic_update_and_active_transaction(self):
        ident = self.library.install(entry())["id"]
        latest = dict(entry(), id=ident, commit="b" * 40, colors=dict(COLORS, accent="#123456"))
        config = self.home / "config"
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        backend = config / "backend.sh"
        config.mkdir(exist_ok=True)
        backend.write_text("#!/bin/bash\n")
        active = state / "active-theme-umbriel"
        active.write_text(ident + "\n")
        target = config / "appearance.json"
        target.write_text("old palette")
        paths = ("umbriel", config, state, backend, active, [target, active])
        with patch.object(engine, "session_paths", return_value=paths):
            with self.assertRaises(ValueError):
                self.library.install(latest, update=True)
            self.library.override(ident, {"accent": "#010203"})
            with self.assertRaisesRegex(ValueError, "manual update"):
                engine.apply_session(ident, self.library, update_entry=latest, automatic=True)
            self.library.reset_overrides(ident)
            before = self.library.path.read_bytes()

            def failed_backend(command):
                target.write_text("partial palette")
                raise ValueError("injected failure")

            with patch.object(engine, "run_local", side_effect=failed_backend):
                with self.assertRaisesRegex(ValueError, "previous configuration restored"):
                    engine.apply_session(ident, self.library, update_entry=latest, automatic=True)
            self.assertEqual(self.library.path.read_bytes(), before)
            self.assertEqual(target.read_text(), "old palette")
            self.assertEqual(active.read_text(), ident + "\n")
            with patch.object(engine, "run_local") as run:
                result = engine.apply_session(ident, self.library, update_entry=latest, automatic=True)
                self.assertTrue(result["updated"])
                run.assert_called_once()
            self.assertEqual(self.library.item(ident)["commit"], latest["commit"])
            self.library.override(ident, {"accent": "#010203"})
            newer = dict(latest, commit="c" * 40)
            with patch.object(engine, "cached_catalog", return_value=[]), \
                    patch.object(engine, "github_palette", return_value=newer), \
                    patch.object(engine, "run_local") as run:
                result = engine.update_catalog(self.library, force=True)
                self.assertEqual(result["updated"], [])
                self.assertEqual(result["available"][0]["policy"], "manual")
                run.assert_not_called()
            with patch.object(engine, "github_palette", return_value=newer), \
                    patch.object(engine, "run_local"):
                self.assertTrue(engine.manual_update(ident, self.library)["updated"])
            self.assertEqual(engine.effective_colors(self.library.item(ident))["accent"], "#010203")

    def test_preview_and_transactional_library_edits(self):
        ident = self.library.install(entry())["id"]
        before = self.library.path.read_bytes()
        preview = engine.preview_palette(self.library, ident, {"background": "#112233"})
        self.assertEqual(preview["background"], "#112233")
        complete = engine.preview_bundle(self.library, ident, {"background": "#112233", "accent": "#abcdef", "red": "#445566"})
        self.assertEqual(complete["palette"]["background"], "#112233")
        self.assertEqual(complete["borders"]["active"], "abcdefff")
        self.assertEqual(complete["foot"]["background"], "112233")
        self.assertEqual(complete["foot"]["regular1"], "445566")
        self.assertEqual(len(complete["foot"]), 18)
        self.assertEqual(self.library.path.read_bytes(), before)
        with self.assertRaises(ValueError):
            engine.preview_palette(self.library, ident, {"background": "invalid"})
        self.assertEqual(self.library.path.read_bytes(), before)
        config = self.home / "config"
        config.mkdir(exist_ok=True)
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        backend = config / "backend.sh"
        backend.write_text("#!/bin/bash\n")
        active = state / "active-theme-umbriel"
        active.write_text(ident + "\n")
        target = config / "appearance.json"
        target.write_text("old palette")
        paths = ("umbriel", config, state, backend, active, [target, active])
        def fail(command):
            target.write_text("partial")
            raise ValueError("injected failure")
        with patch.object(engine, "session_paths", return_value=paths):
            with patch.object(engine, "run_local", side_effect=fail):
                with self.assertRaisesRegex(ValueError, "previous configuration restored"):
                    engine.apply_session(ident, self.library, library_edit={"background": "#112233"})
            self.assertEqual(self.library.path.read_bytes(), before)
            self.assertEqual(target.read_text(), "old palette")
            with patch.object(engine, "run_local") as run:
                result = engine.apply_session(ident, self.library, library_edit={"background": "#112233"})
                self.assertEqual(result["active"], ident)
                run.assert_called_once()
            self.assertEqual(engine.effective_colors(self.library.item(ident))["background"], "#112233")
            with patch.object(engine, "run_local"):
                engine.apply_session(ident, self.library, reset_library=True)
            self.assertEqual(engine.effective_colors(self.library.item(ident))["background"], COLORS["background"])
            personal = self.library.duplicate(ident, "Personal")
            with patch.object(engine, "run_local") as run:
                result = engine.apply_session(personal["id"], self.library, library_edit={"background": "#334455"})
                self.assertEqual(result["active"], ident)
                run.assert_not_called()
            self.assertEqual(engine.effective_colors(self.library.item(personal["id"]))["background"], "#334455")

    def test_selection_mode_and_accent_generation(self):
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        self.assertEqual(engine.selection_policy({}, state), "shared")
        active = state / "active-theme-umbriel"
        active.write_text("carbon_night\n")
        self.assertEqual(engine.selection_policy({}, state), "independent")
        with self.assertRaises(ValueError):
            engine.selection_policy({"selection_mode": "invalid"}, state)
        first = self.library.create_accent("Dark personal", "#8799dd")
        second = self.library.create_accent("Light personal", "#8799dd", True)
        self.assertNotEqual(first["id"], second["id"])
        self.assertNotEqual(first["colors"]["background"], second["colors"]["background"])
        self.assertEqual(first["colors"]["accent"], "#8799dd")
        self.assertEqual(second["colors"]["accent"], "#8799dd")
        with self.assertRaises(ValueError):
            self.library.create_accent("Invalid", "not-a-color")
        config = self.home / "config"
        config.mkdir(exist_ok=True)
        backend = config / "backend.sh"
        backend.write_text("#!/bin/bash\n")
        active.write_text(first["id"] + "\n")
        paths = ("umbriel", config, state, backend, active, [active])
        before = self.library.path.read_bytes()

        def run(command):
            active.write_text(command[-1] + "\n")

        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "run_local", side_effect=run):
            result = engine.apply_session(first["id"], self.library, selection_mode="shared")
            self.assertEqual(result["selection_mode"], "shared")
            for leaf in engine.ACTIVE_FILES:
                self.assertEqual((state / leaf).read_text(), first["id"] + "\n")
            engine.apply_session(second["id"], self.library)
            for leaf in engine.ACTIVE_FILES:
                self.assertEqual((state / leaf).read_text(), second["id"] + "\n")
            engine.apply_session(second["id"], self.library, selection_mode="independent")
            engine.apply_session(first["id"], self.library)
            self.assertEqual(active.read_text(), first["id"] + "\n")
            self.assertEqual((state / "active-theme").read_text(), second["id"] + "\n")
        self.assertNotEqual(self.library.path.read_bytes(), before)

    def test_wallpaper_associations_and_public_api(self):
        ident = self.library.install(entry())["id"]
        image = self.home / "wall paper.png"
        image.write_bytes(b"fixture")
        path = str(image)
        self.assertEqual(engine.wallpaper_associations(self.library.load()), {})
        self.library.set_wallpaper(ident, "DP-1", "remember", path)
        self.library.set_wallpaper(ident, "DP-2", "choose", path)
        self.library.set_wallpaper(ident, "DP-1", "disable")
        saved = engine.wallpaper_associations(self.library.load())
        self.assertEqual(saved[ident]["DP-1"], {"path": path, "enabled": False})
        with self.assertRaises(ValueError):
            self.library.set_wallpaper(ident, "all", "choose", path)
        with self.assertRaises(ValueError):
            self.library.set_wallpaper(ident, "DP-1", "choose", "/missing.png")
        self.assertEqual(engine.wallpaper_associations(self.library.load()), saved)
        self.library.install(dict(entry(), commit="b" * 40), update=True)
        self.assertEqual(engine.wallpaper_associations(self.library.load()), saved)
        snapshot = dict(schema=1, source="awtwall-saved", outputs=[
            dict(output="DP-1", path=path, backend="swww", connected=True),
            dict(output="DP-2", path=None, backend=None, connected=True),
            dict(output="DP-3", path=path, backend="swww", connected=False)])
        with patch.object(engine, "awtwall_json", return_value=snapshot) as api:
            info = engine.wallpaper_info(self.library, ident)
            api.assert_called_once_with(["--wallpaper-state"])
            self.assertEqual(info["associations"], saved[ident])
            self.assertFalse(info["outputs"][2]["connected"])
            self.assertIsNone(info["outputs"][1]["path"])
        with patch.object(engine, "awtwall_json", side_effect=ValueError("old version")):
            info = engine.wallpaper_info(self.library, ident)
            self.assertEqual(info["associations"], saved[ident])
            self.assertIn("old version", info["error"])
        with patch.object(engine, "awtwall_json", return_value=dict(
                schema=1, ok=True, output="DP-1", path=path, backend="swww")) as api:
            self.assertEqual(engine.apply_wallpaper(path, "DP-1"), {"path": path, "backend": "swww"})
            api.assert_called_once_with(["--apply-wallpaper", path, "--output", "DP-1"])
            engine.apply_wallpaper(path, "DP-1", "swww")
            self.assertEqual(api.call_args.args[0][-2:], ["--backend", "swww"])
            with self.assertRaises(ValueError):
                engine.apply_wallpaper(path, "DP-2")
        with patch.object(engine, "awtwall_json", return_value=dict(snapshot, outputs=snapshot["outputs"] * 2)):
            with self.assertRaises(ValueError):
                engine.wallpaper_state()
        self.library.set_wallpaper(ident, "DP-1", "enable")
        self.library.set_wallpaper(ident, "DP-1", "remove")
        self.assertNotIn("DP-1", engine.wallpaper_associations(self.library.load())[ident])
        self.library.remove(ident)
        self.assertNotIn(ident, engine.wallpaper_associations(self.library.load()))

    def test_pinned_theme_wallpaper_gallery_and_explicit_opt_in(self):
        import base64
        ident = self.library.install(entry())["id"]
        raw = b"\x89PNG\r\n\x1a\nfixture"
        blob = engine.git_blob_id(raw)
        tree, backgrounds = "b" * 40, "c" * 40
        root = "https://api.github.com/repos/Example/omarchy-example-theme"
        replies = {
            root + "/git/trees/" + SHA: {"sha": SHA, "tree": [
                {"path": "backgrounds", "mode": "040000", "type": "tree", "sha": backgrounds}]},
            root + "/git/trees/" + backgrounds: {"sha": backgrounds, "tree": [
                {"path": "1.png", "mode": "100644", "type": "blob", "sha": blob, "size": len(raw)},
                {"path": "link.png", "mode": "120000", "type": "blob", "sha": "d"*40, "size": 1},
                {"path": "script.sh", "mode": "100755", "type": "blob", "sha": "e"*40, "size": 1}]},
            root + "/git/blobs/" + blob: {"sha": blob, "size": len(raw), "encoding": "base64",
                                         "content": base64.b64encode(raw).decode()},
        }
        def fetch(url, limit):
            return json.dumps(replies[url]).encode()
        with patch.object(engine, "fetch", side_effect=fetch) as network, \
                patch.object(engine, "validate_theme_image") as validate, \
                patch.object(engine, "apply_wallpaper") as apply:
            result = engine.pinned_theme_images(self.library, ident)
            self.assertEqual(len(result["assets"]), 1)
            # Root tree resolves directly at the pinned commit; no commit lookup.
            self.assertEqual(network.call_count, 3)
            validate.assert_called_once_with(raw, "png")
            row = result["assets"][0]
            self.assertEqual(Path(row["path"]).read_bytes(), raw)
            self.assertEqual(engine.pinned_theme_images(self.library, ident), result)
            self.assertEqual(network.call_count, 3)
            self.assertEqual(engine.wallpaper_associations(self.library.load()), {})
            export_dir = self.home / "wallpapers"
            with patch.object(engine, "awtwall_json", return_value=dict(schema=1, source="awtwall-config", path=str(export_dir))):
                exported = Path(engine.export_theme_image(self.library, ident, blob)["exported"])
                self.assertEqual(exported.parent, export_dir)
                self.assertEqual(exported.read_bytes(), raw)
                self.assertEqual(engine.export_theme_image(self.library, ident, blob)["exported"], str(exported))
                exported.write_bytes(b"existing")
                with self.assertRaises(ValueError):
                    engine.export_theme_image(self.library, ident, blob)
                self.assertEqual(exported.read_bytes(), b"existing")
            self.assertEqual(engine.wallpaper_associations(self.library.load()), {})
            engine.select_theme_image(self.library, ident, "DP-1", blob)
            selected = engine.wallpaper_associations(self.library.load())[ident]["DP-1"]
            self.assertEqual(selected, {"path": row["path"], "enabled": False})
            apply.assert_not_called()
            with patch.object(engine, "wallpaper_state", return_value={"DP-1": {"connected": True}}):
                apply.return_value = {"path": row["path"], "backend": "swww"}
                self.assertTrue(engine.apply_saved_theme_wallpaper(self.library, ident, "DP-1")["applied_now"])
                apply.assert_called_once_with(row["path"], "DP-1")
            self.assertFalse(engine.wallpaper_associations(self.library.load())[ident]["DP-1"]["enabled"])
            self.library.set_wallpaper(ident, "DP-1", "enable")
            engine.select_theme_image(self.library, ident, "DP-1", blob)
            self.assertTrue(engine.wallpaper_associations(self.library.load())[ident]["DP-1"]["enabled"])
            with self.assertRaises(ValueError):
                engine.select_theme_image(self.library, ident, "DP-1", "f"*40)
            Path(row["path"]).write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                engine.pinned_theme_images(self.library, ident, cached_only=True)

    def test_pinned_theme_wallpaper_thumbnails_are_cached_and_best_effort(self):
        import base64
        import subprocess
        ident = self.library.install(entry())["id"]
        raw = b"\x89PNG\r\n\x1a\nfixture"
        blob = engine.git_blob_id(raw)
        tree, backgrounds = "b" * 40, "c" * 40
        root = "https://api.github.com/repos/Example/omarchy-example-theme"
        replies = {
            root + "/git/trees/" + SHA: {"sha": SHA, "tree": [
                {"path": "backgrounds", "mode": "040000", "type": "tree", "sha": backgrounds}]},
            root + "/git/trees/" + backgrounds: {"sha": backgrounds, "tree": [
                {"path": "1.png", "mode": "100644", "type": "blob", "sha": blob, "size": len(raw)}]},
            root + "/git/blobs/" + blob: {"sha": blob, "size": len(raw), "encoding": "base64",
                                         "content": base64.b64encode(raw).decode()},
        }
        def fetch(url, limit):
            return json.dumps(replies[url]).encode()
        image_root = engine.theme_image_root(self.library, self.library.item(ident))
        thumb = image_root / (blob + ".thumb.jpg")
        calls = []
        def fake_magick(command, **kwargs):
            calls.append(command)
            # The output forces JPEG format explicitly; a bare .tmp temporary
            # would otherwise make ImageMagick write PNG bytes.
            self.assertTrue(command[-1].startswith("JPEG:"))
            Path(command[-1][len("JPEG:"):]).write_bytes(b"\xff\xd8\xfffixture-jpeg")
            return subprocess.CompletedProcess(command, 0, b"", b"")
        with patch.object(engine, "fetch", side_effect=fetch), \
                patch.object(engine, "validate_theme_image"), \
                patch.object(engine.subprocess, "run", side_effect=fake_magick):
            result = engine.pinned_theme_images(self.library, ident)
            row = result["assets"][0]
            self.assertEqual(row["thumbnail"], str(thumb))
            self.assertEqual(row["thumbnail_uri"], thumb.as_uri())
            self.assertEqual(thumb.read_bytes(), b"\xff\xd8\xfffixture-jpeg")
            # The preview renders from the verified blob with bounded resources.
            self.assertEqual(len(calls), 1)
            self.assertIn("512x512>", calls[0])
            self.assertIn("-limit", calls[0])
            # A warm manifest reuses the cached thumbnail without ImageMagick.
            warm = engine.pinned_theme_images(self.library, ident, cached_only=True)
            self.assertEqual(warm["assets"], result["assets"])
            self.assertEqual(len(calls), 1)
            # A corrupt thumbnail is regenerated, never served to the gallery.
            thumb.write_bytes(b"tampered")
            regenerated = engine.pinned_theme_images(self.library, ident, cached_only=True)
            self.assertEqual(regenerated["assets"][0]["thumbnail"], str(thumb))
            self.assertEqual(thumb.read_bytes(), b"\xff\xd8\xfffixture-jpeg")
            self.assertEqual(len(calls), 2)
        # Generation failures leave the gallery complete without preview keys.
        thumb.unlink()
        def failing(command, **kwargs):
            raise OSError("magick unavailable")
        with patch.object(engine.subprocess, "run", side_effect=failing):
            broken = engine.pinned_theme_images(self.library, ident, cached_only=True)
        self.assertEqual(len(broken["assets"]), 1)
        self.assertNotIn("thumbnail", broken["assets"][0])
        self.assertNotIn("thumbnail_uri", broken["assets"][0])
        self.assertEqual(broken["assets"][0]["uri"], row["uri"])
        self.assertEqual(Path(broken["assets"][0]["path"]).read_bytes(), raw)

    @unittest.skipUnless(shutil.which("magick"), "ImageMagick is not installed")
    def test_image_thumbnail_real_imagemagick_generates_reusable_jpeg(self):
        import subprocess
        root = self.home / "assets"
        root.mkdir()
        source = root / "fixture.png"
        subprocess.run(["magick", "-size", "800x600", "gradient:#201430-#ab92fc",
                        "PNG:" + str(source)], check=True, capture_output=True)
        raw = source.read_bytes()
        ident = engine.git_blob_id(raw)
        (root / (ident + ".png")).write_bytes(raw)
        runs, real_run = [], engine.subprocess.run
        def counting_run(command, **kwargs):
            runs.append(command)
            return real_run(command, **kwargs)
        with patch.object(engine.subprocess, "run", side_effect=counting_run):
            row = engine.image_thumbnail(root, ident, "png")
            thumb = Path(row["thumbnail"])
            self.assertEqual(row["thumbnail_uri"], thumb.as_uri())
            self.assertEqual(len(runs), 1)
            # Real ImageMagick output is a bounded JPEG no larger than the edge.
            self.assertTrue(thumb.read_bytes().startswith(b"\xff\xd8\xff"))
            self.assertLessEqual(thumb.stat().st_size, engine.THUMBNAIL_MAX_BYTES)
            probe = real_run(["magick", "identify", "-format", "%w %h", str(thumb)],
                             check=True, capture_output=True)
            width, height = map(int, probe.stdout.split())
            self.assertLessEqual(max(width, height), engine.THUMBNAIL_EDGE)
            # A warm call reuses the cached thumbnail without ImageMagick.
            self.assertEqual(engine.image_thumbnail(root, ident, "png"), row)
            self.assertEqual(len(runs), 1)
            # A tampered thumbnail is regenerated as a real JPEG.
            thumb.write_bytes(b"tampered")
            self.assertEqual(engine.image_thumbnail(root, ident, "png"), row)
            self.assertEqual(len(runs), 2)
            self.assertTrue(thumb.read_bytes().startswith(b"\xff\xd8\xff"))

    def test_wallpaper_apply_undo_and_retry(self):
        first = self.library.create_accent("First", "#8799dd")["id"]
        second = self.library.create_accent("Second", "#aabbcc")["id"]
        config = self.home / "config"
        config.mkdir(exist_ok=True)
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        backend = config / "backend.sh"
        backend.write_text("#!/bin/bash\n")
        active = state / "active-theme-umbriel"
        active.write_text(first + "\n")
        paths = ("umbriel", config, state, backend, active, [active])
        old, new, other = (str(self.home / name) for name in ("old.png", "new.png", "other.png"))
        for path in (old, new, other):
            Path(path).write_bytes(b"fixture")
        for output in ("DP-1", "DP-2", "DP-3", "DP-4", "DP-5", "DP-6"):
            self.library.set_wallpaper(second, output, "choose", new)
        self.library.set_wallpaper(second, "DP-6", "disable")
        Path(new).write_bytes(b"fixture")
        self.library.set_wallpaper(first, "DP-1", "choose", other)
        live = {output: dict(output=output, path=old, backend="swww", connected=True)
                for output in ("DP-1", "DP-2", "DP-3", "DP-4", "DP-5", "DP-6")}
        live["DP-3"]["connected"] = False
        live["DP-4"].update(path=None, backend=None)
        calls = []
        fail_restore = True
        def snapshot():
            return {key: dict(value) for key, value in live.items()}
        def apply(path, output, backend=None):
            calls.append((path, output, backend))
            if output == "DP-2" and path == new:
                raise ValueError("injected backend failure")
            if output == "DP-1" and path == old and fail_restore:
                raise ValueError("injected restore failure")
            value = dict(path=path, backend=backend or "swww")
            live[output].update(value)
            return value
        def run(command):
            active.write_text(command[-1] + "\n")
        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "run_local", side_effect=run), \
                patch.object(engine, "wallpaper_state", side_effect=snapshot), \
                patch.object(engine, "apply_wallpaper", side_effect=apply):
            result = engine.apply_session(second, self.library)
            self.assertEqual(result["wallpapers"]["applied"], ["DP-1", "DP-4", "DP-5"])
            self.assertEqual(result["wallpapers"]["skipped"], ["DP-3"])
            self.assertTrue(result["undo_available"])
            self.assertEqual(len(result["wallpapers"]["warnings"]), 2)
            self.assertEqual(engine.theme_undo_status(), {"available": True, "previous": first})
            self.assertEqual(calls, [(new, output, None) for output in ("DP-1", "DP-2", "DP-4", "DP-5")])
            live["DP-5"]["path"] = other
            result = engine.apply_session("", self.library, undo=True)
            self.assertEqual(active.read_text().strip(), first)
            self.assertEqual(result["wallpapers"]["skipped"], ["DP-5"])
            self.assertTrue(result["undo_available"])
            self.assertEqual(calls[-1], (old, "DP-1", "swww"))
            fail_restore = False
            result = engine.apply_session("", self.library, undo=True)
            self.assertEqual(result["wallpapers"]["restored"], ["DP-1"])
            self.assertFalse(result["undo_available"])
            self.assertEqual(live["DP-4"]["path"], new)
            self.assertEqual(live["DP-5"]["path"], other)
            self.assertFalse(engine.theme_undo_status()["available"])
            self.assertTrue(self.library.load()["wallpapers"][second]["DP-3"]["enabled"])
            with self.assertRaisesRegex(ValueError, "No recoverable"):
                engine.apply_session("", self.library, undo=True)

    def test_wallpaper_apply_is_opt_in_and_after_color_ack(self):
        first = self.library.create_accent("First", "#8799dd")["id"]
        second = self.library.create_accent("Second", "#aabbcc")["id"]
        config = self.home / "config"
        config.mkdir(exist_ok=True)
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        backend = config / "backend.sh"
        backend.write_text("#!/bin/bash\n")
        active = state / "active-theme-umbriel"
        active.write_text(first + "\n")
        paths = ("umbriel", config, state, backend, active, [active])
        image = self.home / "new.png"
        image.write_bytes(b"fixture")
        def run(command):
            active.write_text(command[-1] + "\n")
        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "run_local", side_effect=run), \
                patch.object(engine, "wallpaper_state") as snapshot, \
                patch.object(engine, "apply_wallpaper") as apply:
            engine.apply_session(second, self.library)
            engine.apply_session("", self.library, undo=True)
            snapshot.assert_not_called()
            apply.assert_not_called()
            self.library.set_wallpaper(second, "DP-1", "choose", str(image))
            with patch.object(engine, "run_local", side_effect=ValueError("color failure")):
                with self.assertRaisesRegex(ValueError, "previous configuration restored"):
                    engine.apply_session(second, self.library)
            snapshot.assert_not_called()
            apply.assert_not_called()
            snapshot.side_effect = ValueError("old Awtwall")
            result = engine.apply_session(second, self.library)
            self.assertEqual(active.read_text().strip(), second)
            self.assertIn("old Awtwall", result["wallpapers"]["warnings"][0])
            self.assertTrue(result["undo_available"])
            apply.assert_not_called()
            self.assertTrue(engine.theme_undo_status()["available"])
            with patch.object(engine, "wallpaper_session_identity", return_value=["different session"]):
                self.assertFalse(engine.theme_undo_status()["available"])
                with self.assertRaisesRegex(ValueError, "No recoverable"):
                    engine.apply_session("", self.library, undo=True)

    def test_interrupted_color_undo_and_removed_previous_theme(self):
        first = self.library.create_accent("First", "#8799dd")["id"]
        second = self.library.create_accent("Second", "#aabbcc")["id"]
        config = self.home / "config"
        config.mkdir(exist_ok=True)
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True)
        backend = config / "backend.sh"
        backend.write_text("#!/bin/bash\n")
        active = state / "active-theme-umbriel"
        active.write_text(second + "\n")
        paths = ("umbriel", config, state, backend, active, [active])
        journal = state / "theme-undo-umbriel.json"
        record = dict(version=1, session=engine.wallpaper_session_identity(),
                      phase="undoing", previous=first, applied=second, outputs={})
        engine.save_theme_undo(journal, record)
        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "run_local", side_effect=lambda command: active.write_text(command[-1] + "\n")):
            self.assertTrue(engine.theme_undo_status()["available"])
            result = engine.apply_session("", self.library, undo=True)
            self.assertEqual(result["applied"], first)
            self.assertFalse(result["undo_available"])
            active.write_text(second + "\n")
            record["phase"] = "ready"
            engine.save_theme_undo(journal, record)
            self.library.remove(first)
            self.assertFalse(engine.theme_undo_status()["available"])
            with self.assertRaisesRegex(ValueError, "No recoverable"):
                engine.apply_session("", self.library, undo=True)
            old, new = (str(self.home / name) for name in ("old.png", "new.png"))
            for path in (old, new):
                Path(path).write_bytes(b"fixture")
            record["outputs"]["DP-1"] = dict(status="applied",
                before=dict(path=old, backend="swww"), after=dict(path=new, backend="swww"))
            engine.save_theme_undo(journal, record)
            self.assertTrue(engine.theme_undo_status()["available"])
            with patch.object(engine, "wallpaper_state", return_value={"DP-1": dict(path=new, backend="swww", connected=True)}), \
                    patch.object(engine, "apply_wallpaper", return_value=dict(path=old, backend="swww")) as apply:
                result = engine.apply_session("", self.library, undo=True)
                apply.assert_called_once_with(old, "DP-1", "swww")
            self.assertEqual(active.read_text().strip(), second)
            self.assertIn("Previous color theme is unavailable", " ".join(result["wallpapers"]["warnings"]))
            self.assertFalse(result["undo_available"])

    def test_wallpaper_apply_rechecks_independent_changes(self):
        old, new, other = (str(self.home / name) for name in ("old.png", "new.png", "other.png"))
        for path in (old, new, other):
            Path(path).write_bytes(b"fixture")
        journal = self.home / "undo.json"
        record = dict(version=1, phase="ready", outputs={})
        before = {"DP-1": dict(path=old, backend="swww", connected=True)}
        changed = {"DP-1": dict(path=other, backend="swww", connected=True)}
        with patch.object(engine, "wallpaper_state", side_effect=[before, changed]), \
                patch.object(engine, "apply_wallpaper") as apply:
            result = engine.apply_associated_wallpapers(
                {"DP-1": dict(path=new, enabled=True)}, record, journal)
        apply.assert_not_called()
        self.assertEqual(result["skipped"], ["DP-1"])
        self.assertEqual(record["outputs"], {})
        self.assertFalse(journal.exists())

    def test_manager_dimensions_and_wallpaper_accent(self):
        self.assertEqual(engine.manager_size(self.library.load()), [1120, 760])
        self.library.set_manager_size(1400, 920)
        self.assertEqual(engine.manager_size(self.library.load()), [1400, 920])
        with self.assertRaises(ValueError):
            self.library.set_manager_size(10, 920)
        self.assertEqual(engine.manager_size(self.library.load()), [1400, 920])
        self.assertEqual(engine.sampled_accent(bytes([119, 136, 170]) * 1024), "#7788aa")
        with self.assertRaises(ValueError):
            engine.sampled_accent(b"short")
        image = self.home / "wallpaper.png"
        image.write_bytes(b"\x89PNG\r\n\x1a\nfixture")
        import subprocess
        result = subprocess.CompletedProcess([], 0, bytes([119, 136, 170]) * 1024, b"")
        with patch.object(engine.subprocess, "run", return_value=result) as run:
            self.assertEqual(engine.wallpaper_accent(str(image)), "#7788aa")
            argv = run.call_args.args[0]
            self.assertIn("png:-[0]", argv)
            self.assertNotIn(str(image), argv)
            self.assertEqual(run.call_args.kwargs["input"], image.read_bytes())
        image.write_bytes(b"<svg/>")
        with patch.object(engine.subprocess, "run") as run:
            with self.assertRaises(ValueError):
                engine.wallpaper_accent(str(image))
            run.assert_not_called()

    def test_micro_generated_scheme_and_ownership(self):
        ident = self.library.install(entry())["id"]
        scheme = engine.prepare_micro(self.library, ident)
        self.assertEqual(scheme, engine.MICRO_SCHEME_NAME)
        path = self.home / "config/micro/colorschemes" / (scheme + ".micro")
        original = path.read_text()
        self.assertIn('color-link default "#e1d6f8,#201430"', original)
        self.assertIn('color-link constant.string "#87ff5f"', original)
        self.library.override(ident, {"green": "#010203"})
        engine.prepare_micro(self.library, ident)
        self.assertIn('color-link constant.string "#010203"', path.read_text())
        self.library.set_app("micro", False)
        before = path.read_bytes()
        with self.assertRaises(ValueError):
            engine.prepare_micro(self.library, ident)
        self.assertEqual(path.read_bytes(), before)
        self.library.set_app("micro", True)
        path.write_text("user theme\n")
        with self.assertRaises(ValueError):
            engine.prepare_micro(self.library, ident)
        self.assertEqual(path.read_text(), "user theme\n")

    def test_automatic_updates_follow_installed_source_when_registry_lags(self):
        ident = engine.community_id(REPO)
        registry = dict(entry(), id=ident, slug="example")
        current = dict(entry(), id=ident, commit="b" * 40)
        self.library.install(current)
        catalog = {"schema_version": 1, "themes": [dict(registry, repo=REPO)]}
        with patch.object(engine, "fetch", return_value=json.dumps(catalog).encode()):
            engine.cached_catalog(True)
        config, state, backend, target = self.session_fixture()
        active = state / "active-theme-umbriel"
        paths = ("umbriel", config, state, backend, active, [target, active])
        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "fetch", side_effect=AssertionError("registry already cached")), \
                patch.object(engine, "github_palette", return_value=current) as fetch:
            result = engine.update_catalog(self.library)
            self.assertEqual(result, {"updated": [], "available": [], "errors": []})
            result = engine.update_catalog(self.library)
            self.assertEqual(result, {"updated": [], "available": [], "errors": []})
            fetch.assert_called_once_with(REPO)
            self.assertEqual(self.library.update_plan([registry]), [])
            self.assertEqual(self.library.item(ident)["commit"], current["commit"])
            with self.assertRaisesRegex(ValueError, "source"):
                engine.apply_session(ident, self.library, update_entry=registry, automatic=True)
        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "cached_catalog", return_value=[registry]), \
                patch.object(engine, "github_palette", return_value=dict(current, commit="c" * 40)) as fetch:
            result = engine.update_catalog(self.library, force=True)
            self.assertEqual(result, {"updated": [ident], "available": [], "errors": []})
            self.assertNotIn("slug", self.library.item(ident))
            self.assertEqual(self.library.item(ident)["commit"], "c" * 40)
            self.library.remove(ident)
            self.library.install(registry)
            registry["commit"] = "d" * 40
            fetch.reset_mock()
            result = engine.update_catalog(self.library, force=True)
            self.assertEqual(result, {"updated": [ident], "available": [], "errors": []})
            fetch.assert_not_called()
            self.assertEqual(self.library.item(ident)["commit"], "d" * 40)

    def test_url_only_checks_are_bounded_and_respect_overrides(self):
        items = []
        for i in range(engine.MAX_URL_CHECKS + 1):
            source = f"https://github.com/Example/theme-{i}"
            items.append(self.library.install(dict(entry(), source=source)))
        # One modified theme should remain manual despite successful fetching.
        first = min(items, key=lambda item: item["id"])
        self.library.override(first["id"], {"accent": "#010203"})
        root = self.home / "cache/awtarchy/themes"
        root.mkdir(parents=True)
        def fetched(source):
            return dict(entry(), source=source, id=engine.community_id(source), commit="b"*40)
        now = 200000
        with patch.object(engine, "github_palette", side_effect=fetched) as fetch:
            fresh, metadata, errors = engine.check_url_sources(self.library, root, now)
            self.assertEqual(len(fresh), engine.MAX_URL_CHECKS)
            self.assertEqual(len(metadata), engine.MAX_URL_CHECKS)
            self.assertEqual(errors, [])
            plans = self.library.update_plan(fresh)
            self.assertEqual(next(x["policy"] for x in plans if x["id"] == first["id"]), "manual")
            again, cached, errors = engine.check_url_sources(self.library, root, now + 1)
            self.assertEqual(again, [])
            self.assertEqual(cached, metadata)
            self.assertEqual(fetch.call_count, engine.MAX_URL_CHECKS)
            next_batch, _, _ = engine.check_url_sources(self.library, root, now + engine.CATALOG_MAX_AGE)
            self.assertEqual(len(next_batch), engine.MAX_URL_CHECKS)
            self.assertIn(next(item["id"] for item in items if item["id"] not in {x["id"] for x in fresh}),
                          {x["id"] for x in next_batch})
        self.assertEqual(self.library.item(first["id"])["commit"], SHA)

    def test_update_refresh_failure_is_bounded(self):
        self.library.install(entry())
        with patch.object(engine, "cached_catalog", side_effect=OSError("offline")) as fetch:
            first = engine.update_catalog(self.library)
            self.assertEqual(first["errors"], ["offline"])
            self.assertEqual(engine.update_catalog(self.library)["errors"], [])
            fetch.assert_called_once_with(True)

    def test_foot_dual_palettes_apply_and_stage_only_dark_colors(self):
        import subprocess
        config = self.home / "config"
        foot = config / "foot/foot.ini"
        for relative in ("hypr/themes/iron_forge", "foot/themes/iron_forge.ini"):
            (config / relative).parent.mkdir(parents=True)
            shutil.copy2(ROOT / "config" / relative, config / relative)
        helper = config / "umbriel/awtarchy/scripts/theme-colors.py"
        helper.parent.mkdir(parents=True)
        helper.write_text("# No desktop IPC in this test.\n")
        expected = engine.stock_base("iron_forge", config)[2]
        base = (ROOT / "config/foot/foot.ini").read_text()
        header, dark = base.split("[colors-dark]\n")
        light = "[colors-light]\r\n" + "".join(key + "=123456\r\n" for key in sorted(expected))
        scripts = ("config/hypr/scripts/quickshell_theme_apply.sh",
                   "compositors/sway/theme-apply.sh", "compositors/umbriel/theme-apply.sh")
        env = {key: os.environ[key] for key in ("HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "PATH")}
        for script in scripts:
            command = ["bash", str(ROOT / script), "--login-restore", "iron_forge"]
            for first in (False, True):
                with self.subTest(script=script, light_first=first):
                    prefix = header + (light if first else "") + "[colors-dark]\n"
                    suffix = "" if first else light
                    foot.write_text(prefix + dark + suffix)
                    run = subprocess.run(command, env=env, capture_output=True, text=True, timeout=10)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    result = foot.read_bytes().decode()
                    self.assertTrue(result.startswith(prefix + "alpha=0.85\n"))
                    self.assertTrue(result.endswith(suffix))
                    self.assertTrue(all(f"{k}={v}" in result.splitlines() for k, v in expected.items()))
            self.library.set_app("foot", False)
            self.assertEqual(engine.staged_app_preferences(self.library)["foot_palette"], expected)
            invalid = header + "[colors-dark]\n" + dark + "background=999999\n" + light
            foot.write_text(invalid)
            run = subprocess.run(command, env=env, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(run.returncode, 0)
            self.assertEqual(foot.read_bytes(), invalid.encode())
            with self.assertRaises(ValueError):
                engine.staged_app_preferences(self.library)
            self.library.set_app("foot", True)

    def test_application_preferences_are_persistent_and_validated(self):
        defaults = {"foot": True, "micro": True, "gtk": True, "qt": True,
                    "gtk3": True, "gtk4": True, "qt5": True, "qt6": True,
                    "speedcrunch": True, "btop": True, "vim": True, "nvim": True}
        self.assertEqual(engine.app_preferences(self.library.load()), defaults)
        migrated = engine.app_preferences({"apps": {"gtk": False, "qt": False}})
        self.assertTrue(migrated["foot"] and migrated["micro"])
        self.assertFalse(any(migrated[key] for key in ("gtk3", "gtk4", "qt5", "qt6")))
        self.assertEqual(engine.app_preferences({"apps": {"gtk": False, "gtk4": True}}),
                         dict(defaults, gtk=False, gtk3=False))
        self.library.set_app("foot", False)
        self.library.install(entry())
        self.assertEqual(engine.app_preferences(self.library.load()), dict(defaults, foot=False))
        self.assertIsNone(engine.staged_app_preferences(self.library)["foot_palette"])
        with self.assertRaises(ValueError):
            self.library.set_app("arbitrary", False)
        with self.assertRaises(ValueError):
            self.library.set_app("micro", 0)
        self.library.set_app("micro", False)
        self.assertEqual(engine.app_preferences(self.library.load()), dict(defaults, foot=False, micro=False))
        with self.assertRaises(ValueError):
            engine.app_preferences({"apps": {"foot": "false"}})

    def test_toolkit_palette_preserves_other_settings_and_exclusions(self):
        ident = self.library.install(entry())["id"]
        config = self.home / "config"
        gtk = config / "gtk-3.0/gtk.css"
        gtk.parent.mkdir(parents=True)
        user_css = "/* personal style */\nbutton { border-radius: 4px; }\n"
        gtk.write_text(user_css)
        original_qt = '[Appearance]\ncolor_scheme_path=/usr/share/qtct/darker.conf\ncustom_palette=true\nstyle=kvantum-dark\nicon_theme=Papirus-Dark\n[Fonts]\ngeneral="Noto Sans,12"\n[SettingsWindow]\ngeometry=unchanged\n'
        for major in (5, 6):
            path = config / f"qt{major}ct/qt{major}ct.conf"
            path.parent.mkdir(parents=True)
            path.write_text(original_qt)
        paths = engine.prepare_toolkits(self.library, ident)
        self.assertEqual(len(paths), 6)
        self.assertTrue(gtk.read_text().startswith(user_css))
        self.assertIn("@define-color theme_bg_color " + COLORS["background"], gtk.read_text())
        self.assertIn("--window-bg-color: " + COLORS["background"],
                      (config / "gtk-4.0/gtk.css").read_text())
        for major in (5, 6):
            root = config / f"qt{major}ct"
            conf = root / f"qt{major}ct.conf"
            scheme = root / "colors/awtarchy-managed.conf"
            text = conf.read_text()
            self.assertIn("style=kvantum-dark\nicon_theme=Papirus-Dark\n", text)
            self.assertIn('[Fonts]\ngeneral="Noto Sans,12"\n[SettingsWindow]\ngeometry=unchanged\n', text)
            self.assertEqual(engine.qt_appearance(text)["color_scheme_path"], '"' + str(scheme) + '"')
            entries = dict(line.split("=", 1) for line in scheme.read_text().splitlines() if "_colors=" in line)
            for values in entries.values():
                self.assertEqual(len(values.split(", ")), 21 if major == 5 else 22)
        saved = {Path(path): Path(path).read_bytes() for path in paths}
        self.library.set_app("gtk3", False)
        self.library.set_app("qt6", False)
        self.library.override(ident, {"background": "#223344"})
        partial = engine.staged_app_preferences(self.library)
        self.assertEqual(set(partial["qt_colors"]), {"6"})
        targets = set(map(Path, engine.prepare_toolkits(self.library, ident)))
        expected = {config / "gtk-4.0/gtk.css", config / "qt5ct/qt5ct.conf",
                    config / "qt5ct/colors/awtarchy-managed.conf"}
        self.assertEqual(targets, expected)
        for path in set(saved) - expected:
            self.assertEqual(path.read_bytes(), saved[path])
        self.assertIn("--window-bg-color: #223344", (config / "gtk-4.0/gtk.css").read_text())
        self.assertIn("#ff223344", (config / "qt5ct/colors/awtarchy-managed.conf").read_text())
        saved = {Path(path): Path(path).read_bytes() for path in paths}
        self.library.set_app("gtk", False)
        self.library.set_app("qt", False)
        staged = engine.staged_app_preferences(self.library)
        self.assertEqual(set(staged["qt_colors"]), {"5", "6"})
        for major, values in staged["qt_colors"].items():
            self.assertEqual(values, engine.qt_appearance((config / f"qt{major}ct/qt{major}ct.conf").read_text()))
        self.library.override(ident, {"background": "#112233"})
        self.assertEqual(engine.prepare_toolkits(self.library, ident), [])
        self.assertEqual({path: path.read_bytes() for path in saved}, saved)
        self.library.set_app("gtk", True)
        engine.prepare_toolkits(self.library, ident)
        self.assertEqual(gtk.read_text().count(engine.GTK_BEGIN), 1)
        self.assertTrue(gtk.read_text().startswith(user_css))
        self.assertIn("@define-color theme_bg_color #112233", gtk.read_text())
        self.library.set_app("qt", True)
        foreign = config / "qt6ct/colors/awtarchy-managed.conf"
        foreign.write_text("user scheme\n")
        before = gtk.read_bytes()
        with self.assertRaises(ValueError):
            engine.prepare_toolkits(self.library, ident)
        self.assertEqual(gtk.read_bytes(), before)
        self.assertEqual(foreign.read_text(), "user scheme\n")
        with self.assertRaises(ValueError):
            engine.replace_gtk_palette(engine.GTK_BEGIN, "palette")

    def test_palette_templates_only_expand_valid_color_roles(self):
        self.assertEqual(engine.render_palette_template("{{ foreground }}:{{background}}", COLORS),
                         COLORS["foreground"] + ":" + COLORS["background"])
        for template in ("{{missing}}", "{{foreground.__class__}}", "{{foreground", "{{}}"):
            with self.subTest(template=template), self.assertRaises(ValueError):
                engine.render_palette_template(template, COLORS)
        with self.assertRaises(ValueError):
            engine.render_palette_template("{{foreground}}", {"foreground": "#112233\ncommand"})

    def test_registered_application_palettes_stage_before_writes(self):
        ident = self.library.install(entry())["id"]
        config = self.home / "config"
        self.assertEqual(engine.plan_application_palettes(self.library, ident), ({}, {}))
        self.assertEqual(set(engine.APPLICATION_ADAPTERS), {"foot", "micro", "gtk3", "gtk4", "qt5", "qt6", "speedcrunch", "btop", "vim", "nvim"})
        gtk = config / "gtk-3.0/gtk.css"
        gtk.parent.mkdir(parents=True)
        gtk.write_text("/* custom CSS */\n")
        qt = config / "qt5ct/qt5ct.conf"
        qt.parent.mkdir(parents=True)
        qt.write_text("[Appearance]\ncolor_scheme_path=/usr/share/qtct/darker.conf\ncustom_palette=true\nstyle=kvantum-dark\n")
        self.library.set_app("gtk4", False)
        with patch.object(engine.shutil, "which", side_effect=lambda name: "/usr/bin/foot" if name == "foot" else None):
            status = {row["id"]: row for row in engine.application_adapter_status(config, engine.app_preferences(self.library.load()))}
        self.assertTrue(status["gtk3"]["eligible"])
        self.assertFalse(status["gtk4"]["enabled"])
        self.assertTrue(status["foot"]["delegated"])
        self.assertTrue(status["foot"]["executable_found"])
        self.assertFalse(status["foot"]["eligible"])
        self.assertFalse(status["qt6"]["eligible"])
        scheme = qt.parent / "colors/awtarchy-managed.conf"
        snapshots, planned = engine.plan_application_palettes(self.library, ident)
        self.assertEqual(set(planned), {gtk, qt, scheme})
        self.assertEqual(set(planned), set(snapshots))
        self.assertIn(b"/* custom CSS */", planned[gtk][0])
        self.assertIn(b"style=kvantum-dark", planned[qt][0])
        self.assertEqual(gtk.read_bytes(), snapshots[gtk][0])
        self.assertEqual(qt.read_bytes(), snapshots[qt][0])
        self.assertFalse(scheme.exists())
        original_restore = engine.restore_target
        with patch.object(engine, "restore_target",
                          side_effect=lambda path, snapshot: (_ for _ in ()).throw(OSError("injected write failure"))
                          if path == scheme and snapshot is not None else original_restore(path, snapshot)):
            with self.assertRaisesRegex(OSError, "injected write failure"):
                engine.prepare_toolkits(self.library, ident)
        self.assertEqual(gtk.read_bytes(), snapshots[gtk][0])
        self.assertEqual(qt.read_bytes(), snapshots[qt][0])
        self.assertFalse(scheme.exists())
        with patch.dict(engine.APPLICATION_ADAPTERS, {"qt5": engine.APPLICATION_ADAPTERS["gtk3"]}):
            with self.assertRaisesRegex(ValueError, "Duplicate registered"):
                engine.registered_palette_targets(config, engine.app_preferences(self.library.load()))

    def test_optional_adapter_preflight_preserves_link_and_foreign_scheme(self):
        ident = self.library.install(entry())["id"]
        config = self.home / "config"
        gtk3 = config / "gtk-3.0/gtk.css"
        gtk3.parent.mkdir(parents=True)
        gtk3.write_text("/* personal */\n")
        gtk4 = config / "gtk-4.0/gtk.css"
        gtk4.parent.mkdir(parents=True)
        external = self.home / "external.css"
        external.write_text("/* external */\n")
        gtk4.symlink_to(external)
        qt = config / "qt5ct/qt5ct.conf"
        qt.parent.mkdir(parents=True)
        qt.write_text("[Appearance]\ncolor_scheme_path=/usr/share/qtct/darker.conf\ncustom_palette=true\n")
        scheme = qt.parent / "colors/awtarchy-managed.conf"
        scheme.parent.mkdir()
        scheme.write_text("foreign palette")
        qt_before = qt.read_bytes()
        with self.assertRaises(ValueError):
            engine.plan_application_palettes(self.library, ident)
        warnings = []
        snapshots, planned = engine.plan_application_palettes(self.library, ident, warnings=warnings)
        self.assertEqual(set(planned), {gtk3})
        self.assertEqual(set(snapshots), {gtk3})
        self.assertTrue(any("gtk4 skipped: Linked theme target" in row for row in warnings))
        self.assertTrue(any("qt5 skipped:" in row for row in warnings))
        self.assertTrue(gtk4.is_symlink())
        self.assertEqual(external.read_text(), "/* external */\n")
        self.assertEqual(qt.read_bytes(), qt_before)
        self.assertEqual(scheme.read_text(), "foreign palette")
        self.assertEqual(gtk3.read_text(), "/* personal */\n")

    def test_native_application_adapters_and_local_role_templates(self):
        ident = self.library.install(entry())["id"]
        config = self.home / "config"
        speed = config / "SpeedCrunch/SpeedCrunch.ini"
        speed.parent.mkdir(parents=True)
        speed.write_bytes(b"[General]\r\nConfigVersion=1200\r\n[SpeedCrunch]\r\nDisplay\\ColorSchemeName=carbon_night\r\nFormat\\Precision=10\r\n")
        btop = config / "btop/btop.conf"
        btop.parent.mkdir(parents=True)
        btop.write_text('# user settings\ncolor_theme = "Default"\ntheme_background = false\nupdate_ms = 1500\n')
        speed_scheme = self.home / "data/SpeedCrunch/color-schemes/awtarchy-generated.json"
        btop_scheme = config / "btop/themes/awtarchy-generated.theme"
        with patch.object(engine.shutil, "which", return_value=None):
            self.assertEqual(engine.prepare_toolkits(self.library, ident), [])
        with patch.object(engine.shutil, "which", return_value="/usr/bin/application"):
            paths = engine.prepare_toolkits(self.library, ident)
            self.assertEqual(set(map(Path, paths)), {speed, btop, speed_scheme, btop_scheme})
            self.assertEqual(speed.read_bytes(), b"[General]\r\nConfigVersion=1200\r\n[SpeedCrunch]\r\nDisplay\\ColorSchemeName=awtarchy-generated\r\nFormat\\Precision=10\r\n")
            self.assertIn('color_theme = "awtarchy-generated"\ntheme_background = false\nupdate_ms = 1500\n', btop.read_text())
            self.assertEqual(json.loads(speed_scheme.read_text())["background"], COLORS["background"])
            self.assertIn('theme[main_bg]="' + COLORS["background"] + '"', btop_scheme.read_text())
            before = {path: path.read_bytes() for path in (speed, btop, speed_scheme, btop_scheme)}
            self.library.set_app("speedcrunch", False)
            self.library.override(ident, {"background": "#334455"})
            engine.prepare_toolkits(self.library, ident)
            self.assertEqual(speed.read_bytes(), before[speed])
            self.assertEqual(speed_scheme.read_bytes(), before[speed_scheme])
            self.assertIn('theme[main_bg]="#334455"', btop_scheme.read_text())
            templates = config / "awtarchy/theme-templates"
            templates.mkdir(parents=True)
            template = templates / "btop.json"
            template.write_text('{"main_bg":"foreground"}')
            engine.prepare_toolkits(self.library, ident)
            self.assertIn('theme[main_bg]="' + COLORS["foreground"] + '"', btop_scheme.read_text())
            saved = btop_scheme.read_bytes()
            template.write_text('{"main_bg":"../../outside"}')
            with self.assertRaises(ValueError):
                engine.prepare_toolkits(self.library, ident)
            self.assertEqual(btop_scheme.read_bytes(), saved)
            template.write_text('{"arbitrary_destination":"background"}')
            with self.assertRaises(ValueError):
                engine.prepare_toolkits(self.library, ident)
            template.unlink()
            self.library.set_app("speedcrunch", True)
            speed_scheme.write_text('{"name":"personal"}')
            with self.assertRaises(ValueError):
                engine.prepare_toolkits(self.library, ident)
            self.assertEqual(speed_scheme.read_text(), '{"name":"personal"}')
            self.assertEqual(btop_scheme.read_bytes(), saved)

    def test_nvim_managed_colors_never_follow_a_lua_return(self):
        ident = self.library.install(entry())["id"]
        init = self.home / "config/nvim/init.lua"
        init.parent.mkdir(parents=True)
        shebang = "#!/usr/bin/env nvim\n"
        body = 'vim.opt.number = true; return require("personal.config")\n-- end\n'
        init.write_text(shebang + body)
        with patch.object(engine.shutil, "which", return_value="/usr/bin/nvim"), \
                patch.object(engine.subprocess, "run", side_effect=AssertionError("do not run init.lua")):
            engine.prepare_toolkits(self.library, ident)
            rendered = init.read_text()
            self.assertTrue(rendered.startswith(shebang + "-- BEGIN Awtarchy"))
            self.assertTrue(rendered.endswith(body))
            self.assertEqual(rendered.count("colorscheme awtarchy-generated"), 1)
            # An older engine may already have appended the block after return.
            block = rendered[len(shebang):-len(body)]
            init.write_text(shebang + body + block)
            engine.prepare_toolkits(self.library, ident)
            self.assertEqual(init.read_text(), rendered)
            engine.prepare_toolkits(self.library, ident)
            self.assertEqual(init.read_text(), rendered)

    def test_editor_adapters_preserve_config_and_load_native_scheme(self):
        import subprocess
        ident = self.library.install(entry())["id"]
        config = self.home / "config"
        vimrc = self.home / ".vimrc"
        init = config / "nvim/init.lua"
        init.parent.mkdir(parents=True)
        vimrc.write_text("set number\n")
        init.write_text("vim.opt.number = true\n")
        vim_scheme = self.home / ".vim/colors/awtarchy-generated.vim"
        nvim_scheme = init.parent / "colors/awtarchy-generated.vim"
        actual = {app: engine.shutil.which(app) for app in ("vim", "nvim")}
        with patch.object(engine.shutil, "which", side_effect=lambda name: "/usr/bin/" + name):
            paths = engine.prepare_toolkits(self.library, ident)
            self.assertEqual(set(map(Path, paths)), {vimrc, init, vim_scheme, nvim_scheme})
            self.assertTrue(vimrc.read_text().startswith("set number\n"))
            self.assertTrue(init.read_text().startswith("vim.opt.number = true\n"))
            self.assertEqual(vim_scheme.read_bytes(), nvim_scheme.read_bytes())
            self.assertIn("guifg=" + COLORS["foreground"], vim_scheme.read_text())
            for app, rc in (("vim", vimrc), ("nvim", init)):
                if actual[app]:
                    output = self.home / (app + "-result")
                    command = [actual[app], "-n", "-i", "NONE"]
                    command += ["-Nu", str(rc), "-es"] if app == "vim" else ["--headless", "-u", str(rc)]
                    command += ["-c", f"call writefile([g:colors_name, &number ? 'number' : 'missing'], '{output}')", "-c", "qa!"]
                    run = subprocess.run(command, capture_output=True, text=True, timeout=15)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertEqual(output.read_text().splitlines(), ["awtarchy-generated", "number"])
            before = vim_scheme.read_bytes()
            self.library.set_app("vim", False)
            self.library.override(ident, {"foreground": "#abcdef"})
            engine.prepare_toolkits(self.library, ident)
            self.assertEqual(vim_scheme.read_bytes(), before)
            self.assertIn("guifg=#abcdef", nvim_scheme.read_text())
            self.assertEqual(init.read_text().count("BEGIN Awtarchy managed editor colors"), 1)
            nvim_scheme.write_text("personal scheme")
            with self.assertRaises(ValueError):
                engine.prepare_toolkits(self.library, ident)
            self.assertEqual(nvim_scheme.read_text(), "personal scheme")

    def test_generic_and_terminal_fonts_preserve_user_configuration(self):
        from xml.etree import ElementTree
        self.library.install(entry())
        library_before = self.library.path.read_bytes()
        config = self.home / "config"
        fontconfig = config / "fontconfig/conf.d"
        fontconfig.mkdir(parents=True)
        personal = fontconfig / "50-personal.conf"
        personal.write_text("preserve my config")
        alias = fontconfig / "99-awtarchy-font-preferences.conf"
        engine.set_generic_font("interface", "A & B")
        engine.set_generic_font("monospace", "Noto Sans Mono")
        root = ElementTree.fromstring(alias.read_text())
        self.assertEqual([a.find("prefer/family").text for a in root.findall("alias")], ["A & B", "Noto Sans Mono"])
        engine.set_generic_font("interface", "")
        self.assertEqual(ElementTree.fromstring(alias.read_text()).find("alias/family").text, "monospace")
        engine.set_generic_font("monospace", "")
        self.assertFalse(alias.exists())
        self.assertEqual(personal.read_text(), "preserve my config")
        alias.write_text("foreign")
        with self.assertRaises(ValueError):
            engine.set_generic_font("interface", "Noto Sans")
        self.assertEqual(alias.read_text(), "foreign")
        foot = config / "foot/foot.ini"
        foot.parent.mkdir()
        original = (ROOT / "config/foot/foot.ini").read_text().replace(
            "font=NotoSansM Nerd Font Mono:size=12", "font=NotoSansM Nerd Font Mono:size=12,Symbols Nerd Font:size=12")
        foot.write_text(original)
        engine.set_terminal_font("Noto Sans Mono", 15)
        selected = engine.foot_font_settings(foot.read_text())
        self.assertTrue(selected["font"].startswith("Noto Sans Mono:size=15,"))
        self.assertIn("Symbols Nerd Font:size=12", selected["font"])
        self.assertIn("alpha=0.85", foot.read_text())
        self.assertEqual(engine.staged_app_preferences(self.library)["foot_fonts"], selected)
        engine.set_terminal_font("Noto Sans Mono", 18)
        self.assertTrue(engine.foot_font_settings(foot.read_text())["font"].startswith("Noto Sans Mono:size=18,"))
        engine.set_terminal_font("", 0)
        self.assertEqual(foot.read_text(), original)
        self.assertEqual(engine.staged_app_preferences(self.library)["foot_fonts"], engine.foot_font_settings(original))
        with self.assertRaises(ValueError):
            engine.set_terminal_font("bad:weight=bold", 12)
        foot.write_text(original.replace("font=NotoSansM", "font=Other"))
        with self.assertRaises(ValueError):
            engine.set_terminal_font("Noto Sans Mono", 12)
        self.assertIn("font=Other", foot.read_text())
        self.assertEqual(self.library.path.read_bytes(), library_before)

    def test_bar_font_is_independent_and_resettable(self):
        ident = self.library.install(entry())["id"]
        original = self.library.path.read_bytes()
        path = self.home / "state/awtarchy/bar-font.json"
        self.assertEqual(engine.set_bar_font("Noto Sans"), {"bar_font": "Noto Sans"})
        self.assertEqual(json.loads(path.read_text()), {"bar_font": "Noto Sans"})
        self.assertEqual(self.library.path.read_bytes(), original)
        self.library.override(ident, {"accent": "#010203"})
        self.assertEqual(json.loads(path.read_text()), {"bar_font": "Noto Sans"})
        with self.assertRaises(ValueError):
            engine.set_bar_font("Bad\nFont")
        self.assertEqual(engine.set_bar_font(""), {"bar_font": ""})
        external = self.home / "outside"
        external.write_text("preserve")
        path.unlink()
        path.symlink_to(external)
        with self.assertRaises(OSError):
            engine.set_bar_font("Noto Sans")
        self.assertEqual(external.read_text(), "preserve")

    def test_stock_overrides_preserve_independent_palettes(self):
        import shutil
        config = self.home / "config"
        (config / "hypr/themes").mkdir(parents=True)
        (config / "foot/themes").mkdir(parents=True)
        for rel in ("hypr/themes/iron_forge", "foot/themes/iron_forge.ini"):
            shutil.copy2(ROOT / "config" / rel, config / rel)
        source = config / "hypr/themes/iron_forge"
        original = source.read_bytes()
        base = engine.stock_render("iron_forge", {})
        self.assertNotEqual(base[0]["background"], "#" + base[2]["background"])
        changes = {"shell.background": "#123456", "foot.regular1": "#aabbcc",
                   "border.active": "#112233"}
        self.library.mutate(lambda data: self.library.stock_edit(data, "iron_forge", changes))
        stored = engine.stock_overrides(self.library.load(), "iron_forge")
        shell, borders, foot, micro = engine.stock_render("iron_forge", stored)
        self.assertEqual(shell["background"], "#123456")
        self.assertEqual(foot["background"], base[2]["background"])
        self.assertEqual(foot["regular1"], "aabbcc")
        self.assertEqual(borders["active"], "112233" + base[1]["active"][6:])
        self.assertEqual(micro, base[3])
        self.assertEqual(source.read_bytes(), original)
        before_preview = self.library.path.read_bytes()
        preview = engine.preview_bundle(self.library, "iron_forge", {"foot.regular1": "#123abc"})
        self.assertEqual(preview["foot"]["regular1"], "123abc")
        self.assertEqual(preview["palette"]["background"], "#123456")
        self.assertEqual(preview["borders"]["active"], borders["active"])
        self.assertEqual(self.library.path.read_bytes(), before_preview)
        item = self.library.installed_catalog([{"name": "iron_forge"}])[0]
        self.assertTrue(item["modified"])
        self.assertEqual(item["colors"]["foot.regular1"], "#aabbcc")
        copy = self.library.duplicate("iron_forge", "Personal Iron", {"foot.regular1": "#123abc"})
        copied = engine.render_item(self.library.item(copy["id"]))
        self.assertEqual(copied["palette"], shell)
        self.assertEqual(copied["borders"], borders)
        self.assertEqual(copied["foot"], dict(foot, regular1="123abc"))
        self.assertEqual(engine.stock_overrides(self.library.load(), "iron_forge"), stored)
        self.library.edit(copy["id"], {"shell.background": "#334455"})
        self.assertEqual(engine.render_item(self.library.item(copy["id"]))["palette"]["background"], "#334455")
        self.assertEqual(engine.stock_render("iron_forge", stored)[0], shell)
        with self.assertRaises(ValueError):
            self.library.mutate(lambda data: self.library.stock_edit(data, "iron_forge", {"font": "#000000"}))
        self.library.mutate(lambda data: self.library.stock_edit(data, "iron_forge", {}, reset=True))
        self.assertEqual(engine.stock_overrides(self.library.load(), "iron_forge"), {})
        self.assertEqual(engine.stock_render("iron_forge", {}), base)

    def test_materialize_and_merged_catalog(self):
        item = self.library.install(entry())
        ident = item["id"]
        self.library.override(ident, {"accent": "#010203"})
        installed = self.library.item(ident)
        stage = self.home / "stage"
        stage.mkdir(mode=0o700)
        engine.materialize(installed, stage)
        bundle = engine.legacy_bundle(installed)
        self.assertEqual((stage / "theme").read_text(), bundle["legacy"])
        self.assertEqual((stage / "foot.ini").read_text(), bundle["foot"])
        self.assertIn('NEW_ACTIVE_BORDER="010203ff"', bundle["legacy"])
        self.assertEqual(len(bundle["foot"].splitlines()), 18)
        with self.assertRaises(FileExistsError):
            engine.materialize(installed, stage)
        stock = [{"name": "carbon_night", "display_name": "Carbon Night"}]
        self.assertEqual([item["name"] for item in self.library.installed_catalog(stock)],
                         [ident, "carbon_night"])
        self.assertEqual(self.library.installed_catalog(stock)[0]["borders"]["active"], "010203ff")
        with self.assertRaises(ValueError):
            self.library.installed_catalog([{"name": ident}])
        self.assertEqual(engine.Library(root=self.home / "absent", create=False).load()["themes"], {})
        self.assertFalse((self.home / "absent").exists())

    def test_failed_mutation_and_symlink_preserve_data(self):
        self.library.install(entry())
        before = self.library.path.read_bytes()
        with self.assertRaises(ValueError):
            self.library.reorder([])
        self.assertEqual(self.library.path.read_bytes(), before)
        target = self.home / "external.json"
        target.write_bytes(before)
        self.library.path.unlink()
        self.library.path.symlink_to(target)
        with self.assertRaises(OSError):
            self.library.install(entry())
        self.assertEqual(target.read_bytes(), before)

    def test_installed_registry_preview_matches_browse_and_is_read_only(self):
        ident = self.library.install(entry())["id"]
        document = {"schema_version": 1, "themes": [
            {"slug": "example", "name": "Example", "repo": REPO,
             "commit": SHA, "colors": COLORS, "preview": "file:///etc/passwd"}]}
        with patch.object(engine, "fetch", return_value=json.dumps(document).encode()):
            catalog = engine.cached_catalog(True)
        expected = engine.picker_entry(catalog[0])["preview"]
        self.assertEqual(expected, "https://cdn.themes.omarchy.org/v1/previews/example/" + SHA + "/480.webp")
        before = self.library.path.read_bytes()
        with patch.object(engine, "fetch", side_effect=AssertionError("installed catalog must be offline")):
            self.assertEqual(self.library.installed_catalog([])[0]["preview"], expected)
            self.assertEqual(self.library.path.read_bytes(), before)
            self.assertEqual(engine.picker_entry(dict(entry(), id=ident, preview="file:///etc/passwd"))["preview"], "")
        self.library.remove(ident)
        self.library.install(catalog[0])
        (self.home / "cache/awtarchy/themes/omarchy-v1.json").unlink()
        self.assertEqual(self.library.installed_catalog([])[0]["preview"], expected)
        self.assertEqual(self.library.item(ident)["slug"], "example")
        with self.assertRaises(ValueError):
            engine.registry_preview("../bad", SHA)

    def test_registry_schema_and_offline_cache(self):
        doc = {"schema_version": 1, "themes": [
            {"slug": "example", "name": "Example", "repo": REPO, "commit": SHA,
             "colors": COLORS, "mode": "dark", "preview": {"thumb": "file:///etc/passwd"}},
            {"slug": "bad", "name": "Bad", "repo": "file:///tmp", "commit": SHA, "colors": COLORS}
        ]}
        with patch.object(engine, "fetch", return_value=json.dumps(doc).encode()) as fetch:
            entries = engine.cached_catalog(True)
            self.assertEqual(len(entries), 1)
            self.assertTrue(entries[0]["preview"].startswith("https://cdn.themes.omarchy.org/v1/"))
            fetch.assert_called_once_with(engine.CATALOG_URL, engine.MAX_CATALOG)
        with patch.object(engine, "fetch", side_effect=AssertionError("offline")):
            self.assertEqual(engine.cached_catalog(), entries)
        with patch.object(engine, "fetch", return_value=b'{"schema_version":99}'):
            with self.assertRaises(ValueError):
                engine.cached_catalog(True)
        self.assertEqual(engine.cached_catalog(), entries)

    def test_manual_update_prefers_catalog_and_keeps_url_fallback(self):
        # URL-only themes still refresh their repository explicitly.
        ident = self.library.install(entry())["id"]
        config, state, backend, target = self.session_fixture()
        active = state / "active-theme-umbriel"
        active.write_text(ident + "\n")
        paths = ("umbriel", config, state, backend, active, [target, active])
        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "github_palette", return_value=dict(entry(), commit="b" * 40)) as palette, \
                patch.object(engine, "cached_catalog", side_effect=AssertionError("catalog unused")) as catalog, \
                patch.object(engine, "run_local"):
            self.assertTrue(engine.manual_update(ident, self.library)["updated"])
        palette.assert_called_once_with(REPO)
        catalog.assert_not_called()
        # Registry themes reuse the validated catalog (one CDN request)
        # instead of four GitHub API requests.
        repo = "https://github.com/Example/omarchy-two-theme"
        cat_entry = dict(entry(), id=engine.community_id(repo), source=repo, slug="two")
        installed = self.library.install(cat_entry)
        config, state, backend, target = self.session_fixture()
        active = state / "active-theme-umbriel"
        active.write_text(installed["id"] + "\n")
        paths = ("umbriel", config, state, backend, active, [target, active])
        newer = dict(cat_entry, commit="b" * 40, colors=dict(COLORS, accent="#111111"))
        with patch.object(engine, "session_paths", return_value=paths), \
                patch.object(engine, "cached_catalog", return_value=[newer]) as catalog, \
                patch.object(engine, "github_palette", side_effect=AssertionError("github must not be used")), \
                patch.object(engine, "run_local"):
            result = engine.manual_update(installed["id"], self.library)
        self.assertTrue(result["updated"])
        catalog.assert_called_once_with(True)
        self.assertEqual(self.library.item(installed["id"])["commit"], "b" * 40)

    def test_github_rate_limit_message_gating_and_recovery(self):
        import email.message

        headers = email.message.Message()
        headers["X-RateLimit-Remaining"] = "0"
        headers["X-RateLimit-Reset"] = str(int(time.time()) + 3600)
        limited = urllib.error.HTTPError("https://api.github.com/repos/x/y", 403,
                                         "rate limit exceeded", headers, None)
        self.addCleanup(limited.close)
        calls = []

        class Opener:
            def open(self, request, timeout=None):
                calls.append(request.full_url)
                raise limited

        with patch.object(engine.urllib.request, "build_opener", return_value=Opener()):
            with self.assertRaisesRegex(ValueError, "rate limit"):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
            self.assertEqual(len(calls), 1)
            marker = engine.github_rate_limit_path()
            document = engine.decode_json(engine.read_bytes(marker, 1024))
            self.assertGreater(document["reset"], time.time())
            # Later GitHub requests are gated locally without touching network.
            with self.assertRaisesRegex(ValueError, "paused until"):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
            self.assertEqual(len(calls), 1)
            # The Omarchy CDN is not part of the GitHub rate limit.
            class CdnOpener(Opener):
                def open(self, request, timeout=None):
                    calls.append(request.full_url)

                    class Body:
                        def __enter__(self):
                            return self

                        def __exit__(self, *args):
                            return False

                        def read(self, limit):
                            return b"{}"

                    return Body()

            with patch.object(engine.urllib.request, "build_opener", return_value=CdnOpener()):
                self.assertEqual(engine.fetch(engine.CATALOG_URL, 1024), b"{}")
            self.assertEqual(calls[-1], engine.CATALOG_URL)
        # After the recorded reset passes, requests run again; the marker file
        # is refreshed from the new response headers.
        engine.atomic_json(marker, {"reset": time.time() - 1}, 1024)
        with patch.object(engine.urllib.request, "build_opener", return_value=Opener()):
            with self.assertRaisesRegex(ValueError, "rate limit"):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
            self.assertEqual(len(calls), 3)
        self.assertGreater(engine.decode_json(engine.read_bytes(marker, 1024))["reset"], time.time())
        # Header parsing: Retry-After fallback, no-headers None, remaining-zero default.
        retry = email.message.Message()
        retry["Retry-After"] = "30"
        near = engine.rate_limit_reset(retry)
        self.assertGreater(near, time.time())
        self.assertLess(near, time.time() + 60)
        self.assertIsNone(engine.rate_limit_reset(email.message.Message()))
        exhausted = email.message.Message()
        exhausted["X-RateLimit-Remaining"] = "0"
        self.assertGreater(engine.rate_limit_reset(exhausted), time.time())

    def test_github_rate_limit_classification_only_gates_real_limits(self):
        import email.message

        marker = engine.github_rate_limit_path()
        errors = []

        def error(code, headers):
            exc = urllib.error.HTTPError("https://api.github.com/repos/x/y", code, "denied", headers, None)
            errors.append(exc)
            return exc

        def opener_raising(make, calls):
            class Opener:
                def open(self, request, timeout=None):
                    calls.append(request.full_url)
                    raise make()

            return Opener()

        self.addCleanup(lambda: [exc.close() for exc in errors])
        # An ordinary 403 without rate-limit headers is re-raised unchanged
        # and must not pause later requests.
        calls = []
        with patch.object(engine.urllib.request, "build_opener",
                          return_value=opener_raising(lambda: error(403, email.message.Message()), calls)):
            with self.assertRaises(urllib.error.HTTPError):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
        self.assertEqual(len(calls), 1)
        self.assertFalse(marker.exists())
        # GitHub sends rate-limit headers on every response; a 403 with
        # remaining quota is still an ordinary failure, not a rate limit.
        live = email.message.Message()
        live["X-RateLimit-Remaining"] = "42"
        live["X-RateLimit-Reset"] = str(int(time.time()) + 3600)
        calls = []
        with patch.object(engine.urllib.request, "build_opener",
                          return_value=opener_raising(lambda: error(403, live), calls)):
            with self.assertRaises(urllib.error.HTTPError):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
        self.assertFalse(marker.exists())
        # A 429 always gates; without headers it assumes a one-hour reset.
        calls = []
        with patch.object(engine.urllib.request, "build_opener",
                          return_value=opener_raising(lambda: error(429, email.message.Message()), calls)):
            with self.assertRaisesRegex(ValueError, "paused until"):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
        document = engine.decode_json(engine.read_bytes(marker, 1024))
        self.assertGreater(document["reset"], time.time())
        self.assertLess(document["reset"], time.time() + 3700)
        # A 429 with Retry-After gates at the requested backoff time.
        engine.atomic_json(marker, {"reset": 0}, 1024)
        retry = email.message.Message()
        retry["Retry-After"] = "30"
        calls = []
        with patch.object(engine.urllib.request, "build_opener",
                          return_value=opener_raising(lambda: error(429, retry), calls)):
            with self.assertRaisesRegex(ValueError, "paused until"):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
        document = engine.decode_json(engine.read_bytes(marker, 1024))
        self.assertGreater(document["reset"], time.time())
        self.assertLess(document["reset"], time.time() + 60)
        # While paused, repeated GitHub requests are refused locally.
        calls.clear()
        with self.assertRaisesRegex(ValueError, "paused until"):
            engine.fetch("https://api.github.com/repos/x/y", 1024)
        self.assertEqual(calls, [])
        # When a quota reset and a server backoff both apply, respect both
        # deadlines; the later one wins.
        engine.atomic_json(marker, {"reset": 0}, 1024)
        both = email.message.Message()
        both["X-RateLimit-Remaining"] = "0"
        both["X-RateLimit-Reset"] = str(int(time.time()) + 7200)
        both["Retry-After"] = "30"
        calls = []
        with patch.object(engine.urllib.request, "build_opener",
                          return_value=opener_raising(lambda: error(429, both), calls)):
            with self.assertRaisesRegex(ValueError, "paused until"):
                engine.fetch("https://api.github.com/repos/x/y", 1024)
        document = engine.decode_json(engine.read_bytes(marker, 1024))
        self.assertGreater(document["reset"], time.time() + 7100)
        self.assertLess(document["reset"], time.time() + 7300)

    def test_wallpaper_tree_cache_rejects_duplicate_and_oversize_records(self):
        row = dict(id="b" * 40, name="1.png", kind="png", size=1024)
        valid = {"root": SHA, "candidates": [row, dict(row, id="c" * 40)]}
        self.assertEqual(len(engine.read_tree_cache(valid)["candidates"]), 2)
        # Duplicate ids and aggregates over 48 MiB are unusable, so the
        # gallery re-resolves through the API instead of trusting the cache.
        self.assertIsNone(engine.read_tree_cache(dict(valid, candidates=[row, row])))
        big = dict(row, size=engine.MAX_THEME_IMAGE_BYTES)
        # Exactly 48 MiB stays usable; the next image tips it over.
        self.assertEqual(len(engine.read_tree_cache(
            {"root": SHA, "candidates": [dict(big, id="%040x" % n) for n in range(4)]})["candidates"]), 4)
        self.assertIsNone(engine.read_tree_cache(
            {"root": SHA, "candidates": [dict(big, id="%040x" % n) for n in range(5)]}))

    def test_wallpaper_tampered_tree_cache_is_ignored_and_refetched(self):
        import base64
        raw = b"\x89PNG\r\n\x1a\nfixture"
        blob = engine.git_blob_id(raw)
        backgrounds = "c" * 40
        root = "https://api.github.com/repos/Example/omarchy-example-theme"
        ident = self.library.install(entry())["id"]
        image_root = engine.theme_image_root(self.library, self.library.item(ident))
        duplicate = dict(id=blob, name="1.png", kind="png", size=len(raw))
        engine.atomic_json(image_root / "manifest.json", dict(
            entries=[], warnings=[], complete=False,
            trees=dict(root=SHA, candidates=[duplicate, dict(duplicate)])), engine.MAX_PALETTE)
        calls = []
        replies = {
            root + "/git/trees/" + SHA: {"sha": SHA, "tree": [
                {"path": "backgrounds", "mode": "040000", "type": "tree", "sha": backgrounds}]},
            root + "/git/trees/" + backgrounds: {"sha": backgrounds, "tree": [
                {"path": "1.png", "mode": "100644", "type": "blob", "sha": blob, "size": len(raw)}]},
            root + "/git/blobs/" + blob: {"sha": blob, "size": len(raw), "encoding": "base64",
                                          "content": base64.b64encode(raw).decode()},
        }

        def fetch(url, limit):
            calls.append(url)
            return json.dumps(replies[url]).encode()

        with patch.object(engine, "fetch", side_effect=fetch), \
                patch.object(engine, "validate_theme_image"), \
                patch.object(engine, "apply_wallpaper"):
            result = engine.pinned_theme_images(self.library, ident)
        self.assertTrue(result["complete"])
        self.assertEqual(len(result["assets"]), 1)
        # The duplicate-id cache was ignored: the root tree re-resolved first.
        self.assertEqual(calls[0], root + "/git/trees/" + SHA)

    def test_wallpaper_cached_tree_root_mismatch_is_refetched(self):
        root = "https://api.github.com/repos/Example/omarchy-example-theme"
        ident = self.library.install(entry())["id"]
        image_root = engine.theme_image_root(self.library, self.library.item(ident))
        # A resolution recorded for another revision must not seed this
        # gallery, even when its candidate rows look structurally valid.
        stale = dict(root="b" * 40,
                     candidates=[dict(id="c" * 40, name="1.png", kind="png", size=1024)])
        engine.atomic_json(image_root / "manifest.json", dict(
            entries=[], warnings=[], complete=False, trees=stale), engine.MAX_PALETTE)
        calls = []
        replies = {root + "/git/trees/" + SHA: {"sha": SHA, "tree": []}}

        def fetch(url, limit):
            calls.append(url)
            return json.dumps(replies[url]).encode()

        with patch.object(engine, "fetch", side_effect=fetch):
            result = engine.pinned_theme_images(self.library, ident)
        self.assertTrue(result["complete"])
        # The stale candidates were ignored (no blob fetch for "c" * 40) and
        # the manifest now records the pinned revision's resolution.
        self.assertEqual(calls, [root + "/git/trees/" + SHA])
        self.assertEqual(engine.read_theme_image_manifest(image_root)["trees"]["root"], SHA)

    def test_wallpaper_root_tree_revision_mismatch_is_rejected(self):
        root = "https://api.github.com/repos/Example/omarchy-example-theme"
        ident = self.library.install(entry())["id"]
        replies = {root + "/git/trees/" + SHA: {"sha": "b" * 40, "tree": []}}
        with patch.object(engine, "fetch",
                          side_effect=lambda url, limit: json.dumps(replies[url]).encode()):
            with self.assertRaisesRegex(ValueError, "revision mismatch"):
                engine.pinned_theme_images(self.library, ident)

    def test_wallpaper_retry_reuses_cached_tree_resolution(self):
        import base64
        raw = b"\x89PNG\r\n\x1a\nfixture"
        blob = engine.git_blob_id(raw)
        tree, backgrounds = "b" * 40, "c" * 40
        root = "https://api.github.com/repos/Example/omarchy-example-theme"
        replies = {
            root + "/git/trees/" + SHA: {"sha": SHA, "tree": [
                {"path": "backgrounds", "mode": "040000", "type": "tree", "sha": backgrounds}]},
            root + "/git/trees/" + backgrounds: {"sha": backgrounds, "tree": [
                {"path": "1.png", "mode": "100644", "type": "blob", "sha": blob, "size": len(raw)}]},
            root + "/git/blobs/" + blob: {"sha": blob, "size": len(raw), "encoding": "base64",
                                          "content": base64.b64encode(raw).decode()},
        }
        ident = self.library.install(entry())["id"]
        offline = {"value": True}
        calls = []

        def fetch(url, limit):
            calls.append(url)
            if offline["value"] and url.endswith("/git/blobs/" + blob):
                raise urllib.error.URLError("network unavailable")
            return json.dumps(replies[url]).encode()

        with patch.object(engine, "fetch", side_effect=fetch), \
                patch.object(engine, "validate_theme_image"), \
                patch.object(engine, "apply_wallpaper"):
            first = engine.pinned_theme_images(self.library, ident)
            self.assertFalse(first["complete"])
            self.assertEqual(first["assets"], [])
            self.assertEqual(len(calls), 3)
            # The retry re-resolves nothing: the immutable pinned trees are
            # cached, so only the missing image blob is fetched again.
            offline["value"] = False
            calls.clear()
            second = engine.pinned_theme_images(self.library, ident)
            self.assertTrue(second["complete"])
            self.assertEqual(len(second["assets"]), 1)
            self.assertEqual(calls, [root + "/git/blobs/" + blob])

    def session_fixture(self):
        config = self.home / "config"
        state = self.home / "state/awtarchy"
        state.mkdir(parents=True, exist_ok=True)
        config.mkdir(exist_ok=True)
        backend = config / "backend.sh"
        backend.write_text("#!/bin/bash\n")
        target = config / "appearance.json"
        target.write_text("old palette")
        return config, state, backend, target

    def test_catalog_installs_survive_exhausted_github_quota(self):
        # Issue #66: three sequential catalog installs plus an offline apply
        # must not touch the GitHub API even when quota is already exhausted.
        repos = ["https://github.com/Example/omarchy-one-theme",
                 "https://github.com/Example/omarchy-two-theme",
                 "https://github.com/Example/omarchy-three-theme"]
        doc = {"schema_version": 1, "themes": [
            {"slug": "one-" + str(index), "name": "One " + str(index), "repo": repo,
             "commit": "1" * 40 if index == 0 else "9" * 40, "colors": COLORS, "mode": "dark"}
            for index, repo in enumerate(repos)]}
        github_calls = []

        def fetch(url, limit):
            if url.startswith("https://api.github.com/"):
                github_calls.append(url)
                headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(time.time()) + 3600)}
                raise urllib.error.HTTPError(url, 403, "rate limit exceeded", headers, None)
            self.assertEqual(url, engine.CATALOG_URL)
            return json.dumps(doc).encode()

        with patch.object(engine, "fetch", side_effect=fetch):
            entries = engine.cached_catalog(True)
            self.assertEqual([item["id"] for item in entries], [engine.community_id(r) for r in repos])
            for item in entries:
                self.library.install(item)
            # The installed registry and the catalog stay usable with no network.
            self.assertEqual(len(self.library.installed_catalog([])), 3)
            self.assertEqual([item["id"] for item in engine.cached_catalog()],
                             [item["id"] for item in entries])
            # Session apply of an installed theme is local-only.
            config, state, backend, target = self.session_fixture()
            active = state / "active-theme-umbriel"
            active.write_text(entries[0]["id"] + "\n")
            paths = ("umbriel", config, state, backend, active, [target, active])
            with patch.object(engine, "session_paths", return_value=paths), \
                    patch.object(engine, "run_local") as run:
                result = engine.apply_session(entries[0]["id"], self.library)
            self.assertEqual(run.call_count, 1)
        self.assertEqual(github_calls, [])

    def test_url_fetch_pins_regular_palette_and_never_runs_code(self):
        import base64
        import hashlib
        raw = ("\n".join(f'{k} = "{v}"' for k, v in COLORS.items()) + '\nignored = "touch /tmp/evil"\n').encode()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        tree_sha = "b" * 40
        replies = [
            {"default_branch": "main"},
            {"sha": SHA, "commit": {"tree": {"sha": tree_sha}}},
            {"type": "file", "encoding": "base64", "size": len(raw),
             "content": base64.b64encode(raw).decode()},
            {"tree": [{"path": "colors.toml", "type": "blob", "mode": "100644", "sha": blob}]},
        ]
        with patch.object(engine, "fetch", side_effect=[json.dumps(x).encode() for x in replies]) as fetch:
            result = engine.github_palette(REPO)
            self.assertEqual(result["commit"], SHA)
            self.assertNotIn("ignored", result["colors"])
            self.assertIn("/contents/colors.toml?ref=" + SHA, fetch.call_args_list[2].args[0])
        replies[-1]["tree"][0]["mode"] = "120000"
        with patch.object(engine, "fetch", side_effect=[json.dumps(x).encode() for x in replies]):
            with self.assertRaises(ValueError):
                engine.github_palette(REPO)


if __name__ == "__main__":
    unittest.main()
