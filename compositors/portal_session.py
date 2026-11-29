#!/usr/bin/env python3
"""One-shot Sway/Umbriel portal recovery after graphical environment import.

Do not activate absent portals, change portal preferences, or restart healthy
services. Unknown session/capture state is a reason to defer, not to kill.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

FRONTEND = "xdg-desktop-portal.service"
BACKENDS = {
    "sway": "xdg-desktop-portal-wlr.service",
    "umbriel": "xdg-desktop-portal-umbriel.service",
}
KEYS = ("XDG_CURRENT_DESKTOP", "XDG_SESSION_TYPE", "WAYLAND_DISPLAY")


def run(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=8)
    if result.returncode:
        raise ValueError("command failed: " + args[0] + " " + args[1])
    return result.stdout


def properties(text):
    return dict(line.split("=", 1) for line in text.splitlines() if "=" in line)


def main_pid(unit):
    data = properties(run("systemctl", "--user", "show", "-p", "MainPID",
                          "-p", "ActiveState", unit))
    state = data.get("ActiveState")
    pid = int(data["MainPID"])
    if state in ("inactive", "failed") and pid == 0:
        return 0
    if state != "active" or pid <= 0:
        raise ValueError("portal in transition: " + unit)
    return pid


def process_environment(pid):
    path = Path("/proc") / str(pid) / "environ"
    if path.stat().st_uid != os.getuid():
        raise ValueError("unexpected portal process owner")
    # Never emit the contents: only compare the three session keys.
    return {key: value for item in path.read_bytes().split(b"\0")
            if b"=" in item
            for key, value in [item.decode(errors="replace").split("=", 1)]
            if key in KEYS}


def matches(actual, expected):
    return all(actual.get(key) == value for key, value in expected.items())


def single_login(env):
    current = env.get("XDG_SESSION_ID")
    if not current:
        current = run("loginctl", "show-session", "self", "-p", "Id", "--value").strip()
    if not current:
        return False
    found = False
    for line in run("loginctl", "list-sessions", "--no-legend", "--no-pager").splitlines():
        fields = line.split()
        if len(fields) < 2:
            raise ValueError("invalid login session inventory")
        if fields[1] != str(os.getuid()):
            continue
        session = properties(run("loginctl", "show-session", fields[0],
                                 "-p", "State", "-p", "Class"))
        if fields[0] == current:
            found = session.get("State") in ("active", "online")
        elif not (session.get("State") == "closing"
                  or session.get("Class") in ("manager", "manager-early", "background")):
            # A second login (even TTY) may own the shared user portal.
            return False
    return found


def capture_idle():
    nodes = json.loads(run("pw-dump"))
    if not isinstance(nodes, list):
        raise ValueError("invalid PipeWire inventory")
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError("invalid PipeWire object")
        if node.get("type") != "PipeWire:Interface:Node":
            continue
        info = node.get("info")
        if not isinstance(info, dict) or not isinstance(info.get("props"), dict):
            raise ValueError("unknown PipeWire node state")
        props = info["props"]
        media = str(props.get("media.class", ""))
        name = str(props.get("node.name", ""))
        # Include paused portal streams and video clients, not just running
        # nodes; a generic capture guard is intentionally conservative.
        if (name.startswith("xdpw-stream-") or
                (media.startswith("Stream/") and "Video" in media) or
                (media.startswith("Video/") and info.get("state") != "suspended")):
            return False
    return True


def reconcile(env):
    desktop = env.get("XDG_CURRENT_DESKTOP", "")
    backend = BACKENDS.get(desktop.lower())
    if not backend or env.get("XDG_SESSION_TYPE") != "wayland" or not env.get("WAYLAND_DISPLAY"):
        return
    expected = {key: env[key] for key in KEYS}
    if not matches(properties(run("systemctl", "--user", "show-environment")), expected):
        raise ValueError("session environment import not yet effective")
    units = (backend, FRONTEND)
    pids = {unit: main_pid(unit) for unit in units}
    stale = [unit for unit in units if pids[unit] and
             not matches(process_environment(pids[unit]), expected)]
    if not stale:
        return
    if not single_login(env) or not capture_idle():
        raise ValueError("another login or possible capture; preserving existing portals")
    # Recheck identities and activation environment immediately before writes.
    if (not matches(properties(run("systemctl", "--user", "show-environment")), expected)
            or any(main_pid(unit) != pids[unit] for unit in units)):
        raise ValueError("portal/session changed during inspection")
    # Reinitialize the frontend if its selected native backend was stale.
    # try-restart never starts an inactive service. Do not touch foreign
    # backends, the user's configuration, or PipeWire.
    for unit in units:
        if unit in stale or (unit == FRONTEND and pids[unit] and backend in stale):
            # A second login, new capture or changed process after the first
            # restart must not authorize another restart.
            if (not single_login(env) or not capture_idle()
                    or not matches(properties(run("systemctl", "--user", "show-environment")), expected)
                    or main_pid(unit) != pids[unit]):
                raise ValueError("portal/session changed before restart: " + unit)
            run("systemctl", "--user", "try-restart", unit)
            new_pid = main_pid(unit)
            if not new_pid or not matches(process_environment(new_pid), expected):
                raise ValueError("portal restart environment could not be verified: " + unit)
            print("Awtarchy: refreshed stale portal: " + unit)


def main():
    try:
        reconcile(os.environ)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print("Awtarchy: portal recovery deferred: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
