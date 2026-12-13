#!/usr/bin/env python3
"""Native Sway/Umbriel adapters for Hyprland's desktop utility shortcuts.

Only user-selected capture regions are read. A GIF recorder is owned by the
invocation that spawned it; stopping it never signals a PID from a state file.
All runtime state is isolated to the actual Wayland socket.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

MODES = ("sway", "umbriel")
GEOMETRY = re.compile(r"-?\d+,-?\d+ [1-9]\d*x[1-9]\d+")
UID = os.getuid()


def command(*args, timeout=10):
    return subprocess.run(args, check=True, text=True, capture_output=True,
                          timeout=timeout).stdout


def notify(title, message):
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "--", title, message], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=5)


def private_directory(path, create=False):
    if create:
        path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != UID
            or info.st_mode & 0o077):
        raise ValueError("Unsafe runtime directory: " + str(path))
    return path


def runtime_directory():
    root = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
    display = os.environ.get("WAYLAND_DISPLAY", "")
    if not root.is_absolute() or not display or "/" in display:
        raise ValueError("A native Wayland session is required")
    private_directory(root)
    socket = root / display
    info = socket.lstat()
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != UID:
        raise ValueError("Unsafe Wayland socket")
    identity = hashlib.sha256(f"{socket}:{info.st_dev}:{info.st_ino}".encode()).hexdigest()[:20]
    return private_directory(root / ("awtarchy-desktop-" + identity), create=True)


def lock_file(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != UID
            or info.st_nlink != 1 or info.st_mode & 0o077):
        os.close(fd)
        raise ValueError("Unsafe runtime lock")
    return os.fdopen(fd, "r+b")


def select_region():
    result = subprocess.run(["slurp"], text=True, capture_output=True, timeout=180)
    if result.returncode:
        return None
    geometry = result.stdout.strip()
    if not geometry:
        return None
    if not GEOMETRY.fullmatch(geometry):
        raise ValueError("Invalid selected capture geometry")
    return geometry


def qr_scan(directory):
    with lock_file(directory / "qr.lock") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        geometry = select_region()
        if geometry is None:
            return
        with tempfile.TemporaryDirectory(dir=directory, prefix="qr-") as tmp:
            image = str(Path(tmp) / "capture.png")
            command("grim", "-g", geometry, image)
            result = subprocess.run(
                ["zbarimg", "--quiet", "--raw", "--set", "*.enable=0",
                 "--set", "qrcode.enable=1", image], capture_output=True,
                timeout=15)
            if result.returncode == 4:
                notify("QR Code", "No QR code found.")
                return
            result.check_returncode()
            if not result.stdout:
                notify("QR Code", "No QR code found.")
                return
            # Like Hyprland, copy the first decoded QR value. Never execute it.
            payload = result.stdout.split(b"\n", 1)[0]
        subprocess.run(["wl-copy"], input=payload, check=True, timeout=10)
        notify("QR Code Scanned", "Copied to clipboard.")


def save_gif(video, temporary):
    destination = Path.home() / "Videos" / "Gifs"
    destination.mkdir(parents=True, exist_ok=True)
    palette = temporary / "palette.png"
    if not video.is_file() or not video.stat().st_size:
        raise ValueError("No video captured")
    notify("GIF Recording", "Compiling…")
    command("ffmpeg", "-v", "error", "-i", str(video), "-filter_complex",
            "fps=10,scale=640:-1:flags=lanczos,palettegen=stats_mode=full",
            "-y", str(palette), timeout=180)
    fd, filename = tempfile.mkstemp(prefix=time.strftime("%Y%m%d-%H%M%S-"),
                                    suffix=".gif", dir=destination)
    os.close(fd)
    output = Path(filename)
    try:
        command("ffmpeg", "-v", "error", "-i", str(video), "-i", str(palette),
                "-filter_complex", "fps=10,scale=640:-1:flags=lanczos,paletteuse=dither=sierra2_4a",
                "-y", str(output), timeout=180)
        if not output.stat().st_size:
            raise ValueError("GIF output is empty")
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    notify("GIF Saved", "Saved to " + str(output))


def gif_capture(directory):
    stop = directory / "gif.stop"
    with lock_file(directory / "gif.control") as control, \
            lock_file(directory / "gif.record") as recording:
        fcntl.flock(control, fcntl.LOCK_EX)
        try:
            fcntl.flock(recording, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            # The original invocation owns the actual process and its cleanup.
            # A stop request never signals an arbitrary or reused PID.
            with lock_file(stop):
                pass
            return
        stop.unlink(missing_ok=True)
        fcntl.flock(control, fcntl.LOCK_UN)
        geometry = select_region()
        if geometry is None or stop.exists():
            return
        with tempfile.TemporaryDirectory(dir=directory, prefix="gif-") as tmp:
            temporary = Path(tmp)
            video = temporary / "capture.mp4"
            interrupted = False

            def interrupt(_signum, _frame):
                nonlocal interrupted
                interrupted = True

            previous = {sig: signal.signal(sig, interrupt)
                        for sig in (signal.SIGTERM, signal.SIGINT)}
            try:
                # wlroots screencopy with a CPU copy works without a DMA-BUF
                # export path. Do not use a different compositor's IPC.
                with (temporary / "recorder.log").open("wb") as log:
                    recorder = subprocess.Popen(
                        ["wf-recorder", "--no-dmabuf", "-g", geometry, "-f", str(video)],
                        stdin=subprocess.DEVNULL, stdout=log, stderr=log)
                    try:
                        time.sleep(0.25)
                        if recorder.poll() is not None:
                            raise ValueError("Screen recorder failed to start")
                        notify("GIF Recording", "Recording started. Press the hotkey again to stop.")
                        deadline = time.monotonic() + 600
                        while (recorder.poll() is None and not stop.exists()
                               and not interrupted and time.monotonic() < deadline):
                            time.sleep(0.15)
                    finally:
                        if recorder.poll() is None:
                            recorder.terminate()
                            try:
                                recorder.wait(timeout=8)
                            except subprocess.TimeoutExpired:
                                recorder.kill()
                                recorder.wait(timeout=5)
                if not interrupted:
                    save_gif(video, temporary)
            finally:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)


def sway_swap_plan(tree):
    """Return the two immediate sibling container IDs, never guess a neighbor."""
    def find(node, parent=None):
        if node.get("focused") is True:
            return node, parent
        for child in node.get("nodes", []):
            result = find(child, node)
            if result:
                return result
        # Floating children are not candidates for a tiled split swap.
        return None
    result = find(tree)
    if not result:
        return None
    focused, parent = result
    if (not parent or focused.get("type") != "con" or focused.get("fullscreen_mode") != 0
            or parent.get("layout") not in ("splith", "splitv")):
        return None
    siblings = parent.get("nodes", [])
    if len(siblings) != 2 or any(n.get("type") != "con" or
                                  n.get("fullscreen_mode") != 0 for n in siblings):
        return None
    ids = [n.get("id") for n in siblings]
    current = focused.get("id")
    if (any(type(i) is not int or i <= 0 for i in ids) or len(set(ids)) != 2
            or current not in ids):
        return None
    return current, next(i for i in ids if i != current)


def umbriel_swap_plan(focused, windows, workspaces):
    """A two-leaf Dwindle split is provable; nested split topology is not."""
    workspace = next((w for w in workspaces if w.get("id") == focused.get("workspace")
                      and w.get("output") == focused.get("output")), None)
    if not workspace or workspace.get("layout") != "dwindle" or workspace.get("window_count") != 2:
        return None
    tiles = [w for w in windows if w.get("workspace") == workspace["id"]
             and w.get("output") == focused.get("output") and w.get("floating") is False
             and w.get("visible") is True and not any(w.get(k) for k in
             ("fullscreen", "windowed_fullscreen", "maximized", "maximized_to_edges",
              "pinned", "tabbed", "tab_hidden", "parent", "minimized", "scratchpad"))]
    if len(tiles) != 2 or focused.get("id") not in [w.get("id") for w in tiles]:
        return None
    first = next(w for w in tiles if w["id"] == focused["id"])
    other = next(w for w in tiles if w["id"] != focused["id"])
    if any(type(w.get(k)) is not int for w in (first, other) for k in ("x", "y", "w", "h")):
        return None
    x, y, w, h = (first[k] for k in ("x", "y", "w", "h"))
    ox, oy, ow, oh = (other[k] for k in ("x", "y", "w", "h"))
    if min(w, h, ow, oh) <= 0:
        return None
    # A single binary split has matching outer edges on its non-split axis.
    if y == oy and h == oh:
        if 0 <= ox - (x+w) <= 48:
            return "right"
        if 0 <= x - (ox+ow) <= 48:
            return "left"
    if x == ox and w == ow:
        if 0 <= oy - (y+h) <= 48:
            return "down"
        if 0 <= y - (oy+oh) <= 48:
            return "up"
    return None


def swap_split(desktop):
    if desktop == "sway":
        def plan():
            return sway_swap_plan(json.loads(command("swaymsg", "-r", "-t", "get_tree")))
        selected = plan()
        if selected is None or plan() != selected:
            notify("Swap split", "No unambiguous two-child tiled split.")
            return
        first, other = selected
        result = json.loads(command("swaymsg", "-r", "-t", "command",
                                    f"[con_id={first}] swap container with con_id {other}"))
        if not result or not all(r.get("success") is True for r in result):
            raise ValueError("Sway refused the split swap")
    else:
        def plan():
            focused = json.loads(command("umbriel", "focused-window", "--json"))
            windows = json.loads(command("umbriel", "windows", "--json"))
            workspaces = json.loads(command("umbriel", "workspaces", "--json"))
            return focused.get("id"), umbriel_swap_plan(focused, windows, workspaces)
        selected = plan()
        if not selected[0] or selected[1] is None or plan() != selected:
            notify("Swap split", "No unambiguous two-window Dwindle split.")
            return
        command("umbriel", "msg", "window-swap-" + selected[1])


def window_debug(desktop):
    if desktop == "umbriel":
        window = json.loads(command("umbriel", "focused-window", "--json"))
        app = window.get("app_id", "")
    else:
        def focused(node):
            if node.get("focused") is True:
                return node
            for item in node.get("nodes", []) + node.get("floating_nodes", []):
                result = focused(item)
                if result:
                    return result
            return None
        window = focused(json.loads(command("swaymsg", "-r", "-t", "get_tree"))) or {}
        app = window.get("app_id") or (window.get("window_properties") or {}).get("class", "")
    notify("Debug", str(app) + "\n" + str(window.get("title") or window.get("name") or ""))


def night_light(directory, action):
    # Exactly one owned transient user service per real Wayland socket.
    # Equal day/night temperatures give constant manual color adjustment.
    # No personal config, location service or existing gamma client is changed.
    unit = directory.name + "-night-light.service"
    description = "Awtarchy manual Night Light " + directory.name
    state = directory / "night-light.temperature"

    def properties():
        result = subprocess.run(["systemctl", "--user", "show", unit,
                                 "--property=LoadState,ActiveState,Description,Transient,DropInPaths"],
                                capture_output=True, text=True, timeout=10)
        props = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        if result.returncode and props.get("LoadState") != "not-found":
            result.check_returncode()
        return props

    def owned(props):
        return (props.get("Description") == description and props.get("Transient") == "yes"
                and not props.get("DropInPaths"))

    def stop():
        props = properties()
        if props.get("LoadState") == "not-found":
            return
        if not owned(props):
            raise ValueError("A different night-light unit exists; preserved")
        command("systemctl", "--user", "stop", unit)

    def start(temperature):
        command("systemd-run", "--user", "--collect", "--unit=" + unit,
                "--description=" + description, "--property=Type=exec",
                "--setenv=WAYLAND_DISPLAY=" + os.environ["WAYLAND_DISPLAY"],
                "--setenv=XDG_RUNTIME_DIR=" + os.environ["XDG_RUNTIME_DIR"],
                "/usr/bin/gammastep", "-c", "/dev/null", "-m", "wayland", "-l", "0:0",
                "-t", f"{temperature}:{temperature}", "-r")
        time.sleep(0.4)
        props = properties()
        if not owned(props) or props.get("ActiveState") != "active":
            raise ValueError("Gamma client did not remain active; check compositor and existing gamma owners")

    with lock_file(directory / "night-light.lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        props = properties()
        if props.get("LoadState") not in ("loaded", "not-found"):
            raise ValueError("Cannot verify night-light service")
        if props["LoadState"] != "not-found" and not owned(props):
            raise ValueError("User-managed night-light service preserved")
        active = props.get("ActiveState") == "active"
        previous = 5000
        if state.exists() or state.is_symlink():
            with lock_file(state) as handle:
                data = handle.read(32).decode().strip()
                if not data.isdecimal() or not 1000 <= int(data) <= 20000:
                    raise ValueError("Invalid saved night-light temperature")
                previous = int(data)
        if action == "toggle" and active:
            stop()
            notify("Night Light", "Off")
            return
        temperature = max(1000, min(20000, previous + {"up": 250, "down": -250, "toggle": 0}[action]))
        if active and temperature == previous:
            return
        stop()
        try:
            start(temperature)
        except (OSError, ValueError, subprocess.SubprocessError):
            # Restore only the previously managed setting, if it was active.
            stop()
            if active:
                start(previous)
            raise
        with lock_file(state) as handle:
            handle.seek(0)
            handle.truncate()
            handle.write(str(temperature).encode())
        # Process activation is not proof of a physical gamma ramp update.
        notify("Night Light", f"Requested {temperature}K")


VIBRANCE_LEVELS = (0, 15, 25, 35, 45, 55, 65, 75, 85, 95)
VIBRANCE_PREFIX = "awtarchy-vibrance-"


def effect_slots(snapshot):
    slots = {}
    for owner in snapshot["owners"]:
        if owner["type"] != "output":
            continue
        name = owner["name"]
        if not name or name in slots:
            raise ValueError("Ambiguous screen effect owner")
        slots[name] = owner["slots"]["screen"]
    if not slots:
        raise ValueError("No screen effect outputs")
    return slots


def vibrance_slot(slot):
    if slot.get("suppressed") is not False or slot.get("pool"):
        return None
    name = slot.get("name")
    if not name and slot.get("source") == "default":
        return 0
    for index in range(1, len(VIBRANCE_LEVELS)):
        if name == VIBRANCE_PREFIX + str(index) and slot.get("source") == "runtime":
            return index
    return None


def vibrance_status():
    snapshot = json.loads(command("umbriel", "effects", "--json"))
    presets = {p.get("name") for p in snapshot["presets"] if p.get("kind") == "screen"}
    supported = all(VIBRANCE_PREFIX + str(i) in presets
                    for i in range(1, len(VIBRANCE_LEVELS)))
    levels = set(vibrance_slot(slot) for slot in effect_slots(snapshot).values())
    active = levels - {0, None}
    available = supported and None not in levels and len(active) <= 1
    current = next(iter(active), 0) if available else 0
    return {"supported": supported, "available": available,
            "enabled": bool(current), "mixed": available and len(levels) > 1,
            "value": VIBRANCE_LEVELS[current] / 100 if available else None}


def vibrance(directory, action, level=None):
    if action == "set":
        if type(level) is not int or not 0 <= level < len(VIBRANCE_LEVELS):
            raise ValueError("Invalid managed vibrance level")
    elif action not in ("toggle", "up", "down") or level is not None:
        raise ValueError("Invalid vibrance action")
    def snapshot():
        return json.loads(command("umbriel", "effects", "--json"))

    def set_level(output, level):
        if level:
            command("umbriel", "msg", "effect-screen-set",
                    VIBRANCE_PREFIX + str(level), "--output", output)
        else:
            command("umbriel", "msg", "effect-screen-reset", output)

    with lock_file(directory / "vibrance.lock") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        before = snapshot()
        original = {name: vibrance_slot(slot) for name, slot in effect_slots(before).items()}
        if None in original.values():
            raise ValueError("Personal or suppressed screen effect present; preserved")
        active = set(original.values()) - {0}
        if len(active) > 1:
            raise ValueError("Different managed vibrance levels; preserved")
        state = directory / "vibrance.level"
        saved = 3
        if state.exists() or state.is_symlink():
            with lock_file(state) as handle:
                data = handle.read(8).decode().strip()
                if not data.isdecimal() or not 1 <= int(data) < len(VIBRANCE_LEVELS):
                    raise ValueError("Invalid saved vibrance level")
                saved = int(data)
        current = next(iter(active), 0)
        if action == "set":
            target = level
        elif action == "toggle":
            target = 0 if current else saved
        elif action == "up":
            target = min(len(VIBRANCE_LEVELS)-1, current + 1 if current else saved)
        else:
            target = max(0, current-1) if current else max(0, saved-1)
        if target:
            preset = VIBRANCE_PREFIX + str(target)
            if not any(p.get("name") == preset and p.get("kind") == "screen"
                       for p in before["presets"]):
                raise ValueError("Managed vibrance preset unavailable")
        changed = []
        try:
            for output, previous in original.items():
                if previous == target:
                    continue
                now = effect_slots(snapshot()).get(output)
                if now is None or vibrance_slot(now) != previous:
                    raise ValueError("Screen effect changed concurrently; preserved")
                set_level(output, target)
                changed.append(output)
                after = snapshot()
                slot = effect_slots(after).get(output)
                if slot is None or vibrance_slot(slot) != target:
                    raise ValueError("Screen effect activation not confirmed")
                if target and not any(p.get("name") == preset and p.get("state") == "compiled"
                                      for p in after["presets"]):
                    raise ValueError("Screen shader compilation not confirmed")
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            # Roll back only the effect we actually selected; never clobber a
            # new personal effect or a disconnected output.
            for output in reversed(changed):
                try:
                    now = effect_slots(snapshot()).get(output)
                    if now is not None and vibrance_slot(now) == target:
                        set_level(output, original[output])
                except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                    print("Vibrance rollback failed for " + output, file=sys.stderr)
            raise
        remember = target or current or saved
        with lock_file(state) as handle:
            handle.seek(0)
            handle.truncate()
            handle.write(str(remember).encode())
        notify("Vibrance", str(VIBRANCE_LEVELS[target]) + "%" if target else "Off")


def main():
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if desktop not in MODES or not os.environ.get("WAYLAND_DISPLAY"):
        raise ValueError("An active Sway or Umbriel session is required")
    if len(sys.argv) == 2 and sys.argv[1] == "swap":
        swap_split(desktop)
    elif len(sys.argv) == 2 and sys.argv[1] == "debug":
        window_debug(desktop)
    elif len(sys.argv) == 2 and sys.argv[1] == "version":
        if desktop != "sway":
            raise ValueError("Umbriel reserves Super+F12 for game cursor lock")
        version = json.loads(command("swaymsg", "-r", "-t", "get_version"))
        notify("Sway Version", str(version.get("human_readable") or "Unknown"))
    elif len(sys.argv) == 2 and sys.argv[1] in ("qr", "gif"):
        directory = runtime_directory()
        (qr_scan if sys.argv[1] == "qr" else gif_capture)(directory)
    elif len(sys.argv) == 3 and sys.argv[1] == "night-light" and sys.argv[2] in ("up", "down", "toggle"):
        night_light(runtime_directory(), sys.argv[2])
    elif desktop == "umbriel" and sys.argv[1:] == ["vibrance-status"]:
        print(json.dumps(vibrance_status()))
    elif desktop == "umbriel" and len(sys.argv) == 4 and sys.argv[1:3] == ["vibrance", "set"]:
        levels = {f"{value / 100:.2f}": i for i, value in enumerate(VIBRANCE_LEVELS)}
        if sys.argv[3] not in levels:
            raise ValueError("Invalid managed vibrance level")
        vibrance(runtime_directory(), "set", levels[sys.argv[3]])
    elif desktop == "umbriel" and len(sys.argv) == 3 and sys.argv[1] == "vibrance" and sys.argv[2] in ("up", "down", "toggle"):
        vibrance(runtime_directory(), sys.argv[2])
    else:
        raise ValueError("Usage: desktop-tools.py qr|gif|swap|debug|version|night-light|vibrance up|down|toggle")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Awtarchy desktop tools: " + str(error), file=sys.stderr)
        try:
            notify("Awtarchy desktop tools", "Action failed; check session and dependencies.")
        except (OSError, subprocess.SubprocessError):
            pass
        sys.exit(1)
