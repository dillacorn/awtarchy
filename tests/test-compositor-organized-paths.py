#!/usr/bin/env python3
"""The installed native config, launchers and portal all use organized paths.

Only legacy migration/fallback code may refer to old awtarchy-trial files.
This is static path-contract validation; Sway config execution is checked by
validate-swaywm-trial.yml against its real installed include layout.
"""
from pathlib import Path
import re
import shlex
import tomllib

ROOT = Path(__file__).resolve().parents[1]
SWAY = ROOT / "compositors/sway"
UMBRIEL = ROOT / "compositors/umbriel"

def read(path):
    return path.read_text(encoding="utf-8")

setup = read(SWAY / "setup.sh")
sway_config = read(SWAY / "config")
native_sway = read(SWAY / "native-config")
sync = read(SWAY / "sync.py")
assert "include awtarchy/config/config" in native_sway
assert 'set $trial $HOME/.config/sway/awtarchy/scripts' in sway_config
assert "include ../workspaces" in sway_config
assert 'b"include ../../workspaces"' in sync
assert 'home / ".config/sway/awtarchy/config/config"' in sync
assert 'home / ".config/sway/awtarchy/config/outputs"' in sync
assert 'home / ".config/sway/awtarchy/assets/awtarchy-login.mp3"' in sync

source_manifest = re.search(r"^sources=\(([^)]*)\)$", setup, re.M)
ddc_manifest = re.search(r"^ddc_sources=\(([^)]*)\)$", setup, re.M)
assert source_manifest and ddc_manifest, "Sway setup inventory changed"
native_sources = set(shlex.split(source_manifest.group(1)))
ddc_sources = set(shlex.split(ddc_manifest.group(1)))
shared_sources = {"cursor_common.py", "portal_session.py", "desktop-tools.py"}
assert shared_sources <= native_sources
assert not native_sources & ddc_sources
available = native_sources | ddc_sources | {"quickshell.sh"}
native_calls = set(re.findall(r"\$trial/([a-zA-Z0-9_-]+\.(?:sh|py))", sway_config))
assert native_calls <= available, sorted(native_calls - available)
for name in native_calls - {"quickshell.sh"}:
    source_dir = (SWAY.parent if name in shared_sources else
                  ROOT / "config/hypr/scripts" if name in ddc_sources else SWAY)
    source = source_dir / name
    assert source.is_file() and not source.is_symlink(), str(source)
assert "awtarchy-trial/" not in sway_config, "Active Sway keybinds call retired paths"

picker_conf = read(SWAY / "screencast-chooser.conf")
picker_qml = read(SWAY / "ScreenSharePicker.qml")
portal = "/sway/awtarchy/scripts/portal-chooser.py"
assert portal in picker_conf and portal in picker_qml
assert "/sway/awtarchy-trial/" not in picker_conf + picker_qml
assert "portal-chooser.py" in available
assert ".config/sway/awtarchy/scripts" in sync
assert ".config/xdg-desktop-portal-wlr/sway" in sync

native_umbriel = tomllib.loads(read(UMBRIEL / "native-config.toml"))
for name in native_umbriel["include"]["files"]:
    assert name.startswith("awtarchy/config/"), name
    assert name.endswith(".toml"), name
assert native_umbriel["include"]["optional"]["files"] == [
    "awtarchy/config/display-settings.toml"]
assert 'target_scripts = ' in read(UMBRIEL / "sync.py")
assert 'target_config = ' in read(UMBRIEL / "sync.py")

sound = read(ROOT / "config/quickshell/awtarchy/ScreenshotSoundSettings.qml")
assert '"/awtarchy/scripts/screenshot_sound.sh"' in sound
assert "/sway/awtarchy-trial/" not in sound
assert "/hypr/scripts/screenshot_sound.sh" not in sound
brightness = read(ROOT / "config/hypr/scripts/ddc_brightness.sh")
assert "/sway/awtarchy/scripts/quickshell.sh" in brightness
assert "/sway/awtarchy-trial/quickshell.sh" not in brightness

installer = read(ROOT / "awtarchy-install.sh")
assert installer.count("/sway/awtarchy/config/config") >= 3, (
    "Installer readiness/preflight still expects only old Sway layout")
assert installer.count("/sway/awtarchy-trial/config") >= 3, (
    "Installer dropped previously installed Sway compatibility")
profile = read(ROOT / "bash_profile")
assert "/sway/awtarchy/config/config" in profile
assert "/sway/awtarchy-trial/config" in profile

# Keep the published parity inventory aligned with the real native
# Umbriel renderer and include order. Static contract only; privacy pixels
# still require actual screenshot and portal/OBS validation.
parity = read(ROOT / "compositors/COMPOSITOR_PARITY.md")
umbriel_renderer = read(UMBRIEL / "render-quickshell.py")
umbriel_capture = read(UMBRIEL / "capture-flyouts.py")
assert "capture.restore_capture_ui(" in umbriel_renderer
assert "capture.render_floating(" in umbriel_renderer
assert "block_capture" in read(UMBRIEL / "config.toml")
assert "migrated.toml" not in str(native_umbriel["include"]["files"])
assert "Functional independent persisted eyes restored on converted XDG flyout windows" in parity
assert "actual screenshot/OBS/portal privacy requires live verification" in parity
assert "Umbriel's `migrated.toml` is read AFTER" not in parity
assert "protected Quickshell" in parity and "fail-closed" in parity
assert "Umbriel XDG flyout rendering" in umbriel_capture

print("PASS: native Sway/Umbriel entrypoints and installed helper paths are organized")
