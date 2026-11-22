#!/usr/bin/env python3
"""Display-only Umbriel import regression; no cross-WM keybind translation."""
from pathlib import Path
import importlib.util
import json
import os
import tempfile
import tomllib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "awtarchy_umbriel_display_migration", ROOT / "compositors/umbriel/migrate.py")
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)

with tempfile.TemporaryDirectory(prefix="awtarchy-display-import-") as d:
    home = Path(d)
    hypr = home / ".config/hypr/hyprland.lua"
    hypr.parent.mkdir(parents=True)
    hypr.write_text(
        'hl.monitor({ output = "DP-1", mode = "1920x1080@240.001", position = "0x0", scale = 1.25, vrr = 1 })\n'
        'hl.bind("ALT + H", hl.dsp.window.close(), {})\n'
        'hl.bind("SUPER + ALT + F12", hl.dsp.exec_cmd("danger"), {})\n')
    connected = {"DP-1"}
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Umbriel"}):
        raw, report = module.migrate(home, "hyprland", connected)
    data = tomllib.loads(raw.decode())
    assert report["outputs"] == 1 and report["keybinds"] == 0, report
    assert "keybinds" not in data
    assert "window-close" not in raw.decode() and "danger" not in raw.decode()
    assert data["output"]["DP-1"]["mode"] == "1920x1080@240.001"
    assert data["output"]["DP-1"]["scale"] == 1.0  # Not a portable DPI setting.
    assert data["output"]["DP-1"]["vrr"] == "always"
    assert data["output"]["DP-1"]["workspaces"] == [str(i) for i in range(1, 11)]
    assert "DP-2" not in data["output"]
    assert "hyprctl" not in raw.decode()
    sway = home / ".config/sway/awtarchy-trial"
    sway.mkdir(parents=True)
    (sway / "outputs").write_text(
        "output DP-1 mode 1920x1080@144Hz position 0 0 scale 1\n"
        "output DP-1 adaptive_sync on\n")
    (sway / "config").write_text("bindsym Mod1+h kill\n")
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected=connected)
    data = tomllib.loads(raw.decode())
    assert report["source"] == "sway"
    assert data["output"]["DP-1"]["mode"] == "1920x1080@144"
    assert "keybinds" not in data
    assert b"window-close" not in raw
    # The reported last desktop selects a display source only.
    marker = home / ".local/state/awtarchy/last-compositor"
    marker.parent.mkdir(parents=True)
    marker.write_text("sway\n")
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Umbriel"}):
        raw, report = module.migrate(home, connected=connected)
    assert report["source"] == "sway"
    assert "keybinds" not in tomllib.loads(raw.decode())
    # With both saved compositors and no last-session marker, there is no
    # safe automatic source choice. Keep native output defaults instead.
    marker.unlink()
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Umbriel"}):
        raw, report = module.migrate(home, connected=connected)
    assert report["source"] == "none" and report["outputs"] == 0
    assert "keybinds" not in tomllib.loads(raw.decode())
    assert "mode" not in tomllib.loads(raw.decode())["output"]["DP-1"]
    # A single saved compositor remains a valid unattended source.
    (sway / "config").unlink()
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Umbriel"}):
        raw, report = module.migrate(home, connected=connected)
    assert report["source"] == "hyprland"
    assert tomllib.loads(raw.decode())["output"]["DP-1"]["mode"] == "1920x1080@240.001"
    # No source display and no previous compositor means native defaults.
    with tempfile.TemporaryDirectory() as empty:
        raw, report = module.migrate(Path(empty), connected=set())
    assert report["outputs"] == 0
    assert "keybinds" not in tomllib.loads(raw.decode())

print("PASS: verified first-install display-only import without binding translation")
