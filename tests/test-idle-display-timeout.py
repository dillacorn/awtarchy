#!/usr/bin/env python3
"""Issue #70: persistent display-timeout option for the idle inhibitor.

Covers the shared backend (persistence, status/diagnose reporting,
fail-closed defaults), the Hyprland hypridle guard, and the Sway/Umbriel
idle guards: with the option on, only the display power-off timeout may
proceed while the inhibitor blocks idle sleep. Automatic suspend and the
auto-lock action stay inhibitor-deferred, other media protections still
defer power-off, and a failed secure lock never powers displays off.

All execution is mocked; no compositor, display, or real power management
is started. Physical runtime behavior remains a separate verification tier.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
INHIBITOR = ROOT / "config/awtarchy/scripts/idle_inhibitor_global.sh"
HYPR_INHIBITOR = ROOT / "config/hypr/scripts/idle_inhibitor_global.sh"
HYPR_ACTION = ROOT / "config/hypr/scripts/hypridle_action.sh"
SWAY_ACTION = ROOT / "compositors/sway/idle-action.sh"
UMBRIEL_ACTION = ROOT / "compositors/umbriel/idle-action.sh"
SYSTEM_STATE = ROOT / "config/quickshell/awtarchy/SystemState.qml"
BAR_TOOLTIP = ROOT / "config/quickshell/awtarchy/BarTooltip.qml"
MANAGED_HISTORY = ROOT / "local/share/awtarchy/quickshell-managed-history.sha256"

# ---------------------------------------------------------------- contracts
# The Hyprland copy is a compatibility adapter and must stay byte-identical.
assert INHIBITOR.read_bytes() == HYPR_INHIBITOR.read_bytes(), \
    "shared and Hyprland idle inhibitor copies diverged"

hypr_action_text = HYPR_ACTION.read_text()
assert '[[ "$action" == "dpms-off" ]] && display_timeout_allowed' in hypr_action_text, \
    "Hyprland inhibitor block does not gate the display-timeout allowance on dpms-off"
for source in (SWAY_ACTION, UMBRIEL_ACTION):
    text = source.read_text()
    assert "other_guard_reason()" in text, f"{source} lacks the guard split"
    assert "display_timeout_allowed" in text, f"{source} lacks the display-timeout query"
    assert 'bash "$lock" lock && output_power off' in text, \
        f"{source} lost the verified-lock display power-off invariant"

state_text = SYSTEM_STATE.read_text()
for needle in ('property bool idleDisplayTimeoutAllowed: false',
               'status.displayTimeout === "on"',
               'function setIdleDisplayTimeoutAllowed(',
               '"set-display-timeout"',
               'root.idleDisplayTimeoutAllowed = false'):
    assert needle in state_text, f"SystemState.qml lacks {needle!r}"

tooltip_text = BAR_TOOLTIP.read_text()
for needle in ('text: "Allow screen timeout while idle inhibitor is on"',
               'SystemState.setIdleDisplayTimeoutAllowed(',
               'SystemState.idleDisplayTimeoutAllowed ? "On" : "Off"'):
    assert needle in tooltip_text, f"BarTooltip.qml lacks {needle!r}"

# Every changed managed file must have its current stock hash recorded.
history = MANAGED_HISTORY.read_text()
for path in (".config/awtarchy/scripts/idle_inhibitor_global.sh",
             ".config/quickshell/awtarchy/BarTooltip.qml",
             ".config/quickshell/awtarchy/SystemState.qml"):
    import hashlib
    digest = hashlib.sha256((ROOT / path.lstrip(".")).read_bytes()).hexdigest()
    assert f"{digest}\t{path}" in history, \
        f"managed history is missing the current stock hash for {path}"


def run(cmd, env, *args, timeout=15):
    return subprocess.run(["bash", str(cmd), *args], env=env,
                          capture_output=True, text=True, timeout=timeout)


# ---------------------------------------------------------------- backend
FAKE_SYSTEMD_INHIBIT = r'''#!/usr/bin/env bash
set -Eeuo pipefail
state="${AWTARCHY_TEST_INHIBITOR_STATE:?}"
if [[ ${1:-} == --list ]]; then
    if [[ -s "$state" ]]; then
        pid="$(<"$state")"
        if kill -0 "$pid" 2>/dev/null; then
            printf 'awtarchy test test %s idle Awtarchy global idle inhibitor block\n' "$pid"
        fi
    fi
    exit 0
fi
printf '%s\n' "$$" >"$state"
cleanup() { rm -f -- "$state"; }
trap 'cleanup; exit 0' TERM INT HUP
trap cleanup EXIT
while :; do /bin/sleep 1; done
'''

with tempfile.TemporaryDirectory(prefix="awtarchy-display-timeout-") as tmp:
    tmp = Path(tmp)
    home = tmp / "home"
    home.mkdir()
    fake = tmp / "systemd-inhibit"
    fake.write_text(FAKE_SYSTEMD_INHIBIT)
    fake.chmod(0o755)
    state_file = tmp / "inhibitor.state"
    backend_env = dict(os.environ,
                       HOME=str(home),
                       XDG_RUNTIME_DIR=str(tmp / "run"),
                       XDG_STATE_HOME=str(tmp / "state"),
                       AWTARCHY_IDLE_STATE_DIR=str(tmp / "state/awtarchy"),
                       AWTARCHY_IDLE_SYSTEMD_INHIBIT_BIN=str(fake),
                       AWTARCHY_TEST_INHIBITOR_STATE=str(state_file))

    def backend(*args):
        return run(INHIBITOR, backend_env, *args)

    try:
        # Missing state fails closed to the existing default behavior.
        result = backend("display-timeout")
        assert result.returncode == 0 and result.stdout.strip() == "off", result
        status = json.loads(backend("status").stdout)
        assert status["mode"] == "off" and status["displayTimeout"] == "off", status

        # Explicit opt-in persists and is reported everywhere.
        assert backend("set-display-timeout", "on").returncode == 0
        assert backend("display-timeout").stdout.strip() == "on"
        assert (tmp / "state/awtarchy/idle-display-timeout").read_text().strip() == "on"
        status = json.loads(backend("status").stdout)
        assert status["displayTimeout"] == "on", status
        assert "display_timeout=on" in backend("diagnose").stdout

        # Invalid input is rejected without changing persisted state.
        result = backend("set-display-timeout", "bogus")
        assert result.returncode == 2 and "usage" in result.stderr, result
        assert backend("display-timeout").stdout.strip() == "on"

        # Malformed persisted state fails closed to off.
        (tmp / "state/awtarchy/idle-display-timeout").write_text("garbage\n")
        assert backend("display-timeout").stdout.strip() == "off"
        backend("set-display-timeout", "on")

        # The preference is independent of the inhibitor lifecycle and modes.
        assert backend("set-mode", "keep-awake").returncode == 0
        status = json.loads(backend("status").stdout)
        assert status["mode"] == "keep-awake" and status["displayTimeout"] == "on", status
        assert backend("set-mode", "always-awake").returncode == 0
        status = json.loads(backend("status").stdout)
        assert status["mode"] == "always-awake" and status["displayTimeout"] == "on", status
        assert backend("off").returncode == 0
        status = json.loads(backend("status").stdout)
        assert status["mode"] == "off" and status["displayTimeout"] == "on", status

        # A separate state directory stays isolated.
        other = dict(backend_env,
                     AWTARCHY_IDLE_STATE_DIR=str(tmp / "other-state"))
        result = subprocess.run(["bash", str(INHIBITOR), "display-timeout"],
                                env=other, capture_output=True, text=True, timeout=15)
        assert result.stdout.strip() == "off", result
    finally:
        if state_file.exists():
            pid = int(state_file.read_text().strip())
            try:
                os.kill(pid, 15)
            except (ProcessLookupError, ValueError):
                pass


# ---------------------------------------------------------------- Hyprland
def guard_stubs(tmp, *, clients=None, teams=False):
    """Build the mocked Hyprland guard environment used below."""
    stubs = tmp / "stubs"
    stubs.mkdir(exist_ok=True)
    clients_file = tmp / "clients.json"
    clients_file.write_text(json.dumps(clients or []))
    hyprctl = stubs / "hyprctl"
    hyprctl.write_text('''#!/usr/bin/env bash
case "${1:-}" in
    clients) cat "${AWTARCHY_HYPRCTL_CLIENTS:?}" ;;
    monitors) printf '[]\\n' ;;
    activeworkspace) printf '{"id":1}\\n' ;;
    dispatch) printf 'hyprctl %s\\n' "$*" >>"${HYPRCTL_LOG:?}" ;;
    *) printf 'unexpected hyprctl: %s\\n' "$*" >&2; exit 2 ;;
esac
''')
    inhibitor = stubs / "inhibitor"
    inhibitor.write_text('''#!/usr/bin/env bash
case "${1:-}" in
    is-active) [[ "$(cat "${IDLE_TEST_INHIBITOR_ACTIVE:?}")" == 1 ]] ;;
    display-timeout)
        if [[ -f "${IDLE_TEST_DISPLAY_FILE:?}" ]]; then
            cat "${IDLE_TEST_DISPLAY_FILE}"
        else
            printf 'off\\n'
        fi
        ;;
    *) printf 'unexpected inhibitor: %s\\n' "${1:-}" >&2; exit 2 ;;
esac
''')
    lock_manager = stubs / "lock-manager"
    lock_manager.write_text('''#!/usr/bin/env bash
printf 'lock-manager %s\\n' "$*" >>"${HYPRCTL_LOG:?}"
''')
    systemd_inhibit = stubs / "systemd-inhibit"
    systemd_inhibit.write_text('''#!/usr/bin/env bash
if [[ "${AWTARCHY_TEST_TEAMS:-0}" == 1 ]]; then printf 'Microsoft Teams\\n'; fi
''')
    for item in (hyprctl, inhibitor, lock_manager, systemd_inhibit):
        item.chmod(0o755)
    obs_log = tmp / "obs.log"
    obs_log.write_text("no active outputs\n")
    return clients_file, hyprctl, inhibitor, lock_manager, systemd_inhibit, obs_log


def hyprland_case(tmp, *, inhibitor_active, display_on, action="dpms-off",
                  clients=None, teams=False, obs_recording=False):
    case = Path(tmp)
    case.mkdir(exist_ok=True)
    clients_file, hyprctl, inhibitor, lock_manager, systemd_inhibit, obs_log = \
        guard_stubs(case, clients=clients, teams=teams)
    if obs_recording:
        obs_log.write_text("==== Recording Start\n")
    active_file = case / "inhibitor-active"
    active_file.write_text("1" if inhibitor_active else "0")
    display_file = case / "display-timeout"
    if display_on:
        display_file.write_text("on\n")
    else:
        display_file.unlink(missing_ok=True)
    dispatch_log = case / "hyprctl.log"
    dispatch_log.write_text("")
    actions_log = case / "actions.log"
    actions_log.write_text("")
    env = dict(os.environ,
               HOME=str(case / "home"),
               XDG_CONFIG_HOME=str(case / "config"),
               XDG_CACHE_HOME=str(case / "cache"),
               HYPRCTL_BIN=str(hyprctl),
               INHIBITOR_SH=str(inhibitor),
               LOCK_MANAGER=str(lock_manager),
               HYPRCTL_LOG=str(dispatch_log),
               HYPRIDLE_ACTION_LOG=str(actions_log),
               PLAYERCTL_BIN=str(case / "absent-playerctl"),
               SYSTEMD_INHIBIT_BIN=str(systemd_inhibit),
               OBS_LOG_FILE_OVERRIDE=str(obs_log),
               OBS_PROCESS_REQUIRED="0",
               IDLE_TEST_INHIBITOR_ACTIVE=str(active_file),
               IDLE_TEST_DISPLAY_FILE=str(display_file),
               AWTARCHY_HYPRCTL_CLIENTS=str(clients_file),
               AWTARCHY_TEST_TEAMS="1" if teams else "0")
    result = run(HYPR_ACTION, env, action)
    return result, dispatch_log.read_text(), actions_log.read_text()


with tempfile.TemporaryDirectory(prefix="awtarchy-display-timeout-hypr-") as tmp:
    # Inhibitor on + option off: every timeout action stays blocked.
    result, dispatches, actions = hyprland_case(tmp, inhibitor_active=True, display_on=False)
    assert result.returncode == 0, result.stderr
    assert "blocked timeout action: dpms-off" in actions, actions
    assert "dispatch" not in dispatches, dispatches

    # Inhibitor on + option on: only dpms-off proceeds; lock stays blocked.
    result, dispatches, actions = hyprland_case(tmp, inhibitor_active=True, display_on=True)
    assert result.returncode == 0, result.stderr
    assert "allowed timeout action: dpms-off; display timeout allowed" in actions, actions
    assert 'hl.dsp.dpms({ action = "disable" })' in dispatches, dispatches
    result, dispatches, actions = hyprland_case(tmp, inhibitor_active=True, display_on=True,
                                   action="lock")
    assert result.returncode == 0, result.stderr
    assert "blocked timeout action: lock" in actions, actions
    assert "lock-manager" not in dispatches, dispatches

    # Inhibitor on + option on does not bypass the other protections.
    result, dispatches, actions = hyprland_case(tmp, inhibitor_active=True, display_on=True,
                                   clients=[{"mapped": True, "class": "gamescope"}])
    assert result.returncode == 0, result.stderr
    assert "blocked timeout action: dpms-off; game active" in actions, actions
    assert "dispatch" not in dispatches, dispatches
    result, dispatches, actions = hyprland_case(tmp, inhibitor_active=True, display_on=True,
                                   obs_recording=True)
    assert result.returncode == 0, result.stderr
    assert "blocked timeout action: dpms-off; OBS output active: recording" in actions, actions
    assert "dispatch" not in dispatches, dispatches
    result, dispatches, actions = hyprland_case(tmp, inhibitor_active=True, display_on=True,
                                   teams=True)
    assert result.returncode == 0, result.stderr
    assert "blocked timeout action: dpms-off; Teams inhibitor active" in actions, actions
    assert "dispatch" not in dispatches, dispatches

    # Inhibitor off: normal behavior is unchanged either way.
    for display_on in (False, True):
        result, dispatches, actions = hyprland_case(tmp, inhibitor_active=False,
                                       display_on=display_on)
        assert result.returncode == 0, result.stderr
        assert 'hl.dsp.dpms({ action = "disable" })' in dispatches, dispatches


# ---------------------------------------------------------------- Sway/Umbriel
GUARD_INHIBITOR = '''#!/usr/bin/env bash
case "${1:-}" in
    is-active) [[ "$(cat "${IDLE_TEST_INHIBITOR_ACTIVE:?}")" == 1 ]] ;;
    guard-state)
        [[ "$(cat "${IDLE_TEST_INHIBITOR_ACTIVE:?}")" == 1 ]] &&
            printf 'keep-awake\\n' || printf 'off\\n'
        ;;
    display-timeout)
        if [[ -f "${IDLE_TEST_DISPLAY_FILE:?}" ]]; then
            cat "${IDLE_TEST_DISPLAY_FILE}"
        else
            printf 'off\\n'
        fi
        ;;
    *) exit 2 ;;
esac
'''


def compositor_case(tmp, compositor, *, inhibitor_active, display_on,
                    action="dpms-off", lock_fail=False, obs=False,
                    teams=False, media_reason=None):
    case = Path(tempfile.mkdtemp(prefix=f"{compositor}-", dir=tmp))
    stubs = case / "mock"
    stubs.mkdir()
    events = case / "events"
    events.write_text("")
    journal = case / "journal"
    journal.write_text("")
    active_file = case / "inhibitor-active"
    active_file.write_text("1" if inhibitor_active else "0")
    display_file = case / "display-timeout"
    if display_on:
        display_file.write_text("on\n")

    lock = stubs / "lock.sh"
    lock.write_text('#!/usr/bin/env bash\n'
                    'printf "lock:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n'
                    '[[ "$IDLE_TEST_LOCK_FAIL" != 1 ]]\n')
    inhibitor = stubs / "inhibitor.sh"
    inhibitor.write_text(GUARD_INHIBITOR)
    obs_script = stubs / "obs.sh"
    if obs == "missing":
        # Issue #108: a missing OBS detector must defer, not clear.
        obs_script = stubs / "obs-missing.sh"
    else:
        obs_script.write_text('#!/usr/bin/env bash\n'
                              'case "${IDLE_TEST_OBS:-0}" in\n'
                              '    1) exit 0 ;;\n'
                              '    2) exit 2 ;;\n'
                              '    *) exit 1 ;;\n'
                              'esac\n')
    systemd_inhibit = stubs / "systemd-inhibit"
    systemd_inhibit.write_text('#!/usr/bin/env bash\n'
                               'if [[ "${IDLE_TEST_TEAMS:-0}" == 1 ]]; then '
                               'printf "Microsoft Teams\\n"; fi\n')
    systemd_cat = stubs / "systemd-cat"
    systemd_cat.write_text('#!/usr/bin/env bash\n'
                           'printf "%s\\n" "$(cat)" >>"${IDLE_TEST_JOURNAL:?}"\n')
    if compositor == "sway":
        backend_bin = stubs / "swaymsg"
        backend_bin.write_text('#!/usr/bin/env bash\n'
                               'printf "sway:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n'
                               'printf \'[{"success":true}]\\n\'\n')
        systemctl = stubs / "systemctl"
        systemctl.write_text('#!/usr/bin/env bash\n'
                             'printf "systemctl:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n')
        env = dict(os.environ,
                   HOME=str(case), PATH=str(stubs) + os.pathsep + env_path(),
                   XDG_CURRENT_DESKTOP="sway", SWAYSOCK=str(case / "sway.sock"),
                   WAYLAND_DISPLAY="wayland-test",
                   IDLE_TEST_LOG=str(events),
                   IDLE_TEST_JOURNAL=str(journal),
                   IDLE_TEST_LOCK_FAIL="1" if lock_fail else "0",
                   IDLE_TEST_INHIBITOR_ACTIVE=str(active_file),
                   IDLE_TEST_DISPLAY_FILE=str(display_file),
                   IDLE_TEST_OBS={
                       "unknown": "2"}.get(obs, "1" if obs else "0"),
                   IDLE_TEST_TEAMS="1" if teams else "0",
                   AWTARCHY_SWAY_LOCK_SCRIPT=str(lock),
                   AWTARCHY_SWAY_INHIBITOR_SCRIPT=str(inhibitor),
                   AWTARCHY_SWAY_OBS_SCRIPT=str(obs_script),
                   AWTARCHY_SWAY_MEDIA_GUARD=str(case / "media_guard.py"),
                   AWTARCHY_SWAY_SWAYMSG=str(backend_bin),
                   AWTARCHY_SWAY_SYSTEMCTL=str(systemctl))
    else:
        backend_bin = stubs / "umbriel"
        backend_bin.write_text('#!/usr/bin/env bash\n'
                               'printf "umbriel:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n')
        systemctl = stubs / "systemctl"
        systemctl.write_text('#!/usr/bin/env bash\n'
                             'printf "systemctl:%s\\n" "$*" >>"$IDLE_TEST_LOG"\n')
        env = dict(os.environ,
                   HOME=str(case), PATH=str(stubs) + os.pathsep + env_path(),
                   XDG_CURRENT_DESKTOP="Umbriel",
                   WAYLAND_DISPLAY="wayland-test",
                   IDLE_TEST_LOG=str(events),
                   IDLE_TEST_JOURNAL=str(journal),
                   IDLE_TEST_LOCK_FAIL="1" if lock_fail else "0",
                   IDLE_TEST_INHIBITOR_ACTIVE=str(active_file),
                   IDLE_TEST_DISPLAY_FILE=str(display_file),
                   IDLE_TEST_OBS={
                       "unknown": "2"}.get(obs, "1" if obs else "0"),
                   IDLE_TEST_TEAMS="1" if teams else "0",
                   AWTARCHY_UMBRIEL_LOCK_SCRIPT=str(lock),
                   AWTARCHY_UMBRIEL_INHIBITOR_SCRIPT=str(inhibitor),
                   AWTARCHY_UMBRIEL_OBS_SCRIPT=str(obs_script),
                   AWTARCHY_UMBRIEL_MEDIA_GUARD=str(case / "media_guard.py"),
                   AWTARCHY_UMBRIEL_BIN=str(backend_bin),
                   AWTARCHY_UMBRIEL_SYSTEMCTL=str(systemctl))
    media_guard = case / "media_guard.py"
    if media_reason is None:
        media_guard.write_text("import sys\nsys.exit(1)\n")
    else:
        media_guard.write_text(
            f"import sys\nprint({media_reason!r})\nsys.exit(0)\n")
    for item in (lock, inhibitor, obs_script, systemd_inhibit,
                 backend_bin, systemctl, systemd_cat):
        if item.exists():
            item.chmod(0o755)
    result = run(SWAY_ACTION if compositor == "sway" else UMBRIEL_ACTION,
                 env, action)
    return result, events.read_text()


def env_path():
    return os.environ.get("PATH", "")


for compositor in ("sway", "umbriel"):
    with tempfile.TemporaryDirectory(
            prefix=f"awtarchy-display-timeout-{compositor}-") as tmp:
        # Inhibitor on + option off: display power-off stays deferred.
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=False)
        assert result.returncode == 0, result.stderr
        assert events == "", (compositor, events)
        assert "Display power-off deferred: manual idle inhibitor" in result.stdout, \
            result.stdout

        # Inhibitor on + option on: the verified secure lock still precedes
        # display power-off.
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True)
        assert result.returncode == 0, result.stderr
        assert "Display timeout allowed while inhibitor active" in result.stdout, \
            result.stdout
        expected = ["lock:lock"]
        expected.append("sway:-r -t command output * power off"
                        if compositor == "sway" else "umbriel:msg dpms-off")
        assert events.splitlines() == expected, (compositor, events)

        # A failed secure lock never powers displays off.
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True,
            lock_fail=True)
        assert result.returncode != 0
        assert events.splitlines() == ["lock:lock"], (compositor, events)

        # The manual inhibitor alone is not enough while another protection
        # is active.
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True, obs=True)
        assert result.returncode == 0 and events == "", (compositor, events)
        assert "Display power-off deferred: active OBS output" in result.stdout, \
            result.stdout
        # Issues #108/#86: an unverifiable OBS verdict (rc 2) and a missing
        # OBS detector both defer display power-off; neither may clear.
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True,
            obs="unknown")
        assert result.returncode == 0 and events == "", (compositor, events)
        assert "Display power-off deferred: idle OBS state unavailable" \
            in result.stdout, result.stdout
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True,
            obs="missing")
        assert result.returncode == 0 and events == "", (compositor, events)
        assert "Display power-off deferred: idle OBS guard unavailable" \
            in result.stdout, result.stdout
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True, teams=True)
        assert result.returncode == 0 and events == "", (compositor, events)
        assert "Display power-off deferred: Teams inhibitor" in result.stdout, \
            result.stdout
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True,
            media_reason="game active")
        assert result.returncode == 0 and events == "", (compositor, events)
        assert "Display power-off deferred: game active" in result.stdout, \
            result.stdout

        # Automatic suspend stays inhibitor-deferred with the option on.
        result, events = compositor_case(
            tmp, compositor, inhibitor_active=True, display_on=True,
            action="suspend")
        assert result.returncode == 0, result.stderr
        assert events == "", (compositor, events)
        assert "Idle suspend deferred: manual idle inhibitor" in result.stdout, \
            result.stdout

        # Inhibitor off: normal lock + power-off behavior is unchanged.
        for display_on in (False, True):
            result, events = compositor_case(
                tmp, compositor, inhibitor_active=False, display_on=display_on)
            assert result.returncode == 0, result.stderr
            expected = ["lock:lock"]
            expected.append("sway:-r -t command output * power off"
                            if compositor == "sway" else "umbriel:msg dpms-off")
            assert events.splitlines() == expected, (compositor, events)

print("PASS: idle display timeout option persists and only releases display "
      "power-off while sleep, auto-lock and media guards stay protected")

# #79: actual native configuration writer, no real compositor calls.
# The native config is authoritative, with ordinary DPMS separate from the
# protected safety timeout, lock, suspend, and unrelated personal settings.
for desktop, source, relative in (
    ("Hyprland", ROOT / "config/hypr/hypridle.conf", "hypr/hypridle.conf"),
    ("sway", ROOT / "compositors/sway/swayidle.conf", "sway/awtarchy/scripts/swayidle.conf"),
    ("umbriel", ROOT / "compositors/umbriel/swayidle.conf", "umbriel/awtarchy/scripts/swayidle.conf"),
):
    for helper in (INHIBITOR, HYPR_INHIBITOR):
        with tempfile.TemporaryDirectory(prefix="awtarchy-display-duration-") as temp:
            root = Path(temp)
            path = root / "config" / relative
            path.parent.mkdir(parents=True)
            original = source.read_text() + "# Personal setting\n"
            path.write_text(original)
            env = dict(os.environ, HOME=temp, XDG_CONFIG_HOME=str(root / "config"),
                       XDG_RUNTIME_DIR=str(root / "run"), XDG_CURRENT_DESKTOP=desktop,
                       WAYLAND_DISPLAY="")
            def duration(*args):
                return run(helper, env, *args)
            assert duration("display-duration").stdout.strip() == "240"
            assert duration("set-display-duration", "900").returncode == 0
            assert duration("display-duration").stdout.strip() == "900"
            updated = path.read_text()
            assert updated.count("900") == 1
            assert "# Personal setting" in updated
            assert ("14400" in updated) == (desktop == "Hyprland")
            assert "180" in updated and "540" in updated
            assert duration("set-display-duration", "never").returncode == 0
            assert duration("display-duration").stdout.strip() == "never"
            assert duration("set-display-duration", "60").returncode == 0
            assert duration("display-duration").stdout.strip() == "60"
            assert "# awtarchy-display-timeout-disabled:" not in path.read_text()
            before = path.read_bytes()
            for invalid in ("0", "-5", "2.5", "86401", "garbage", "1; dpms-off"):
                assert duration("set-display-duration", invalid).returncode != 0
                assert path.read_bytes() == before
            # Refuse duplicate/customized callbacks rather than rewriting them.
            path.write_bytes(before + b"# unrelated dpms-off callback\n")
            bad = path.read_bytes()
            assert duration("set-display-duration", "120").returncode != 0
            assert path.read_bytes() == bad
            path.write_bytes(before)
            # Exercise actual live apply/rollback dispatch through a fixture
            # stand-in for the native Sway/Umbriel manager.
            if desktop != "Hyprland":
                manager = path.parent / "idle-manager.py"
                calls = root / "manager-calls"
                manager.write_text(
                    "from pathlib import Path\nimport sys\n"
                    f"p=Path({str(calls)!r})\n"
                    "if sys.argv[1]=='status': print('running')\n"
                    "else:\n"
                    " n=int(p.read_text()) if p.exists() else 0\n"
                    " p.write_text(str(n+1))\n"
                    " if n==1: sys.exit(1)\n"
                )
                env["WAYLAND_DISPLAY"] = "fixture-display"
                assert duration("set-display-duration", "120").stdout.strip() == "Applied"
                old = path.read_bytes()
                failed = duration("set-display-duration", "180")
                assert failed.returncode != 0 and "previous policy restored" in failed.stderr
                assert path.read_bytes() == old and calls.read_text() == "3"
print("PASS: native display duration presets, Never, custom, persistence, and rollback")
