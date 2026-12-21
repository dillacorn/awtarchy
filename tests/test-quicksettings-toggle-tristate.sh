#!/usr/bin/env bash
# Regression coverage for issue #111: the Quick Settings toggle must never
# launch a duplicate window when the existing-window query fails.
#
# close_existing_quicksettings previously conflated "hyprctl query failed"
# with "no matching window" (both returned 1), so launch_terminal exec'd a
# duplicate --ui on any query failure. The shipped fix is a tri-state
# contract: 0 = matched window closed, 1 = no match, 2 = query/close failed.
# launch_terminal only launches on 1; on 2 it notifies and stops. This test
# drives the real core and wrapper scripts with stubbed hyprctl/python/foot.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
CORE="${ROOT}/config/hypr/scripts/hypr_quicksettings_core.sh"
WRAPPER="${ROOT}/config/hypr/scripts/hypr_quicksettings.sh"

TMP="$(mktemp -d)"
cleanup() { rm -rf -- "$TMP"; }
trap cleanup EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

mkdir -p -- "$TMP/bin"

cat >"$TMP/bin/hyprctl" <<'EOF'
#!/usr/bin/env bash
log="${QUICKSETTINGS_TEST_LOG:-/dev/null}"
case "${1:-}" in
  -j)
    case "${QUICKSETTINGS_TEST_MODE:-}" in
      query-fail) exit 1 ;;
      malformed) printf 'not json\n' ;;
      no-match) printf '[]\n' ;;
      match|close-fail)
        printf '[{"class":"other","address":"0xaaa"},{"class":"hypr_quicksettings","address":"0xbbb"}]\n'
        ;;
      *) exit 64 ;;
    esac
    ;;
  dispatch)
    printf 'dispatch %s\n' "${2:-}" >>"$log"
    if [[ "${QUICKSETTINGS_TEST_MODE:-}" == "close-fail" ]]; then
      exit 1
    fi
    ;;
  notify)
    printf 'notify %s\n' "$*" >>"$log"
    ;;
  *) exit 0 ;;
esac
EOF

cat >"$TMP/bin/python" <<'EOF'
#!/usr/bin/env bash
exec python3 "$@"
EOF

cat >"$TMP/bin/foot" <<'EOF'
#!/usr/bin/env bash
printf 'foot %s\n' "$*" >>"${QUICKSETTINGS_TEST_LOG:-/dev/null}"
EOF

chmod +x "$TMP/bin/hyprctl" "$TMP/bin/python" "$TMP/bin/foot"

# run_toggle <script> <mode> <expected-rc> <expect-foot:yes|no> <label>
run_toggle() {
  local script="$1" mode="$2" expected_rc="$3" expect_foot="$4" label="$5"
  local rc=0
  : >"$TMP/log"
  PATH="$TMP/bin:$PATH" \
  QUICKSETTINGS_TEST_MODE="$mode" \
  QUICKSETTINGS_TEST_LOG="$TMP/log" \
    bash "$script" </dev/null >"$TMP/out" 2>&1 || rc=$?
  [[ "$rc" == "$expected_rc" ]] \
    || fail "$label: expected rc $expected_rc, got $rc (output: $(cat "$TMP/out"))"
  if [[ "$expect_foot" == yes ]]; then
    grep -q '^foot --app-id=hypr_quicksettings ' "$TMP/log" \
      || fail "$label: expected a foot launch, log: $(cat "$TMP/log")"
  else
    if grep -q '^foot ' "$TMP/log"; then
      fail "$label: launched a duplicate UI, log: $(cat "$TMP/log")"
    fi
  fi
}

for script in "$CORE" "$WRAPPER"; do
  name="$(basename "$script")"

  # Query failure: tri-state 2; never launch a duplicate; notify the user.
  run_toggle "$script" query-fail 2 no "$name query-fail"
  grep -q 'could not verify existing windows' "$TMP/out" \
    || fail "$name query-fail: missing user-facing failure message"
  grep -q 'notify .*Quick Settings: window state unavailable' "$TMP/log" \
    || fail "$name query-fail: missing desktop notification"

  # Malformed client JSON: also tri-state 2, never launch.
  run_toggle "$script" malformed 2 no "$name malformed"

  # No matching window: launch exactly one UI.
  run_toggle "$script" no-match 0 yes "$name no-match"

  # Matching window closed: no launch, exact-window close only.
  run_toggle "$script" match 0 no "$name match"
  grep -q 'dispatch hl.dsp.window.close({ window = "address:0xbbb" })' "$TMP/log" \
    || fail "$name match: expected the exact-window close dispatch, log: $(cat "$TMP/log")"
  if grep -q 'address:0xaaa' "$TMP/log"; then
    fail "$name match: closed a non-matching window"
  fi

  # Matched but close failed: tri-state 2, never launch.
  run_toggle "$script" close-fail 2 no "$name close-fail"
done

# The tri-state contract itself, exercised directly on the core function.
cat >"$TMP/probe.sh" <<'EOF'
#!/usr/bin/env bash
set -uo pipefail
source <(sed '/^main "\$@"$/d' "$1")
close_existing_quicksettings
EOF
chmod +x "$TMP/probe.sh"

direct() {
  local mode="$1" expected="$2"
  local rc=0
  PATH="$TMP/bin:$PATH" \
  QUICKSETTINGS_TEST_MODE="$mode" \
  QUICKSETTINGS_TEST_LOG="$TMP/log" \
    bash "$TMP/probe.sh" "$CORE" || rc=$?
  [[ "$rc" == "$expected" ]] \
    || fail "close_existing_quicksettings $mode: expected $expected, got $rc"
}
: >"$TMP/log"
direct query-fail 2
direct malformed 2
direct no-match 1
direct match 0
direct close-fail 2

# Missing tooling must be a query failure (2), not "no window" (1).
cat >"$TMP/probe-no-tool.sh" <<'EOF'
#!/usr/bin/env bash
set -uo pipefail
source <(sed '/^main "\$@"$/d' "$1")
have_cmd() { return 1; }
close_existing_quicksettings
EOF
chmod +x "$TMP/probe-no-tool.sh"
rc=0
bash "$TMP/probe-no-tool.sh" "$CORE" || rc=$?
[[ "$rc" == 2 ]] || fail "missing tooling must return 2, got $rc"

printf 'PASS: Quick Settings toggle distinguishes closed / no-match / query-failure and never duplicates on failure\n'