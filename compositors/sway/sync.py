#!/usr/bin/env python3
"""Preview/apply Sway updates with preserve mode and explicit managed reset."""
import argparse
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from menu_stock import snapshot_menu_stock
from update_transaction import (ComponentTransaction, durable_replace, managed_mode,
                                regular_bytes, sync_dir)
from live_preview import (LivePreview, UserRollback, RecoveryRequired, AcceptedUpdateError,
                          LEGACY_SWAY_KEY, LEGACY_SWAY_BRIDGE)

# The broken 2026-11-13 trial updater forced manual staging of this exact
# initial component. Recognize only those original bytes when upgrading a
# still-untracked manual install; all other untracked QML stays protected.
LEGACY_MANUAL_INSTALL_HASHES = {
    ".config/quickshell/awtarchy-sway/SwayFlyoutWindow.qml": frozenset({
        "f2ade98dad43a0ca39564f1ccd45992c296ea0a8d08fb2bf82c69698965ff461",
    }),
}

# Exact Git blob IDs of prior stock trial compositor managers; do NOT upgrade
# any user-modified manager. This once-only adoption lets the menu refresh its
# own future source-check and activation behavior without a separate installer.
# These four Awtarchy-private helpers are required by Sway bindings and
# Quick Settings. Older baselines may predate their introduction, so safely
# stage an absent file from verified setup sources even when that key was
# never tracked. The managed Sway profile baseline itself must already exist.
# Never replace or adopt an existing personalized file.
MISSING_STOCK_RECOVERY_KEYS = frozenset({
    ".config/sway/awtarchy/scripts/awtwall.sh",
    ".config/sway/awtarchy/scripts/scheduler.sh",
    ".config/sway/awtarchy/scripts/hypr_quicksettings_core.sh",
    ".config/sway/awtarchy/scripts/hypr_quicksettings.sh",
})

LEGACY_MANAGER_GIT_BLOBS = frozenset({
    "77e494c9f8fe758b3cc26b26bb680d167f33cbc1",
    "f17db9840449b73c235b458314908f6b821ffb43",
    "14d085b3045ccb6654d9bd02684e880c83f6e850",
})


def git_blob_sha1(body: bytes):
    return hashlib.sha1(
        b"blob " + str(len(body)).encode("ascii") + b"\x00" + body
    ).hexdigest()

def sha(data):
    return hashlib.sha256(data).hexdigest()

