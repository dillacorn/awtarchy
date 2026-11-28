#!/usr/bin/env python3
"""Screenshot sound preferences: shared state, per-shortcut muting and PCM identity."""
import hashlib
import json
import os
import stat
from pathlib import Path
import subprocess
import tempfile
import time
import tomllib
import wave

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "config/awtarchy/scripts/screenshot_sound.sh"
LEGACY = ROOT / "config/hypr/scripts/screenshot_sound.sh"
SWAY_SETUP = ROOT / "compositors/sway/setup.sh"
SWAY_SYNC = ROOT / "compositors/sway/sync.py"
HYPR_AREA = ROOT / "config/hypr/scripts/screenshot_area.sh"
HYPR_FULL = ROOT / "config/hypr/scripts/screenshot_fullscreen.sh"
EXPECTED_HASH = "baaa25535f97d7d3d870c0f7daa1d59d7e225b42cc6bb8945f5a87285bfa692c"

assert "screenshot_sound.sh" in SWAY_SETUP.read_text()
assert "screenshot_sound.sh" in SWAY_SYNC.read_text()
# Hyprland launches these scripts directly from keybinds/autostart.
# Preserve executable mode when changing only their content.
for executable in (
    ROOT / "config/hypr/scripts/screenshot_area.sh",
    ROOT / "config/hypr/scripts/screenshot_fullscreen.sh",
    ROOT / "config/hypr/scripts/quickshell_ready_sound.sh",
):
    assert executable.stat().st_mode & stat.S_IXUSR, executable
assert "play satty 9>&-" in HYPR_AREA.read_text()
assert "play satty 9>&-" in HYPR_FULL.read_text()
assert "ScreenshotSoundSettings" in (
    ROOT / "config/quickshell/awtarchy/QuickSettings.qml").read_text()
sound_qml = (ROOT / "config/quickshell/awtarchy/ScreenshotSoundSettings.qml").read_text()
assert '"/awtarchy/scripts/screenshot_sound.sh"' in sound_qml
assert "/sway/awtarchy-trial/" not in sound_qml
assert '/hypr/scripts/screenshot_sound.sh' not in sound_qml

# Sound settings alter stock-managed paths. Keep updater migration history
# aligned so personalized older copies remain protected on release/update.
history = (ROOT / "local/share/awtarchy/quickshell-managed-history.sha256").read_text()
for source in (
    ROOT / "config/quickshell/awtarchy/QuickSettings.qml",
    ROOT / "config/quickshell/awtarchy/ScreenshotSoundSettings.qml",
    ROOT / "config/hypr/scripts/quickshell_ready_sound.sh",
):
    installed = ".config/" + source.relative_to(ROOT / "config").as_posix()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert digest + "\t" + installed in history.splitlines(), installed


