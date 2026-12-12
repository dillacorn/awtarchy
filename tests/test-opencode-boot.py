#!/usr/bin/env python3
"""Exercise OpenCode boot startup without real systemd, logind, or OpenCode."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "local/bin/awtarchy"
assert os.geteuid() != 0, "Use the non-root integration suite"
probe = r'''
set -euo pipefail
source <(sed '$d' "$1")
export XDG_CONFIG_HOME="$2/config"
export FIXTURE="$2"
mkdir -p "$XDG_CONFIG_HOME"
unit=awtarchy-opencode-boot.service
path="$XDG_CONFIG_HOME/systemd/user/$unit"
printf no >"$FIXTURE/linger"
printf disabled >"$FIXTURE/state"
touch "$FIXTURE/events"
log() { printf '%s\n' "$*"; }
ai_opencode_boot_supported() { [[ ! -e "$FIXTURE/unsupported" ]]; }
timeout() { shift; "$@"; }
systemctl() {
    [[ $1 == --user ]] || return 99
    shift
    case "$1" in
      list-unit-files)
        [[ $# == 3 && $2 == --no-legend && $3 == --no-pager ]] || return 1
        [[ ! -e "$FIXTURE/unavailable" ]] || return 1
        printf 'unrelated.service enabled enabled\n'
        if [[ -f $path || -L $path ]]; then
          printf '%s %s enabled\n' "$unit" "$(cat "$FIXTURE/state")"
        fi ;;
      show)
        printf 'FragmentPath=%s\nDropInPaths=%s\n' "$path" "$(cat "$FIXTURE/dropin" 2>/dev/null || true)" ;;
      daemon-reload) printf 'reload\n' >>"$FIXTURE/events" ;;
      enable)
        [[ $# == 2 && $2 == "$unit" ]] || return 99
        printf enabled >"$FIXTURE/state"; printf 'enable\n' >>"$FIXTURE/events" ;;
      disable)
        [[ $# == 2 && $2 == "$unit" ]] || return 99
        printf disabled >"$FIXTURE/state"; printf 'disable\n' >>"$FIXTURE/events" ;;
      *) printf 'Unexpected systemctl: %s\n' "$*" >&2; return 99 ;;
    esac
}
loginctl() {
    [[ $2 == "$EUID" ]] || return 99
    case "$1" in
      show-user) cat "$FIXTURE/linger" ;;
      enable-linger)
        printf 'linger\n' >>"$FIXTURE/events"
        [[ ! -e "$FIXTURE/deny-linger" ]] || return 1
        printf yes >"$FIXTURE/linger" ;;
      *) return 99 ;;
    esac
}
[[ $(ai_opencode_boot status) == Off && ! -e $path ]]
touch "$FIXTURE/unavailable"
[[ $(ai_opencode_boot status) == Unavailable ]]
if ai_opencode_boot enable; then false; fi
[[ ! -e $path && ! -s "$FIXTURE/events" ]]
rm "$FIXTURE/unavailable"
touch "$FIXTURE/unsupported"
if ai_opencode_boot enable; then false; fi
[[ ! -e $path && ! -s "$FIXTURE/events" ]]
rm "$FIXTURE/unsupported"
ai_confirm() { return 1; }
ai_opencode_boot_toggle
[[ ! -e $path && ! -s "$FIXTURE/events" ]]
touch "$FIXTURE/deny-linger"
if ai_opencode_boot enable; then false; fi
[[ $(ai_opencode_boot status) == Off && $(cat "$FIXTURE/linger") == no ]]
cmp -s "$path" <(ai_opencode_boot_unit)
rm "$FIXTURE/deny-linger"
: >"$FIXTURE/events"
ai_confirm() { return 0; }
ai_opencode_boot_toggle
[[ $(ai_opencode_boot status) == On && $(cat "$FIXTURE/linger") == yes ]]
[[ $(cat "$FIXTURE/events") == $'reload\nenable\nlinger' ]]
ai_opencode_boot enable
[[ $(cat "$FIXTURE/events") == $'reload\nenable\nlinger' ]]
ai_opencode_boot_toggle
[[ $(ai_opencode_boot status) == Off && $(cat "$FIXTURE/linger") == yes ]]
[[ $(cat "$FIXTURE/events") == $'reload\nenable\nlinger\ndisable' ]]
grep -Fxq 'ExecStart=/usr/bin/opencode service start' "$path"
grep -Fxq 'WantedBy=default.target' "$path"
grep -Fxq 'RemainAfterExit=yes' "$path"
# No native service start/stop, remote settings, pairing or disable-linger.
# Any such action would have been rejected by the mocks.
: >"$FIXTURE/events"
printf '/user/custom.conf' >"$FIXTURE/dropin"
[[ $(ai_opencode_boot status) == User-managed ]]
if ai_opencode_boot enable; then false; fi
[[ ! -s "$FIXTURE/events" ]]
rm "$FIXTURE/dropin"
printf '# custom\n' >>"$path"
[[ $(ai_opencode_boot status) == User-managed ]]
if ai_opencode_boot disable; then false; fi
grep -Fxq '# custom' "$path"
[[ ! -s "$FIXTURE/events" ]]
printf 'boot startup verified\n'
'''
with tempfile.TemporaryDirectory(prefix="awtarchy-opencode-boot-test-") as temp:
    result = subprocess.run(["bash", "-c", probe, "_", str(CLI), temp],
                            text=True, capture_output=True, timeout=25)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "boot startup verified" in result.stdout
print("PASS: OpenCode boot startup is opt-in, preserves existing sessions and custom units")
