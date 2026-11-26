#!/usr/bin/env python3
"""Umbriel Quick Settings scale must share wdisplays' saved layout and rollback."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


display = load("awtarchy_umbriel_display_settings",
               ROOT / "compositors/umbriel/display-settings.py")
before = {
    "DP-1": {"enabled": True, "mode": "1920x1080@60",
             "position": [0, 0], "scale": 1.0, "transform": "normal"},
    "DP-2": {"enabled": True, "mode": "2560x1440@144",
             "position": [1920, 0], "scale": 1.5, "transform": "normal"},
}
status = display.scale_status("DP-1", before)
assert status == {"scale": 1.0, "width": 1920, "height": 1080}
assert display.scale_value("1.25", 1920, 1080) == 1.25
assert display.scale_value("1.5", 1920, 1080) == 1.5
for raw in ("nan", "Infinity", "-1", "0.75", "5", "1.3", "invalid"):
    try:
        display.scale_value(raw, 1920, 1080)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted unsafe/incompatible scale " + raw)
for name in ("../DP-1", "DP-3"):
    try:
        display.scale_status(name, before)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted unavailable output " + name)

after = {name: dict(state) for name, state in before.items()}
after["DP-1"]["scale"] = 1.25
with mock.patch.object(display, "snapshot", side_effect=[before, after]), \
     mock.patch.object(display, "persist", return_value=True) as writer:
    result = display.set_scale(Path("/mock-home"), "DP-1", "1.25")
    assert result == {"scale": 1.25, "width": 1920, "height": 1080}
    args = writer.call_args.args
    assert args[0] == Path("/mock-home")
    assert args[1] is before
    assert args[2]["DP-1"]["scale"] == 1.25
    assert args[2]["DP-2"] == before["DP-2"]
assert before["DP-1"]["scale"] == 1.0

renderer = load("awtarchy_umbriel_renderer",
                ROOT / "compositors/umbriel/render-quickshell.py")
with tempfile.TemporaryDirectory() as tmp:
    output = Path(tmp) / "quickshell"
    renderer.render(ROOT, output)
    qml = (output / "DisplayScaleSettings.qml").read_text(encoding="utf-8")
    assert qml.count('["python3", root.displayScaleScript,') == 2
    assert "/umbriel/awtarchy/scripts/display-settings.py" in qml
    assert "/hypr/scripts/quickshell_display_scale.sh" not in qml
    assert '["bash", root.displayScaleScript,' not in qml
    floating = (output / "FloatingWindowsState.qml").read_text(encoding="utf-8")
    assert "/umbriel/awtarchy/scripts/floating-windows.sh" in floating
    assert "/awtarchy-umbriel-floating-windows-state" in floating
    assert "actionRunner.exec(" in floating
    card = (output / "FloatingWindowsCard.qml").read_text(encoding="utf-8")
    assert "FloatingWindowsState.toggle()" in card
    title = (output / "TitleBarsCard.qml").read_text(encoding="utf-8")
    assert "Umbriel Native Title Bars" in title

sync = (ROOT / "compositors/umbriel/sync.py").read_text(encoding="utf-8")
native = (ROOT / "compositors/umbriel/native-config.toml").read_text(encoding="utf-8")
assert '"display-settings.py"' in sync
assert 'awtarchy/config/display-settings.toml' in native
assert 'display-scales.toml' not in native
print("PASS: Umbriel Quick Settings scaling shares the wdisplays persistence owner.")
