#!/usr/bin/env bash
# #65: swayidle is shared by the managed Sway trial and Umbriel idle
# policies. Sway removal with optional dependencies must preserve it, and
# managed installations must be repaired when it goes missing.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"
MANAGER="$ROOT/local/share/awtarchy/awtarchy-compositor-manager.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; return 1; }

# ---------------------------------------------------------------- contracts
grep -Fq "packages='swaybg swayidle swaylock nwg-displays xdg-desktop-portal-wlr sway'" \
  "$MANAGER" || fail 'remove-sway optional package list changed unexpectedly'
grep -Fq 'playerctl|swayidle|hyprpicker)' "$MANAGER" ||
  fail 'shared dependency list does not protect swayidle and hyprpicker'
# hyprpicker is explicitly required by both Sway and Umbriel (#65 review).
grep -Fq 'swayidle|hyprpicker)' "$MANAGER" ||
  fail 'shared dependency list does not protect hyprpicker'
# Last-compositor guard must recognize Umbriel/umbriel-git, not only Sway
# and Hyprland, and must not keep the old single-"other" check.
grep -Fq 'hyprland sway umbriel umbriel-git' "$MANAGER" ||
  fail 'remaining-compositor guard does not list Umbriel packages'
[[ "$(grep -Fc 'another_compositor_installed "$target"' "$MANAGER")" == 1 ]] ||
  fail 'removal path does not use the remaining-compositor guard'
if grep -Fq 'installed "$other"' "$MANAGER"; then
  fail 'old Sway/Hyprland-only last-compositor guard still present'
fi
# Preview and apply must share one protection decision.
[[ "$(grep -Fc 'shared_dep "$pkg"' "$MANAGER")" == 2 ]] ||
  fail 'preview and apply loops do not both use shared_dep'
# Runtime repair must run both after approval in normal prep and in the
# interrupted-transaction recovery path, never inside review-only review.
[[ "$(grep -Fc 'ensure_swayidle_for_managed_profiles' "$RUNTIME")" == 3 ]] ||
  fail 'runtime swayidle repair is missing a definition or call site'
grep -Fq 'ensure_swayidle_for_managed_profiles' "$RUNTIME" ||
  fail 'runtime swayidle repair missing'
die_line="$(grep -Fn 'Interrupted compositor update requires recovery' "$RUNTIME" | cut -d: -f1)"
gate_line="$(grep -Fn 'if swayidle_repair_is_needed; then' "$RUNTIME" | cut -d: -f1)"
repair_line="$(grep -Fn 'ensure_swayidle_for_managed_profiles' "$RUNTIME" | sed -n 2p | cut -d: -f1)"
recover_line="$(grep -Fn 'update_transaction.py" recover' "$RUNTIME" | cut -d: -f1)"
[[ -n $die_line && -n $gate_line && -n $repair_line && -n $recover_line ]] ||
  fail 'recovery repair ordering anchors are missing'
# Recovery ordering: review-only guard, then the approval-gated repair,
# then the recovery transaction itself (journal resolution stays with it).
[[ $die_line -lt $gate_line && $gate_line -lt $repair_line && $repair_line -lt $recover_line ]] ||
  fail 'swayidle repair must run after the review-only guard, behind approval, before recovery'
