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
        # A second run uses the organized profile and retains personalized data.
        sync.reconcile(ROOT, home, "apply")
        assert (structured / "config.toml").read_bytes() == original_files["config.toml"]
        assert (structured / "display.toml").read_bytes() == original_files["display.toml"]
        assert (structured / "capture-rules.toml").read_bytes() == original_files["capture-rules.toml"]

print("PASS: Umbriel release migration preserves legacy personal files, native config and TTY permissions")
