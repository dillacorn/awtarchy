#!/usr/bin/env bash

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
BASHRC="${ROOT}/bashrc"
RUNTIME="${ROOT}/local/share/awtarchy/awtarchy-runtime.sh"
TMP="$(mktemp -d)"
FAKEBIN="${TMP}/bin"
HOME_DIR="${TMP}/home"
HELPER_LOG="${TMP}/helper.log"

cleanup() {
  rm -rf -- "$TMP"
}
trap cleanup EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

mkdir -p -- "$FAKEBIN" "$HOME_DIR"
: >"$HELPER_LOG"

# Keep host-installed optional tools out of PATH, including missing-scanner tests.
for tool in bash mktemp rm; do
  ln -s "$(command -v "$tool")" "$FAKEBIN/$tool"
done
for helper in yay paru; do
  cat >"$FAKEBIN/$helper" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\t%s\n' "${0##*/}" "$*" >>"${AWTARCHY_TEST_HELPER_LOG:?}"
if [[ "$*" == -Quaq ]]; then
  case "${AWTARCHY_TEST_UPDATE_CASE:-ok}" in
    ok) printf '%s\n' awtwall smtty awtwall ;;
    empty) exit 1 ;;
    error) printf 'network error\n' >&2; exit 1 ;;
    malformed) printf '%s\n' 'bad name' ;;
    failed) exit 2 ;;
  esac
fi
EOF
done

cat >"${FAKEBIN}/aur-scan" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf 'aur-scan\t%s\n' "$*" >>"${AWTARCHY_TEST_HELPER_LOG:?}"
case "${1:-}" in
  -h) printf '%s\n' 'UPSTREAM AUR-SCAN HELP' ;;
  --version) printf '%s\n' 'aur-scan 3.0.0' ;;
  install) [[ ${AWTARCHY_TEST_SCAN_FAILURE:-0} != 1 ]] ;;
esac
EOF

cat >"${FAKEBIN}/pacman" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf 'pacman\t%s\n' "$*" >>"${AWTARCHY_TEST_HELPER_LOG:?}"
case "${1:-}" in
  -Qm) printf '%s\n' 'awtwall 1.0-1' ;;
  -Sl)
    [[ ${AWTARCHY_TEST_DATABASE_FAILURE:-0} != 1 ]] || exit 1
    printf '%s\n' 'core bash 5.2-1' 'extra example-official 1.0-1 [installed]' 'cachyos example-official 2.0-1' ;;
  -Sp)
    case "${*: -1}" in
      some-group) printf '%s\n' example-official ;;
      bad-database) printf '%s\n' 'error: database unavailable' >&2; exit 1 ;;
      *) printf 'error: target not found: %s\n' "${*: -1}" >&2; exit 1 ;;
    esac ;;
esac
EOF

cat >"${FAKEBIN}/sudo" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf 'sudo\t%s\n' "$*" >>"${AWTARCHY_TEST_HELPER_LOG:?}"
[[ ${AWTARCHY_TEST_OFFICIAL_FAILURE:-0} != 1 ]]
EOF

chmod 0755 "${FAKEBIN}/yay" "${FAKEBIN}/paru" "${FAKEBIN}/aur-scan" "${FAKEBIN}/pacman" "${FAKEBIN}/sudo"

run_shell() {
  local command="$1" shell_file="${2:-$BASHRC}"
  PATH="$FAKEBIN" \
  HOME="$HOME_DIR" \
  XDG_CONFIG_HOME="$HOME_DIR/.config" \
  XDG_DATA_HOME="$HOME_DIR/.local/share" \
  AWTARCHY_TEST_HELPER_LOG="$HELPER_LOG" \
    bash --noprofile --norc -ic "source '$shell_file'; $command"
}

assert_logged() {
  local expected="$1"
  grep -Fxq -- "$expected" "$HELPER_LOG" \
    || fail "missing helper invocation: $expected"
}

