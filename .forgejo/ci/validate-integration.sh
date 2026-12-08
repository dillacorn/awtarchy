#!/usr/bin/env bash
# Disposable CI container only. Never run this wrapper on the OMV host.
set -euo pipefail
profile="${1:-full}"
case "$profile" in full|sway|umbriel) ;; *) printf 'Invalid integration profile\n' >&2; exit 2 ;; esac
[[ -f /.dockerenv && ! -S /var/run/docker.sock && ! -e /etc/gitea-runner && $EUID -eq 0 ]]
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/repo" "$work/home" "$work/no-sudo"
git archive HEAD | tar -xf - -C "$work/repo"
# Retain verified Git objects for historical fixture comparisons; no credentials.
cp -a .git "$work/repo/.git"
printf '%s\n' '#!/bin/sh' 'exit 1' >"$work/no-sudo/sudo"
chmod 755 "$work/no-sudo/sudo"
chown -R nobody:nogroup "$work"
runuser -u nobody -- env HOME="$work/home" USER=nobody LOGNAME=nobody PATH="$work/no-sudo:$PATH" PYTHONDONTWRITEBYTECODE=1 bash -euo pipefail -c '
  cd "$1"
  test "$(id -u)" -ne 0
  failed=0
  passed=0
  expected=0
  # Load the complete inventory before launching any subprocess. Tests must
  # never share the descriptor that feeds the list of remaining tests.
  mapfile -t inventory < .forgejo/ci/integration-tests.txt
  selected=()
  for entry in "${inventory[@]}"; do
    read -r runner test extra <<< "$entry"
    [[ -z "$runner" || "$runner" == \#* ]] && continue
    if [[ "$2" == full || "$test" == tests/test-"$2"-* || "$test" == tests/test-compositor-* || "$test" == tests/test-shared-* || "$test" == tests/test-portal-session.py || "$test" == tests/test-idle-media-parity.py || "$test" == tests/test-keyboard-lock-state.py || "$test" == tests/test-security-boundaries.sh || "$test" == tests/test-quickshell-production-readiness.sh ]]; then
      selected+=("$entry")
    fi
  done
  inventory=("${selected[@]}")
  for entry in "${inventory[@]}"; do
    read -r runner test extra <<< "$entry"
    [[ -z "$runner" || "$runner" == \#* ]] && continue
    [[ -z "$extra" && "$test" == tests/test-* && -f "$test" ]] || { printf "Invalid test inventory\n" >&2; exit 2; }
    case "$runner" in bash|python3|lua5.4) ;; *) exit 2 ;; esac
    expected=$((expected + 1))
  done
  (( expected > 0 ))
  for entry in "${inventory[@]}"; do
    read -r runner test extra <<< "$entry"
    [[ -z "$runner" || "$runner" == \#* ]] && continue
    printf "\n=== %s %s ===\n" "$runner" "$test"
    if "$runner" "$test" </dev/null; then
      passed=$((passed + 1))
    else
      failed=$((failed + 1))
      printf "FAIL: %s\n" "$test"
    fi
  done
  printf "\nIntegration totals: %s passed, %s failed, %s expected\n" "$passed" "$failed" "$expected"
  (( passed + failed == expected && failed == 0 ))
' _ "$work/repo" "$profile"
