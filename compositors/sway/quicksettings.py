#!/usr/bin/env python3
"""Sway-native Quickshell Quick Settings status and supported commands.

Every unavailable compositor feature remains visibly unavailable; never call
Hyprland scripts or acknowledge a no-op as a successful setting change.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HOME = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
TRIAL = HOME / "sway/awtarchy/scripts"
MANAGER = TRIAL / "quickshell.sh"
OUTPUT_INFO = TRIAL / "monitor-info.py"
DDC_STATUS = TRIAL / "ddc.sh"
DDC_CONTROL = TRIAL / "hypr-ddc-brightness.sh"
MODE_CONTROL = TRIAL / "mode-control.sh"
TOGGLE_UTILITY = TRIAL / "toggle-utility.py"
SCHEDULER = TRIAL / "scheduler.sh"
DESKTOP_TOOLS = TRIAL / "desktop-tools.py"
VIBRANCE_SUPPORTED = False

def command(args, timeout=5):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Backend command failed")
    return result.stdout.strip()

def manager(action, name, value=None):
    if not MANAGER.is_file() or MANAGER.is_symlink():
        raise RuntimeError("Sway Quickshell manager unavailable")
    return command(["bash", str(MANAGER), action, name] + ([] if value is None else [value]))

def output_list():
    if not OUTPUT_INFO.is_file() or OUTPUT_INFO.is_symlink():
        raise RuntimeError("Sway monitor inventory backend unavailable")
    monitors = json.loads(command(["python3", str(OUTPUT_INFO), "monitors"]))
    if not isinstance(monitors, list):
        raise RuntimeError("Invalid Sway monitor inventory")
    return [
        {
            "name": str(m.get("name", "")),
            "description": "",
            "focused": bool(m.get("focused")),
            "width": int(m.get("width") or 0),
            "height": int(m.get("height") or 0),
            "refresh_rate": float(m.get("refresh_rate") or 0)
        }
        for m in monitors if isinstance(m, dict) and not m.get("disabled")
    ]

def brightness_status(monitor, monitors, mode="status"):
    """Return cached/queried brightness for the exact requested Sway output."""
    known = {m["name"] for m in monitors}
    if monitor not in known or not DDC_STATUS.is_file() or DDC_STATUS.is_symlink():
        return {"target": monitor, "connector": "", "current": None, "max": None}

    env = os.environ.copy()
    env["AWTARCHY_OUTPUT_NAME"] = monitor
    try:
        result = subprocess.run(
            [str(DDC_STATUS), mode], env=env, text=True,
            capture_output=True, timeout=8, check=True,
        )
        data = json.loads(result.stdout)
        percent = data.get("percentage")
        if type(percent) is not int or not 0 <= percent <= 100:
            raise ValueError("DDC brightness status unavailable")
        return {"target": monitor, "connector": monitor,
                "current": percent, "max": 100}
    except (OSError, ValueError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, json.JSONDecodeError):
        return {"target": monitor, "connector": "", "current": None, "max": None}


def scheduler_status():
    empty = {"running": "off", "mode": "", "enabled": False,
             "last_selected": "", "restore_enabled": False,
             "available": False, "authorized": False, "schedulers": []}
    if not SCHEDULER.is_file() or SCHEDULER.is_symlink():
        return empty
    try:
        data = json.loads(command(["bash", str(SCHEDULER), "--status-json"], timeout=15))
        if not isinstance(data, dict) or not isinstance(data.get("schedulers"), list):
            raise ValueError("Malformed scheduler inventory")
        return data
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as error:
        print("Sway sched-ext: " + str(error), file=sys.stderr)
        return empty

def vibrance_status():
    unavailable = {"supported": VIBRANCE_SUPPORTED, "available": False,
                   "enabled": False, "value": None}
    if not VIBRANCE_SUPPORTED or not DESKTOP_TOOLS.is_file() or DESKTOP_TOOLS.is_symlink():
        return unavailable
    try:
        data = json.loads(command(["python3", str(DESKTOP_TOOLS), "vibrance-status"]))
        return data if isinstance(data, dict) else unavailable
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return unavailable


def status(args):
    panel = args[0] if len(args) > 0 else ""
    brightness = args[1] if len(args) > 1 else "Focused display"
    monitors = output_list()
    names = {m["name"] for m in monitors}
    if panel and panel not in names:
        raise ValueError("Unknown Sway panel monitor")
    target = brightness if brightness in names else next(
        (m["name"] for m in monitors if m["focused"]), "")
    brightness_mode = {"refresh-brightness": "refresh", "cached-brightness": "cached"}.get(
        args[2] if len(args) > 2 else "", "status")
    brightness_data = brightness_status(target, monitors, brightness_mode)
    position, enabled, auto_hide = "top", True, False
    if panel:
        position = manager("getpos", panel)
        enabled = manager("getenabled", panel) == "true"
        auto_hide = manager("getautohide", panel) == "true"
    mode = "reset"
    state = Path(os.environ.get("XDG_RUNTIME_DIR",
                os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))) / "awtarchy-sway-submap"
    if state.is_file() and not state.is_symlink():
        raw = state.read_text(encoding="utf-8").strip()
        mode = raw if raw in ("noalt", "mouse", "vm") else "reset"
    print(json.dumps({
        "monitors": monitors,
        "brightness": brightness_data,
        "bar": {"monitor": panel, "position": position,
                "enabled": enabled, "auto_hide": auto_hide},
        "night_light": {"temperature": None, "identity": "unsupported",
                        "enabled": False, "schedule_enabled": False,
                        "schedule_start": "20:00", "schedule_end": "07:00",
                        "schedule_temperature": None, "schedule_next_day": False},
        "vibrance": vibrance_status(),
        "submap": mode,
        "sched_ext": scheduler_status()
    }, separators=(",", ":")))

def action(args):
    if not args:
        raise ValueError("Expected Quick Settings action")
    name, rest = args[0], args[1:]
    dispatch = {
        "bar-enabled": ("setenabled", ("true", "false")),
        "bar-auto-hide": ("setautohide", ("true", "false")),
        "bar-position": ("setpos", ("top", "bottom", "left", "right")),
    }
    if name in dispatch:
        if len(rest) != 2:
            raise ValueError("Expected monitor and value")
        mon, value = rest
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", mon):
            raise ValueError("Invalid monitor name")
        if value not in dispatch[name][1]:
            raise ValueError("Invalid bar setting")
        if mon not in {m["name"] for m in output_list()}:
            raise ValueError("Unknown Sway monitor")
        manager(dispatch[name][0], mon, value)
        return
    if name == "brightness-percent":
        if len(rest) != 2:
            raise ValueError("Expected monitor and brightness percentage")
        mon, percent = rest
        if mon not in {m["name"] for m in output_list()}:
            raise ValueError("Unknown Sway monitor")
        if not re.fullmatch(r"(?:100|[0-9]|[1-9][0-9])", percent):
            raise ValueError("Brightness percentage must be 0-100")
        if not DDC_CONTROL.is_file() or DDC_CONTROL.is_symlink():
            raise RuntimeError("Awtarchy DDC controller unavailable")
        command([str(DDC_CONTROL), "--monitor", mon, "set-percent", percent])
        return
    if name == "vibrance" and VIBRANCE_SUPPORTED:
        if not DESKTOP_TOOLS.is_file() or DESKTOP_TOOLS.is_symlink():
            raise RuntimeError("Native vibrance controller unavailable")
        if not (len(rest) == 1 and rest[0] in ("toggle", "up", "down")
                or len(rest) == 2 and rest[0] == "set"
                and re.fullmatch(r"0\.(00|15|25|35|45|55|65|75|85|95)", rest[1])):
            raise ValueError("Invalid vibrance action")
        command(["python3", str(DESKTOP_TOOLS), "vibrance", *rest], timeout=30)
        return
    if name == "submap":
        if len(rest) != 1 or rest[0] not in ("reset", "noalt", "mouse", "vm"):
            raise ValueError("Invalid Sway submap")
        if not MODE_CONTROL.is_file() or MODE_CONTROL.is_symlink():
            raise RuntimeError("Sway input-mode controller unavailable")
        argv = ["reset"] if rest[0] == "reset" else ["toggle", rest[0]]
        # A direct mode request should select that mode rather than toggle it
        # off when already active; the existing mode control is toggle-based.
        state = Path(os.environ.get("XDG_RUNTIME_DIR",
            os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))) / "awtarchy-sway-submap"
        current = state.read_text().strip() if state.is_file() and not state.is_symlink() else ""
        if rest[0] == "reset" or current == rest[0]:
            if rest[0] != "reset":
                return
            argv = ["reset"]
        command(["bash", str(MODE_CONTROL), *argv])
        return
    if name in ("scheduler-start", "scheduler-stop", "scheduler-profile",
                "scheduler-args", "scheduler-autopower", "scheduler-reset"):
        if not SCHEDULER.is_file() or SCHEDULER.is_symlink():
            raise RuntimeError("Sway scheduler bridge unavailable")
        command(["bash", str(SCHEDULER), "--action", name, *rest], timeout=35)
        return
    if name == "wallpaper" and not rest:
        if not TOGGLE_UTILITY.is_file() or TOGGLE_UTILITY.is_symlink():
            raise RuntimeError("Sway wallpaper toggle unavailable")
        command(["python3", str(TOGGLE_UTILITY), "wallpicker"])
        return
    raise RuntimeError(f"Sway setting '{name}' is not supported; nothing was changed")

def main():
    if os.environ.get("XDG_CURRENT_DESKTOP") != "sway" or not os.environ.get("WAYLAND_DISPLAY"):
        raise ValueError("Not in a Sway session")
    if not sys.argv[1:]:
        raise ValueError("Expected --status-json or --action")
    mode, args = sys.argv[1], sys.argv[2:]
    if mode == "--status-json":
        status(args)
    elif mode == "--action":
        action(args)
    elif mode in ("--restore-scheduler", "--authorize-scheduler-stdin"):
        if not SCHEDULER.is_file() or SCHEDULER.is_symlink():
            raise RuntimeError("Sway scheduler bridge unavailable")
        if mode == "--authorize-scheduler-stdin":
            # Do not log, copy or buffer the entered password in Python.
            result = subprocess.run(["bash", str(SCHEDULER), mode],
                                    stdin=sys.stdin.buffer, timeout=90)
            if result.returncode:
                raise RuntimeError("Scheduler authorization rejected")
        else:
            command(["bash", str(SCHEDULER), mode], timeout=35)
    else:
        raise ValueError(f"Unknown Quick Settings command: {mode}")

if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, TypeError, KeyError, subprocess.TimeoutExpired,
            json.JSONDecodeError) as error:
        print(f"Sway Quick Settings: {error}", file=sys.stderr)
        sys.exit(1)
