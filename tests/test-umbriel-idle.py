#!/usr/bin/env python3
"""Offline Umbriel idle guards and secure-suspend integration contract."""
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
UMB = ROOT / "compositors/umbriel"
ACTION = UMB / "idle-action.sh"
POLICY = (UMB / "swayidle.conf").read_text()
MANAGER = (UMB / "idle-manager.py").read_text()
SYNC = (UMB / "sync.py").read_text()
SESSION = (UMB / "session.sh").read_text()
assert tomllib.loads((UMB / "config.toml").read_text())["environment"]["MOZ_WAKE_LOCK_TYPE"] == "WaylandIdleInhibit"
assert "export MOZ_WAKE_LOCK_TYPE=WaylandIdleInhibit" in SESSION
assert '$config/awtarchy/scripts/idle_inhibitor_global.sh' in ((UMB / "idle-action.sh").read_text())
assert '$config/awtarchy/scripts/obs_output_active.sh' in ((UMB / "idle-action.sh").read_text())
assert 'configHome + "/awtarchy/scripts/idle_inhibitor_global.sh"' in (ROOT / "config/quickshell/awtarchy/SystemState.qml").read_text()
assert (ROOT / "config/awtarchy/scripts/idle_inhibitor_global.sh").read_bytes() == (ROOT / "config/hypr/scripts/idle_inhibitor_global.sh").read_bytes()
assert "MOZ_ENABLE_WAYLAND MOZ_WAKE_LOCK_TYPE)" in SESSION
INSTALL = (UMB / "manage.sh").read_text()
for name in ("idle-action.sh", "session.sh", "lock.sh", "lock-manager.sh"):
    subprocess.run(["bash", "-n", str(UMB / name)], check=True)
assert all(x in POLICY for x in ("timeout 180", "timeout 240", "timeout 540", "before-sleep", "umbriel/awtarchy/scripts/idle-action.sh"))
assert '"-w", "-C", str(CONFIG)' in MANAGER and 'WAYLAND_DISPLAY=' in MANAGER
assert 'idle_manager="$scripts/idle-manager.py"' in SESSION and 'python3 "$idle_manager" start' in SESSION and "swayidle" in INSTALL
for name in ("idle-action.sh", "idle-manager.py", "swayidle.conf"):
    assert '"' + name + '"' in SYNC

