#!/usr/bin/env python3
"""Offline Umbriel installation, Quickshell bridge, and preservation contracts."""
from __future__ import annotations
import importlib.util
import json
import re
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tomllib
import shutil
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
UMBRIEL = ROOT / "compositors/umbriel"
for script in (UMBRIEL / "session.sh", UMBRIEL / "awtwall.sh", UMBRIEL / "ipc.sh",
               UMBRIEL / "manage.sh", UMBRIEL / "position.sh",
               UMBRIEL / "runtime-rules.sh", UMBRIEL / "diagnose-session.sh",
               ROOT / "local/bin/awtarchy"):
    subprocess.run(["bash", "-n", str(script)], check=True)
# The protected VPN is a normal XDG toplevel, so the native compositor
# positions only that exact window, never the focused app or an unknown ID.
positioner = UMBRIEL / "vpn-position.py"
spec = importlib.util.spec_from_file_location("umbriel_vpn_positioner", positioner)
position_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(position_module)
assert position_module.POSITIONS["top"] == ("top_right", 8, 0)
assert position_module.POSITIONS["bottom"] == ("bottom_right", 8, 0)
assert position_module.POSITIONS["left"] == ("bottom_left", 0, 8)
assert position_module.POSITIONS["right"] == ("bottom_right", 0, 8)
assert position_module.POSITIONS["top-center"] == ("top", 0, 0)
valid_vpn = {"app_id": "awtarchy-umbriel-quickshell",
             "title": "Awtarchy WireGuard VPN", "id": "vpn-13",
             "output": "DP-1", "floating": True, "visible": True}
assert position_module.find_vpn_window([valid_vpn], "DP-1") == "vpn-13"
assert position_module.find_vpn_window([valid_vpn], "HDMI-A-1") is None
assert position_module.anchors_for("launcher", "top", -1, 1920) == ("top_left", 0, 0)
assert position_module.anchors_for("quick-settings", "bottom", -1, 1920) == ("bottom", 0, 0)
assert position_module.anchors_for("network", "top", -1, 1920) == ("top_right", 8, 0)
assert position_module.anchors_for("ai", "bottom", -1, 1920) == ("bottom_right", 8, 0)
assert position_module.anchors_for("notifications", "top", 1850, 1920) == ("top_right", 70, 0)
# Live layout changes use the exact Pending title; opening common surfaces
# uses the native first-frame rule without executing a placement command.
with patch.object(position_module, "require_session"), patch.object(
        position_module, "place_title") as placed:
    position_module.place_flyout("DP-1", "bottom", "quick-settings", -1, 1920)
    placed.assert_called_once_with(
        "DP-1",
        ("Awtarchy Flyout quick-settings bottom Pending",
         "Awtarchy Flyout quick-settings bottom Protected",
         "Awtarchy Flyout quick-settings bottom Public"), "bottom", 0, 0)
with patch.object(position_module, "require_session"), patch.object(
        position_module, "place_title") as placed:
    position_module.place_flyout("DP-1", "top", "notifications", 1850, 1920)
    placed.assert_called_once_with(
        "DP-1",
        ("Awtarchy Flyout notifications top Pending",
         "Awtarchy Flyout notifications top Protected",
         "Awtarchy Flyout notifications top Public"), "top_right", 70, 0)
# A mapped flyout is no longer named Pending. Dynamic re-anchoring must
# resolve its exact Protected/Public title on the correct output immediately,
# and must never move another client or any ambiguous competing state.
for state in ("Protected", "Public"):
    candidate = {**valid_vpn, "title": f"Awtarchy Flyout quick-settings top {state}"}
    inventory = subprocess.CompletedProcess(
        args=[], returncode=0, stdout=json.dumps([candidate]))
    moved = subprocess.CompletedProcess(args=[], returncode=0, stdout="")
    titles = tuple(f"Awtarchy Flyout quick-settings top {s}"
                   for s in ("Pending", "Protected", "Public"))
    with patch.object(position_module.subprocess, "run",
                      side_effect=[inventory, moved]) as invoked:
        with patch.object(position_module.time, "sleep") as slept:
            position_module.place_title("DP-1", titles, "top", 0, 0)
            slept.assert_not_called()
        assert invoked.call_count == 2
        assert invoked.call_args_list[1].args[0] == [
            "umbriel", "msg", "window-move-to", "top", "0", "0",
            "--window", "vpn-13"
        ]
    with patch.object(position_module.subprocess, "run",
                      return_value=inventory) as invoked:
        with patch.object(position_module.time, "sleep"):
            try:
                position_module.place_title("HDMI-A-1", titles, "top", 0, 0)
            except ValueError:
                pass
            else:
                raise AssertionError("Off-output window must not be moved")
        assert all(call.args[0][:2] != ["umbriel", "msg"]
                   for call in invoked.call_args_list)
ambiguous = subprocess.CompletedProcess(
    args=[], returncode=0, stdout=json.dumps([
        {**valid_vpn, "title": "Awtarchy Flyout quick-settings top Pending"},
        {**valid_vpn, "title": "Awtarchy Flyout quick-settings top Protected"}
    ]))
with patch.object(position_module.subprocess, "run",
                  return_value=ambiguous) as invoked:
    try:
        position_module.place_title(
            "DP-1", tuple(f"Awtarchy Flyout quick-settings top {s}"
                          for s in ("Pending", "Protected", "Public")),
            "top", 0, 0)
    except ValueError:
        pass
    else:
        raise AssertionError("Competing capture states must never be moved")
    assert invoked.call_count == 1
valid_pending = {**valid_vpn, "title": "Awtarchy Flyout vpn Pending"}
assert position_module.find_window([valid_pending], "DP-1",
                                   "Awtarchy Flyout vpn Pending") == "vpn-13"
assert position_module.find_window([valid_vpn], "DP-1",
                                   "Awtarchy Flyout vpn Pending") is None
assert position_module.find_vpn_window([
    {**valid_vpn, "title": "Another application"}], "DP-1") is None
assert position_module.find_vpn_window([
    {**valid_vpn, "floating": False}], "DP-1") is None
assert position_module.find_vpn_window([
    {**valid_vpn, "visible": False}], "DP-1") is None
try:
    position_module.find_vpn_window([valid_vpn, valid_vpn], "DP-1")
except ValueError:
    pass
else:
    raise AssertionError("Ambiguous protected VPN windows must not be moved")
sync_inventory = (UMBRIEL / "sync.py").read_text()
assert '"sensitive-capture.sh", "vpn-position.py"' in sync_inventory

# The Umbriel VPN flyout must fail closed until layer-shell capture
# exclusion is verified. A failed lock must never open a private VPN panel.
vpn_gate = UMBRIEL / "sensitive-capture.sh"
subprocess.run(["bash", "-n", str(vpn_gate)], check=True)
with tempfile.TemporaryDirectory(prefix="umbriel-vpn-privacy-") as temp:
    env = dict(os.environ, HOME=temp, XDG_CONFIG_HOME=str(Path(temp) / ".config"),
               XDG_CURRENT_DESKTOP="Umbriel", WAYLAND_DISPLAY="wayland-test")
    def vpn_command(command, environment=env):
        return subprocess.run(["bash", str(vpn_gate), "network", command],
                              env=environment, text=True, capture_output=True,
                              timeout=8)
    denied = vpn_command("lock")
    assert denied.returncode != 0
    assert "Umbriel VPN:" in denied.stderr
    assert vpn_command("unlock").returncode == 0
    assert vpn_command("not-an-action").returncode != 0
    assert vpn_command("lock", dict(env, XDG_CURRENT_DESKTOP="sway")).returncode != 0
    missing_session = dict(env)
    missing_session.pop("XDG_CURRENT_DESKTOP")
    assert vpn_command("lock", missing_session).returncode != 0
    missing = subprocess.run(["bash", str(Path(temp) / "not-installed.sh"), "network", "lock"],
                             env=env, capture_output=True, text=True, timeout=8)
    assert missing.returncode != 0, "Missing helper must reach process exit handler"
    assert not (Path(temp) / ".config").exists(), "VPN privacy gate wrote state"

