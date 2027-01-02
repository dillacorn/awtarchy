#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RECONCILER="${ROOT}/local/share/awtarchy/awtarchy-package-reconcile.sh"
LAUNCHER="${ROOT}/local/bin/awtarchy"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

[[ -f $RECONCILER ]] || fail "package reconciler source is missing"
[[ -x $RECONCILER ]] || fail "package reconciler source is not executable"
bash -n "$RECONCILER"

python3 - "$RECONCILER" <<'PY'
from pathlib import Path
import re
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")
start = text.find("multi_select() {")
if start < 0:
    raise SystemExit("missing multi_select")
search_from = start + len("multi_select() {")
next_function = re.search(
    r"(?m)^[A-Za-z_][A-Za-z0-9_]*\(\) \{$",
    text[search_from:],
)
end = len(text) if next_function is None else search_from + next_function.start()
body = text[start:end]
if "else\n          current=$((${#labels[@]} - 1))" not in body:
    raise SystemExit("multi_select does not wrap Up to the final entry")
if "else\n          current=0" not in body:
    raise SystemExit("multi_select does not wrap Down to the first entry")
PY

grep -Fq 'awtarchy packages' "$LAUNCHER" \
  || fail "launcher help does not expose awtarchy packages"
grep -Fq 'Reconcile packages (install current / remove replaced)' "$LAUNCHER" \
  || fail "maintenance menu does not expose package reconciliation"
grep -Fq 'new_package_reconciler=' "$LAUNCHER" \
  || fail "self-update does not install the package reconciler"
# The installed pacman is always called by absolute path. A PATH shim or
# /usr/sbin-first environment must not disable the non-mutating probe.
grep -Fq '[[ -x /usr/bin/pacman ]]' "$RECONCILER" \
  || fail "mirror probe rejects systems with a real Pacman binary outside PATH preference"

# shellcheck disable=SC2016 # Exact launcher-source text, not shell expansion.
grep -Fq 'if [[ ${2:-} != --review ]]; then' "$LAUNCHER" \
  || fail "awtarchy packages --review may invoke an upgrading mirror repair"

home="${TMP}/home"
fakebin="${TMP}/fakebin"
managed="${TMP}/managed-packages"
runtime="${TMP}/awtarchy-runtime.sh"
mkdir -p "$home/.local/state/awtarchy" "$fakebin"
printf '%s\n' 'is_laptop=true' >"$home/.local/state/awtarchy/hardware-state"
printf '%s\n' waybar >"$managed"

cat >"$runtime" <<'EOF_RUNTIME'
declare -a PKG_GROUPS=(
  "Window Management:quickshell wl-clipboard cliphist optional-window-tool"
  "Utilities:upower polkit python-gobject jq"
)
declare -a PACKAGES_AUR=(
  smtty
)
declare -a FLATPAK_CATALOG=(
  "1|Flatseal|com.github.tchx84.Flatseal"
  "0|Moonlight|com.moonlight_stream.Moonlight"
)
EOF_RUNTIME

cat >"$fakebin/pacman" <<'EOF_PACMAN'
#!/usr/bin/env bash
set -euo pipefail
if [[ -n ${AWTARCHY_TEST_PACMAN_LOG:-} ]]; then
  printf '%s\n' "$*" >>"$AWTARCHY_TEST_PACMAN_LOG"
fi
installed=(quickshell wl-clipboard upower playerctl hyprland-qt-support polkit python-gobject jq waybar mako)
case "${1:-}" in
  -Qq)
    printf '%s\n' "${installed[@]}"
    ;;
  -Q)
    needle="${2:-}"
    for pkg in "${installed[@]}"; do
      [[ $pkg == "$needle" ]] && exit 0
    done
    exit 1
    ;;
  *)
    printf 'unexpected pacman invocation: %q' "$@" >&2
    printf '\n' >&2
    exit 90
    ;;
esac
EOF_PACMAN
chmod +x "$fakebin/pacman"

cat >"$fakebin/systemctl" <<'EOF_SYSTEMCTL'
#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  is-enabled|is-active) exit 1 ;;
  *) exit 0 ;;
esac
EOF_SYSTEMCTL
chmod +x "$fakebin/systemctl"

cat >"$fakebin/flatpak" <<'EOF_FLATPAK'
#!/usr/bin/env bash
set -euo pipefail
if [[ "$*" == *'list --app --columns=application'* ]]; then
  exit 0
fi
exit 0
EOF_FLATPAK
chmod +x "$fakebin/flatpak"

# Conflicting modes must be rejected before inspecting installed packages or
# entering a pacman recovery path, independent of their order.
reject_modes() {
  local error
  if error="$(PATH="$fakebin:/usr/bin:/bin" HOME="$home" AWTARCHY_RUNTIME="$runtime" \
    AWTARCHY_MANAGED_PACKAGES_FILE="$managed" AWTARCHY_PACMAN_RECOVERY_TEST_MODE=1 \
    AWTARCHY_TEST_PACMAN_LOG="$TMP/mixed.log" "$RECONCILER" "$@" 2>&1)"; then
    fail "accepted conflicting package actions: $*"
  fi
  [[ $error == *'cannot be combined'* ]] || fail "late or unexpected failure for $*: $error"
  [[ ! -s "$TMP/mixed.log" ]] || fail "conflicting modes reached pacman: $*"
}
reject_modes --review --migrate-replacements
reject_modes --migrate-replacements --review
reject_modes --review --migrate-lockscreen-retirement
reject_modes --needs-action --review
reject_modes --mirror-report --mirror-repair extra
reject_modes --review --pacman-recovery-run -- -Syu
reject_modes --nvidia-rollback --list --review
reject_modes --kernel-status --migrate-replacements
reject_modes --hyprland-upgrade --mirror-check
reject_modes --umbriel-stable --pacman-recovery-check

