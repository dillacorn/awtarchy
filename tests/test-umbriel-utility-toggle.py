#!/usr/bin/env python3
"""Native Umbriel utility behavior: close exact floats, preserve tiled apps."""
import importlib.util
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / "compositors/umbriel/toggle-utility.py"
spec = importlib.util.spec_from_file_location("awtarchy_umbriel_toggle", source)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

focused = [{"id": "DP-1:4", "output": "DP-1", "focused": True},
           {"id": "DP-3:4", "output": "DP-3", "focused": False}]

def window(identifier, workspace="DP-1:4", output="DP-1",
           identity="btop", title="btop", floating=True):
    return {"id": identifier, "workspace": workspace, "output": output,
            "app_id": identity, "title": title, "floating": floating}

local = [window("a")]
remote = [window("b", workspace="DP-3:4", output="DP-3")]
generic_foot = [window("c", identity="foot")]
assert mod.classify(local, focused, ("btop",), False) == (("a",), False)
assert mod.classify(remote, focused, ("btop",), False) == (("b",), True)
assert mod.classify(generic_foot, focused, ("btop",), False) == (("c",), False)
assert mod.classify([window("d", identity="firefox")],
                    focused, ("btop",), False) == ((), True)
tiled = [window("e", floating=False)]
assert mod.classify(tiled, focused, ("btop",), False) == ((), True)
assert mod.classify(tiled, focused, ("btop",), True) == ((), False)

assert mod.UTILITIES["btop"][1][0:5] == (
    "foot", "--app-id", "btop", "--title", "btop")
assert mod.UTILITIES["wiremix"][1][-5:] == (
    "wiremix", "-p", "auto", "-f", "30")
assert mod.UTILITIES["btop"][2] is True
identity, argv, protect = mod.UTILITIES["opencode"]
assert identity == ("awtarchy-opencode-float",) and not protect
assert argv[-5:] == ("awtarchy", "ai", "launch", "--return-menu", "--continue")
normal = window("normal", identity="opencode", title="OpenCode", floating=False)
floating_ai = window("ai", identity=identity[0], title="OpenCode")
assert mod.classify([normal, floating_ai], focused, identity, protect) == (("ai",), False)
assert mod.classify([normal], focused, identity, protect) == ((), True)
assert (ROOT / "compositors/umbriel/config.toml").read_text().count('Super+O" = "spawn python3 ~/.config/umbriel/awtarchy/scripts/toggle-utility.py opencode"') == 2
assert mod.UTILITIES["wiremix"][2] is True
for command in ("smtty", "smtty-O"):
    args = mod.UTILITIES[command][1]
    assert args[0] == str(mod.CONFIG / "awtarchy/scripts/default_terminal.sh")
    assert "hypr/scripts" not in args[0]
assert mod.UTILITIES["smtty-O"][1][-5:] == ("--hold", "--no-profile", "--", "smtty", "-O")
assert mod.UTILITIES["displays"] == (
    ("wdisplays", "network.cycles.wdisplays"),
    ("python3", str(mod.CONFIG / "umbriel/awtarchy/scripts/display-settings.py"), "run"), True)
assert mod.classify(tiled, focused, ("btop",), True) == ((), False)
assert mod.matches_identity(window("wd", identity="network.cycles.wdisplays"),
                            {"wdisplays", "network.cycles.wdisplays"})
wallpicker = mod.UTILITIES["wallpicker"][1]
assert wallpicker[:4] == ("foot", "--app-id", "wallpicker", "bash")
assert wallpicker[-2:] == (str(mod.CONFIG / "umbriel/awtarchy/scripts/awtwall.sh"), "--resume")