# A native-protected VPN toplevel may open only after effective rule reload.
# Simulate IPC and installed files under a private home; no real VPN data.
with tempfile.TemporaryDirectory(prefix="umbriel-vpn-xdg-gate-") as temp:
    home = Path(temp)
    cfg = home / ".config"
    native = cfg / "umbriel/awtarchy/config/config.toml"
    entry = cfg / "umbriel/config.toml"
    shell_file = cfg / "quickshell/awtarchy-umbriel/shell.qml"
    network_file = cfg / "quickshell/awtarchy-umbriel/NetworkMenu.qml"
    for path in (entry, native, shell_file, network_file):
        path.parent.mkdir(parents=True, exist_ok=True)
    original_config = (UMBRIEL / "config.toml").read_text()
    native.write_text(original_config)
    entry.write_text((UMBRIEL / "native-config.toml").read_text())
    for name in ("theme.toml", "display.toml", "capture-rules.toml", "floating-rules.toml",
                 "game-cursor-rules.toml"):
        (native.parent / name).write_text("# fixture\n")
    shell_file.write_text("//@ pragma AppId awtarchy-umbriel-quickshell\n")
    network_file.write_text(
        'readonly property bool vpnLayerCaptureSupported: false\n'
        'visible: root.vpnOpen && root.vpnLayerCaptureSupported\n'
        'FloatingWindow {\n        id: protectedVpnWindow\n'
        'visible: root.vpnOpen && !root.vpnPrivacyOpening\n'
    )
    fakebin = home / "fakebin"
    fakebin.mkdir()
    umbrella = fakebin / "umbriel"
    # Real Umbriel CLI returns no text on a successful 'msg' action; its
    # raw socket reply is JSON, but the CLI unwraps that before printing.
    umbrella.write_text(
        '#!/usr/bin/env bash\n'
        'if [[ "$1" == config && "$2" == validate ]]; then\n'
        '  if [[ "__DOLLAR__{FAKE_UMBRIEL_VALIDATE_FAIL:-0}" == 1 ]]; then\n'
        '    printf "invalid native config\\n" >&2\n'
        '    false\n'
        '  else\n'
        '    printf \'{"valid":true,"diagnostics":[]}\\n\'\n'
        '  fi\n'
        'elif [[ "$1" == config && "$2" == get && "$3" == window_rule && "$4" == --json ]]; then\n'
        '  if [[ "${FAKE_UMBRIEL_EFFECTIVE_FAIL:-0}" == 1 ]]; then\n'
        '    printf "error: no live rule inspection\\n" >&2\n'
        '    false\n'
        '  elif [[ "${FAKE_UMBRIEL_EFFECTIVE_ABSENT:-0}" == 1 ]]; then\n'
        '    printf \'{"value":[],"override":true}\\n\'\n'
        '  elif [[ "${FAKE_UMBRIEL_EFFECTIVE_OVERRIDE:-0}" == 1 ]]; then\n'
        '    printf \'{"value":[{"match":{"app_id":"^awtarchy-umbriel-quickshell$"},"block_capture":true},{"block_capture":false}],"override":true}\\n\'\n'
        '  else\n'
        '    printf \'{"value":[{"match":{"app_id":"^awtarchy-umbriel-quickshell$"},"block_capture":true},{"match":{"app_id":"^awtarchy-umbriel-quickshell$","title":"^Awtarchy Theme Manager$"},"block_capture":false}],"override":false}\\n\'\n'
        '  fi\n'
        'elif [[ "$1" == msg && "$2" == config-reload ]]; then\n'
        '  if [[ "__DOLLAR__{FAKE_UMBRIEL_FAIL:-0}" == 1 ]]; then\n'
        '    printf "error: reload refused\\n" >&2\n'
        '    false\n'
        '  else\n'
        '    : # success: no stdout, status zero\n'
        '  fi\n'
        'else\n'
        '  printf "unsupported Umbriel command\\n" >&2\n'
        '  false\n'
        'fi\n'
    )
    umbrella.write_text(umbrella.read_text().replace("__DOLLAR__", "$"))
    umbrella.chmod(0o755)
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(cfg),
               PATH=str(fakebin) + os.pathsep + os.environ["PATH"],
               XDG_CURRENT_DESKTOP="Umbriel", WAYLAND_DISPLAY="wayland-test")
    def gate(environment=env):
        return subprocess.run(["bash", str(vpn_gate), "network", "lock"],
                              env=environment, capture_output=True, text=True,
                              timeout=10)
    approved = gate()
    assert approved.returncode == 0, approved.stderr
    assert gate(dict(env, FAKE_UMBRIEL_FAIL="1")).returncode != 0
    assert gate(dict(env, FAKE_UMBRIEL_VALIDATE_FAIL="1")).returncode != 0
    assert gate(dict(env, FAKE_UMBRIEL_EFFECTIVE_FAIL="1")).returncode != 0
    assert gate(dict(env, FAKE_UMBRIEL_EFFECTIVE_ABSENT="1")).returncode != 0
    assert gate(dict(env, FAKE_UMBRIEL_EFFECTIVE_OVERRIDE="1")).returncode != 0
    assert 'json.load(sys.stdin)' in vpn_gate.read_text(), "Explicit live config-get JSON must be inspected"
    override = native.parent / "capture-rules.toml"
    override.write_text('[[window_rule]]\nmatch.app_id = "^awtarchy-umbriel-quickshell$"\nblock_capture = false\n')
    assert gate().returncode != 0, "Later include must not revoke protection"
    override.write_text("# fixture\n")
    entry.write_text("# Missing managed include\n")
    assert gate().returncode != 0, "A native session without the rules must fail"
    entry.write_text((UMBRIEL / "native-config.toml").read_text())
    shell_file.write_text("// no AppId pragma\n")
    assert gate().returncode != 0, "Missing QS app id must fail closed"
    shell_file.write_text("//@ pragma AppId awtarchy-umbriel-quickshell\n")
    native.write_text(original_config.replace(
        'shadow = false\nblock_capture = true\n',
        'shadow = false\nblock_capture = false\n', 1))
    assert gate().returncode != 0, "Unprotected XDG VPN must fail closed"
    native.write_text(original_config)
    native.write_text(original_config.replace('^Awtarchy Theme Manager$', '^Awtarchy.*$'))
    assert gate().returncode != 0, "A widened manager exemption must fail closed"
    native.write_text(original_config)
    network_file.write_text("readonly property bool vpnLayerCaptureSupported: true\n")
    assert gate().returncode != 0, "A layer-shell VPN must remain unmapped"

config = tomllib.loads((UMBRIEL / "config.toml").read_text())
# Native Umbriel spawn/keybind applications must inherit the Qt palette
# before autostart runs. Exporting these only in session.sh is insufficient.
umbriel_session = (UMBRIEL / "session.sh").read_text()
sway_session = (ROOT / "compositors/sway/session-launch.sh").read_text()
for key, value in (("QT_QPA_PLATFORMTHEME", "qt5ct:qt6ct"),
                   ("QT6CT_PLATFORM_PLUGIN", "qt6ct")):
    assert config["environment"][key] == value, key
    assert f"export {key}={value}" in umbriel_session, key
    assert f"export {key}={value}" in sway_session, key
    assert key in umbriel_session.split("session_env=(", 1)[1].split(")", 1)[0], key
# The checked-in Qt6 palette remains dark; never rewrite personalized qt6ct.
qt6 = (ROOT / "config/qt6ct/qt6ct.conf").read_text()
assert "style=kvantum-dark" in qt6
assert "color_scheme_path=/usr/share/qt6ct/colors/darker.conf" in qt6
# Optional-compositor-only installs must include the style plugin and palette.
umbriel_install = (UMBRIEL / "manage.sh").read_text()
qt_deps = umbriel_install.split("for app in ", 1)[1].split("; do", 1)[0].split()
for pkg in ("qt5ct", "qt6ct", "kvantum", "kvantum-qt5",
            "kvantum-theme-materia", "qt5-wayland", "qt6-wayland",
            "papirus-icon-theme", "materia-gtk-theme", "pcmanfm-qt", "lxqt-policykit"):
    assert pkg in qt_deps, (pkg, qt_deps)
assert "lxqt-policykit-agent >/dev/null 2>&1 &" in umbriel_session
assert umbriel_session.index("lxqt-policykit-agent >/dev/null") < umbriel_session.index('manager="$scripts/quickshell.sh"')
assert "systemctl --user restart awtarchy-polkit-agent.service" in umbriel_session
assert umbriel_session.index("systemctl --user restart awtarchy-polkit-agent.service") < umbriel_session.index("lxqt-policykit-agent >/dev/null")
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
assert 'update_pacman_install_with_404_recovery root /usr/bin/pacman lxqt-policykit' in runtime
assert 'record_managed_packages lxqt-policykit' in runtime
manager_source = (ROOT / "local/share/awtarchy/awtarchy-compositor-manager.sh").read_text()
assert "lxqt-policykit" not in manager_source.split("packages='swaybg", 1)[1].split("'", 1)[0]
# The Awtarchy WireGuard editor is a separate Foot XDG toplevel, not a
# Quickshell layer surface. Keep its actual app-id protected by Umbriel.
wireguard = (ROOT / "config/hypr/scripts/quickshell_wireguard.sh").read_text()
assert 'EDITOR_CLASS="awtarchy-vpn-editor"' in wireguard
assert 'foot --app-id "$EDITOR_CLASS"' in wireguard
vpn_editor = next((r for r in config["window_rule"]
                   if r.get("match", {}).get("app_id") ==
                       "^awtarchy-vpn-editor$"), None)
assert vpn_editor is not None and vpn_editor["block_capture"] is True
assert vpn_editor["default_floating"] is True

# Share picker/dialog floating must never change the ordinary OBS
# Studio workspace-10 tile. Awtarchy explicitly keeps the native portal
# window floating even if its app_id is not the OBS app_id.
protected_shell = next((r for r in config["window_rule"]
                        if r.get("match", {}).get("app_id") ==
                           "^awtarchy-umbriel-quickshell$"), None)
assert protected_shell is not None
assert protected_shell["block_capture"] is True
assert protected_shell["default_floating"] is True
assert protected_shell["title_bar"] == "off"
# The visible flyout title remains a narrow fallback if the native app ID
# differs. Never broaden the Public capture exception or include the VPN
# in this fallback. Normal native positioning rules remain authoritative.
fallback_pattern = (
    "^Awtarchy Flyout (launcher|clipboard|notifications|quick-settings|network|bluetooth|battery|ai) "
    "(center|top|bottom|left|right|top-center|bottom-center|left-center|right-center) "
    "(Pending|Protected|Public)$"
)
fallbacks = [rule for rule in config["window_rule"]
             if rule.get("match") == {"title": fallback_pattern}]
assert len(fallbacks) == 1
fallback = fallbacks[0]
assert fallback["default_floating"] is True
assert fallback["default_maximize"] is False
assert fallback["default_fullscreen"] is False
assert fallback["title_bar"] == "off"
assert fallback["block_capture"] is True
assert fallback["border_width"] == fallback["outer_border_width"] == 0
for role in ("launcher", "clipboard", "notifications", "quick-settings",
             "network", "bluetooth", "battery", "ai"):
    for placement in position_module.POSITIONS:
        for state in ("Pending", "Protected", "Public"):
            assert re.fullmatch(fallback_pattern, f"Awtarchy Flyout {role} {placement} {state}")
assert not re.fullmatch(fallback_pattern, "Awtarchy Flyout vpn center Protected")
assert not re.fullmatch(fallback_pattern, "Awtarchy Flyout launcher center Public extra")
assert config["window_rule"].index(fallback) < config["window_rule"].index(protected_shell)
public_rules = [r for r in config["window_rule"]
                if r.get("match", {}).get("app_id") ==
                    "^awtarchy-umbriel-quickshell$"
                and r.get("block_capture") is False]
assert len(public_rules) == 2
theme_manager = next(r for r in public_rules
                     if r["match"]["title"] == "^Awtarchy Theme Manager$")
assert theme_manager["match"] == {"app_id": "^awtarchy-umbriel-quickshell$",
                                 "title": "^Awtarchy Theme Manager$"}