def expected_files(repo, home, temporary):
    trial = repo / "compositors/sway"
    script = (trial / "setup.sh").read_text(encoding="utf-8")
    m = re.search(r"^sources=\(([^)]*)\)$", script, flags=re.MULTILINE)
    if not m:
        raise ValueError("Sway setup source manifest is unavailable")
    sources = shlex.split(m.group(1))
    if "config" not in sources or "sway-portals.conf" not in sources:
        raise ValueError("Sway managed source inventory changed")
    result = {}
    for name in sources:
        if "/" in name or not re.fullmatch(r"[a-zA-Z0-9._-]+", name):
            raise ValueError("Unsafe Sway source name")
        target = (
            home / ".config/sway/awtarchy/config/config" if name == "config" else
            home / ".config/sway/awtarchy/config/outputs" if name == "outputs" else
            home / ".config/xdg-desktop-portal/sway-portals.conf" if name == "sway-portals.conf" else
            home / ".config/xdg-desktop-portal-wlr/sway" if name == "screencast-chooser.conf" else
            home / ".config/sway/awtarchy/scripts" / name
        )
        source = (repo / "compositors" / name if name in ("cursor_common.py", "portal_session.py", "desktop-tools.py")
                  else trial / name)
        if source.is_symlink() or not source.is_file():
            raise ValueError("Unsafe Sway source file: " + str(source))
        content = source.read_bytes()
        if name == "config":
            marker = b"include ../workspaces"
            if content.count(marker) != 1:
                raise ValueError("Sway workspace include changed; cannot stage nested profile")
            content = content.replace(marker, b"include ../../workspaces")
        result[target] = content
    # The same default-applications helper serves Hyprland, Sway and Umbriel.
    shared_app = repo / "config/awtarchy/scripts/default_applications.py"
    if shared_app.is_symlink() or not shared_app.is_file():
        raise ValueError("Missing or unsafe shared default-applications helper")
    result[home / ".config/awtarchy/scripts/default_applications.py"] = shared_app.read_bytes()
    # Foot invocation is compositor-neutral: smtty must not depend on the
    # presence of a Hyprland script tree on Sway-only installations.
    shared_terminal = repo / "config/awtarchy/scripts/default_terminal.sh"
    if shared_terminal.is_symlink() or not shared_terminal.is_file():
        raise ValueError("Missing or unsafe shared terminal helper")
    result[home / ".config/awtarchy/scripts/default_terminal.sh"] = shared_terminal.read_bytes()
    shared_sound = repo / "config/awtarchy/scripts/screenshot_sound.sh"
    if shared_sound.is_symlink() or not shared_sound.is_file():
        raise ValueError("Missing or unsafe shared screenshot sound helper")
    result[home / ".config/awtarchy/scripts/screenshot_sound.sh"] = shared_sound.read_bytes()
    shared_login = repo / "config/awtarchy/scripts/login_sound.sh"
    if shared_login.is_symlink() or not shared_login.is_file():
        raise ValueError("Missing or unsafe shared login sound helper")
    result[home / ".config/awtarchy/scripts/login_sound.sh"] = shared_login.read_bytes()
    shared_foot = repo / "config/awtarchy/scripts/foot_theme_live.py"
    if shared_foot.is_symlink() or not shared_foot.is_file():
        raise ValueError("Missing or unsafe shared Foot theme helper")
    result[home / ".config/awtarchy/scripts/foot_theme_live.py"] = shared_foot.read_bytes()
    shared_restore = repo / "config/awtarchy/scripts/quickshell_theme_restore.sh"
    if shared_restore.is_symlink() or not shared_restore.is_file():
        raise ValueError("Missing or unsafe shared theme restore helper")
    result[home / ".config/awtarchy/scripts/quickshell_theme_restore.sh"] = shared_restore.read_bytes()
    shared_themes = repo / "config/awtarchy/scripts/theme_select.sh"
    if shared_themes.is_symlink() or not shared_themes.is_file():
        raise ValueError("Missing or unsafe shared theme launcher")
    result[home / ".config/awtarchy/scripts/theme_select.sh"] = shared_themes.read_bytes()
    shared_engine = repo / "config/awtarchy/scripts/theme_engine.py"
    if shared_engine.is_symlink() or not shared_engine.is_file():
        raise ValueError("Missing or unsafe shared theme engine")
    result[home / ".config/awtarchy/scripts/theme_engine.py"] = shared_engine.read_bytes()
    shared_state = repo / "config/awtarchy/scripts/quickshell_application_state.sh"
    if shared_state.is_symlink() or not shared_state.is_file():
        raise ValueError("Missing or unsafe shared application state helper")
    result[home / ".config/awtarchy/scripts/quickshell_application_state.sh"] = shared_state.read_bytes()
    shared_idle = repo / "config/awtarchy/scripts/idle_inhibitor_global.sh"
    if shared_idle.is_symlink() or not shared_idle.is_file():
        raise ValueError("Missing or unsafe shared idle inhibitor")
    result[home / ".config/awtarchy/scripts/idle_inhibitor_global.sh"] = shared_idle.read_bytes()
    shared_obs = repo / "config/awtarchy/scripts/obs_output_active.sh"
    if shared_obs.is_symlink() or not shared_obs.is_file():
        raise ValueError("Missing or unsafe shared OBS guard")
    result[home / ".config/awtarchy/scripts/obs_output_active.sh"] = shared_obs.read_bytes()
    shared_volume = repo / "config/awtarchy/scripts/quickshell_volume.sh"
    if shared_volume.is_symlink() or not shared_volume.is_file():
        raise ValueError("Missing or unsafe shared volume helper")
    result[home / ".config/awtarchy/scripts/quickshell_volume.sh"] = shared_volume.read_bytes()
    shared_awtwall = repo / "config/awtarchy/scripts/awtwall.sh"
    if shared_awtwall.is_symlink() or not shared_awtwall.is_file():
        raise ValueError("Missing or unsafe shared Awtwall launcher")
    result[home / ".config/awtarchy/scripts/awtwall.sh"] = shared_awtwall.read_bytes()
    # The WireGuard profiles/privileged backend are compositor-neutral.
    # The VPN layer stays fail-closed until screenshot protection is verified.
    shared_wireguard = repo / "config/awtarchy/scripts/quickshell_wireguard.sh"
    if shared_wireguard.is_symlink() or not shared_wireguard.is_file():
        raise ValueError("Missing or unsafe shared WireGuard helper")
    result[home / ".config/awtarchy/scripts/quickshell_wireguard.sh"] = shared_wireguard.read_bytes()
    # The secure-lock focused-output helper is compositor-neutral and shared;
    # Sway-only installs must never depend on Hyprland dotfiles (issue #107).
    shared_lock_focus = repo / "config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"
    if shared_lock_focus.is_symlink() or not shared_lock_focus.is_file():
        raise ValueError("Missing or unsafe shared lock focus helper")
    result[home / ".config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"] = shared_lock_focus.read_bytes()
    # Awtarchy Tips is provisioned for Sway-only installs without copying the
    # Hyprland script tree (issue #107).
    tips_source = repo / "config/hypr/scripts/awtarchy-tips-tui.sh"
    if tips_source.is_symlink() or not tips_source.is_file():
        raise ValueError("Missing or unsafe Awtarchy Tips TUI source")
    result[home / ".config/awtarchy/scripts/awtarchy-tips-tui.sh"] = tips_source.read_bytes()
    # Quickshell telemetry uses shared paths, never a foreign compositor's dots.
    for name in ("idle_media_guard.py", "play_pause.sh", "cpu_temp.sh", "system_temperatures.sh", "memory_topology.sh", "quickshell_battery_care.sh", "quickshell_battery_health.sh"):
        source = repo / "config/awtarchy/scripts" / name
        if source.is_symlink() or not source.is_file():
            raise ValueError("Missing or unsafe shared hardware helper: " + name)
        result[home / ".config/awtarchy/scripts" / name] = source.read_bytes()
    # The TTY command is managed as an ordinary user-local Sway file.
    tty_source = trial / "tty-launch.sh"
    if tty_source.is_symlink() or not tty_source.is_file():
        raise ValueError("Missing or unsafe Sway TTY launcher source")
    result[home / ".local/bin/sway"] = tty_source.read_bytes()
    # The package-provided Sway session reads this include. Existing native
    # Sway configurations stay user-owned and are never overridden.
    native_source = trial / "native-config"
    if native_source.is_symlink() or not native_source.is_file():
        raise ValueError("Missing or unsafe native Sway config source")
    result[home / ".config/sway/config"] = native_source.read_bytes()
    # nwg-displays writes this Sway-only workspace file outside the trial
    # directory. Keep an initial managed stub but preserve user-edited content.
    workspace_source = repo / "compositors/sway/workspaces"
    if workspace_source.is_symlink() or not workspace_source.is_file():
        raise ValueError("Missing or unsafe Sway workspace stub")
    result[home / ".config/sway/workspaces"] = workspace_source.read_bytes()
    # Sway uses private copies of shared helpers (DDC and screenshot audio).
    # Active ~/.config/hypr/scripts may be personalized or from an older
    # release, so Sway updates must not depend on replacing those files.
    for name in ("ddc_brightness.sh", "hypr-ddc-brightness.sh", "screenshot_sound.sh",
                 "hypr_quicksettings_core.sh", "hypr_quicksettings.sh"):
        source = repo / "config/hypr/scripts" / name
        if source.is_symlink() or not source.is_file():
            raise ValueError("Unsafe shared helper source: " + str(source))
        result[home / ".config/sway/awtarchy/scripts" / name] = source.read_bytes()
    # Preserve the exact Awtarchy login MP3 in the isolated Sway profile.
    login_audio = repo / "config/hypr/sounds/awtarchy-login.mp3"
    if not login_audio.is_file() or login_audio.is_symlink():
        raise ValueError("Missing or unsafe Awtarchy login audio")
    result[home / ".config/sway/awtarchy/assets/awtarchy-login.mp3"] = login_audio.read_bytes()
    shell = temporary / "awtarchy-sway"
    subprocess.run(
        ["python3", str(trial / "render-quickshell.py"),
         "--source", str(repo / "config/quickshell/awtarchy"),
         "--dest", str(shell), "--bridge-dir", str(trial)],
        check=True, timeout=45
    )
    for source in shell.iterdir():
        if not source.is_file() or source.is_symlink():
            raise ValueError("Unexpected generated Sway Quickshell asset")
        result[home / ".config/quickshell/awtarchy-sway" / source.name] = source.read_bytes()
    generated = temporary / "quickshell.sh"
    subprocess.run(
        ["python3", str(trial / "render-manager.py"),
         "--source", str(repo / "config/hypr/scripts/quickshell.sh"),
         "--dest", str(generated)],
        check=True, timeout=30
    )
    result[home / ".config/sway/awtarchy/scripts/quickshell.sh"] = generated.read_bytes()
    # The installed menu runs this user-owned helper directly. Keep it in the
    # managed Sway update set, but only migrate known unmodified stock versions.
    source_manager = repo / "local/share/awtarchy/awtarchy-compositor-manager.sh"
    if source_manager.is_symlink() or not source_manager.is_file():
        raise ValueError("Missing or unsafe trial compositor manager source")
    result[home / ".local/share/awtarchy/awtarchy-compositor-manager.sh"] = (
        source_manager.read_bytes()
    )
    return result

def prepare_config_update(old: bytes, new: bytes) -> bytes:
    """Keep the original Sway output profile byte-for-byte across updates.

    Use the trusted stock ancestor's monitor block, not arbitrary local edits.
    """
    start = "# AWTARCHY-SWAY-OUTPUTS-BEGIN"
    end = "# AWTARCHY-SWAY-OUTPUTS-END"
    previous = old.decode("utf-8")
    proposed = new.decode("utf-8")
    for text in (previous, proposed):
        if text.count(start) != 1 or text.count(end) != 1:
            raise ValueError("Sway monitor delimiters changed; refusing config update")
    imported = previous.split(start, 1)[1].split(end, 1)[0]
    return (proposed.split(start, 1)[0] + start + imported + end
            + proposed.split(end, 1)[1]).encode("utf-8")


