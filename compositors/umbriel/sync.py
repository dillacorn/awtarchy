#!/usr/bin/env python3
"""Isolated Umbriel staging with preserve mode and explicit managed reset."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from menu_stock import snapshot_menu_stock
from update_transaction import ComponentTransaction, managed_mode, regular_bytes
from live_preview import LivePreview, UserRollback, RecoveryRequired, AcceptedUpdateError
sys.path.insert(0, str(Path(__file__).resolve().parent))
from config_merge import merge_config, stock_path, regular as regular_stock



def port_brightness(repo: Path) -> dict[str, bytes]:
    """Adapt proven Awtarchy DDC implementation for Umbriel IPC without touching Hyprland."""
    scripts = repo / "config/hypr/scripts"
    bar = (scripts / "ddc_brightness.sh").read_text(encoding="utf-8")
    control = (scripts / "hypr-ddc-brightness.sh").read_text(encoding="utf-8")
    if (scripts / "ddc_brightness.sh").is_symlink() or (
            scripts / "hypr-ddc-brightness.sh").is_symlink():
        raise ValueError("Refusing symlinked brightness source")

    def once(body: str, old: str, new: str) -> str:
        if body.count(old) != 1:
            raise ValueError("Shared DDC source drift; refusing unverified port: " + old[:65])
        return body.replace(old, new, 1)

    first = bar.index("focused_monitor() {")
    last = bar.index("resolve_monitor() {", first)
    bar = bar[:first] + """focused_monitor() {
  umbriel outputs --json 2>/dev/null |
    jq -r '.[] | select(.enabled == true and .focused == true) | .name' | head -n1
}

monitor_under_cursor() {
  # Umbriel does not expose a cursor-position query. The bar supplies the
  # exact output through AWTARCHY_OUTPUT_NAME; otherwise use focused output.
  return 1
}