assert config["window_rule"].index(theme_manager) > config["window_rule"].index(protected_shell)
assert theme_manager["default_floating"] is True
public_eye = next(r for r in public_rules if r is not theme_manager)
assert public_eye["match"]["title"] == (
    "^Awtarchy Flyout ((launcher|clipboard|notifications|quick-settings|network|bluetooth|battery|ai) "
    "(center|top|bottom|left|right|top-center|bottom-center|left-center|right-center)"
    "|vpn (center|top|bottom|left|right|top-center|bottom-center|"
    "left-center|right-center)) Public$")
vpn_initial_positions = {
    "center": ("center", 0, 0),
    "top": ("top_right", 8, 0),
    "bottom": ("bottom_right", 8, 0),
    "left": ("bottom_left", 0, 8),
    "right": ("bottom_right", 0, 8),
    "top-center": ("top", 0, 0),
    "bottom-center": ("bottom", 0, 0),
    "left-center": ("left", 0, 0),
    "right-center": ("right", 0, 0),
}
for placement, (anchor, x, y) in vpn_initial_positions.items():
    native = [r for r in config["window_rule"]
              if r.get("match", {}) == {
                  "app_id": "^awtarchy-umbriel-quickshell$",
                  "title": f"^Awtarchy Flyout vpn {placement} (Pending|Protected|Public)$"}]
    assert len(native) == 1, (placement, native)
    assert native[0].get("default_position") == {
        "anchor": anchor, "x": x, "y": y}, placement
# Notification open uses the same native first-map rule as the other
# bar surfaces. Repositioning a mapped panel preserves its exact title.
for placement, (anchor, x, y) in vpn_initial_positions.items():
    native = [r for r in config["window_rule"]
              if r.get("match", {}) == {
                  "app_id": "^awtarchy-umbriel-quickshell$",
                  "title": f"^Awtarchy Flyout notifications {placement} (Pending|Protected|Public)$"}]
    assert len(native) == 1, (placement, native)
    assert native[0].get("default_position") == {
        "anchor": anchor, "x": x, "y": y}, placement
# The common bar flyouts must have a first-frame native anchor for EVERY
# supported bar edge, not only a post-map process and 190 ms reveal wait.
for regex, sample_role in (
        ("launcher", "launcher"),
        ("clipboard|quick-settings", "quick-settings"),
        ("network|bluetooth|battery|ai", "network")):
    for placement in position_module.POSITIONS:
        anchor, x, y = position_module.anchors_for(sample_role, placement, -1, 1920)
        rule = [r for r in config["window_rule"]
                if r.get("match", {}) == {
                    "app_id": "^awtarchy-umbriel-quickshell$",
                    "title": (f"^Awtarchy Flyout ({regex}) {placement} "
                              "(Pending|Protected|Public)$")}]
        assert len(rule) == 1, (regex, placement, rule)
        assert rule[0]["default_position"] == {
            "anchor": anchor, "x": x, "y": y}, (regex, placement)
pending_rules = [r for r in config["window_rule"]
                 if r.get("match", {}).get("title", "").endswith(" Pending$")]
assert len(pending_rules) == 1 and pending_rules[0]["opacity"] == 0.0
assert pending_rules[0]["match"] == {
    "app_id": "^awtarchy-umbriel-quickshell$",
    "title": ("^Awtarchy Flyout ((launcher|clipboard|notifications|quick-settings|network|bluetooth|battery|ai) "
              "(center|top|bottom|left|right|top-center|bottom-center|left-center|right-center)"
              "|vpn (center|top|bottom|left|right|top-center|bottom-center|"
              "left-center|right-center)) Pending$"),
}
assert config["animation"]["windows_in"]["style"] == "fade"
assert config["animation"]["windows_out"]["style"] == "fade"
assert "scale" not in config["animation"]["windows_in"]
assert "scale" not in config["animation"]["windows_out"]
assert config["animation"]["windows_move"]["duration_ms"] == 165
assert config["general"]["focus_on_activate"] is False
window_rules = config["window_rule"]
obs_dialog = next((r for r in window_rules
                   if r.get("match", {}).get("app_id") ==
                       "^(obs|com[.]obsproject[.]Studio)$"
                   and r.get("match", {}).get("is_dialog") is True), None)
assert obs_dialog is not None and obs_dialog["default_floating"] is True
native_picker = next((r for r in window_rules
                      if r.get("match", {}).get("app_id") ==
                          "^dev[.]noctalia[.]UmbrielSharePicker$"), None)
assert native_picker is not None and native_picker["default_floating"] is True
assert all(r.get("default_floating") is not True
           for r in window_rules
           if r.get("default_workspace") == "10")

assert config["layout"]["mode"] == "dwindle"
# Native Umbriel mouse grabs use the sole configured Mod key, Super.
assert config["general"]["mod_key"] == "Alt"
assert '# mod_key = "Super" # Awtarchy alternate modes' in (UMBRIEL / "config.toml").read_text()
keybinds = config["keybinds"]
assert keybinds["Super+1"] == "workspace-switch 1 --create"
for chord in ("Super+F", "Alt+F", "submap[noalt],Super+F", "submap[vm],Super+Alt+F"):
    assert keybinds[chord] == "window-toggle-floating"
assert keybinds["Super+Alt+A"].endswith("toggle-utility.py default-apps")
assert keybinds["Alt+1"] == "workspace-switch 1 --create"
assert keybinds["Alt+Shift+B"].endswith("toggle-utility.py btop")
for chord, method in (("Super+Alt+B", "rotateBarFocused"),
                      ("Super+Ctrl+B", "flipBarFocused"),
                      ("Super+Alt+Ctrl+B", "toggleBarAutoHideFocused")):
    assert keybinds[chord] == "spawn qs -c awtarchy-umbriel ipc call control " + method
    assert keybinds["submap[noalt]," + chord] == keybinds[chord]
assert keybinds["Alt+V"].endswith("toggle-utility.py wiremix")
for key, direction in (("h", "left"), ("j", "down"),
                       ("k", "up"), ("l", "right")):
    for mod in ("Alt", "Super"):
        assert keybinds[f"{mod}+{key}"] == "window-focus-" + direction
        assert keybinds[f"{mod}+Shift+{key}"] == "window-move-" + direction
    assert keybinds[f"submap[noalt],Super+{key}"] == "window-focus-" + direction
    assert keybinds[f"submap[noalt],Super+Shift+{key}"] == "window-move-" + direction
for chord in ("Alt+Space", "Alt+Ctrl+Space", "Alt+Shift+Space",
              "Alt+Ctrl+Shift+Space", "Super+Space", "submap[noalt],Super+Space"):
    assert keybinds[chord].endswith("ipc.sh notifications hideFirstPopup")
for chord in ("Alt+Ctrl+Shift+BracketLeft", "Super+Ctrl+Shift+BracketLeft",
              "submap[noalt],Super+Ctrl+Shift+BracketLeft"):
    assert keybinds[chord] == "workspace-move-to-output-left"
for chord in ("Alt+Ctrl+Shift+BracketRight", "Super+Ctrl+Shift+BracketRight",
              "submap[noalt],Super+Ctrl+Shift+BracketRight"):
    assert keybinds[chord] == "workspace-move-to-output-right"
assert keybinds["Super+Ctrl+M"].endswith("toggle-utility.py displays")
assert keybinds["Super+Shift+W"].endswith("awtwall.sh --random-current")
assert keybinds["Super+Alt+W"].endswith("awtwall.sh --random-all-different")
assert keybinds["submap[noalt],Super+Ctrl+W"].endswith("awtwall.sh --random-all")
assert keybinds["Super+Alt+M"].endswith("mode-control.py toggle mouse")
# Explicit Hyprland bindings must remain callable from the corresponding
# compositor modes. Retired Fuzzel must never shadow Quickshell launch.
for mode in ("", "submap[noalt],"):
    assert mode + "Super+Shift+Space" not in keybinds
    assert keybinds[mode + "Super+Alt+E"].endswith(
        "ipc.sh control toggleLockscreenEditor")
    for chord, argument in (("Super+Alt+Equal", "up 5"),
                            ("Super+Alt+Minus", "down 5")):
        assert keybinds[mode + chord].endswith(
            "hypr-ddc-brightness.sh " + argument)
assert keybinds["Alt+Shift+R"] == "layout-toggle-split"
assert keybinds["Super+Shift+R"] == "layout-toggle-split"
assert keybinds["submap[noalt],Super+Shift+R"] == "layout-toggle-split"
assert keybinds["submap[vm],Super+Alt+Space"].endswith(
    "ipc.sh notifications hideFirstPopup")
noalt_aliases = {
    "Super+D": "ipc.sh launcher toggle",
    "Super+Shift+Return": "spawn python3 ~/.config/awtarchy/scripts/default_applications.py launch terminal",
    "Super+Shift+B": "toggle-utility.py btop",
    "Super+Shift+M": "toggle-utility.py maccel",
    "Super+Shift+C": "foot --app-id awtarchy-qalc --title Qalc qalc -s 'autocalc on'",
    "Super+V": "toggle-utility.py wiremix",
    "Super+Tab": "window-focus-next",
    "Super+Shift+Tab": "window-focus-previous",
    "Super+Q": "window-close",
    "Super+Space": "ipc.sh notifications hideFirstPopup",
}
for chord in ("Alt+Shift+C", "Super+Shift+C", "submap[noalt],Super+Shift+C", "submap[vm],Super+Alt+C"):
    assert keybinds[chord] == "spawn foot --app-id awtarchy-qalc --title Qalc qalc -s 'autocalc on'", chord
for chord, expected in noalt_aliases.items():
    assert keybinds["submap[noalt]," + chord].endswith(expected), chord
assert not any(chord.startswith("submap[noalt],Alt+") for chord in keybinds)
actions = [binding["action"] if isinstance(binding, dict) else binding
           for binding in keybinds.values()]
assert not any("fuzzel" in action for action in actions)
assert "fuzzel" not in (UMBRIEL / "manage.sh").read_text()
assert "control:toggleLockscreenEditor" in (UMBRIEL / "ipc.sh").read_text()
assert "toggleLockscreenEditor" in (
    ROOT / "config/quickshell/awtarchy/shell.qml").read_text()

routing = {w["match"].get("app_id"): w.get("default_workspace")
           for w in config["window_rule"]}
