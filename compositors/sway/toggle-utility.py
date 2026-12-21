#!/usr/bin/env python3
"""Sway equivalent of Hyprland's floating-only launch_handler.sh.

Only exact, known application identities are managed. Tiled windows are never
closed; the two explicitly protected utilities are not duplicated when tiled.
"""
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
HYPR_SCRIPTS = CONFIG / "hypr/scripts"
SHARED_SCRIPTS = CONFIG / "awtarchy/scripts"

# The Tips TUI is staged in the shared directory for Sway-only installs; the
# historical Hyprland path remains a compatibility fallback (issue #107).
TIPS_SCRIPT = SHARED_SCRIPTS / "awtarchy-tips-tui.sh"
if not (TIPS_SCRIPT.is_file() and not TIPS_SCRIPT.is_symlink()):
    TIPS_SCRIPT = HYPR_SCRIPTS / "awtarchy-tips-tui.sh"

# Identity, executable argv and whether a manually tiled instance blocks launch.
UTILITIES = {
    "opencode": (("awtarchy-opencode-float",),
        ("foot", "--app-id", "awtarchy-opencode-float", "--title", "awtarchy-opencode-float",
         "awtarchy", "ai", "launch", "--return-menu", "--continue"), False),
    "btop": (("btop",), ("foot", "--app-id", "btop", "btop"), True),
    "maccel": (("maccel",), ("foot", "--app-id", "maccel", "awtarchy", "mouse", "shortcut"), False),
    "wiremix": (("Wiremix",), ("foot", "--app-id", "Wiremix", "wiremix"), True),
    "default-apps": (
        ("awtarchy-default-apps",),
        ("foot", "--app-id", "awtarchy-default-apps", "--title",
         "awtarchy-default-apps", "python3", str(CONFIG / "awtarchy/scripts/default_applications.py"), "tui"),
        True),
    "displays": (
        ("nwg-displays",),
        ("nwg-displays", "--outputs_path",
         str(CONFIG / "sway/awtarchy/config/outputs"), "--num_ws", "10"), True),
    "smtty": (
        ("smtty",), (str(SHARED_SCRIPTS / "default_terminal.sh"),
                    "--class", "smtty", "--", "smtty"), False),
    "smtty-O": (
        ("smtty-O",), (str(SHARED_SCRIPTS / "default_terminal.sh"),
                      "--class", "smtty-O", "--hold", "--no-profile", "--", "smtty", "-O"), False),
    "wallpicker": (
        ("wallpicker",), ("foot", "--app-id", "wallpicker", "bash",
                          str(CONFIG / "sway/awtarchy/scripts/awtwall.sh"), "--resume"), False),
    "pavucontrol": (
        ("pavucontrol", "org.pulseaudio.pavucontrol"), ("pavucontrol",), False),
    "pulsemixer": (
        ("Pulsemixer",), ("foot", "--app-id", "Pulsemixer", "pulsemixer"), False),
    "awtarchy-tips-tui": (
        ("awtarchy-tips-tui",), ("foot", "--app-id", "awtarchy-tips-tui",
                               str(TIPS_SCRIPT)), False),
}

def ipc(*argv):
    result = subprocess.run(
        ["swaymsg", "-r", *argv], capture_output=True, text=True, timeout=5,
        check=True)
    return json.loads(result.stdout)

def walk(node, workspace=None, floating=False, include_hidden=False):
    if not isinstance(node, dict):
        return
    if node.get("type") == "workspace":
        workspace = str(node.get("name") or "")
        if workspace == "__i3_scratch" and not include_hidden:
            return
    floating = floating or node.get("type") == "floating_con" or (
        node.get("floating") in ("auto_on", "user_on"))
    if isinstance(node.get("id"), int) and (
            node.get("app_id") or (node.get("window_properties") or {}).get("class")):
        yield node, workspace, floating
    for child in node.get("nodes", []):
        yield from walk(child, workspace, floating, include_hidden)
    for child in node.get("floating_nodes", []):
        yield from walk(child, workspace, True, include_hidden)

def classify(tree, workspaces, identities, protect_tiled):
    focused = next((str(w.get("name") or "") for w in workspaces
                    if w.get("focused") is True), None)
    if not focused:
        raise ValueError("Sway did not report a focused workspace")
    identities = {name.casefold() for name in identities}
    local, remote = [], []
    tiled = False
    for node, workspace, floating in walk(tree):
        names = (node.get("app_id"), (node.get("window_properties") or {}).get("class"))
        if not any(isinstance(name, str) and name.casefold() in identities for name in names):
            continue
        if not floating:
            tiled = True
            continue
        if workspace == focused:
            local.append(node["id"])
        elif workspace:
            remote.append(node["id"])
    if protect_tiled and tiled:
        return (), False
    if local:
        return (local[-1],), False
    return tuple(remote), True

