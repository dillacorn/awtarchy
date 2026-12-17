#!/usr/bin/env python3
"""Read-only Sway trial preflight; no live compositor required."""
from pathlib import Path
import ast
import os
import re
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "compositors/sway"
CONFIG = (TRIAL / "config").read_text(encoding="utf-8").replace("$alt", "Mod1").replace("$super", "Mod4").replace("$mouse", "Mod4")
RUNTIME = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text(encoding="utf-8")
MANAGER = (ROOT / "local/share/awtarchy/awtarchy-compositor-manager.sh").read_text(encoding="utf-8")
LAUNCHER = (ROOT / "local/bin/awtarchy").read_text(encoding="utf-8")
INSTALLER = (ROOT / "awtarchy-install.sh").read_text(encoding="utf-8")

def command(*args):
    completed = subprocess.run(args, capture_output=True, text=True, timeout=40)
    assert completed.returncode == 0, (
        f"{args!r} failed: {completed.stdout}\n{completed.stderr}")

for path in sorted(TRIAL.glob("*.py")):
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
for path in sorted(TRIAL.glob("*.sh")) + [
    ROOT / "awtarchy-install.sh", ROOT / "local/bin/awtarchy",
    ROOT / "local/share/awtarchy/awtarchy-compositor-manager.sh",
    ROOT / "local/share/awtarchy/awtarchy-runtime.sh",
]:
    command("bash", "-n", str(path))

# Startup cleanup on Sway must be a no-op, while a privacy lock is never
# granted for a Quickshell layer-shell surface. Refuse requests off-session.
vpn_gate = TRIAL / "sensitive-capture.sh"
with tempfile.TemporaryDirectory(prefix="awtarchy-sway-vpn-gate-") as temp:
    def check_vpn_gate(action, desktop="sway", display="wayland-test", args=("network",)):
        return subprocess.run(
            ["bash", str(vpn_gate), *args, action],
            env={"HOME": temp, "XDG_CURRENT_DESKTOP": desktop,
                 "WAYLAND_DISPLAY": display, "PATH": "/usr/bin:/bin"},
            capture_output=True, text=True, timeout=8
        )
    assert check_vpn_gate("unlock").returncode == 0
    denied = check_vpn_gate("lock")
    assert denied.returncode != 0
    assert "cannot currently exclude Quickshell layer-shell VPN panels" in denied.stderr
    assert check_vpn_gate("unlock", desktop="Umbriel").returncode != 0
    assert check_vpn_gate("unlock", display="").returncode != 0
    assert check_vpn_gate("unexpected").returncode != 0
    assert check_vpn_gate("unlock", args=("wrong",)).returncode != 0
    assert not (Path(temp) / ".config").exists(), "VPN gate unexpectedly wrote user state"

assert "SwayWM_Migration_Trial_Investigation" in INSTALLER
for phrase in ('options+=("Install Sway")',
               'options+=("Remove Hyprland" "Remove Sway")', "compositor_menu()"):
    assert phrase in LAUNCHER, phrase
for phrase in ('COMPOSITOR_SELECTION="hyprland"', 'compositor_has_hyprland()',
               'compositor_has_sway()', 'install_sway_repo_dependencies_stage()',
               'install_sway_session_stage()', 'copy_awtarchy_configs_stage'):
    assert phrase in RUNTIME, phrase
assert "packages_to_install+=(sway)" not in RUNTIME
assert "for package in sway swaybg swayidle nwg-displays xdg-desktop-portal-wlr" in RUNTIME
assert "sway via aur-scan" not in RUNTIME
assert "JayWM_Migration_Trial_Investigation" not in RUNTIME

bindings = {}
for line in CONFIG.splitlines():
    if line.startswith("bindsym "):
        parts = line.split(maxsplit=3)
        # Sway accepts binding flags before the keysym. Preserve checks
        # for native mode toggles even when --inhibited is required.
        if parts[1].startswith("--"):
            _, _, key, action = parts
        else:
            _, key, action = line.split(maxsplit=2)
        bindings.setdefault(key, []).append(action)