with tempfile.TemporaryDirectory(prefix="screenshot-sound-contract-") as temp:
    root = Path(temp)
    home = root / "home"
    home.mkdir()
    state = root / "state"
    tools = root / "bin"
    tools.mkdir()
    events = root / "events"
    events.touch()
    pw_mock = tools / "pw-play"
    pw_mock.write_text(r"""#!/usr/bin/env bash
set -euo pipefail
[[ "$*" == "--raw --format=s16 --rate=48000 --channels=1 --volume=0.15 --latency=20ms -" ]] || exit 9
hash="$(python3 -c 'import hashlib,sys; data=sys.stdin.buffer.read(); print(len(data), hashlib.sha256(data).hexdigest())')"
printf '%s\n' "$hash" >>"$EVENTS"
""")
    pw_mock.chmod(0o755)
    config_dir = home / ".config"
    shared_dir = config_dir / "awtarchy/scripts"
    shared_dir.mkdir(parents=True)
    (shared_dir / "screenshot_sound.sh").write_bytes(HELPER.read_bytes())
    legacy_dir = config_dir / "hypr/scripts"
    legacy_dir.mkdir(parents=True)
    legacy = legacy_dir / "screenshot_sound.sh"
    legacy.write_bytes(LEGACY.read_bytes())
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config_dir), XDG_STATE_HOME=str(state),
               PATH=str(tools) + os.pathsep + os.environ.get("PATH", ""),
               EVENTS=str(events))

    def run(*args, check=True):
        return subprocess.run(["bash", str(HELPER), *args], env=env, text=True,
                              capture_output=True, timeout=6, check=check)

    def config():
        return json.loads(run("get").stdout)

    # Legacy compositor-local callers route to exactly the same shared state.
    legacy_status = subprocess.run(["bash", str(legacy), "get"], env=env,
                                   capture_output=True, text=True, timeout=6, check=True)
    assert json.loads(legacy_status.stdout) == config()

    def count():
        return len(events.read_text().splitlines())

    def expect_sound(mode, enabled=True):
        before = count()
        result = run("play", mode)
        assert result.returncode == 0
        for _ in range(80):
            if count() > before:
                break
            time.sleep(0.05)
        assert count() == before + int(enabled), (mode, enabled, events.read_text())
        if enabled:
            assert events.read_text().splitlines()[-1] == "17280 " + EXPECTED_HASH

    # Absent state defaults on and never creates a state file during capture.
    assert config() == dict(enabled=True, login=True, direct=True, satty=True, print=True)
    assert run("is-enabled", "login").returncode == 0
    assert not state.exists()
    expect_sound("direct")
    expect_sound("satty")
    expect_sound("print")
    assert not state.exists()

    run("set", "login", "false")
    assert config()["login"] is False
    assert run("is-enabled", "login", check=False).returncode == 1
    # Muting login must not mute screenshot capture sounds.
    expect_sound("direct")
    run("set", "login", "true")
    assert run("is-enabled", "login").returncode == 0

    run("set", "satty", "false")
    assert config()["satty"] is False
    assert config()["direct"] is True
    assert config()["print"] is True
    cfg_file = state / "awtarchy" / "screenshot-sound.conf"
    assert cfg_file.is_file()
    assert cfg_file.stat().st_mode & 0o777 == 0o600
    expect_sound("satty", False)
    expect_sound("print")
    expect_sound("direct")

    run("set", "print", "false")
    expect_sound("print", False)
    expect_sound("direct")
    saved_choices = config()
    run("set", "enabled", "false")
    assert config() == dict(saved_choices, enabled=False)
    for mode in ("direct", "satty", "print"):
        expect_sound(mode, False)
    run("set", "enabled", "true")
    assert config() == saved_choices
    assert config() == dict(enabled=True, login=True, direct=True, satty=False, print=False)
    expect_sound("direct")
    expect_sound("satty", False)
    expect_sound("print", False)

    # Reject malformed settings commands and avoid changing saved state.
    before = cfg_file.read_bytes()
    for args in [("set", "direct", "yes"), ("set", "unexpected", "true"),
                 ("play", "unknown"), ("is-enabled", "direct"), ("get", "extra")]:
        assert run(*args, check=False).returncode != 0
        assert cfg_file.read_bytes() == before

    # Backwards-compatible upgrade from earlier screenshot-only settings.
    cfg_file.write_text("enabled=false\ndirect=true\nsatty=false\nprint=true\n")
    assert config() == dict(enabled=False, login=True, direct=True, satty=False, print=True)
    run("set", "login", "false")
    assert config()["login"] is False

    # No symlink following: reject linked settings instead of mutating targets.
    cfg_file.unlink()
    other = root / "unrelated"
    other.write_text("private\n")
    cfg_file.symlink_to(other)
    assert run("set", "enabled", "false", check=False).returncode != 0
    assert other.read_text() == "private\n"
    assert run("get", check=False).returncode != 0
    expect_sound("direct", False)

print("PASS: Shared login and screenshot audio, independent persistent toggles, "
      "exact selected capture audio, compatibility and linked-state rejection")