output="$({
  PATH="$fakebin:/usr/bin:/bin" \
  HOME="$home" \
  USER=tester \
  AWTARCHY_RUNTIME="$runtime" \
  AWTARCHY_MANAGED_PACKAGES_FILE="$managed" \
  "$RECONCILER" --review
} 2>&1)"

printf '%s\n' "$output" | grep -Fq 'System type: laptop' \
  || fail "review did not reuse saved laptop state"
printf '%s\n' "$output" | grep -Fq 'cliphist' \
  || fail "review did not identify missing cliphist"
printf '%s\n' "$output" | grep -Fxq '  - fd' \
  || fail "review did not identify fd as a required Yazi filename-search dependency"
printf '%s\n' "$output" | grep -Fxq '  - 7zip' \
  || fail "review did not identify 7zip as a required Yazi archive dependency"
printf '%s\n' "$output" | grep -Fq 'waybar' \
  || fail "review did not identify managed retired waybar"
printf '%s\n' "$output" | grep -Fq 'mako' \
  || fail "review did not report installed unowned retired mako"
printf '%s\n' "$output" | grep -Fq 'Ly TTY login manager: not installed' \
  || fail "review did not report Ly state"
printf '%s\n' "$output" | grep -Fq 'Arch catalog packages:' \
  || fail "review did not load the current runtime package catalog"
printf '%s\n' "$output" | grep -Fq 'AUR catalog packages:' \
  || fail "review did not load the current runtime AUR catalog"
printf '%s\n' "$output" | grep -Fq 'Flatpak catalog apps:' \
  || fail "review did not load the current runtime Flatpak catalog"

# Recovery lives in the package reconciler so the existing self-updater ships it
# without adding another installed maintenance component. The normal update path
# already invokes --needs-action before changing configs, so that mode must run
# the pacman sync-database preflight as well.
grep -Fq 'pacman_sync_db_preflight' "$RECONCILER" \
  || fail "package reconciler has no pacman sync database preflight"
grep -Fq 'pacman_install_with_recovery' "$RECONCILER" \
  || fail "package reconciler does not route repository installs through recovery"
grep -Fq 'pacman_sync_db_preflight || true' "$RECONCILER" \
  || fail "--needs-action does not invoke the pacman recovery preflight"

recovery_root="${TMP}/pacman-recovery"
recovery_bin="${recovery_root}/bin"
recovery_sync="${recovery_root}/sync"
recovery_state="${recovery_root}/state"
recovery_log="${recovery_root}/calls.log"
recovery_conf="${recovery_root}/pacman.conf"
mkdir -p "$recovery_bin" "$recovery_sync" "$recovery_state"

cat >"$recovery_conf" <<'EOF_RECOVERY_CONF'
[options]
Architecture = auto

[cachyos-extra-znver4]
Server = https://example.invalid/cachyos/$arch/$repo

[cachyos]
Server = https://example.invalid/cachyos/$arch/$repo

[core]
Server = https://example.invalid/arch/$repo/os/$arch

[extra]
Server = https://example.invalid/arch/$repo/os/$arch

[multilib]
Server = https://example.invalid/arch/$repo/os/$arch
EOF_RECOVERY_CONF

cat >"$recovery_bin/pacman" <<'EOF_RECOVERY_PACMAN'
#!/usr/bin/env bash
set -euo pipefail
: "${RECOVERY_STATE:?}"
: "${RECOVERY_LOG:?}"
: "${RECOVERY_CACHY_RATE_PATH:?}"
repo="$(cat "${RECOVERY_STATE}/repo")"
mode="$(cat "${RECOVERY_STATE}/mode")"
printf 'pacman' >>"$RECOVERY_LOG"
printf '\t%q' "$@" >>"$RECOVERY_LOG"
printf '\n' >>"$RECOVERY_LOG"

