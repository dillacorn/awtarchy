#!/usr/bin/env python3
"""Apply Awtarchy's saved Bibata choice through Umbriel native IPC."""
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

# In an installed profile the module is adjacent. In the source checkout
# it lives one level above both compositor adapters.
sys.path.append(str(Path(__file__).resolve().parent.parent))
from cursor_common import (
    CACHE, CONFIG, DATA, ICON_ROOT, VARIANTS, atomic_replace, command,
    native_cursor_owned, optional_application_settings, prepare_files, saved_variant, variant_for,
)

STATE_WRITER = CONFIG / "umbriel/awtarchy/scripts/application-state.sh"
KEY = "input.cursor.theme"


def active():
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel"
            or not os.environ.get("WAYLAND_DISPLAY")):
        raise RuntimeError("Cursor settings require the active Umbriel session")


def get_native(key):
    reply = json.loads(command(["umbriel", "config", "get", key, "--json"]))
    if isinstance(reply, dict) and "ok" in reply:
        reply = reply["ok"]
    if not isinstance(reply, dict) or "value" not in reply or type(reply.get("override")) is not bool:
        raise ValueError("Unexpected Umbriel configuration response for " + key)
    return reply


def set_native(theme):
    command(["umbriel", "config", "set", KEY, json.dumps(theme)])


def apply(variant, persist):
    theme = VARIANTS[variant]
    previous = get_native(KEY)
    if not isinstance(previous["value"], str):
        raise ValueError("Unexpected Umbriel cursor theme")
    size = get_native("input.cursor.size")["value"]
    if type(size) is not int or not 1 <= size <= 512:
        raise ValueError("Unexpected Umbriel cursor size")
    if not any((root / theme / "cursors").is_dir() for root in (ICON_ROOT, DATA / "icons")):
        raise ValueError("Bibata cursor theme unavailable: " + theme)
    if persist and (not STATE_WRITER.is_file() or STATE_WRITER.is_symlink()):
        raise ValueError("Umbriel preference writer unavailable")
    changes = prepare_files(theme)
    applied = []
    try:
        set_native(theme)
        if get_native(KEY)["value"] != theme:
            raise RuntimeError("Umbriel did not confirm the selected cursor theme")
        for path, before, after, mode in changes:
            atomic_replace(path, before, after, mode)
            applied.append((path, before, after, mode))
        if persist:
            command(["bash", str(STATE_WRITER), "set-cursor-theme", variant])
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        for path, before, after, mode in reversed(applied):
            try:
                atomic_replace(path, after, before, mode)
            except (OSError, RuntimeError, ValueError) as exc:
                print("Cursor settings rollback failed: " + str(exc), file=sys.stderr)
        try:
            current = get_native(KEY)
            if current["value"] == theme and current != previous:
                if previous["override"]:
                    set_native(previous["value"])
                else:
                    command(["umbriel", "config", "unset", KEY])
                if get_native(KEY) != previous:
                    raise RuntimeError("Umbriel cursor rollback not confirmed")
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
            print("Native cursor rollback failed: " + str(exc), file=sys.stderr)
        raise
    optional_application_settings(theme, size)


def main(args):
    active()
    if args == ["status"]:
        print("native" if native_cursor_owned("umbriel") else variant_for(get_native(KEY)["value"]))
        return
    if args != ["reapply"] and not (len(args) == 2 and args[0] == "set" and args[1] in VARIANTS):
        raise ValueError("Usage: cursor-theme.py status|reapply|set <variant>")
    CACHE.mkdir(parents=True, exist_ok=True)
    lock = CACHE / "umbriel-cursor.lock"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError("Unsafe Umbriel cursor lock")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if native_cursor_owned("umbriel"):
            if args != ["reapply"]:
                raise ValueError("Native configuration owns the cursor theme; select quick-settings ownership to use Bibata controls")
            # This explicit ownership selection releases only the exact cursor
            # theme override; all other runtime overrides remain untouched.
            if get_native(KEY)["override"]:
                command(["umbriel", "config", "unset", KEY])
                if get_native(KEY)["override"]:
                    raise RuntimeError("Umbriel did not release the cursor theme override")
            return
        if args == ["reapply"]:
            variant = saved_variant()
            if variant is None:
                # A user's explicit native theme wins when there is no
                # Awtarchy selection. Empty is Umbriel's environment default.
                if get_native(KEY)["value"]:
                    return
                inherited = os.environ.get("XCURSOR_THEME", "")
                if inherited and not variant_for(inherited):
                    return
                variant = variant_for(inherited) or "classic"
            apply(variant, False)
        else:
            saved_variant()  # Refuse corrupt shared state before native writes.
            apply(args[1], True)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print("Umbriel cursor: " + str(exc), file=sys.stderr)
        sys.exit(1)