with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Umbriel",
                              "WAYLAND_DISPLAY": "wayland-1"}), \
     patch.object(mod, "shared_service_enabled", return_value=False) as shared:
    # Exact window ID survives hide/restore, including a remote minimized
    # window and a fresh launch initially mapped on the wrong display.
    for item, action in ((dict(floating_ai, minimized=False), "window-minimize"),
                         (dict(floating_ai, minimized=True), "window-focus")):
        with patch.object(mod, "query", side_effect=[[normal, item], focused]), \
             patch.object(mod.subprocess, "run") as ipc, \
             patch.object(mod.subprocess, "Popen") as process:
            mod.toggle("opencode")
            assert ipc.call_args.args[0] == ["umbriel", "msg", action, "ai"]
            process.assert_not_called()
    with patch.object(mod, "query", side_effect=[[normal, dict(floating_ai, minimized=False)], focused]), \
         patch.object(mod.subprocess, "run") as ipc:
        shared.return_value = True
        mod.toggle("opencode")
        assert ipc.call_args.args[0] == ["umbriel", "msg", "window-close", "ai"]
        shared.return_value = False
    native_focused = [dict(focused[0], index=4), dict(focused[1], index=4)]
    remote_ai = dict(floating_ai, minimized=True, workspace="DP-3:4", output="DP-3")
    activated = dict(remote_ai, minimized=False, active=True)
    arrived = dict(floating_ai, minimized=False, active=True)
    for initial, extra, prefix in (
            ([normal, remote_ai], [], []),
            ([normal], [[normal, remote_ai]], [["umbriel", "msg", "spawn", mod.shlex.join(argv)]])):
        with patch.object(mod, "query", side_effect=[initial, native_focused] + extra +
                          [native_focused, [normal, activated], [normal, arrived]]), \
             patch.object(mod.subprocess, "run") as ipc, \
             patch.object(mod.subprocess, "Popen") as process:
            mod.toggle("opencode")
            assert [call.args[0] for call in ipc.call_args_list] == prefix + [
                ["umbriel", "msg", "window-focus", "ai"],
                ["umbriel", "msg", "window-move-to-workspace", "--index", "4", "--output", "DP-1"],
                ["umbriel", "msg", "window-focus", "ai"]]
            process.assert_not_called()
    # Manually tiled dedicated clients must not suppress a fresh float.
    dedicated_tile = dict(remote_ai, id="tile", floating=False, minimized=False)
    with patch.object(mod, "query", side_effect=[
            [normal, dedicated_tile], native_focused, [normal, dedicated_tile, arrived]]), \
         patch.object(mod.subprocess, "run") as ipc:
        mod.toggle("opencode")
        assert [call.args[0] for call in ipc.call_args_list] == [
            ["umbriel", "msg", "spawn", mod.shlex.join(argv)],
            ["umbriel", "msg", "window-focus", "ai"]]
    with patch.object(mod, "query", side_effect=[
            [normal, dedicated_tile, arrived], native_focused]), \
         patch.object(mod.subprocess, "run") as ipc:
        mod.toggle("opencode")
        assert ipc.call_args.args[0] == ["umbriel", "msg", "window-minimize", "ai"]
        ipc.assert_called_once()
    # A remote shared-service client closes without focusing its workspace.
    # Wait for its disappearance before spawning a native --continue client.
    # Cover same-output and cross-output moves, including a minimized client.
    shared.return_value = True
    for remote_client in (
            dict(floating_ai, minimized=False, workspace="DP-1:2"),
            dict(remote_ai, minimized=False),
            remote_ai):
        replacement = dict(arrived, id="new-ai")
        with patch.object(mod, "query", side_effect=[
                [normal, remote_client], native_focused, [normal, remote_client],
                [normal], [normal, replacement]]), \
             patch.object(mod.subprocess, "run") as ipc, \
             patch.object(mod.subprocess, "Popen") as process, \
             patch.object(mod.time, "sleep") as delay:
            mod.toggle("opencode")
            assert [call.args[0] for call in ipc.call_args_list] == [
                ["umbriel", "msg", "window-close", "ai"],
                ["umbriel", "msg", "spawn", mod.shlex.join(argv)],
                ["umbriel", "msg", "window-focus", "new-ai"]]
            process.assert_not_called()
            delay.assert_called_once_with(0.1)

    # Rejected or incomplete close must not spawn a duplicate. Unexpected
    # replacement identity likewise stops rather than closing another client.
    with patch.object(mod, "query", side_effect=[[normal, remote_ai], native_focused]), \
         patch.object(mod.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "close")) as ipc:
        try:
            mod.toggle("opencode")
        except subprocess.CalledProcessError:
            pass
        else:
            raise AssertionError("Rejected close did not stop the toggle")
        ipc.assert_called_once()
        assert ipc.call_args.args[0] == ["umbriel", "msg", "window-close", "ai"]
    for snapshots, expected in (
            ([[normal, remote_ai]] * 60, "did not close"),
            ([[normal, dict(remote_ai, id="other")]], "identity changed")):
        with patch.object(mod, "query", side_effect=[
                [normal, remote_ai], native_focused] + snapshots), \
             patch.object(mod.subprocess, "run") as ipc, \
             patch.object(mod.time, "sleep"):
            try:
                mod.toggle("opencode")
            except RuntimeError as error:
                assert expected in str(error)
            else:
                raise AssertionError("Unsafe remote close accepted")
            ipc.assert_called_once()
            assert ipc.call_args.args[0] == ["umbriel", "msg", "window-close", "ai"]

    # A misrouted replacement is still corrected using only its new ID.
    replacement_remote = dict(activated, id="new-ai")
    replacement_local = dict(arrived, id="new-ai")
    with patch.object(mod, "query", side_effect=[
            [normal, remote_ai], native_focused, [normal],
            [normal, replacement_remote], native_focused,
            [normal, replacement_remote], [normal, replacement_local]]), \
         patch.object(mod.subprocess, "run") as ipc:
        mod.toggle("opencode")
        assert [call.args[0] for call in ipc.call_args_list] == [
            ["umbriel", "msg", "window-close", "ai"],
            ["umbriel", "msg", "spawn", mod.shlex.join(argv)],
            ["umbriel", "msg", "window-focus", "new-ai"],
            ["umbriel", "msg", "window-move-to-workspace", "--index", "4", "--output", "DP-1"],
            ["umbriel", "msg", "window-focus", "new-ai"]]
    shared.return_value = False
    # Focus stolen by an unrelated window must never trigger a focused move.
    with patch.object(mod, "query", side_effect=[[normal, remote_ai], native_focused,
                      native_focused, [dict(normal, active=True), dict(activated, active=False)]]), \
         patch.object(mod.subprocess, "run") as ipc:
        try:
            mod.toggle("opencode")
        except RuntimeError as error:
            assert "refusing workspace move" in str(error)
        else:
            raise AssertionError("Moved a window without verified exact focus")
        assert [call.args[0] for call in ipc.call_args_list] == [
            ["umbriel", "msg", "window-focus", "ai"]]
    with patch.object(mod, "query", side_effect=[[normal, floating_ai], focused]), \
         patch.object(mod.subprocess, "run") as ipc, \
         patch.object(mod.subprocess, "Popen") as process:
        try:
            mod.toggle("opencode")
        except ValueError as error:
            assert "minimize state" in str(error)
        else:
            raise AssertionError("Unverified minimize state accepted")
        ipc.assert_not_called()
        process.assert_not_called()
    with patch.object(mod, "query", side_effect=[local, focused]), \
         patch.object(mod.subprocess, "run") as ipc, \
         patch.object(mod.subprocess, "Popen") as process:
        mod.toggle("btop")
        ipc.assert_called_once()
        assert ipc.call_args.args[0] == ["umbriel", "msg", "window-close", "a"]
        process.assert_not_called()

    with patch.object(mod, "query", side_effect=[remote, focused]), \
         patch.object(mod.subprocess, "run") as ipc, \
         patch.object(mod.subprocess, "Popen") as process, \
         patch.object(mod, "ensure_new_floating") as verify:
        mod.toggle("btop")
        ipc.assert_called_once()
        process.assert_called_once()
        verify.assert_called_once()
        assert process.call_args.args[0] == mod.UTILITIES["btop"][1]

    with patch.object(mod, "query", side_effect=[tiled, focused]), \
         patch.object(mod.subprocess, "run") as ipc, \
         patch.object(mod.subprocess, "Popen") as process:
        mod.toggle("default-apps")
        ipc.assert_not_called()
        process.assert_called_once()