config=''
args=("$@")
for (( i=0; i<${#args[@]}; i++ )); do
  if [[ ${args[$i]} == --config && $((i + 1)) -lt ${#args[@]} ]]; then
    config="${args[$((i + 1))]}"
  fi
done

# Exact audit/lib32-audit failures are a separate full-upgrade recovery class.
if [[ $mode == multilib-* ]]; then
  case "${1:-}" in
    -Syu|-Syyu)
      if [[ $mode == multilib-pty || $mode == multilib-pty-interrupt || $mode == multilib-pty-resume ]]; then
        [[ -t 0 && -t 1 && -t 2 ]] || { printf '%s\n' 'full upgrade lost its terminal' >&2; exit 93; }
        printf 'tty\t%s\n' "$1" >>"$RECOVERY_LOG"
        printf 'download 10%%\rdownload 100%%\n'
      fi
      if [[ -f "${RECOVERY_STATE}/removed" ]]; then
        [[ $mode != multilib-final-fails ]] || { printf '%s\n' 'error: final upgrade failed' >&2; exit 48; }
        if [[ $mode == multilib-pty-interrupt ]]; then
          printf '%s\n' 'Interrupt signal received' >&2
          exit 130
        fi
        exit 0
      fi
      [[ $mode != multilib-refresh || $1 != -Syyu ]] || exit 0
      # Real pacman emits the detail via colon_printf on stdout, but the
      # preparation error via pm_printf on stderr. Exercise both stream layouts.
      printf '%s\n' 'error: failed to prepare transaction (could not satisfy dependencies)' >&2
      if [[ $mode == multilib-stderr ]]; then
        printf "%s\n" ":: installing audit (4.2.2-1.1) breaks dependency 'audit=4.2.1' required by lib32-audit" >&2
      elif [[ $mode == multilib-pty* ]]; then
        printf '\033[1m%s\033[0m\n' ":: installing audit (4.2.2-1.1) breaks dependency 'audit=4.2.1' required by lib32-audit"
      else
        printf "%s\n" ":: installing audit (4.2.2-1.1) breaks dependency 'audit=4.2.1' required by lib32-audit"
      fi
      if [[ $mode == multilib-unrelated ]]; then
        printf "%s\n" ":: installing openssl (4.0-1) breaks dependency 'openssl=3.0' required by application" >&2
      fi
      exit 47
      ;;
    -Rc|-R)
      if [[ " $* " == *' --print '* ]]; then
        printf '%s\n' lib32-audit lib32-pam lib32-libcap
        [[ $mode != multilib-required ]] || printf '%s\n' steam
        [[ $mode != multilib-preview-fails || $1 != -R ]] || exit 1
        exit 0
      fi
      [[ $1 == -R && " $* " == *' --noconfirm -- '* ]] || exit 91
      [[ $mode != multilib-remove-fails ]] || exit 1
      : >"${RECOVERY_STATE}/removed"
      exit 0
      ;;
    -Qmq)
      printf '%s\n' lib32-audit lib32-pam
      [[ $mode == multilib-repository ]] || printf '%s\n' lib32-libcap
      exit 0
      ;;
    -Qdq)
      printf '%s\n' lib32-audit lib32-pam
      [[ $mode == multilib-explicit ]] || printf '%s\n' lib32-libcap
      exit 0
      ;;
    -Qq)
      [[ ! -f "${RECOVERY_STATE}/removed" ]]
      exit $?
      ;;
    *) exit 92 ;;
  esac
fi

if [[ ${1:-} == -Sp ]]; then
  # A direct sync query works when the target is absent from pending upgrades.
  case "${*: -1}" in
    glycin)
      printf 'glycin\textra\tglycin-2.2.5-1-x86_64.pkg.tar.zst\tfile:///var/cache/pacman/pkg/glycin-2.2.5-1-x86_64.pkg.tar.zst\n'
      ;;
    glycin-gtk4)
      printf 'glycin-gtk4\textra\tglycin-gtk4-2.2.5-1-x86_64.pkg.tar.zst\thttps://mirror.example.invalid/extra/os/x86_64/glycin-gtk4-2.2.5-1-x86_64.pkg.tar.zst\n'
      ;;
    example)
      printf 'example\textra\texample-1-1-x86_64.pkg.tar.zst\thttps://mirror.example.invalid/extra/os/x86_64/example-1-1-x86_64.pkg.tar.zst\n'
      ;;
    python-yaml)
      printf 'python-yaml\textra\tpython-yaml-6.0.4-1-x86_64.pkg.tar.zst\thttps://mirror.example.invalid/extra/os/x86_64/python-yaml-6.0.4-1-x86_64.pkg.tar.zst\n'
      ;;
    *)
      exit 1
      ;;
  esac
  exit 0
fi

if [[ " $* " == *' -Sup '* || " $* " == *' --print '* ]]; then
  if [[ $(cat "${RECOVERY_STATE}/mode") == mirror-slow-no-print ]]; then
    exit 1
  fi
  if [[ $(cat "${RECOVERY_STATE}/mode") == explicit-404 && " $* " == *' -Sup '* ]]; then
    exit 0
  fi
  if [[ $(cat "${RECOVERY_STATE}/mode") == cached-upgrade ]]; then
    printf 'extra\texample-1-1-x86_64.pkg.tar.zst\tfile:///var/cache/pacman/pkg/example-1-1-x86_64.pkg.tar.zst\n'
  else
    printf 'extra\texample-1-1-x86_64.pkg.tar.zst\thttps://mirror.example.invalid/extra/os/x86_64/example-1-1-x86_64.pkg.tar.zst\n'
  fi
  exit 0
fi

if [[ " $* " == *' -Slq '* ]]; then
  if [[ -f "${RECOVERY_STATE}/repaired" ]]; then
    exit 0
  fi
  printf "error: %s: signature from \"Example Signer <signer@example.invalid>\" is invalid\n" "$repo" >&2
  printf "error: database '%s' is not valid (invalid or corrupted database (PGP signature))\n" "$repo" >&2
  printf '%s\n' 'error: failed to synchronize all databases (unexpected error)' >&2
  exit 42