def shared_service_enabled():
    """Close a TUI only when native shared-service mode is explicitly enabled."""
    try:
        result = subprocess.run(["opencode", "service", "get", "disabled"],
                                capture_output=True, text=True, timeout=3, check=True)
    except (OSError, subprocess.SubprocessError):
        return False
    return result.stdout.strip() == "false"


def toggle_opencode(tree, workspaces, argv):
    """Hide or summon the exact live terminal onto the invoking workspace."""
    focused = [w for w in workspaces if w.get("focused") is True]
    if len(focused) != 1 or not isinstance(focused[0].get("name"), str) or not focused[0]["name"]:
        raise ValueError("Sway did not report a unique focused workspace")
    destination = focused[0]["name"]

    # Ignore existing tiled clients by ID, including during fresh mapping.
    ignored_tiled = {node["id"] for node, _, floating in walk(tree, include_hidden=True)
                     if node.get("app_id") == "awtarchy-opencode-float" and not floating}

    def matching(snapshot):
        return [(node, workspace, floating)
                for node, workspace, floating in walk(snapshot, include_hidden=True)
                if node.get("app_id") == "awtarchy-opencode-float"
                and node["id"] not in ignored_tiled]

    def checked(action):
        result = ipc("-t", "command", action)
        if not isinstance(result, list) or not result or not all(
                isinstance(row, dict) and row.get("success") is True for row in result):
            raise RuntimeError("Sway refused OpenCode " + action)

    matches = matching(tree)
    fresh = not matches
    if fresh:
        # Let Sway establish launch context itself rather than inheriting
        # a stale activation token from the utility helper.
        checked("exec " + shlex.join(argv))
        for _ in range(60):
            matches = matching(ipc("-t", "get_tree"))
            if matches:
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("OpenCode window did not map after launch")
    if len(matches) != 1:
        raise ValueError("Multiple OpenCode utility windows; refusing ambiguous toggle")
    node, workspace, floating = matches[0]
    if not floating:
        if fresh:
            raise RuntimeError("New OpenCode window did not float")
        return
    con_id = node["id"]
    selector = f'[con_id={con_id} app_id="^awtarchy-opencode-float$" floating] '
    if not fresh and workspace == destination:
        checked(selector + ("kill" if shared_service_enabled() else "move scratchpad"))
        return
    moved = False
    if workspace == "__i3_scratch":
        checked(selector + "scratchpad show")
    elif workspace != destination:
        checked(selector + "move container to workspace " + json.dumps(destination))
        moved = True
    # A scratchpad show follows live focus; if that differs from the
    # captured workspace, explicitly relocate only this container.
    for _ in range(20):
        current = matching(ipc("-t", "get_tree"))
        if len(current) != 1 or current[0][0]["id"] != con_id or not current[0][2]:
            raise RuntimeError("OpenCode window identity changed during summon")
        if current[0][1] == destination:
            checked(selector + "focus")
            return
        if not moved and current[0][1] != "__i3_scratch":
            checked(selector + "move container to workspace " + json.dumps(destination))
            moved = True
        time.sleep(0.1)
    raise RuntimeError("OpenCode did not reach the requested workspace")

def toggle(name):
    if name not in UTILITIES:
        raise ValueError("Unknown Sway utility: " + name)
    if os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "sway" or not os.environ.get("SWAYSOCK"):
        raise ValueError("An active Sway session is required")
    identities, argv, protect = UTILITIES[name]
    if name == "opencode":
        return toggle_opencode(ipc("-t", "get_tree"), ipc("-t", "get_workspaces"), argv)
    targets, should_launch = classify(ipc("-t", "get_tree"), ipc("-t", "get_workspaces"),
                                      identities, protect)
    for con_id in targets:
        result = ipc("-t", "command", f"[con_id={con_id} floating] kill")
        if not isinstance(result, list) or not result or not all(
                isinstance(row, dict) and row.get("success") is True for row in result):
            raise RuntimeError(f"Sway refused to close utility container {con_id}")
    if should_launch:
        subprocess.Popen(argv, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)

if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise ValueError("Usage: toggle-utility.py UTILITY")
        toggle(sys.argv[1])
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        print("Awtarchy Sway utility toggle: " + str(error), file=sys.stderr)
        sys.exit(1)
