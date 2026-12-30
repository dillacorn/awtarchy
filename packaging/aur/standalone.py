#!/usr/bin/python3 -I
"""Package-managed Awtarchy application; the full desktop overlay is optional."""
import argparse
from pathlib import Path
import os
import re
import stat
import subprocess
import sys

ASSETS = Path(__file__).resolve().parent
VAUR_HELPER = ASSETS / "awtarchy-vaur.py"
SCANNER = Path("/usr/bin/aur-scan")
VERSION = ASSETS / "standalone-version"
MENU = ASSETS / "menu.sh"
HANDOFF_ENV = "AWTARCHY_PACKAGE_HANDOFF"
NAME = re.compile(r"[A-Za-z0-9@_+][A-Za-z0-9@._+-]{0,255}\Z")
UPDATE_HELP = ("This Awtarchy application is managed by pacman. "
               "Upgrade it with your usual full system/AUR update; "
               "the Git self-updater is only available to the managed desktop.")


OVERLAY_GUIDE = (
    "Awtarchy also offers a complete managed desktop overlay for Arch Linux and CachyOS.\n"
    "The package does not install that overlay or change your desktop.\n"
    "To intentionally install the full overlay, review the official installation guide:\n"
    "https://github.com/dillacorn/awtarchy/blob/main/INSTALL.md\n"
    "If the full overlay is already installed, the management menu opens it automatically.\n"
    "Do not run the full installer on a desktop you intend to preserve; isolated sessions are not supported yet."
)


def overlay_guide():
    print(OVERLAY_GUIDE)
    return 0


def version():
    try:
        return VERSION.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return "development source"


def run(argv, *, env=None):
    try:
        result = subprocess.run(argv, check=False, env=env).returncode
        return 128 - result if result < 0 else result
    except KeyboardInterrupt:
        print("\nRequest canceled.", file=sys.stderr)
        return 130
    except OSError as error:
        print(f"Unable to run {argv[0]}: {error}", file=sys.stderr)
        return 1


def vaur(*args):
    if not VAUR_HELPER.is_file():
        print("VAUR helper unavailable. Repair the Awtarchy package.", file=sys.stderr)
        return 1
    return run(["/usr/bin/python3", "-I", str(VAUR_HELPER), *args])


def scanner_available():
    return SCANNER.is_file() and os.access(SCANNER, os.X_OK)


def scanner(*args):
    if not scanner_available():
        print("Local aur-scanner is unavailable. Install aur-scanner before requesting a scan or protected build.",
              file=sys.stderr)
        return 1
    return run([str(SCANNER), *args])


def status():
    if scanner_available():
        try:
            result = subprocess.run([str(SCANNER), "--version"], capture_output=True,
                                    text=True, timeout=2, check=True)
            print("Local aur-scanner: " + (result.stdout.splitlines() or ["available"])[0])
        except (OSError, subprocess.SubprocessError, UnicodeError):
            print("Local aur-scanner: unavailable")
    else:
        print("Local aur-scanner: unavailable (optional dependency)")
    return vaur("status")


def valid_names(names):
    return 0 < len(names) <= 128 and all(NAME.fullmatch(name) for name in names)


def security(action, names=()):
    names = list(dict.fromkeys(names))
    if action in ("report", "check", "install"):
        if not valid_names(names) or (action == "check" and len(names) != 1):
            print("Enter exact AUR package names (one for check; maximum 128 for report/install).",
                  file=sys.stderr)
            return 2
    elif names:
        print("Unexpected package arguments.", file=sys.stderr)
        return 2
    if action == "status":
        return status()
    if action == "enable":
        print("VAUR advisory checks send requested AUR package names to VAUR and the official AUR. "
              "Local aur-scanner remains required for protected builds.", flush=True)
        return vaur("enable")
    if action in ("disable", "report"):
        return vaur(action, *names)
    if action == "help":
        return scanner("-h")
    if action == "audit":
        return scanner("system", "--rescan")
    if action == "check":
        return scanner("check", *names)
    if action == "install":
        if not sys.stdin.isatty():
            print("Protected installation requires an interactive terminal.", file=sys.stderr)
            return 2
        if not scanner_available():
            print("Local aur-scanner is unavailable; no AUR build attempted.", file=sys.stderr)
            return 1
        # Consent is local and remembered by the shared helper. Missing or
        # invalid preference/state is never treated as permission to bypass it.
        for args in (("offer-existing",), ("gate", *names)):
            result = vaur(*args)
            if result != 0:
                print("AUR request deferred; no package build attempted.", file=sys.stderr)
                return 130 if result == 130 else 1
        return scanner("install", *names)
    return 2