for key, expected in {
    "Mod1+Tab": "focus-cycle.py next",
    "Mod4+Mod1+n": "mode-control.sh toggle noalt",
    "Mod4+Mod1+m": "mode-control.sh toggle mouse",
    "Mod4+Mod1+v": "mode-control.sh toggle vm",
    "Mod1+Shift+Tab": "focus-cycle.py prev",
    "Mod4+Shift+d": "capture.sh display-copy",
    "Mod4+Shift+f": "capture.sh display",
    "Mod1+p": "ipc.sh launcher toggle",
    "Mod4+d": "ipc.sh launcher toggle",
    "Mod4+p": "ipc.sh powermenu begin",
    "Mod1+Shift+b": "toggle-utility.py btop",
    "Mod4+Shift+b": "toggle-utility.py btop",
    "Mod4+Mod1+b": "control rotateBarFocused",
    "Mod4+Control+b": "control flipBarFocused",
    "Mod4+Mod1+Control+b": "control toggleBarAutoHideFocused",
    "Mod4+t": "ipc.sh themes toggle",
    "Mod4+w": "toggle-utility.py wallpicker",
    "Mod4+Control+m": "toggle-utility.py displays",
    "Mod1+Control+Shift+Down": "move workspace to output down",
    "Mod1+Control+Shift+Up": "move workspace to output up",
}.items():
    assert key in bindings, f"Missing {key}"
    assert any(expected in action for action in bindings[key]), key
# Hyprland hotkey parity: no retired Fuzzel dependency or accidental
# compositor reload on the split-orientation shortcut.
expected_parity = {
    "Mod4+Shift+w": "exec bash $trial/awtwall.sh --random-current",
    "Mod4+Control+w": "exec bash $trial/awtwall.sh --random-all",
    "Mod4+Mod1+w": "exec bash $trial/awtwall.sh --random-all-different",
    "Mod4+Mod1+e": "exec bash $trial/ipc.sh control toggleLockscreenEditor",
    "Mod4+Mod1+equal": "exec bash $trial/hypr-ddc-brightness.sh up 5",
    "Mod4+Mod1+minus": "exec bash $trial/hypr-ddc-brightness.sh down 5",
    "Mod1+Shift+r": "split toggle",
    "Mod4+Mod1+Shift+r": "reload",
    "Mod4+Control+Shift+bracketleft": "move workspace to output left",
    "Mod4+Control+Shift+bracketright": "move workspace to output right",
}
for chord, action in expected_parity.items():
    assert bindings.get(chord) == [action], (chord, bindings.get(chord))
assert "exec fuzzel" not in CONFIG
setup = (TRIAL / "setup.sh").read_text(encoding="utf-8")
# WireGuard is compositor-neutral even though the protected Quickshell VPN
# panel remains closed until layer-shell capture exclusion is available.
shared_wireguard = ROOT / "config/awtarchy/scripts/quickshell_wireguard.sh"
assert shared_wireguard.is_file() and not shared_wireguard.is_symlink()
assert shared_wireguard.read_bytes() == (ROOT / "config/hypr/scripts/quickshell_wireguard.sh").read_bytes()
for entry in ("shared_wireguard_source", "shared_wireguard_target",
              'install -m 0755 -- "$shared_wireguard_source" "$shared_wireguard_target"'):
    assert entry in setup
assert 'result[home / ".config/awtarchy/scripts/quickshell_wireguard.sh"]' in (TRIAL / "sync.py").read_text()
assert '"/hypr/scripts/quickshell_wireguard.sh": "/awtarchy/scripts/quickshell_wireguard.sh"' in (TRIAL / "render-quickshell.py").read_text()
assert "foot fuzzel" not in setup
assert 'login_audio_target="$config/sway/awtarchy/assets/awtarchy-login.mp3"' in setup
assert '".config/sway/awtarchy/assets/awtarchy-login.mp3"' in (TRIAL / "sync.py").read_text()
for entry in ("shared_awtwall_source", "shared_awtwall_target",
              'install -m 0755 -- "$shared_awtwall_source" "$shared_awtwall_target"'):
    assert entry in setup