fi

if [[ " $* " == *' cachyos-rate-mirrors '* ]]; then
  [[ -n $config && -f $config ]] || exit 61
  if grep -Fq "[$repo]" "$config"; then
    printf 'bootstrap config still contains broken repo %s\n' "$repo" >&2
    exit 62
  fi
  grep -Fq '[core]' "$config" || exit 63
  cat >"$RECOVERY_CACHY_RATE_PATH" <<'EOF_RATE'
#!/usr/bin/env bash
set -euo pipefail
printf 'cachy-rate\t%s\n' "$*" >>"${RECOVERY_LOG:?}"
EOF_RATE
  chmod 0755 "$RECOVERY_CACHY_RATE_PATH"
  exit 0
fi

if [[ " $* " == *' reflector '* ]]; then
  exit 64
fi

if [[ " $* " == *' -Syyu '* ]]; then
  : >"${RECOVERY_STATE}/repaired"
  exit 0
fi

if [[ " $* " == *' -Syy '* ]]; then
  : >"${RECOVERY_STATE}/repaired"
  exit 0
fi

if [[ " $* " == *' -Syu '* ]]; then
  if [[ -f "${RECOVERY_STATE}/repaired" ]]; then
    exit 0
  fi
  if [[ $mode == mirror-404 || $mode == explicit-404 ]]; then
    printf "%s\n" "error: failed retrieving file 'example-1-1-x86_64.pkg.tar.zst.sig' from mirror.example.invalid : The requested URL returned error: 404" >&2
    printf '%s\n' 'error: failed to commit transaction (failed to retrieve some files)' >&2
    exit 44
  fi
  if [[ $mode == mirror-slow || $mode == mirror-slow-unmatched || $mode == mirror-slow-no-print ]]; then
    local_file='example-1-1-x86_64.pkg.tar.zst.sig'
    [[ $mode != mirror-slow-unmatched ]] || local_file='untracked-package-1-x86_64.pkg.tar.zst.sig'
    [[ $mode != mirror-slow-no-print ]] || local_file='python-yaml-6.0.4-1-x86_64.pkg.tar.zst.sig'
    printf "error: failed retrieving file '%s' from mirror.example.invalid : Operation too slow. Less than 1 bytes/sec transferred the last 10 seconds\n" "$local_file" >&2
    printf '%s\n' 'error: failed to commit transaction (failed to retrieve some files)' >&2
    exit 45
  fi
  if [[ $mode == package-signature ]]; then
    printf '%s\n' 'error: /var/cache/pacman/pkg/example.pkg.tar.zst is corrupted (invalid or corrupted package (PGP signature))' >&2
    exit 41
  fi
  printf "error: %s: signature from \"Example Signer <signer@example.invalid>\" is invalid\n" "$repo" >&2
  printf "error: database '%s' is not valid (invalid or corrupted database (PGP signature))\n" "$repo" >&2
  printf '%s\n' 'error: failed to synchronize all databases (unexpected error)' >&2
  exit 43
fi

printf 'unexpected recovery pacman invocation: %q' "$@" >&2
printf '\n' >&2
exit 90
EOF_RECOVERY_PACMAN
chmod 0755 "$recovery_bin/pacman"

cat >"$recovery_bin/reflector" <<'EOF_REFLECTOR'
#!/usr/bin/env bash
set -euo pipefail
printf 'reflector\t%s\n' "$*" >>"${RECOVERY_LOG:?}"
EOF_REFLECTOR
chmod 0755 "$recovery_bin/reflector"

cat >"$recovery_bin/pacman-conf" <<'EOF_PACMAN_CONF'
#!/usr/bin/env bash
set -euo pipefail
printf 'pacman-conf\t%s\n' "$*" >>"${RECOVERY_LOG:?}"
[[ ${1:-} == -r && ${2:-} == extra && ${3:-} == Server ]] || exit 66
printf '%s\n' 'https://mirror.example.invalid/extra/os/x86_64'
EOF_PACMAN_CONF
chmod 0755 "$recovery_bin/pacman-conf"

cat >"$recovery_bin/curl" <<'EOF_CURL'
#!/usr/bin/env bash
set -euo pipefail
printf 'curl\t%s\n' "$*" >>"${RECOVERY_LOG:?}"
case "$(cat "${RECOVERY_STATE}/mode")" in
  mirror-404) printf '404' ;;
  *) printf '000' ;;
esac
EOF_CURL
chmod 0755 "$recovery_bin/curl"

run_recovery_check() {
  RECOVERY_STATE="$recovery_state" \
  RECOVERY_LOG="$recovery_log" \
  RECOVERY_CACHY_RATE_PATH="$recovery_bin/cachyos-rate-mirrors" \
  AWTARCHY_PACMAN_RECOVERY_TEST_MODE=1 \
  AWTARCHY_PACMAN_BIN="$recovery_bin/pacman" \
  AWTARCHY_PACMAN_CONF_BIN="$recovery_bin/pacman-conf" \
  AWTARCHY_PACMAN_SYNC_DIR="$recovery_sync" \
  AWTARCHY_PACMAN_CONF="$recovery_conf" \
  AWTARCHY_CACHY_RATE_BIN="$recovery_bin/cachyos-rate-mirrors" \
  AWTARCHY_REFLECTOR_BIN="$recovery_bin/reflector" \
  "$RECONCILER" --pacman-recovery-check
}