def safe_label(value):
    # Session strings are environment hints, not proof of compatibility.
    return "".join(c if c.isprintable() else "?" for c in value)[:120] or "Unknown"


def os_release(path=Path("/etc/os-release")):
    fields = {}
    try:
        with path.open(encoding="utf-8") as stream:
            for line in stream.read(16384).splitlines():
                name, sep, value = line.partition("=")
                if sep and name in ("ID", "ID_LIKE", "PRETTY_NAME"):
                    fields[name] = value.strip().strip('"').strip("'")
    except (OSError, UnicodeError):
        pass
    return fields


def trusted_parent_dirs(path):
    # Require a direct path through directories controlled by this user or
    # root. A root-owned sticky directory (such as /tmp) may contain a private
    # directory owned by the user. Do not execute through symlinked parents.
    if not path.is_absolute() or ".." in path.parts:
        return False
    try:
        for parent in path.parents:
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid not in (0, os.getuid()):
                return False
            if info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX):
                return False
    except OSError:
        return False
    return True


def owned_prefix(path, limit=4096):
    # Never follow symlinks or block on a FIFO supplied as user state.
    if not trusted_parent_dirs(path):
        return b""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o022):
                return b""
            return stream.read(limit)
    except OSError:
        return b""


def xdg_home(variable, default):
    value = os.environ.get(variable)
    return Path(value) if value and Path(value).is_absolute() else Path.home() / default


def overlay_launcher():
    return Path.home() / ".local/bin/awtarchy"


def overlay_state():
    launcher = overlay_launcher()
    runtime = xdg_home("XDG_DATA_HOME", ".local/share") / "awtarchy/awtarchy-runtime.sh"
    config = xdg_home("XDG_STATE_HOME", ".local/state") / "awtarchy/config-version"
    command_ok = (b"# Installed Awtarchy maintenance command and self-updater." in owned_prefix(launcher, 512).splitlines()
                  and os.access(launcher, os.X_OK))
    runtime_ok = b"# Internal Awtarchy install and maintenance runtime." in owned_prefix(runtime, 512).splitlines()
    config_ok = bool(re.search(rb"(?m)^revision=[0-9a-f]{40}$", owned_prefix(config)))
    if command_ok and runtime_ok and config_ok:
        return "managed"
    if any(os.path.lexists(path) for path in (launcher, runtime, config)):
        return "partial"
    return "absent"


def overlay_evidence():
    return {
        "managed": "Managed overlay records found. Desktop management uses the existing installation.",
        "partial": "Local Awtarchy files found, but a managed overlay was not verified. No migration attempted.",
        "absent": "No managed overlay records found.",
    }[overlay_state()]