assert_blocked() {
  local command="$1" output status
  : >"$HELPER_LOG"
  set +e
  output="$(run_shell "$command" 2>&1)"
  status=$?
  set -e
  (( status != 0 )) || fail "package-changing helper command was allowed: $command"
  [[ ! -s "$HELPER_LOG" ]] || fail "blocked helper command reached the external helper: $command"
  grep -Fq 'aur-scan install' <<<"$output" \
    || fail "blocked helper command did not direct the user to aur-scan install: $command"
}

bash -n "$BASHRC"

for retired in aurguard aurverify aurinstall aurup aurunsafe aurcheck aurguardtest aurremove auruninstall; do
  if grep -Eq "^${retired}[[:space:]]*\\(\\)" "$BASHRC"; then
    fail "retired AurGuard command remains in bashrc: $retired"
  fi
done

if grep -Fq '_AUR_GUARD_' "$BASHRC"; then
  fail 'AurGuard implementation state remains in bashrc'
fi
if grep -Fq '_aur_guard_' "$BASHRC"; then
  fail 'AurGuard implementation helpers remain in bashrc'
fi

grep -Fq 'aur-scan install' "$BASHRC" \
  || fail 'yay/paru transaction policy does not direct installs to aur-scan install'
grep -Fq 'command aur-scan -h' "$BASHRC" \
  || fail 'aurhelp does not delegate to upstream aur-scan -h'

for command in \
  'yay -Qm' \
  'yay -Qiu' \
  'yay -Ss example' \
  'yay -Si example' \
  'yay -R example' \
  'yay -Rns example' \
  'yay --remove example' \
  'yay -Sp example' \
  'yay --version' \
  'paru -Qm' \
  'paru -R example' \
  'paru -Rns example' \
  'paru --version'
do
  : >"$HELPER_LOG"
  run_shell "$command" >/dev/null 2>&1 \
    || fail "read-only helper command was rejected: $command"
  helper="${command%% *}"
  args="${command#* }"
  assert_logged "${helper}"$'\t'"${args}"
done

# Named install path: official packages go directly to pacman, AUR packages
# (including explicit aur/ operands) go through the scanner only.
for helper in yay paru; do
  : >"$HELPER_LOG"
  run_shell "$helper -S example" >/dev/null 2>&1 || fail "$helper AUR install failed"
  assert_logged $'aur-scan\tinstall example'
  ! grep -Eq '^(yay|paru|sudo)[[:space:]]' "$HELPER_LOG" || fail "unexpected raw helper/official install"

  : >"$HELPER_LOG"
  run_shell "$helper -S --noconfirm aur/awtwall smtty" >/dev/null 2>&1 || fail "explicit AUR install failed"
  assert_logged $'aur-scan\tinstall --noconfirm awtwall smtty'

  : >"$HELPER_LOG"
  run_shell "$helper -S --needed example-official" >/dev/null 2>&1 || fail "official install failed"
  assert_logged $'sudo\tpacman -S --needed extra/example-official'
  ! grep -q '^aur-scan' "$HELPER_LOG" || fail "official package scanned as AUR"

  : >"$HELPER_LOG"
  run_shell "$helper -S cachyos/example-official awtwall some-group" >/dev/null 2>&1 || fail "mixed install failed"
  assert_logged $'sudo\tpacman -S cachyos/example-official some-group'
  assert_logged $'aur-scan\tinstall awtwall'
  [[ $(tail -n 2 "$HELPER_LOG") == $'sudo\tpacman -S cachyos/example-official some-group\naur-scan\tinstall awtwall' ]] ||
    fail "mixed package transaction order was not preserved"

  : >"$HELPER_LOG"
  run_shell "$helper -Syu" >/dev/null 2>&1 || fail "combined upgrade failed"
  [[ $(cat "$HELPER_LOG") == "sudo"$'\t''pacman -Syu'$'\n'"$helper"$'\t-Quaq\naur-scan\tinstall awtwall smtty' ]] ||
    fail "combined upgrade was not routed through pacman then aur-scan"
  : >"$HELPER_LOG"
  run_shell "$helper -Sua --noconfirm" >/dev/null 2>&1 || fail "AUR-only upgrade failed"
  assert_logged "$helper"$'\t-Quaq'
  assert_logged $'aur-scan\tinstall --noconfirm awtwall smtty'
  ! grep -q '^sudo' "$HELPER_LOG" || fail "AUR-only update changed official packages"