run_recovery_pacman() {
  local quoted=""
  local -a command=("$RECONCILER" --pacman-recovery-run -- "$@")
  if [[ ${RECOVERY_USE_PTY:-0} == 1 ]]; then
    printf -v quoted '%q ' "${command[@]}"
    command=(/usr/bin/script --quiet --return --command "$quoted" /dev/null)
  fi
  RECOVERY_STATE="$recovery_state" \
  RECOVERY_LOG="$recovery_log" \
  RECOVERY_CACHY_RATE_PATH="$recovery_bin/cachyos-rate-mirrors" \
  AWTARCHY_PACMAN_RECOVERY_TEST_MODE=1 \
  AWTARCHY_PACMAN_BIN="$recovery_bin/pacman" \
  AWTARCHY_PACMAN_CONF_BIN="$recovery_bin/pacman-conf" \
  AWTARCHY_PACMAN_SYNC_DIR="$recovery_sync" \
  AWTARCHY_PACMAN_CONF="$recovery_conf" \
  AWTARCHY_CACHY_RATE_BIN="$recovery_bin/cachyos-rate-mirrors" \
  AWTARCHY_REFLECTOR_BIN="$recovery_bin/reflector" \
  AWTARCHY_CURL_BIN="$recovery_bin/curl" \
  "${command[@]}"
}

reset_recovery_case() {
  local repo="$1" mode="${2:-database-signature}"
  rm -f -- "$recovery_state/repaired" "$recovery_log" \
    "$recovery_bin/cachyos-rate-mirrors"
  printf '%s\n' "$repo" >"$recovery_state/repo"
  printf '%s\n' "$mode" >"$recovery_state/mode"
  printf 'broken-db\n' >"$recovery_sync/${repo}.db"
  printf 'broken-sig\n' >"$recovery_sync/${repo}.db.sig"
}

reset_recovery_case cachyos-extra-znver4
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_check \
  || fail "CachyOS sync database recovery did not succeed"
[[ ! -e "$recovery_sync/cachyos-extra-znver4.db" ]] \
  || fail "CachyOS recovery did not clear only the broken database cache"
[[ ! -e "$recovery_sync/cachyos-extra-znver4.db.sig" ]] \
  || fail "CachyOS recovery did not clear the broken database signature cache"
grep -Fq $'cachy-rate\t' "$recovery_log" \
  || fail "CachyOS recovery did not rank CachyOS mirrors"
grep -Fq 'cachyos-rate-mirrors' "$recovery_log" \
  || fail "CachyOS recovery did not bootstrap the missing mirror tool"
grep -Fq -- '-Syy' "$recovery_log" \
  || fail "CachyOS recovery did not force a database resync"

reset_recovery_case extra
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_check \
  || fail "Arch sync database recovery did not succeed"
grep -Fq $'reflector\t--verbose --latest 5 --sort rate --save /etc/pacman.d/mirrorlist' "$recovery_log" \
  || fail "Arch recovery did not refresh standard Arch mirrors with reflector"
grep -Fq -- '-Syy' "$recovery_log" \
  || fail "Arch recovery did not force a database resync"

reset_recovery_case core
if AWTARCHY_ASSUME_PACMAN_REPAIR=no run_recovery_check >/dev/null 2>&1; then
  fail "declined pacman recovery unexpectedly succeeded"
fi
[[ -e "$recovery_sync/core.db" && -e "$recovery_sync/core.db.sig" ]] \
  || fail "declining pacman recovery mutated the sync database cache"
[[ ! -s $recovery_log || $(grep -c -- '-Syy' "$recovery_log" || true) -eq 0 ]] \
  || fail "declining pacman recovery forced a database resync"

reset_recovery_case extra package-signature
if AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_pacman -Syu --needed --noconfirm quickshell >/dev/null 2>&1; then
  fail "package-file signature failure was incorrectly treated as a sync database failure"
fi
[[ -e "$recovery_sync/extra.db" && -e "$recovery_sync/extra.db.sig" ]] \
  || fail "package-file signature failure mutated repository sync cache"
if [[ -s $recovery_log ]] && grep -Eq 'cachy-rate|reflector| -Syy ' "$recovery_log"; then
  fail "package-file signature failure triggered mirror/database repair"
fi

reset_recovery_case cachyos-extra-znver4
cat >"$recovery_bin/cachyos-rate-mirrors" <<'EOF_EXISTING_RATE'
#!/usr/bin/env bash
set -euo pipefail
printf 'cachy-rate\t%s\n' "$*" >>"${RECOVERY_LOG:?}"
EOF_EXISTING_RATE
chmod 0755 "$recovery_bin/cachyos-rate-mirrors"
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_pacman -Syu --needed --noconfirm quickshell \
  || fail "pacman command was not retried after successful sync database recovery"
[[ $(grep -c $'pacman\t-Syu' "$recovery_log" || true) -eq 2 ]] \
  || fail "pacman recovery did not retry the original command exactly once"