""" + bar[last:]
    bar = once(bar,
        '  if [[ "${XDG_CURRENT_DESKTOP:-}" == "sway" && -n "${SWAYSOCK:-}" ]]; then',
        '  if [[ "${XDG_CURRENT_DESKTOP,,}" == "umbriel" ]]; then\n'
        '    quickshell_manager="${XDG_CONFIG_HOME:-$HOME/.config}/umbriel/awtarchy/scripts/quickshell.sh"\n'
        '    profile="awtarchy-umbriel"\n'
        '  elif [[ "${XDG_CURRENT_DESKTOP:-}" == "sway" && -n "${SWAYSOCK:-}" ]]; then')

    control = once(control,
        '  if [[ "${XDG_CURRENT_DESKTOP:-}" == "sway" && -n "${SWAYSOCK:-}" ]]; then\n'
        '    inventory="$(swaymsg -r -t get_outputs 2>/dev/null)" || return 1',
        '  if [[ "${XDG_CURRENT_DESKTOP,,}" == "umbriel" ]]; then\n'
        '    inventory="$(umbriel outputs --json 2>/dev/null)" || return 1\n'
        '  elif [[ "${XDG_CURRENT_DESKTOP:-}" == "sway" && -n "${SWAYSOCK:-}" ]]; then\n'
        '    inventory="$(swaymsg -r -t get_outputs 2>/dev/null)" || return 1')
    control = once(control,
        'if [[ "${XDG_CURRENT_DESKTOP:-}" == "sway" && -n "${SWAYSOCK:-}" ]]; then\n'
        '  need_cmd swaymsg\nelse\n  need_cmd hyprctl\nfi',
        'if [[ "${XDG_CURRENT_DESKTOP,,}" == "umbriel" ]]; then\n'
        '  need_cmd umbriel\n'
        'elif [[ "${XDG_CURRENT_DESKTOP:-}" == "sway" && -n "${SWAYSOCK:-}" ]]; then\n'
        '  need_cmd swaymsg\nelse\n  need_cmd hyprctl\nfi')
    control = control.replace('.active != false)', '.active != false and .enabled != false)')
    return {"ddc_brightness.sh": bar.encode(), "hypr-ddc-brightness.sh": control.encode()}


def port_quicksettings(repo: Path) -> dict[str, bytes]:
    """Keep the working Sway Quick Settings contract, swap only compositor identity."""
    source = repo / "compositors/sway"
    results = {}
    for name in ("quicksettings.py", "quicksettings.sh", "ddc.sh"):
        path = source / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing or unsafe shared Quick Settings adapter " + str(path))
        body = path.read_text(encoding="utf-8")
        body = body.replace("Sway", "Umbriel").replace("sway/awtarchy/scripts", "umbriel/awtarchy/scripts")
        body = body.replace("awtarchy-sway-submap", "awtarchy-umbriel-submap")
        if name == "ddc.sh":
            body = body.replace('"${SWAYSOCK:-}"', '"${WAYLAND_DISPLAY:-}"')
            body = body.replace('== "sway"', '== "Umbriel"')
            body = body.replace('${XDG_CURRENT_DESKTOP:-}', '${XDG_CURRENT_DESKTOP,,}')
            body = body.replace('== "Umbriel"', '== "umbriel"')
        if name == "quicksettings.sh":
            body = body.replace('== sway', '== Umbriel')
            body = body.replace('${XDG_CURRENT_DESKTOP:-}', '${XDG_CURRENT_DESKTOP,,}')
            body = body.replace('== Umbriel', '== umbriel')
        if name == "quicksettings.py":
            if body.count("VIBRANCE_SUPPORTED = False") != 1:
                raise ValueError("Missing native vibrance capability anchor")
            body = body.replace("VIBRANCE_SUPPORTED = False", "VIBRANCE_SUPPORTED = True")
            body = body.replace('!= "sway"', '!= "Umbriel"')
            body = body.replace('os.environ.get("XDG_CURRENT_DESKTOP") != "Umbriel"',
                                'os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel"')
            body = body.replace('"mode-control.sh"', '"mode-control.py"')
            body = body.replace('["bash", str(MODE_CONTROL)', '["python3", str(MODE_CONTROL)')
            if 'command(["awtwall"])' in body:
                raise ValueError("Unported synchronous wallpaper picker action")
        if "swaymsg" in body or "SWAYSOCK" in body:
            raise ValueError("Unported Sway Quick Settings adapter: " + name)
        results[name] = body.encode()
    return results


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def display_only_from_legacy(data: bytes) -> bytes:
    """Extract only output settings from a pre-change generated profile.

    Preserve the historical file on disk. Discard its translated shortcuts
    instead of loading them into Umbriel's active native configuration.
    """
    legacy = tomllib.loads(data.decode("utf-8"))
    outputs = legacy.get("output", {})
    if not isinstance(outputs, dict):
        raise ValueError("Invalid historical Umbriel display settings")
    allowed = {"enabled", "mode", "position", "scale", "vrr", "transform",
               "workspaces", "tearing", "direct_scanout"}
    lines = ["# Preserved Umbriel display settings from an older installation.",
             "# Keybindings and other source-compositor settings are not loaded.", ""]
    for name, settings in sorted(outputs.items()):
        if (not isinstance(name, str)
                or re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", name) is None
                or not isinstance(settings, dict)):
            raise ValueError("Unsafe historical Umbriel output entry")
        lines.append("[output." + json.dumps(name) + "]")
        for key, value in settings.items():
            if key not in allowed:
                continue
            try:
                encoded = json.dumps(value, ensure_ascii=True, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid historical Umbriel output value") from exc
            lines.append(key + " = " + encoded)
        lines.append("")
    result = ("\n".join(lines) + "\n").encode("utf-8")
    tomllib.loads(result.decode("utf-8"))
    return result


def display_profile(repo: Path, home: Path, target: Path) -> tuple[bytes, str]:
    """Import displays once; existing Umbriel state always wins.

    Current display.toml is preserved byte-for-byte. For an upgrade that
    predates it, extract output settings from migrated.toml without loading
    legacy shortcut mappings. An interrupted install never mines another WM.
    """
    display = target / "config/display.toml"
    legacy_display = target / "display.toml"
    old = target / "migrated.toml"
    for path in (display, legacy_display, old):
        if path.is_symlink() or (path.exists() and (
                not path.is_file() or path.stat().st_uid != os.geteuid()
                or path.stat().st_size > 1024 * 1024)):
            raise ValueError("Unsafe Umbriel display state: " + str(path))
    for candidate in (display, legacy_display):
        if candidate.is_file():
            data = candidate.read_bytes()
            tomllib.loads(data.decode("utf-8"))
            return data, ("current Umbriel display state" if candidate == display
                          else "preserved prior Umbriel display state")
    if old.is_file():
        return display_only_from_legacy(old.read_bytes()), "historical Umbriel display state"
    native = home / ".config/umbriel/config.toml"
    state = home / ".local/state/awtarchy"
    if (native.exists() or target.exists()
            or (state / "umbriel-managed-baseline.json").exists()
            or (state / "umbriel-trial-baseline.json").exists()):
        return b"# No saved Umbriel output rules; native defaults apply.\n", "existing Umbriel install"
    src = repo / "compositors/umbriel"
    spec = importlib.util.spec_from_file_location("awtarchy_umbriel_display", src / "migrate.py")
    migrator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migrator)
    override = os.environ.get("AWTARCHY_MIGRATE_FROM", "auto")
    data, info = migrator.migrate(home, override)
    print("DISPLAY IMPORT: " + info["source"] + ", verified outputs=" +
          str(info["outputs"]) + "; shortcuts=0")
    return data, "first installation"


def native_validation_deferred(mode: str) -> bool:
    """Only read-only previews may defer validation against a legacy Git binary."""
    if mode != "preview" or shutil.which("pacman") is None:
        return False
    try:
        # Targeted queries may resolve a virtual provide to another package.
        # Only the complete installed-name inventory proves exact identity.
        query = subprocess.run(["pacman", "-Qq"],
                               capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if query.returncode != 0:
        return False
    names = set(query.stdout.splitlines())
    return "umbriel-git" in names and "umbriel" not in names


def desired_files(repo: Path, home: Path, stage: Path, *,
                  native_validation: bool = True) -> dict[Path, bytes]:
    src = repo / "compositors/umbriel"
    config = home / ".config"
    target = config / "umbriel/awtarchy"
    target_config = target / "config"
    target_scripts = target / "scripts"
    sources = {
        config / "umbriel/config.toml": src / "native-config.toml",
        target_config / "config.toml": src / "config.toml",
    }
    for index in range(1, 10):
        name = f"vibrance-{index}.glsl"
        sources[target_config / name] = src / name
    # A separate, display-only include avoids inherited keybind conflicts.
    # Existing Umbriel state takes priority on every subsequent update.
    display, source = display_profile(repo, home, target)
    print("DISPLAY PROFILE: " + source)
    result = {target_config / "display.toml": display}
    guard_spec = importlib.util.spec_from_file_location(
        "awtarchy_umbriel_capture_guard", src / "screenshare-guard.py")
    guard_module = importlib.util.module_from_spec(guard_spec)
    guard_spec.loader.exec_module(guard_module)
    result[target_config / "capture-rules.toml"] = guard_module.render_defaults()
    floating_spec = importlib.util.spec_from_file_location(
        "awtarchy_umbriel_floating", src / "floating-windows.py")
    floating_module = importlib.util.module_from_spec(floating_spec)
    floating_spec.loader.exec_module(floating_module)
    result[target_config / "floating-rules.toml"] = floating_module.OFF
    game_cursor_spec = importlib.util.spec_from_file_location(
        "awtarchy_umbriel_game_cursor", src / "game-cursor-lock.py")
    game_cursor_module = importlib.util.module_from_spec(game_cursor_spec)
    game_cursor_spec.loader.exec_module(game_cursor_module)
    result[target_config / "game-cursor-rules.toml"] = game_cursor_module.OFF
    theme_spec = importlib.util.spec_from_file_location(
        "awtarchy_umbriel_colors", src / "theme-colors.py")
    theme_module = importlib.util.module_from_spec(theme_spec)
    theme_spec.loader.exec_module(theme_module)
    engine_path = repo / "config/awtarchy/scripts/theme_engine.py"
    if engine_path.is_symlink() or not engine_path.is_file():
        raise ValueError("Missing or unsafe shared theme engine")
    theme = theme_module.palette(home, engine_path=engine_path)
    result[target_config / "theme.toml"] = theme_module.render_toml(theme)
    initial_quickshell_palette = theme_module.quickshell_palette(theme)
    # On the first Umbriel install, reflect the user's last selected
    # Awtarchy theme in its own picker state; never replace a later Umbriel
    # theme selection, which is protected by the separate managed baseline.
    shared_theme = home / ".local/state/awtarchy/active-theme"
    if (shared_theme.is_file() and not shared_theme.is_symlink()
            and shared_theme.stat().st_uid == os.geteuid()):
        name = shared_theme.read_text(encoding="utf-8").strip()
        if theme_module.valid_theme_name(name):
            try:
                theme_module.palette(home, name, engine_path=engine_path)
            except ValueError:
                pass
            else:
                result[home / ".local/state/awtarchy/active-theme-umbriel"] = (
                    name + "\n").encode()
    for name in ("session.sh", "application-state.sh", "cursor-theme.py", "diagnose-session.sh", "awtwall.sh", "login-sound.sh", "ipc.sh", "monitor-info.py", "workspace-state.py",
                 "workspace-events.py", "capture.sh", "toggle-utility.py",
                 "display-settings.py", "lock.sh", "lock-manager.sh", "lock-capture.sh",
                 "idle-action.sh", "idle-manager.py", "swayidle.conf",
                 "mode-control.py", "mouse_modifier.py", "resize.py", "animations.sh",
                 "default-apps.sh", "steam-layout.sh", "workspace-nav.py",
                 "screenshare-guard.sh", "screenshare-guard.py",
                 "sensitive-capture.sh", "vpn-position.py",
                 "floating-windows.sh", "floating-windows.py", "game-cursor-lock.py",
                 "position.sh", "runtime-rules.sh", "theme-apply.sh", "theme-colors.py"):
        sources[target_scripts / name] = src / name
    sources[target_scripts / "cursor_common.py"] = repo / "compositors/cursor_common.py"
    sources[target_scripts / "portal_session.py"] = repo / "compositors/portal_session.py"
    sources[target_scripts / "desktop-tools.py"] = repo / "compositors/desktop-tools.py"
    # Native wrapper dispatches Quickshell save/copy/reset through the one
    # shared implementation; its compositor-specific manager path is explicit.
    # Default applications are a genuinely shared helper, not Hyprland state.
    shared_app = repo / "config/awtarchy/scripts/default_applications.py"
    if shared_app.is_symlink() or not shared_app.is_file():
        raise ValueError("Missing or unsafe shared default-applications helper")
    result[home / ".config/awtarchy/scripts/default_applications.py"] = shared_app.read_bytes()
    # Native smtty uses the shared Foot helper, not optional Hyprland dots.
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
    # Umbriel-only installs must never depend on Hyprland dotfiles (#107).
    shared_lock_focus = repo / "config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"
    if shared_lock_focus.is_symlink() or not shared_lock_focus.is_file():
        raise ValueError("Missing or unsafe shared lock focus helper")
    result[home / ".config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"] = shared_lock_focus.read_bytes()
    # Awtarchy Tips is provisioned for Umbriel-only installs without copying
    # the Hyprland script tree (issue #107).
    tips_source = repo / "config/hypr/scripts/awtarchy-tips-tui.sh"
    if tips_source.is_symlink() or not tips_source.is_file():
        raise ValueError("Missing or unsafe Awtarchy Tips TUI source")
    result[home / ".config/awtarchy/scripts/awtarchy-tips-tui.sh"] = tips_source.read_bytes()
    # Umbriel-only installation must not depend on Hyprland dotfiles.
    for name in ("idle_media_guard.py", "play_pause.sh", "cpu_temp.sh", "system_temperatures.sh", "memory_topology.sh", "quickshell_battery_care.sh", "quickshell_battery_health.sh"):
        source = repo / "config/awtarchy/scripts" / name
        if source.is_symlink() or not source.is_file():
            raise ValueError("Missing or unsafe shared hardware helper: " + name)
        result[home / ".config/awtarchy/scripts" / name] = source.read_bytes()
    # Screenshot preferences are shared; stage the known-good helper without
    # writing into any source compositor's installed configuration.
    sources[target_scripts / "screenshot_sound.sh"] = repo / "config/hypr/scripts/screenshot_sound.sh"
    # Sched-ext uses the same restricted Awtarchy core and authorization
    # across compositors, staged privately rather than calling Hyprland.
    sources[target_scripts / "scheduler.sh"] = repo / "compositors/sway/scheduler.sh"
    # The rendered shell uses the same unprivileged LED watcher as Sway.
    sources[target_scripts / "keyboard-state.py"] = repo / "compositors/sway/keyboard-state.py"
    for name in ("hypr_quicksettings_core.sh", "hypr_quicksettings.sh"):
        sources[target_scripts / name] = repo / "config/hypr/scripts" / name
    # Carry Sway's tested, isolated login sound without touching installed
    # Hyprland, compositor configuration, or the shared sound preferences.
    audio = repo / "config/hypr/sounds/awtarchy-login.mp3"
    if (not audio.is_file() or audio.is_symlink() or audio.stat().st_size < 100):
        raise ValueError("Unsafe Awtarchy login audio source")
    result[target / "assets/awtarchy-login.mp3"] = audio.read_bytes()
    for dst, origin in sources.items():
        if origin.is_symlink() or not origin.is_file():
            raise ValueError("Unsafe Umbriel source " + str(origin))
        result[dst] = origin.read_bytes()
    tomllib.loads(result[target_config / "config.toml"].decode())
    tomllib.loads(result[config / "umbriel/config.toml"].decode())
    # Validate the full include stack before staging any live user config.
    # An invalid native config must not be installed or activated.
    if native_validation and shutil.which("umbriel") is not None:
        testroot = stage / "validate/umbriel"
        testroot.mkdir(parents=True, exist_ok=True)
        for name, data in (
            ("config.toml", result[config / "umbriel/config.toml"]),
            ("awtarchy/config/config.toml", result[target_config / "config.toml"]),
            ("awtarchy/config/display.toml", result[target_config / "display.toml"]),
            ("awtarchy/config/theme.toml", result[target_config / "theme.toml"]),
            ("awtarchy/config/capture-rules.toml",
             result[target_config / "capture-rules.toml"]),
            ("awtarchy/config/floating-rules.toml",
             result[target_config / "floating-rules.toml"]),
            ("awtarchy/config/game-cursor-rules.toml",
             result[target_config / "game-cursor-rules.toml"]),
        ):
            dest = testroot / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        for index in range(1, 10):
            name = f"vibrance-{index}.glsl"
            (testroot / "awtarchy/config" / name).write_bytes(result[target_config / name])
        env = dict(os.environ)
        env["XDG_CONFIG_HOME"] = str(testroot.parent)
        check = subprocess.run(["umbriel", "config", "validate"], env=env,
                               capture_output=True, text=True, timeout=12)
        if check.returncode:
            raise ValueError("Umbriel rejected display-only config: " +
                             (check.stderr or check.stdout).strip()[:16000])

    rendered = stage / "awtarchy-umbriel"
    manager = stage / "quickshell.sh"
    subprocess.run([sys.executable, str(src / "render-quickshell.py"),
                    "--repo", str(repo), "--dest", str(rendered)],
                   check=True, timeout=70)
    subprocess.run([sys.executable, str(src / "render-manager.py"),
                    "--repo", str(repo), "--dest", str(manager)],
                   check=True, timeout=40)
    for asset in sorted(rendered.iterdir()):
        if not asset.is_file() or asset.is_symlink():
            raise ValueError("Unexpected rendered Umbriel shell asset")
        result[config / "quickshell/awtarchy-umbriel" / asset.name] = (
            initial_quickshell_palette if asset.name == "theme.json"
            else asset.read_bytes())
    result[target_scripts / "quickshell.sh"] = manager.read_bytes()
    # Keep native Umbriel IPC intact by forwarding every non-TTY/argument call.
    launcher = src / "tty-launch.sh"
    if launcher.is_symlink() or not launcher.is_file():
        raise ValueError("Missing safe Umbriel TTY launcher")
    result[home / ".local/bin/umbriel"] = launcher.read_bytes()
    for name, content in port_brightness(repo).items():
        result[target_scripts / name] = content
    for name, content in port_quicksettings(repo).items():
        result[target_scripts / name] = content
    return result


def safe_directories(home: Path):
    for relative in (".config", ".config/awtarchy", ".config/awtarchy/scripts",
                     ".config/umbriel",
                     ".config/umbriel/awtarchy", ".config/umbriel/awtarchy/config",
                     ".config/umbriel/awtarchy/scripts",
                     ".config/umbriel/awtarchy/assets",
                     ".config/quickshell", ".config/quickshell/awtarchy-umbriel",
                     ".local", ".local/bin", ".local/state", ".local/state/awtarchy"):
        item = home / relative
        if item.is_symlink() or (item.exists() and not item.is_dir()):
            raise ValueError("Unsafe Umbriel destination directory " + str(item))
        if item.exists() and item.stat().st_uid != os.geteuid():
            raise ValueError("Unowned Umbriel destination directory " + str(item))


def atomic_write(path: Path, data: bytes, backup: bool):
    staged_name = None
    previous, previous_mode = regular_bytes(path)
    mode = managed_mode(path, previous_mode)
    try:
        with tempfile.NamedTemporaryFile(prefix=".umbriel-stage-", dir=path.parent,
                                         delete=False) as staged:
            staged_name = staged.name
            os.fchmod(staged.fileno(), mode)
            staged.write(data)
            staged.flush()
            os.fsync(staged.fileno())
        if backup:
            import datetime
            tag = datetime.datetime.now(datetime.timezone.utc).strftime(
                "%Y%m%d-%H%M%S-%f")
            backup_path = path.with_name(path.name + ".backup-" + tag)
            with backup_path.open("xb") as handle:
                os.fchmod(handle.fileno(), 0o600)
                handle.write(previous)
                handle.flush()
                os.fsync(handle.fileno())
        os.replace(staged_name, path)
        staged_name = None
    finally:
        if staged_name is not None and os.path.exists(staged_name):
            os.unlink(staged_name)


def reconcile(repo: Path, home: Path, mode: str, *, reset_managed: bool = False, live_preview=None):
    if mode not in ("preview", "apply"):
        raise ValueError("Invalid Umbriel staging mode")
    if os.geteuid() == 0:
        raise ValueError("Do not stage Umbriel files as root")
    if home.is_symlink() or not home.is_dir():
        raise ValueError("Unsafe home directory")
    safe_directories(home)
    with ComponentTransaction(home, "umbriel", mode == "apply") as transaction:
        reconcile_profile(repo, home, mode, transaction, reset_managed=reset_managed, live_preview=live_preview)


def reconcile_profile(repo, home, mode, transaction, *, reset_managed=False, live_preview=None):
    state = home / ".local/state/awtarchy/umbriel-managed-baseline.json"
    previous_state = home / ".local/state/awtarchy/umbriel-trial-baseline.json"
    for candidate in (state, previous_state):
        if candidate.is_symlink() or (candidate.exists() and (
                not candidate.is_file() or candidate.stat().st_uid != os.geteuid())):
            raise ValueError("Unsafe Umbriel managed baseline")
    baseline_bytes, _ = regular_bytes(state)
    baseline = {}
    config_base = None
    # Adopt the existing exact-hash manifest; retain it as rollback evidence.
    source_state = state if state.is_file() else previous_state
    if reset_managed and not source_state.is_file():
        raise ValueError("Umbriel managed reset requires an existing Awtarchy baseline")
    if source_state.is_file():
        contents = json.loads(source_state.read_text(encoding="utf-8"))
        if (not isinstance(contents, dict) or contents.get("version") != 1
                or not isinstance(contents.get("hashes"), dict)):
            raise ValueError("Invalid Umbriel baseline manifest")
        baseline = contents["hashes"]
        config_base = contents.get("config_base_sha256")
        if config_base is not None and (not isinstance(config_base, str)
                or re.fullmatch(r"[0-9a-f]{64}", config_base) is None):
            raise ValueError("Invalid Umbriel configuration base checksum")
        if any(not isinstance(k, str) or not isinstance(v, str)
               or not re.fullmatch(r"[0-9a-f]{64}", v) for k, v in baseline.items()):
            raise ValueError("Invalid Umbriel baseline entries")
    native_validation = not native_validation_deferred(mode)
    if not native_validation:
        print("Native validation deferred for legacy Umbriel package; stable validation is required before applying.")
    with tempfile.TemporaryDirectory(prefix="umbriel-render-") as temp:
        desired = desired_files(repo, home, Path(temp), native_validation=native_validation)
    native = home / ".config/umbriel/config.toml"
    native_source = desired[native]
    live = LivePreview(home, "umbriel", baseline, desired, live_preview) if live_preview else None
    # Never quietly install a shell that the native session will not load.
    if native.is_symlink() or (native.is_file()
            and native.read_bytes() != native_source
            and baseline.get(str(native.relative_to(home)))
                != digest(native.read_bytes())):
        raise ValueError(
            "Personal Umbriel config exists. Preserved; refusing to override "
            "it or misrepresent that Awtarchy will launch. Add an include manually "
            "or test on a fresh Umbriel config.")
    for target in desired:
        if target.is_symlink() or (target.exists() and (
                not target.is_file() or target.stat().st_uid != os.geteuid())):
            raise ValueError("Unsafe or unowned Umbriel file " + str(target))
    # Preserve genuine personal edits in the legacy Umbriel profile as well
    # as its exact checksum history. New managed paths are never linked to the
    # old directory, and the original directory is never removed implicitly.
    legacy_root = home / ".config/umbriel/awtarchy-trial"
    target_root = home / ".config/umbriel/awtarchy"
    personalized = {}
    if not state.is_file() and (legacy_root.exists() or legacy_root.is_symlink()):
        if (legacy_root.is_symlink() or not legacy_root.is_dir()
                or legacy_root.stat().st_uid != os.geteuid()):
            raise ValueError("Unsafe legacy Umbriel config directory")
        for target in desired:
            if not target.is_relative_to(target_root):
                continue
            relative = target.relative_to(target_root)
            old = legacy_root / relative
            # The first Umbriel trial stored native scripts flat at the
            # profile root. Later trials used scripts/. Both layouts must
            # remain readable during a one-time, checksum-managed upgrade.
            flat = (legacy_root / relative.name
                    if relative.parts[0] == "scripts" else None)
            if flat is not None and os.path.lexists(flat):
                if os.path.lexists(old):
                    raise ValueError("Ambiguous legacy Umbriel script locations: "
                                     + str(old) + " and " + str(flat))
                old = flat
            if not os.path.lexists(old):
                continue
            if (old.parent != legacy_root and
                    (old.parent.is_symlink() or not old.parent.is_dir()
                     or old.parent.stat().st_uid != os.geteuid())):
                raise ValueError("Unsafe legacy Umbriel directory " + str(old.parent))
            if (old.is_symlink() or not old.is_file()
                    or old.stat().st_uid != os.geteuid()
                    or old.stat().st_nlink != 1):
                raise ValueError("Unsafe legacy Umbriel file " + str(old))
            old_key = str(old.relative_to(home))
            data = old.read_bytes()
            if flat is not None and old == flat and old_key not in baseline:
                # An orphaned flat file is not proof of an installed profile.
                # Leave it available for manual review; do not run it.
                print("PRESERVE untracked legacy Umbriel script " + old_key)
                continue
            if baseline.get(old_key) != digest(data):
                if target.exists():
                    raise ValueError("Both legacy and new personalized Umbriel files exist: " + str(target))
                if flat is not None and old == flat and b"umbriel/awtarchy-trial" in data:
                    # Do not guess whether an embedded old path referred to
                    # native config, scripts or assets in a personalized file.
                    print("PRESERVE legacy Umbriel script with old path references; "
                          "manual merge required: " + old_key)
                    continue
                personalized[target] = (
                    data if flat is not None and old == flat else
                    data.replace(b"umbriel/awtarchy-trial",
                                 b"umbriel/awtarchy"))
    # #354: Move native TOML under config/ without deleting legacy files.
    # A previous display profile is already selected by display_profile().
    # Stock non-display files use current source; user-modified ones retain
    # their exact bytes in the new path. A symlink/unowned legacy file is not
    # authority to read or migrate anything.
    extra_display = None
    for name in ("config.toml", "display.toml", "theme.toml",
                 "capture-rules.toml", "floating-rules.toml",
                 "display-settings.toml"):
        former = target_root / name
        modern = target_root / "config" / name
        if (former.is_symlink() or former.exists() and
                (not former.is_file() or former.stat().st_uid != os.geteuid())):
            raise ValueError("Unsafe legacy Umbriel config: " + str(former))
        if (modern.is_symlink() or modern.exists() and
                (not modern.is_file() or modern.stat().st_uid != os.geteuid())):
            raise ValueError("Unsafe organized Umbriel config: " + str(modern))
        if not former.is_file() or modern.exists() or name == "display.toml":
            continue
        data = former.read_bytes()
        tomllib.loads(data.decode("utf-8"))
        if name == "display-settings.toml":
            extra_display = (modern, data)
        elif baseline.get(str(former.relative_to(home))) != digest(data):
            personalized[modern] = data

    # Migrate only verified user-modified legacy script copies. New installs
    # place their compositor-specific adapters under scripts/. Older root
    # files remain untouched for independently customized native configs.
    for modern in desired:
        if not modern.is_relative_to(target_root / "scripts"):
            continue
        previous = target_root / modern.name
        if (previous.is_symlink() or previous.exists() and
                (not previous.is_file()
                 or previous.stat().st_uid != os.geteuid())):
            raise ValueError("Unsafe legacy Umbriel script: " + str(previous))
        if modern.exists() or not previous.is_file():
            continue
        old_data = previous.read_bytes()
        if baseline.get(str(previous.relative_to(home))) != digest(old_data):
            personalized[modern] = old_data

    # Resolve the main configuration before touching any installed shell files.
    # The manifest records the pristine upstream hash, not merged user bytes.
    main_config = target_root / "config/config.toml"
    stock = desired[main_config]
    main_key = str(main_config.relative_to(home))
    # Explicit reset is limited to known static files in the private profile.
    # Generated preferences, custom entrypoints and shared files retain their
    # ordinary preservation policy; unknown files and legacy originals stay.
    shell_root = home / ".config/quickshell/awtarchy-umbriel"
    reset_paths = {
        path for path in desired
        if reset_managed and (
            path == main_config
            or path.is_relative_to(target_root / "scripts")
            or path.is_relative_to(target_root / "assets")
            or (path.parent == shell_root and path.suffix in (".qml", ".js")))
    }
    reset_before = {path: regular_bytes(path)[0] for path in reset_paths}
    main_config_was_present = main_config.is_file()
    local_main = main_config.read_bytes() if main_config_was_present else personalized.get(main_config)
    merged_main = stock
    merge_reason = "clean reset" if reset_managed else "stock"
    if local_main is not None and not reset_managed:
        recorded = config_base or baseline.get(main_key)
        if not main_config.exists():
            for old in (target_root / "config.toml", legacy_root / "config/config.toml"):
                if old.is_file() and baseline.get(str(old.relative_to(home))):
                    recorded = baseline[str(old.relative_to(home))]
                    break
        merged_main, merge_reason = merge_config(repo, state.parent, recorded, local_main, stock)
    snapshot = stock_path(state.parent, stock)
    if regular_stock(snapshot) and snapshot.read_bytes() != stock:
        raise ValueError("Umbriel stock snapshot checksum mismatch")
    status = state.parent / "umbriel-config-update-status"
    if status.is_symlink() or (status.exists() and (
            not status.is_file() or status.stat().st_uid != os.geteuid())):
        raise ValueError("Unsafe Umbriel update status file")
    # Validate the actual planned native include stack, including preserved
    # fragments and the optional user-owned display editor file.
    with tempfile.TemporaryDirectory(prefix="umbriel-effective-") as temp:
        root = Path(temp) / "umbriel"
        for target in (native, *(target_root / "config" / name for name in
                ("config.toml", "theme.toml", "display.toml", "capture-rules.toml",
                 "floating-rules.toml", "game-cursor-rules.toml"))):
            data = desired[target]
            if target == main_config:
                data = merged_main
            elif target.exists() and baseline.get(str(target.relative_to(home))) != digest(target.read_bytes()):
                data = target.read_bytes() if target != native else desired[target]
            elif target in personalized:
                data = personalized[target]
            dest = root / target.relative_to(native.parent)
            dest.parent.mkdir(parents=True, exist_ok=True)
            tomllib.loads(data.decode("utf-8"))
            dest.write_bytes(data)
        for index in range(1, 10):
            name = f"vibrance-{index}.glsl"
            target = target_root / "config" / name
            resetting_shader = target in reset_paths
            data = desired[target] if resetting_shader else personalized.get(target, desired[target])
            if not resetting_shader and target.exists() and baseline.get(str(target.relative_to(home))) != digest(target.read_bytes()):
                data = target.read_bytes()
            (root / target.relative_to(native.parent)).write_bytes(data)
        optional = target_root / "config/display-settings.toml"
        if optional.is_symlink() or (optional.exists() and
                (not optional.is_file() or optional.stat().st_uid != os.geteuid())):
            raise ValueError("Unsafe Umbriel display settings")
        optional_data = optional.read_bytes() if optional.is_file() else (
            extra_display[1] if extra_display else None)
        if optional_data is not None:
            tomllib.loads(optional_data.decode("utf-8"))
            (root / optional.relative_to(native.parent)).write_bytes(optional_data)
        if native_validation and shutil.which("umbriel") is not None:
            check = subprocess.run(["umbriel", "config", "validate"],
                env={**os.environ, "XDG_CONFIG_HOME": temp},
                capture_output=True, text=True, timeout=12)
            if check.returncode:
                raise ValueError("Umbriel rejected merged native configuration: " +
                                 (check.stderr or check.stdout).strip()[:16000])
    print("Umbriel main config: " + merge_reason)
    updated = dict(baseline)
    if merged_main == stock:
        updated[main_key] = digest(stock)
    else:
        # A merge ancestor is not authority to restore personalized files.
        updated.pop(main_key, None)
    if mode == "apply":
        state.parent.mkdir(parents=True, exist_ok=True)
        if not snapshot.exists():
            atomic_write(snapshot, stock, False)
    new_files = changes = preserved = 0
    # Install display state before publishing the native include that references it.
    # On an already running Umbriel session this avoids an incomplete reload.
    native = home / ".config/umbriel/config.toml"
    ordered = sorted(desired, key=lambda path: (
        path == native, str(path)))
    for target in ordered:
        # A saved monitor editor override is optional, user-owned state.
        # Copy it only once and before switching the native include.
        if target == native and extra_display is not None:
            destination, old_bytes = extra_display
            if not destination.exists() and not destination.is_symlink():
                print(("MIGRATE PERSONAL " if mode == "apply" else
                       "WOULD MIGRATE PERSONAL ") + str(destination.relative_to(home)))
                if mode == "apply":
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    transaction.write(destination, old_bytes, atomic_write, False,
                                      expected=None, check_expected=True)
        resetting = target in reset_paths
        content = desired[target] if resetting else personalized.get(target, desired[target])
        if target == main_config:
            content = merged_main
        key = str(target.relative_to(home))
        is_personal_migration = target in personalized and not resetting
        expected = digest(content)
        existing = regular_bytes(target)[0] if resetting else (
            target.read_bytes() if target.exists() else None)
        if resetting and existing != reset_before[target]:
            raise ValueError("Umbriel reset target changed during preflight; preserving " + key)
        if target == main_config:
            # Never replace a main file modified since preflight.
            if target.is_symlink() or (main_config_was_present and existing != local_main) or (not main_config_was_present and existing is not None):
                raise ValueError("Umbriel main config changed during update; preserving it")
            if existing != content:
                action = "RESET" if resetting else "MERGE"
                print(("" if mode == "apply" else "WOULD ") + action + " " + key +
                      " (" + merge_reason + ")")
                if mode == "apply":
                    target.parent.mkdir(parents=True, exist_ok=True)
                    transaction.write(target, content, atomic_write, existing is not None,
                                      expected=digest(existing) if existing is not None else None,
                                      check_expected=True)
                changes += 1
            continue
        if existing == content:
            if (mode == "apply" and not is_personal_migration
                    and (target != home / ".config/umbriel/awtarchy/config/display.toml"
                         or baseline.get(key) == expected)):
                updated[key] = expected
            continue
        if existing is None:
            new_files += 1
            print(("MIGRATE PERSONAL " if is_personal_migration else
                   "INSTALL " if mode == "apply" else "WOULD INSTALL ") + key)
            if mode == "apply":
                target.parent.mkdir(parents=True, exist_ok=True)
                transaction.write(target, content, atomic_write, False,
                                  expected=None, check_expected=True)
                if not is_personal_migration:
                    updated[key] = expected
            continue
        if not resetting and baseline.get(key) != digest(existing):
            preserved += 1
            print("PRESERVE personalized file " + key)
            continue
        changes += 1
        action = "RESET" if resetting else "UPDATE"
        print(("" if mode == "apply" else "WOULD ") + action + " "
              + key + " (original backup)")
        if mode == "apply":
            # A settings editor may modify the file after our initial scan.
            # Never turn a stale baseline into authority over a newer edit.
            if target.is_symlink() or not target.is_file() or target.read_bytes() != existing:
                raise ValueError("Umbriel file changed during update; preserving " + key)
            transaction.write(target, content, atomic_write, True,
                              expected=digest(existing), check_expected=True)
            updated[key] = expected
    if mode == "apply":
        state.parent.mkdir(parents=True, exist_ok=True)
        transaction.write(state, (json.dumps({"version": 1, "hashes": updated,
                     "config_base_sha256": digest(stock)},
                     indent=2, sort_keys=True) + "\n").encode(), atomic_write, bool(state.exists()),
                     expected=digest(baseline_bytes) if baseline_bytes is not None else None,
                     check_expected=True)
        if live:
            live.commit(transaction)
        else:
            transaction.commit()
        try:
            snapshot_menu_stock(home, "umbriel", updated)
            atomic_write(status, b"merged\n" if merged_main != stock else b"current\n", False)
        except (OSError, ValueError) as error:
            if live:
                raise AcceptedUpdateError(str(error)) from error
            raise
    print("Umbriel files: new=%s updated=%s preserved=%s"
          % (new_files, changes, preserved))
    print("Other compositor configurations and installed packages are untouched.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("preview", "apply"))
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--reset-managed", action="store_true",
                        help="Explicitly restore the private managed profile to stock defaults")
    parser.add_argument("--live-preview", choices=("confirm", "accept"))
    args = parser.parse_args()
    if args.live_preview and args.mode != "apply":
        parser.error("Live preview requires apply")
    try:
        reconcile(args.repo.resolve(), Path.home().resolve(), args.mode,
                  reset_managed=args.reset_managed, live_preview=args.live_preview)
    except UserRollback as error:
        print(str(error), file=sys.stderr)
        sys.exit(20)
    except RecoveryRequired as error:
        print(str(error), file=sys.stderr)
        sys.exit(23)
    except AcceptedUpdateError as error:
        print("Accepted desktop; further review required: " + str(error), file=sys.stderr)
        sys.exit(22)
    except (ValueError, OSError, UnicodeError, json.JSONDecodeError,
            subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        print("Umbriel staging: " + str(error), file=sys.stderr)
        if args.mode == "apply" and os.geteuid() != 0:
            try:
                home = Path.home().resolve()
                safe_directories(home)
                directory = home / ".local/state/awtarchy"
                status = directory / "umbriel-config-update-status"
                if directory.is_dir() and not status.is_symlink() and (
                        not status.exists() or status.is_file() and
                        status.stat().st_uid == os.geteuid()):
                    atomic_write(status, b"review-required\n", False)
            except (ValueError, OSError):
                pass
        sys.exit(1)
