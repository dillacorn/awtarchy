#!/usr/bin/env bash
set -euo pipefail
profile="${1:-full}"
case "$profile" in source|full) ;; *) printf 'Invalid focused profile\n' >&2; exit 2 ;; esac
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/repo" "$work/home" "$work/no-sudo"
git archive HEAD | tar -xf - -C "$work/repo"
printf '%s\n' '#!/bin/sh' 'exit 1' > "$work/no-sudo/sudo"
chmod 755 "$work/no-sudo/sudo"
chown -R nobody:nogroup "$work"
runuser -u nobody -- env HOME="$work/home" USER=nobody LOGNAME=nobody PATH="$work/no-sudo:$PATH" PYTHONDONTWRITEBYTECODE=1 bash -euo pipefail -c '
  cd "$1"
  test "$(id -u)" -ne 0
  for file in awtarchy-install.sh local/bin/awtarchy local/share/awtarchy/awtarchy-runtime.sh local/share/awtarchy/awtarchy-compositor-stable.sh config/hypr/scripts/quickshell_update_notifications.sh; do
    bash -n "$file"
  done
  python_tests=(tests/test-private-update-source.py)
  if [[ "$2" == full ]]; then
    python_tests+=(tests/test-sway-stable-source.py tests/test-sway-modes.py tests/test-umbriel-mode-persistence.py tests/test-sway-trial.py tests/test-umbriel-trial.py tests/test-umbriel-config-merge.py)
  fi
  for test in "${python_tests[@]}"; do
    printf "\n=== %s ===\n" "$test"
    python3 "$test"
  done
  shell_tests=(tests/test-awtarchy-command.sh tests/test-awtarchy-git-mode.sh tests/test-git-runtime-selection.sh tests/test-awtarchy-command-shim.sh tests/test-awtarchy-update-notifications.sh tests/test-quickshell-report-hooks.sh tests/test-quickshell-resume-report-hooks.sh tests/test-update-report-stage.sh tests/test-quickshell-resume-recovery.sh tests/test-quickshell-update-atomicity.sh tests/test-install-update-docs.sh)
  if [[ "$2" == full ]]; then
    shell_tests+=(tests/test-submap-persistence.sh tests/test-lua-validation.sh)
  else
    shell_tests+=(tests/test-security-boundaries.sh tests/test-quickshell-production-readiness.sh)
  fi
  for test in "${shell_tests[@]}"; do
    printf "\n=== %s ===\n" "$test"
    bash "$test"
  done
' _ "$work/repo" "$profile"