# A new utility window is converted by its exact fresh ID; existing tiled
# windows are excluded and never passed to the compositor floating action.
with patch.object(mod, "query", side_effect=[
         [window("created", floating=False)],
         [window("created", floating=True)]]), \
     patch.object(mod.subprocess, "run") as ipc, \
     patch.object(mod.time, "sleep") as delay:
    # Upstream Umbriel prints *nothing* when an action succeeds.
    ipc.return_value = SimpleNamespace(stdout="", returncode=0)
    mod.ensure_new_floating([], ("btop",))
    ipc.assert_called_once()
    assert ipc.call_args.args[0] == [
        "umbriel", "msg", "window-toggle-floating", "created"]
    assert ipc.call_args.kwargs["check"] is True
    assert delay.call_count == 1

# A new window that already floats needs no toggle.
with patch.object(mod, "query", return_value=[window("new", floating=True)]), \
     patch.object(mod.subprocess, "run") as ipc, \
     patch.object(mod.time, "sleep") as delay:
    mod.ensure_new_floating([], ("btop",))
    ipc.assert_not_called()
    delay.assert_not_called()

# Do not change an existing tiled window even when its app ID matches.
with patch.object(mod, "query", return_value=[window("old", floating=False)]), \
     patch.object(mod.subprocess, "run") as ipc, \
     patch.object(mod.time, "sleep") as delay:
    try:
        mod.ensure_new_floating([window("old", floating=False)], ("btop",))
    except RuntimeError:
        pass
    else:
        raise AssertionError("Unexpected conversion of an existing tiled window")
    ipc.assert_not_called()
    assert delay.call_count == 60

# An actual action failure is never reported as a successful float.
def rejected_action(argv, **kwargs):
    raise subprocess.CalledProcessError(1, argv, stderr="no such window")

with patch.object(mod, "query", return_value=[window("new", floating=False)]), \
     patch.object(mod.subprocess, "run", side_effect=rejected_action) as ipc, \
     patch.object(mod.time, "sleep") as delay:
    try:
        mod.ensure_new_floating([], ("btop",))
    except subprocess.CalledProcessError:
        pass
    else:
        raise AssertionError("Rejected Umbriel action reported as success")
    ipc.assert_called_once()
    delay.assert_not_called()

print("PASS: Umbriel exact utility toggles, newly floated utility verification, and tiled preservation")
