#!/usr/bin/env python3
"""Native Umbriel noalt/mouse/vm submaps with verified IPC and bar state."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile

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


def pointer_modifier() -> str:
    result = subprocess.run(["umbriel", "config", "get", "general.mod_key", "--json"],
                            check=True, capture_output=True, text=True, timeout=5)
    value = json.loads(result.stdout)
    if isinstance(value, dict) and "ok" in value:
        value = value["ok"]
    if not isinstance(value, dict) or not isinstance(value.get("value"), str):
        raise ValueError("Umbriel did not report its native pointer modifier")
    return value["value"]


def apply_pointer_modifier(mode: str):
    # Managed keyboard chords name modifiers explicitly, never using Mod.
    desired = "Alt" if mode == "default" else "Super"
    if pointer_modifier() == desired:
        return
    subprocess.run(["umbriel", "config", "set", "general.mod_key", json.dumps(desired)],
                   check=True, capture_output=True, text=True, timeout=5)
    if pointer_modifier() != desired:
        raise ValueError("Umbriel did not confirm pointer modifier " + desired)


def transition(current: str, target: str):
    try:
        # Do not change submap if the native modifier operation is unsupported.
        apply_pointer_modifier(target)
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
        publish(actual)
    except (ValueError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # Recover against the actual native mode, including a partial transition.
        try:
            actual = active()
            publish(actual)
            apply_pointer_modifier(actual)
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
    if action == "restore":
        restore()
        return
    current = active()
    if action in ("status", "sync"):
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
        if argv in (["status"], ["sync"], ["reset"], ["restore"]):
            command(argv[0])
        elif len(argv) == 2 and argv[0] == "toggle":
            command(argv[0], argv[1])
        else:
            raise ValueError("Usage: mode-control.py status|sync|restore|reset|toggle noalt|mouse|vm")
    except (ValueError, OSError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        print("Awtarchy Umbriel submap: " + str(exc), file=sys.stderr)
        sys.exit(1)