done

for helper in yay paru; do
  : >"$HELPER_LOG"
  run_shell "$helper" >/dev/null 2>&1 || fail "bare $helper update failed"
  assert_logged $'sudo\tpacman -Syu'
  assert_logged $'aur-scan\tinstall awtwall smtty'
  assert_blocked "$helper ''"
  assert_blocked "$helper '' -S awtwall"
done

assert_no_build() {
  local cmd="$1"
  : >"$HELPER_LOG"
  if run_shell "$cmd" >/dev/null 2>&1; then fail "unexpected success: $cmd"; fi
  ! grep -Eq '^(yay|paru)[[:space:]]-S|^aur-scan[[:space:]]install|^sudo[[:space:]]pacman -S ' "$HELPER_LOG" ||
    fail "unsafe fallback or package installation: $cmd"
}

assert_no_build 'yay -S wrong/example-official'
assert_no_build 'yay -S aur/example-official'
assert_no_build 'yay -S --needed awtwall'
assert_no_build 'yay -S bad-database'
AWTARCHY_TEST_DATABASE_FAILURE=1 assert_no_build 'yay -S awtwall'
AWTARCHY_TEST_UPDATE_CASE=error assert_no_build 'yay -Sua'
AWTARCHY_TEST_UPDATE_CASE=failed assert_no_build 'yay -Sua'
AWTARCHY_TEST_UPDATE_CASE=malformed assert_no_build 'paru -Sua'
: >"$HELPER_LOG"
AWTARCHY_TEST_UPDATE_CASE=empty run_shell 'yay -Sua' >/dev/null 2>&1 || fail "empty update failed"
! grep -q '^aur-scan' "$HELPER_LOG" || fail "empty update started a build"
: >"$HELPER_LOG"
if AWTARCHY_TEST_SCAN_FAILURE=1 run_shell 'yay -S awtwall' >/dev/null 2>&1; then
  fail "scanner refusal was ignored"
fi
assert_logged $'aur-scan\tinstall awtwall'
! grep -Eq '^(yay|paru|sudo)[[:space:]]' "$HELPER_LOG" || fail "failed scanner handed off to a raw helper"
: >"$HELPER_LOG"
if AWTARCHY_TEST_OFFICIAL_FAILURE=1 run_shell 'yay -S bash awtwall' >/dev/null 2>&1; then
  fail "official package failure ignored"
fi
! grep -q '^aur-scan' "$HELPER_LOG" || fail "AUR build continued after official failure"

mv "$FAKEBIN/aur-scan" "$FAKEBIN/aur-scan.hidden"
assert_no_build 'yay -S awtwall'
assert_no_build 'paru -Syu'
: >"$HELPER_LOG"
run_shell 'yay -S bash' >/dev/null 2>&1 || fail "missing scanner blocked official-only installation"
assert_logged $'sudo\tpacman -S core/bash'
mv "$FAKEBIN/aur-scan.hidden" "$FAKEBIN/aur-scan"
mv "$FAKEBIN/paru" "$FAKEBIN/paru.hidden"
: >"$HELPER_LOG"
if run_shell 'paru -S awtwall' >/dev/null 2>&1; then fail "missing helper was ignored"; fi
[[ ! -s "$HELPER_LOG" ]] || fail "missing helper caused other invocations"
mv "$FAKEBIN/paru.hidden" "$FAKEBIN/paru"

assert_blocked 'yay -Syu awtwall'
assert_blocked 'yay -S --interactive awtwall'
assert_blocked 'yay -S --aururl https://example.invalid awtwall'
assert_blocked 'yay -S -- --unsafe'
assert_blocked 'yay -S invalid/name/extra'
assert_blocked 'yay -Qm -S awtwall'
assert_blocked 'yay -Sc'
assert_blocked 'yay -Yc'
assert_blocked 'yay -D --asdeps example'
assert_blocked 'yay -G example'
assert_blocked 'yay -R example -S other'