assert any("firefox" in (rule or "") and target == "2" for rule, target in routing.items())
assert any("obs" in (rule or "") and target == "10" for rule, target in routing.items())
assert any("steam_app" in (rule or "") and target == "1" for rule, target in routing.items())
assert any(w["match"].get("title") == "^btop$"
           and w["default_floating"] is True for w in config["window_rule"])
assert all(not chord.startswith("Mod+") and
           ",Mod+" not in chord for chord in keybinds)
assert config["input"]["mouse"]["accel_profile"] == "flat"
assert config["input"]["focus"] == {"follows_mouse": "sloppy", "hover_raises": False}
# Keyboard directions drive the real split boundary. Focus may be on either
# side; the helper picks a valid inner edge from current Umbriel IPC geometry.
resize_actions = {
    "Left": "left", "Right": "right", "Up": "up", "Down": "down",
    "h": "left", "l": "right", "k": "up", "j": "down",
}
for mod in ("Alt", "Super"):
    for key, direction in resize_actions.items():
        assert keybinds[f"{mod}+Ctrl+{key}"] == (
            "spawn python3 ~/.config/umbriel/awtarchy/scripts/resize.py " + direction)
    for direction in ("Left", "Right", "Up", "Down"):
        assert keybinds[mod + "+Ctrl+Shift+" + direction] == (
            "workspace-move-to-output-" + direction.lower())
for key, direction in resize_actions.items():
    assert keybinds[f"submap[noalt],Super+Ctrl+{key}"] == (
        "spawn python3 ~/.config/umbriel/awtarchy/scripts/resize.py " + direction)
for key, direction in {"Y": "left", "O": "right",
                       "U": "up", "I": "down"}.items():
    assert keybinds[f"Alt+{key}"] == (
        "spawn python3 ~/.config/umbriel/awtarchy/scripts/resize.py " + direction)
assert not any(action.startswith(("window-modify-width-", "window-modify-height-",
                                  "window-modify-primary-", "window-modify-secondary-"))
               for action in actions)
assert '"resize.py"' in (UMBRIEL / "sync.py").read_text()
# Plain Escape belongs to the focused application, even within a submap.
# Explicit mode chords remain usable in every mode.
assert "Escape" not in keybinds
for mode in ("noalt", "mouse", "vm"):
    assert f"submap[{mode}],Escape" not in keybinds
    for chord, target in (("N", "noalt"), ("M", "mouse"), ("V", "vm")):
        binding = keybinds[f"submap[{mode}],Super+Alt+{chord}"]
        assert binding.endswith(f"mode-control.py toggle {target}")
assert 'boolean:transient:true' in (UMBRIEL / "mode-control.py").read_text()
assert "submap: ON" in (UMBRIEL / "mode-control.py").read_text()
assert config["general"]["autostart"] == [
    "bash ~/.config/umbriel/awtarchy/scripts/session.sh"]
assert "tearing" not in (UMBRIEL / "config.toml").read_text().split(
    "[general]", 1)[1].split("[layout]", 1)[0]
assert "umbriel-git" in (UMBRIEL / "manage.sh").read_text()
assert 'awtarchy/scripts/awtwall.sh' in (UMBRIEL / "awtwall.sh").read_text()
assert 'result[home / ".config/awtarchy/scripts/awtwall.sh"]' in (UMBRIEL / "sync.py").read_text()
assert 'bash "$reconciler" --umbriel-stable' in (UMBRIEL / "manage.sh").read_text()
assert "yay -S --needed umbriel-git" not in (UMBRIEL / "manage.sh").read_text()
assert "/usr/share/wayland-sessions/umbriel.desktop" in (UMBRIEL / "manage.sh").read_text()
assert "Ly visibility is not yet verified" in (UMBRIEL / "manage.sh").read_text()
assert "/etc/ly/config.lua" in (UMBRIEL / "manage.sh").read_text()
assert "Ly Lua configuration detected; leaving it untouched" in (
    UMBRIEL / "manage.sh").read_text()
diagnostic = (UMBRIEL / "diagnose-session.sh").read_text()
assert "systemctl show ly.service --no-pager" in diagnostic
assert "pacman -Qo --" in diagnostic
assert "waylandsessions" in diagnostic
assert "timeout 8 umbriel outputs --json" in diagnostic
assert "timeout 8 umbriel color --json" in diagnostic
assert "One snapshot cannot establish repeated HDR transitions" in diagnostic
# Awtarchy must not guess HDR support or override a user's output mode.
assert "hdr = " not in (UMBRIEL / "config.toml").read_text()
display_source = (UMBRIEL / "display-settings.py").read_text()
assert 'FIELDS = ("enabled", "mode", "position", "scale", "transform", "vrr")' in display_source
assert "awtarchy-umbriel" in (UMBRIEL / "render-quickshell.py").read_text()
assert '"Install Umbriel"' in (ROOT / "local/bin/awtarchy").read_text()
launcher = (ROOT / "local/bin/awtarchy").read_text()
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
menu = launcher.split("compositor_menu() {", 1)[1].split(
    "\ncompositor_offer_once() {", 1)[0]
assert 'remove-umbriel' in (UMBRIEL / "manage.sh").read_text()
assert 'pacman -R --print --print-format' in (UMBRIEL / "manage.sh").read_text()
assert 'sudo pacman -R --noconfirm -- "$target"' in (UMBRIEL / "manage.sh").read_text()
assert 'Cannot remove the last supported compositor' in (UMBRIEL / "manage.sh").read_text()
assert 'Type %s to authorize' not in (UMBRIEL / "manage.sh").read_text()
assert 'Type %s to authorize installation' not in (UMBRIEL / "manage.sh").read_text()
assert 'AWTARCHY_COMPOSITOR_MENU_APPROVED' not in (UMBRIEL / "manage.sh").read_text()
assert '"Cancel"' in menu and 'single_select_menu "$title" 0 "$action" "Cancel"' in menu
assert '"Update Umbriel"' not in menu
assert '"Update Sway"' not in menu
assert '"Remove Umbriel"' in menu
assert '"Remove Hyprland" "Remove Sway"' in menu
assert '"Install Umbriel"' in menu
assert '"Repair Umbriel setup"' not in menu
assert 'action="Repair"' not in menu
# A package can be removed and then installed again to retry staging.
# Do not expose a duplicate Install/Repair action for installed packages.
assert menu.count('actions+=("install-umbriel")') == 1
assert menu.count('actions+=("remove-umbriel")') == 1
assert 'if [[ "$umbriel_state" == "Not installed" ]]; then' in menu
assert 'if [[ "$umbriel_state" == "Installed" &&' in menu
assert '( "$hyprland_state" == "Installed" || "$sway_state" == "Installed" )' in menu
assert 'title="Install Umbriel' in menu
assert 'title="Remove Umbriel' in menu
assert 'action="Install"' in menu
assert 'action="Remove"' in menu
assert 'python3 "$repo/compositors/umbriel/sync.py" apply' in (
    UMBRIEL / "manage.sh").read_text()
assert 'All configs, Awtarchy preferences, and portal packages remain intact.' in (
    UMBRIEL / "manage.sh").read_text()
assert '"Update configs (choose preserve or clean-slate)"' in launcher
review = runtime.split('if (( REVIEW_ONLY == 1 )); then', 1)[1].split(
    'log "Review-only mode complete.', 1)[0]
assert 'compositors/sway/sync.py" review' in review
assert 'compositors/sway/session-wrapper-update.sh" plan' in review
assert 'compositors/sway/legacy-session-cleanup.sh" plan' in review
assert 'compositors/umbriel/sync.py" preview' in review
accepted = runtime.split('if ! confirm_live_update_result; then', 1)[1]
assert 'compositors/sway/sync.py" apply' in accepted
assert 'compositors/sway/session-wrapper-update.sh" apply' in accepted
assert 'compositors/sway/legacy-session-cleanup.sh" apply' in accepted
assert 'compositors/umbriel/sync.py" apply' in accepted
assert 'umbriel-trial-baseline.json' in accepted
# Inactive staging follows primary acceptance; current managed profiles are previewed before acceptance.
assert runtime.index('preview_active_component_update "$repo_dir"') < runtime.index('if ! confirm_live_update_result; then')
assert '--live-preview "$mode"' in runtime
assert 'active_component_preview" != umbriel' in accepted
assert accepted.index('commit_baseline') < accepted.index('compositors/umbriel/sync.py" apply')
assert accepted.index('write_version_stamp "$source_label"') < accepted.index(
    'compositors/umbriel/sync.py" apply')
assert 'AWTARCHY_UMBRIEL_TRIAL_SOURCE' not in launcher
assert 'feature/umbriel-quickshell-trial' not in launcher
assert 'Unsupported experimental compositor operation.' not in launcher
assert 'awtarchy-compositor-stable.sh' in launcher
assert 'AWTARCHY_COMPOSITOR_MENU_APPROVED' not in launcher
core = (ROOT / "local/share/awtarchy/awtarchy-compositor-manager.sh").read_text()
assert "Type %s to authorize" not in core
assert "sudo pacman -R --noconfirm" in core
assert "Personal configs are preserved" in core
assert "installed umbriel-git" in core and "installed umbriel" in core
assert "Umbriel: installed (umbriel)" in core
assert "Umbriel: installed (umbriel-git)" in core
assert "not verified as Umbriel package-owned" in core

