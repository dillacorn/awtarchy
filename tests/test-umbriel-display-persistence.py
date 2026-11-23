#!/usr/bin/env python3
"""Umbriel wdisplays persistence regression tests (offline, no compositor)."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
import tomllib

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compositors/umbriel/display-settings.py"
spec = importlib.util.spec_from_file_location("umbriel_display_settings", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def output(name, *, enabled=True, scale=1, x=0, hz=60000, adaptive=False):
    return {"name": name, "enabled": enabled, "scale": scale,
            "position": {"x": x, "y": 0}, "transform": "normal",
            "adaptive_sync": adaptive,
            "modes": [{"width": 1920, "height": 1080, "refresh_mhz": hz,
                       "current": True}]}


with patch.object(mod, "command", return_value=json.dumps([
        output("DP-1"), output("DP-3", hz=143997), output("HDMI-A-1", enabled=False)])):
    base = mod.snapshot()
assert base["DP-1"]["mode"] == "1920x1080@60", base
assert base["DP-3"]["mode"] == "1920x1080@143.997"
assert base["HDMI-A-1"] == {"enabled": False}
with patch.object(mod, "command", return_value=json.dumps([
        output("DP-1", scale=1.25), output("DP-3", x=1536, hz=143997, adaptive=True),
        output("HDMI-A-1", enabled=False)])):
    after = mod.snapshot()
change = mod.differences(base, after)
assert change == {"DP-1": {"scale": 1.25},
                  "DP-3": {"position": [1536, 0], "vrr": "always"}}, change
assert mod.differences(after, after) == {}
try:
    mod.differences(base, {"DP-1": after["DP-1"]})
except ValueError:
    pass
else:
    raise AssertionError("Hotplug unexpectedly overwrote output state")

with tempfile.TemporaryDirectory() as temporary:
    home = Path(temporary)
    directory = home / ".config/umbriel/awtarchy/config"
    directory.mkdir(parents=True)
    root = home / ".config/umbriel/config.toml"
    root.write_text('[include.optional]\nfiles = ["awtarchy/config/display-settings.toml"]\n')
    saved = directory / "display-settings.toml"
    original = {"HDMI-A-1": {"enabled": False}, "DP-3": {"mode": "1920x1080@144"}}
    saved.write_text(mod.render(original))
    with patch.object(mod, "command", return_value=""), patch.object(mod, "snapshot", return_value=after):
        assert mod.persist(home, base, after)
    parsed = tomllib.loads(saved.read_text())["output"]
    assert parsed["HDMI-A-1"] == {"enabled": False}, parsed
    assert parsed["DP-1"] == {"scale": 1.25}
    assert parsed["DP-3"] == {"mode": "1920x1080@144", "position": [1536, 0],
                              "vrr": "always"}
    assert mod.read_saved(saved) == parsed
    assert not mod.persist(home, after, after)
    original_content = saved.read_text()
    with patch.object(mod, "command", side_effect=subprocess.CalledProcessError(1, ["umbriel", "config", "validate"])):
        try:
            mod.persist(home, after, base)
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("Failed validation was treated as saved")
    assert saved.read_text() == original_content, "Rollback changed prior settings"
    saved.write_text(original_content + "# manual preference\n")
    try:
        mod.persist(home, after, base)
    except ValueError:
        pass
    else:
        raise AssertionError("Custom content was overwritten")
    assert saved.read_text().endswith("# manual preference\n")
    saved.unlink()
    saved.symlink_to(root)
    try:
        mod.persist(home, after, base)
    except ValueError:
        pass
    else:
        raise AssertionError("Symlink target was overwritten")
    assert root.read_text().startswith("[include.optional]")

print("PASS: Umbriel display snapshot, delta persistence, isolation, rollback and custom-file safety")