def stock_snapshot(state, data):
    return state / ("sway-config-stock-" + sha(data) + ".conf")


def save_config_stock(state, data):
    # Immutable, content-addressed stock; a failed transaction may leave an
    # unreferenced snapshot, but never advances the baseline to personal bytes.
    path = stock_snapshot(state, data)
    previous, _ = regular_bytes(path)
    if previous is None:
        durable_replace(path, data)
    elif previous != data:
        raise ValueError("Sway stock snapshot checksum mismatch")


def migrate_modifier_bindings(base, local, stock):
    """Translate only untouched historical bindings, not personal chords."""
    if (b"set $super Mod4\nfloating_modifier Mod4 normal\n" not in base
            or b"set $mouse Mod4\nfloating_modifier $mouse normal\n" not in stock):
        return base, local
    old_lines = base.splitlines(keepends=True)
    user_lines = local.splitlines(keepends=True)
    super_lines = [i for i, line in enumerate(user_lines)
                   if re.match(rb"^[ \t]*set[ \t]+\$super[ \t]+", line)]
    alt_lines = [line for line in user_lines
                 if re.match(rb"^[ \t]*set[ \t]+\$alt[ \t]+", line)]
    if (len(super_lines) != 1 or len(alt_lines) != 1 or
            any(re.match(rb"^[ \t]*set[ \t]+\$mouse[ \t]+", line)
                for line in user_lines)):
        raise ValueError("Sway modifier migration requires manual review of custom variables")
    aliases = {b"Mod1": b"$alt", b"Alt": b"$alt", b"Mod4": b"$super"}

    def translate(line):
        m = re.match(rb"^([ \t]*bind(?:sym|code)(?:[ \t]+--\S+)*[ \t]+)(\S+)", line)
        if m:
            chord = b"+".join(aliases.get(part, part) for part in m[2].split(b"+"))
            return line[:m.start(2)] + chord + line[m.end(2):]
        if line == b"floating_modifier Mod4 normal\n":
            return b"floating_modifier $mouse normal\n"
        if line == b"# Super handles native window dragging in every mode; Alt keyboard aliases remain in default mode.\n":
            return b"# Change the keyboard modifiers above; mouse dragging has its own native modifier.\n"
        if line == b"# Unmodified mouse clicks remain functional; Super+drag/resize persists.\n":
            return b"# Unmodified mouse clicks remain functional; $mouse+drag/resize persists.\n"
        return line

    # Map matching stock lines by position, not a global substitution. An
    # explicitly changed binding or literal custom floating modifier stays as-is.
    for match in difflib.SequenceMatcher(None, old_lines, user_lines, autojunk=False).get_matching_blocks():
        for offset in range(match.size):
            index = match.b + offset
            user_lines[index] = translate(user_lines[index])
    stock_lines = [translate(line) for line in old_lines]
    index = stock_lines.index(b"set $super Mod4\n")
    stock_lines.insert(index + 1, b"set $mouse Mod4\n")
    user_lines.insert(super_lines[0] + 1, b"set $mouse Mod4\n")
    return b"".join(stock_lines), b"".join(user_lines)


def merge_config_update(repo, state, recorded, local, target):
    """Return (merged profile, pristine installed ancestor) or fail closed."""
    limit = 2 * 1024 * 1024
    if max(len(local), len(target)) > limit:
        raise ValueError("Sway main configuration exceeds merge limit")
    if recorded == sha(local):
        stock = prepare_config_update(local, target)
        return stock, stock
    if local == target:
        return target, target
    if not isinstance(recorded, str) or not re.fullmatch(r"[0-9a-f]{64}", recorded):
        raise ValueError("Sway config requires manual merge: no trusted stock baseline")
    saved = state / ("sway-config-stock-" + recorded + ".conf")
    base, _ = regular_bytes(saved)
    if base is not None and (len(base) > limit or sha(base) != recorded):
        raise ValueError("Sway stock snapshot checksum mismatch")
    if base is None:
        # Before stock snapshots existed, the baseline included the one-time
        # monitor import. Reconstruct it from shipped history ONLY if the
        # result hashes to the recorded ancestor; similarity is not proof.
        history = repo / "compositors/sway/config-history"
        if history.is_symlink():
            raise ValueError("Unsafe Sway stock history")
        sources = [target]
        for source in sorted(history.glob("*.conf")):
            if source.is_symlink() or not source.is_file() or source.stat().st_size > limit:
                raise ValueError("Unsafe Sway historical stock")
            data = source.read_bytes()
            if data.count(b"include ../workspaces") != 1:
                raise ValueError("Invalid Sway historical workspace include")
            sources.append(data.replace(b"include ../workspaces", b"include ../../workspaces"))
        for candidate in sources:
            for possible in (candidate, prepare_config_update(local, candidate)):
                if sha(possible) == recorded:
                    base = possible
                    break
            if base is not None:
                break
    if base is None:
        raise ValueError("Sway config requires manual merge: recorded stock unavailable")
    stock = prepare_config_update(base, target)
    if base == stock:
        return local, stock
    base, local = migrate_modifier_bindings(base, local, stock)
    with tempfile.TemporaryDirectory(prefix="sway-config-merge-") as temp:
        paths = [Path(temp) / name for name in ("local", "base", "target")]
        for path, body in zip(paths, (local, base, stock)):
            path.write_bytes(body)
        result = subprocess.run(["git", "merge-file", "-p", "--", *map(str, paths)],
                                capture_output=True, timeout=15)
    if result.returncode != 0:
        raise ValueError("Sway config requires manual merge: overlapping changes")
    return result.stdout, stock


def validate_sway_config(target: Path, content: bytes):
    """Validate against the installed overrides without modifying user files.

    Initial trial upgrades may not yet have nwg-displays' outputs/workspaces
    stubs. A private staging tree provides empty includes only for that case.
    """
    sway_dir = target.parent.parent.parent
    candidates = (target.parent / "outputs", sway_dir / "workspaces")
    overrides = []
    for path in candidates:
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError("Unsafe Sway output/workspace override: " + str(path))
        overrides.append(path.read_bytes() if path.exists() else b"")
    with tempfile.TemporaryDirectory(prefix="sway-config-validate-") as temporary:
        parent = Path(temporary) / "sway"
        staged = parent / "awtarchy/config"
        staged.mkdir(parents=True)
        (staged / "config").write_bytes(content)
        (staged / "outputs").write_bytes(overrides[0])
        (parent / "workspaces").write_bytes(overrides[1])
        result = subprocess.run(
            ["sway", "-C", "-c", str(staged / "config")], timeout=20,
            capture_output=True, text=True)
        if result.returncode:
            raise ValueError("Sway rejected candidate config: " + result.stderr.strip())