: >"$HELPER_LOG"
help_output="$(run_shell 'aurhelp' 2>/dev/null)" \
  || fail 'aurhelp failed'
grep -Fq 'UPSTREAM AUR-SCAN HELP' <<<"$help_output" \
  || fail 'aurhelp did not return upstream aur-scan help'
assert_logged $'aur-scan\t-h'

: >"$HELPER_LOG"
aur_output="$(run_shell 'aur' 2>/dev/null)" \
  || fail 'aur failed'
grep -Fq 'UPSTREAM AUR-SCAN HELP' <<<"$aur_output" \
  || fail 'aur did not delegate to upstream aur-scan help'
assert_logged $'aur-scan\t-h'

: >"$HELPER_LOG"
installed_output="$(run_shell 'aurinstalled' 2>/dev/null)" \
  || fail 'aurinstalled failed'
grep -Fq 'awtwall 1.0-1' <<<"$installed_output" \
  || fail 'aurinstalled did not report pacman foreign packages'
assert_logged $'pacman\t-Qm'

: >"$HELPER_LOG"
run_shell 'sysupdate' >/dev/null 2>&1 \
  || fail 'sysupdate failed'
assert_logged $'sudo\tpacman -Syu'

grep -Fq 'repair_v350_aur_helper_policy_target()' "$RUNTIME" \
  || fail 'runtime is missing the v3.5.0 AUR helper post-release repair'
# shellcheck disable=SC2016
grep -Fq '[[ "$tag" == "v3.5.0" ]] || return 0' "$RUNTIME" \
  || fail 'v3.5.0 AUR helper repair is not scoped to the published release'
# shellcheck disable=SC2016
grep -Fq 'repair_v350_aur_helper_policy_target "$target_home" "$tag"' "$RUNTIME" \
  || fail 'runtime does not apply the v3.5.0 AUR helper repair to the generated target'

# shellcheck disable=SC2016
prepare_line="$(grep -nF 'prepare_quickshell_update_target "$target_home"' "$RUNTIME" | head -n1 | cut -d: -f1)"
# shellcheck disable=SC2016
repair_line="$(grep -nF 'repair_v350_aur_helper_policy_target "$target_home" "$tag"' "$RUNTIME" | head -n1 | cut -d: -f1)"
# shellcheck disable=SC2016
baseline_line="$(grep -nF 'bootstrap_previous_baseline "$active_theme"' "$RUNTIME" | head -n1 | cut -d: -f1)"
[[ "$prepare_line" =~ ^[0-9]+$ && "$repair_line" =~ ^[0-9]+$ && "$baseline_line" =~ ^[0-9]+$ ]] \
  || fail 'could not locate v3.5.0 AUR helper target-repair ordering'
(( prepare_line < repair_line && repair_line < baseline_line )) \
  || fail 'v3.5.0 AUR helper target repair must run before baseline comparison'

v350_target_home="${TMP}/v350-target"
control_target_home="${TMP}/v350-control-target"
v350_original="${TMP}/v350-original-bashrc"
mkdir -p "$v350_target_home" "$control_target_home"
git -C "$ROOT" show v3.5.0:bashrc >"$v350_original" \
  || fail 'v3.5.0 bashrc fixture is unavailable'
cp -- "$v350_original" "${v350_target_home}/.bashrc"
cp -- "$v350_original" "${control_target_home}/.bashrc"

repair_definition="$(
  sed -n '/^repair_v350_aur_helper_policy_target() {/,/^prepare_quickshell_update_target() {/p' "$RUNTIME" |
    sed '$d'
)"
[[ -n "$repair_definition" ]] || fail 'could not extract v3.5.0 AUR helper repair function'
log() { :; }
die() { fail "$*"; }
eval "$repair_definition"