# The read-only report must survive a TTY without XDG_CURRENT_DESKTOP set.
# Mock the Umbriel executable so the session-specific branch is exercised.
with tempfile.TemporaryDirectory(prefix="umbriel-diagnostic-tty-") as temp:
    test_home = Path(temp)
    bin_dir = test_home / "bin"
    bin_dir.mkdir()
    umbrella = bin_dir / "umbriel"
    umbrella.write_text("#!/bin/sh\nprintf 'fake Umbriel IPC\\n'\n")
    umbrella.chmod(0o755)
    env = dict(os.environ, HOME=str(test_home),
               PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
    env.pop("XDG_CURRENT_DESKTOP", None)
    env.pop("WAYLAND_DISPLAY", None)
    report = subprocess.run(["bash", str(UMBRIEL / "diagnose-session.sh")],
                            env=env, capture_output=True, text=True, timeout=25)
    assert report.returncode == 0, report.stderr
    assert "No active Umbriel environment" in report.stdout
    assert "Missing managed baseline" in report.stdout
    env.update(XDG_CURRENT_DESKTOP="Umbriel", WAYLAND_DISPLAY="wayland-test")
    live = subprocess.run(["bash", str(UMBRIEL / "diagnose-session.sh")],
                          env=env, capture_output=True, text=True, timeout=25)
    assert live.returncode == 0, live.stderr
    assert "Umbriel live IPC" in live.stdout

# Status must distinguish the alternative Umbriel package without requiring
# the user's native Ly session or a compositor-specific release checkout.
with tempfile.TemporaryDirectory(prefix="umbriel-package-status-") as temp:
    root_status = Path(temp)
    fakebin = root_status / "bin"
    fakebin.mkdir()
    fake_id = fakebin / "id"
    fake_id.write_text("#!/bin/sh\nprintf '1000\\n'\n")
    fake_id.chmod(0o755)
    fake_pacman = fakebin / "pacman"
    fake_pacman.write_text(
        "#!/bin/sh\n"
        'if [ "$1" = "-Qq" ] && [ "$2" = "umbriel" ]; then exit 0; fi\n'
        "exit 1\n")
    fake_pacman.chmod(0o755)
    status_env = dict(os.environ, HOME=str(root_status),
                      PATH=str(fakebin) + os.pathsep + os.environ["PATH"])
    response = subprocess.run([
        "bash", str(ROOT / "local/share/awtarchy/awtarchy-compositor-manager.sh"),
        "status", "plan", "no"],
        env=status_env, capture_output=True, text=True, timeout=12)
    assert response.returncode == 0, response.stderr
    assert "Umbriel: installed (umbriel)" in response.stdout

with tempfile.TemporaryDirectory(prefix="umbriel-integration-test-") as temp:
    root = Path(temp)
    rendered = root / "quickshell"
    subprocess.run([
        sys.executable, str(UMBRIEL / "render-quickshell.py"),
        "--repo", str(ROOT), "--dest", str(rendered)],
        capture_output=False, check=True, timeout=90)
    assert (rendered / "shell.qml").is_file()
    assert (rendered / "UmbrielBridge.qml").is_file()
    assert "native portal" in (rendered / "ScreenSharePicker.qml").read_text()
    assert "/sway/awtarchy-trial/" not in (rendered / "ScreenSharePicker.qml").read_text()
    picker = (rendered / "ThemePicker.qml").read_text()
    assert 'FloatingWindow {\n        id: pickerWindow' in picker
    assert 'id: pickerSurface\n            Keys.onEscapePressed: root.close()' in picker
    assert 'id: appColorsMenu' in picker and 'parent: pickerSurface' in picker
    assert 'id: themeWallpaperMenu' in picker
    assert 'id: gridViewport' in picker
    network = (rendered / "NetworkMenu.qml").read_text()
    assert 'readonly property bool vpnLayerCaptureSupported: false' in network
    assert 'if (!vpnLayerCaptureSupported) {' not in network
    assert 'FloatingWindow {\n        id: protectedVpnWindow' in network
    assert 'active: protectedVpnWindow.visible' in network
    assert 'visible: root.vpnOpen && !root.vpnPrivacyOpening' in network
    assert 'implicitWidth: root.configuredPanelWidth' in network
    assert 'implicitHeight: root.configuredPanelHeight' in network
    assert 'screen: root.activeScreen' in network
    vpn_window = network.split('    FloatingWindow {\n        id: protectedVpnWindow', 1)[1].split('    IpcHandler {', 1)[0]
    assert 'title: "Awtarchy Flyout vpn " + root.placement + " "' in vpn_window
    assert 'onVisibleChanged:' in vpn_window
    assert 'vpnFadeDelay.restart();' in vpn_window
    assert 'vpnFadeDelay.stop();' in vpn_window
    assert 'property bool vpnPositionReady: false' in vpn_window
    assert 'id: vpnFadeDelay' in vpn_window
    assert 'interval: 0' in vpn_window
    assert 'opacity: protectedVpnWindow.vpnPositionReady ? 1 : 0' in vpn_window
    assert 'enabled: FlyoutManager.animationsEnabled' in vpn_window
    assert 'duration: 140' in vpn_window
    assert 'vpnPositionProcess' not in vpn_window
    assert 'window-move-to' not in vpn_window
    assert '/umbriel/awtarchy/scripts/vpn-position.py' not in vpn_window
    assert 'vpnOpen = true;' in network
    assert 'networkWindow.visible = false;' in network
    assert 'networkWindow.visible || protectedVpnWindow.visible' in network
    assert '//@ pragma AppId awtarchy-umbriel-quickshell' in (rendered / "shell.qml").read_text()
    assert 'visible: root.vpnOpen && root.vpnLayerCaptureSupported' in network
    assert 'sensitiveCaptureScript: configHome + "/umbriel/awtarchy/scripts/sensitive-capture.sh"' in network
    assert 'vpnPrivacyProcess.exec(["bash", root.sensitiveCaptureScript, "network", "lock"])' in network
    assert 'root.vpnPrivacyError = "Cannot verify screenshot or screen-share protection' in network
    assert 'visible: root.vpnPrivacyError.length > 0 && !root.settingsOpen' in network
    assert 'if (exitCode !== 0)' in network
    assert 'root.vpnOpen = false;' in network
    vpn_section = (rendered / "NetworkVpnSection.qml").read_text()
    assert 'helper: configHome + "/awtarchy/scripts/quickshell_wireguard.sh"' in vpn_section
    assert "/hypr/scripts/quickshell_wireguard.sh" not in vpn_section
    assert 'readonly property bool vpnLayerCaptureSupported: false' in network
    assert 'root.showVpnAfterPrivacyLock();' in network
    capture_eye = (rendered / "CaptureEyeButton.qml").read_text()
    assert 'opacity: root.locked ? 0.5 : 1' in capture_eye
    assert 'onClicked: root.clicked()' in capture_eye
    assert 'enabled: !root.locked' in capture_eye
    assert 'onClicked: {}' not in capture_eye
    flyout_roles = {
        "Launcher.qml": "launcher",
        "ClipboardMenu.qml": "clipboard",
        "Notifications.qml": "notifications",
        "NetworkMenu.qml": "network",
        "QuickSettings.qml": "quick-settings",
        "BluetoothMenu.qml": "bluetooth",
        "BatteryMenu.qml": "battery",
        "AiMenu.qml": "ai",
    }
    for surface, role in flyout_roles.items():
        qml = (rendered / surface).read_text()
        # Quickshell rejects duplicate declarations even when the source QML
        # passes text-based checks. Verify root-level property names for every
        # generated surface, not only the capture state string.
        root_qml = qml.split("    FloatingWindow {", 1)[0]
        properties = re.findall(
            r"(?m)^    (?:readonly )?property\s+\S+\s+(\w+)\s*:",
            root_qml,
        )
        assert len(properties) == len(set(properties)), (
            surface, [name for name in properties if properties.count(name) > 1])
        assert 'readonly property bool captureAllowed: true' not in qml, surface
        assert 'savedView.captureAllowed !== captureAllowed' in qml, surface
        assert 'CaptureEyeButton {' in qml, surface
        assert 'FloatingWindow {' in qml, surface
        # No translated Bash "prepare" process may delay a bar click.
        assert 'prepareProcess.exec(preparation.args);' not in qml, surface
        expected_finish = ("finishPreparedCenterOpen" if surface == "Notifications.qml"
                           else "finishPreparedOpen")
        assert f'{expected_finish}(0, false);' in qml, surface
        assert f'title: "Awtarchy Flyout {role} "' in qml, surface
        assert (f'title: "Awtarchy Flyout {role} " + placement + " " + '
                in qml), surface
        assert 'Qt.callLater(() => {' in qml, surface
        assert 'if (!visible || captureMappedOnce) return;' in qml, surface
        assert 'captureMappedOnce = true;' in qml, surface
        assert 'if (visible) capturePlacementDelay.restart();' not in qml, surface
        assert 'if (!visible || !captureMappedOnce) return;' in qml, surface
        assert 'capturePositionReady ? (root.captureAllowed ? "Public" : "Protected")' in qml, surface
        assert 'root.toggleCaptureAllowed();' in qml or 'onClicked: root.toggleCaptureAllowed()' in qml, surface
        assert 'capturePlacementProcess.exec([' in qml, surface
        assert 'id: captureRevealDelay' in qml, surface
        assert 'interval: 10' in qml, surface
        assert 'interval: 190' in qml, surface
        assert 'captureRevealDelay.restart();' in qml, surface
        assert 'captureRevealDelay.stop();' in qml, surface
        assert 'capturePositionReady = true;' in qml, surface
        assert 'captureMappedOnce = true;' in qml, surface
        prefix = ('root.launcherPositioned' if surface == "Launcher.qml"
                  else 'root.panelPresented')
        assert (f'opacity: {prefix} && ' in qml
                and 'capturePositionReady ? 1 : 0' in qml), surface
        assert 'onResizeCommitted:' not in qml, surface
        # A moved/resized XDG window must not retain unsaved geometry on
        # reopen. Lock briefly to the requested saved/draft size, then allow
        # native mouse resizing once the compositor acknowledges the size.
        assert 'property bool captureRestoringGeometry: true' in qml, surface
        assert 'readonly property int captureTargetWidth: Math.round(implicitWidth)' in qml, surface
        assert 'readonly property int captureTargetHeight: Math.round(implicitHeight)' in qml, surface
        assert 'function settleCapturedGeometry()' in qml, surface
        assert 'minimumSize: captureRestoringGeometry' in qml, surface
        assert 'maximumSize: captureRestoringGeometry' in qml, surface
        assert 'onImplicitWidthChanged: {' in qml, surface
        assert 'onImplicitHeightChanged: {' in qml, surface
        assert 'captureRestoringGeometry = true;' in qml, surface
        assert 'Qt.callLater(() => ' in qml and '.settleCapturedGeometry());' in qml, surface
        assert 'if (!captureMappedOnce) captureRevealDelay.restart();' in qml, surface
        assert 'if (!captureMappedOnce) capturePositionReady = false;' in qml, surface
        # Repositioning failure after native first-map placement must keep the
        # existing window and its capture title/visibility intact. Pending
        # surfaces retain the existing fail-closed path.
        placement_failure = re.search(
            r'console\.warn\("Umbriel could not position ' + re.escape(role)
            + r' flyout"\);\n'
            + r'(?:\s*//[^\n]*\n)*'
            + r'\s*if \(!captureMappedOnce \|\| !capturePositionReady\)\n'
            + r'\s*\w+\.visible = false;',
            qml,
        )
        assert placement_failure, surface
        assert 'capturePositionReady = false;\n            capturePlacementDelay.restart()' not in qml, surface
        source_flyout = (ROOT / "config/quickshell/awtarchy" / surface).read_text()
        def qml_function(name):
            begin = source_flyout.index("    function " + name + "(")
            open_brace = source_flyout.index("{", begin)
            depth = 0
            for i in range(open_brace, len(source_flyout)):
                if source_flyout[i] == "{":
                    depth += 1
                elif source_flyout[i] == "}":
                    depth -= 1
                    if depth == 0:
                        return source_flyout[open_brace + 1:i]
            raise ValueError("Unbalanced source flyout function: " + name)
        reset = qml_function("resetDisplaySettings")
        save = qml_function("saveDisplaySettings")
        discard = qml_function("discardDraft")
        assert "savedView = (" not in reset, surface
        # Reset must use the existing fail-closed eye action for an immediate
        # capture-policy update instead of changing the QML flag without IPC.
        assert 'if (captureAllowed)\n            toggleCaptureAllowed();' in reset, surface
        assert 'captureAllowedOverride = 0;' not in reset, surface
        assert "reset-monitor" not in reset and "reset-flyout" not in reset, surface
        assert '"save-view"' in save if surface == "Launcher.qml" else '"save-flyout"' in save, surface
        assert 'savedView.captureAllowed !== captureAllowed' not in save, surface
        assert 'savedView.' in discard, surface
        assert 'defaults previewed; use Save to keep them' in reset, surface
        if surface == "Launcher.qml":
            assert 'launcherWindow.captureRestoringGeometry = true;' in qml
            assert ('launcherWindow.captureRestoringGeometry ? Math.round('
                    'launcherWindow.implicitWidth)') in qml
        else:
            assert 'captureRestoringGeometry ? configuredPanelWidth :' in qml, surface
            assert 'captureRestoringGeometry ? configuredPanelHeight :' in qml, surface
            assert '.captureRestoringGeometry = true;' in qml, surface
        if surface == "QuickSettings.qml":
            assert ('if (settingsOpen && settingsDirty && !resetSizeDraftPending)\n'
                    '            discardDraft();') in source_flyout
            assert 'BarState.quickSettingsDefaultSizeFor(activeMonitorName)' in reset
            assert 'resetSizeDraftPending = true;' in reset
            assert 'applyWindowSize(defaults.width, defaults.height);' in reset
            assert 'readonly property bool settingsDirty: resetSizeDraftPending' in qml
            assert ('const width = resetSizeDraftPending ? configuredPanelWidth'
                    ' : livePanelWidth;') in save
            assert ('const height = resetSizeDraftPending ? configuredPanelHeight'
                    ' : livePanelHeight;') in save
            assert ('implicitHeight: root.settingsOpen ? root.settingsModePanelHeight'
                    ' : root.configuredPanelHeight') in qml
            assert 'readonly property bool captureCompactMode: root.settingsOpen' in qml
            assert 'onCaptureCompactModeChanged: {' in qml
            assert 'if (root.settingsOpen) return;' in qml
            assert 'resizeForSettingsMode()' in qml
        assert qml.count('        minimumSize:') == 1, surface
        assert qml.count('        maximumSize:') == 1, surface
    assert network.count('readonly property string activeMonitorName:') == 1
    clipboard = (rendered / "ClipboardMenu.qml").read_text()
    assert clipboard.count('readonly property string activeMonitorName:') == 1
    notification = (rendered / "Notifications.qml").read_text()
    assert notification.count('readonly property int effectivePopupLimit:') == 1
    assert 'title: "Awtarchy Flyout vpn " + root.placement + " "' in network
    assert 'property bool vpnCaptureAllowed: false' in network
    assert 'onClicked: root.vpnCaptureAllowed = !root.vpnCaptureAllowed' in network
    assert 'root.vpnCaptureAllowed ? "Public" : "Protected"' in vpn_window
    assert "vpnCaptureAllowed = false;" in network
    panel_settings = (rendered / "FlyoutSettings.qml").read_text()
    assert 'readonly property bool effectiveCaptureAllowed: captureAllowed' in panel_settings
    assert 'captureToggleRequested();' in panel_settings
    for name in ("NetworkMenu.qml", "BluetoothMenu.qml"):
        qml = (rendered / name).read_text()
        assert 'onCaptureToggleRequested: root.toggleCaptureAllowed()' in qml
        assert 'captureAllowed: root.captureAllowed' in qml
    assert (rendered / "UmbrielFlyoutWindow.qml").is_file()
    live_flyout = (rendered / "UmbrielFlyoutWindow.qml").read_text()
    assert "popup.resizeCommitted(popup.resizePreviewWidth," in live_flyout
    assert "visible: swayResizeDrag.active" not in live_flyout
    assert "Commit only on release" not in live_flyout
    assert "popup.resizeInProgress = false;" in live_flyout
    for source in rendered.glob("*.qml"):
        text = source.read_text()
        assert "import Quickshell.I3" not in text, source
        assert "/umbriel/awtarchy-trial/" not in text, source
        assert 'hyprctl ' not in text and 'swaymsg ' not in text, source
    bar = (rendered / "Bar.qml").read_text()
    assert "UmbrielBridge" in bar
    assert "return workspace.active || workspace.toplevels.values.length > 0;" in bar
    assert "!workspace.local && (workspace.id < 1 || workspace.id > 10)" in bar
    assert 'modelData.local ? "•" : BarState.workspaceLabelFor(modelData.id)' in bar
    assert 'modelData.local ? "•" : BarState.workspaceVerticalLabelFor(modelData.id)' in bar
    assert 'tooltip: modelData.local ? "Local workspace "' in bar
    assert bar.count('modelData.active ? Theme.subtleActive : "transparent"') >= 2
    assert "awtarchy-umbriel-submap" in bar
    assert "id: umbrielBarPressHorizontal" in bar
    assert "id: umbrielBarPressVertical" in bar
    assert "if (pressed) bar.beginUmbrielDrag();" in bar
    assert "opacity: bar.swayDragActive ? 0.84 : 1" in bar
    assert "scale: bar.swayDragActive ? 0.992 : 1" in bar
    assert "if (swayDragActive) return;" in bar
    popup = (rendered / "UmbrielFlyoutWindow.qml").read_text()
    assert "((cornerRole || notificationRole) && (placement === \"top\"" in popup
    assert "((cornerRole || notificationRole) && (placement === \"left\"" in popup
    assert bar.count('["python3", bar.mouseSubmapScript, "toggle", "mouse"]') >= 2
    assert '["python3", bar.mouseSubmapScript, "reset"]' in bar
    quick = (rendered / "QuickSettings.qml").read_text()
    assert "root.placement = root.placementForScreen(root.activeScreen);" in quick
    assert 'root.actionMessage = "Action failed (" + exitCode + ")";' in quick
    assert 'root.settingsMessage = "Settings write failed (" + exitCode + ")";' in quick
    assert 'visible: root.quickSettingsSectionVisible("submap")' in quick
    bridge = (rendered / "UmbrielBridge.qml").read_text()
    assert "workspace-events.py" in bridge and "SplitParser" in bridge
    assert "/umbriel/awtarchy/scripts/workspace-events.py" in bridge
    assert "/umbriel/awtarchy/scripts/workspace-nav.py" in bridge
    assert '["python3", helper, "activate", key, monitor]' in bridge
    assert 'id.startsWith("local:")' in bridge
    assert "/umbriel/awtarchy/scripts/toggle-utility.py" in bridge
    assert "/umbriel/awtarchy-trial/" not in bridge
    assert "interval: 700" not in bridge
    guard = (rendered / "ScreenShareGuardCard.qml").read_text()
    assert "/umbriel/awtarchy/scripts/screenshare-guard.sh" in guard
    assert "Umbriel XDG flyouts have individual capture-protection eyes." in guard
    floating = (rendered / "FloatingWindowsState.qml").read_text()
    assert "/umbriel/awtarchy/scripts/floating-windows.sh" in floating
    assert "awtarchy-umbriel-floating-windows-state" in floating
    assert "awtarchy-umbriel" in (rendered / "shell.qml").read_text()
    bar_labels = (rendered / "Bar.qml").read_text()
    assert 'Mouse submap (drag without holding a modifier)' in bar_labels
    assert 'Current submap: ' in bar_labels
    home = root / "home"
    home.mkdir()
    hypr = home / ".config/hypr/hyprland.lua"
    sway = home / ".config/sway/awtarchy-trial/config"
    mango = home / ".local/state/awtarchy/config-version"
    for path, value in ((hypr, "original hyprland"),
                        (sway, "original sway"),
                        (mango, "MangoWM_Migration_Trial_Investigation")):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)

    spec = importlib.util.spec_from_file_location("umbriel_sync", UMBRIEL / "sync.py")
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    # We cannot test a real AUR build or GPU here. This is only file staging.
    if os.geteuid() == 0:
        patch_user = patch.object(sync.os, "geteuid", return_value=1000)
    else:
        from contextlib import nullcontext
        patch_user = nullcontext()
    with patch_user:
        sync.reconcile(ROOT, home, "preview")
        assert not (home / ".config/umbriel").exists()
        sync.reconcile(ROOT, home, "apply")
        assert (home / ".config/umbriel/config.toml").exists()
        desktop_tools = home / ".config/umbriel/awtarchy/scripts/desktop-tools.py"
        assert desktop_tools.read_bytes() == (ROOT / "compositors/desktop-tools.py").read_bytes()
        for index in range(1, 10):
            shader = f"vibrance-{index}.glsl"
            assert (home / ".config/umbriel/awtarchy/config" / shader).read_bytes() == (UMBRIEL / shader).read_bytes()
        cursor_spec = importlib.util.spec_from_file_location("cursor_lock_defaults", UMBRIEL / "game-cursor-lock.py")
        cursor = importlib.util.module_from_spec(cursor_spec)
        cursor_spec.loader.exec_module(cursor)
        cursor_rules = home / ".config/umbriel/awtarchy/config/game-cursor-rules.toml"
        assert cursor_rules.read_bytes() == cursor.OFF
        # Simulate the old stock default and its verified baseline.
        manifest = home / ".local/state/awtarchy/umbriel-managed-baseline.json"
        cursor_key = str(cursor_rules.relative_to(home))
        previous = json.loads(manifest.read_text())
        previous["hashes"][cursor_key] = sync.digest(cursor.ON)
        manifest.write_text(json.dumps(previous))
        cursor_rules.write_bytes(cursor.ON)
        sync.reconcile(ROOT, home, "preview")
        assert cursor_rules.read_bytes() == cursor.ON
        sync.reconcile(ROOT, home, "apply")
        assert cursor_rules.read_bytes() == cursor.OFF
        # Explicit opt-in is now different from stock and survives updating.
        cursor_rules.write_bytes(cursor.ON)
        sync.reconcile(ROOT, home, "apply")
        assert cursor_rules.read_bytes() == cursor.ON
        cursor_rules.write_bytes(cursor.OFF)
        sync.reconcile(ROOT, home, "apply")
        assert cursor_rules.read_bytes() == cursor.OFF
        # The managed native include carries theme environment into genuine
        # compositor-spawned Qt applications, not merely session.sh children.
        installed_config = home / ".config/umbriel/awtarchy/config/config.toml"
        installed_env = tomllib.loads(installed_config.read_text())["environment"]
        assert installed_env["QT_QPA_PLATFORMTHEME"] == "qt5ct:qt6ct"
        assert installed_env["QT6CT_PLATFORM_PLUGIN"] == "qt6ct"
        gate_target = home / ".config/umbriel/awtarchy/scripts/sensitive-capture.sh"
        assert gate_target.read_bytes() == vpn_gate.read_bytes()
        assert os.access(gate_target, os.X_OK), "Umbriel VPN privacy gate is not executable"
        vpn_shared = home / ".config/awtarchy/scripts/quickshell_wireguard.sh"
        assert vpn_shared.read_bytes() == (ROOT / "config/awtarchy/scripts/quickshell_wireguard.sh").read_bytes()
        assert os.access(vpn_shared, os.X_OK)
        # No dependency on a Hyprland-only installation for WireGuard.
        assert "hypr/scripts" not in (home / ".config/quickshell/awtarchy-umbriel/NetworkVpnSection.qml").read_text()
        restore_shared = home / ".config/awtarchy/scripts/quickshell_theme_restore.sh"
        assert restore_shared.read_bytes() == (ROOT / "config/awtarchy/scripts/quickshell_theme_restore.sh").read_bytes()
        foot_shared = home / ".config/awtarchy/scripts/foot_theme_live.py"
        assert foot_shared.read_bytes() == (ROOT / "config/awtarchy/scripts/foot_theme_live.py").read_bytes()
        terminal_shared = home / ".config/awtarchy/scripts/default_terminal.sh"
        assert terminal_shared.read_bytes() == (ROOT / "config/awtarchy/scripts/default_terminal.sh").read_bytes()
        assert os.access(terminal_shared, os.X_OK)
        sound_shared = home / ".config/awtarchy/scripts/screenshot_sound.sh"
        assert sound_shared.read_bytes() == (ROOT / "config/awtarchy/scripts/screenshot_sound.sh").read_bytes()
        shared = home / ".config/awtarchy/scripts/default_applications.py"
        assert shared.read_bytes() == (
            ROOT / "config/awtarchy/scripts/default_applications.py").read_bytes()
        assert "/awtarchy/scripts/default_applications.py" in (
            UMBRIEL / "config.toml").read_text()
        display = home / ".config/umbriel/awtarchy/config/display.toml"
        assert display.is_file()
        assert "keybinds" not in tomllib.loads(display.read_text())
        assert "awtarchy/config/display.toml" in (UMBRIEL / "native-config.toml").read_text()
        assert "awtarchy/migrated.toml" not in (UMBRIEL / "native-config.toml").read_text()
        assert not (display.parent / "migrated.toml").exists()
        # A saved display profile, including personal edits, never reimports
        # settings from another installed compositor on routine updates.
        display.write_text('[output."DP-1"]\nscale = 1.0\n')
        sync.reconcile(ROOT, home, "apply")
        assert display.read_text() == '[output."DP-1"]\nscale = 1.0\n'
        assert "keybinds" not in tomllib.loads(display.read_text())
        assert (home / ".config/umbriel/awtarchy/scripts/diagnose-session.sh").read_bytes() == (
            UMBRIEL / "diagnose-session.sh").read_bytes()
        awtwall_launcher = home / ".config/umbriel/awtarchy/scripts/awtwall.sh"
        assert awtwall_launcher.is_file()
        shared_awtwall = home / ".config/awtarchy/scripts/awtwall.sh"
        assert shared_awtwall.read_bytes() == (ROOT / "config/awtarchy/scripts/awtwall.sh").read_bytes()
        assert "awtarchy/scripts/awtwall.sh" in awtwall_launcher.read_text()
        assert "/usr/bin/awtwall" in shared_awtwall.read_text()
        assert 'bash "$awtwall_launcher" --restore' in (
            home / ".config/umbriel/awtarchy/scripts/session.sh").read_text()
        assert (home / ".config/quickshell/awtarchy-umbriel/shell.qml").exists()
        sound = home / ".config/umbriel/awtarchy"
        assert (sound / "scripts/screenshot_sound.sh").read_bytes() == (
            ROOT / "config/hypr/scripts/screenshot_sound.sh").read_bytes()
        assert (sound / "assets/awtarchy-login.mp3").read_bytes() == (
            ROOT / "config/hypr/sounds/awtarchy-login.mp3").read_bytes()
        login_script = (sound / "scripts/login-sound.sh").read_text()
        shared_login = home / ".config/awtarchy/scripts/login_sound.sh"
        assert shared_login.read_bytes() == (ROOT / "config/awtarchy/scripts/login_sound.sh").read_bytes()
        assert 'bash "$helper" umbriel' in login_script
        assert 'awtarchy-$mode-login-sound.lock' in shared_login.read_text()
        assert "is-enabled login" in shared_login.read_text()
        assert "pw-play" in shared_login.read_text()
        assert 'bash "$scripts/login-sound.sh"' in (sound / "scripts/session.sh").read_text()
        assert 'dirname -- "${BASH_SOURCE[0]}"' in (UMBRIEL / "capture.sh").read_text()
        assert '$HOME/.config/hypr/scripts/screenshot_sound.sh' not in (UMBRIEL / "capture.sh").read_text()
        subprocess.run(["bash", "-n", str(sound / "scripts/login-sound.sh")], check=True)
        scheduler = sound / "scripts/scheduler.sh"
        assert scheduler.read_bytes() == (UMBRIEL.parent / "sway/scheduler.sh").read_bytes()
        keyboard = sound / "scripts/keyboard-state.py"
        assert keyboard.read_bytes() == (UMBRIEL.parent / "sway/keyboard-state.py").read_bytes()
        keyboard_qml = (home / ".config/quickshell/awtarchy-umbriel/KeyboardLockState.qml").read_text()
        assert '/umbriel/awtarchy/scripts/keyboard-state.py", "--watch"]' in keyboard_qml
        for script in ("hypr_quicksettings_core.sh", "hypr_quicksettings.sh"):
            assert (sound / "scripts" / script).read_bytes() == (
                ROOT / "config/hypr/scripts" / script).read_bytes()
        subprocess.run(["bash", "-n", str(scheduler)], check=True)
        env = {**os.environ, "XDG_STATE_HOME": str(home / ".local/state"),
               "XDG_CONFIG_HOME": str(home / ".config")}
        status = subprocess.run(["bash", str(scheduler), "--status-json"],
                                env=env, capture_output=True, text=True, timeout=20)
        assert status.returncode == 0, status.stderr
        sched_data = json.loads(status.stdout)
        assert len(sched_data["schedulers"]) == 9
        assert isinstance(sched_data["available"], bool)
        assert sched_data["last_selected"] == ""
        rejected = subprocess.run(["bash", str(scheduler), "--action",
                                  "bar-position", "DP-1", "top"],
                                  env=env, capture_output=True, text=True, timeout=10)
        assert rejected.returncode != 0
        steam_helper = home / ".config/umbriel/awtarchy/scripts/steam-layout.sh"
        assert steam_helper.read_bytes() == (UMBRIEL / "steam-layout.sh").read_bytes()
        assert os.access(steam_helper, os.X_OK)
        helper = home / ".config/umbriel/awtarchy/scripts/application-state.sh"
        assert helper.is_file()
        assert "/awtarchy/scripts/quickshell_application_state.sh" in helper.read_text()
        assert "/umbriel/awtarchy/scripts/quickshell.sh" in helper.read_text()
        shared_state = home / ".config/awtarchy/scripts/quickshell_application_state.sh"
        source_state = ROOT / "config/awtarchy/scripts/quickshell_application_state.sh"
        assert shared_state.read_bytes() == source_state.read_bytes()
        assert "quickshell-state.json" in shared_state.read_text()
        shared_idle = home / ".config/awtarchy/scripts/idle_inhibitor_global.sh"
        assert shared_idle.read_bytes() == (
            ROOT / "config/awtarchy/scripts/idle_inhibitor_global.sh").read_bytes()
        assert os.access(shared_idle, os.X_OK)
        settings = home / ".config/umbriel/awtarchy/scripts/quicksettings.py"
        assert "mode-control.py" in settings.read_text()
        assert "toggle-utility.py" in settings.read_text()
        assert ".casefold() != \"umbriel\"" in settings.read_text()
        wrapper = home / ".config/umbriel/awtarchy/scripts/quicksettings.sh"
        assert '== umbriel' in wrapper.read_text()
        assert "${XDG_CURRENT_DESKTOP,,}" in wrapper.read_text()
        personal = home / ".config/quickshell/awtarchy-umbriel/Bar.qml"
        personal.write_text("personal Umbriel bar; do not overwrite")
        # Model interruption after files were staged but before the managed
        # baseline was saved. An explicit re-stage must adopt only exact
        # managed contents, restore missing files, and preserve the custom bar.
        initial_baseline = home / ".local/state/awtarchy/umbriel-managed-baseline.json"
        restored_manager = home / ".config/umbriel/awtarchy/scripts/quickshell.sh"
        expected_manager = restored_manager.read_bytes()
        manager_text = expected_manager.decode("utf-8")
        assert 'nohup env QS_APP_ID=awtarchy-umbriel-quickshell qs -c "$CONFIG_NAME"' in manager_text
        assert 'if [[ "$CONFIG_NAME" == awtarchy-umbriel ]]; then' in manager_text
        assert 'export QS_APP_ID=' not in manager_text
        subprocess.run(["bash", "-n", str(restored_manager)], check=True)
        initial_baseline.unlink()
        restored_manager.unlink()
        sync.reconcile(ROOT, home, "preview")
        assert not restored_manager.exists() and not initial_baseline.exists()
        sync.reconcile(ROOT, home, "apply")
        assert restored_manager.read_bytes() == expected_manager
        assert initial_baseline.is_file()
        adopted = json.loads(initial_baseline.read_text())["hashes"]
        assert ".config/umbriel/awtarchy/scripts/quickshell.sh" in adopted
        assert ".config/quickshell/awtarchy-umbriel/Bar.qml" not in adopted
        assert personal.read_text() == "personal Umbriel bar; do not overwrite"
        native = home / ".config/umbriel/config.toml"
        assert native.read_bytes() == (UMBRIEL / "native-config.toml").read_bytes()
        # Older managed profiles included a mixed display+keybinding fragment.
        # The old file remains untouched while only displays become active.
        old_data = ('[output."DP-3"]\nscale = 1.0\n'
                    '[keybinds]\n"Alt+H" = "window-close"\n')
        legacy = display.parent.parent / "migrated.toml"
        legacy.write_text(old_data)
        display.unlink()
        sync.reconcile(ROOT, home, "apply")
        assert legacy.read_text() == old_data
        assert tomllib.loads(display.read_text())["output"]["DP-3"]["scale"] == 1.0
        assert "keybinds" not in tomllib.loads(display.read_text())
        for path, value in ((hypr, "original hyprland"),
                            (sway, "original sway"),
                            (mango, "MangoWM_Migration_Trial_Investigation")):
            assert path.read_text() == value
        # Simulate an updated immutable release: preview must be read-only,
        # apply must back up the exact old managed file, and a customized
        # Quickshell component must remain untouched.
        session = home / ".config/umbriel/awtarchy/scripts/session.sh"
        original_session = session.read_bytes()
        desired_original = sync.desired_files

        def newer_release(repo, target_home, stage, *, native_validation=True):
            desired = desired_original(repo, target_home, stage, native_validation=native_validation)
            desired[session] = desired[session] + b"\n# managed update test\n"
            return desired

        with patch.object(sync, "desired_files", side_effect=newer_release):
            sync.reconcile(ROOT, home, "preview")
            assert session.read_bytes() == original_session
            sync.reconcile(ROOT, home, "apply")
        assert session.read_bytes() == original_session + b"\n# managed update test\n"
        backups = list(session.parent.glob("session.sh.backup-*"))
        assert len(backups) == 1 and backups[0].read_bytes() == original_session
        assert personal.read_text() == "personal Umbriel bar; do not overwrite"

        native.write_text("# personal Umbriel setup")
        try:
            sync.reconcile(ROOT, home, "preview")
        except ValueError:
            pass
        else:
            raise AssertionError("Would silently adopt a custom native Umbriel config")

    # Verify the JSON adapters against documented upstream command fields.
    fakebin = root / "bin"
    fakebin.mkdir()
    binary = fakebin / "umbriel"
    fixtures = {
        "outputs": [{"name": "DP-3", "enabled": True, "focused": True,
                     "position": {"x": 0, "y": 0}, "scale": 1.0,
                     "logical_size": {"width": 1920, "height": 1080},
                     "modes": [{"width": 1920, "height": 1080,
                                "refresh_mhz": 240000, "current": True}]}],
        "workspaces": [{"id": "ws1", "name": "1", "index": 1, "output": "DP-3",
                        "active": True, "focused": True, "urgent": False}],
        "windows": [{"id": "window1", "workspace": "ws1", "output": "DP-3",
                     "app_id": "foot", "title": "Terminal", "active": True,
                     "urgent": False, "fullscreen": False}]
    }
    binary.write_text("#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "data=json.loads(Path(os.environ['UMB_FIXTURES']).read_text())\n"
        "print(json.dumps(data[sys.argv[1]]))\n")
    binary.chmod(0o755)
    fixture = root / "fixtures.json"
    fixture.write_text(json.dumps(fixtures))
    env = dict(os.environ, PATH=str(fakebin) + os.pathsep + os.environ["PATH"],
               UMB_FIXTURES=str(fixture))
    for script, arg in (("workspace-state.py", None),
                        ("monitor-info.py", "monitors"),
                        ("monitor-info.py", "activeworkspace")):
        command = [sys.executable, str(UMBRIEL / script)]
        if arg: command.append(arg)
        result = subprocess.run(command, env=env, check=True,
                                capture_output=True, text=True, timeout=10)
        payload = json.loads(result.stdout)
        if script == "workspace-state.py":
            assert payload[0]["clients"][0]["app_id"] == "foot"
        elif arg == "monitors":
            assert payload[0]["refresh_rate"] == 240
        else:
            assert payload["id"] == 1

