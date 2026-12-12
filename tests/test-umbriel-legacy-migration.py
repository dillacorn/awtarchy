#!/usr/bin/env python3
"""Exercise one-time migration of a managed Umbriel trial without losing custom files."""
from __future__ import annotations
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("umbriel_sync_legacy", ROOT / "compositors/umbriel/sync.py")
sync = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync)

with tempfile.TemporaryDirectory(prefix="umbriel-release-migration-") as temp:
    home = Path(temp) / "home"
    home.mkdir()
    with patch.object(sync.os, "geteuid", return_value=1000) if os.geteuid() == 0 else patch.object(sync.os, "geteuid", wraps=os.geteuid):
        # Establish the actual managed structure and its hashes first.
        sync.reconcile(ROOT, home, "apply")
        new_dir = home / ".config/umbriel/awtarchy"
        old_dir = home / ".config/umbriel/awtarchy-trial"
        new_state = home / ".local/state/awtarchy/umbriel-managed-baseline.json"
        old_state = home / ".local/state/awtarchy/umbriel-trial-baseline.json"
        native = home / ".config/umbriel/config.toml"
        original_hashes = json.loads(new_state.read_text())["hashes"]
        new_dir.rename(old_dir)
        native.write_bytes(native.read_bytes().replace(b"awtarchy/", b"awtarchy-trial/"))
        legacy_hashes = {}
        for key, value in original_hashes.items():
            legacy_hashes[key.replace(".config/umbriel/awtarchy/", ".config/umbriel/awtarchy-trial/")] = value
        legacy_hashes[".config/umbriel/config.toml"] = hashlib.sha256(native.read_bytes()).hexdigest()
        for file in old_dir.iterdir():
            if file.suffix != ".mp3" and file.is_file():
                data = file.read_bytes()
                changed = data.replace(b"umbriel/awtarchy", b"umbriel/awtarchy-trial")
                if changed != data:
                    file.write_bytes(changed)
                    rel = str(file.relative_to(home))
                    legacy_hashes[rel] = hashlib.sha256(changed).hexdigest()
        old_state.write_text(json.dumps({"version": 1, "hashes": legacy_hashes}))
        new_state.unlink()
        # Customized legacy script must be copied but not added to a managed baseline.
        edited = old_dir / "scripts/awtwall.sh"
        edited.write_bytes(edited.read_bytes() + b"\n# PERSONAL EDIT\n")
        sync.reconcile(ROOT, home, "preview")
        assert not new_dir.exists() and not new_state.exists()
        sync.reconcile(ROOT, home, "apply")
        assert native.read_bytes() == (ROOT / "compositors/umbriel/native-config.toml").read_bytes()
        assert (new_dir / "scripts/awtwall.sh").read_bytes().endswith(b"# PERSONAL EDIT\n")
        assert edited.read_bytes().endswith(b"# PERSONAL EDIT\n")
        assert old_dir.is_dir() and old_state.is_file()
        baseline = json.loads(new_state.read_text())["hashes"]
        assert ".config/umbriel/awtarchy/scripts/awtwall.sh" not in baseline
        tty = home / ".local/bin/umbriel"
        assert tty.read_bytes() == (ROOT / "compositors/umbriel/tty-launch.sh").read_bytes()
        assert tty.stat().st_mode & stat.S_IXUSR
        # Repeat after adoption; stale old personalization cannot override active files.
        sync.reconcile(ROOT, home, "apply")
        assert (new_dir / "scripts/awtwall.sh").read_bytes().endswith(b"# PERSONAL EDIT\n")

