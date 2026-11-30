#!/usr/bin/env python3
"""Native Umbriel noalt/mouse/vm submaps with verified IPC and bar state."""
from __future__ import annotations

import fcntl
import json
import re
import stat
import tomllib
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import mouse_modifier

MODES = {"default", "noalt", "mouse", "vm"}


def active() -> str:
    try:
        result = subprocess.run(["umbriel", "submap", "--json"], check=True,
                                capture_output=True, text=True, timeout=5)
        value = json.loads(result.stdout)
        if isinstance(value, dict):
            if "err" in value:
                raise ValueError(str(value["err"]))
            value = value.get("ok")
        mode = "default" if value is None else value
        if not isinstance(mode, str) or mode not in MODES:
            raise ValueError("Unexpected native Umbriel submap: " + repr(mode))
        return mode
    except (ValueError, OSError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, json.JSONDecodeError):
        clear_unverified_state()
        raise


def state_file() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        raise ValueError("XDG_RUNTIME_DIR unavailable")
    directory = Path(runtime)
    st = directory.stat()
    if (not directory.is_dir() or directory.is_symlink()
            or st.st_uid != os.getuid() or st.st_mode & 0o077):
        raise ValueError("Unsafe XDG_RUNTIME_DIR")
    return directory / "awtarchy-umbriel-submap"


def clear_unverified_state():
    """An old runtime indicator cannot stand in for unavailable native IPC."""
    try:
        target = state_file()
        if (target.is_symlink() or target.exists() and
                (not target.is_file() or target.stat().st_uid != os.getuid())):
            return
        target.unlink(missing_ok=True)
    except (ValueError, OSError):
        # No trusted directory/file, so no pathname may be modified.
        pass


