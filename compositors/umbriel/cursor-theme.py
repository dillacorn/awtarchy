#!/usr/bin/env python3
"""Apply Awtarchy's shared Bibata preference to the active Umbriel session.

Use the native runtime override and replay the shared saved preference at
login. Never edit a user's Umbriel TOML or inactive Hyprland/Sway files.
"""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "awtarchy"
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
STATE = CACHE / "quickshell-state.json"
STATE_WRITER = CONFIG / "umbriel/awtarchy/scripts/application-state.sh"
ICON_ROOT = Path(os.environ.get("AWTARCHY_CURSOR_ICON_ROOT") or "/usr/share/icons")
KEY = "input.cursor.theme"
VARIANTS = {
    color + shape + hand:
    "Bibata-" + ("Original" if shape else "Modern") + "-" + color.title()
    + ("-Right" if hand else "")
    for color in ("ice", "classic", "amber")
    for shape in ("", "-sharp")
    for hand in ("", "-right")
}


def command(args, *, env=None):
    result = subprocess.run(args, capture_output=True, text=True, timeout=10, env=env)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip()
                           or f"{args[0]} failed ({result.returncode})")
    return result.stdout.strip()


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


def variant_for(theme):
    return next((name for name, value in VARIANTS.items() if value == theme), "")


def saved_variant():
    if STATE.is_symlink() or (STATE.exists() and not STATE.is_file()):
        raise ValueError("Unsafe saved cursor preference")
    if not STATE.exists():
        return None
    data = json.loads(STATE.read_text())
    if not isinstance(data, dict):
        raise ValueError("Invalid Quickshell state")
    value = data.get("cursor_variant")
    if value is not None and value not in VARIANTS:
        raise ValueError("Invalid saved cursor variant")
    return value


def snapshot(path):
    # Never follow a custom symlink or replace another user's settings.
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("Unsafe cursor settings file: " + str(path))
    if not path.exists():
        return None, 0o600
    info = path.stat()
    if info.st_uid != os.getuid():
        raise ValueError("Cursor settings file is not user-owned: " + str(path))
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def atomic_replace(path, expected, body, mode):
    if snapshot(path)[0] != expected:
        raise RuntimeError("Cursor settings changed concurrently: " + str(path))
    if body is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.parent.resolve() != path.parent.absolute():
        raise ValueError("Linked cursor settings directory: " + str(path.parent))
    fd, temporary = tempfile.mkstemp(prefix=".awtarchy-cursor-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        if snapshot(path)[0] != expected:
            raise RuntimeError("Cursor settings changed concurrently: " + str(path))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def prepare_files(theme):
    # Update only the existing managed fields. Standalone installations
    # need not have GTK3, nwg-look or Xresources files.
    fields = (
        (CONFIG / "gtk-3.0/settings.ini", r"^gtk-cursor-theme-name=.*$", "gtk-cursor-theme-name="),
        (DATA / "nwg-look/gsettings", r"^cursor-theme=.*$", "cursor-theme="),
        (HOME / ".Xresources", r"^Xcursor\.theme:.*$", "Xcursor.theme: "),
        (DATA / "icons/default/index.theme", r"^Inherits=.*$", "Inherits="),
    )
    changes = []
    for path, pattern, prefix in fields:
        before, mode = snapshot(path)
        if before is None:
            if path.name != "index.theme":
                continue
            after = ("[Icon Theme]\nInherits=" + theme + "\n").encode()
        else:
            text = before.decode("utf-8")
            after_text, count = re.subn(pattern, prefix + theme, text, flags=re.MULTILINE)
            if count > 1:
                raise ValueError("Ambiguous cursor setting in " + str(path))
            if count == 0:
                if path.name == "index.theme":
                    # Preserve arbitrary existing theme metadata and avoid
                    # inventing an Inherits entry in a different INI section.
                    raise ValueError("Existing default icon theme lacks an Inherits field")
                continue
            after = after_text.encode()
        if before != after:
            changes.append((path, before, after, mode))
    return changes


def optional_application_settings(theme, size):
    # The compositor already confirmed the live theme. Existing client
    # processes may retain their own cursors until restarted.
    environment = dict(os.environ, XCURSOR_THEME=theme, XCURSOR_SIZE=str(size))
    commands = (
        ["gsettings", "set", "org.gnome.desktop.interface", "cursor-theme", theme],
        ["gsettings", "set", "org.gnome.desktop.interface", "cursor-size", str(size)],
        ["flatpak", "override", "--user", "--env=GTK_CURSOR_THEME=" + theme],
        ["systemctl", "--user", "set-environment", "XCURSOR_THEME=" + theme,
         "XCURSOR_SIZE=" + str(size)],
        ["dbus-update-activation-environment", "--systemd", "XCURSOR_THEME", "XCURSOR_SIZE"],
    )
    for args in commands:
        if shutil.which(args[0]):
            try:
                command(args, env=environment)
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                print(f"Cursor applied; {args[0]} refresh unavailable: {exc}", file=sys.stderr)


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
        print(variant_for(get_native(KEY)["value"]))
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
                variant = variant_for(inherited) or "ice"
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
