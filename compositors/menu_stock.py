#!/usr/bin/env python3
"""Retain bounded, hash-verified native stock for offline menu recovery.

A snapshot alone never authorizes repair. The menu also requires the installed
package, the compositor's managed checksum baseline, and a verified surviving
profile. Personalized or untracked files are not archived.
"""
import hashlib
import os
from pathlib import Path
import re
import tempfile

CRITICAL = {
    "sway": (
        # The native package login and TTY entrypoints are independent from
        # the managed Sway include. Preserve custom versions via the baseline.
        ".config/sway/config",
        ".local/bin/sway",
        ".config/sway/awtarchy/config/config",
        ".config/sway/awtarchy/scripts/session.sh",
        ".config/sway/awtarchy/scripts/quickshell.sh",
        ".config/sway/awtarchy/assets/awtarchy-login.mp3",
        ".config/quickshell/awtarchy-sway/shell.qml",
    ),
    "umbriel": (
        ".config/umbriel/config.toml",
        ".local/bin/umbriel",
        ".config/umbriel/awtarchy/config/config.toml",
        ".config/umbriel/awtarchy/scripts/session.sh",
        ".config/umbriel/awtarchy/scripts/quickshell.sh",
        ".config/umbriel/awtarchy/assets/awtarchy-login.mp3",
        ".config/quickshell/awtarchy-umbriel/shell.qml",
    ),
}
MAX_BYTES = 2_000_000


def snapshot_menu_stock(home: Path, compositor: str, recorded: dict) -> None:
    """Cache only currently installed stock matching a managed checksum."""
    if compositor not in CRITICAL:
        raise ValueError("Unknown recovery compositor")
    home = Path(home)
    uid = os.getuid()
    state = home / ".local/state/awtarchy"
    cache = state / (compositor + "-menu-stock")
    for directory in (home, home / ".local", home / ".local/state", state):
        if (directory.is_symlink() or not directory.is_dir()
                or directory.stat().st_uid != uid):
            print("Menu recovery snapshot skipped: unsafe state directory")
            return
    if cache.is_symlink() or (cache.exists() and (
            not cache.is_dir() or cache.stat().st_uid != uid
            or cache.stat().st_mode & 0o077)):
        print("Menu recovery snapshot skipped: unsafe cache directory")
        return
    try:
        cache.mkdir(mode=0o700, exist_ok=True)
    except OSError as error:
        print("Menu recovery snapshot unavailable: " + str(error))
        return
    for rel in CRITICAL[compositor]:
        expected = recorded.get(rel)
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            continue
        live = home / rel
        parent = home
        trusted = True
        for part in Path(rel).parts[:-1]:
            parent /= part
            if (parent.is_symlink() or not parent.is_dir()
                    or parent.stat().st_uid != uid):
                trusted = False
                break
        if not trusted or live.is_symlink() or not live.is_file():
            continue
        st = live.stat()
        if st.st_uid != uid or st.st_nlink != 1 or st.st_size > MAX_BYTES:
            continue
        body = live.read_bytes()
        if hashlib.sha256(body).hexdigest() != expected:
            continue
        dest = cache / (expected + ".stock")
        if dest.exists() or dest.is_symlink():
            continue
        name = None
        try:
            fd, name = tempfile.mkstemp(prefix=".awtarchy-menu-", dir=cache)
            with os.fdopen(fd, "wb") as output:
                os.fchmod(output.fileno(), 0o600)
                output.write(body)
                output.flush()
                os.fsync(output.fileno())
            os.link(name, dest, follow_symlinks=False)
        except FileExistsError:
            pass
        except OSError as error:
            print("Menu recovery stock skipped: " + rel + ": " + str(error))
        finally:
            if name and os.path.lexists(name):
                os.unlink(name)