def refresh_sway_portal_if_safe():
    """Reload the Sway-only portal backend only when idle and already running.

    xdpw reads its chooser configuration at startup. Never terminate an
    active xdpw PipeWire source; that would interrupt screen sharing.
    Unknown PipeWire state fails closed and defers the refresh.
    """
    service = "xdg-desktop-portal-wlr.service"
    active = subprocess.run(
        ["systemctl", "--user", "is-active", "--quiet", service],
        capture_output=True, timeout=7)
    if active.returncode != 0:
        print("Portal chooser installed; inactive backend will use it on next start.")
        return
    try:
        probe = subprocess.run(
            ["pw-dump"], capture_output=True, text=True, timeout=8)
        if probe.returncode:
            raise ValueError("PipeWire state query failed")
        nodes = json.loads(probe.stdout)
        if not isinstance(nodes, list):
            raise ValueError("Unexpected PipeWire state")
        streaming = any(
            isinstance(node, dict)
            and node.get("type") == "PipeWire:Interface:Node"
            and isinstance(node.get("info"), dict)
            and isinstance(node["info"].get("props"), dict)
            and str(node["info"]["props"].get("node.name", "")).startswith("xdpw-stream-")
            for node in nodes
        )
    except (OSError, ValueError, subprocess.TimeoutExpired):
        print("Portal chooser installed; could not prove streams are idle, "
              "so the active portal was preserved.", file=sys.stderr)
        return
    if streaming:
        print("Portal chooser installed; active screen sharing detected. "
              "Preserving the current stream and deferring portal restart.")
        return
    result = subprocess.run(
        ["systemctl", "--user", "restart", service],
        capture_output=True, text=True, timeout=20)
    if result.returncode:
        raise ValueError("Portal picker installed but backend restart failed: "
                         + result.stderr.strip())
    print("LIVE: Sway screen-sharing portal refreshed for the Quickshell picker.")


def activate_in_running_sway(home: Path, expected: dict, changed_keys: set, *, previewed=False):
    """Activate managed updates without interrupting the compositor session.

    Never send reload to a different Sway instance or restart a modified
    Quickshell manager. A failed live refresh must not discard applied files.
    """
    if not changed_keys:
        print("Sway managed files already current; no live reload needed.")
        return
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").lower() != "sway"
            or not os.environ.get("SWAYSOCK")
            or not os.environ.get("WAYLAND_DISPLAY")):
        print("Sway is not the current session; updates activate on next Sway login.")
        return

    version = subprocess.run(
        ["swaymsg", "-r", "-t", "get_version"], capture_output=True,
        text=True, timeout=8)
    if version.returncode:
        raise ValueError("Files updated, but Sway identity check failed: "
                         + version.stderr.strip())
    try:
        running_config = json.loads(version.stdout)["loaded_config_file_name"]
    except (ValueError, KeyError, TypeError):
        raise ValueError("Files updated; Sway did not report its loaded config")
    target_config = str(home / ".config/sway/awtarchy/config/config")
    native = home / ".config/sway/config"
    native_managed = (native.is_file() and not native.is_symlink()
                      and expected.get(native) == native.read_bytes())
    legacy = home / LEGACY_SWAY_KEY
    legacy_managed = (running_config == str(legacy) and not legacy.parent.is_symlink()
                      and regular_bytes(legacy)[0] == LEGACY_SWAY_BRIDGE)
    if running_config != target_config and not (running_config == str(native) and native_managed) and not legacy_managed:
        print("Active Sway is not the Awtarchy trial; skipping unrelated session reload.")
        return

    config_key = ".config/sway/awtarchy/config/config"
    if config_key in changed_keys and not previewed:
        reply = subprocess.run(
            ["swaymsg", "-r", "-t", "command", "reload"],
            capture_output=True, text=True, timeout=15)
        try:
            result = json.loads(reply.stdout)
        except (ValueError, TypeError):
            result = None
        if (reply.returncode or not isinstance(result, list) or not result
                or any(not isinstance(item, dict) or item.get("success") is not True
                       for item in result)):
            raise ValueError("Files updated, but Sway config reload failed: "
                             + (reply.stderr.strip() or reply.stdout.strip()))
        print("LIVE: Sway configuration reloaded; applications and workspaces retained.")

    # Activate the newly installed daemon without a logout. The manager
    # checks the exact Sway socket and rejects unrelated compositor sessions.
    idle_keys = {
        '.config/sway/awtarchy/scripts/idle-manager.py',
        '.config/sway/awtarchy/scripts/idle-action.sh',
        '.config/sway/awtarchy/scripts/swayidle.conf',
    }
    if changed_keys & idle_keys or legacy_managed:
        idle = home / '.config/sway/awtarchy/scripts/idle-manager.py'
        if (idle.is_symlink() or not idle.is_file()
                or expected.get(idle) != idle.read_bytes()):
            print('Sway idle manager is customized/missing; automatic startup skipped.',
                  file=sys.stderr)
        else:
            result = subprocess.run(['python3', str(idle), 'start'], timeout=16)
            if result.returncode:
                raise ValueError('Sway idle files installed but swayidle could not start; '
                                 'check ~/.cache/awtarchy/swayidle.log')
            print('LIVE: Sway idle daemon checked and activated without logout.')

    # No portal restart for unrelated updates, and no restart during any
    # active xdpw screencast. Only the verified Sway trial may touch it.
    if ".config/xdg-desktop-portal-wlr/sway" in changed_keys:
        refresh_sway_portal_if_safe()

    # The compositor's own environment is immutable until next login, but
    # D-Bus-activated apps and the Quickshell launcher can refresh in place.
    qt_changed = ".config/sway/awtarchy/scripts/session.sh" in changed_keys
    if qt_changed:
        themed_env = dict(os.environ, QT_QPA_PLATFORMTHEME="qt5ct:qt6ct")
        for command in (
            ["dbus-update-activation-environment", "--systemd",
             "QT_QPA_PLATFORMTHEME"],
            ["systemctl", "--user", "import-environment", "QT_QPA_PLATFORMTHEME"],
        ):
            try:
                r = subprocess.run(command, env=themed_env,
                                   capture_output=True, text=True, timeout=8)
                if r.returncode:
                    print("Sway Qt environment import failed: "
                          + (r.stderr.strip() or " ".join(command)), file=sys.stderr)
            except (OSError, subprocess.TimeoutExpired) as exc:
                print("Sway Qt environment import unavailable: " + str(exc),
                      file=sys.stderr)

    needs_shell_restart = qt_changed or any(
        key.startswith(".config/quickshell/awtarchy-sway/")
        or key == ".config/sway/awtarchy/scripts/quickshell.sh"
        for key in changed_keys
    )
    if not needs_shell_restart or previewed:
        return
    manager = home / ".config/sway/awtarchy/scripts/quickshell.sh"
    if (manager.is_symlink() or not manager.is_file()
            or expected.get(manager) != manager.read_bytes()):
        print("Sway shell update installed; custom/missing Quickshell manager not "
              "executed automatically. Restart the Sway shell manually after review.",
              file=sys.stderr)
        return
    env = dict(os.environ, QUICKSHELL_CONFIG_NAME="awtarchy-sway")
    if qt_changed:
        env["QT_QPA_PLATFORMTHEME"] = "qt5ct:qt6ct"
    restart = subprocess.run(["bash", str(manager), "restart"],
                             env=env, timeout=30)
    if restart.returncode:
        raise ValueError("Files updated and Sway reloaded, but the Sway Quickshell "
                         "restart failed; inspect the Quickshell-Sway log")
    print("LIVE: Only the Awtarchy Sway Quickshell profile restarted.")