# The pre-approval repair needs explicit interactive approval (--yes counts
# as explicit noninteractive approval); it must never run unprompted.
[[ "$(grep -Fc 'ask_yes_no "A managed compositor profile is missing the shared swayidle dependency' "$RUNTIME")" == 1 ]] ||
  fail 'recovery swayidle repair is not approval-gated'

# ------------------------------------------------- runtime repair behaviour
# Extract the contiguous swayidle repair helpers (pacman-bin selection,
# executable verification, managed-profile detection, need detection and the
# repair itself) exactly as the runtime defines them.
start_line="$(grep -Fn 'swayidle_repair_pacman_bin() {' "$RUNTIME" | cut -d: -f1)"
ensure_line="$(grep -Fn 'ensure_swayidle_for_managed_profiles() {' "$RUNTIME" | cut -d: -f1)"
end_line="$(awk -v s="$ensure_line" 'NR>s && /^}$/{print NR; exit}' "$RUNTIME")"
[[ -n $start_line && -n $ensure_line && -n $end_line ]] ||
  fail 'Missing swayidle repair helper definitions'
sed -n "${start_line},${end_line}p" "$RUNTIME" >"$tmp/functions.sh"
for fn in swayidle_repair_pacman_bin swayidle_dependency_present \
  swayidle_managed_profile_installed swayidle_repair_is_needed \
  ensure_swayidle_for_managed_profiles; do
  grep -Fq "${fn}()" "$tmp/functions.sh" || fail "Missing ${fn} in extracted repair helpers"
done
bash -n "$tmp/functions.sh"
# Extract the approval-gated recovery repair block verbatim.
gate_start="$(grep -Fn 'if swayidle_repair_is_needed; then' "$RUNTIME" | cut -d: -f1)"
gate_end="$(awk -v s="$gate_start" 'NR>s && $0=="    fi"{print NR; exit}' "$RUNTIME")"
[[ -n $gate_start && -n $gate_end ]] || fail 'Missing recovery repair approval gate'
sed -n "${gate_start},${gate_end}p" "$RUNTIME" >"$tmp/gate.sh"
bash -n "$tmp/gate.sh"
# The repair and its gate must never touch the interrupted-transaction
# journal; only update_transaction.py recover may resolve it.
if grep -Fq 'compositor-transaction' "$tmp/functions.sh" "$tmp/gate.sh"; then
  fail 'swayidle repair helpers reference the transaction journal'
fi
# shellcheck source=/dev/null
source "$tmp/functions.sh"
log() { :; }
# The real runtime die exits; simulate that so failure paths propagate.
die() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
record_managed_packages() { printf '%s\n' "$*" >>"$tmp/ledger"; }
run_update_root() { "$@"; }
update_pacman_install_with_404_recovery() {
  [[ $1 == root ]] || return 1
  local bin="$2"
  shift 2
  local -a flags=(-S --needed --noconfirm)
  if [[ ${1:-} == --force-reinstall ]]; then
    flags=(-S --noconfirm)
    shift
  fi
  [[ $# -eq 1 && $1 == swayidle ]] || return 1
  "$bin" "${flags[@]}" "$1"
}

state="$tmp/state"
mkdir -p -- "$state/home/.local/state/awtarchy"
cat >"$tmp/pacman-runtime" <<'PACMAN'
#!/usr/bin/env bash
set -euo pipefail
state="$SWAYIDLE_TEST_STATE"
if [[ ${1:-} == -Qq ]]; then
  case ${2:-} in
    swayidle) [[ -f $state/swayidle ]] ;;
    sway) [[ -f $state/sway ]] ;;
    umbriel|umbriel-git) [[ -f $state/umbriel ]] ;;
    *) exit 1 ;;
  esac
elif [[ ${1:-} == -S && $* == *swayidle* ]]; then
  printf '%s\n' "$*" >>"$state/calls"
  [[ ! -f $state/fail_install ]] || exit 1
  printf 'installed\n' >"$state/swayidle"
  # fail_reinstall simulates a transaction that reports success while the
  # executable is still missing, so post-install verification must fail.
  if [[ ! -f $state/fail_reinstall ]]; then
    printf '#!/bin/sh\n' >"$state/swayidle-bin"
    chmod +x "$state/swayidle-bin"
  fi
else
  printf 'Unexpected pacman arguments: %s\n' "$*" >&2
  exit 1
fi
PACMAN
chmod +x "$tmp/pacman-runtime"
export SWAYIDLE_TEST_STATE="$state"
export AWTARCHY_TEST_PACMAN_BIN="$tmp/pacman-runtime"
export AWTARCHY_TEST_TARGET_HOME="$tmp/state/home"
export AWTARCHY_TEST_ARCHIVE="$tmp/archive"
export AWTARCHY_TEST_SWAYIDLE_BIN="$state/swayidle-bin"
HOME_DIR="$tmp/state/home"

