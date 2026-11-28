#!/usr/bin/env python3
"""Sway IPC must check a real control reply, not only qs' exit status."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
IPC = ROOT / "compositors/sway/ipc.sh"

QS = r"""#!/usr/bin/env bash
set -euo pipefail
[[ ( "$#" -eq 6 || "$#" -eq 7 ) && "$1" == -c && "$2" == awtarchy-sway &&
   "$3" == ipc && "$4" == call ]] || { printf 'bad qs invocation\n' >&2; exit 3; }
if [[ "$5:$6" == powermenu:beginOnOutput ]]; then
    [[ "$#" -eq 7 ]] || exit 3
    printf '%s/%s:%s\n' "$5" "$6" "$7" >>"$EVENTS"
else
    [[ "$#" -eq 6 ]] || exit 3
    printf '%s/%s\n' "$5" "$6" >>"$EVENTS"
fi
if [[ "$5:$6" == control:ping ]]; then
    case "$SCENARIO" in
        unavailable) printf 'Target not found.\n'; exit 0 ;;
        recover) [[ -e "$READY" ]] || { printf 'Target not found.\n'; exit 0; } ;;
        ping-error) printf 'unreachable\n' >&2; exit 1 ;;
    esac
    printf 'ok\n'
    exit 0
fi
if [[ "$SCENARIO" == target-error ]]; then
    printf 'Function not found.\n'
    exit 0
fi
if [[ "$SCENARIO" == target-exit-error ]]; then
    printf 'Broken transport\n' >&2
    exit 1
fi
if [[ "$5:$6" == powermenu:beginOnOutput ]]; then
    printf '%s\n' "$POWER_RESPONSE"
else
    printf 'Dispatched.\n'
fi
"""

SWAYMSG = r"""#!/usr/bin/env bash
set -euo pipefail
[[ "$*" == "-r -t get_outputs" ]] || exit 3
printf 'get_outputs\n' >>"$EVENTS"
[[ "$SCENARIO" != output-error ]] || exit 1
printf '%s\n' "$OUTPUTS"
"""

MANAGER = r"""#!/usr/bin/env bash
set -euo pipefail
[[ "$1" == start ]] || exit 3
printf 'manager-start\n' >>"$EVENTS"
touch -- "$READY"
"""


def check(scenario, expected_code, expected_events, error_text=None, *,
          power=False, outputs='[]', power_response='opened'):
    with tempfile.TemporaryDirectory(prefix="sway-ipc-test-") as temp:
        parent = Path(temp)
        binpath = parent / "bin"
        binpath.mkdir()
        qs = binpath / "qs"
        qs.write_text(QS)
        qs.chmod(0o755)
        swaymsg = binpath / "swaymsg"
        swaymsg.write_text(SWAYMSG)
        swaymsg.chmod(0o755)
        manager = parent / "config/sway/awtarchy/scripts/quickshell.sh"
        manager.parent.mkdir(parents=True)
        manager.write_text(MANAGER)
        events = parent / "events"
        ready = parent / "ready"
        env = dict(os.environ)
        env.update(
            PATH=str(binpath) + os.pathsep + env.get("PATH", ""),
            XDG_CONFIG_HOME=str(parent / "config"),
            XDG_CURRENT_DESKTOP="sway",
            WAYLAND_DISPLAY="wayland-test",
            EVENTS=str(events),
            READY=str(ready),
            SCENARIO=scenario,
            OUTPUTS=outputs,
            POWER_RESPONSE=power_response,
        )
        action = ["powermenu", "begin"] if power else ["launcher", "toggle"]
        run = subprocess.run(["bash", str(IPC), *action],
                             env=env, capture_output=True, text=True, timeout=5)
        assert run.returncode == expected_code, (scenario, run.stdout, run.stderr)
        assert events.read_text().splitlines() == expected_events, scenario
        if error_text:
            assert error_text in run.stderr, (scenario, run.stderr)
        else:
            assert "Sway Quickshell IPC:" not in run.stderr, (scenario, run.stderr)


check("ready", 0, ["control/ping", "launcher/toggle"])
check("recover", 0, ["control/ping", "manager-start", "control/ping", "launcher/toggle"])
check("unavailable", 1, ["control/ping", "manager-start", "control/ping"],
      "control handler unavailable")
check("ping-error", 1, ["control/ping", "manager-start", "control/ping"],
      "control handler unavailable")
check("target-error", 1, ["control/ping", "launcher/toggle"],
      "Function not found.")
check("target-exit-error", 1, ["control/ping", "launcher/toggle"],
      "Broken transport")
print("PASS: Sway IPC detects false-success status, starts once, and reports failures")

# A fresh native query must precede the shell ping/start and retain the
# selected output, not the first connector or a stale QML cache.
outputs = '[{"name":"DP-1","active":true,"focused":false},' \
          '{"name":"DP-3","active":true,"focused":true}]'
check("ready", 0, ["get_outputs", "control/ping", "powermenu/beginOnOutput:DP-3"],
      power=True, outputs=outputs)
check("recover", 0, ["get_outputs", "control/ping", "manager-start",
                    "control/ping", "powermenu/beginOnOutput:DP-3"],
      power=True, outputs=outputs)
check("ready", 0, ["get_outputs", "control/ping", "powermenu/beginOnOutput:DP-1"],
      power=True, outputs=outputs.replace('"focused":false', '"focused":true', 1)
      .replace('"DP-3","active":true,"focused":true', '"DP-3","active":true,"focused":false'))
for invalid in ('[]', 'invalid JSON',
                '[{"name":"DP-1","active":false,"focused":true}]',
                '[{"name":"DP-1","active":true,"focused":true},'
                '{"name":"DP-3","active":true,"focused":true}]'):
    check("ready", 1, ["get_outputs", "control/ping", "powermenu/beginOnOutput:"],
          "focused output is unavailable", power=True, outputs=invalid,
          power_response="unavailable")
check("output-error", 1, ["get_outputs", "control/ping", "powermenu/beginOnOutput:"],
      "focused output is unavailable", power=True, power_response="unavailable")
check("ready", 0, ["get_outputs", "control/ping", "powermenu/beginOnOutput:"],
      power=True, power_response="closed")
check("ready", 1, ["get_outputs", "control/ping", "powermenu/beginOnOutput:DP-3"],
      "focused output is unavailable", power=True, outputs=outputs,
      power_response="unavailable")
print("PASS: Sway power menu targets fresh output, including cold start and missing focus")
