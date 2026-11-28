#!/usr/bin/env python3
"""Exercise native Sway scale transactions and new-window-only event handling."""
from contextlib import redirect_stdout
from copy import deepcopy
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "compositors/sway"
spec = importlib.util.spec_from_file_location("native_settings", SOURCE / "native-settings.py")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)


def rejects(fn, exception=(ValueError, RuntimeError, OSError)):
    try:
        fn()
    except exception:
        return
    raise AssertionError("Expected failure: " + repr(fn))


def monitor(name, serial, scale=1.0):
    return {"name": name, "make": "Acme", "model": "Panel", "serial": serial,
            "active": True, "scale": scale, "current_mode": {"width": 1920, "height": 1080}}


def view(i, **fields):
    return dict(type="con", id=i, pid=1000 + i, app_id="terminal",
                nodes=[], floating_nodes=[], **fields)


with tempfile.TemporaryDirectory(prefix="sway-native-settings-") as tmp:
    base = Path(tmp)
    config = base / "config"
    profile = config / "sway/awtarchy/config"
    profile.mkdir(parents=True)
    native.CONFIG = config
    native.PROFILE = profile
    native.OUTPUTS = profile / "outputs"
    native.PREFERENCE = profile / "floating-mode"
    wrapper = config / "sway/config"
    wrapper.write_bytes((SOURCE / "native-config").read_bytes())
    main = profile / "config"
    main.write_bytes((SOURCE / "config").read_bytes().replace(
        b"include ../workspaces", b"include ../../workspaces"))
    workspaces = config / "sway/workspaces"
    workspaces.write_text("workspace 1 output DP-1\n")
    original = (b'# nwg-displays custom layout\noutput "DP-1" {\n'
                b'    mode 1920x1080@60Hz\n    pos 0 0\n    scale 1\n}\n'
                b'output "DP-3" pos 1920 0 scale 1\n')
    native.OUTPUTS.write_bytes(original)
    main_before, workspace_before = main.read_bytes(), workspaces.read_bytes()
    inventory = [monitor("DP-1", "AAA"), monitor("DP-3", "BBB")]
    tiled = view(1)
    new = view(2)
    automatic = view(3)
    fullscreen = view(4, fullscreen_mode=1)
    scratch = view(5)
    under_fullscreen = view(6)
    tree = {"type": "root", "nodes": [
        {"type": "workspace", "name": "1", "fullscreen_mode": 1, "nodes": [tiled, new, fullscreen,
         {"type": "con", "id": 20, "fullscreen_mode": 1, "nodes": [under_fullscreen]}],
         "floating_nodes": [automatic]},
        {"type": "workspace", "name": "__i3_scratch", "fullscreen_mode": 1,
         "nodes": [], "floating_nodes": [scratch]}
    ]}
    commands = []
    behavior = {"scale": "normal", "float": "normal", "validate": "normal"}
    validations = []

    def ipc(kind, *args):
        if kind == "get_outputs":
            return deepcopy(inventory)
        if kind == "get_version":
            return {"loaded_config_file_name": str(wrapper)}
        if kind == "get_tree":
            return deepcopy(tree)
        assert kind == "command" and len(args) == 1, (kind, args)
        command = args[0]
        commands.append(command)
        if command.startswith("output "):
            _, name, field, raw = command.split()
            assert field == "scale"
            item = next(m for m in inventory if m["name"] == name)
            mode = behavior["scale"]
            if mode == "reject":
                return [{"success": False}]
            if mode != "nochange":
                value = float(raw)
                item["scale"] = round(value * 120) / 120 if mode == "round" else value
            if mode == "concurrent":
                native.OUTPUTS.write_bytes(original + b"# another editor saved here\n")
                behavior["scale"] = "normal"
        else:
            assert command == "[con_id=2] floating enable", command
            if behavior["float"] == "reject":
                return [{"success": False}]
            if behavior["float"] != "nochange":
                tree["nodes"][0]["nodes"].remove(new)
                tree["nodes"][0]["floating_nodes"].append(new)
        return [{"success": True}]

    def validate(argv, **kwargs):
        assert argv[:3] == ["sway", "-C", "-c"]
        root = Path(argv[3])
        staged = root.parent / "awtarchy/config"
        assert root.read_bytes() == wrapper.read_bytes()
        assert (staged / "config").read_bytes() == main.read_bytes()
        assert (root.parent / "workspaces").read_bytes() == workspaces.read_bytes()
        validations.append((staged / "outputs").read_bytes())
        if behavior["validate"] == "reject":
            return SimpleNamespace(returncode=1, stderr="fixture validation failure")
        return SimpleNamespace(returncode=0, stderr="")

    env = {"XDG_CURRENT_DESKTOP": "sway", "WAYLAND_DISPLAY": "wayland-test",
           "SWAYSOCK": str(base / "sway.sock")}
    with patch.dict(os.environ, env), patch.object(native, "ipc", side_effect=ipc), \
            patch.object(native.subprocess, "run", side_effect=validate), \
            patch.object(native.time, "sleep"):
        native.active()
        # Real Sway GET_TREE gives even ordinary workspaces fullscreen_mode=1.
        assert native.find_window(tree, 2) == (False, False)
        assert native.find_window(tree, 4) == (False, True)
        assert native.find_window(tree, 5) == (True, True)
        assert native.find_window(tree, 6) == (False, True)
        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Hyprland"}):
            rejects(native.active)
        assert not native.floating_enabled()
        assert native.output_status(native.selected_output("DP-1"))["scale"] == 1
        assert native.set_scale("DP-1", "1.25")["scale"] == 1.25
        first = native.OUTPUTS.read_bytes()
        assert first.startswith(original)
        assert b'output "Acme Panel AAA" scale 1.25\n' in first
        assert commands == ["output DP-1 scale 1.25"]
        assert inventory[1]["scale"] == 1
        assert native.set_scale("DP-3", "1.5")["scale"] == 1.5
        second = native.OUTPUTS.read_bytes()
        assert second.startswith(first)
        assert b'output "Acme Panel BBB" scale 1.5\n' in second
        behavior["scale"] = "round"
        actual = native.set_scale("DP-1", "1.33")["scale"]
        assert actual == 160 / 120
        saved = native.OUTPUTS.read_bytes()
        assert saved.startswith(original)
        assert saved.count(b'output "Acme Panel AAA" scale ') == 1
        assert b'output "Acme Panel AAA" scale 1.33333333\n' in saved
        assert b'output "Acme Panel BBB" scale 1.5\n' in saved
        assert main.read_bytes() == main_before
        assert workspaces.read_bytes() == workspace_before
        assert validations
        commands.clear()
        for invalid in ("0", "4.1", "NaN", "1; output * disable", "1e0"):
            rejects(lambda: native.set_scale("DP-1", invalid))
        rejects(lambda: native.set_scale("DP-9", "1.25"))
        rejects(lambda: native.set_scale("DP-1; exec false", "1.25"))
        behavior["validate"] = "reject"
        rejects(lambda: native.set_scale("DP-1", "2"))
        assert not commands and native.OUTPUTS.read_bytes() == saved
        behavior["validate"] = "normal"
        for mode in ("reject", "nochange"):
            behavior["scale"] = mode
            rejects(lambda: native.set_scale("DP-1", "2"))
            assert native.OUTPUTS.read_bytes() == saved
            assert inventory[0]["scale"] == actual
        behavior["scale"] = "concurrent"
        rejects(lambda: native.set_scale("DP-1", "2"))
        assert commands[-2] == "output DP-1 scale 2"
        assert commands[-1].startswith("output DP-1 scale 1.333333")
        assert abs(inventory[0]["scale"] - actual) < 0.000001
        assert native.OUTPUTS.read_bytes() == original + b"# another editor saved here\n"
        native.OUTPUTS.write_bytes(saved)
        for body in (b'output DP-1 {\n', b'include /tmp/custom\n',
                     b'output DP-1 scale 1 \\\n', b'output DP-1 {\n output DP-2 {\n}\n}\n'):
            rejects(lambda: native.scale_candidate(body, "DP-1", 1.25))
        legacy = config / "sway/awtarchy-trial/config"
        legacy.parent.mkdir()
        legacy.write_bytes(b"# Awtarchy legacy session compatibility entrypoint. Original retained in backup.\ninclude ../awtarchy/config/config\n")
        def legacy_ipc(kind, *args):
            if kind == "get_version":
                return {"loaded_config_file_name": str(legacy)}
            return ipc(kind, *args)
        with patch.object(native, "ipc", side_effect=legacy_ipc):
            assert native.profile_files() == (main_before, workspace_before, None)
            legacy.write_bytes(b"include personal.conf\n")
            rejects(native.profile_files)
        before_wrapper = wrapper.read_bytes()
        wrapper.write_bytes(before_wrapper + b"\ninclude personal.conf\n")
        rejects(lambda: native.set_scale("DP-1", "2"))
        wrapper.write_bytes(before_wrapper)
        main.write_bytes(main_before + b"\ninclude custom.conf # local\n")
        rejects(lambda: native.set_scale("DP-1", "2"))
        main.write_bytes(main_before)
        main.write_bytes(main_before + b"\noutput DP-1 scale 2\n")
        rejects(lambda: native.set_scale("DP-1", "2"))
        main.write_bytes(main_before)
        inventory[1]["serial"] = "AAA"
        rejects(lambda: native.set_scale("DP-1", "2"))
        inventory[1]["serial"] = "BBB"
        native.OUTPUTS.unlink()
        native.OUTPUTS.symlink_to(workspaces)
        rejects(lambda: native.set_scale("DP-1", "2"))
        native.OUTPUTS.unlink()
        native.OUTPUTS.write_bytes(saved)
        assert workspaces.read_bytes() == workspace_before

        commands.clear()
        native.float_new({"change": "new", "container": {"id": 2}})
        assert not commands
        assert native.set_floating("on") and native.floating_enabled()
        assert native.PREFERENCE.read_bytes() == b"enabled\n"
        for change, i in (("title", 1), ("focus", 1), ("new", 3),
                          ("new", 4), ("new", 5), ("new", 6), ("new", 99),
                          ("new", "2; exec false")):
            native.float_new({"change": change, "container": {"id": i}})
        assert not commands
        behavior["float"] = "nochange"
        rejects(lambda: native.float_new({"change": "new", "container": {"id": 2}}))
        behavior["float"] = "reject"
        rejects(lambda: native.float_new({"change": "new", "container": {"id": 2}}))
        behavior["float"] = "normal"
        commands.clear()

        # Real Unix-socket framing and subscription, with mocked compositor
        # commands. No events for existing windows are synthesized.
        errors = []
        def serve(server):
            try:
                conn, _ = server.accept()
                with conn:
                    conn.settimeout(3)
                    kind, payload = native.read_frame(conn)
                    assert kind == 2 and payload == ["window"]
                    def send(kind, payload):
                        raw = json.dumps(payload).encode()
                        conn.sendall(native.HEADER.pack(b"i3-ipc", len(raw), kind) + raw)
                    send(2, {"success": True})
                    send(native.WINDOW_EVENT, {"change": "title", "container": {"id": 1}})
                    send(native.WINDOW_EVENT, {"change": "new", "container": {"id": 2}})
                    send(native.WINDOW_EVENT, {"change": "new", "container": {"id": 3}})
            except Exception as error:
                errors.append(error)

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.settimeout(3)
            server.bind(env["SWAYSOCK"])
            server.listen(1)
            thread = threading.Thread(target=serve, args=(server,), daemon=True)
            thread.start()
            captured = io.StringIO()
            with redirect_stdout(captured):
                rejects(native.watch_floating, EOFError)
            thread.join(4)
            assert not thread.is_alive() and not errors, errors
        assert captured.getvalue() == "READY\n", captured.getvalue()
        assert commands == ["[con_id=2] floating enable"]
        assert native.find_window(tree, 1) == (False, False)
        assert native.find_window(tree, 2) == (True, False)
        assert native.find_window(tree, 3) == (True, False)
        assert native.find_window(tree, 4) == (False, True)
        assert not native.set_floating("off") and not native.floating_enabled()
        commands.clear()
        native.float_new({"change": "new", "container": {"id": 2}})
        assert not commands
        native.PREFERENCE.write_text("unknown\n")
        rejects(lambda: native.set_floating("on"))
        native.PREFERENCE.unlink()
        native.PREFERENCE.symlink_to(workspaces)
        rejects(lambda: native.set_floating("on"))
        assert workspaces.read_bytes() == workspace_before

print("PASS: Sway native scale persistence, readback, rollback, output targeting and floating IPC lifecycle")
