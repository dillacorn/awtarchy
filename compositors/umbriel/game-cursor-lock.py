#!/usr/bin/env python3
"""Manage only Awtarchy's Umbriel game pointer confinement rules."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib

OFF = b"# Awtarchy game cursor lock: disabled.\n"
ON = b"""# Awtarchy game cursor lock: enabled.
# Never match every Wine executable or the Steam launcher.
[[window_rule]]
match.app_id = "^(gamescope|steam_app_[1-9][0-9]*)$"
match.is_dialog = false
confine_pointer = true

[[window_rule]]
match.content_type = "game"
match.is_dialog = false
confine_pointer = true
"""
RULES = tomllib.loads(ON.decode())["window_rule"]


def paths():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        raise ValueError("XDG_RUNTIME_DIR required")
    root = Path(runtime)
    if (root.is_symlink() or not root.is_dir()
            or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077):
        raise ValueError("Unsafe XDG_RUNTIME_DIR")
    return (config / "umbriel/awtarchy/config/game-cursor-rules.toml",
            root / "awtarchy-umbriel-game-cursor-lock-state",
            root / "awtarchy-umbriel-game-cursor-lock.lock")


def safe_file(path):
    return (not path.is_symlink() and path.is_file()
            and path.stat().st_uid == os.getuid() and path.stat().st_nlink == 1)


def current(path):
    if not safe_file(path):
        raise ValueError("Unowned or unavailable game cursor rules")
    data = path.read_bytes()
    if data == ON:
        return "enabled"
    if data == OFF:
        return "disabled"
    raise ValueError("Customized game cursor rules preserved; refusing to overwrite")


def atomic_write(path, payload):
    parent = path.parent
    if (parent.is_symlink() or not parent.is_dir()
            or parent.stat().st_uid != os.getuid() or path.is_symlink()
            or (path.exists() and not safe_file(path))):
        raise ValueError("Unsafe game cursor preference destination")
    fd, temporary = tempfile.mkstemp(dir=parent, prefix=".awtarchy-game-cursor-")
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def ipc(*args):
    return subprocess.run(["umbriel", *args], capture_output=True,
                          text=True, timeout=12, check=True)


def verify_effective(state):
    reply = json.loads(ipc("config", "get", "window_rule", "--json").stdout)
    if not isinstance(reply, dict) or reply.get("override") is not False:
        raise ValueError("Active window-rule override or unavailable rule state")
    rules = reply.get("value")
    if not isinstance(rules, list) or any(not isinstance(rule, dict) for rule in rules):
        raise ValueError("Unexpected active window rules")
    # Verify our exact selectors in the active rules; do not reset anyone's
    # unrelated rules or claim to override independent user confinement rules.
    for expected in RULES:
        found = [rule for rule in rules
                 if rule.get("match") == expected["match"]
                 and "confine_pointer" in rule]
        if state == "enabled":
            if not found or found[-1].get("confine_pointer") is not True:
                raise ValueError("Game cursor lock rules are not active")
        elif any(rule.get("confine_pointer") is True for rule in found):
            raise ValueError("Custom or stale game cursor lock rule is still active")


def run(args):
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel"
            or not os.environ.get("WAYLAND_DISPLAY") or os.geteuid() == 0):
        raise ValueError("An unprivileged Umbriel session is required")
    if args not in (["status"], ["toggle"], ["set", "on"], ["set", "off"]):
        raise ValueError("Usage: game-cursor-lock.py status|toggle|set on|off")
    file, state_file, lock = paths()
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        import stat
        st = os.fstat(fd)
        if st.st_uid != os.getuid() or not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError("Unsafe game cursor lock file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        previous = current(file)
        verify_effective(previous)
        if args == ["status"]:
            print(previous)
            return
        target = ("disabled" if previous == "enabled" else "enabled") if args == ["toggle"] else (
            "enabled" if args[1] == "on" else "disabled")
        if previous != target:
            atomic_write(file, ON if target == "enabled" else OFF)
            try:
                ipc("config", "validate")
                ipc("msg", "config-reload")
                verify_effective(target)
                atomic_write(state_file, (target + "\n").encode())
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                try:
                    if current(file) != target:
                        raise ValueError("Preference changed externally; preserving it")
                    atomic_write(file, ON if previous == "enabled" else OFF)
                    ipc("msg", "config-reload")
                    verify_effective(previous)
                except (OSError, ValueError, subprocess.SubprocessError) as rollback:
                    raise ValueError(f"Update failed: {error}; rollback unverified: {rollback}") from rollback
                raise
        else:
            atomic_write(state_file, (target + "\n").encode())
        print(target)
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        run(sys.argv[1:])
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print("Umbriel game cursor lock: " + str(error), file=sys.stderr)
        sys.exit(1)