sync_source = (TRIAL / "sync.py").read_text()
assert 'result[home / ".config/awtarchy/scripts/awtwall.sh"]' in sync_source
assert sync_source.count('".config/awtarchy/scripts/awtwall.sh"') == 3
shared_awtwall = ROOT / "config/awtarchy/scripts/awtwall.sh"
assert shared_awtwall.is_file() and not shared_awtwall.is_symlink()
assert '/usr/bin/awtwall' in shared_awtwall.read_text()
# All three compositors now use the same packaged-first executable resolver.
hyprland = (ROOT / "config/hypr/hyprland.lua").read_text()
hypr_init = (ROOT / "config/hypr/scripts/awtwall-awtarchy-init.sh").read_text()
for action in ("--random-current", "--random-all", "--random-all-different"):
    assert hyprland.count('"bash ~/.config/awtarchy/scripts/awtwall.sh ' + action + '"') == 2
assert 'wallpicker awtwall --resume' not in hyprland
assert 'foot --app-id wallpicker bash ~/.config/awtarchy/scripts/awtwall.sh --resume' in hyprland
assert 'exec bash "$helper" --restore' in hypr_init
assert 'exec awtwall --restore' not in hypr_init
for native in (TRIAL / "awtwall.sh", ROOT / "compositors/umbriel/awtwall.sh"):
    assert 'awtarchy/scripts/awtwall.sh' in native.read_text()
    with tempfile.TemporaryDirectory(prefix="awtarchy-awtwall-adapter-") as temp:
        cfg = Path(temp) / ".config/awtarchy/scripts"
        cfg.mkdir(parents=True)
        helper = cfg / "awtwall.sh"
        helper.write_text(r"""#!/usr/bin/env bash
printf 'called: %s\n' "$1"
""")
        env = dict(os.environ, HOME=temp, XDG_CONFIG_HOME=str(Path(temp) / ".config"))
        called = subprocess.run(["bash", str(native), "--random-current"],
                                env=env, capture_output=True, text=True, timeout=8)
        assert called.returncode == 0, (native, called.stderr)
        assert called.stdout.strip() == "called: --random-current"
        helper.unlink()
        refused = subprocess.run(["bash", str(native), "--random-current"],
                                 env=env, capture_output=True, text=True, timeout=8)
        assert refused.returncode != 0 and "unsafe shared Awtwall" in refused.stderr
assert "foot fuzzel" not in RUNTIME.split(
    "install_sway_repo_dependencies_stage() {", 1)[1].split(
        "\n}", 1)[0]
assert 'str(CONFIG / "sway/awtarchy/scripts/awtwall.sh"), "--resume"' in (
    TRIAL / "toggle-utility.py").read_text(encoding="utf-8")
assert "control:toggleLockscreenEditor" in (TRIAL / "ipc.sh").read_text()
assert "toggleLockscreenEditor" in (
    ROOT / "config/quickshell/awtarchy/shell.qml").read_text()

for rule in (
    "floating_modifier Mod4 normal",
    "seat seat0 xcursor_theme Bibata-Modern-Classic 24",
    "seat seat0 hide_cursor 0",
    "gaps inner 6", "gaps outer 9",
    "# AWTARCHY-SWAY-OUTPUTS-BEGIN",
    "# AWTARCHY-SWAY-OUTPUTS-END",
):
    assert rule in CONFIG, rule
# Flat pointer profile must match Hyprland's raw-input default.
assert re.search(r"input type:pointer \{\s*accel_profile flat\s*pointer_accel 0\s*\}", CONFIG), (
    "Sway must explicitly disable libinput mouse acceleration")
assert "input type:touchpad {" in CONFIG

# Discrete Sway controls must honor the same Qt style configuration as
# Hyprland. Ly starts the root-owned wrapper, not a login shell, so theme
# variables must be exported before it launches the compositor.
SESSION_LAUNCH = (TRIAL / "session-launch.sh").read_text(encoding="utf-8")
for key, value in (
    ("QT_QPA_PLATFORMTHEME", "qt5ct:qt6ct"),
    ("QT6CT_PLATFORM_PLUGIN", "qt6ct"),
    ("GTK_THEME", "Materia-dark"),
    ("XCURSOR_THEME", "Bibata-Modern-Classic"),
):
    assert f"export {key}={value}" in SESSION_LAUNCH