run_mirror_preflight() {
  local -a mirror_options=("$@")
  (( ${#mirror_options[@]} )) || mirror_options=(--mirror-check)
  RECOVERY_STATE="$recovery_state" \
  RECOVERY_LOG="$recovery_log" \
  RECOVERY_CACHY_RATE_PATH="$recovery_bin/cachyos-rate-mirrors" \
  AWTARCHY_PACMAN_RECOVERY_TEST_MODE=1 \
  AWTARCHY_PACMAN_BIN="$recovery_bin/pacman" \
  AWTARCHY_PACMAN_CONF_BIN="$recovery_bin/pacman-conf" \
  AWTARCHY_PACMAN_SYNC_DIR="$recovery_sync" \
  AWTARCHY_PACMAN_CONF="$recovery_conf" \
  AWTARCHY_CACHY_RATE_BIN="$recovery_bin/cachyos-rate-mirrors" \
  AWTARCHY_REFLECTOR_BIN="$recovery_bin/reflector" \
  AWTARCHY_CURL_BIN="$recovery_bin/curl" \
  "$RECONCILER" "${mirror_options[@]}"
}

reset_recovery_case extra mirror-404
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report 2>&1)" \
  || fail "read-only mirror report unexpectedly failed"
grep -Fq 'DETECTED: HTTP 404 for repository extra' <<<"$report" \
  || fail "read-only report did not identify the simulated 404"
grep -Fq 'No sudo, package upgrades, database changes, or mirrorlist edits' <<<"$report" \
  || fail "read-only report did not confirm its non-mutating mode"
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "read-only mirror report called mutating commands"
fi

reset_recovery_case extra network-timeout
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report 2>&1)" \
  || fail "read-only report failed on simulated network timeout"
grep -Fq 'NO CONFIRMED 404 in sample' <<<"$report" \
  || fail "read-only report mistook a timeout for HTTP 404"
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "network-timeout report called mutating commands"
fi

reset_recovery_case extra cached-upgrade
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report 2>&1)" \
  || fail "cached archive preflight did not complete"
grep -Fq 'Signature URL:' <<<"$report" && fail "sample mirror report unexpectedly printed target-only diagnostics"
grep -Fq 'https://mirror.example.invalid/extra/os/x86_64/example-1-1-x86_64.pkg.tar.zst.sig' <<<"$report" \
  || fail "cached package URL was not converted into the configured mirror URL"
grep -Fq 'pacman-conf' "$recovery_log" \
  || fail "cached package did not invoke the repo mirror resolver"
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "cached archive read-only preflight mutated system state"
fi

reset_recovery_case extra mirror-404
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report-package example 2>&1)" \
  || fail "targeted read-only mirror report unexpectedly failed"
grep -Fq 'Selected package: example' <<<"$report" \
  || fail "targeted mirror report did not select the expected package"
grep -Fq 'DETECTED: HTTP 404 for repository extra' <<<"$report" \
  || fail "targeted report missed the known signature 404"
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "targeted report called mutating commands"
fi

reset_recovery_case extra mirror-404
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report-package glycin 2>&1)" \
  || fail "exact-name mirror report failed for glycin"
grep -Fq 'Checking exact repository package: glycin' <<<"$report" \
  || fail "explicit glycin package did not use the direct sync query"
grep -Fq -- '-Sp' "$recovery_log" \
  || fail "named mirror report did not call read-only pacman -Sp"
grep -Fq 'Signature URL: https://mirror.example.invalid/extra/os/x86_64/glycin-2.2.5-1-x86_64.pkg.tar.zst.sig' <<<"$report" \
  || fail "glycin report did not select the exact glycin package"
if grep -Fq 'glycin-gtk4' <<<"$report"; then
  fail "glycin report incorrectly selected glycin-gtk4"
fi
if grep -Fq 'glycin-gtk4' "$recovery_log"; then
  fail "glycin report probed the similarly prefixed glycin-gtk4"
fi

reset_recovery_case extra mirror-404
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report-package glycin-gtk4 2>&1)" \
  || fail "exact-name mirror report failed for glycin-gtk4"
grep -Fq 'Signature URL: https://mirror.example.invalid/extra/os/x86_64/glycin-gtk4-2.2.5-1-x86_64.pkg.tar.zst.sig' <<<"$report" \
  || fail "glycin-gtk4 report did not select its own signature"
if grep -Fq 'Signature URL: https://mirror.example.invalid/extra/os/x86_64/glycin-2.2.5-1-x86_64.pkg.tar.zst.sig' <<<"$report"; then
  fail "glycin-gtk4 report selected glycin"
fi

reset_recovery_case extra network-timeout
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report-package example 2>&1)" \
  || fail "targeted report failed on simulated timeout"
grep -Fq 'INCONCLUSIVE: Could not confirm signature availability' <<<"$report" \
  || fail "targeted report mistook network timeout for a broken mirror"

reset_recovery_case extra mirror-404
report="$(AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-report-package absent 2>&1)" \
  || fail "targeted report failed on absent package"
grep -Fq 'NOT FOUND IN SYNC DATABASE: absent' <<<"$report" \
  || fail "targeted report misidentified a missing package"
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "absent package report called mutating commands"
fi

reset_recovery_case extra mirror-404
if AWTARCHY_ASSUME_PACMAN_REPAIR=no run_mirror_preflight --mirror-repair extra; then
  fail "declined manual recovery should return an unsuccessful status"
