#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

# Issue #103 regression: the embedded GPU dependency path must never run a
# standalone `pacman -Sy` (the classic Arch partial-upgrade hazard). It must
# full-upgrade before installing driver packages, matching the runtime's
# documented 404-recovery stance.

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

[[ -f "$RUNTIME" ]] || fail "missing runtime: $RUNTIME"

# --- Contract: no reachable standalone `pacman -Sy` invocation -------------
# Comments may discuss the hazard; only real invocations matter. Read into a
# variable first so grep -q cannot SIGPIPE its producer under pipefail.
non_comment_runtime="$(grep -vE '^[[:space:]]*#' "$RUNTIME")"
if grep -Eq 'pacman -Sy\b' <<<"$non_comment_runtime"; then
    fail "runtime still contains a standalone 'pacman -Sy' invocation"
fi

# The GPU dependency path must perform the full upgrade.
grep -Fq 'as_root pacman -Syu --noconfirm' "$RUNTIME" ||
    fail "GPU dependency path does not run 'pacman -Syu --noconfirm'"

# --- Mocked integration: exercise the extracted GPU function --------------
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
CMD_LOG="$TMP/cmds"
: >"$CMD_LOG"

# Extract the function under test from the embedded installer script.
sed -n '/^gpu_dependencies_original_main(){/,/^}/p' "$RUNTIME" >"$TMP/gpu.sh"
[[ -s "$TMP/gpu.sh" ]] || fail "could not extract gpu_dependencies_original_main"
grep -Fq 'gpu_dependencies_original_main(){' "$TMP/gpu.sh" ||
    fail "extracted snippet does not start at the function definition"
bash -n "$TMP/gpu.sh" || fail "extracted GPU function has a syntax error"

# Stub exactly the helpers the default (non-forced, non-VM) path touches.
log() { :; }
warn() { :; }
die() { printf 'die: %s\n' "$*" >&2; exit 1; }
# pacman is present; systemd-detect-virt is "not found" so the VM branch is
# skipped without invoking it.
have() { [[ "${1:-}" == pacman ]]; }
as_root() { local IFS=' '; printf '%s\n' "$*" >>"$CMD_LOG"; }
install_common_base() { :; }
dry_run_banner() { :; }
# No GPU auto-detection: the function returns right after the sync step.
detect_gpu_lines() { printf ''; }

FORCE_GPU=""
DRY_RUN=0
NVIDIA_TOUCHED=0

# shellcheck disable=SC1090
source "$TMP/gpu.sh"
gpu_dependencies_original_main

grep -Fq 'pacman -Syu --noconfirm' "$CMD_LOG" ||
    fail "GPU path did not invoke 'pacman -Syu --noconfirm' (log: $(<"$CMD_LOG"))"
if grep -Eq 'pacman -Sy\b' "$CMD_LOG"; then
    fail "GPU path invoked a standalone 'pacman -Sy' (log: $(<"$CMD_LOG"))"
fi

# A forced-GPU run must also full-upgrade first, never standalone -Sy.
: >"$CMD_LOG"
FORCE_GPU="intel"
install_intel() { :; }
gpu_dependencies_original_main
grep -Fq 'pacman -Syu --noconfirm' "$CMD_LOG" ||
    fail "forced-GPU path did not invoke 'pacman -Syu --noconfirm'"
if grep -Eq 'pacman -Sy\b' "$CMD_LOG"; then
    fail "forced-GPU path invoked a standalone 'pacman -Sy'"
fi

printf '%s\n' 'PASS: GPU dependency path full-upgrades and never runs standalone -Sy'
