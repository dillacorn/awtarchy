#!/usr/bin/env python3
"""Sway utility toggles must match the Hyprland floating-only contract."""
import importlib.util
from pathlib import Path
from unittest.mock import patch
import os

root = Path(__file__).resolve().parents[1]
source = root / "compositors/sway/toggle-utility.py"
spec = importlib.util.spec_from_file_location("sway_toggle_utility", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

def window(identity, number, *, floating=True, tiled=False):
    value = {"type": "con", "id": number, "app_id": identity, "nodes": [],
             "floating_nodes": [], "floating": "user_on" if floating and not tiled else "auto_off"}
    return value

def ws(name, nodes=(), floating_nodes=()):
    return {"type": "workspace", "name": name, "nodes": list(nodes),
            "floating_nodes": list(floating_nodes)}

focused = [{"name": "1", "focused": True}, {"name": "2", "focused": False}]
floating_here = {"type": "root", "nodes": [ws("1", floating_nodes=[window("maccel", 12)]), ws("2")]}
assert module.classify(floating_here, focused, ("maccel",), False) == ((12,), False)
floating_remote = {"type": "root", "nodes": [ws("1"), ws("2", floating_nodes=[
    window("maccel", 20), window("maccel", 21)])]}
assert module.classify(floating_remote, focused, ("maccel",), False) == ((20, 21), True)
tiled_here = {"type": "root", "nodes": [ws("1", nodes=[window("maccel", 31, tiled=True)])]}
assert module.classify(tiled_here, focused, ("maccel",), False) == ((), True)
assert module.classify(tiled_here, focused, ("maccel",), True) == ((), False)
assert module.UTILITIES["btop"][2] is True
identity, argv, protect = module.UTILITIES["opencode"]
assert identity == ("awtarchy-opencode-float",) and not protect
assert argv[-5:] == ("awtarchy", "ai", "launch", "--return-menu", "--continue")
mixed = {"type": "root", "nodes": [ws("1", nodes=[window("opencode", 51, tiled=True)],
    floating_nodes=[window("awtarchy-opencode-float", 52)])]}
assert module.classify(mixed, focused, identity, protect) == ((52,), False)
only_tiled = {"type": "root", "nodes": [ws("1", nodes=[window("opencode", 51, tiled=True)])]}
assert module.classify(only_tiled, focused, identity, protect) == ((), True)
assert (root / "compositors/sway/config").read_text().count("$super+o exec python3 $trial/toggle-utility.py opencode") == 2
assert module.UTILITIES["wiremix"][2] is True
assert module.classify(tiled_here, focused, ("Wiremix",), False) == ((), True)
assert "hyprmoncfg" not in module.UTILITIES
assert module.UTILITIES["displays"][1][0] == "nwg-displays"
assert module.UTILITIES["displays"][1][-2:] == ("--num_ws", "10")
assert module.UTILITIES["displays"][1][-3].endswith("sway/awtarchy/config/outputs")
for command in ("smtty", "smtty-O"):
    args = module.UTILITIES[command][1]
    assert args[0] == str(module.CONFIG / "awtarchy/scripts/default_terminal.sh")
    assert "hypr/scripts" not in args[0]
assert module.UTILITIES["smtty-O"][1][-5:] == ("--hold", "--no-profile", "--", "smtty", "-O")
hidden_scratchpad = {"type": "root", "nodes": [ws("1"), ws("__i3_scratch", floating_nodes=[
    window("maccel", 999)])]}
assert module.classify(hidden_scratchpad, focused, ("maccel",), False) == ((), True)
title_only = {"type": "root", "nodes": [ws("1", floating_nodes=[
    {"id": 100, "type": "con", "app_id": "Firefox", "name": "maccel"}])]}
assert module.classify(title_only, focused, ("maccel",), False) == ((), True)

with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "sway", "SWAYSOCK": "/test/sway.sock"}), \
     patch.object(module, "shared_service_enabled", return_value=False) as shared:
    # Native scratchpad hide/show and remote/fresh placement keep the same
    # window ID. Simulate actual tree updates, including a wrong-output map.
    hidden_ai = {"type": "root", "nodes": [ws("1", nodes=[window("opencode", 51, tiled=True)]),
        ws("__i3_scratch", floating_nodes=[window("awtarchy-opencode-float", 52)])]}
    remote_ai = {"type": "root", "nodes": [ws("1"), ws("2", floating_nodes=[window("awtarchy-opencode-float", 52)])]}
    prefix = '[con_id=52 app_id="^awtarchy-opencode-float$" floating] '
    ok = [{"success": True}]
    move = prefix + 'move container to workspace "1"'
    focus = prefix + "focus"
    for tree, replies, actions in (
            (mixed, [ok], [prefix + "move scratchpad"]),
            (hidden_ai, [ok, mixed, ok], [prefix + "scratchpad show", focus]),
            (remote_ai, [ok, mixed, ok], [move, focus]),
            (only_tiled, [ok, remote_ai, ok, mixed, ok],
             ["exec " + module.shlex.join(argv), move, focus]),
            (hidden_ai, [ok, remote_ai, ok, mixed, ok],
             [prefix + "scratchpad show", move, focus])):
        with patch.object(module, "ipc", side_effect=[tree, focused] + replies) as ipc, \
             patch.object(module.subprocess, "Popen") as launch, \
             patch.object(module.time, "sleep"):
            module.toggle("opencode")
            launch.assert_not_called()
            assert [call.args[-1] for call in ipc.call_args_list if call.args[:2] == ("-t", "command")] == actions
    with patch.object(module, "ipc", side_effect=[mixed, focused, ok]) as ipc:
        shared.return_value = True
        module.toggle("opencode")
        assert ipc.call_args.args[-1] == prefix + "kill"
        shared.return_value = False
    # Existing same-ID-class tiles do not block a new floating utility.
    dedicated_tile = window(identity[0], 73, tiled=True)
    tiled_ai = {"type": "root", "nodes": [ws("1"), ws("2", nodes=[dedicated_tile])]}
    with_float = {"type": "root", "nodes": [ws("1", floating_nodes=[window(identity[0], 52)]),
        ws("2", nodes=[dedicated_tile])]}
    for tree, replies, actions in (
            (tiled_ai, [ok, with_float, with_float, ok], ["exec " + module.shlex.join(argv), focus]),
            (with_float, [ok], [prefix + "move scratchpad"])):
        with patch.object(module, "ipc", side_effect=[tree, focused] + replies) as ipc:
            module.toggle("opencode")
            assert [call.args[-1] for call in ipc.call_args_list if call.args[:2] == ("-t", "command")] == actions
    with patch.object(module, "ipc", side_effect=[remote_ai, focused, [{"success": False}]]) as ipc:
        try:
            module.toggle("opencode")
        except RuntimeError:
            pass
        else:
            raise AssertionError("Rejected Sway relocation reported success")
        assert ipc.call_args.args[-1] == move
    with patch.object(module, "ipc", side_effect=[floating_here, focused, [{"success": True}]]) as ipc, \
         patch.object(module.subprocess, "Popen") as launch:
        module.toggle("maccel")
        launch.assert_not_called()
        assert ipc.call_args_list[-1].args == ("-t", "command", "[con_id=12 floating] kill")
    with patch.object(module, "ipc", side_effect=[floating_remote, focused,
                                                    [{"success": True}], [{"success": True}]]), \
         patch.object(module.subprocess, "Popen") as launch:
        module.toggle("maccel")
        assert launch.call_count == 1
        assert launch.call_args.args[0] == module.UTILITIES["maccel"][1]
    with patch.object(module, "ipc", side_effect=[tiled_here, focused]), \
         patch.object(module.subprocess, "Popen") as launch:
        module.toggle("default-apps")
        launch.assert_called_once()  # no matching default-apps tile
    default_app_tiled = {"type": "root", "nodes": [ws("1", nodes=[
        window("awtarchy-default-apps", 71, tiled=True)])]}
    with patch.object(module, "ipc", side_effect=[default_app_tiled, focused]), \
         patch.object(module.subprocess, "Popen") as launch:
        module.toggle("default-apps")
        launch.assert_not_called()
try:
    module.classify(floating_here, [{"name": "1", "focused": False}], ("maccel",), False)
except ValueError:
    pass
else:
    raise AssertionError("Unknown focus must fail closed")

print("PASS: Sway utility toggles close local floats, relocate remote floats, preserve tiled apps")
