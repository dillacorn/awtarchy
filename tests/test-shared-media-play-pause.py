#!/usr/bin/env python3
"""Exercise actual shared player routing against mocked MPRIS and native IPC."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "config/awtarchy/scripts/play_pause.sh"
LEGACY = ROOT / "config/hypr/scripts/play_pause.sh"
MOCK = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
name = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
data = json.loads(os.environ["MEDIA_FIXTURE"])
with open(os.environ["MEDIA_LOG"], "a") as log:
    log.write(json.dumps([name, args]) + "\n")
if name != "playerctl":
    expected = {"hyprctl": ["-j", "clients"], "swaymsg": ["-r", "-t", "get_tree"],
                "umbriel": ["windows", "--json"]}
    assert args == expected[name]
    if data.get("ipc_failure"):
        sys.exit(1)
    print(json.dumps(data["windows"]))
elif args == ["-l"]:
    print("\n".join(data["players"]))
else:
    assert args[0] == "-p"
    player = data["players"][args[1]]
    action = args[2]
    if action == "status":
        print(player.get("status", "Paused"))
    elif action == "metadata":
        assert args[3:] == ["--format", "{{mpris:identity}}\x1f{{xesam:url}}\x1f{{mpris:desktop-entry}}"]
        print("\x1f".join(player.get("metadata", ["", "", ""])))
    elif action == "play-pause":
        assert len(args) == 3
        sys.exit(1 if player.get("fail") else 0)
    else:
        raise AssertionError(args)
'''
windows = {
    "hyprland": [{"class": "com.github.th_ch.youtube_music", "pid": 42},
                 {"class": "chromium", "pid": 43}],
    "sway": {"nodes": [{"nodes": [{"app_id": "chromium", "pid": 43}],
                        "floating_nodes": [{"window_properties": {"class": "YouTube Music"}, "pid": 42}]}]},
    "umbriel": {"ok": [{"app_id": "com.github.th_ch.youtube_music", "pid": 42},
                      {"app_id": "youtube-music", "pid": -1},
                      {"app_id": "chromium", "pid": 43}]},
}
native = {"hyprland": "hyprctl", "sway": "swaymsg", "umbriel": "umbriel"}

with tempfile.TemporaryDirectory() as temp:
    base = Path(temp)
    bindir = base / "bin"
    bindir.mkdir()
    home = base / "home"
    installed = home / ".config/awtarchy/scripts/play_pause.sh"
    installed.parent.mkdir(parents=True)
    shutil.copyfile(SHARED, installed)
    for name in ("playerctl", *native.values()):
        mock = bindir / name
        mock.write_text(MOCK)
        mock.chmod(0o755)
    log = base / "commands.jsonl"

    def check(compositor, players, expected, *, ipc_failure=False, failure=False, legacy=False):
        log.write_text("")
        env = dict(os.environ, HOME=str(home),
                   XDG_CONFIG_HOME=str(home / ".config"),
                   PATH=str(bindir) + os.pathsep + os.environ["PATH"],
                   PLAYERCTL="playerctl", TIMEOUT_BIN="timeout", MEDIA_LOG=str(log),
                   MEDIA_FIXTURE=json.dumps({"players": players, "windows": windows[compositor],
                                             "ipc_failure": ipc_failure}))
        command = ["bash", str(LEGACY)] if legacy else ["bash", str(SHARED), compositor]
        proc = subprocess.run(command, env=env, capture_output=True, text=True, timeout=15)
        assert proc.returncode == int(failure), (compositor, expected, proc.stderr)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        actions = [args[1] for name, args in calls
                   if name == "playerctl" and args[-1:] == ["play-pause"]]
        assert actions == ([] if expected is None else [expected]), (compositor, actions, calls)
        assert all(name in ("playerctl", native[compositor]) for name, _ in calls), calls
        if players:
            assert sum(name == native[compositor] for name, _ in calls) == 1, calls
        else:
            assert not any(name in native.values() for name, _ in calls)

    for compositor in windows:
        check(compositor, {"spotify": {}, "chromium.instance42": {"status": "Playing"}}, "spotify")
        check(compositor, {"spotify": {}, "spotify.instance9": {"status": "Playing"}}, "spotify.instance9")
        check(compositor, {"chromium.instance42": {}, "chromium.instance43": {"status": "Playing"}}, "chromium.instance42")
        check(compositor, {"chromium.instance43": {"metadata": ["", "https://music.youtube.com/watch?v=1", ""]},
                           "firefox": {"status": "Playing"}}, "chromium.instance43", ipc_failure=True)
        check(compositor, {"chromium": {"metadata": ["", "", "com.github.th_ch.youtube_music"]},
                           "firefox": {"status": "Playing"}}, "chromium", ipc_failure=True)
        check(compositor, {"firefox": {}, "mpv": {"status": "Playing"}}, "mpv")
        check(compositor, {"spotify": {"fail": True}, "mpv": {"status": "Playing"}}, "spotify", failure=True)
        check(compositor, {}, None)
    check("hyprland", {"spotify": {}}, "spotify", legacy=True)

sway = (ROOT / "compositors/sway/config").read_text()
assert sway.count("XF86AudioPlay exec bash $HOME/.config/awtarchy/scripts/play_pause.sh sway") == 2
umbriel = tomllib.loads((ROOT / "compositors/umbriel/config.toml").read_text())["keybinds"]
assert [v for k, v in umbriel.items() if k.endswith("XF86AudioPlay")] == [
    "spawn bash ~/.config/awtarchy/scripts/play_pause.sh umbriel"] * 2
hyprland = (ROOT / "config/hypr/hyprland.lua").read_text()
assert "local play_pause = \"~/.config/hypr/scripts/play_pause.sh\"" in hyprland
for comp in ("sway", "umbriel"):
    source = (ROOT / f"compositors/{comp}/sync.py").read_text()
    assert '"play_pause.sh", "cpu_temp.sh"' in source
print("PASS: shared Spotify/YTM/other priority, native PID routing, metadata fallback, failure and bindings")