# D-Bus activated apps must see the same dark theme as direct Sway exec.
SESSION = (TRIAL / "session.sh").read_text(encoding="utf-8")
assert "export QT_QPA_PLATFORMTHEME=qt5ct:qt6ct" in SESSION
assert "QT_QPA_PLATFORMTHEME" in SESSION
assert "QT6CT_PLATFORM_PLUGIN" in SESSION
assert 'session_environment[@]' in SESSION
assert CONFIG.count("QT_QPA_PLATFORMTHEME=qt5ct:qt6ct python3") == 2
assert 'session-wrapper-update.sh" apply "$repo"' in MANAGER
assert 'session-wrapper-update.sh" plan "$repo"' in MANAGER
# The managed updater must recognize its own most recently installed stock
# launcher as safe to back up and refresh on the NEXT config update.
wrapper_update = (TRIAL / "session-wrapper-update.sh").read_text(encoding="utf-8")
stock_launcher_hash = subprocess.run(
    ["git", "hash-object", "--no-filters", "--", str(TRIAL / "session-launch.sh")],
    capture_output=True, text=True, check=True, timeout=10
).stdout.strip()
assert stock_launcher_hash in wrapper_update, (
    "Current stock Sway Ly launcher is missing from the preservation allowlist")
# An explicitly selected clean Awtarchy checkout must not depend on a retired
# hard-coded feature branch name; the calling manager selects the exact source.
assert '-n "$(git -C "$repo" branch --show-current)"' in wrapper_update
assert "feature/simplify-compositor-management" not in wrapper_update
assert "swaybg_command -" in CONFIG
assert "swaylock -f" not in CONFIG
assert "Mod4+Control+l exec swaylock" not in CONFIG
assert "swaylock" not in (TRIAL / "setup.sh").read_text()
assert "nwg-displays" in (TRIAL / "setup.sh").read_text()
assert "scheduler.sh" in (TRIAL / "setup.sh").read_text()
assert "hypr_quicksettings_core.sh" in (TRIAL / "setup.sh").read_text()
assert "hypr_quicksettings.sh" in (TRIAL / "sync.py").read_text()
assert "SCHEDULER = TRIAL / \"scheduler.sh\"" in (TRIAL / "quicksettings.py").read_text()
assert "scheduler_status()" in (TRIAL / "quicksettings.py").read_text()
assert '--authorize-scheduler-stdin' in (TRIAL / "quicksettings.py").read_text()
assert "tty-launch.sh" in (TRIAL / "setup.sh").read_text()
assert "/usr/local/bin/awtarchy-sway-session" in (TRIAL / "tty-launch.sh").read_text()
assert '/usr/bin/sway "$@"' in (TRIAL / "tty-launch.sh").read_text()
assert ".local/bin/sway" in (TRIAL / "sync.py").read_text()
assert "tty-launch.sh" in MANAGER

sway_package_stage = RUNTIME.split(
    "install_sway_repo_dependencies_stage() {", 1
)[1].split("install_arch_repo_apps_stage()", 1)[0]
assert "swaylock" not in sway_package_stage
assert " mako " not in sway_package_stage
sway_manager_install = MANAGER.split(
    'if [[ "$operation" == install-sway ]]; then\n  for pkg in ', 1
)[1].split("; do", 1)[0]
assert "swaylock" not in sway_manager_install.split()
assert "mako" not in sway_manager_install.split()
assert "nwg-displays" in sway_manager_install.split()
assert 'include outputs' in CONFIG and 'include ../workspaces' in CONFIG
assert "/awtarchy/scripts/default_applications.py" in CONFIG
assert "/hypr/scripts/default_applications.py" not in CONFIG
# Sway-only installs have no ~/.config/hypr/scripts/Qalc wrapper. Every
# normal, no-alt and VM-mode binding must run Qalc directly inside Foot.
qalc_command = "exec foot --app-id awtarchy-qalc --title Qalc qalc -s 'autocalc on'"
assert CONFIG.count(qalc_command) == 4
noalt_config = CONFIG.split('mode "noalt" {', 1)[1].split("\n}", 1)[0]
assert "    bindsym Mod4+Shift+c " + qalc_command in noalt_config
assert "    bindsym Mod1+Shift+c " + qalc_command not in noalt_config
assert "/hypr/scripts/qalc-terminal.sh" not in CONFIG
for chord in ("Mod1+Shift+c", "Mod4+Shift+c"):
    assert any(qalc_command == action for action in bindings[chord]), chord
