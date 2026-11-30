"""Shared Bibata variant, preference and application settings helpers."""
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile

HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or HOME / ".cache") / "awtarchy"
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
STATE = CACHE / "quickshell-state.json"
ICON_ROOT = Path(os.environ.get("AWTARCHY_CURSOR_ICON_ROOT") or "/usr/share/icons")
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


def native_cursor_owned(component):
    """Read explicit ownership from the editable native profile."""
    if component not in ("sway", "umbriel"):
        raise ValueError("Invalid cursor compositor")
    leaf = "config.toml" if component == "umbriel" else "config"
    profile = CONFIG / component / "awtarchy/config" / leaf
    body, _ = snapshot(profile)
    if body is None:
        return False  # older profiles retain their existing UI behavior
    prefix = "# Awtarchy cursor ownership:"
    values = [line.strip()[len(prefix):].strip()
              for line in body.decode("utf-8").splitlines()
              if line.strip().startswith(prefix)]
    if not values:
        return False
    if len(values) != 1 or values[0] not in ("native", "quick-settings"):
        raise ValueError("Invalid Awtarchy cursor ownership in " + str(profile))
    return values[0] == "native"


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