def desktop_status():
    distro = os_release()
    desktop = os.environ.get("XDG_CURRENT_DESKTOP") or os.environ.get("DESKTOP_SESSION", "")
    session = os.environ.get("XDG_SESSION_TYPE", "")
    print("Desktop Manager")
    print("Distribution: " + safe_label(distro.get("PRETTY_NAME", distro.get("ID", ""))))
    print("Session (reported): " + safe_label(desktop))
    print("Session type (reported): " + safe_label(session))
    print("Arch package manager: " + ("available" if Path("/usr/bin/pacman").is_file() else "not detected"))
    for label, binary in (("Hyprland", "Hyprland"), ("Sway", "sway"), ("Umbriel", "umbriel"),
                          ("Quickshell", "quickshell")):
        available = os.access(Path("/usr/bin") / binary, os.X_OK)
        print(f"{label}: " + ("executable found" if available else "not detected in /usr/bin"))
    home = Path.home()
    if (home / ".local/share/omarchy").is_dir() or Path("/usr/share/omarchy").is_dir():
        print("Omarchy files detected (not proof of an active session).")
    if (xdg_home("XDG_CONFIG_HOME", ".config") / "noctalia").is_dir():
        print("Noctalia configuration directory detected (not proof of an active session).")
    print(overlay_evidence())
    print("Compatibility: not validated for this desktop. Isolated sessions are not available yet.")
    print("No desktop configuration, packages or services were changed.")
    return 0


def interactive_terminal():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        return False
    try:
        fd = os.open("/dev/tty", os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        os.close(fd)
        return True
    except OSError:
        return False


def menu(*args):
    if not interactive_terminal():
        print("Run awtarchy --help or awtarchy desktop status for noninteractive use.",
              file=sys.stderr)
        return 2
    if not MENU.is_file() or MENU.is_symlink():
        print("Shared menu unavailable. Repair the Awtarchy package.", file=sys.stderr)
        return 1
    return run(["/usr/bin/bash", str(MENU), *args])


def management_menu(*, desktop=False):
    # Only interactive management entrypoints delegate. Explicit package
    # commands (including status, version and updates) stay package-owned.
    if interactive_terminal() and os.environ.get(HANDOFF_ENV) != "1" and overlay_state() == "managed":
        # Never resolve the ambiguous awtarchy name through PATH. The command
        # and records were verified for this user; do not invoke the runtime
        # or updater directly. Use the v4.8.5-compatible compositor spelling.
        launcher = overlay_launcher()
        args = ["compositor"] if desktop else []
        return run(["/usr/bin/bash", str(launcher), *args], env={**os.environ, HANDOFF_ENV: "1"})
    return menu("desktop") if desktop else menu()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"Awtarchy {version()}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("version", help="show installed package version")
    commands.add_parser("package-menu", help="open the package menu without desktop handoff")
    desktop = commands.add_parser("desktop", help="desktop management and read-only compatibility status")
    desktop.add_argument("action", nargs="?", choices=("status",))
    desktop.add_argument("--overlay-state", action="store_true", help=argparse.SUPPRESS)
    commands.add_parser("overlay", help="show the full desktop overlay installation guide")
    commands.add_parser("update", help="show package-managed update instructions")
    commands.add_parser("self-update", help="show package-managed update instructions")
    aur = commands.add_parser("aur-security", help="local scanner and optional VAUR advice")
    aur.add_argument("action", nargs="?", default="status",
                     choices=("status", "check", "report", "audit", "install", "enable", "disable", "help"))
    aur.add_argument("packages", nargs="*")
    args = parser.parse_args(argv)
    if args.command == "version":
        print(f"Awtarchy {version()}")
        return 0
    if args.command in ("update", "self-update"):
        print(UPDATE_HELP)
        return 2
    if os.geteuid() == 0:
        print("Run Awtarchy as your desktop user, not root.", file=sys.stderr)
        return 2
    if args.command == "desktop":
        if args.overlay_state:
            if args.action is not None:
                desktop.error("choose status or --overlay-state, not both")
            print(overlay_state())
            return 0
        return desktop_status() if args.action == "status" else management_menu(desktop=True)
    if args.command == "overlay":
        return overlay_guide()
    if args.command == "aur-security":
        return security(args.action, args.packages)
    if args.command == "package-menu":
        return menu()
    return management_menu()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nRequest canceled.", file=sys.stderr)
        sys.exit(130)