# VM mode bind is nested/indented and deliberately excluded from the
# top-level bindsym parser above.
assert "    bindsym Mod4+Mod1+c " + qalc_command in CONFIG
assert "awtarchy/scripts/default_applications.py" in (TRIAL / "sync.py").read_text()
assert "awtarchy/scripts/default_applications.py" in (TRIAL / "setup.sh").read_text()
# Sway's Quick Settings and launcher settings must work without Hyprland
# installed. The managed Sway wrapper points to a separately staged source.
app_state = (TRIAL / "application-state.sh").read_text()
assert 'shared="$config/awtarchy/scripts/quickshell_application_state.sh"' in app_state
assert 'manager="$config/sway/awtarchy/scripts/quickshell.sh"' in app_state
assert "/hypr/scripts/quickshell_application_state.sh" not in app_state
for manifest in ("sync.py", "setup.sh"):
    assert "awtarchy/scripts/quickshell_application_state.sh" in (TRIAL / manifest).read_text(), manifest
backend = ROOT / "config/awtarchy/scripts/quickshell_application_state.sh"
assert backend.is_file() and not backend.is_symlink()
assert "quickshell-state.json" in backend.read_text()
assert "awtarchy/scripts/idle_inhibitor_global.sh" in (TRIAL / "setup.sh").read_text()
assert "awtarchy/scripts/idle_inhibitor_global.sh" in (TRIAL / "sync.py").read_text()
assert 'HYPR_QUICKSHELL_SCRIPT' in backend.read_text()
# Execute the real wrappers with a private fake shared backend. No Hyprland
# config is present, and manager selection/argument forwarding must be exact.
with tempfile.TemporaryDirectory(prefix="awtarchy-appstate-parity-") as tmp:
    cfg = Path(tmp) / ".config"
    backend_file = cfg / "awtarchy/scripts/quickshell_application_state.sh"
    backend_file.parent.mkdir(parents=True)
    backend_file.write_text(
        '#!/usr/bin/env bash\n'
        'printf "%s|%s|%s\n" "$HYPR_QUICKSHELL_SCRIPT" "$1" "$2"\n')
    for wm, path_to_manager, wrapper in (
        ("sway", "sway/awtarchy/scripts/quickshell.sh",
         TRIAL / "application-state.sh"),
        ("umbriel", "umbriel/awtarchy/scripts/quickshell.sh",
         ROOT / "compositors/umbriel/application-state.sh"),
    ):
        manager = cfg / path_to_manager
        manager.parent.mkdir(parents=True)
        manager.write_text("#!/bin/sh\n")
        result = subprocess.run(
            ["bash", str(wrapper), "set", "theme"],
            env={**os.environ, "HOME": tmp, "XDG_CONFIG_HOME": str(cfg)},
            capture_output=True, text=True, timeout=8)
        assert result.returncode == 0, (wm, result.stderr)
        assert result.stdout.strip() == f"{manager}|set|theme", (wm, result.stdout)
        backend_file.unlink()
        refused = subprocess.run(
            ["bash", str(wrapper), "status"],
            env={**os.environ, "HOME": tmp, "XDG_CONFIG_HOME": str(cfg)},
            capture_output=True, text=True, timeout=8)
        assert refused.returncode != 0, wm
        assert "shared state backend missing" in refused.stderr
        backend_file.write_text(
            '#!/usr/bin/env bash\n'
            'printf "%s|%s|%s\n" "$HYPR_QUICKSHELL_SCRIPT" "$1" "$2"\n')