# Reconcile a pre-#354 flat Umbriel install into config/ without dropping
# monitor state, edited capture rules, themes, or personal display overrides.
with tempfile.TemporaryDirectory(prefix="umbriel-config-layout-") as temp:
    home = Path(temp) / "home"
    home.mkdir()
    with patch.object(sync.os, "geteuid", return_value=1000) if os.geteuid() == 0 else patch.object(sync.os, "geteuid", wraps=os.geteuid):
        sync.reconcile(ROOT, home, "apply")
        native = home / ".config/umbriel/config.toml"
        config_root = home / ".config/umbriel/awtarchy"
        structured = config_root / "config"
        state = home / ".local/state/awtarchy/umbriel-managed-baseline.json"
        hashes = json.loads(state.read_text())["hashes"]
        # The historical flat layout predates the game cursor preference.
        # Recreate that absence instead of inventing a historical flat rule.
        game_rules = structured / "game-cursor-rules.toml"
        game_default = game_rules.read_bytes()
        assert game_default == b"# Awtarchy game cursor lock: disabled.\n"
        game_helper = config_root / "scripts/game-cursor-lock.py"
        # Shader presets and desktop tools were introduced after the flat
        # layout. Model their absence, not an invented legacy installation.
        shaders = [structured / f"vibrance-{index}.glsl" for index in range(1, 10)]
        desktop_tools = config_root / "scripts/desktop-tools.py"
        for new_file in (game_rules, game_helper, desktop_tools, *shaders):
            hashes.pop(str(new_file.relative_to(home)))
            new_file.unlink()
        native.write_bytes(native.read_bytes().replace(
            b'  "awtarchy/config/game-cursor-rules.toml",\n', b""))
        names = ("config.toml", "theme.toml", "display.toml",
                 "capture-rules.toml", "floating-rules.toml")
        for name in names:
            recent = structured / name
            former = config_root / name
            body = recent.read_bytes()
            former.write_bytes(body)
            hashes[str(former.relative_to(home))] = hashlib.sha256(body).hexdigest()
            hashes.pop(str(recent.relative_to(home)), None)
            recent.unlink()
        structured.rmdir()
        scripts_dir = config_root / "scripts"
        old_scripts = {}
        for recent in scripts_dir.iterdir():
            if not recent.is_file():
                raise AssertionError("Unexpected staged legacy script type")
            former = config_root / recent.name
            original = recent.read_bytes()
            former.write_bytes(original)
            old_scripts[recent.name] = original
            hashes[str(former.relative_to(home))] = hashlib.sha256(original).hexdigest()
            hashes.pop(str(recent.relative_to(home)), None)
            recent.unlink()
        scripts_dir.rmdir()
        script_edit = config_root / "awtwall.sh"
        script_edit.write_bytes(script_edit.read_bytes() + b"\n# personalized awtwall\n")
        native.write_bytes(native.read_bytes().replace(
            b"awtarchy/config/", b"awtarchy/"))
        hashes[str(native.relative_to(home))] = hashlib.sha256(native.read_bytes()).hexdigest()
        # Personalized old config must not become a regenerated source file.
        custom = config_root / "config.toml"
        custom.write_bytes(custom.read_bytes() + b"\n# custom user preference\n")
        old_display = config_root / "display.toml"
        old_display.write_text('[output."DP-1"]\nscale = 1.25\n')
        old_capture = config_root / "capture-rules.toml"
        old_capture.write_bytes(old_capture.read_bytes() + b"\n# custom capture policy\n")
        old_settings = config_root / "display-settings.toml"
        old_settings.write_text('[output."DP-1"]\nscale = 1.5\n')
        state.write_text(json.dumps({"version": 1, "hashes": hashes}))
        original_files = {name: (config_root / name).read_bytes()
                          for name in names}
        original_settings = old_settings.read_bytes()

        sync.reconcile(ROOT, home, "preview")
        assert not structured.exists(), "Preview changed user filesystem"
        assert not scripts_dir.exists(), "Preview changed user scripts"
        sync.reconcile(ROOT, home, "apply")
        assert native.read_bytes() == (ROOT / "compositors/umbriel/native-config.toml").read_bytes()
        assert (structured / "config.toml").read_bytes() == original_files["config.toml"]
        assert (structured / "display.toml").read_bytes() == original_files["display.toml"]
        assert (structured / "capture-rules.toml").read_bytes() == original_files["capture-rules.toml"]
        assert (structured / "display-settings.toml").read_bytes() == original_settings
        for name in names:
            assert (config_root / name).read_bytes() == original_files[name]
        assert old_settings.read_bytes() == original_settings
        assert (scripts_dir / "awtwall.sh").read_bytes().endswith(
            b"# personalized awtwall\n")
        for name, old_bytes in old_scripts.items():
            assert (config_root / name).read_bytes() == (
                old_bytes + (b"\n# personalized awtwall\n"
                             if name == "awtwall.sh" else b""))
        # Older profiles receive the disabled default; explicit opt-in and
        # subsequent opt-out must both survive ordinary updates.
        assert game_rules.read_bytes() == game_default
        assert game_helper.is_file()
        assert desktop_tools.read_bytes() == (ROOT / "compositors/desktop-tools.py").read_bytes()
        for shader in shaders:
            assert shader.read_bytes() == (ROOT / "compositors/umbriel" / shader.name).read_bytes()
            assert not (config_root / shader.name).exists()
        assert not (config_root / desktop_tools.name).exists()
        cursor_spec = importlib.util.spec_from_file_location("legacy_cursor_lock", game_helper)
        cursor = importlib.util.module_from_spec(cursor_spec)
        cursor_spec.loader.exec_module(cursor)
        game_rules.write_bytes(cursor.ON)
        sync.reconcile(ROOT, home, "apply")
        assert game_rules.read_bytes() == cursor.ON
        game_rules.write_bytes(cursor.OFF)
        sync.reconcile(ROOT, home, "apply")
        assert game_rules.read_bytes() == cursor.OFF
        assert (structured / "config.toml").read_bytes() == original_files["config.toml"]
        assert (structured / "display.toml").read_bytes() == original_files["display.toml"]
        assert (structured / "capture-rules.toml").read_bytes() == original_files["capture-rules.toml"]