# Already installed: no transaction, even for a managed profile.
printf 'installed\n' >"$state/swayidle"
printf '#!/bin/sh\n' >"$state/swayidle-bin"
chmod +x "$state/swayidle-bin"
printf 'installed\n' >"$state/sway"
printf '{}\n' >"$HOME_DIR/.local/state/awtarchy/sway-managed-baseline.json"
( ensure_swayidle_for_managed_profiles ) || fail 'installed swayidle failed repair check'
[[ ! -e $state/calls ]] || fail 'installed swayidle triggered an installation'

# #65 review: the executable override hook is honored only inside the
# isolated fixture (stub pacman + /tmp target home + archive). Outside
# those conditions the real /usr/bin/swayidle must be checked instead,
# regardless of whether this host happens to have sway installed.
: >"$tmp/fixture-present-swayidle-bin"
chmod 0755 "$tmp/fixture-present-swayidle-bin"
(
  unset AWTARCHY_TEST_ARCHIVE
  if [[ -x /usr/bin/swayidle ]]; then
    # Gated: the real executable check runs and passes. An ungated hook
    # pointing at a missing file would wrongly fail.
    export AWTARCHY_TEST_SWAYIDLE_BIN="$tmp/fixture-missing-swayidle-bin"
    swayidle_dependency_present "$tmp/pacman-runtime"
  else
    # Gated: the real executable check fails. An ungated hook pointing at
    # the executable fixture would wrongly pass.
    export AWTARCHY_TEST_SWAYIDLE_BIN="$tmp/fixture-present-swayidle-bin"
    ! swayidle_dependency_present "$tmp/pacman-runtime"
  fi
) || fail 'test executable hook was not gated to the isolated fixture'

# Managed Sway profile lost swayidle: repair once and record ownership.
rm -f "$state/swayidle"
( ensure_swayidle_for_managed_profiles ) || fail 'missing swayidle could not be repaired'
[[ -f $state/swayidle ]] || fail 'swayidle missing after repair'
[[ $(wc -l <"$state/calls") == 1 ]] || fail 'expected exactly one swayidle installation'
grep -Fxq swayidle "$tmp/ledger" || fail 'swayidle not recorded as managed'

# Managed Umbriel trial profile (umbriel-git + trial baseline) also repairs.
rm -f "$state/swayidle" "$state/sway" "$HOME_DIR/.local/state/awtarchy/sway-managed-baseline.json"
printf 'installed\n' >"$state/umbriel"
printf '{}\n' >"$HOME_DIR/.local/state/awtarchy/umbriel-trial-baseline.json"
( ensure_swayidle_for_managed_profiles ) || fail 'Umbriel swayidle repair failed'
[[ $(wc -l <"$state/calls") == 2 ]] || fail 'Umbriel profile did not trigger exactly one installation'

# No managed profile and no baseline: swayidle stays untouched.
rm -f "$state/swayidle" "$state/umbriel" "$HOME_DIR/.local/state/awtarchy/umbriel-trial-baseline.json"
( ensure_swayidle_for_managed_profiles ) || fail 'unmanaged system must skip repair'
[[ $(wc -l <"$state/calls") == 2 ]] || fail 'unmanaged system triggered an installation'

# Compositor installed without a managed baseline: still unmanaged, skip.
printf 'installed\n' >"$state/sway"
( ensure_swayidle_for_managed_profiles ) || fail 'unmanaged sway install must skip repair'
[[ $(wc -l <"$state/calls") == 2 ]] || fail 'unmanaged sway install triggered an installation'

# A symlinked baseline is not a managed profile.
printf 'installed\n' >"$state/umbriel"
rm -f "$HOME_DIR/.local/state/awtarchy/umbriel-trial-baseline.json"
ln -s /dev/null "$HOME_DIR/.local/state/awtarchy/umbriel-trial-baseline.json"
( ensure_swayidle_for_managed_profiles ) || fail 'symlinked baseline must skip repair'
rm -f "$HOME_DIR/.local/state/awtarchy/umbriel-trial-baseline.json" "$state/umbriel" "$state/sway"
[[ $(wc -l <"$state/calls") == 2 ]] || fail 'symlinked baseline triggered an installation'

