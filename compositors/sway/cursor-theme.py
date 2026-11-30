#!/usr/bin/env python3
"""Apply the saved Bibata variant to Sway's default seat.

Sway acknowledges native commands but does not expose live theme/size
readback through get_seats. Status is the saved preference, not live proof.
"""
import fcntl
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

sys.path.append(str(Path(__file__).resolve().parent.parent))
from cursor_common import (
    CACHE, CONFIG, DATA, ICON_ROOT, VARIANTS, atomic_replace, command,
    native_cursor_owned, optional_application_settings, prepare_files, saved_variant,
)

STATE_WRITER = CONFIG / "sway/awtarchy/scripts/application-state.sh"


def active():
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "sway"
            or not os.environ.get("SWAYSOCK") or not os.environ.get("WAYLAND_DISPLAY")):
        raise RuntimeError("Cursor settings require the active Sway session")


def native_size():
    # Sway exports the configured default seat's size to its children.
    # Do not silently reset a customized cursor to 24 if it is unavailable.
    raw = os.environ.get("XCURSOR_SIZE", "")
    if not raw.isdecimal() or not 1 <= int(raw) <= 512:
        raise ValueError("Sway cursor size unavailable; retaining existing settings")
    return int(raw)


def set_native(theme, size):
    seats = json.loads(command(["swaymsg", "-r", "-t", "get_seats"]))
    if not isinstance(seats, list) or not any(
            isinstance(seat, dict) and seat.get("name") == "seat0" for seat in seats):
        raise RuntimeError("Sway default seat is unavailable")
    reply = json.loads(command(["swaymsg", "-r", "-t", "command",
                                f"seat seat0 xcursor_theme {theme} {size}"]))
    if (not isinstance(reply, list) or not reply or
            any(not isinstance(item, dict) or item.get("success") is not True
                for item in reply)):
        raise RuntimeError("Sway rejected the selected cursor theme")


def apply(variant, persist):
    theme = VARIANTS[variant]
    size = native_size()
    if not any((root / theme / "cursors").is_dir() for root in (ICON_ROOT, DATA / "icons")):
        raise ValueError("Bibata cursor theme unavailable: " + theme)
    if persist and (not STATE_WRITER.is_file() or STATE_WRITER.is_symlink()):
        raise ValueError("Sway preference writer unavailable")
    changes = prepare_files(theme)
    applied = []
    # Prepare app settings first, so failure before the native command
    # can be rolled back without touching the compositor.
    accepted = False
    try:
        for path, before, after, mode in changes:
            atomic_replace(path, before, after, mode)
            applied.append((path, before, after, mode))
        set_native(theme, size)
        accepted = True
        if persist:
            command(["bash", str(STATE_WRITER), "set-cursor-theme", variant])
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
        for path, before, after, mode in reversed(applied):
            try:
                atomic_replace(path, after, before, mode)
            except (OSError, RuntimeError, ValueError) as exc:
                print("Cursor settings rollback failed: " + str(exc), file=sys.stderr)
        # IPC has no exact live cursor readback. Do not overwrite an unknown
        # prior theme while pretending to have restored it.
        if accepted:
            print("Sway accepted the cursor but its preference was not saved; reselect to retry.",
                  file=sys.stderr)
        raise
    optional_application_settings(theme, size)


def main(args):
    active()
    if args == ["status"]:
        print("native" if native_cursor_owned("sway") else (saved_variant() or ""))
        return
    if args != ["reapply"] and not (len(args) == 2 and args[0] == "set" and args[1] in VARIANTS):
        raise ValueError("Usage: cursor-theme.py status|reapply|set <variant>")
    CACHE.mkdir(parents=True, exist_ok=True)
    # Serialize cursor changes and login/reload restoration for Sway.
    lock = CACHE / "sway-cursor.lock"
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ValueError("Unsafe Sway cursor lock")
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        if native_cursor_owned("sway"):
            if args == ["reapply"]:
                return
            raise ValueError("Native configuration owns the cursor theme; select quick-settings ownership to use Bibata controls")
        variant = saved_variant()
        if args == ["reapply"]:
            # Without an explicit Awtarchy preference, the user's native
            # seat config remains authoritative.
            if variant is not None:
                apply(variant, False)
        else:
            apply(args[1], True)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        print("Sway cursor: " + str(exc), file=sys.stderr)
        sys.exit(1)