# The earliest trial placed scripts directly in awtarchy-trial/, not in
# awtarchy-trial/scripts/. An organized-only migration silently drops edits.
# Recover only baseline-tracked custom scripts and keep flat originals intact.
with tempfile.TemporaryDirectory(prefix="umbriel-flat-trial-upgrade-") as temp:
    home = Path(temp) / "home"
    home.mkdir()
    with patch.object(sync.os, "geteuid", return_value=1000) if os.geteuid() == 0 else patch.object(sync.os, "geteuid", wraps=os.geteuid):
        sync.reconcile(ROOT, home, "apply")
        structured = home / ".config/umbriel/awtarchy"
        legacy = home / ".config/umbriel/awtarchy-trial"
        current_state = home / ".local/state/awtarchy/umbriel-managed-baseline.json"
        legacy_state = home / ".local/state/awtarchy/umbriel-trial-baseline.json"
        native = home / ".config/umbriel/config.toml"
        hashes = json.loads(current_state.read_text())["hashes"]
        structured.rename(legacy)
        native.write_bytes(native.read_bytes().replace(
            b"awtarchy/", b"awtarchy-trial/"))
        recorded = {
            key.replace(".config/umbriel/awtarchy/",
                        ".config/umbriel/awtarchy-trial/"): value
            for key, value in hashes.items()
        }
        recorded[str(native.relative_to(home))] = hashlib.sha256(
            native.read_bytes()).hexdigest()
        nested = legacy / "scripts/awtwall.sh"
        flat = legacy / "awtwall.sh"
        original_script = nested.read_bytes()
        nested.rename(flat)
        recorded.pop(str(nested.relative_to(home)))
        recorded[str(flat.relative_to(home))] = hashlib.sha256(
            original_script).hexdigest()
        edited = original_script + b"\n# Personal wallpaper launcher edit\n"
        flat.write_bytes(edited)
        legacy_state.write_text(json.dumps({"version": 1, "hashes": recorded}))
        current_state.unlink()

        # Conflicting flat and organized trial script locations are ambiguous.
        nested.write_bytes(original_script)
        try:
            sync.reconcile(ROOT, home, "preview")
        except ValueError as error:
            assert "Ambiguous legacy Umbriel script locations" in str(error)
        else:
            raise AssertionError("Ambiguous legacy scripts were silently chosen")
        nested.unlink()

        sync.reconcile(ROOT, home, "preview")
        assert not structured.exists() and not current_state.exists()
        sync.reconcile(ROOT, home, "apply")
        active = structured / "scripts/awtwall.sh"
        assert active.read_bytes() == edited
        assert flat.read_bytes() == edited
        assert ".config/umbriel/awtarchy/scripts/awtwall.sh" not in (
            json.loads(current_state.read_text())["hashes"])
        sync.reconcile(ROOT, home, "apply")
        assert active.read_bytes() == edited

        # Untracked flat user files remain where they were, rather than
        # becoming executable session scripts on a new installation.
        current_state.unlink()
        active.unlink()
        recorded.pop(str(flat.relative_to(home)))
        legacy_state.write_text(json.dumps({"version": 1, "hashes": recorded}))
        sync.reconcile(ROOT, home, "apply")
        assert active.read_bytes() != edited
        assert flat.read_bytes() == edited

print("PASS: Umbriel release migration preserves legacy personal files, native config and TTY permissions")