with tempfile.TemporaryDirectory(prefix="umbriel-idle-tests-") as t:
    home = Path(t)
    mock = home / "mock"
    mock.mkdir()
    log = home / "events"
    journal = home / "journal"
    flip = home / "flip"
    scripts = {
        "lock.sh": '#!/usr/bin/env bash\n'
                   'printf "lock:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n'
                   '[[ -z "${IDLE_TEST_FLIP_ON_LOCK:-}" ]] || touch "$IDLE_TEST_FLIP_FILE"\n'
                   '[[ "$IDLE_TEST_LOCK_FAIL" != 1 ]]\n',
        "inhibitor.sh": '#!/usr/bin/env bash\n'
                        'case "${1:-}" in\n'
                        '  guard-state)\n'
                        '    [[ "${IDLE_TEST_INHIBIT_UNAVAILABLE:-0}" != 1 ]] || { printf "unavailable\\n"; exit 3; }\n'
                        '    if [[ "$IDLE_TEST_MANUAL" == 1 || -e "${IDLE_TEST_FLIP_FILE:-/nonexistent-awtarchy-flip}" ]]; then\n'
                        '      printf "keep-awake\\n"\n'
                        '    else\n'
                        '      printf "off\\n"\n'
                        '    fi\n'
                        '    exit 0\n'
                        '    ;;\n'
                        'esac\n'
                        '[[ "$IDLE_TEST_MANUAL" == 1 ]]\n',
        "obs.sh": '#!/usr/bin/env bash\n[[ "$IDLE_TEST_OBS" == 1 ]]\n',
        "umbriel": '#!/usr/bin/env bash\nprintf "umbriel:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n',
        "systemctl": '#!/usr/bin/env bash\nprintf "systemctl:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n',
        "systemd-inhibit": '#!/usr/bin/env bash\nif [[ "$IDLE_TEST_TEAMS" == 1 ]]; then printf "Microsoft Teams\n"; fi\n',
        "systemd-cat": '#!/usr/bin/env bash\nprintf "%s\\n" "$(cat)" >>"${IDLE_TEST_JOURNAL:?}"\n',
    }
    for name, content in scripts.items():
        path = mock / name
        path.write_text(content)
        path.chmod(0o755)
    media_guard = mock / "media_guard.py"
    media_guard.write_text("import sys\nsys.exit(1)\n")
    ai_guard = mock / "ai_guard.py"
    ai_guard.write_text(
        'import os, sys\n'
        'rc = int(os.environ.get("IDLE_TEST_AI_GUARD_RC", "1"))\n'
        'if rc == 0:\n'
        '    sys.stdout.write(os.environ.get('
        '"IDLE_TEST_AI_GUARD_REASON", "AI processing active (fixture)")'
        ' + "\\n")\n'
        'sys.exit(rc)\n')
    env = dict(os.environ)
    env.update(
        HOME=str(home), PATH=str(mock) + os.pathsep + env.get("PATH", ""),
        IDLE_TEST_LOG=str(log), XDG_CURRENT_DESKTOP="Umbriel",
        WAYLAND_DISPLAY="wayland-test", IDLE_TEST_LOCK_FAIL="0",
        IDLE_TEST_MANUAL="0", IDLE_TEST_OBS="0", IDLE_TEST_TEAMS="0",
        IDLE_TEST_INHIBIT_UNAVAILABLE="0", IDLE_TEST_FLIP_ON_LOCK="",
        IDLE_TEST_FLIP_FILE=str(flip), IDLE_TEST_JOURNAL=str(journal),
        IDLE_TEST_AI_GUARD_RC="1",
        AWTARCHY_UMBRIEL_LOCK_SCRIPT=str(mock / "lock.sh"),
        AWTARCHY_UMBRIEL_INHIBITOR_SCRIPT=str(mock / "inhibitor.sh"),
        AWTARCHY_UMBRIEL_OBS_SCRIPT=str(mock / "obs.sh"),
        AWTARCHY_UMBRIEL_MEDIA_GUARD=str(media_guard),
        AWTARCHY_UMBRIEL_AI_GUARD=str(ai_guard),
        AWTARCHY_UMBRIEL_BIN=str(mock / "umbriel"),
        AWTARCHY_UMBRIEL_SYSTEMCTL=str(mock / "systemctl")
    )
    def run(action, extra=None):
        log.write_text("")
        journal.write_text("")
        flip.unlink(missing_ok=True)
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
                   {"IDLE_TEST_TEAMS": "1"}):
        for action in ("suspend", "dpms-off", "lock"):
            result = run(action, reason)
            assert result.returncode == 0 and "deferred" in result.stdout
            assert log.read_text() == "", (action, reason)
    for action in ("suspend", "dpms-off", "pre-sleep"):
        result = run(action, {"IDLE_TEST_LOCK_FAIL": "1"})
        assert result.returncode != 0, action
        assert log.read_text().splitlines() == ["lock:lock"], action
    result = run("suspend", {"XDG_CURRENT_DESKTOP": "Hyprland"})
    assert result.returncode != 0 and log.read_text() == ""

    # Hardening: automatic suspend fails closed when the inhibitor state
    # cannot be verified; an unverifiable check is never treated as "off".
    result = run("suspend", {"IDLE_TEST_INHIBIT_UNAVAILABLE": "1"})
    assert result.returncode == 0 and "deferred" in result.stdout
    assert "state unavailable" in result.stdout
    assert log.read_text() == ""
    assert "state=unavailable" in journal.read_text()

    # Hardening: a missing inhibitor backend is unverifiable, not intentionally off.
    result = run("suspend", {"AWTARCHY_UMBRIEL_INHIBITOR_SCRIPT": str(mock / "missing-inhibitor.sh")})
    assert result.returncode == 0 and "deferred" in result.stdout
    assert "state unavailable" in result.stdout
    assert log.read_text() == ""

    # Hardening: the inhibitor becoming active during the secure-lock step
    # aborts the suspend before systemctl is ever reached.
    result = run("suspend", {"IDLE_TEST_FLIP_ON_LOCK": "1"})
    assert result.returncode == 0 and "aborted after lock" in result.stdout
    assert log.read_text().splitlines() == ["lock:lock"]
    assert "aborted after lock" in journal.read_text()

    # Hardening: a confirmed-off suspend proceeds and is journaled, and the
    # lock action leaves the inhibitor state untouched while deferring.
    result = run("suspend")
    assert result.returncode == 0
    assert "requesting system suspend" in journal.read_text()
    result = run("lock", {"IDLE_TEST_MANUAL": "1"})
    assert result.returncode == 0 and "deferred" in result.stdout
    assert log.read_text() == ""

    # Issue #80: the suspend-only AI activity guard defers automatic suspend
    # while local inference is processing, fails closed on a probe error, and
    # never affects display power-off or session lock.
    result = run("suspend", {"IDLE_TEST_AI_GUARD_RC": "0"})
    assert result.returncode == 0, result.stderr
    assert "deferred" in result.stdout and "AI sleep guard" in result.stdout
    assert "AI processing active (fixture)" in result.stdout
    assert log.read_text() == ""
    assert "AI sleep guard: AI processing active (fixture)" in journal.read_text()

    # Display power-off and session lock are independent of AI work.
    result = run("dpms-off", {"IDLE_TEST_AI_GUARD_RC": "0"})
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == ["lock:lock", "umbriel:msg dpms-off"]
    result = run("lock", {"IDLE_TEST_AI_GUARD_RC": "0"})
    assert result.returncode == 0, result.stderr
    assert log.read_text() == "lock:lock\n"

    # A probe error fails closed: suspend stays deferred, never cleared.
    result = run("suspend", {"IDLE_TEST_AI_GUARD_RC": "2"})
    assert result.returncode == 0, result.stderr
    assert "deferred" in result.stdout
    assert "AI sleep guard unavailable" in result.stdout
    assert log.read_text() == ""

    # An unstaged guard (older install) leaves the normal suspend policy intact.
    result = run("suspend", {"AWTARCHY_UMBRIEL_AI_GUARD": str(mock / "missing-ai-guard.py")})
    assert result.returncode == 0, result.stderr
    assert log.read_text().splitlines() == ["lock:lock", "systemctl:--no-block suspend"]

print("PASS: Umbriel idle/session startup, inhibitors, secure lock, DPMS, suspend safety")