assert "toggle-utility.py hyprmoncfg" not in CONFIG
assert 'for_window [app_id="^nwg-displays$"] floating enable, resize set 85 ppt 90 ppt, move position center' in CONFIG
# Historical, explicitly owned swaylock remains eligible for removal,
# without removing anything the user installed independently.
assert "swaybg swayidle swaylock" in MANAGER
screencast = (TRIAL / "screencast-chooser.conf").read_text()
assert "chooser_type=dmenu" in screencast
assert "portal-chooser.py" in screencast
assert "chooser_cmd=fuzzel" not in screencast
assert '.config/xdg-desktop-portal-wlr/sway' in (TRIAL / "sync.py").read_text()

# Every Hyprland explicitly-floating utility must float in Sway on native
# Wayland and XWayland. Keep class/app_id rules exact to avoid floating games.
HYPRLAND = (ROOT / "config/hypr/hyprland.lua").read_text(encoding="utf-8")
floating_utility_sizes = {
    "btop": "80 ppt 85 ppt",
    "maccel": "90 ppt 96 ppt",
    "smtty": "50 ppt 65 ppt",
    "smtty-O": "50 ppt 65 ppt",
    "wallpicker": "85 ppt 90 ppt",
    "awtarchy-qalc": "347 px 510 px",
    "awtarchy-default-apps": "540 px 460 px",
    "Wiremix": "65 ppt 70 ppt",
    "org.pulseaudio.pavucontrol": "55 ppt 70 ppt",
    "Pulsemixer": "55 ppt 70 ppt",
    "hypr_quicksettings": "70 ppt 50 ppt",
    "awtarchy-tips-tui": "50 ppt 50 ppt",
    "hyprbars": "30 ppt 10 ppt",
}
for utility, geometry in floating_utility_sizes.items():
    hypr_class = utility.replace(".", "\\\\.")
    assert any(
        f'match = {{ class = "{pattern}" }}, float = true' in HYPRLAND
        for pattern in (f"^{hypr_class}$", f"^({hypr_class})$")
    ), "Hyprland reference removed or changed its floating class: " + utility
    sway_pattern = utility.replace(".", "[.]")
    for criterion in ("app_id", "class"):
        rule = (f'for_window [{criterion}="^{sway_pattern}$"] floating enable, '
                f'resize set {geometry}, move position center')
        assert rule in CONFIG, "Missing Sway floating parity: " + rule

# The Qt main window carries this exact upstream title, while dialogs have
# different titles. Match all ProtonUp-Qt children for floating, but never
# apply 45%-by-45% main-window sizing to each child window.
for criterion in ("app_id", "class"):
    assert (f'for_window [{criterion}="' +
            '^(net[.]davidotek[.]pupgui2|pupgui2|ProtonUp-Qt)$"] floating enable') in CONFIG
assert ('for_window [title="^ProtonUp-Qt( - Wine/Proton Installer)?$"] '
        'floating enable, resize set 45 ppt 45 ppt, move position center') in CONFIG
assert 'for_window [window_type="dialog"] floating enable' in CONFIG
assert 'for_window [window_role="^(dialog|pop-up|task_dialog)$"] floating enable' in CONFIG
for line in CONFIG.splitlines():
    if line.startswith("for_window ") and "floating enable" in line:
        assert '[app_id=".*"]' not in line and '[class=".*"]' not in line, (
            "Do not turn utility float parity into global app floating")

# Immediate page flips need output AND application permission; a fullscreen
# window remains required and ordinary desktop apps are not opted in.
assert "output * allow_tearing yes" in CONFIG
# Sway already has the correct native shrink/grow semantics. Verify
# *every* Alt/Super arrow and hjkl alias matches Hyprland's resize vector.
resize_actions = {
    "Left": "resize shrink width 30 px",
    "Right": "resize grow width 30 px",
    "Up": "resize shrink height 30 px",
    "Down": "resize grow height 30 px",
    "h": "resize shrink width 30 px",
    "l": "resize grow width 30 px",
    "k": "resize shrink height 30 px",
    "j": "resize grow height 30 px",
}
for mod in ("Mod1", "Mod4"):
    for key, action in resize_actions.items():
        assert bindings[f"{mod}+Control+{key}"] == [action], (mod, key)
for key, action in {
    "y": resize_actions["Left"], "o": resize_actions["Right"],
    "u": resize_actions["Up"], "i": resize_actions["Down"],
}.items():
    assert bindings[f"Mod1+{key}"] == [action], key
