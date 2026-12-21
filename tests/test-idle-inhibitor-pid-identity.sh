#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

# Issue #90 regression: stop_managed_processes must kill the pid-file PID
# only while it still belongs to a managed inhibitor. A recycled PID that
# now fronts an unrelated process (here: a process-group leader) must not
# receive SIGTERM/SIGKILL, while a genuine managed holder is still stopped.

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
INHIBITOR="$ROOT/config/awtarchy/scripts/idle_inhibitor_global.sh"
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

[[ -f "$INHIBITOR" ]] || fail "missing inhibitor: $INHIBITOR"

TMP="$(mktemp -d)"
home="$TMP/home"
state_home="$TMP/state"
fake="$TMP/systemd-inhibit"
inhibitor_state="$TMP/inhibitor.pid"
journal_log="$TMP/journal"
mkdir -p "$home" "$state_home"

victim=""
cleanup() {
    if [[ -n "$victim" ]]; then
        kill "$victim" 2>/dev/null || true
    fi
    rm -rf -- "$TMP"
}
trap cleanup EXIT

# Fake systemd-inhibit with the same contract as the persistence test: it
# records its own PID as the lock holder and answers --list while alive.
cat >"$fake" <<'EOF'
#!/usr/bin/env bash
set -Eeuo pipefail
state="${AWTARCHY_IDLE_TEST_INHIBITOR_STATE:?}"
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
EOF
chmod 0755 "$fake"

cat >"$TMP/systemd-cat" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$(cat)" >>"${AWTARCHY_IDLE_TEST_JOURNAL:?}"
EOF
chmod 0755 "$TMP/systemd-cat"

run_idle() {
    local runtime="$1"
    shift
    mkdir -p "$runtime"
    HOME="$home" \
    PATH="$TMP:$PATH" \
    AWTARCHY_IDLE_TEST_JOURNAL="$journal_log" \
    XDG_RUNTIME_DIR="$runtime" \
    XDG_STATE_HOME="$state_home" \
    AWTARCHY_IDLE_STATE_DIR="$state_home/awtarchy" \
    AWTARCHY_IDLE_SYSTEMD_INHIBIT_BIN="$fake" \
    AWTARCHY_IDLE_TEST_INHIBITOR_STATE="$inhibitor_state" \
        bash "$INHIBITOR" "$@"
}

wait_gone() {
    local pid="$1"
    local state
    for _ in {1..150}; do
        kill -0 "$pid" 2>/dev/null || return 0
        state="$(ps -o stat= -p "$pid" 2>/dev/null || true)"
        # Containers without a reaping PID 1 can retain exited orphan zombies.
        [[ "$state" == Z* ]] && return 0
        /bin/sleep 0.02
    done
    return 1
}

# --- Scenario A: a recycled pid-file PID must survive "off" -------------
runtime_a="$TMP/runA"
mkdir -p "$runtime_a"

# The victim leads its own process group (job-control monitor mode), the
# shape that makes the old unconditional process-group kill dangerous.
set -m
/bin/sleep 300 >/dev/null 2>&1 &
victim=$!
set +m
kill -0 "$victim" 2>/dev/null || fail "victim process did not start"
victim_pgid="$(ps -o pgid= -p "$victim" | tr -d '[:space:]')"
[[ "$victim_pgid" == "$victim" ]] ||
    fail "victim is not a process group leader (pgid=$victim_pgid pid=$victim)"

printf '%s\n' "$victim" >"$runtime_a/awtarchy-global-idle-inhibitor.pid"

run_idle "$runtime_a" off || fail "off failed with a recycled pid-file PID"

kill -0 "$victim" 2>/dev/null ||
    fail "recycled pid-file PID was killed (unvalidated process-group kill)"
[[ ! -e "$runtime_a/awtarchy-global-idle-inhibitor.pid" ]] ||
    fail "pid file was not removed after off"

kill "$victim" 2>/dev/null || true
wait_gone "$victim" || fail "victim did not exit during cleanup"
victim=""

# --- Scenario B: a genuine managed holder is still stopped --------------
runtime_b="$TMP/runB"
run_idle "$runtime_b" set-mode keep-awake || fail "keep-awake activation failed"
holder="$(<"$inhibitor_state")"
[[ -n "$holder" ]] || fail "fake inhibitor did not record a holder"
file_pid="$(<"$runtime_b/awtarchy-global-idle-inhibitor.pid")"
[[ "$file_pid" == "$holder" ]] ||
    fail "pid file does not track the holder ($file_pid != $holder)"

run_idle "$runtime_b" off || fail "off failed with a managed inhibitor active"
wait_gone "$holder" || fail "managed inhibitor holder was not stopped by off"
[[ ! -e "$runtime_b/awtarchy-global-idle-inhibitor.pid" ]] ||
    fail "pid file remained after stopping a managed inhibitor"

printf '%s\n' 'PASS: idle inhibitor stops only validated managed processes.'