repair_v350_aur_helper_policy_target "$v350_target_home" v3.5.0
# Compare the exact AUR helper policy, not unrelated newer bashrc additions
# (for example Foot-specific SSH defaults) absent from the v3.5.0 archive.
python3 - "$v350_original" "${v350_target_home}/.bashrc" <<'PY_CHECK_V350_REPAIR'
from pathlib import Path
import sys

original, repaired = (Path(p).read_text(encoding="utf-8") for p in sys.argv[1:])
start = "# Retire public AurGuard commands from shells that source this file after an update.\n"
end = "\nsysupdate() {\n"

def split_policy(content):
    if content.count(start) != 1 or content.count(end) != 1:
        raise SystemExit("FAIL: could not isolate the AUR helper policy")
    prefix, remainder = content.split(start, 1)
    policy, suffix = remainder.split(end, 1)
    return prefix, start + policy, end + suffix

old_prefix, _, old_suffix = split_policy(original)
new_prefix, new_policy, new_suffix = split_policy(repaired)
if old_prefix != new_prefix or old_suffix != new_suffix:
    raise SystemExit("FAIL: v3.5.0 AUR helper repair changed unrelated bashrc content")
if "_awtarchy_aur_helper_is_allowed()" not in new_policy or "_awtarchy_aur_named_install" in new_policy:
    raise SystemExit("FAIL: v3.5.0 repair no longer preserves its historical helper policy")
PY_CHECK_V350_REPAIR

# The historical target must still reject installs and permit removals; only
# the new release's own managed bashrc introduces the new adapter.
: >"$HELPER_LOG"
if run_shell 'yay -S example' "${v350_target_home}/.bashrc" >/dev/null 2>&1; then
  fail "historical release unexpectedly allowed an install"
fi
[[ ! -s "$HELPER_LOG" ]] || fail "historical install reached an external command"
run_shell 'yay -R example' "${v350_target_home}/.bashrc" >/dev/null 2>&1 || fail "historical removal rejected"
assert_logged $'yay\t-R example'

repair_v350_aur_helper_policy_target "$control_target_home" v3.4.7
cmp -s "${control_target_home}/.bashrc" "$v350_original" \
  || fail 'v3.5.0 AUR helper post-release repair changed another release target'

# Exercise the actual management-menu status and audit/help callbacks.
# Model the trusted installed scanner separately from the shell's PATH scanner,
# without calling the host package manager or writing to /usr/bin.
MENU_FIXTURE="$TMP/aur-security-menu.sh"
MENU_SCANNER="$TMP/menu-bin/aur-scan"
mkdir -p -- "${MENU_SCANNER%/*}"
cp -- "$FAKEBIN/aur-scan" "$MENU_SCANNER"
python3 - "$ROOT/local/bin/awtarchy" "$MENU_FIXTURE" "$MENU_SCANNER" <<'PY_MENU'
from pathlib import Path
import re, sys
source = Path(sys.argv[1]).read_text()
functions = [re.search(rf"(?ms)^{name}\(\) \{{\n.*?^}}", source).group()
             for name in ("aur_security_vaur", "aur_security_status", "aur_security_menu")]
assert '"AUR Security"' in source and '17)\n        aur_security_menu' in source
assert 'status) (( $# == 1 ))' in source
menu = "\n".join(functions) + "\n"
assert "/usr/bin/aur-scan" in menu
Path(sys.argv[2]).write_text(menu.replace("/usr/bin/aur-scan", sys.argv[3]))
PY_MENU
# An enabled advisory may defer before any scanner invocation. Its approval
# never substitutes for the real local scanner.
mkdir -p "$HOME_DIR/.local/state/awtarchy" "$HOME_DIR/.local/share/awtarchy"
printf 'on\n' >"$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled"
cat >"$HOME_DIR/.local/share/awtarchy/awtarchy-vaur.py" <<'PY_ADVISORY'
import os, sys
with open(os.environ["AWTARCHY_TEST_HELPER_LOG"], "a") as stream:
    stream.write("vaur\t" + " ".join(sys.argv[1:]) + "\n")