fi
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "declined manual mirror recovery altered the system"
fi

reset_recovery_case extra mirror-404
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight --mirror-repair extra \
  || fail "approved manual mirror recovery did not complete"
grep -Fq $'reflector\t--protocol https --age 12 --latest 20 --sort rate --save /etc/pacman.d/mirrorlist' "$recovery_log" \
  || fail "approved manual recovery did not refresh mirrors"
grep -Fq -- '-Syyu' "$recovery_log" \
  || fail "approved manual recovery did not run a full Pacman upgrade"

reset_recovery_case extra mirror-404
AWTARCHY_ASSUME_PACMAN_REPAIR=no run_mirror_preflight \
  || fail "read-only mirror preflight failed when repair was declined"
grep -Fq $'curl\t' "$recovery_log" || fail "mirror preflight did not check a package signature"
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "declined mirror repair modified mirrorlist or started full upgrade"
fi

reset_recovery_case extra network-timeout
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight \
  || fail "unreachable mirror preflight unexpectedly failed"
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "network timeout was treated as confirmed mirror HTTP 404"
fi

reset_recovery_case extra mirror-404
if AWTARCHY_ASSUME_PACMAN_REPAIR=no run_recovery_pacman -Syu --needed --noconfirm quickshell >/dev/null 2>&1; then
  fail "declined pacman mirror repair unexpectedly succeeded"
fi
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "declined package-download repair mutated mirrors or upgraded packages"
fi

reset_recovery_case extra mirror-404
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_pacman -Syu --needed --noconfirm quickshell \
  || fail "confirmed mirror HTTP 404 recovery and retry failed"
grep -Fq $'reflector\t--protocol https --age 12 --latest 20 --sort rate --save /etc/pacman.d/mirrorlist' "$recovery_log" \
  || fail "HTTP 404 did not refresh Arch mirrors"
grep -Fq -- '-Syyu' "$recovery_log" || fail "HTTP 404 recovery did not upgrade the system"
[[ $(grep -F $'pacman\t-Syu' "$recovery_log" | grep -Fvc -- '--print' || true) -eq 2 ]] \
  || fail "original failed package command was not retried once"

# A verified low-speed download failure should use the same guarded,
# backed-up mirror refresh as 404 and retry the original command once.
reset_recovery_case extra mirror-slow
if AWTARCHY_ASSUME_PACMAN_REPAIR=no run_recovery_pacman -Syu --needed --noconfirm quickshell >/dev/null 2>&1; then
  fail "declined stalled-mirror repair unexpectedly succeeded"
fi
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "declined stalled-mirror recovery changed mirrors or upgraded packages"
fi

reset_recovery_case extra mirror-slow
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_pacman -Syu --needed --noconfirm quickshell \
  || fail "stalled mirror was not recovered and retried"
grep -Fq $'reflector\t--protocol https --age 12 --latest 20 --sort rate --save /etc/pacman.d/mirrorlist' "$recovery_log" \
  || fail "verified stalled mirror did not refresh Arch mirrors"
grep -Fq -- '-Syyu' "$recovery_log" || fail "stalled mirror repair did not synchronize and upgrade"
[[ $(grep -F $'pacman\t-Syu' "$recovery_log" | grep -Fvc -- '--print' || true) -eq 2 ]] \
  || fail "stalled pacman command was not retried exactly once"

# The full-upgrade --print list can fail after a partial download.
# -Sp must resolve the exact failing file without guessing from the hostname.
reset_recovery_case extra mirror-slow-no-print
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_pacman -Syu --needed --noconfirm quickshell \
  || fail "read-only per-package fallback did not repair the stalled archive"
grep -Fq -- '-Sp' "$recovery_log" \
  || fail "per-package fallback did not query the sync database"
grep -Fq 'python-yaml' "$recovery_log" \
  || fail "hyphenated package name was not resolved"
grep -Fq $'reflector\t--protocol https' "$recovery_log" \
  || fail "verified package did not trigger approved mirror refresh"
grep -Fq -- '-Syyu' "$recovery_log" \
  || fail "per-package recovery omitted required full system upgrade"
[[ $(grep -F $'pacman\t-Syu' "$recovery_log" | grep -Fvc -- '--print' || true) -eq 2 ]] \
  || fail "original pacman command was not retried exactly once after fallback"

# Unknown packages fail closed even if a real mirror hostname appears.
# A recognizable timeout with no matching pending package cannot authorize
# modifying a mirrorlist: it might come from a custom or unrelated repo.
reset_recovery_case extra mirror-slow-unmatched
if AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_pacman -Syu --needed --noconfirm quickshell >/dev/null 2>&1; then
  fail "unverified timeout unexpectedly recovered"
fi
if grep -Eq 'reflector|-Syyu' "$recovery_log"; then
  fail "unmatched stalled package caused unsafe mirror changes"
fi

reset_recovery_case extra explicit-404
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_recovery_pacman -Syu --needed --noconfirm quickshell \
  || fail "404 recovery did not recognize an explicitly selected installation target"
grep -Fq -- '--print' "$recovery_log" \
  || fail "404 recovery failed to reconstruct the original target set"
