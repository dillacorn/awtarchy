#!/usr/bin/env python3
"""Compare effective stock keyboard chords against real Hyprland Lua bind loops.

No compositor or commands are launched. A Lua stub records calls to hl.bind.
The exception inventory is exact, mode-specific, and deliberately rejects new
missing/extra chords. Native pointer and power-menu mechanics are separate.
"""
from collections import defaultdict
from pathlib import Path
import re
import shutil
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[1]
MODES = ("default", "noalt", "mouse", "vm")


def normalize(chord):
    aliases = {"mod1": "alt", "mod4": "super", "control": "ctrl"}
    parts = [aliases.get(p, p) for p in chord.lower().replace(" ", "").split("+")]
    return "+".join(sorted(parts[:-1]) + parts[-1:])


def add(result, mode, chord, action):
    assert mode in MODES, mode
    chord = normalize(chord)
    assert chord not in result[mode], (mode, chord, "duplicate")
    result[mode][chord] = action


def empty():
    return {mode: {} for mode in MODES}


hyprland = (ROOT / "config/hypr/hyprland.lua").read_text()
# Execute real helper declarations and generated loops, not guessed globals.
start = 'local mod = "ALT"'
assert hyprland.count(start) == 1
assert hyprland.count("\n-- RULES\n") == 1
source = hyprland[hyprland.index(start):].split("\n-- RULES\n", 1)[0]
assert "workspace_mix" not in source
assert not (ROOT / "config/hypr/scripts/workspace_mix.sh").exists()
assert "]====]" not in source
wrapper = r'''
local mode = "default"
local function dispatcher(name)
    return setmetatable({}, {
        __index = function(_, key) return dispatcher(name .. "." .. key) end,
        __call = function() return name end,
    })
end
local dsp = dispatcher("dsp")
dsp.exec_cmd = function(command) return command end
local env = setmetatable({
    hl = {
        dsp = dsp,
        bind = function(chord, action)
            print(mode .. "\t" .. chord .. "\t" ..
                  (type(action) == "string" and action or "<callback>"))
        end,
        define_submap = function(name, callback)
            local previous = mode
            mode = name
            callback()
            mode = previous
        end,
    },
}, {__index = _G})
assert(load([====[
''' + source + r'''
]====], "Hyprland stock bindings", "t", env))()
'''
lua = shutil.which("lua5.4") or shutil.which("lua")
assert lua, "Lua 5.4 is required by the existing integration suite"
result = subprocess.run([lua, "-"], input=wrapper, text=True, capture_output=True,
                        timeout=10)
assert result.returncode == 0, result.stderr
output = result.stdout
hypr = empty()
duplicates = defaultdict(list)
for line in output.splitlines():
    mode, chord, action = line.split("\t", 2)
    if mode not in MODES:
        assert mode in {"power-menu-fast", "power-menu-fast-noalt"}, mode
        continue
    chord = normalize(chord)
    if "mouse:" in chord or chord == "caps_lock":
        continue
    if chord in hypr[mode]:
        duplicates[(mode, chord)].append(action)
    else:
        add(hypr, mode, chord, action)
# Hyprland intentionally runs two dispatchers for forward window cycling.
assert set(duplicates) == {("default", "alt+tab"), ("noalt", "super+tab")}
assert all(len(actions) == 1 for actions in duplicates.values())

sway = empty()
sway_source = (ROOT / "compositors/sway/config").read_text()
variables = dict(re.findall(r"^set \$(alt|super|mouse) (\S+)$", sway_source, re.M))
assert set(variables) == {"alt", "super", "mouse"}
mode = "default"
for line in sway_source.splitlines():
    match = re.fullmatch(r'mode "([^"]+)" \{', line)
    if match:
        mode = match[1]
    elif line == "}":
        mode = "default"
    match = re.match(r"\s*bindsym\s+(?:--[\w-]+\s+)*(\S+)\s+(.*)$", line)
    if match:
        chord, action = match.groups()
        for name, value in variables.items():
            chord = chord.replace("$" + name, value)
        add(sway, mode, chord, action)

umbriel = empty()
native = tomllib.loads((ROOT / "compositors/umbriel/config.toml").read_text())
for chord, binding in native["keybinds"].items():
    match = re.fullmatch(r"submap\[([^\]]+)\],(.*)", chord)
    mode, chord = match.groups() if match else ("default", chord)
    add(umbriel, mode, chord, binding["action"] if isinstance(binding, dict) else binding)

# Known outstanding features (not silently replaced with another operation).
# Keep this list aligned with COMPOSITOR_PARITY.md and remove an exception
# only when the corresponding native behavior has actually been implemented.
def chords(*items):
    return {normalize(item) for item in items}