sys.exit(int(os.environ.get("AWTARCHY_TEST_VAUR_RC", "0")))
PY_ADVISORY
: >"$HELPER_LOG"
AWTARCHY_TEST_VAUR_RC=1 run_shell 'yay -S awtwall smtty' >/dev/null 2>&1 &&
  fail "VAUR-deferred request reached scanner"
assert_logged $'vaur\tgate awtwall smtty'
if grep -q '^aur-scan' "$HELPER_LOG"; then fail "deferred advisory reached scanner"; fi
: >"$HELPER_LOG"
rc=0
AWTARCHY_TEST_VAUR_RC=130 run_shell 'yay -S smtty' >/dev/null 2>&1 || rc=$?
[[ $rc == 130 ]] || fail "canceled advisory did not preserve interrupt status"
assert_logged $'vaur\tgate smtty'
if grep -q '^aur-scan' "$HELPER_LOG"; then fail "canceled advisory reached scanner"; fi
: >"$HELPER_LOG"
run_shell 'paru -S --noconfirm awtwall smtty' >/dev/null 2>&1 || fail "VAUR approval failed"
assert_logged $'vaur\tgate --noninteractive awtwall smtty'
assert_logged $'aur-scan\tinstall --noconfirm awtwall smtty'
: >"$HELPER_LOG"
AWTARCHY_TEST_SCAN_FAILURE=1 run_shell 'yay -S smtty' >/dev/null 2>&1 &&
  fail "VAUR approval bypassed scan failure"
assert_logged $'aur-scan\tinstall smtty'
: >"$HELPER_LOG"
run_shell 'yay -S --needed bash' >/dev/null 2>&1 || fail "official install failed"
if grep -q '^vaur' "$HELPER_LOG"; then fail "official package sent to VAUR"; fi
rm "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled"
printf 'off\n' >"$HOME_DIR/.local/state/awtarchy/vaur-advisory.disabled"
: >"$HELPER_LOG"
run_shell 'yay -S smtty' >/dev/null 2>&1 || fail "remembered VAUR opt-out disrupted scanner"
assert_logged $'aur-scan\tinstall smtty'
if grep -q '^vaur' "$HELPER_LOG"; then fail "remembered VAUR opt-out invoked advisory helper"; fi
: >"$HELPER_LOG"
menu_status="$(run_shell "source '$MENU_FIXTURE'; aur_security_status" 2>/dev/null)" ||
  fail "AUR Security status failed"
grep -Fq 'aur-scan 3.0.0' <<<"$menu_status" || fail "scanner status not shown"
grep -Fq 'VAUR advisory: Disabled' <<<"$menu_status" || fail "VAUR status ignores remembered opt-out"
run_shell "source '$MENU_FIXTURE'; menu_step=0; menu_choose() { ((menu_step+=1)); if ((menu_step==3)); then menu_step=5; fi; printf -v \"\$1\" '%s' \"\$menu_step\"; }; clear_screen() { :; }; pause_menu() { :; }; aur_security_menu" >/dev/null 2>&1 ||
  fail "management menu execution failed"
assert_logged $'aur-scan\tsystem --rescan'
assert_logged $'aur-scan\t-h'
mv "$MENU_SCANNER" "$MENU_SCANNER.hidden"
[[ -x "$FAKEBIN/aur-scan" ]] || fail "PATH scanner fixture missing"
: >"$HELPER_LOG"
if menu_status="$(run_shell "source '$MENU_FIXTURE'; aur_security_status" 2>/dev/null)"; then
  fail "missing scanner reported healthy status"
fi
grep -Fq 'Local aur-scanner: unavailable' <<<"$menu_status" || fail "missing scanner not reported"
[[ ! -s "$HELPER_LOG" ]] || fail "missing scanner status invoked external helper"
mv "$MENU_SCANNER.hidden" "$MENU_SCANNER"

printf '%s\n' 'PASS: yay/paru route official transactions and protected AUR builds separately, fail closed, and preserve historical shell policy.'