grep -Fq -- '-Syyu' "$recovery_log" \
  || fail "explicit target recovery did not synchronize and upgrade"

reset_recovery_case extra mirror-404
AWTARCHY_ASSUME_PACMAN_REPAIR=yes run_mirror_preflight \
  || fail "confirmed startup mirror preflight recovery failed"
grep -Fq -- '-Syyu' "$recovery_log" \
  || fail "startup mirror preflight did not perform approved system upgrade"

printf 'PASS: package reconciler, sync DB and opt-in HTTP 404 mirror recovery\n'

# A fresh full refresh is non-destructive; retired foreign library removal
# requires an exact dependency-checked plan and its own approval.
for scenario in refresh remove stderr required repository explicit preview-fails unrelated decline remove-fails final-fails; do
  reset_recovery_case extra "multilib-$scenario"
  rm -f -- "$recovery_state/removed"
  expected=1
  approval=yes
  case "$scenario" in
    refresh|remove|stderr) expected=0 ;;
    decline) approval=no ;;
  esac
  rc=0
  AWTARCHY_ASSUME_MULTILIB_REMOVAL="$approval" run_recovery_pacman -Syu --noconfirm >"$TMP/multilib-output" 2>&1 || rc=$?
  if [[ $expected == 0 ]]; then
    [[ $rc == 0 ]] || { cat "$TMP/multilib-output"; fail "multilib-$scenario failed"; }
  else
    [[ $rc != 0 ]] || fail "multilib-$scenario unexpectedly succeeded"
  fi
  if [[ $scenario == unrelated ]]; then
    [[ $(grep -c $'pacman\t-Syyu' "$recovery_log" || true) == 0 ]] || fail "unrelated conflict triggered refresh"
  else
    [[ $(grep -c $'pacman\t-Syyu' "$recovery_log" || true) == 1 ]] || fail "multilib-$scenario did not refresh exactly once"
  fi
  case "$scenario" in
    remove|stderr|final-fails)
      [[ -f $recovery_state/removed ]] || fail "approved exact library removal missing"
      [[ $(grep -c $'pacman\t-Syu\t' "$recovery_log" || true) == 2 ]] || fail "full upgrade was not retried once after removal"
      ;;
    remove-fails)
      [[ ! -e $recovery_state/removed ]] || fail "failed removal incorrectly recorded success"
      [[ $(grep -c $'pacman\t-Syu\t' "$recovery_log" || true) == 1 ]] || fail "upgrade retried after failed removal"
      ;;
    *)
      [[ ! -e $recovery_state/removed ]] || fail "multilib-$scenario removed packages"
      if grep -Fq $'pacman\t-R\t--noconfirm' "$recovery_log"; then
        fail "multilib-$scenario attempted an unapproved removal"
      fi
      ;;
  esac
  if grep -Eq 'pacman[[:space:]]+(-Rdd|-Rd|-Rns|-Rc[[:space:]]+--noconfirm|-Sy[[:space:]])' "$recovery_log"; then
    fail "multilib recovery bypassed dependency safety or performed a partial sync"
  fi
done
printf '%s\n' 'PASS: bounded full-upgrade recovery for obsolete foreign multilib dependencies'

# Exercise the real util-linux PTY transport, not a mock of isatty. Verify
# live progress bytes, ANSI/CR normalization, bounded interruption, and a
# subsequent upgrade when a previous attempt already removed the blockers.
for scenario in pty pty-interrupt pty-resume; do
  reset_recovery_case extra "multilib-$scenario"
  rm -f -- "$recovery_state/removed"
  if [[ $scenario == pty-resume ]]; then
    : >"$recovery_state/removed"
  fi
  rc=0
  SHELL=/bin/bash RECOVERY_USE_PTY=1 AWTARCHY_ASSUME_MULTILIB_REMOVAL=yes \
    run_recovery_pacman -Syu --noconfirm </dev/null >"$TMP/multilib-pty-output" 2>&1 || rc=$?
  if [[ $scenario == pty-interrupt ]]; then
    [[ $rc == 130 ]] || { cat "$TMP/multilib-pty-output"; fail "PTY cancellation status not preserved: $rc"; }
  else
    [[ $rc == 0 ]] || { cat "$TMP/multilib-pty-output"; fail "multilib-$scenario failed: $rc"; }
  fi
  grep -Fq 'download 10%' "$TMP/multilib-pty-output" || fail "PTY download progress was not displayed"
  grep -Fq 'download 100%' "$TMP/multilib-pty-output" || fail "PTY download completion was not displayed"
  if [[ $scenario == pty-resume ]]; then
    [[ $(grep -c $'tty\t' "$recovery_log" || true) == 1 ]] || fail "resume performed extra upgrades"
    ! grep -Fq $'pacman\t-R\t--noconfirm' "$recovery_log" || fail "resume repeated removal"
  else
    [[ $(grep -c $'tty\t' "$recovery_log" || true) == 3 ]] || fail "upgrade/refresh/retry did not preserve all terminal descriptors"
    [[ $(grep -c $'pacman\t-R\t--noconfirm' "$recovery_log" || true) == 1 ]] || fail "PTY recovery repeated removal"
  fi
done
printf '%s\n' 'PASS: interactive pacman PTY progress, conflict recovery, cancellation and resume'
