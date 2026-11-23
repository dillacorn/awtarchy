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
    assert "vrr" not in data["output"]["DP-1"], "Source VRR must not bypass Umbriel capability checks"
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Umbriel"}), patch.object(
            module, "live_umbriel_output_features",
            return_value=({}, {"DP-1"})):
        verified_raw, verified_report = module.migrate(home, "hyprland", connected)
    verified = tomllib.loads(verified_raw.decode())["output"]["DP-1"]
    assert verified["vrr"] == "always", verified
    assert verified_report["vrr_capable"] == ["DP-1"]
    assert data["output"]["DP-1"]["workspaces"] == [str(i) for i in range(1, 11)]
    assert "DP-2" not in data["output"]
    assert "hyprctl" not in raw.decode()
    sway = home / ".config/sway/awtarchy-trial"
    sway.mkdir(parents=True)
    (sway / "outputs").write_text(
        "output DP-1 mode 1920x1080@144Hz position 0 0 scale 1\n"
        "output DP-1 adaptive_sync on\n"
        "output DP-1 transform 270\n")
    (sway / "config").write_text("bindsym Mod1+h kill\n")
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected=connected)
    data = tomllib.loads(raw.decode())
    assert report["source"] == "sway"
    assert data["output"]["DP-1"]["mode"] == "1920x1080@144"
    assert data["output"]["DP-1"]["transform"] == "270"
    assert "keybinds" not in data
    assert b"window-close" not in raw
    # nwg-displays writes the active native Sway output include, not the
    # old awtarchy-trial/outputs file. That newer layout takes precedence.
    current_sway = home / ".config/sway/outputs"
    current_sway.write_text(
        'output "DP-1" {\n'
        "    mode 2560x1440@165.002Hz\n"
        "    pos 1920 0\n"
        "    transform 90\n"
        "    scale 1.5\n"
        "    scale_filter smart\n"
        "    adaptive_sync off\n"
        "    dpms on\n"
        "}\n"
        'output "DP-2" {\n'
        "    mode 3840x2160@60Hz\n"
        "    pos 0 0\n"
        "    scale 1\n"
        "}\n"
    )
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected=connected)
    current = tomllib.loads(raw.decode())["output"]["DP-1"]
    assert current["mode"] == "2560x1440@165.002", current
    assert current["position"] == [1920, 0], current
    assert current["transform"] == "90", current
    assert current["scale"] == 1.0  # Sway DPI is never inherited as Umbriel DPI.
    assert "vrr" not in current  # Native Sway explicitly turned VRR off.
    assert report["outputs"] == 1
    assert "DP-2" not in tomllib.loads(raw.decode())["output"]

    # A newly organized Sway output include is newer than the retired
    # awtarchy-trial and generic saved-output files. Never apply stale modes
    # after migrating to the native config/ folder.
    organized = home / ".config/sway/awtarchy/config"
    organized.mkdir(parents=True)
    (organized / "config").write_text("# Awtarchy Sway native profile\n")
    new_outputs = organized / "outputs"
    new_outputs.write_text(
        'output "DP-1" {\n'
        '    mode 1920x1080@180Hz\n'
        '    pos 0 0\n'
        '    scale 1\n'
        '}\n')
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected=connected)
    assert report["outputs"] == 1
    assert tomllib.loads(raw.decode())["output"]["DP-1"]["mode"] == "1920x1080@180"
    external_new = home / "untrusted-modern-output"
    external_new.write_text('output "DP-1" disable\n')
    new_outputs.unlink()
    new_outputs.symlink_to(external_new)
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected=connected)
    assert report["outputs"] == 0, "Linked latest output file must not fall back"
    assert external_new.read_text() == 'output "DP-1" disable\n'
    new_outputs.unlink()
    (organized / "config").unlink()
    organized.rmdir()

    # Sway-disabled physical connectors must retain safe, enabled Umbriel
    # defaults rather than inheriting source-compositor disable policy.
    current_sway.write_text(
        'output "DP-1" disable\n'
        'output "DP-2" {\n'
        "    mode 3840x2160@60Hz\n"
        "    pos 0 0\n"
        "    scale 1\n"
        "}\n"
    )
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected={"DP-1", "DP-2"})
    converted = tomllib.loads(raw.decode())["output"]
    assert converted["DP-1"].get("enabled") is not False, converted
    assert "mode" not in converted["DP-1"]
    assert converted["DP-1"]["workspaces"] == [str(i) for i in range(1, 11)]
    assert converted["DP-2"]["mode"] == "3840x2160@60", converted
    assert converted["DP-2"]["workspaces"] == "dynamic"
    assert report["workspace_home"] == "DP-1"

    # A saved source that disabled all outputs must never leave Umbriel
    # without a display, and must not contribute unsupported output modes.
    current_sway.write_text('output "DP-1" disable\n'
                            'output "DP-2" disable\n')
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected={"DP-1", "DP-2"})
    assert report["outputs"] == 0
    for item in tomllib.loads(raw.decode())["output"].values():
        assert item.get("enabled") is not False
        assert "mode" not in item

    # Unsupported current Sway syntax is ambiguous: never fall back to an
    # older trial display layout and incorrectly apply stale monitor modes.
    current_sway.write_text("output DP-1 mode 2560x1440@165Hz\n")
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected=connected)
    assert report["outputs"] == 0
    assert "mode" not in tomllib.loads(raw.decode())["output"]["DP-1"]

    # A linked native output file is not eligible for display import.
    current_sway.unlink()
    external = home / "custom-output-config"
    external.write_text("output DP-1 mode 2560x1440@180Hz position 0 0 scale 1\n")
    current_sway.symlink_to(external)
    with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway"}):
        raw, report = module.migrate(home, connected=connected)
    assert report["outputs"] == 0
    assert external.read_text().startswith("output DP-1")
    current_sway.unlink()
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
    # Literal Hyprland source declarations are not last-wins. Conflicting
    # connected modes refuse the entire source, including its VRR policy.
    original_hypr = hypr.read_text()
    hypr.write_text(
        'hl.monitor({ output = "DP-1", mode = "1920x1080@144", position = "0x0", scale = 1 })\\n'.replace("\\n", "\n")
        + 'hl.monitor({ output = "DP-1", mode = "2560x1440@165", position = "0x0", scale = 1 })\\n'.replace("\\n", "\n")
    )
    assert module.hypr_outputs(home, connected) == {}, "Duplicate connected output was imported"
    hypr.write_text(original_hypr)

    # Canonical saved Hyprmoncfg profiles may contain a physically connected
    # but disabled output. Its display-disable policy is not Umbriel state.
    profiles = home / ".config/hyprmoncfg/profiles"
    profiles.mkdir(parents=True)
    candidate = {
        "outputs": [
            {"name": "DP-1", "enabled": True, "mode": "1920x1080@144",
             "x": 0, "y": 0, "scale": 1, "transform": 0, "vrr": 0},
            {"name": "DP-2", "enabled": False},
        ],
    }
    (profiles / "saved.json").write_text(json.dumps(candidate))
    saved_displays = module.saved_hyprmoncfg_outputs(home, {"DP-1", "DP-2"})
    assert set(saved_displays) == {"DP-1"}, saved_displays
    assert saved_displays["DP-1"]["mode"] == "1920x1080@144"
    assert not any(value.get("enabled") is False for value in saved_displays.values())
    candidate["outputs"][0]["enabled"] = False
    (profiles / "saved.json").write_text(json.dumps(candidate))
    assert module.saved_hyprmoncfg_outputs(home, {"DP-1", "DP-2"}) == {}

    # No source display and no previous compositor means native defaults.
    with tempfile.TemporaryDirectory() as empty:
        raw, report = module.migrate(Path(empty), connected=set())
    assert report["outputs"] == 0
    assert "keybinds" not in tomllib.loads(raw.decode())

print("PASS: verified first-install display-only import without binding translation")