# A transient compositor IPC error must not prevent the shell from starting.
# Mock only the native session entrypoint: never touch real Wayland, systemd,
# D-Bus, an NVIDIA driver, or a user's desktop in the regression test.
with tempfile.TemporaryDirectory(prefix="umbriel-session-start-test-") as temp:
    root = Path(temp)
    home = root / "home"
    target = home / ".config/umbriel/awtarchy/scripts"
    target.mkdir(parents=True)
    fakebin = root / "bin"
    fakebin.mkdir()
    for binary in ("bash", "sleep", "timeout"):
        (fakebin / binary).symlink_to(shutil.which(binary))
    for name, body in (
        ("umbriel", "#!/bin/sh\n"
         "if [ \"${UMB_IPC_HANG:-0}\" = 1 ]; then sleep 10; fi\n"
         "exit 1\n"),
        ("dbus-update-activation-environment", "#!/bin/sh\nexit 0\n"),
        ("systemctl", "#!/bin/sh\n"
         "case \"$*\" in\n"
         "  *'show -p Type --value'*) printf 'notify\\n';;\n"
         "  *'restart awtarchy-polkit-agent.service'*) "
         "printf 'restart\\n' > \"$UMB_SERVICE_MARKER\"; "
         "exit \"${UMB_AUTH_EXIT:-1}\";;\n"
         "esac\nexit 0\n"),
        ("lxqt-policykit-agent", "#!/bin/sh\nprintf 'started\\n' > \"$UMB_AUTH_MARKER\"\n"),
        ("foot", "#!/bin/sh\nprintf 'recovery\\n' > \"$UMB_RECOVERY_MARKER\"\n"),
    ):
        binary = fakebin / name
        binary.write_text(body)
        binary.chmod(0o755)
    manager = target / "quickshell.sh"
    manager.write_text("#!/bin/sh\n"
        "printf 'attempted\\n' > \"$UMB_START_MARKER\"\n"
        "exit \"${UMB_START_EXIT:-0}\"\n")
    marker = root / "shell-started"
    recovery = root / "recovery-terminal"
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_CURRENT_DESKTOP="Umbriel", WAYLAND_DISPLAY="wayland-99",
               XDG_SESSION_ID="c-test", UMB_SERVICE_MARKER=str(root / "service-started"),
               PATH=str(fakebin), UMB_START_MARKER=str(marker),
               UMB_RECOVERY_MARKER=str(recovery), UMB_AUTH_MARKER=str(root / "auth-started"))
    first = subprocess.run(["bash", str(UMBRIEL / "session.sh")], env=env,
                           capture_output=True, text=True, timeout=12)
    assert first.returncode == 0, first.stderr
    assert marker.read_text().strip() == "attempted"
    assert not recovery.exists()
    assert "IPC unavailable at autostart" in first.stderr
    for _ in range(20):
        if (root / "auth-started").exists():
            break
        time.sleep(0.05)
    assert (root / "auth-started").read_text().strip() == "started"
    assert (root / "service-started").read_text().strip() == "restart"
    (root / "auth-started").unlink()
    marker.unlink()
    env["UMB_AUTH_EXIT"] = "0"
    primary = subprocess.run(["bash", str(UMBRIEL / "session.sh")], env=env,
                             capture_output=True, text=True, timeout=12)
    assert primary.returncode == 0, primary.stderr
    assert marker.exists()
    assert not (root / "auth-started").exists(), "fallback started despite ready service"
    assert "using LXQt fallback" not in primary.stderr
    env["UMB_AUTH_EXIT"] = "1"
    (fakebin / "lxqt-policykit-agent").unlink()
    marker.unlink()
    env["UMB_START_EXIT"] = "1"
    second = subprocess.run(["bash", str(UMBRIEL / "session.sh")], env=env,
                            capture_output=True, text=True, timeout=12)
    assert second.returncode == 0, second.stderr
    assert marker.read_text().strip() == "attempted"
    for _ in range(20):
        if recovery.exists():
            break
        time.sleep(0.05)
    assert recovery.read_text().strip() == "recovery"
    assert "Quickshell failed" in second.stderr
    assert "lxqt-policykit-agent missing" in second.stderr
    marker.unlink()
    env["UMB_START_EXIT"] = "0"
    env["UMB_IPC_HANG"] = "1"
    stuck = subprocess.run(["bash", str(UMBRIEL / "session.sh")], env=env,
                           capture_output=True, text=True, timeout=12)
    assert stuck.returncode == 0, stuck.stderr
    assert marker.read_text().strip() == "attempted"
    assert "IPC unavailable at autostart" in stuck.stderr

print("PASS: Umbriel renderer, IPC adapters, config preservation and bash syntax")