assert "output * max_render_time off" in CONFIG
assert re.search(r'(?m)^for_window \[app_id=.*steam_app_.*\] allow_tearing yes$', CONFIG)
assert re.search(r'(?m)^for_window \[class=.*steam_app_.*\] allow_tearing yes$', CONFIG)
assert 'for_window [app_id=".*"] allow_tearing yes' not in CONFIG
assert len(bindings) >= 70
assert "swayfx" not in CONFIG.lower()
# A native swaybar created during failed Quickshell startup was left visible
# even after the shell recovered; Mako also competed with Quickshell's own
# org.freedesktop.Notifications provider.
assert not re.search(r"(?m)^\s*bar\s*\{", CONFIG)
session = (TRIAL / "session.sh").read_text(encoding="utf-8")
assert "swaymsg bar mode dock" not in session
assert "mako >/dev/null" not in session
# Do not let Sway spawn its own solid-color swaybg over the user's
# per-monitor Awtwall/awww wallpaper on compositor reload.
assert re.search(r'(?m)^\\s*output\\s+[^#\\n]*\\s+(?:bg|background)\\s+', CONFIG) is None, (
    "Sway's output background must not compete with Awtwall")
assert 'awww-daemon' in session
assert 'awtwall_launcher="$trial/awtwall.sh"' in session
assert 'bash "$awtwall_launcher" --restore' in session
assert 'awtwall --restore' not in session
assert '[[ -f "$awtwall_launcher" && ! -L "$awtwall_launcher" &&' in session
assert "swaybg_command -" in CONFIG


for path, fragments in (
    (TRIAL / "sway.desktop", ("Sway (Awtarchy)",
      "Exec=/usr/local/bin/awtarchy-sway-session")),
    (TRIAL / "session-launch.sh", ("/usr/bin/sway", "sway_args[@]", "XDG_CURRENT_DESKTOP=sway")),
    (TRIAL / "ipc.sh", ("awtarchy-sway", '[[ "$response" == "ok" ]]')),
    (TRIAL / "SwayBridge.qml", ("import Quickshell.I3", "I3.dispatch(")),
    (TRIAL / "session.sh", ("SWAYSOCK", "quickshell.sh")),
):
    data = path.read_text(encoding="utf-8")
    for fragment in fragments:
        assert fragment in data, (str(path), fragment)
# Fuzzel was retired in favor of Quickshell. Neither compositor
# install action may pull it back in, regardless of legacy ownership lists.
for marker in (
    'if [[ "$operation" == install-sway ]]; then\n  for pkg in ',
    '  for pkg in hyprland hyprland-qt-support ',
):
    assert MANAGER.count(marker) == 1, marker
    block = MANAGER.split(marker, 1)[1].split('; do', 1)[0]
    packages = block.replace("\\\n", " ").split()
    assert "quickshell" in packages and "foot" in packages, packages
    if "install-sway" in marker:
        for pkg in ("qt5ct", "qt6ct", "kvantum", "kvantum-qt5",
                    "kvantum-theme-materia", "qt5-wayland", "qt6-wayland",
                    "papirus-icon-theme", "materia-gtk-theme", "pcmanfm-qt"):
            assert pkg in packages, (pkg, packages)
    assert "fuzzel" not in packages, packages

for phrase in ("pacman -R --print", "pacman -R --noconfirm",
               "managed-packages", "update-sway", "install-hyprland",
               "remove-hyprland"):
    assert phrase in MANAGER, phrase
for prohibited in ("aur-scan install sway", "sway.portal"):
    assert prohibited not in MANAGER, prohibited
# A user-facing warning may name destructive options; only actual commands
# matter for preventing cascade or dependency-bypassing removal.
assert re.search(r"(?m)^\\s*(?:sudo\\s+)?pacman\\s+-R(?:ns|dd)(?:\\s|$)", MANAGER) is None

setup = (TRIAL / "setup.sh").read_text(encoding="utf-8")
match = re.search(r"^sources=\(([^)]*)\)$", setup, flags=re.MULTILINE)
assert match is not None
names = shlex.split(match.group(1))
assert len(names) == len(set(names))
assert {"config", "sway-portals.conf", "awtwall.sh", "session.sh",
        "toggle-utility.py", "theme-colors.sh", "cursor-theme.py"} <= set(names)