# Failed installation is a hard error, not a silent skip.
rm -f "$state/calls"
printf 'installed\n' >"$state/sway"
printf '{}\n' >"$HOME_DIR/.local/state/awtarchy/sway-managed-baseline.json"
printf 'fail\n' >"$state/fail_install"
if ( ensure_swayidle_for_managed_profiles ) 2>/dev/null; then
  fail 'failed swayidle installation was not reported'
fi
rm -f "$state/fail_install"
( ensure_swayidle_for_managed_profiles ) || fail 'retry after failed install failed'
[[ $(wc -l <"$state/calls") == 2 ]] || fail 'retry did not perform exactly two transactions'

# #65 review: the forced reinstall must go through the same bounded 404
# recovery wrapper as the fresh install, never a bare run_update_root call.
grep -Fq 'update_pacman_install_with_404_recovery root "$pacman_bin" --force-reinstall swayidle' \
  "$RUNTIME" ||
  fail 'forced swayidle reinstall bypasses the bounded 404 recovery'

# Registered but executable missing: --needed would skip it, so the repair
# must force a plain reinstall and verify the executable is restored (#65).
rm -f "$state/swayidle-bin" "$state/calls"
( ensure_swayidle_for_managed_profiles ) ||
  fail 'registered swayidle with missing executable was not reinstalled'
grep -Fxq -- '-S --noconfirm swayidle' "$state/calls" ||
  fail 'missing executable did not trigger a forced reinstall'
[[ -x $state/swayidle-bin ]] || fail 'reinstall did not restore the swayidle executable'

# #65 review: the reinstall repair must preserve existing ownership records
# and re-record swayidle itself, not drop or replace the ownership manifest.
printf '%s\n' swaylock >"$tmp/ledger"
rm -f "$state/swayidle-bin" "$state/calls"
( ensure_swayidle_for_managed_profiles ) ||
  fail 'reinstall repair failed with a seeded ownership manifest'
grep -Fxq swaylock "$tmp/ledger" ||
  fail 'reinstall repair dropped an existing ownership record'
grep -Fxq swayidle "$tmp/ledger" ||
  fail 'reinstall repair did not record swayidle ownership'

# An unverifiable repair is a hard error with an actionable diagnostic.
rm -f "$state/swayidle-bin" "$state/calls"
printf 'fail\n' >"$state/fail_reinstall"
if err="$(ensure_swayidle_for_managed_profiles 2>&1 >/dev/null)"; then
  fail 'unverifiable swayidle repair was not reported'
fi
grep -Fq 'could not be verified' <<<"$err" ||
  fail 'verification failure lacked an actionable diagnostic'
rm -f "$state/fail_reinstall"
( ensure_swayidle_for_managed_profiles ) || fail 'repair with restored executable failed'
[[ -x $state/swayidle-bin ]] || fail 'retry did not restore the swayidle executable'

# Need detection gates the pre-approval prompt without any transaction.
if swayidle_repair_is_needed; then
  fail 'healthy system reported a swayidle repair need'
fi
rm -f "$state/swayidle" "$state/swayidle-bin" "$state/calls"
swayidle_repair_is_needed || fail 'missing swayidle on managed profile not reported as needed'
[[ ! -e $state/calls ]] || fail 'need detection performed a transaction'
printf 'installed\n' >"$state/swayidle"
rm -f "$state/sway" "$HOME_DIR/.local/state/awtarchy/sway-managed-baseline.json"
if swayidle_repair_is_needed; then
  fail 'unmanaged system reported a swayidle repair need'
fi

# Recovery approval gate: silent when no repair is needed, a hard stop on
# decline, and repair only after explicit approval (or --yes).
run_recovery_gate() {
  local need_rc="$1" ask_rc="$2"
  (
    swayidle_repair_is_needed() { return "$need_rc"; }
    ask_yes_no() { printf 'prompt\n' >"$tmp/gate-state/prompted"; return "$ask_rc"; }
    ensure_swayidle_for_managed_profiles() { printf 'repair\n' >"$tmp/gate-state/repaired"; }
    die() { printf 'GATE-DIE: %s\n' "$*" >"$tmp/gate-state/died"; exit 1; }
    # shellcheck source=/dev/null
    source "$tmp/gate.sh"
  )
}
mkdir -p "$tmp/gate-state"
run_recovery_gate 1 0 || fail 'gate failed while no repair is needed'
[[ ! -e $tmp/gate-state/prompted && ! -e $tmp/gate-state/repaired ]] ||
  fail 'gate prompted or repaired while no repair is needed'
