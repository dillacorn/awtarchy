#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
from pathlib import Path
import socket
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
AGENT_PATH = ROOT / "config/hypr/scripts/awtarchy-polkit-agent/agent.py"
TUI_PATH = ROOT / "config/hypr/scripts/awtarchy-polkit-agent/tui.py"
LAUNCHER_PATH = ROOT / "config/hypr/scripts/awtarchy-polkit-agent/launcher.sh"
HYPR_PATH = ROOT / "config/hypr/hyprland.lua"

MODULE_NAME = "awtarchy_polkit_transient_tui"
spec = importlib.util.spec_from_file_location(MODULE_NAME, TUI_PATH)
if spec is None or spec.loader is None:
    raise SystemExit("could not load terminal TUI module")
tui = importlib.util.module_from_spec(spec)
sys.modules[MODULE_NAME] = tui
spec.loader.exec_module(tui)


def test_seqpacket_protocol_round_trip() -> None:
    assert hasattr(tui, "send_packet"), "TUI protocol must provide send_packet"
    assert hasattr(tui, "recv_packet"), "TUI protocol must provide recv_packet"

    left, right = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    try:
        tui.send_packet(left, {"type": "status", "message": "ok"})
        assert tui.recv_packet(right) == {"type": "status", "message": "ok"}
    finally:
        left.close()
        right.close()


def test_backend_is_headless_until_authentication() -> None:
    source = AGENT_PATH.read_text(encoding="utf-8")
    assert "from tui import TerminalUI" not in source
    assert "self.ui = TerminalUI(" not in source
    assert "socket.socketpair(" in source
    assert "socket.SOCK_SEQPACKET" in source
    assert "pass_fds=" in source
    assert "frontend_process" in source
    assert "frontend_socket" in source


def test_idle_terminal_is_not_parked_in_a_special_workspace() -> None:
    tui_source = TUI_PATH.read_text(encoding="utf-8")
    hypr_source = HYPR_PATH.read_text(encoding="utf-8")
    assert "HIDDEN_WORKSPACE" not in tui_source
    assert "special:awtarchy-polkit-agent" not in tui_source
    assert "special:awtarchy-polkit-agent" not in hypr_source


def test_launcher_starts_python_backend_not_foot() -> None:
    source = LAUNCHER_PATH.read_text(encoding="utf-8")
    assert 'AWTARCHY_POLKIT_FOOT_OPTIONS="$appearance_text"' in source
    assert '"$PYTHON" -I "$AGENT"' in source
    tail = source[source.rfind("exec /usr/bin/env -i") :]
    assert '"$FOOT"' not in tail


def test_native_window_placement() -> None:
    # Never access a live compositor: the native API is injected for each case.
    ui = tui.TerminalUI.__new__(tui.TerminalUI)
    tree = {"nodes": [{"id": 7, "app_id": "other"}],
            "floating_nodes": [{"id": 42, "app_id": tui.APP_ID}]}
    commands = []
    def sway(binary, *args):
        assert binary == tui.SWAYMSG
        if "get_tree" in args:
            return tree
        commands.append(args[-1])
        return [{"success": True}]
    ui._native_json = sway
    ui._present_native_window("sway")
    assert commands == [
        "[con_id=42] floating enable",
        "[con_id=42] resize set 900 px 520 px",
        "[con_id=42] move position center",
        "[con_id=42] focus",
    ]
    tree["nodes"].append({"id": 43, "app_id": tui.APP_ID})
    commands.clear()
    try:
        ui._present_native_window("sway")
    except RuntimeError as exc:
        assert "ambiguous" in str(exc)
    else:
        raise AssertionError("ambiguous Sway window accepted")
    assert not commands

    rows = [{"id": "unrelated", "app_id": "other", "floating": True},
            {"id": "auth-window", "app_id": tui.APP_ID, "floating": True}]
    ui._native_json = lambda binary, *args: rows
    with patch.object(tui.subprocess, "run") as native:
        ui._present_native_window("umbriel")
        assert [call.args[0] for call in native.call_args_list] == [
            [tui.UMBRIEL, "msg", "window-move-to", "center", "0", "0",
             "--window", "auth-window"],
            [tui.UMBRIEL, "msg", "window-focus", "auth-window"],
        ]
        native.reset_mock()
        rows[1]["floating"] = False
        try:
            ui._present_native_window("umbriel")
        except RuntimeError as exc:
            assert "not floating" in str(exc)
        else:
            raise AssertionError("unexpected Umbriel tiled authentication window")
        native.assert_not_called()
        rows[1]["floating"] = True
        rows.append({"id": "duplicate", "app_id": tui.APP_ID, "floating": True})
        try:
            ui._present_native_window("umbriel")
        except RuntimeError as exc:
            assert "ambiguous" in str(exc)
        else:
            raise AssertionError("ambiguous Umbriel window accepted")
        native.assert_not_called()


def test_registration_readiness_and_rules() -> None:
    service = (AGENT_PATH.parent / "awtarchy-polkit-agent.service").read_text()
    agent = AGENT_PATH.read_text()
    launcher = LAUNCHER_PATH.read_text()
    assert "Type=notify" in service and "NotifyAccess=main" in service
    assert agent.index("register_authentication_agent_sync(") < agent.index('notify.sendto(b"READY=1"')
    assert '"SWAYSOCK"' in agent and '"UMBRIEL_SOCKET"' in agent
    assert "verify_system_binary /usr/bin/swaymsg" in launcher
    assert "verify_system_binary /usr/bin/umbriel" in launcher
    for desktop in ("sway", "umbriel"):
        start = (ROOT / "compositors" / desktop / "session.sh").read_text()
        assert '== notify' in start
        assert start.index("systemctl --user restart awtarchy-polkit-agent.service") < start.index("lxqt-policykit-agent >/dev/null")
        assert "systemctl --user stop awtarchy-polkit-agent.service" in start
    sway = (ROOT / "compositors/sway/config").read_text()
    assert '[app_id="^awtarchy-polkit-agent$"] floating enable, resize set 900 px 520 px' in sway
    import tomllib
    umbriel = tomllib.loads((ROOT / "compositors/umbriel/config.toml").read_text())
    rule = next(r for r in umbriel["window_rule"] if r.get("match", {}).get("app_id") == "^awtarchy-polkit-agent$")
    assert rule["default_floating"] is True
    assert rule["default_floating_size_px"] == {"width": 900, "height": 520}
    assert rule["block_capture"] is True


if __name__ == "__main__":
    test_seqpacket_protocol_round_trip()
    test_backend_is_headless_until_authentication()
    test_idle_terminal_is_not_parked_in_a_special_workspace()
    test_launcher_starts_python_backend_not_foot()
    test_native_window_placement()
    test_registration_readiness_and_rules()
    print("transient PolicyKit frontend contract passed")