unported = chords(
    "Super+Alt+T",  # Hyprbars
    "Super+Alt+BracketLeft", "Super+Alt+BracketRight",
    "Super+Alt+BackSlash", "Super+Alt+Ctrl+V",  # Hyprland shaders
    "Super+Shift+Equal", "Super+Shift+Minus", "Super+BackSlash",
    "Super+Ctrl+Equal", "Super+Ctrl+Minus",  # advanced magnification
)
missing = {
    "Sway": {
        mode: unported | chords("Super+A", "Super+Alt+Q",
                               "Super+Equal", "Super+Minus", "Super+BackSpace")
        for mode in ("default", "noalt")
    },
    "Umbriel": {
        mode: unported - chords("Super+Alt+BracketLeft", "Super+Alt+BracketRight",
                                "Super+Alt+BackSlash", "Super+Alt+Ctrl+V")
        for mode in ("default", "noalt")
    },
}
for exceptions in missing.values():
    exceptions["mouse"] = set()
    exceptions["vm"] = set()

# Intentional, documented native exceptions only.
extra = {
    "Sway": {
        "default": chords("Print", "Super+Alt+Shift+R"),
        "noalt": chords("Print", "Super+Alt+Shift+R"),
        "mouse": set(),
        "vm": set(),
    },
    "Umbriel": {
        "default": chords("Print"),
        "noalt": chords("Print"),
        "mouse": chords("Super+Alt+F12"),
        "vm": chords("Super+Alt+F12"),
    },
}
for name, actual in (("Sway", sway), ("Umbriel", umbriel)):
    for mode in MODES:
        absent = set(hypr[mode]) - set(actual[mode])
        added = set(actual[mode]) - set(hypr[mode])
        assert absent == missing[name][mode], (name, mode, "missing",
                                                absent - missing[name][mode],
                                                missing[name][mode] - absent)
        assert added == extra[name][mode], (name, mode, "extra",
                                             added - extra[name][mode],
                                             extra[name][mode] - added)

# Management launches are deliberately new windows, never toggle utilities.
for mode, chord in (("default", "Super+Shift+A"), ("noalt", "Super+Shift+A"),
                    ("vm", "Super+Alt+Shift+A")):
    for config in (hypr, sway, umbriel):
        action = config[mode][normalize(chord)]
        assert action.endswith("~/.local/bin/awtarchy launch"), (mode, action)
        assert "toggle" not in action and "kill" not in action
assert normalize("Super+Shift+A") not in hypr["mouse"]

# A matching chord is insufficient: explicitly test the shared terminal
# action, notification dismissal and launcher rather than just their presence.
terminal_chords = {
    "default": chords("Alt+Shift+Return", "Super+Return", "Super+Shift+Return"),
    "noalt": chords("Super+Return", "Super+Shift+Return"),
    "mouse": set(),
    "vm": chords("Super+Alt+Return"),
}
resolver = "python3 ~/.config/awtarchy/scripts/default_applications.py launch terminal"
for mode, expected in terminal_chords.items():
    for config in (hypr, sway, umbriel):
        actual = {key for key in config[mode] if key.split("+")[-1] == "return"}
        assert actual == expected, (mode, actual, expected)
        for key in expected:
            action = config[mode][key]
            assert action.removeprefix("exec ").removeprefix("spawn ").replace("$HOME/", "~/") == resolver, (mode, key, action)
for config in (hypr, sway, umbriel):
    for key in config["noalt"]:
        mods = key.split("+")[:-1]
        assert "alt" not in mods or "super" in mods, key
for config in (sway, umbriel):
    for mode in ("default", "noalt"):
        assert config[mode][normalize("Super+D")].endswith("ipc.sh launcher toggle")
        assert config[mode][normalize("Super+Space")].endswith("ipc.sh notifications hideFirstPopup")
    assert config["default"][normalize("Alt+P")].endswith("ipc.sh launcher toggle")
    assert config["vm"][normalize("Super+Alt+P")].endswith("ipc.sh launcher toggle")
    for mode in ("default", "noalt"):
        for chord, command in (("Super+I", "hyprpicker -a -f hex"),
                               ("Super+S", "desktop-tools.py qr"),
                               ("Super+Shift+G", "desktop-tools.py gif"),
                               ("Super+R", "desktop-tools.py swap"),
                               ("Super+Ctrl+F12", "desktop-tools.py debug"),
                               ("Super+Alt+Ctrl+BracketRight", "desktop-tools.py night-light up"),
                               ("Super+Alt+Ctrl+BracketLeft", "desktop-tools.py night-light down"),
                               ("Super+Alt+Ctrl+N", "desktop-tools.py night-light toggle")):
            assert config[mode][normalize(chord)].endswith(command), (mode, chord)
    assert config["default"][normalize("Alt+R")].endswith("desktop-tools.py swap")
    assert config["vm"][normalize("Super+Alt+Ctrl+S")].endswith("desktop-tools.py qr")
    assert config["vm"][normalize("Super+Alt+G")].endswith("desktop-tools.py gif")
for prefix in ("", "submap[noalt],"):
    assert native["keybinds"][prefix + "Super+Alt+Q"] == {"action": "window-kill", "repeat": False}
assert native["keybinds"]["submap[vm],Super+Alt+Q"] == "window-close"
print("PASS: stock keyboard chords and critical action parity across all four modes")