# Session sound preferences do not migrate, overwrite, or depend on the
# original screenshot preference file.
with tempfile.TemporaryDirectory(prefix="session-sound-contract-") as temp:
    root = Path(temp)
    home = root / "home"
    home.mkdir()
    state = root / "state"
    tools = root / "bin"
    tools.mkdir()
    events = root / "events"
    events.touch()
    player = tools / "pw-play"
    player.write_text("""#!/usr/bin/env python3
import hashlib, os, sys
from pathlib import Path
if os.environ.get("FAIL_AUDIO"):
    sys.exit(2)
data = sys.stdin.buffer.read() if sys.argv[-1] == "-" else Path(sys.argv[-1]).read_bytes()
with open(os.environ["EVENTS"], "a") as out:
    out.write(str(len(data)) + " " + hashlib.sha256(data).hexdigest() + "\\n")
""")
    player.chmod(0o755)
    picker = tools / "zenity"
    picker.write_text('#!/usr/bin/env bash\nexit 1\n')
    picker.chmod(0o755)
    env = dict(os.environ, HOME=str(home), XDG_STATE_HOME=str(state),
               PATH=str(tools) + os.pathsep + os.environ.get("PATH", ""),
               EVENTS=str(events))
    directory = state / "awtarchy/session-sounds"

    def command(*args, success=True, **overrides):
        result = subprocess.run(["bash", str(HELPER), *args], env=dict(env, **overrides),
                                capture_output=True, text=True, timeout=8)
        assert (result.returncode == 0) == success, (args, result.stdout, result.stderr)
        return result

    def status():
        return json.loads(command("session-get").stdout)

    def played():
        return events.read_text().splitlines()

    def write_wave(path, seconds=0.1, sample=b"\x01\x00"):
        with wave.open(str(path), "wb") as audio:
            audio.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            audio.writeframes(sample * int(seconds * 48000))

    assert status() == dict(lock=True, unlock=True,
                            custom=dict(login=False, lock=False, unlock=False))
    assert not state.exists()
    command("session-play", "lock")
    command("session-play", "unlock")
    assert len(played()) == 2
    assert played()[0].startswith("19200 ") and played()[1].startswith("19200 ")
    assert played()[0] != played()[1]
    assert not state.exists()
    command("session-set", "lock", "false")
    command("session-set", "unlock", "false")
    command("session-play", "lock")
    command("session-play", "unlock")
    assert len(played()) == 2
    command("session-preview", "lock")
    command("session-preview", "unlock")
    assert played()[2:] == played()[:2]
    assert status()["lock"] is False and status()["unlock"] is False

    command("set", "login", "false")
    command("set", "enabled", "false")
    old_prefs = (state / "awtarchy/screenshot-sound.conf").read_bytes()
    command("session-set", "lock", "true")
    assert status()["lock"] and not status()["unlock"]
    before = len(played())
    command("session-play", "lock")
    command("session-play", "unlock")
    assert len(played()) == before + 1
    command("session-set", "unlock", "true")
    command("session-set", "lock", "false")
    command("session-play", "lock")
    command("session-play", "unlock")
    assert len(played()) == before + 2
    assert (state / "awtarchy/screenshot-sound.conf").read_bytes() == old_prefs

    selected = root / "custom sound.wav"
    write_wave(selected)
    original = selected.read_bytes()
    command("session-import", "unlock", str(selected))
    saved = directory / "unlock.wav"
    assert saved.read_bytes() == original
    assert saved.stat().st_mode & 0o777 == 0o600
    assert status()["custom"]["unlock"]
    selected.unlink()
    command("session-play", "unlock")
    assert played()[-1] == str(len(original)) + " " + hashlib.sha256(original).hexdigest()

    # Bad files, over-duration files, symlinks, FIFOs, cancellation, and an
    # unavailable player must not replace or lose an existing selection.
    broken = root / "broken.wav"
    broken.write_bytes(original[:-8])
    lengthy = root / "long.wav"
    write_wave(lengthy, seconds=6)
    linked = root / "linked.wav"
    linked.symlink_to(saved)
    fifo = root / "fifo.wav"
    os.mkfifo(fifo)
    for path in (broken, lengthy, linked, fifo):
        command("session-import", "unlock", str(path), success=False)
        assert saved.read_bytes() == original
    command("session-choose", "unlock")
    assert saved.read_bytes() == original
    command("session-preview", "unlock", success=False, FAIL_AUDIO="1")
    assert saved.read_bytes() == original

    replacement = root / "replacement.wav"
    write_wave(replacement, sample=b"\x02\x00")
    command("session-import", "unlock", str(replacement))
    assert saved.read_bytes() == replacement.read_bytes()
    command("session-reset", "unlock")
    assert not saved.exists() and not status()["custom"]["unlock"]
    assert status()["unlock"]
    command("session-play", "unlock")
    assert played()[-1] == played()[1]

    # Preferences and imported files cannot redirect writes through symlinks.
    external = root / "external"
    external.write_text("untouched")
    saved.symlink_to(external)
    command("session-import", "unlock", str(replacement), success=False)
    command("session-reset", "unlock", success=False)
    assert external.read_text() == "untouched"
    saved.unlink()
    pref_file = directory / "preferences.json"
    pref_file.unlink()
    pref_file.symlink_to(external)
    command("session-set", "lock", "true", success=False)
    command("session-play", "unlock", success=False)
    assert external.read_text() == "untouched"
    assert (state / "awtarchy/screenshot-sound.conf").read_bytes() == old_prefs