rm -f "$tmp/gate-state"/*
if run_recovery_gate 0 1; then
  fail 'declined swayidle repair did not stop recovery'
fi
[[ -e $tmp/gate-state/died && ! -e $tmp/gate-state/repaired ]] ||
  fail 'declined repair must abort before any transaction'
grep -Fq 'Declined swayidle repair' "$tmp/gate-state/died" ||
  fail 'decline path lacked its diagnostic'
rm -f "$tmp/gate-state"/*
run_recovery_gate 0 0 || fail 'approved swayidle repair did not run'
if [[ ! -e $tmp/gate-state/prompted ]]; then
  fail 'gate did not ask for approval'
fi
[[ -e $tmp/gate-state/repaired ]] || fail 'approved repair did not invoke the repair'
rm -rf "$tmp/gate-state"

# The repair must leave an interrupted-transaction journal untouched; only
# update_transaction.py recover may resolve it.
journal_dir="$tmp/state-journal"
mkdir -p "$journal_dir"
printf 'pending\n' >"$journal_dir/compositor-transaction"
rm -f "$state/swayidle" "$state/swayidle-bin" "$state/calls"
printf 'installed\n' >"$state/sway"
printf '{}\n' >"$HOME_DIR/.local/state/awtarchy/sway-managed-baseline.json"
( ensure_swayidle_for_managed_profiles ) || fail 'repair with journal present failed'
[[ $(cat "$journal_dir/compositor-transaction") == pending ]] ||
  fail 'swayidle repair modified the transaction journal'
printf '%s\n' 'PASS: runtime swayidle repair for managed Sway/Umbriel profiles.'

# --------------------------------------- compositor manager preservation
# Extract the real helper functions; the CLI body needs root-owned state.
awk '/^installed\(\) \{/,/^}$/' "$MANAGER" >"$tmp/manager-functions.sh"
awk '/^[[:space:]]*drop_pkg\(\) \{/,/^}$/' "$MANAGER" >>"$tmp/manager-functions.sh"
awk '/^another_compositor_installed\(\) \{/,/^}$/' "$MANAGER" >>"$tmp/manager-functions.sh"
[[ -s "$tmp/manager-functions.sh" ]] || fail 'Missing compositor manager helpers'
grep -Fq 'shared_dep()' "$tmp/manager-functions.sh" ||
  fail 'shared_dep was not extracted with installed()/owned()'
grep -Fq 'another_compositor_installed()' "$tmp/manager-functions.sh" ||
  fail 'another_compositor_installed was not extracted with the manager helpers'
bash -n "$tmp/manager-functions.sh"
(
  # shellcheck source=/dev/null
  source "$tmp/manager-functions.sh"
  set -euo pipefail
  mstate="$tmp/mstate"
  mkdir -p -- "$mstate"
  ledger="$tmp/ledger-manager"
  # swayidle and hyprpicker are explicitly tracked by the managed profiles
  # (#65 scenario): tracked shared dependencies must still be preserved on
  # removal.
  printf '%s\n' swayidle hyprpicker swaylock nwg-displays sway hyprland >"$ledger"
  for pkg in swayidle hyprpicker swaylock nwg-displays sway hyprland xdg-desktop-portal-wlr; do
    printf 'installed\n' >"$mstate/$pkg"
  done
  sudo() { "$@"; }
  # shellcheck disable=SC2034 # consumed by the extracted drop_pkg
  cat >"$tmp/fake-pacman" <<'PACMAN'
#!/usr/bin/env bash
set -euo pipefail
mstate="$MANAGER_TEST_STATE"
if [[ ${1:-} == -Qq ]]; then
  [[ -f $mstate/${2:-} ]] || exit 1
elif [[ ${1:-} == -R && ${2:-} == --print ]]; then
  printf '%s\n' "${@: -1}"
elif [[ ${1:-} == -R && ${2:-} == --noconfirm ]]; then
  pkg="${@: -1}"
  rm -f -- "$mstate/$pkg"
  printf '%s\n' "$pkg" >>"$mstate/removals"
else
  printf 'Unexpected pacman arguments: %s\n' "$*" >&2
  exit 1
fi
PACMAN
  chmod +x "$tmp/fake-pacman"
  export PATH="$tmp:$PATH"
  export MANAGER_TEST_STATE="$mstate"
  ln -sf "$tmp/fake-pacman" "$tmp/pacman"
  # The manager calls bare "pacman"/"sudo"; the stubs above isolate both.
  # Preview classification with the real shared_dep()/owned() helpers.
  packages='swaybg swayidle swaylock nwg-displays xdg-desktop-portal-wlr sway'
  preview="$(
    for pkg in $packages; do
      if ! installed "$pkg"; then printf 'Absent: %s\n' "$pkg"
      elif shared_dep "$pkg"; then printf 'Preserving shared dependency: %s\n' "$pkg"
      elif owned "$pkg"; then printf 'Eligible (Awtarchy-owned): %s\n' "$pkg"
      else printf 'PRESERVE untracked: %s\n' "$pkg"; fi
    done
  )"
  grep -Fxq 'Preserving shared dependency: swayidle' <<<"$preview" ||
    fail 'preview does not classify swayidle as a preserved shared dependency'
  grep -Fxq 'Eligible (Awtarchy-owned): swaylock' <<<"$preview" ||
    fail 'preview no longer classifies owned sway packages as eligible'
  # Apply the removal exactly as the manager does: compositor first, then
  # optional packages with the same shared_dep protection.
  drop_pkg sway || exit 1
  for pkg in $packages; do
    [[ "$pkg" == sway ]] && continue
    if shared_dep "$pkg"; then continue; fi
    drop_pkg "$pkg" || exit 1
  done
  [[ -f $mstate/swayidle ]] || fail 'apply removed shared dependency swayidle'
  grep -Fxq swayidle "$ledger" || fail 'apply dropped swayidle from the ownership ledger'
  [[ ! -e $mstate/sway ]] || fail 'apply did not remove the sway compositor'
  [[ ! -e $mstate/swaylock ]] || fail 'apply did not remove owned swaylock'
  [[ ! -e $mstate/nwg-displays ]] || fail 'apply did not remove owned nwg-displays'
  [[ -f $mstate/xdg-desktop-portal-wlr ]] ||
    fail 'apply removed an untracked package'
  if grep -Fxq swayidle "$mstate/removals"; then
    fail 'pacman was asked to remove swayidle'
  fi
  # hyprpicker is explicitly required by both Sway and Umbriel (#65): it is a
  # protected shared dependency and must survive compositor removal.
  shared_dep hyprpicker || fail 'hyprpicker is not a protected shared dependency'
  [[ -f $mstate/hyprpicker ]] || fail 'hyprpicker did not survive Sway removal'
  if grep -Fxq hyprpicker "$mstate/removals"; then
    fail 'pacman was asked to remove hyprpicker'
  fi
  # Last-compositor guard: refusing removal when nothing else remains, while
  # an installed Umbriel (umbriel or umbriel-git) counts as valid (#65).
  rm -f -- "$mstate/hyprland"
  if another_compositor_installed sway; then
    fail 'guard allowed removal with no other compositor installed'
  fi
  printf 'installed\n' >"$mstate/umbriel"
  another_compositor_installed sway || fail 'guard ignored installed umbriel'
  rm -f -- "$mstate/umbriel"
  printf 'installed\n' >"$mstate/umbriel-git"
  another_compositor_installed sway || fail 'guard ignored installed umbriel-git'
  if another_compositor_installed umbriel-git; then
    fail 'guard allowed removing the only remaining compositor'
  fi
  # Non-shared sway package list must still contain swayidle (issue contract).
  grep -Fq 'swaybg swayidle swaylock' "$MANAGER" || exit 1
)
printf '%s\n' 'PASS: Sway removal preserves swayidle/hyprpicker and the guard recognizes Umbriel.'
printf '%s\n' 'PASS: swayidle shared-dependency protection and managed-profile repair.'