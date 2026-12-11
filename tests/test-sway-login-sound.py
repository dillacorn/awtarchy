#!/usr/bin/env python3
"""Login sound parity: exact MP3, Sway session entry, independent mute state."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
PREFS = ROOT / "config/awtarchy/scripts/screenshot_sound.sh"
LEGACY = ROOT / "config/hypr/scripts/screenshot_sound.sh"
HYPR = ROOT / "config/hypr/scripts/quickshell_ready_sound.sh"
hypr_source = HYPR.read_text()
assert 'LOGIN_SOUND_PREFS="${LOGIN_SOUND_PREFS:-${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/screenshot_sound.sh}"' in hypr_source
assert "/hypr/scripts/screenshot_sound.sh" not in hypr_source
SWAY = ROOT / "compositors/sway/login-sound.sh"
UMBRIEL = ROOT / "compositors/umbriel/login-sound.sh"
SHARED_LOGIN = ROOT / "config/awtarchy/scripts/login_sound.sh"
SOUND = ROOT / "config/hypr/sounds/awtarchy-login.mp3"
SESSION = (ROOT / "compositors/sway/session.sh").read_text()
CONFIG = (ROOT / "compositors/sway/config").read_text()
SETUP = (ROOT / "compositors/sway/setup.sh").read_text()
SYNC = (ROOT / "compositors/sway/sync.py").read_text()
QML = (ROOT / "config/quickshell/awtarchy/ScreenshotSoundSettings.qml").read_text()

assert SOUND.is_file() and SOUND.stat().st_size > 100
assert 'bash "$trial/login-sound.sh"' in SESSION
assert "exec bash $trial/session.sh" in CONFIG
assert "exec_always bash $trial/session.sh" not in CONFIG
assert "config/hypr/sounds/awtarchy-login.mp3" in SETUP
assert "config/hypr/sounds/awtarchy-login.mp3" in SYNC
assert 'onClicked: root.change("login")' in QML
assert 'onClicked: root.change("enabled")' in QML
assert 'is-enabled login' in HYPR.read_text()
assert 'is-enabled login' in SHARED_LOGIN.read_text()
assert 'bash "$helper" sway' in SWAY.read_text()
assert 'bash "$helper" umbriel' in UMBRIEL.read_text()
assert 'awtarchy-$mode-login-sound.lock' in SHARED_LOGIN.read_text()
assert "compositors/sway/login-sound.sh" not in (ROOT / "compositors/umbriel/sync.py").read_text()

expected = hashlib.sha256(SOUND.read_bytes()).hexdigest()

with tempfile.TemporaryDirectory(prefix="awtarchy-login-sound-") as base:
    root = Path(base)
    home = root / "home"
    home.mkdir()
    config = home / ".config"
    trial = config / "sway/awtarchy/scripts"
    trial.mkdir(parents=True)
    legacy = config / "sway/awtarchy-trial"
    sway_assets = config / "sway/awtarchy/assets"
    sway_assets.mkdir(parents=True)
    run_dir = root / "runtime"
    run_dir.mkdir()
    bin_dir = root / "bin"
    bin_dir.mkdir()
    events = root / "events"
    events.touch()

    shutil.copy2(SOUND, sway_assets / "awtarchy-login.mp3")
    umbriel = config / "umbriel/awtarchy"
    umbriel.mkdir(parents=True)
    umbriel_assets = umbriel / "assets"
    umbriel_assets.mkdir()
    shutil.copy2(SOUND, umbriel_assets / "awtarchy-login.mp3")
    shutil.copy2(UMBRIEL, umbriel / "login-sound.sh")
    shared = config / "awtarchy/scripts"
    shared.mkdir(parents=True)
    shutil.copy2(PREFS, shared / "screenshot_sound.sh")
    shutil.copy2(SHARED_LOGIN, shared / "login_sound.sh")
    shutil.copy2(LEGACY, trial / "screenshot_sound.sh")
    shutil.copy2(SWAY, trial / "login-sound.sh")
    assert hashlib.sha256((sway_assets / "awtarchy-login.mp3").read_bytes()).hexdigest() == expected
    assert hashlib.sha256((umbriel_assets / "awtarchy-login.mp3").read_bytes()).hexdigest() == expected

    (bin_dir / "qs").write_text(
        "#!/bin/sh\n[ \"$1 $2 $3 $4 $5\" = '-c awtarchy ipc call control' ] || :\n"
        "printf ''\n")
    (bin_dir / "wpctl").write_text(
        "#!/bin/sh\nprintf 'node.name = \"test-audio-sink\"\\n'\n")
    (bin_dir / "systemctl").write_text("#!/bin/sh\nfalse\n")
    (bin_dir / "pw-play").write_text(r"""#!/usr/bin/env python3