def atomic_replace(target, body):
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("Refusing symlinked Sway destination")
    if not target.parent.is_dir():
        raise ValueError("Sway destination parent missing: " + str(target.parent))
    if target.exists() and not target.is_file():
        raise ValueError("Sway destination is not a file")
    previous, previous_mode = regular_bytes(target)
    mode = managed_mode(target, previous_mode)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    if previous is not None:
        backup = target.with_name(target.name + ".backup-" + stamp)
        with backup.open("xb") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(previous)
            handle.flush()
            os.fsync(handle.fileno())
    fd, name = tempfile.mkstemp(prefix=".sway-managed-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def ensure_organized_sway_directories(home: Path):
    """Only create the named Sway tree under real-user-owned, non-linked parents."""
    for relative in (".config", ".config/sway", ".config/sway/awtarchy",
                     ".config/sway/awtarchy/config",
                     ".config/sway/awtarchy/scripts",
                     ".config/sway/awtarchy/assets"):
        directory = home / relative
        if (directory.is_symlink() or directory.exists() and (
                not directory.is_dir() or
                directory.stat().st_uid != os.getuid())):
            raise ValueError("Unsafe Sway organized directory: " + str(directory))
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)


def legacy_sway_migration(home: Path, target: Path, proposed: bytes, baseline: dict):
    """Return (original, migration, managed) without touching legacy files.

    Unknown linked/unowned sources never become authority for a new profile.
    A personalized Sway config keeps all user directives, changing only
    the required native include and $trial path. Old files stay in place.
    """
    key = str(target.relative_to(home))
    root = ".config/sway/awtarchy/"
    if not key.startswith(root):
        return None
    suffix = key[len(root):]
    if suffix in ("config/config", "config/outputs"):
        legacy_name = suffix.rsplit("/", 1)[1]
    elif suffix.startswith("scripts/") and "/" not in suffix[len("scripts/"):]:
        legacy_name = suffix[len("scripts/"):]
    else:
        return None
    legacy = home / ".config/sway/awtarchy-trial" / legacy_name
    previous_dir = legacy.parent
    if previous_dir.is_symlink() or (previous_dir.exists() and (
            not previous_dir.is_dir() or
            previous_dir.stat().st_uid != os.getuid())):
        raise ValueError("Unsafe previous Sway managed directory")
    if legacy.is_symlink() or (legacy.exists() and (
            not legacy.is_file() or legacy.stat().st_uid != os.getuid()
            or legacy.stat().st_nlink != 1)):
        raise ValueError("Unsafe previous Sway managed file: " + str(legacy))
    if not legacy.is_file():
        return None
    original = legacy.read_bytes()
    old_key = str(legacy.relative_to(home))
    managed = baseline.get(old_key) == sha(original)
    if suffix == "config/config":
        # Do not accept a foreign profile as Awtarchy's native launcher.
        if (original.count(b"# AWTARCHY-SWAY-OUTPUTS-BEGIN") != 1 or
                original.count(b"# AWTARCHY-SWAY-OUTPUTS-END") != 1 or
                original.count(b"include ../workspaces") != 1 or
                original.count(b"set $trial $HOME/.config/sway/awtarchy-trial") != 1):
            raise ValueError("Unknown old Sway config; preserve and review manually")
        migrated = original.replace(
            b"include ../workspaces", b"include ../../workspaces").replace(
            b"set $trial $HOME/.config/sway/awtarchy-trial",
            b"set $trial $HOME/.config/sway/awtarchy/scripts")
        validate_sway_config(target, migrated)
    elif suffix == "config/outputs":
        # Display editor output is user data, even with stock-looking bytes.
        migrated = original
        managed = managed and original == proposed
    else:
        migrated = proposed if managed else original
    return legacy, original, migrated, managed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("record", "review", "apply"))
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--reset-managed", action="store_true",
                        help="Explicitly restore the private managed profile to stock defaults")
    parser.add_argument("--live-preview", choices=("confirm", "accept"))
    args = parser.parse_args()
    if args.live_preview and args.mode != "apply":
        parser.error("Live preview requires apply")
    if args.reset_managed and args.mode == "record":
        parser.error("Managed reset requires review or apply")
    if os.geteuid() == 0:
        raise ValueError("Run the Sway updater as the normal user")
    home = Path.home().resolve()
    repo = args.repo.resolve()
    if not (repo / "compositors/sway/setup.sh").is_file():
        raise ValueError("Sway source checkout not found")
    with ComponentTransaction(home, "sway", args.mode != "review") as transaction:
        sync_profile(args, home, repo, transaction)


