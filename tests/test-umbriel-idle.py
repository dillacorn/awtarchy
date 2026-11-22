#!/usr/bin/env python3
"""Offline Umbriel idle guards and secure-suspend integration contract."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
UMB = ROOT / "compositors/umbriel"
ACTION = UMB / "idle-action.sh"
POLICY = (UMB / "swayidle.conf").read_text()
MANAGER = (UMB / "idle-manager.py").read_text()
SYNC = (UMB / "sync.py").read_text()
SESSION = (UMB / "session.sh").read_text()
INSTALL = (UMB / "manage.sh").read_text()
for name in ("idle-action.sh", "session.sh", "lock.sh", "lock-manager.sh"):
    subprocess.run(["bash", "-n", str(UMB / name)], check=True)
assert all(x in POLICY for x in ("timeout 180", "timeout 240", "timeout 540", "before-sleep", "umbriel/awtarchy/idle-action.sh"))
assert '"-w", "-C", str(CONFIG)' in MANAGER and 'WAYLAND_DISPLAY=' in MANAGER
assert 'idle_manager="$trial/idle-manager.py"' in SESSION and 'python3 "$idle_manager" start' in SESSION and "swayidle" in INSTALL
for name in ("idle-action.sh", "idle-manager.py", "swayidle.conf"):
    assert '"' + name + '"' in SYNC
assert 'config/awtarchy/scripts/video_activity.py' in SYNC

with tempfile.TemporaryDirectory(prefix="umbriel-idle-tests-") as t:
    home = Path(t)
    mock = home / "mock"
    mock.mkdir()
    log = home / "events"
    scripts = {
        "lock.sh": '#!/usr/bin/env bash\nprintf "lock:%s\n" "$*" >>"$IDLE_TEST_LOG"\n[[ "$IDLE_TEST_LOCK_FAIL" != 1 ]]\n',
        "inhibitor.sh": '#!/usr/bin/env bash\n[[ "$IDLE_TEST_MANUAL" == 1 ]]\n',
        "obs.sh": '#!/usr/bin/env bash\n[[ "$IDLE_TEST_OBS" == 1 ]]\n',
        "video.py": '#!/usr/bin/env python3\nimport os,sys\nsys.exit(0 if os.environ.get("IDLE_TEST_VIDEO") == "1" else 1)\n',
        "umbriel": '#!/usr/bin/env bash\nprintf "umbriel:%s\n" "$*" >>"$IDLE_TEST_LOG"\n',
        "systemctl": '#!/usr/bin/env bash\nprintf "systemctl:%s\n" "$*" >>"$IDLE_TEST_LOG"\n',
        "systemd-inhibit": '#!/usr/bin/env bash\nif [[ "$IDLE_TEST_TEAMS" == 1 ]]; then printf "Microsoft Teams\n"; fi\n',
    }
    for name, content in scripts.items():
        path = mock / name
        path.write_text(content)
        path.chmod(0o755)
    env = dict(os.environ)
    env.update(
        HOME=str(home), PATH=str(mock) + os.pathsep + env.get("PATH", ""),
        IDLE_TEST_LOG=str(log), XDG_CURRENT_DESKTOP="Umbriel",
        WAYLAND_DISPLAY="wayland-test", IDLE_TEST_LOCK_FAIL="0",
        IDLE_TEST_MANUAL="0", IDLE_TEST_OBS="0", IDLE_TEST_VIDEO="0", IDLE_TEST_TEAMS="0",
        AWTARCHY_UMBRIEL_LOCK_SCRIPT=str(mock / "lock.sh"),
        AWTARCHY_UMBRIEL_INHIBITOR_SCRIPT=str(mock / "inhibitor.sh"),
        AWTARCHY_UMBRIEL_OBS_SCRIPT=str(mock / "obs.sh"),
        AWTARCHY_UMBRIEL_VIDEO_SCRIPT=str(mock / "video.py"),
        AWTARCHY_UMBRIEL_BIN=str(mock / "umbriel"),
        AWTARCHY_UMBRIEL_SYSTEMCTL=str(mock / "systemctl")
    )
    def run(action, extra=None):
        log.write_text("")
        return subprocess.run(["bash", str(ACTION), action],
                              env=dict(env, **(extra or {})),
                              capture_output=True, text=True, timeout=10)
    expected = {
        "lock": ["lock:lock"],
        "dpms-off": ["lock:lock", "umbriel:msg dpms-off"],
        "dpms-on": ["umbriel:msg dpms-on"],
        "pre-sleep": ["lock:lock"],
        "suspend": ["lock:lock", "systemctl:--no-block suspend"],
    }
    for action, lines in expected.items():
        result = run(action)
        assert result.returncode == 0, (action, result.stderr)
        assert log.read_text().splitlines() == lines, action
    for reason in ({"IDLE_TEST_MANUAL": "1"},
                   {"IDLE_TEST_OBS": "1"},
                   {"IDLE_TEST_VIDEO": "1"},
                   {"IDLE_TEST_TEAMS": "1"}):
        for action in ("suspend", "dpms-off", "lock"):
            result = run(action, reason)
            assert result.returncode == 0 and "deferred" in result.stdout
            assert log.read_text() == "", (action, reason)
    # Explicit pre-sleep remains secure even while video playback is active.
    result = run("pre-sleep", {"IDLE_TEST_VIDEO": "1"})
    assert result.returncode == 0 and log.read_text().splitlines() == ["lock:lock"]
    for action in ("suspend", "dpms-off", "pre-sleep"):
        result = run(action, {"IDLE_TEST_LOCK_FAIL": "1"})
        assert result.returncode != 0, action
        assert log.read_text().splitlines() == ["lock:lock"], action
    result = run("suspend", {"XDG_CURRENT_DESKTOP": "Hyprland"})
    assert result.returncode != 0 and log.read_text() == ""


# Verify the real one-shot MPRIS/visibility detector independently of mock
# idle actions, so paused/background music cannot keep a session unlocked.
with tempfile.TemporaryDirectory(prefix="umbriel-video-check-") as temporary:
    testhome = Path(temporary)
    bin_dir = testhome / "bin"
    bin_dir.mkdir()
    fake_umbriel = bin_dir / "umbriel"
    fake_umbriel.write_text(
        '#!/usr/bin/env python3\nimport os,sys\n'
        'assert sys.argv[1:] == ["windows", "--json"]\n'
        'print(os.environ.get("MOCK_WINDOWS_JSON", "[]"))\n')
    fake_player = bin_dir / "playerctl"
    fake_player.write_text(
        '#!/usr/bin/env python3\nimport os,sys\n'
        'args = sys.argv[1:]\n'
        'if args == ["--list-all"]:\n'
        '    print(os.environ.get("MOCK_PLAYER", "firefox.instance_123"))\n'
        'elif len(args) > 1 and args[0].startswith("--player=") and args[1] == "status":\n'
        '    print(os.environ.get("MOCK_STATUS", "Playing"))\n'
        'elif len(args) > 1 and args[0].startswith("--player=") and args[1] == "metadata":\n'
        '    print("\\x1f".join((os.environ.get("MOCK_TITLE", "Example Video"),\n'
        '                        os.environ.get("MOCK_URL", "https://www.youtube.com/watch?v=123"),\n'
        '                        os.environ.get("MOCK_ALBUM", ""),\n'
        '                        os.environ.get("MOCK_ARTIST", ""))))\n'
        'else:\n'
        '    sys.exit(2)\n')
    for file in (fake_umbriel, fake_player):
        file.chmod(0o755)
    playing = [{
        "app_id": "firefox", "title": "Example Video - YouTube — Mozilla Firefox",
        "visible": True, "minimized": False, "workspace": "2",
    }]
    video_env = dict(os.environ,
        HOME=str(testhome),
        PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
        XDG_CURRENT_DESKTOP="Umbriel", WAYLAND_DISPLAY="wayland-test",
        MOCK_WINDOWS_JSON=__import__("json").dumps(playing),
        MOCK_PLAYER="firefox.instance_123", MOCK_STATUS="Playing",
        MOCK_TITLE="Example Video",
        MOCK_URL="https://www.youtube.com/watch?v=123",
        MOCK_ALBUM="", MOCK_ARTIST="")
    detector = ROOT / "config/awtarchy/scripts/video_activity.py"

    def detect(**changes):
        return subprocess.run(["python3", str(detector)],
                              env=dict(video_env, **changes),
                              text=True, capture_output=True, timeout=8)

    assert detect().returncode == 0, "Playing visible YouTube video not protected"
    assert detect(MOCK_STATUS="Paused").returncode == 1
    assert detect(MOCK_STATUS="Stopped").returncode == 1
    assert detect(MOCK_URL="https://music.youtube.com/watch?v=123").returncode == 1
    assert detect(MOCK_TITLE="YouTube Music - Song").returncode == 1
    assert detect(MOCK_ALBUM="Album").returncode == 1
    assert detect(MOCK_PLAYER="spotify").returncode == 1
    assert detect(MOCK_TITLE="Other Video").returncode == 1
    assert detect(MOCK_WINDOWS_JSON="[]").returncode == 1
    assert detect(MOCK_WINDOWS_JSON="{invalid").returncode == 1
    assert detect(XDG_CURRENT_DESKTOP="Hyprland").returncode == 1
    assert detect(WAYLAND_DISPLAY="").returncode == 1
    hidden = [dict(playing[0], visible=False)]
    assert detect(MOCK_WINDOWS_JSON=__import__("json").dumps(hidden)).returncode == 1
    minimized = [dict(playing[0], minimized=True)]
    assert detect(MOCK_WINDOWS_JSON=__import__("json").dumps(minimized)).returncode == 1
    audio = [dict(playing[0], app_id="org.mozilla.firefox", title="YouTube Music - Firefox")]
    assert detect(MOCK_WINDOWS_JSON=__import__("json").dumps(audio),
                  MOCK_TITLE="YouTube Music").returncode == 1
    dedicated = [{"app_id": "mpv", "title": "Video", "visible": True}]
    assert detect(MOCK_WINDOWS_JSON=__import__("json").dumps(dedicated),
                  MOCK_PLAYER="mpv", MOCK_TITLE="Video",
                  MOCK_URL="file:///videos/film.mkv").returncode == 0
    assert detect(MOCK_WINDOWS_JSON=__import__("json").dumps(dedicated),
                  MOCK_PLAYER="mpv", MOCK_TITLE="Audio",
                  MOCK_URL="file:///music/song.mp3").returncode == 1

print("PASS: Umbriel idle/session startup, inhibitors, secure lock, DPMS, suspend safety")
