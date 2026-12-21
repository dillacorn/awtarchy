#!/usr/bin/env python3
"""Toggle only matching Umbriel floating utilities; never kill tiled windows."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time

CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
SCRIPTS = CONFIG / "hypr/scripts"
SHARED_SCRIPTS = CONFIG / "awtarchy/scripts"
# The Tips TUI is staged in the shared directory for Umbriel-only installs;
# the historical Hyprland path remains a compatibility fallback (issue #107).
TIPS_SCRIPT = SHARED_SCRIPTS / "awtarchy-tips-tui.sh"
if not (TIPS_SCRIPT.is_file() and not TIPS_SCRIPT.is_symlink()):
    TIPS_SCRIPT = SCRIPTS / "awtarchy-tips-tui.sh"
UTILITIES = {
    "opencode": (("awtarchy-opencode-float",),
        ("foot", "--app-id", "awtarchy-opencode-float", "--title", "awtarchy-opencode-float",
         "awtarchy", "ai", "launch", "--return-menu", "--continue"), False),
    "btop": (("btop",), ("foot", "--app-id", "btop", "--title", "btop", "btop"), True),
    "maccel": (("maccel",), ("foot", "--app-id", "maccel", "awtarchy", "mouse", "shortcut"), False),
    "wiremix": (("Wiremix",), ("foot", "--app-id", "Wiremix", "--title", "Wiremix",
                           "wiremix", "-p", "auto", "-f", "30"), True),
    "displays": (("wdisplays", "network.cycles.wdisplays"),
                 ("python3", str(CONFIG / "umbriel/awtarchy/scripts/display-settings.py"), "run"), True),
    "default-apps": (("awtarchy-default-apps",),
        ("foot", "--app-id", "awtarchy-default-apps", "--title",
         "awtarchy-default-apps", "python3", str(CONFIG / "awtarchy/scripts/default_applications.py"), "tui"), True),
    "smtty": (("smtty",), (str(SHARED_SCRIPTS / "default_terminal.sh"),
        "--class", "smtty", "--", "smtty"), False),
    "smtty-O": (("smtty-O",), (str(SHARED_SCRIPTS / "default_terminal.sh"),
        "--class", "smtty-O", "--hold", "--no-profile", "--", "smtty", "-O"), False),
    "wallpicker": (("wallpicker",),
        ("foot", "--app-id", "wallpicker", "bash",
         str(CONFIG / "umbriel/awtarchy/scripts/awtwall.sh"), "--resume"), False),
    "awtarchy-tips-tui": (("awtarchy-tips-tui",), ("foot", "--app-id",
        "awtarchy-tips-tui", str(TIPS_SCRIPT)), False),
}


def query(kind: str) -> list:
    response = subprocess.run(["umbriel", kind, "--json"], check=True,
        capture_output=True, text=True, timeout=6)
    body = json.loads(response.stdout)
    if isinstance(body, dict):
        if "err" in body:
            raise ValueError(str(body["err"]))
        body = body.get("ok", body.get(kind))
    if not isinstance(body, list):
        raise ValueError("Expected Umbriel " + kind + " array")
    return body


def matches_identity(window: dict, names: set[str]) -> bool:
    """Match exact utility app IDs; permit title fallback only for Foot."""
    app_id = window.get("app_id")
    title = window.get("title")
    return ((isinstance(app_id, str) and app_id.casefold() in names) or
            (isinstance(title, str) and title.casefold() in names and
             isinstance(app_id, str) and
             app_id.casefold() in ("foot", "footclient", "org.codeberg.dnkl.foot")))


def ensure_new_floating(previous: list, identities: tuple) -> None:
    """Verify the just-launched utility floats, without changing old tiled apps."""
    known_ids = {w.get("id") for w in previous if isinstance(w, dict)}
    names = {name.casefold() for name in identities}
    converted = set()
    for _ in range(60):
        for window in query("windows"):
            if not isinstance(window, dict):
                continue
            window_id = window.get("id")
            if (not isinstance(window_id, str) or not window_id or
                    window_id in known_ids or not matches_identity(window, names)):
                continue
            if window.get("floating") is True:
                return
            if window_id not in converted:
                # The CLI verifies the compositor's IPC response and exits
                # nonzero on rejection. Successful msg actions have no stdout,
                # so JSON decoding here would always interrupt the toggle.
                subprocess.run(
                    ["umbriel", "msg", "window-toggle-floating", window_id],
                    check=True, capture_output=True, text=True, timeout=6)
                converted.add(window_id)
        time.sleep(0.1)
    raise RuntimeError("The launched utility did not report a floating window")


def classify(windows: list, workspaces: list, identities: tuple,
             protect_tiled: bool) -> tuple[tuple[str, ...], bool]:
    focused = [w for w in workspaces
               if isinstance(w, dict) and w.get("focused") is True]
    if len(focused) != 1:
        raise ValueError("Expected exactly one focused Umbriel workspace")
    workspace_id = str(focused[0].get("id", ""))
    output = str(focused[0].get("output", ""))
    if not workspace_id or not output:
        raise ValueError("Focused workspace has no stable identity")
    names = {name.casefold() for name in identities}
    local, remote = [], []
    tiled = False
    for window in windows:
        if not isinstance(window, dict):
            continue
        if not matches_identity(window, names):
            continue
        if window.get("floating") is not True:
            tiled = True
            continue
        window_id = window.get("id")
        if not isinstance(window_id, str) or not window_id:
            raise ValueError("Matching utility has no stable window ID")
        if str(window.get("workspace", "")) == workspace_id and window.get("output") == output:
            local.append(window_id)
        else:
            remote.append(window_id)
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


def toggle_opencode(windows, workspaces, argv):
    """Toggle the dedicated client, relaunching remote shared-service clients."""
    focused = [w for w in workspaces if isinstance(w, dict) and w.get("focused") is True]
    if len(focused) != 1:
        raise ValueError("Expected exactly one focused Umbriel workspace")
    target = focused[0]
    destination = (str(target.get("id", "")), target.get("output"))
    if not destination[0] or not isinstance(destination[1], str) or not destination[1]:
        raise ValueError("Focused workspace has no stable identity")

    # Tiled clients are independent; ignore their IDs throughout this toggle.
    ignored_tiled = {w["id"] for w in windows if isinstance(w, dict) and
                     w.get("app_id") == "awtarchy-opencode-float" and
                     w.get("floating") is False and isinstance(w.get("id"), str)}

    def matching(snapshot):
        return [w for w in snapshot if isinstance(w, dict) and
                w.get("app_id") == "awtarchy-opencode-float" and
                w.get("id") not in ignored_tiled]

    def location(window):
        return str(window.get("workspace", "")), window.get("output")

    def action(*args):
        subprocess.run(["umbriel", "msg", *args], check=True,
                       capture_output=True, text=True, timeout=6)

    def require_window(matches, *, fresh):
        if len(matches) != 1:
            raise ValueError("Multiple OpenCode utility windows; refusing ambiguous toggle")
        window = matches[0]
        if window.get("floating") is not True:
            if fresh:
                raise RuntimeError("New OpenCode window did not float")
            return None
        window_id = window.get("id")
        if not isinstance(window_id, str) or not window_id:
            raise ValueError("OpenCode utility has no stable window ID")
        if type(window.get("minimized")) is not bool:
            raise ValueError("Umbriel does not report native minimize state; update the compositor")
        return window

    def spawn_window():
        # Native spawn records the compositor's launch destination.
        action("spawn", shlex.join(argv))
        for _ in range(60):
            matches = matching(query("windows"))
            if matches:
                return require_window(matches, fresh=True)
            time.sleep(0.1)
        raise RuntimeError("OpenCode window did not map after launch")

    matches = matching(windows)
    if not matches:
        window = spawn_window()
    else:
        window = require_window(matches, fresh=False)
        if window is None:
            return
        window_id = window["id"]
        if location(window) == destination:
            if not window["minimized"]:
                action("window-close" if shared_service_enabled() else "window-minimize", window_id)
            else:
                action("window-focus", window_id)
            return
        if shared_service_enabled():
            # Close only the dedicated remote client, without focusing its
            # workspace. Native --continue chooses the resumed session.
            action("window-close", window_id)
            for _ in range(60):
                remaining = matching(query("windows"))
                if not remaining:
                    break
                if len(remaining) != 1 or remaining[0].get("id") != window_id:
                    raise RuntimeError("OpenCode window identity changed during close")
                time.sleep(0.1)
            else:
                raise RuntimeError("OpenCode window did not close; refusing a duplicate launch")
            window = spawn_window()

    window_id = window["id"]
    if location(window) == destination:
        action("window-focus", window_id)
        return

    # The native workspace move currently acts on the focused window,
    # not an explicit window ID. Restore/focus the exact utility, then
    # re-resolve the original workspace's output-qualified position and
    # verify the exact globally active window immediately before moving.
    action("window-focus", window_id)
    candidates = [w for w in query("workspaces") if isinstance(w, dict)
                  and (str(w.get("id", "")), w.get("output")) == destination]
    if len(candidates) != 1:
        raise RuntimeError("Invoking workspace no longer exists on its original output")
    index = candidates[0].get("index")
    if type(index) is not int or not 1 <= index <= 64:
        raise ValueError("Invoking workspace has no valid native position")
    snapshot = query("windows")
    active = [w for w in snapshot if isinstance(w, dict) and w.get("active") is True]
    if (len(active) != 1 or active[0].get("id") != window_id
            or active[0].get("app_id") != "awtarchy-opencode-float"
            or active[0].get("floating") is not True or active[0].get("minimized") is not False):
        raise RuntimeError("OpenCode no longer owns focus; refusing workspace move")
    action("window-move-to-workspace", "--index", str(index), "--output", destination[1])
    for _ in range(20):
        current = matching(query("windows"))
        if len(current) != 1 or current[0].get("id") != window_id:
            raise RuntimeError("OpenCode window identity changed during summon")
        if (location(current[0]) == destination and current[0].get("minimized") is False
                and current[0].get("floating") is True):
            action("window-focus", window_id)
            return
        time.sleep(0.1)
    raise RuntimeError("OpenCode did not reach the requested workspace")

def toggle(name: str):
    if name not in UTILITIES:
        raise ValueError("Unknown Umbriel utility: " + name)
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel"
            or not os.environ.get("WAYLAND_DISPLAY")):
        raise ValueError("An active Umbriel session is required")
    identities, command, protect = UTILITIES[name]
    before = query("windows")
    if name == "opencode":
        return toggle_opencode(before, query("workspaces"), command)
    targets, launch = classify(before, query("workspaces"),
                               identities, protect)
    for window_id in targets:
        subprocess.run(["umbriel", "msg", "window-close", window_id],
                       check=True, capture_output=True, text=True, timeout=6)
    if launch:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        if name in ("btop", "wiremix", "displays"):
            ensure_new_floating(before, identities)


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2:
            raise ValueError("Usage: toggle-utility.py UTILITY")
        toggle(sys.argv[1])
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.CalledProcessError,
            subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        print("Awtarchy Umbriel utility toggle: " + str(error), file=sys.stderr)
        sys.exit(1)