def sync_profile(args, home, repo, transaction):
    state = home / ".local/state/awtarchy"
    manifest = state / "sway-managed-baseline.json"
    if manifest.is_symlink() or state.is_symlink():
        raise ValueError("Unsafe Sway baseline path")
    with tempfile.TemporaryDirectory(prefix="sway-sync-") as stage:
        desired = expected_files(repo, home, Path(stage))
    actual = {}
    for path, body in desired.items():
        key = str(path.relative_to(home))
        # An existing user sway symlink is explicitly outside our ownership.
        # Never read its destination or treat it as an error for other updates.
        if path.is_symlink() and key in (".local/bin/sway", ".config/sway/config"):
            continue
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError("Refusing linked installed Sway path: " + str(path))
        if path.is_file():
            actual[str(path.relative_to(home))] = sha(path.read_bytes())
    if args.mode == "record":
        # Hyprmoncfg's first-time workspace import (or a user-owned Sway
        # workspace file) may intentionally differ from our empty stub.
        # Keep it out of the stock baseline so later updates never take
        # ownership of those user settings.
        baseline = dict(actual)
        for path, body in desired.items():
            key = str(path.relative_to(home))
            if key == ".config/sway/awtarchy/config/config":
                # Includes the one-time imported monitor profile, not base defaults.
                if key not in actual:
                    raise ValueError("No installed Sway configuration")
                installed, _ = regular_bytes(path)
                if sha(installed) != actual[key]:
                    raise ValueError("Sway config changed during baseline recording")
                if installed == prepare_config_update(installed, body):
                    save_config_stock(state, installed)
                else:
                    baseline.pop(key, None)
                    print("PRESERVE: personal Sway profile not adopted as stock")
            elif key in (".config/sway/workspaces",
                         ".config/sway/awtarchy/config/outputs") and actual.get(key) != sha(body):
                if key not in actual:
                    raise ValueError("Missing initial Sway display/workspace file: " + key)
                baseline.pop(key, None)
                print("PRESERVE: custom Sway display/workspace file not added to stock baseline: " + key)
            elif key in (".config/awtarchy/scripts/default_applications.py",
                         ".config/awtarchy/scripts/play_pause.sh",
                         ".config/awtarchy/scripts/idle_media_guard.py") and actual.get(key) != sha(body):
                baseline.pop(key, None)
                print("PRESERVE: customized shared helper: " + key)
            elif key == ".config/sway/config" and actual.get(key) != sha(body):
                # Native configs preexisting Awtarchy must never be adopted.
                baseline.pop(key, None)
                print("PRESERVE: personal native Sway config: " + key)
            elif key == ".local/bin/sway" and actual.get(key) != sha(body):
                # Never take ownership of a pre-existing command or symlink.
                if key not in actual and not path.is_symlink():
                    raise ValueError("Sway TTY command not staged during installation")
                baseline.pop(key, None)
                print("PRESERVE: existing custom Sway TTY command: " + key)
            elif actual.get(key) != sha(body):
                raise ValueError("Installed Sway stage does not match source: " + key)
        state.mkdir(parents=True, exist_ok=True)
        if manifest.exists():
            raise ValueError("Existing Sway baseline cannot be silently adopted")
        transaction.write(manifest, json.dumps(baseline, indent=2, sort_keys=True).encode() + b"\n",
                          atomic_replace, expected=None, check_expected=True)
        transaction.commit()
        snapshot_menu_stock(home, "sway", baseline)
        print("PASS: recorded exact initial Sway source baseline")
        return
    if not manifest.is_file():
        raise ValueError("Missing Sway baseline; refusing to assume personalized files are unmodified")
    manifest_bytes, _ = regular_bytes(manifest)
    original = json.loads(manifest_bytes)
    if not isinstance(original, dict):
        raise ValueError("Invalid Sway baseline")
    live_mode = getattr(args, "live_preview", None)
    live = LivePreview(home, "sway", original, desired, live_mode) if live_mode else None
    activation_marker = state / "sway-activation-pending.json"
    activation_bytes, _ = regular_bytes(activation_marker)
    pending_keys = set()
    if activation_bytes is not None:
        pending = json.loads(activation_bytes)
        known_keys = {str(path.relative_to(home)) for path in desired}
        if (not isinstance(pending, list)
                or any(not isinstance(key, str) or key not in known_keys for key in pending)):
            raise ValueError("Invalid or incompatible pending Sway activation; review required")
        pending_keys = set(pending)
        if pending_keys:
            print("Previously staged Sway files still require activation.")
    # A previous installed Sway may still keep its config under
    # awtarchy-trial/. Validate that migration before touching any files.
    # Missing known state must not silently become a fresh stock profile.
    config_key = ".config/sway/awtarchy/config/config"
    previous_config_key = ".config/sway/awtarchy-trial/config"
    reset_managed = getattr(args, "reset_managed", False)
    reset_paths = {
        path for path in desired if reset_managed and (
            path == home / config_key
            or path.is_relative_to(home / ".config/sway/awtarchy/scripts")
            or path.is_relative_to(home / ".config/sway/awtarchy/assets")
            or (path.parent == home / ".config/quickshell/awtarchy-sway"
                and path.suffix in (".qml", ".js")))
    }
    # Validate stock against the separately saved display/workspace includes
    # before changing any files. Explicit reset replaces inline directives.
    if reset_managed:
        validate_sway_config(home / config_key, desired[home / config_key])
    pending_config_migration = None
    if not reset_managed and config_key not in actual and (
            config_key in original or previous_config_key in original):
        pending_config_migration = legacy_sway_migration(
            home, home / config_key, desired[home / config_key], original)
        if pending_config_migration is None and args.mode == "apply":
            raise ValueError(
                "Previously managed Sway config is missing, with no safe "
                "legacy file to migrate. Refusing to replace saved display "
                "state or apply a partial update; review Sway backups.")

    # Preflight the merge before staging any dependent scripts or QML.
    main_path = home / config_key
    main_plan = None
    if reset_managed:
        if args.mode == "apply":
            save_config_stock(state, desired[main_path])
    elif config_key in actual and config_key in original:
        transaction.path_for(config_key)
        local, _ = regular_bytes(main_path)
        if sha(local) != actual[config_key]:
            raise ValueError("Sway config changed during merge preflight")
        main_plan = merge_config_update(repo, state, original[config_key],
                                        local, desired[main_path])
        if main_plan[0] != local:
            validate_sway_config(main_path, main_plan[0])
        if args.mode == "apply":
            save_config_stock(state, main_plan[1])

    updated = dict(original)
    changed_keys = set()
    counts = dict(unchanged=0, update=0, preserve=0, missing=0)
    for path, body in sorted(desired.items(), key=lambda item: str(item[0])):
        key = str(path.relative_to(home))
        if key in (".local/bin/sway", ".config/sway/config") and path.is_symlink():
            counts["preserve"] += 1
            print("PRESERVE custom Sway command symlink: " + key)
            continue
        current = actual.get(key)
        target = sha(body)
        if path in reset_paths:
            existing, _ = regular_bytes(path)
            if (sha(existing) if existing is not None else None) != current:
                raise ValueError("Sway reset target changed during update: " + key)
            if current == target:
                # Adoption of an exact stock file also requires safe ancestors.
                transaction.path_for(key)
                counts["unchanged"] += 1
            else:
                counts["update"] += 1
                print(("RESET: " if args.mode == "apply" else "WOULD RESET: ")
                      + key + (" (original backup)" if current is not None else " (missing)"))
                if args.mode == "apply":
                    if path.is_relative_to(home / ".config/sway/awtarchy"):
                        ensure_organized_sway_directories(home)
                    transaction.write(path, body, atomic_replace,
                                      expected=current, check_expected=True)
                    changed_keys.add(key)
            if args.mode == "apply":
                updated[key] = target
            continue
        if key == config_key and current is not None and main_plan is not None:
            candidate, stock = main_plan
            if sha(candidate) == current:
                counts["unchanged"] += 1
            else:
                counts["update"] += 1
                print(("UPDATE: " if args.mode == "apply" else "WOULD UPDATE: ")
                      + key + " (three-way merge; preserve personal settings)")
                if args.mode == "apply":
                    transaction.write(path, candidate, atomic_replace,
                                      expected=current, check_expected=True)
                    changed_keys.add(key)
            if args.mode == "apply":
                # Record the stock ancestor, never the personalized result.
                updated[key] = sha(stock)
            continue
        if current == target:
            # A new managed asset may have been installed by setup.sh after
            # the original baseline was recorded. Adopt only byte-for-byte
            # source matches, never arbitrary existing user files.
            if original.get(key) != target:
                # User-owned display state can intentionally equal the stock
                # stub (e.g. after clearing all workspace assignments).
                # Matching bytes alone do not grant ownership of these files.
                if key in (".config/sway/workspaces",
                           ".config/sway/awtarchy/config/outputs"):
                    counts["preserve"] += 1
                    print("PRESERVE user-owned Sway display/workspace file: " + key)
                    continue
                # Reuse the transaction's ancestor, ownership and regular-file
                # guards even though adoption only changes the manifest.
                checked = transaction.path_for(key)
                existing, _ = regular_bytes(checked)
                if existing is None or sha(existing) != target:
                    raise ValueError("Sway file changed during baseline reconciliation: " + key)
                print(("ADOPT: " if args.mode == "apply" else "WOULD ADOPT: ")
                      + key + " (exact source match; no file write)")
                if args.mode == "apply":
                    if key == config_key:
                        save_config_stock(state, body)
                    updated[key] = target
            counts["unchanged"] += 1
            continue
        if key == config_key and current is not None:
            # A legacy personalized profile without an ancestor remains
            # user-owned. Do not claim that new native rules were applied.
            counts["preserve"] += 1
            print("PRESERVE user-modified Sway config (no trusted ancestor; manual merge required): " + key)
            continue
        if current is None:
            legacy = (pending_config_migration if key == config_key and
                      (config_key in original or previous_config_key in original)
                      else legacy_sway_migration(home, path, body, original))
            if key == config_key and legacy is None and (
                    config_key in original or previous_config_key in original):
                counts["missing"] += 1
                print("MISSING: tracked Sway native config has no safe legacy "
                      "source; inspect saved Sway backups before applying.")
                continue
            if legacy is not None:
                old_path, old_bytes, migration, managed = legacy
                if key == config_key and managed:
                    # The unchanged historical config contributes only its
                    # imported monitor block; stage current managed rules.
                    migration = prepare_config_update(migration, body)
                    validate_sway_config(path, migration)
                counts["update"] += 1
                print(("MIGRATE: " if args.mode == "apply" else "WOULD MIGRATE: ")
                      + key + (" (verified stock)" if managed
                               else " (personalized; old file retained)"))
                if args.mode == "apply":
                    ensure_organized_sway_directories(home)
                    if (path.exists() or path.is_symlink()
                            or old_path.read_bytes() != old_bytes):
                        raise ValueError("Sway migration source/destination changed; refusing")
                    transaction.write(path, migration, atomic_replace,
                                      expected=None, check_expected=True)
                    if managed:
                        if key == config_key:
                            save_config_stock(state, migration)
                        updated[key] = sha(migration)
                    changed_keys.add(key)
                continue
            # New QML emitted by our strict Sway renderer is managed source,
            # not an unknown user file. This was previously skipped, leaving
            # the shell unable to start when SwayFlyoutWindow.qml was added.
            # Existing files that differ from source remain protected below.
            generated_qml = (
                path.parent == home / ".config/quickshell/awtarchy-sway"
                and path.suffix == ".qml"
                and re.fullmatch(r"[A-Za-z0-9_-]+[.]qml", path.name) is not None
            )
            new_helper = key.startswith(".config/sway/awtarchy/") or key in (
                ".config/awtarchy/scripts/default_applications.py",
                ".config/awtarchy/scripts/screenshot_sound.sh",
                ".config/awtarchy/scripts/login_sound.sh",
                ".config/awtarchy/scripts/foot_theme_live.py",
                ".config/awtarchy/scripts/quickshell_theme_restore.sh",
                ".config/awtarchy/scripts/theme_engine.py",
                ".config/awtarchy/scripts/theme_select.sh",
                ".config/awtarchy/scripts/quickshell_application_state.sh",
                ".config/awtarchy/scripts/idle_inhibitor_global.sh",
                ".config/awtarchy/scripts/obs_output_active.sh",
                ".config/awtarchy/scripts/quickshell_volume.sh",
                ".config/awtarchy/scripts/awtwall.sh",
                ".config/awtarchy/scripts/cpu_temp.sh",
                ".config/awtarchy/scripts/play_pause.sh",
                ".config/awtarchy/scripts/idle_media_guard.py",
                ".config/awtarchy/scripts/system_temperatures.sh",
                ".config/awtarchy/scripts/memory_topology.sh",
                ".config/awtarchy/scripts/quickshell_battery_care.sh",
                ".config/awtarchy/scripts/quickshell_battery_health.sh",
                ".config/sway/workspaces",
                ".local/bin/sway",
                ".config/sway/config",
                ".config/sway/awtarchy/config/outputs",
                ".config/sway/awtarchy/assets/awtarchy-login.mp3",
                ".config/sway/awtarchy/scripts/login-sound.sh",
                ".config/sway/awtarchy/scripts/screenshot_sound.sh",
                ".config/sway/awtarchy/scripts/ddc_brightness.sh",
                ".config/sway/awtarchy/scripts/hypr-ddc-brightness.sh",
                ".config/sway/awtarchy/scripts/ddc.sh",
                ".config/sway/awtarchy/scripts/theme-colors.sh",
                ".config/sway/awtarchy/scripts/toggle-utility.py",
                ".config/sway/awtarchy/scripts/lock-manager.sh",
                ".config/sway/awtarchy/scripts/mime-parity.py",
                ".config/sway/awtarchy/scripts/focus-cycle.py",
                ".config/sway/awtarchy/scripts/mode-control.sh",
                ".config/sway/awtarchy/scripts/portal-chooser.py",
                ".config/sway/awtarchy/scripts/idle-manager.py",
                ".config/sway/awtarchy/scripts/idle-action.sh",
                ".config/sway/awtarchy/scripts/swayidle.conf",
                ".config/xdg-desktop-portal-wlr/sway",
                ".local/share/awtarchy/awtarchy-compositor-manager.sh",
            )
            # The managed Sway profile has a verified manifest above. These
            # exact required helper paths belong to the private Awtarchy
            # tree even if an older baseline never tracked their additions.
            required_missing_helper = key in MISSING_STOCK_RECOVERY_KEYS
            if not (generated_qml or new_helper or required_missing_helper):
                counts["missing"] += 1
                print("MISSING (manual re-stage required): " + key)
                continue
            counts["update"] += 1
            label = ("missing required Sway helper" if required_missing_helper
                     else "new rendered Sway QML" if generated_qml
                     else "new Sway-only helper")
            print(("RESTAGE: " if args.mode == "apply" and required_missing_helper
                   else "WOULD RESTAGE: " if required_missing_helper
                   else "INSTALL: " if args.mode == "apply" else "WOULD INSTALL: ")
                  + key + " (" + label + ")")
            if args.mode == "apply":
                if key.startswith(".config/sway/awtarchy/"):
                    ensure_organized_sway_directories(home)
                if key == ".config/sway/awtarchy/assets/awtarchy-login.mp3":
                    # Install the verified asset only into user-owned,
                    # non-linked Sway directories. Preserve the old MP3.
                    for directory in (
                            home / ".config",
                            home / ".config/sway",
                            home / ".config/sway/awtarchy",
                            home / ".config/sway/awtarchy/assets"):
                        if (directory.is_symlink() or
                                directory.exists() and (
                                    not directory.is_dir() or
                                    directory.stat().st_uid != os.getuid())):
                            raise ValueError("Unsafe Sway asset directory")
                        directory.mkdir(mode=0o700, exist_ok=True)
                if key == ".config/xdg-desktop-portal-wlr/sway":
                    # Only create the Sway-specific portal configuration
                    # directory; preserve all existing files and symlinks.
                    directory = path.parent
                    if directory.is_symlink() or (
                        directory.exists() and not directory.is_dir()
                    ):
                        raise ValueError("Unsafe Sway portal configuration directory")
                    directory.mkdir(mode=0o700, exist_ok=True)
                if key in (".config/awtarchy/scripts/default_applications.py",
                           ".config/awtarchy/scripts/screenshot_sound.sh",
                           ".config/awtarchy/scripts/login_sound.sh",
                           ".config/awtarchy/scripts/foot_theme_live.py",
                           ".config/awtarchy/scripts/quickshell_theme_restore.sh",
                           ".config/awtarchy/scripts/theme_engine.py",
                           ".config/awtarchy/scripts/theme_select.sh",
                           ".config/awtarchy/scripts/quickshell_application_state.sh",
                           ".config/awtarchy/scripts/idle_inhibitor_global.sh",
                           ".config/awtarchy/scripts/obs_output_active.sh",
                           ".config/awtarchy/scripts/quickshell_volume.sh",
                           ".config/awtarchy/scripts/awtwall.sh",
                           ".config/awtarchy/scripts/cpu_temp.sh",
                           ".config/awtarchy/scripts/play_pause.sh",
                           ".config/awtarchy/scripts/idle_media_guard.py",
                           ".config/awtarchy/scripts/system_temperatures.sh",
                           ".config/awtarchy/scripts/memory_topology.sh",
                           ".config/awtarchy/scripts/quickshell_battery_care.sh",
                           ".config/awtarchy/scripts/quickshell_battery_health.sh"):
                    # Older installs may lack the shared folder. Guard every
                    # parent: a linked ~/.config/awtarchy is not permission
                    # to write into another user's customized config tree.
                    for directory in (home / ".config",
                                      home / ".config/awtarchy",
                                      home / ".config/awtarchy/scripts"):
                        if directory.is_symlink() or (directory.exists()
                                and not directory.is_dir()):
                            raise ValueError("Unsafe shared Awtarchy directory")
                        directory.mkdir(mode=0o700, exist_ok=True)
                if key == ".local/bin/sway":
                    # Existing v4.2.0 Sway users may not have this directory.
                    # Never create through a symlink or touch another home.
                    parent = home / ".local"
                    bin_dir = parent / "bin"
                    if parent.is_symlink() or not parent.is_dir():
                        raise ValueError("Unsafe or missing ~/.local directory")
                    if bin_dir.is_symlink() or (
                            bin_dir.exists() and not bin_dir.is_dir()):
                        raise ValueError("Unsafe ~/.local/bin destination")
                    bin_dir.mkdir(mode=0o700, exist_ok=True)
                transaction.write(path, body, atomic_replace,
                                  expected=current, check_expected=True)
                updated[key] = target
                changed_keys.add(key)
            continue
        if (key not in original
                and current in LEGACY_MANUAL_INSTALL_HASHES.get(key, ())):
            # The user had to install the original flyout QML by hand to
            # recover a broken Quickshell session. Its exact stock hash is
            # proven, so this specific older copy can be updated and backed
            # up without adopting arbitrary untracked user content.
            counts["update"] += 1
            print(("UPDATE: " if args.mode == "apply" else "WOULD UPDATE: ")
                  + key + " (recognized old manual Sway hotfix; backup)")
            if args.mode == "apply":
                if sha(path.read_bytes()) != current:
                    raise ValueError("Sway manual hotfix changed during update; refusing")
                transaction.write(path, body, atomic_replace,
                                  expected=current, check_expected=True)
                updated[key] = target
                changed_keys.add(key)
            continue
        # Previous trial installs staged the manager outside this manifest.
        # Adopt only exact known stock Git blobs; never take over custom scripts.
        if (key == ".local/share/awtarchy/awtarchy-compositor-manager.sh"
                and key not in original
                and git_blob_sha1(path.read_bytes()) in LEGACY_MANAGER_GIT_BLOBS):
            counts["update"] += 1
            print(("UPDATE: " if args.mode == "apply" else "WOULD UPDATE: ")
                  + key + " (recognized original trial manager; backup)")
            if args.mode == "apply":
                if git_blob_sha1(path.read_bytes()) not in LEGACY_MANAGER_GIT_BLOBS:
                    raise ValueError("Trial manager changed during update; refusing")
                transaction.write(path, body, atomic_replace,
                                  expected=current, check_expected=True)
                updated[key] = target
                changed_keys.add(key)
            continue
        if original.get(key) != current:
            counts["preserve"] += 1
            print("PRESERVE modified file: " + key)
            continue
        counts["update"] += 1
        print(("UPDATE: " if args.mode == "apply" else "WOULD UPDATE: ") + key)
        if args.mode == "apply":
            if path.is_symlink() or not path.is_file() or sha(path.read_bytes()) != current:
                raise ValueError("Sway file changed during update; refusing: " + key)
            transaction.write(path, body, atomic_replace,
                                  expected=current, check_expected=True)
            updated[key] = target
            changed_keys.add(key)
    if args.mode == "apply":
        if live and live.legacy_original is not None and live.legacy_original != LEGACY_SWAY_BRIDGE:
            # Sway reload retains its startup path. Keep a permanent backup,
            # then journal the forwarding include with the rest of the update.
            legacy = home / LEGACY_SWAY_KEY
            validate_sway_config(home / config_key, (home / config_key).read_bytes())
            transaction.write(legacy, LEGACY_SWAY_BRIDGE, atomic_replace,
                              expected=sha(live.legacy_original), check_expected=True)
            updated[LEGACY_SWAY_KEY] = sha(LEGACY_SWAY_BRIDGE)
            changed_keys.add(config_key)
            print("LIVE: forwarding verified legacy Sway entrypoint to managed profile (original backup)")
        # Persist activation intent in the same transaction as the files and
        # baseline. A failed live reload must not be forgotten on a retry
        # merely because the installed bytes already match the new source.
        changed_keys.update(pending_keys)
        activation_body = None
        if changed_keys:
            activation_body = (json.dumps(sorted(changed_keys)) + "\n").encode()
            transaction.write(activation_marker, activation_body, atomic_replace,
                              expected=sha(activation_bytes) if activation_bytes is not None else None,
                              check_expected=True)
        transaction.write(manifest, json.dumps(updated, indent=2, sort_keys=True).encode() + b"\n",
                          atomic_replace, expected=sha(manifest_bytes), check_expected=True)
        if live:
            live.commit(transaction)
        else:
            transaction.commit()
        try:
            snapshot_menu_stock(home, "sway", updated)
        except (OSError, ValueError) as error:
            if live:
                raise AcceptedUpdateError(str(error)) from error
            raise
    print("Summary: " + ", ".join(f"{key}={value}" for key, value in counts.items()))
    if reset_managed:
        print("Private managed defaults selected; separate personal state retained.")
    else:
        print("Personal config and user-modified files were never overwritten.")
    if args.mode == "apply":
        try:
            if live:
                activate_in_running_sway(home, desired, changed_keys, previewed=True)
            else:
                activate_in_running_sway(home, desired, changed_keys)
            if activation_body is not None:
                if regular_bytes(activation_marker)[0] != activation_body:
                    raise ValueError("Sway activation state changed during activation; review required")
                activation_marker.unlink()
                sync_dir(state)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            if live:
                raise AcceptedUpdateError(str(error)) from error
            raise
        # Portal refresh is handled by activate_in_running_sway, only when
        # the backend has no xdpw PipeWire stream; never require a logout.

if __name__ == "__main__":
    try:
        main()
    except UserRollback as error:
        print(str(error), file=sys.stderr)
        sys.exit(20)
    except RecoveryRequired as error:
        print(str(error), file=sys.stderr)
        sys.exit(23)
    except AcceptedUpdateError as error:
        print("Accepted desktop; further review required: " + str(error), file=sys.stderr)
        sys.exit(22)
    except (OSError, ValueError, subprocess.CalledProcessError, subprocess.TimeoutExpired, KeyError, json.JSONDecodeError) as exc:
        print("Sway sync: " + str(exc), file=sys.stderr)
        sys.exit(1)