# The shared lock root alone emits effects. Successful PAM authentication is
# distinct from stopTest; unlock must wait for the actual secure-state change.
lock_root = (ROOT / "config/quickshell/awtarchy-lock/shell.qml").read_text()
auth = lock_root.split("onAuthenticated: {", 1)[1].split("WlSessionLock {", 1)[0]
secure = lock_root.split("onSecureChanged: {", 1)[1].split("IpcHandler {", 1)[0]
stop_test = lock_root.split("function stopTest(): bool {", 1)[1].split("Timer {", 1)[0]
assert "root.authenticatedUnlock = true;" in auth
assert "root.playSessionSound" not in auth
assert "root.authenticatedUnlock" not in stop_test
assert "root.secureObserved = true;" in secure
assert "root.maybePlayLockSound();" in secure
assert "Qt.callLater(() => root.maybePlayUnlockSound());" in secure
assert "root.playSessionSound" not in secure
unlock = lock_root.split("function maybePlayUnlockSound() {", 1)[1].split(
    "function playSessionSound", 1)[0]
assert "!root.authenticatedUnlock || !root.secureObserved" in unlock
assert "sessionLock.locked || sessionLock.secure || root.unlockSoundEmitted" in unlock
# Match the actual lock-sound flag, not the substring in unlockSoundEmitted.
assert "root.lockSoundEmitted" not in unlock
assert unlock.count('root.playSessionSound("unlock")') == 1
fade = lock_root.split("id: unlockFadeTimer", 1)[1].split("Timer {", 1)[0]
assert fade.index("sessionLock.locked = false;") < fade.index("root.maybePlayUnlockSound();")
entry = lock_root.split("function maybePlayLockSound() {", 1)[1].split(
    "function maybePlayUnlockSound", 1)[0]
assert "!sessionLock.secure || root.unlockRequested || root.lockSoundEmitted" in entry
assert entry.count('root.playSessionSound("lock")') == 1
assert entry.index("root.lockSoundEmitted = true;") < entry.index('root.playSessionSound("lock")')
assert "lockSoundTimer" not in lock_root and "soundReadyMonitors" not in lock_root
assert "transitionComplete" not in entry
assert 'Quickshell.execDetached(["bash", root.configHome' in lock_root
assert "session-play" not in (ROOT / "config/quickshell/awtarchy-lock/LockSurface.qml").read_text()
for action in ("session-get", "session-set", "session-import",
               "session-preview", "session-reset"):
    assert '"' + action + '"' in sound_qml
assert "onClicked: root.browseRequested(root.editEvent)" in sound_qml
quick = (ROOT / "config/quickshell/awtarchy/QuickSettings.qml").read_text()
browse = quick.split("onBrowseRequested: event => {", 1)[1].split("}", 1)[0]
assert browse.index("root.close();") < browse.index('"session-choose", event')
assert "Qt.callLater" in browse

# Master mute changes effective state only, and leaves login/session controls
# independent. The capture rows cannot mutate remembered preferences while off.
assert "return Boolean(values.enabled && values[key]);" in sound_qml
assert 'key !== "enabled" && key !== "login" && !values.enabled' in sound_qml
capture_rows = sound_qml.split('{ key: "direct", label:', 1)[1]
assert 'root.screenshotSoundEnabled(modelData.key) ? "On" : "Off"' in capture_rows
assert "active: root.loaded && root.screenshotSoundEnabled(modelData.key)" in capture_rows
assert "available: root.loaded && root.values.enabled && !reader.running && !writer.running" in capture_rows

# Exact titles keep unrelated Zenity/application windows unaffected.
picker_title = "^Choose (login|lock|unlock) sound$"
assert '"--title=Choose " + event + " sound"' in HELPER.read_text()
sway = (ROOT / "compositors/sway/config").read_text()
assert f'for_window [title="{picker_title}"] floating enable, move position center' in sway
hypr = (ROOT / "config/hypr/hyprland.lua").read_text()
assert f'local session_sound_dialog = "{picker_title}"' in hypr
assert 'match = { title = session_sound_dialog }, float = true' in hypr
assert 'match = { title = session_sound_dialog }, center = true' in hypr
umbriel = tomllib.loads((ROOT / "compositors/umbriel/config.toml").read_text())
rules = [r for r in umbriel["window_rule"] if r.get("match", {}).get("title") == picker_title]
assert len(rules) == 1 and rules[0]["default_floating"] is True
assert rules[0]["default_position"]["anchor"] == "center"
print("PASS: independent session sound state, safe import/reset, preview, lifecycle guards, master mute and floating picker rules")