shared_sources = {"cursor_common.py", "portal_session.py", "desktop-tools.py"}
assert shared_sources <= set(names)
# Both setup loops must use the compositor-neutral source for these helpers.
routing = 'case "$name" in cursor_common.py|portal_session.py|desktop-tools.py) source_file="$repo/compositors/$name" ;; esac'
assert setup.count(routing) == 2
for name in names:
    assert re.fullmatch(r"[a-zA-Z0-9._-]+", name), name
    source = (TRIAL.parent if name in shared_sources else TRIAL) / name
    assert source.is_file() and not source.is_symlink(), name
sync = (TRIAL / "sync.py").read_text(encoding="utf-8")
assert ".config/sway/awtarchy/config/config" in sync

with tempfile.TemporaryDirectory(prefix="awtarchy-sway-ci-") as directory:
    temporary = Path(directory)
    shell = temporary / "awtarchy-sway"
    command(sys.executable, str(TRIAL / "render-quickshell.py"),
            "--source", str(ROOT / "config/quickshell/awtarchy"),
            "--dest", str(shell), "--bridge-dir", str(TRIAL))
    rendered = (shell / "shell.qml").read_text(encoding="utf-8")
    assert "ShellId awtarchy-sway" in rendered
    vpn_view = (shell / "NetworkMenu.qml").read_text()
    assert "readonly property bool vpnLayerCaptureSupported: false" in vpn_view
    assert "visible: root.vpnOpen && root.vpnLayerCaptureSupported" in vpn_view
    assert "if (!vpnLayerCaptureSupported) {" in vpn_view
    capture_eye = (shell / "CaptureEyeButton.qml").read_text()
    assert "ToolTip.visible: captureMouse.containsMouse" in capture_eye
    assert "Capture exclusion is unavailable for Quickshell flyouts" in capture_eye
    assert "onClicked: {}" in capture_eye
    assert "onClicked: root.clicked()" not in capture_eye
    assert "opacity: 0.4" in capture_eye

    # Capture exclusion is unsupported on layer-shell windows. A saved false
    # preference must not make the otherwise unchanged launcher/flyout dirty.
    for flyout_name, role in (
        ("Launcher.qml", "launcher"),
        ("ClipboardMenu.qml", "clipboard"),
        ("Notifications.qml", "notifications"),
        ("NetworkMenu.qml", "network"),
        ("QuickSettings.qml", "quick_settings"),
        ("BluetoothMenu.qml", "bluetooth"),
        ("BatteryMenu.qml", "battery"),
    ):
        flyout = (shell / flyout_name).read_text()
        assert "savedView.captureAllowed !== captureAllowed" not in flyout, flyout_name
        assert 'readonly property bool captureAllowed: true' in flyout, flyout_name
        # Geometry writes must not replay a capture value, even if it is
        # read from BarState immediately before the write.
        save = re.search(r"(?ms)^    function saveDisplaySettings\(\) \{.*?^    \}", flyout)
        assert save is not None and '"keep"' in save.group(), flyout_name
        assert 'BarState.captureAllowedFor(' not in save.group(), flyout_name

    for path in shell.glob("*.qml"):
        data = path.read_text(encoding="utf-8")
        assert "import Quickshell.Hyprland" not in data, path.name
        assert '"hyprctl"' not in data, path.name
        assert "hl.dispatch(" not in data, path.name
    manager = temporary / "quickshell.sh"
    command(sys.executable, str(TRIAL / "render-manager.py"),
            "--source", str(ROOT / "config/hypr/scripts/quickshell.sh"),
            "--dest", str(manager))
    command("bash", "-n", str(manager))
    body = manager.read_text(encoding="utf-8")
    assert "quickshell-sway.log" in body
    assert "QUICKSHELL_CONFIG_NAME:-awtarchy-sway" in body
    assert "hyprctl" not in body

print("PASS: Sway installer isolation, binds, IPC, managed sources and Quickshell renderers")
