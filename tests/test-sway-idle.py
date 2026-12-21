#!/usr/bin/env python3
"""Sway idle policy: no session leak, no duplicate daemon, guarded lock/power."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "compositors/sway"
config = (TRIAL / "swayidle.conf").read_text()
manager_source = (TRIAL / "idle-manager.py").read_text()
script = TRIAL / "idle-action.sh"
assert "export MOZ_WAKE_LOCK_TYPE=WaylandIdleInhibit" in (TRIAL / "session.sh").read_text()
assert "export MOZ_WAKE_LOCK_TYPE=WaylandIdleInhibit" in (TRIAL / "session-launch.sh").read_text()
assert "MOZ_WAKE_LOCK_TYPE" in (TRIAL / "session.sh").read_text().split("session_environment=(", 1)[1].split(")", 1)[0]
for text in ("timeout 180", "timeout 240", "timeout 540", "before-sleep", "after-resume"):
    assert text in config
assert "swaylock" not in config
assert "pidfd_open" in manager_source and "pidfd_send_signal" in manager_source
assert "exec_always python3 $trial/idle-manager.py start" in (TRIAL / "config").read_text()
assert "idle-manager.py" in (TRIAL / "setup.sh").read_text()
assert '$config/awtarchy/scripts/idle_inhibitor_global.sh' in ((TRIAL / "idle-action.sh").read_text())
assert '$config/awtarchy/scripts/obs_output_active.sh' in ((TRIAL / "idle-action.sh").read_text())
assert 'configHome + "/awtarchy/scripts/idle_inhibitor_global.sh"' in (ROOT / "config/quickshell/awtarchy/SystemState.qml").read_text()
assert (ROOT / "config/awtarchy/scripts/idle_inhibitor_global.sh").read_bytes() == (ROOT / "config/hypr/scripts/idle_inhibitor_global.sh").read_bytes()
bar_idle_hide = (ROOT / "config/hypr/scripts/quickshell_bar_idle_hide.sh").read_text()
assert 'INHIBITOR_SH="$CONF/awtarchy/scripts/idle_inhibitor_global.sh"' in bar_idle_hide
assert 'INHIBITOR_SH="$CONF/hypr/scripts/idle_inhibitor_global.sh"' not in bar_idle_hide
assert '".config/sway/awtarchy/scripts/idle-manager.py"' in (TRIAL / "sync.py").read_text()

with tempfile.TemporaryDirectory(prefix="awtarchy-idle-test-") as tmp:
    home = Path(tmp)
    output = home / "events"
    output.touch()
    journal = home / "journal"
    flip = home / "flip"
    lock = home / "lock.sh"
    inhibitor = home / "inhibitor.sh"
    obs = home / "obs.sh"
    media_guard = home / "media_guard.py"
    media_guard.write_text("import sys\nsys.exit(1)\n")
    ai_guard = home / "ai_guard.py"
    ai_guard.write_text(
        'import os, sys\n'
        'rc = int(os.environ.get("IDLE_TEST_AI_GUARD_RC", "1"))\n'
        'if rc == 0:\n'
        '    sys.stdout.write(os.environ.get('
        '"IDLE_TEST_AI_GUARD_REASON", "AI processing active (fixture)")'
        ' + "\\n")\n'
        'sys.exit(rc)\n')
    sway = home / "swaymsg"
    systemctl = home / "systemctl"
    lock.write_text('#!/usr/bin/env bash\n'
                    'printf "lock %s\\n" "$*" >> "$AWTARCHY_TEST_EVENTS"\n'
                    '[[ -z "${AWTARCHY_TEST_FLIP_ON_LOCK:-}" ]] || touch "$AWTARCHY_TEST_FLIP_FILE"\n'
                    '[[ "$AWTARCHY_TEST_LOCK_FAIL" != 1 ]]\n')
    inhibitor.write_text('#!/usr/bin/env bash\n'
                         'case "${1:-}" in\n'
                         '  guard-state)\n'
                         '    [[ "${AWTARCHY_TEST_INHIBITOR_UNAVAILABLE:-0}" != 1 ]] || { printf "unavailable\\n"; exit 3; }\n'
                         '    if [[ "$AWTARCHY_TEST_INHIBITOR" == 1 || -e "${AWTARCHY_TEST_FLIP_FILE:-/nonexistent-awtarchy-flip}" ]]; then\n'
                         '      printf "keep-awake\\n"\n'
                         '    else\n'
                         '      printf "off\\n"\n'
                         '    fi\n'
                         '    exit 0\n'
                         '    ;;\n'
                         'esac\n'
                         '[[ "$AWTARCHY_TEST_INHIBITOR" == 1 ]]\n')
    obs.write_text('#!/usr/bin/env bash\n'
                   '[[ "$AWTARCHY_TEST_OBS" == 1 ]]\n')
    sway.write_text('#!/usr/bin/env bash\n'
                    'printf "sway %s\\n" "$*" >> "$AWTARCHY_TEST_EVENTS"\n'
                    'printf \'[{"success":true}]\\n\'\n')
    systemctl.write_text('#!/usr/bin/env bash\n'
                         'printf "systemctl %s\\n" "$*" >> "$AWTARCHY_TEST_EVENTS"\n')
    systemd_cat = home / "systemd-cat"
    systemd_cat.write_text('#!/usr/bin/env bash\n'
                           'printf "%s\\n" "$(cat)" >> "${AWTARCHY_TEST_JOURNAL:?}"\n')
    for item in (lock, inhibitor, obs, sway, systemctl, systemd_cat):
        item.chmod(0o755)
    env = dict(os.environ, XDG_CURRENT_DESKTOP="sway",
               PATH=str(home) + os.pathsep + os.environ.get("PATH", ""),
               SWAYSOCK=str(home / "sway.sock"), WAYLAND_DISPLAY="wayland-1",
               AWTARCHY_SWAY_LOCK_SCRIPT=str(lock),
               AWTARCHY_SWAY_INHIBITOR_SCRIPT=str(inhibitor),
               AWTARCHY_SWAY_OBS_SCRIPT=str(obs),
               AWTARCHY_SWAY_MEDIA_GUARD=str(media_guard),
               AWTARCHY_SWAY_AI_GUARD=str(ai_guard),
               AWTARCHY_SWAY_SWAYMSG=str(sway),
               AWTARCHY_SWAY_SYSTEMCTL=str(systemctl),
               AWTARCHY_TEST_EVENTS=str(output), AWTARCHY_TEST_LOCK_FAIL="0",
               AWTARCHY_TEST_INHIBITOR="0", AWTARCHY_TEST_OBS="0",
               AWTARCHY_TEST_INHIBITOR_UNAVAILABLE="0",
               IDLE_TEST_AI_GUARD_RC="1",
               AWTARCHY_TEST_FLIP_ON_LOCK="",
               AWTARCHY_TEST_FLIP_FILE=str(flip),
               AWTARCHY_TEST_JOURNAL=str(journal))
    def call(action, **switches):
        output.write_text("")
        journal.write_text("")
        flip.unlink(missing_ok=True)
        return subprocess.run(["bash", str(script), action],
                              env=dict(env, **switches), capture_output=True,
                              text=True, timeout=5)

    result = call("dpms-off")
    assert result.returncode == 0, result.stderr
    assert output.read_text().splitlines() == [
        "lock lock", "sway -r -t command output * power off"]
    result = call("suspend")
    assert result.returncode == 0, result.stderr
    assert output.read_text().splitlines() == [
        "lock lock", "systemctl --no-block suspend"]
    result = call("dpms-off", AWTARCHY_TEST_LOCK_FAIL="1")
    assert result.returncode != 0
    assert output.read_text().splitlines() == ["lock lock"]
    result = call("suspend", AWTARCHY_TEST_LOCK_FAIL="1")
    assert result.returncode != 0
    assert output.read_text().splitlines() == ["lock lock"]
    for key in ("AWTARCHY_TEST_INHIBITOR", "AWTARCHY_TEST_OBS"):
        for action in ("dpms-off", "suspend"):
            result = call(action, **{key: "1"})
            assert result.returncode == 0
            assert output.read_text() == "", key
    result = call("pre-sleep", AWTARCHY_TEST_INHIBITOR="1")
    assert result.returncode == 0
    assert output.read_text() == "lock lock\n"
    result = call("resume", AWTARCHY_TEST_INHIBITOR="1")
    assert result.returncode == 0
    assert output.read_text() == "sway -r -t command output * power on\n"

    # Hardening: automatic suspend fails closed when the inhibitor state
    # cannot be verified; an unverifiable check is never treated as "off".
    result = call("suspend", AWTARCHY_TEST_INHIBITOR_UNAVAILABLE="1")
    assert result.returncode == 0 and "deferred" in result.stdout
    assert "state unavailable" in result.stdout
    assert output.read_text() == ""
    assert "state=unavailable" in journal.read_text()

    # Hardening: a missing inhibitor backend is unverifiable, not intentionally off.
    result = call("suspend", AWTARCHY_SWAY_INHIBITOR_SCRIPT=str(home / "missing.sh"))
    assert result.returncode == 0 and "deferred" in result.stdout
    assert "state unavailable" in result.stdout
    assert output.read_text() == ""

    # Hardening: the inhibitor becoming active during the secure-lock step
    # aborts the suspend before systemctl is ever reached.
    result = call("suspend", AWTARCHY_TEST_FLIP_ON_LOCK="1")
    assert result.returncode == 0 and "aborted after lock" in result.stdout
    assert output.read_text().splitlines() == ["lock lock"]
    assert "aborted after lock" in journal.read_text()

    # Hardening: a confirmed-off suspend proceeds and is journaled, and the
    # lock action leaves the inhibitor state untouched while deferring.
    journal.write_text("")
    result = call("suspend")
    assert result.returncode == 0
    assert "requesting system suspend" in journal.read_text()
    result = call("lock", AWTARCHY_TEST_INHIBITOR="1")
    assert result.returncode == 0 and "deferred" in result.stdout
    assert output.read_text() == ""

    # Issue #80: the suspend-only AI activity guard defers automatic suspend
    # while local inference is processing, fails closed on a probe error, and
    # never affects display power-off or session lock.
    result = call("suspend", IDLE_TEST_AI_GUARD_RC="0")
    assert result.returncode == 0, result.stderr
    assert "deferred" in result.stdout and "AI sleep guard" in result.stdout
    assert "AI processing active (fixture)" in result.stdout
    assert output.read_text() == ""
    assert "AI sleep guard: AI processing active (fixture)" in journal.read_text()

    # Display power-off is independent of AI work (guard_reason has no AI term).
    result = call("dpms-off", IDLE_TEST_AI_GUARD_RC="0")
    assert result.returncode == 0, result.stderr
    assert output.read_text().splitlines() == [
        "lock lock", "sway -r -t command output * power off"]

    # Session lock is likewise independent of AI work.
    result = call("lock", IDLE_TEST_AI_GUARD_RC="0")
    assert result.returncode == 0, result.stderr
    assert output.read_text() == "lock lock\n"

    # A probe error fails closed: suspend stays deferred, never cleared.
    result = call("suspend", IDLE_TEST_AI_GUARD_RC="2")
    assert result.returncode == 0, result.stderr
    assert "deferred" in result.stdout
    assert "AI sleep guard unavailable" in result.stdout
    assert output.read_text() == ""

    # An unstaged guard (older install) leaves the normal suspend policy intact.
    result = call("suspend",
                  AWTARCHY_SWAY_AI_GUARD=str(home / "missing-ai-guard.py"))
    assert result.returncode == 0, result.stderr
    assert output.read_text().splitlines() == [
        "lock lock", "systemctl --no-block suspend"]

    spec = importlib.util.spec_from_file_location("sway_idle_manager",
                                                 TRIAL / "idle-manager.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    trial = home / "config/sway/awtarchy/scripts"
    trial.mkdir(parents=True)
    direct = trial.parent / "config/config"
    direct.parent.mkdir()
    direct.write_text("Sway trial\n")
    (trial / "swayidle.conf").write_text(config)
    runtime = home / "runtime"
    runtime.mkdir(mode=0o700)
    env2 = dict(env, XDG_CONFIG_HOME=str(home / "config"),
                XDG_RUNTIME_DIR=str(runtime),
                XDG_CACHE_HOME=str(home / "cache"))
    with patch.object(module, "TRIAL", trial), \
         patch.object(module, "CONFIG", trial / "swayidle.conf"), \
         patch.object(module.subprocess, "run",
                      return_value=SimpleNamespace(returncode=0,
                          stdout=json.dumps({"loaded_config_file_name":
                                             str(direct)}))), \
         patch.object(module.shutil, "which", return_value="/usr/bin/swayidle"), \
         patch.object(module, "start_marker", return_value=("S", "123")), \
         patch.object(module, "verified",
                      side_effect=lambda info, *args:
                          isinstance(info, dict) and info.get("start") == "123"), \
         patch.object(module, "stop_exact") as stop, \
         patch.object(module.time, "sleep"), \
         patch.dict(os.environ, env2):
        child = SimpleNamespace(pid=21132, poll=lambda: None,
                                terminate=lambda: None)
        with patch.object(module.subprocess, "Popen", return_value=child) as spawn:
            assert module.main("start") == 0
            assert spawn.call_count == 1
            assert module.main("start") == 0
            assert spawn.call_count == 1, "Duplicate swayidle spawned"
            assert module.main("status") == 0
            (trial / "swayidle.conf").write_text(config + "\n# altered\n")
            assert module.main("start") == 0
            assert spawn.call_count == 2
            assert stop.call_count == 1
        native = trial.parent.parent / "config"
        native.write_text("# Stock entrypoint\ninclude awtarchy/config/config\n")
        with patch.object(module.subprocess, "run", return_value=SimpleNamespace(
                returncode=0, stdout=json.dumps({"loaded_config_file_name": str(native)}))):
            module.session_identity()
            native.write_text("include personal-config\n")
            try:
                module.session_identity()
            except ValueError:
                pass
            else:
                raise AssertionError("Foreign native Sway config accepted")
        with patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": "Hyprland"}):
            try:
                module.session_identity()
            except ValueError:
                pass
            else:
                raise AssertionError("Hyprland session allowed to start Sway idle")

print("PASS: Sway idle lock, DPMS, guarded suspend, inhibitors and managed daemon")