def publish(mode: str):
    target = state_file()
    if (target.is_symlink() or target.exists()
            and (not target.is_file() or target.stat().st_uid != os.getuid())):
        raise ValueError("Unsafe existing submap state")
    fd, path = tempfile.mkstemp(prefix=".awtarchy-submap-", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(mode if mode != "default" else "")
            out.flush()
            os.fsync(out.fileno())
        os.replace(path, target)
    finally:
        if os.path.lexists(path):
            os.unlink(path)



def preference_file() -> Path:
    """Persist the verified native mode, never a stale Quickshell label."""
    base = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    if not base.is_absolute() or base.is_symlink():
        raise ValueError("Unsafe Umbriel state home")
    base.mkdir(parents=True, mode=0o700, exist_ok=True)
    private = base / "awtarchy"
    private.mkdir(mode=0o700, exist_ok=True)
    for directory in (base, private):
        st = directory.stat()
        if (directory.is_symlink() or not directory.is_dir()
                or st.st_uid != os.getuid() or st.st_mode & 0o022):
            raise ValueError("Unsafe Umbriel state directory: " + str(directory))
    target = private / "umbriel-submap"
    if (target.is_symlink() or target.exists() and
            (not target.is_file() or target.stat().st_uid != os.getuid())):
        raise ValueError("Unsafe Umbriel preference file")
    return target


def remembered_mode() -> str:
    target = preference_file()
    if not target.exists():
        return "default"
    data = target.read_text(encoding="utf-8")
    if data in ("", "\n"):
        return "default"
    for mode in MODES - {"default"}:
        if data in (mode, mode + "\n"):
            return mode
    print("Awtarchy Umbriel submap: ignoring malformed preference",
          file=sys.stderr)
    return "default"


def save_preference(mode: str):
    target = preference_file()
    if mode not in MODES:
        raise ValueError("Invalid saved native submap")
    value = mode + "\n" if mode != "default" else ""
    fd, path = tempfile.mkstemp(prefix=".awtarchy-submap-", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            os.fchmod(out.fileno(), 0o600)
            out.write(value)
            out.flush()
            os.fsync(out.fileno())
        os.replace(path, target)
    finally:
        if os.path.lexists(path):
            os.unlink(path)


def ipc(*args):
    return subprocess.run(["umbriel", *args], check=True,
                          capture_output=True, text=True, timeout=5)


def pointer_modifier():
    value = json.loads(ipc("config", "get", "general.mod_key", "--json").stdout)
    if isinstance(value, dict) and "ok" in value:
        value = value["ok"]
    if (not isinstance(value, dict) or not isinstance(value.get("value"), str)
            or type(value.get("override")) is not bool):
        raise ValueError("Umbriel did not report its native pointer modifier and override")
    return value["value"], value["override"]


MODIFIER_LINE = re.compile(
    r"^([ \t]*)(# ?)?(mod_key[ \t]*=[ \t]*.+?)[ \t]+# Awtarchy (default mode|alternate modes)[ \t]*(\r?\n|$)"
)


def modifier_config():
    base = Path(os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config"))
    if not base.is_absolute():
        raise ValueError("Unsafe Umbriel configuration home")
    path = base / "umbriel/awtarchy/config/config.toml"
    for directory in (base, *reversed(path.parents[:3])):
        info = directory.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o022):
            raise ValueError("Unsafe Umbriel configuration directory: " + str(directory))
    return path


def read_config(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(source.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o022
                or info.st_size > 2 * 1024 * 1024):
            raise ValueError("Unsafe Umbriel modifier configuration")
        return source.read(2 * 1024 * 1024 + 1), stat.S_IMODE(info.st_mode)


def select_modifier(original, mode):
    lines = original.decode("utf-8").splitlines(keepends=True)
    before = tomllib.loads(original.decode("utf-8"))
    slots = {}
    for index, line in enumerate(lines):
        match = MODIFIER_LINE.fullmatch(line)
        if match:
            if match[4] in slots:
                raise ValueError("Duplicate Umbriel modifier choice")
            slots[match[4]] = (index, match)
    if not slots:
        return original, None
    if set(slots) != {"default mode", "alternate modes"}:
        raise ValueError("Keep both modifier labels or use one plain mod_key")
    if sum(match[2] is None for _, match in slots.values()) != 1:
        raise ValueError("Exactly one modifier choice must be active")
    label = "default mode" if mode == "default" else "alternate modes"
    desired = None
    for name, (index, match) in slots.items():
        value = tomllib.loads(match[3]).get("mod_key")
        if not isinstance(value, str):
            raise ValueError("Native mod_key must be a string")
        if match[2] is None and before.get("general", {}).get("mod_key") != value:
            raise ValueError("Modifier choice is not the active [general].mod_key")
        if name == label:
            desired = value
        if (match[2] is None) != (name == label):
            prefix = len(match[1])
            line = lines[index]
            lines[index] = line[:prefix] + (
                line[prefix + len(match[2]):] if match[2] else "# " + line[prefix:])
    candidate = "".join(lines).encode("utf-8")
    before["general"]["mod_key"] = desired
    if tomllib.loads(candidate.decode("utf-8")) != before:
        raise ValueError("Refusing to change settings outside [general].mod_key")
    return candidate, desired


def write_config(path, expected, data, permissions):
    fd, name = tempfile.mkstemp(prefix=".awtarchy-modifier-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), permissions)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if read_config(path) != (expected, permissions):
            raise ValueError("Umbriel configuration changed; preserving the newer edit")
        os.replace(name, path)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def same_modifier(actual, desired):
    aliases = {"logo": "super", "win": "super", "control": "ctrl"}
    return aliases.get(actual.casefold(), actual.casefold()) == aliases.get(
        desired.casefold(), desired.casefold())


def apply_pointer_modifier(mode):
    path = modifier_config()
    original, permissions = read_config(path)
    candidate, desired = select_modifier(original, mode)
    active_value, override = pointer_modifier()
    if candidate == original and not override and (
            desired is None or same_modifier(active_value, desired)):
        return
    written = False
    try:
        if candidate != original:
            write_config(path, original, candidate, permissions)
            written = True
        ipc("config", "validate")
        ipc("msg", "config-reload")
        if override:
            ipc("config", "unset", "general.mod_key")
        active_value, override = pointer_modifier()
        if override or (desired is not None and not same_modifier(active_value, desired)):
            raise ValueError("Umbriel did not activate the configured modifier")
    except (ValueError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        if written:
            try:
                write_config(path, candidate, original, permissions)
                ipc("config", "validate")
                ipc("msg", "config-reload")
            except (ValueError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                raise ValueError("Umbriel modifier rollback could not be confirmed: " + str(error)) from error
        raise


def transition(current: str, target: str):
    applied = False
    try:
        # Release the previous virtual keyboard before switching native policy.
        mouse_modifier.stop()
        apply_pointer_modifier(target)
        applied = True
        current = active()
        if current != target:
            if current != "default":
                subprocess.run(["umbriel", "msg", "submap", "reset"],
                               check=True, capture_output=True, text=True, timeout=5)
                if active() != "default":
                    raise ValueError("Umbriel did not clear the previous submap")
            if target != "default":
                subprocess.run(["umbriel", "msg", "submap", target],
                               check=True, capture_output=True, text=True, timeout=5)
        actual = active()
        if actual != target:
            raise ValueError("Umbriel rejected submap: expected " + target + ", got " + actual)
        apply_pointer_modifier(actual)
        if actual == "mouse":
            value, override = pointer_modifier()
            if override:
                raise ValueError("Unverified native mouse modifier")
            mouse_modifier.start(value)
        publish(actual)
    except (ValueError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # Recover against the actual native mode, including a partial transition.
        try:
            mouse_modifier.stop()
            actual = active()
            # Never leave a failed modifier-free mode advertised as working.
            was_mouse = actual == "mouse"
            if was_mouse:
                ipc("msg", "submap", "reset")
                actual = active()
                if actual == "mouse":
                    raise ValueError("Failed to leave unavailable mouse mode")
            if applied or was_mouse:
                apply_pointer_modifier(actual)
            publish(actual)
        except (ValueError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as recovery:
            print("Awtarchy Umbriel pointer recovery: " + str(recovery), file=sys.stderr)
        raise


def restore():
    remembered = remembered_mode()
    current = active()
    # Only restore onto a fresh default session, not a user's native mode.
    target = remembered if current == "default" else current
    transition(current, target)


def command(action: str, name: str | None = None):
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel"
            or not os.environ.get("WAYLAND_DISPLAY")):
        raise ValueError("Active Umbriel session required")
    lock = state_file().with_name("awtarchy-umbriel-mode.lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_nlink != 1 or info.st_mode & 0o077):
            raise ValueError("Unsafe Umbriel mode lock")
        fcntl.flock(handle, fcntl.LOCK_EX if action == "reset-mouse" else
                    fcntl.LOCK_EX | fcntl.LOCK_NB)
        command_locked(action, name)


def command_locked(action, name):
    if action == "restore":
        restore()
        return
    if action == "reset-mouse":
        mouse_modifier.stop()
        if active() == "mouse":
            transition("mouse", "default")
            save_preference("default")
        return
    try:
        current = active()
    except (ValueError, OSError, subprocess.SubprocessError):
        mouse_modifier.stop()
        raise
    if action in ("status", "sync"):
        if current == "mouse":
            try:
                if not mouse_modifier.running():
                    raise ValueError("Mouse mode has no active virtual modifier; toggle it again")
            except (ValueError, OSError):
                clear_unverified_state()
                raise
        publish(current)
        print(current)
        return
    if action == "toggle" and name not in MODES - {"default"}:
        raise ValueError("Unknown target submap")
    if action not in ("toggle", "reset"):
        raise ValueError("Usage: mode-control.py status|sync|restore|reset|toggle noalt|mouse|vm")
    target = name if action == "toggle" and current != name else "default"
    transition(current, target)
    actual = target
    save_preference(actual)
    if actual != current and shutil.which("notify-send"):
        label = (current + " submap: OFF" if actual == "default"
                 else actual + " submap: ON")
        subprocess.Popen(["notify-send", "-a", "Awtarchy",
                          "-h", "boolean:transient:true", "-t", "1000",
                          label], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)


if __name__ == "__main__":
    try:
        argv = sys.argv[1:]
        if argv in (["status"], ["sync"], ["reset"], ["restore"], ["reset-mouse"]):
            command(argv[0])
        elif len(argv) == 2 and argv[0] == "toggle":
            command(argv[0], argv[1])
        else:
            raise ValueError("Usage: mode-control.py status|sync|restore|reset|toggle noalt|mouse|vm")
    except (ValueError, OSError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        print("Awtarchy Umbriel submap: " + str(exc), file=sys.stderr)
        sys.exit(1)
