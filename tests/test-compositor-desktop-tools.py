#!/usr/bin/env python3
"""Exercise native desktop-tool decisions without a physical session."""
import importlib.util
import json
from pathlib import Path
import socket
import subprocess
import tempfile
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("desktop_tools", root / "compositors/desktop-tools.py")
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)

a = {"id": 10, "type": "con", "focused": True, "fullscreen_mode": 0}
b = {"id": 11, "type": "con", "focused": False, "fullscreen_mode": 0}
tree = {"layout": "splith", "nodes": [a, b]}
assert tools.sway_swap_plan(tree) == (10, 11)
assert tools.sway_swap_plan({"layout": "splith", "nodes": [a, b, dict(b, id=12)]}) is None
assert tools.sway_swap_plan({"layout": "tabbed", "nodes": [a, b]}) is None
assert tools.sway_swap_plan({"layout": "splith", "nodes": [a, dict(b, fullscreen_mode=1)]}) is None
assert tools.sway_swap_plan({"layout": "splith", "nodes": [b], "floating_nodes": [a]}) is None
w1 = {"id": 1, "workspace": 2, "output": "DP-1", "floating": False,
      "visible": True, "x": 0, "y": 0, "w": 500, "h": 600}
w2 = dict(w1, id=2, x=510)
ws = {"id": 2, "output": "DP-1", "layout": "dwindle", "window_count": 2}
assert tools.umbriel_swap_plan(w1, [w1, w2], [ws]) == "right"
assert tools.umbriel_swap_plan(w2, [w1, w2], [ws]) == "left"
assert tools.umbriel_swap_plan(w1, [w1, w2], [dict(ws, window_count=3)]) is None
assert tools.umbriel_swap_plan(w1, [w1, dict(w2, floating=True)], [ws]) is None

empty = {"source": "default", "name": "", "pool": None, "suppressed": False}
personal = dict(empty, name="my-filter", source="runtime")
assert tools.vibrance_slot(empty) == 0
assert tools.vibrance_slot(personal) is None
assert tools.vibrance_slot(dict(empty, suppressed=True)) is None
assert tools.vibrance_slot(dict(empty, source="runtime", name="awtarchy-vibrance-3")) == 3

with tempfile.TemporaryDirectory() as temp:
    directory = Path(temp)
    with socket.socket(socket.AF_UNIX) as first, socket.socket(socket.AF_UNIX) as second:
        first.bind(str(directory / "wayland-1"))
        second.bind(str(directory / "wayland-2"))
        with patch.dict(tools.os.environ, {"XDG_RUNTIME_DIR": temp, "WAYLAND_DISPLAY": "wayland-1"}):
            one = tools.runtime_directory()
        with patch.dict(tools.os.environ, {"XDG_RUNTIME_DIR": temp, "WAYLAND_DISPLAY": "wayland-2"}):
            two = tools.runtime_directory()
        assert one != two
    with patch.object(tools.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "12,20 200x100\n", "")):
        assert tools.select_region() == "12,20 200x100"
    with patch.object(tools.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "")):
        assert tools.select_region() is None
    slots = {"DP-1": dict(empty), "DP-2": dict(empty)}
    commands = []
    def fake_command(*args):
        if args == ("umbriel", "effects", "--json"):
            return json.dumps({
                "owners": [{"type": "output", "name": name, "slots": {"screen": slot}}
                           for name, slot in slots.items()],
                "presets": [{"name": "awtarchy-vibrance-" + str(i), "kind": "screen",
                             "state": "compiled"} for i in range(1, 10)],
            })
        commands.append(args)
        if args[2] == "effect-screen-set":
            slots[args[5]] = dict(empty, name=args[3], source="runtime")
        elif args[2] == "effect-screen-reset":
            slots[args[3]] = dict(empty)
        else:
            raise AssertionError(args)
    with patch.object(tools, "command", side_effect=fake_command), patch.object(tools, "notify"):
        assert tools.vibrance_status() == {"supported": True, "available": True,
                                           "enabled": False, "mixed": False, "value": 0}
        tools.vibrance(one, "toggle")
        assert all(tools.vibrance_slot(s) == 3 for s in slots.values())
        tools.vibrance(one, "set", 7)
        assert all(tools.vibrance_slot(s) == 7 for s in slots.values())
        assert tools.vibrance_status()["value"] == 0.75
        tools.vibrance(one, "set", 0)
        assert not tools.vibrance_status()["enabled"]
        tools.vibrance(one, "set", 3)
        assert all(tools.vibrance_slot(s) == 3 for s in slots.values())
        tools.vibrance(one, "up")
        assert all(tools.vibrance_slot(s) == 4 for s in slots.values())
        tools.vibrance(one, "toggle")
        assert all(tools.vibrance_slot(s) == 0 for s in slots.values())
        slots["DP-2"] = personal
        assert not tools.vibrance_status()["available"]
        count = len(commands)
        try:
            tools.vibrance(one, "toggle")
        except ValueError:
            pass
        else:
            raise AssertionError("Personal screen effect must prevent managed override")
        assert len(commands) == count and slots["DP-2"] == personal

print("PASS: native desktop-tool decision, capture selection, session isolation and effect ownership")