import hashlib
import os
from pathlib import Path
import sys
import time
sound = Path(sys.argv[-1])
if not sound.is_file():
    sys.exit(2)
if os.environ.get("AUDIO_DELAY"):
    time.sleep(float(os.environ["AUDIO_DELAY"]))
with open(os.environ["EVENTS"], "a") as f:
    f.write(hashlib.sha256(sound.read_bytes()).hexdigest() + "\n")
""")
    for path in bin_dir.iterdir():
        path.chmod(0o755)

    env = dict(os.environ,
        HOME=str(home), XDG_CONFIG_HOME=str(config),
        XDG_STATE_HOME=str(root / "state"),
        XDG_RUNTIME_DIR=str(run_dir),
        WAYLAND_DISPLAY="wayland-test",
        SWAYSOCK="/run/user/test-sway.sock",
        XDG_CURRENT_DESKTOP="sway",
        # These mocked readiness commands return immediately. Leave enough
        # whole-second deadline headroom for process scheduling on busy CI.
        LOGIN_SOUND_WAIT_SECS="10",
        SOUND_FILE=str(SOUND),
        LOGIN_SOUND_PREFS=str(PREFS),
        WAIT_SHELL_SECS="10",
        NETWORK_WAIT_SECS="0",
        REFRESH_DETECT_WINDOW_SECS="0",
        WAIT_AUDIO_SECS="10",
        SHELL_POLL_SECS="0.01",
        SCRIPT_LOCK_FILE=str(run_dir / "hypr-ready-sound.lock"),
        USB_REFRESH_LOCK_FILE=str(root / "inactive-refresh"),
        SUBMAP_STATE_HELPER=str(root / "no-submap-helper"),
        QUICKSHELL_MANAGER=str(root / "no-manager"),
        EVENTS=str(events),
        PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))

    def setpref(key, value):
        subprocess.run(["bash", str(PREFS), "set", key, value],
                       env=env, check=True, timeout=3)

    def launch(path, **overrides):
        return subprocess.run(["bash", str(path)], env=dict(env, **overrides),
                              capture_output=True, text=True, timeout=30)

    def count():
        return len(events.read_text().splitlines())

    # Both compositors must respect the same login mute immediately.
    setpref("login", "false")
    assert launch(SWAY).returncode == 0
    assert launch(UMBRIEL, XDG_CURRENT_DESKTOP="Umbriel", SWAYSOCK="").returncode == 0
    assert launch(HYPR).returncode == 0
    assert count() == 0

    # Master screenshot mute is not a master login mute.
    setpref("login", "true")
    setpref("enabled", "false")
    assert launch(SWAY).returncode == 0
    assert count() == 1
    assert launch(UMBRIEL, XDG_CURRENT_DESKTOP="Umbriel", SWAYSOCK="").returncode == 0
    assert count() == 2
    assert launch(HYPR).returncode == 0
    assert count() == 3
    assert events.read_text().splitlines() == [expected, expected, expected]

    # On repeated simultaneous startup attempts the Sway lock prevents
    # playing the iconic MP3 twice, without preventing compositor startup.
    events.write_text("")
    delayed = dict(env, AUDIO_DELAY="0.4")
    first = subprocess.Popen(["bash", str(SWAY)], env=delayed,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    second = subprocess.Popen(["bash", str(SWAY)], env=delayed,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for process in (first, second):
        stdout, stderr = process.communicate(timeout=5)
        assert process.returncode == 0, (stdout, stderr)
    assert events.read_text().splitlines() == [expected]

    # A selected audio file replaces (never supplements) the same stock
    # sound across all three sessions, including after its source is removed.
    custom = root / "custom startup.wav"
    with wave.open(str(custom), "wb") as audio:
        audio.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        audio.writeframes(b"\x10\x00" * 4800)
    custom_hash = hashlib.sha256(custom.read_bytes()).hexdigest()
    def session(*args):
        return subprocess.run(["bash", str(PREFS), *args], env=env, check=True,
                              capture_output=True, text=True, timeout=5)
    session("session-import", "login", str(custom))
    custom.unlink()
    events.write_text("")
    for index, (compositor, path, overrides) in enumerate((
        ("Sway", SWAY, {}),
        ("Umbriel", UMBRIEL, {"XDG_CURRENT_DESKTOP": "Umbriel", "SWAYSOCK": ""}),
        ("Hyprland", HYPR, {}),
    ), start=1):
        result = launch(path, **overrides)
        assert result.returncode == 0, (compositor, result.stdout, result.stderr)
        actual = events.read_text().splitlines()
        assert actual == [custom_hash] * index, (
            compositor, "expected custom playback hashes", [custom_hash] * index,
            "actual", actual, result.stdout, result.stderr)
    assert events.read_text().splitlines() == [custom_hash] * 3
    setpref("login", "false")
    assert launch(SWAY).returncode == 0
    assert launch(UMBRIEL, XDG_CURRENT_DESKTOP="Umbriel", SWAYSOCK="").returncode == 0
    assert launch(HYPR).returncode == 0
    assert events.read_text().splitlines() == [custom_hash] * 3
    setpref("login", "true")
    session("session-reset", "login")
    assert launch(SWAY).returncode == 0
    assert events.read_text().splitlines() == [custom_hash] * 3 + [expected]

    # Sway must be a no-op outside its own session.
    events.write_text("")
    assert launch(SWAY, XDG_CURRENT_DESKTOP="Hyprland").returncode == 0
    assert launch(UMBRIEL, XDG_CURRENT_DESKTOP="Hyprland").returncode == 0
    assert count() == 0
    # Linked shared helper must not be followed or treated as trusted code.
    core = shared / "login_sound.sh"
    external = root / "custom-user-login-sound"
    external.write_bytes(core.read_bytes())
    core.unlink()
    core.symlink_to(external)
    assert launch(SWAY).returncode == 0
    assert launch(UMBRIEL, XDG_CURRENT_DESKTOP="Umbriel", SWAYSOCK="").returncode == 0
    assert count() == 0
    assert external.read_bytes() == SHARED_LOGIN.read_bytes()
    core.unlink()
    shutil.copy2(SHARED_LOGIN, core)
    wrong = subprocess.run(["bash", str(SHARED_LOGIN), "other"], env=env,
                           capture_output=True, text=True, timeout=5)
    assert wrong.returncode != 0 and "Unsupported compositor" in wrong.stderr

    # Preserved old MP3 files remain playable; no implicit deletion.
    events.write_text("")
    legacy.mkdir()
    shutil.copy2(SOUND, legacy / "awtarchy-login.mp3")
    (sway_assets / "awtarchy-login.mp3").unlink()
    assert launch(SWAY).returncode == 0
    assert count() == 1
    shutil.copy2(SOUND, umbriel / "awtarchy-login.mp3")
    (umbriel_assets / "awtarchy-login.mp3").unlink()
    assert launch(UMBRIEL, XDG_CURRENT_DESKTOP="Umbriel", SWAYSOCK="").returncode == 0
    assert count() == 2
    # Linked new assets must never bypass the protection via legacy fallback.
    (umbriel_assets / "awtarchy-login.mp3").symlink_to(external)
    assert launch(UMBRIEL, XDG_CURRENT_DESKTOP="Umbriel", SWAYSOCK="").returncode == 0
    assert count() == 2

print("PASS: Shared login MP3 in Sway, Umbriel and Hyprland; native session "
      "isolation, mute, singleton playback and safe adapters")
