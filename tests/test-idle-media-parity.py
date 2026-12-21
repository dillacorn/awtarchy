#!/usr/bin/env python3
"""Exercise actual shared guard with native compositor snapshots and MPRIS."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "config/awtarchy/scripts/idle_media_guard.py"
spec = importlib.util.spec_from_file_location("idle_media", HELPER)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

workspaces = [{"id": 1, "visible": True}, {"id": 2, "visible": False}]
umbriel_ws = [{"id": "1", "output": "DP-1", "active": True},
              {"id": "2", "output": "DP-1", "active": False},
              {"id": "3", "output": "DP-2", "active": True}]
def sway_window(app, title="", *, xwayland=False, native=False):
    node = {"type": "con", "name": title, "nodes": [], "floating_nodes": [],
            "idle_inhibitors": {"application": "enabled" if native else "none"}}
    if xwayland:
        node["window_properties"] = {"class": app}
    else:
        node["app_id"] = app
    return node

def sway_tree(first, second=()):
    return {"type": "root", "nodes": [{"type": "output", "nodes": [
        {"type": "workspace", "id": 1, "name": "1", "nodes": list(first)},
        {"type": "workspace", "id": 2, "name": "2", "nodes": list(second)}]}]}

def uw(app, title="", ws="1", out="DP-1", **extra):
    return {"app_id": app, "title": title, "workspace": ws, "output": out, **extra}

def players(player="firefox.instance1", title="Long video", url="https://www.youtube.com/watch?v=123", album=""):
    return [(player, title, url, album)]

for component in ("sway", "umbriel"):
    if component == "sway":
        def snapshot(app, title="", hidden=False, native=False):
            node = sway_window(app, title, xwayland=app.endswith(".exe"), native=native)
            return guard.sway_windows(sway_tree([] if hidden else [node], [node] if hidden else []), workspaces)
    else:
        def snapshot(app, title="", hidden=False, native=False):
            return guard.umbriel_windows({"ok": [uw(app, title, ws="2" if hidden else "1")]}, {"ok": umbriel_ws})
    for app in ("steam_app_730", "Game-Win64-Shipping.exe", "gamescope", "Moonlight", "chiaki"):
        assert guard.protection(snapshot(app, hidden=True), []) == "game active"
    for app in ("firefox", "org.mozilla.firefox", "chromium", "brave-browser"):
        assert guard.protection(snapshot(app, "Long video — Browser"), players()) == "visible video playback active"
        assert guard.protection(snapshot(app, "Long video", hidden=True), players()) is None
        assert guard.protection(snapshot(app, "Other tab"), players()) is None
        assert guard.protection(snapshot(app, "Long video"), []) is None
        for music in (players(url="https://music.youtube.com/watch?v=1"),
                      players(url="file:///tmp/audio.flac"),
                      players(album="Some album"),
                      players(title="YouTube Music")):
            assert guard.protection(snapshot(app, "Long video"), music) is None
    assert guard.protection(snapshot("Vesktop", "Long video"), players()) is None
    assert guard.protection(snapshot("Telegram", "Long video"), players()) is None
    assert guard.protection(snapshot("mpv"), players("mpv", "Movie", "file:///tmp/movie.mkv")) == "visible video playback active"
    assert guard.protection(snapshot("mpv", hidden=True), players("mpv", "Movie", "file:///tmp/movie.mkv")) is None

assert guard.protection(guard.umbriel_windows([uw("unknown", content_type="game")], umbriel_ws), []) == "game active"
assert guard.protection(guard.umbriel_windows([uw("firefox", "Long video", ws="3", out="DP-2")], umbriel_ws), players()) == "visible video playback active"
assert guard.protection(guard.umbriel_windows([uw("firefox", "Long video", minimized=True)], umbriel_ws), players()) is None
assert guard.protection(guard.sway_windows(sway_tree([sway_window("mpv", native=True)]), workspaces), []) == "visible video playback active"
assert guard.protection(guard.sway_windows(sway_tree([sway_window("teams-for-linux", native=True)]), workspaces), []) == "Teams inhibitor"
assert guard.protection(guard.sway_windows(sway_tree([sway_window("Vesktop", native=True)]), workspaces), []) is None

# Actual action scripts must prevent all automatic transitions when the real
# guard classifies a game/video, and fail safe on malformed native IPC.
with tempfile.TemporaryDirectory(prefix="awtarchy-media-idle-") as tmp:
    home = Path(tmp)
    bin_dir = home / "bin"
    bin_dir.mkdir()
    log = home / "events"
    for name in ("lock", "power"):
        path = bin_dir / name
        path.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$IDLE_TEST_LOG"\n')
        path.chmod(0o755)
    # Simulate the exact profile IPC and a resume during secure-lock acquisition.
    qs = bin_dir / "qs"
    qs.write_text('#!/bin/sh\n'
                  'case "$*" in\n'
                  '  "-c awtarchy-$XDG_CURRENT_DESKTOP ipc call idlepolicy canRetry")\n'
                  '    if [ -e "$IDLE_TEST_LOG.cancel" ]; then echo false; else echo "${IDLE_FIXTURE_RETRY:-true}"; fi ;;\n'
                  '  "-c awtarchy-$XDG_CURRENT_DESKTOP ipc call idlepolicy safetyIdle") echo "${IDLE_FIXTURE_SAFETY:-true}" ;;\n'
                  '  "-c awtarchy-$XDG_CURRENT_DESKTOP ipc call idlepolicy deferSuspend" | "-c awtarchy-$XDG_CURRENT_DESKTOP ipc call idlepolicy cancelSuspend") echo true ;;\n'
                  '  *) exit 2 ;;\n'
                  'esac\n')
    qs.chmod(0o755)
    (bin_dir / "lock").write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$IDLE_TEST_LOG"\n'
                                  'if [ "${IDLE_FIXTURE_CANCEL_ON_LOCK:-0}" = 1 ]; then touch "$IDLE_TEST_LOG.cancel"; fi\n')
    (bin_dir / "power").write_text('#!/bin/sh\nprintf "%s\\n" "$*" >>"$IDLE_TEST_LOG"\n'
                                   'if [ "$1" = -r ]; then echo \'[{"success":true}]\'; fi\n')
    for name in ("manual", "obs", "systemd-inhibit", "playerctl"):
        path = bin_dir / name
        path.write_text("#!/bin/sh\nexit 1\n")
        path.chmod(0o755)
    (bin_dir / "manual").write_text('#!/bin/sh\n'
                                    'if [ "$1" = guard-state ]; then\n'
                                    '  if [ "${IDLE_FIXTURE_ALWAYS:-0}" = 1 ]; then\n'
                                    '    echo always-awake\n'
                                    '  else\n'
                                    '    echo off\n'
                                    '  fi\n'
                                    '  exit 0\n'
                                    'fi\n'
                                    '[ "$1" = is-always-awake ] && [ "${IDLE_FIXTURE_ALWAYS:-0}" = 1 ]\n')
    # Hermetic journal sink: suspend-decision logging must not touch the real
    # journal during tests.
    (bin_dir / "systemd-cat").write_text('#!/bin/sh\ncat >>"${IDLE_TEST_LOG}.journal"\n')
    (bin_dir / "systemd-cat").chmod(0o755)
    # Use real subprocess IPC dispatch with deterministic native response data.
    for name in ("swaymsg", "umbriel"):
        path = bin_dir / name
        path.write_text("#!/usr/bin/env python3\n"
                        "import json, os, sys\n"
                        "key = sys.argv[-1] if sys.argv[-1] != '--json' else sys.argv[-2]\n"
                        "if key == 'get_tree': key = 'windows'\n"
                        "if key == 'get_workspaces': key = 'workspaces'\n"
                        "print(os.environ['IDLE_FIXTURE_' + key.upper()])\n")
        path.chmod(0o755)
    import json
    for component in ("sway", "umbriel"):
        prefix = "AWTARCHY_" + component.upper() + "_"
        env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / "config"),
                   XDG_CURRENT_DESKTOP=component, WAYLAND_DISPLAY="wayland-test",
                   SWAYSOCK=str(home / "sway.sock"), IDLE_TEST_LOG=str(log),
                   PATH=str(bin_dir) + os.pathsep + os.environ["PATH"])
        env.update({prefix+"LOCK_SCRIPT": str(bin_dir / "lock"),
                    prefix+"INHIBITOR_SCRIPT": str(bin_dir / "manual"),
                    prefix+"OBS_SCRIPT": str(bin_dir / "obs"),
                    prefix+"MEDIA_GUARD": str(HELPER),
                    prefix+"SYSTEMCTL": str(bin_dir / "power"),
                    prefix+("SWAYMSG" if component == "sway" else "BIN"): str(bin_dir / "power")})
        env["IDLE_FIXTURE_WORKSPACES"] = json.dumps(workspaces if component == "sway" else umbriel_ws)
        game = sway_tree([sway_window("game.exe", xwayland=True)]) if component == "sway" else [uw("game.exe")]
        empty = sway_tree([]) if component == "sway" else []
        script = ROOT / "compositors" / component / "idle-action.sh"
        for fixture in (json.dumps(game), "invalid JSON"):
            for action in ("lock", "dpms-off", "suspend"):
                log.write_text("")
                result = subprocess.run(["bash", str(script), action], env=dict(env, IDLE_FIXTURE_WINDOWS=fixture),
                                        capture_output=True, text=True, timeout=10)
                assert result.returncode == 0 and "deferred" in result.stdout, (component, action, result)
                assert log.read_text() == "", (component, action)
        log.write_text("")
        result = subprocess.run(["bash", str(script), "suspend"],
                                env=dict(env, IDLE_FIXTURE_WINDOWS=json.dumps(empty)),
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 0 and log.read_text().splitlines() == ["lock", "--no-block suspend"], result

        def run_action(action, fixture, **extra):
            log.write_text("")
            (home / "events.cancel").unlink(missing_ok=True)
            return subprocess.run(["bash", str(script), action],
                                  env=dict(env, IDLE_FIXTURE_WINDOWS=json.dumps(fixture), **extra),
                                  capture_output=True, text=True, timeout=15)

        assert run_action("retry-suspend", game).returncode == 75
        assert log.read_text() == ""
        assert run_action("retry-suspend", empty, IDLE_FIXTURE_RETRY="false").returncode == 76
        assert log.read_text() == ""
        assert run_action("retry-suspend", empty, IDLE_FIXTURE_CANCEL_ON_LOCK="1").returncode == 76
        assert log.read_text().splitlines() == ["lock"]
        assert run_action("retry-suspend", empty).returncode == 0
        assert log.read_text().splitlines() == ["lock", "--no-block suspend"]
        assert run_action("protected-safety", game, IDLE_FIXTURE_ALWAYS="1").returncode == 76
        assert log.read_text() == ""
        assert run_action("protected-safety", game, IDLE_FIXTURE_SAFETY="false").returncode == 76
        assert log.read_text() == ""
        assert run_action("protected-safety", empty).returncode == 76
        assert log.read_text() == ""
        assert run_action("protected-safety", game).returncode == 0
        assert log.read_text().splitlines() == ["lock", "-r -t command output * power off" if component == "sway" else "msg dpms-off"]

print("PASS: selective Proton/game, visible browser/video, music/chat exclusions and native IPC guard integration")
