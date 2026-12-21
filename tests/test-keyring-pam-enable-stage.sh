#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

# Issue #104 regression: enable_keyring_pam_stage must refuse symlinked PAM
# paths, back up the live file once, and replace it with an atomic same-
# directory rename instead of truncating /etc/pam.d/login in place. A corrupt
# PAM file can break TTY logins system-wide, so the write path is safety
# critical.

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

[[ -f "$RUNTIME" ]] || fail "missing runtime: $RUNTIME"

# --- Contract: the in-place truncating write must be gone -----------------
stage_src="$(sed -n '/^enable_keyring_pam_stage() {/,/^}/p' "$RUNTIME")"
[[ -n "$stage_src" ]] || fail "could not extract enable_keyring_pam_stage"
grep -Fq 'mv -Tf' <<<"$stage_src" ||
    fail "enable stage does not finish with an atomic rename"
grep -Fq 'install -m "$mode" -o "$owner" -g "$group"' <<<"$stage_src" ||
    fail "enable stage does not preserve the live file's mode/owner"
grep -Fq 'Refusing symbolic-link GNOME Keyring PAM path' <<<"$stage_src" ||
    fail "enable stage lacks symlink refusal"
if grep -Eq 'cp "\$tmpfile" /etc/pam\.d/login' <<<"$stage_src"; then
    fail "enable stage still truncates /etc/pam.d/login in place"
fi

# --- Harness: extract the stage, stub logging, mock /tmp PAM trees --------
TMPROOT="$(mktemp -d /tmp/awtarchy-pam-test.XXXXXX)" ||
    fail "could not create a /tmp test root"
trap 'rm -rf -- "$TMPROOT"' EXIT

{
    printf '%s\n' 'log() { :; }'
    printf '%s\n' 'warn() { printf "WARN: %s\n" "$*" >&2; }'
    printf '%s\n' 'die() { printf "ERROR: %s\n" "$*" >&2; exit 1; }'
    printf '%s\n' "$stage_src"
} >"$TMPROOT/stage.sh"
bash -n "$TMPROOT/stage.sh" || fail "extracted stage has a syntax error"

# shellcheck disable=SC1090
source "$TMPROOT/stage.sh"

run_stage() {
    INSTALL_LY="$1"
    ENABLE_KEYRING_PAM="$2"
    AWTARCHY_PAM_DIR="$3"
    enable_keyring_pam_stage
}

base_pam='auth       requisite    pam_nologin.so
session    required     pam_unix.so
'

# --- Scenario A: appends hooks, backs up once, preserves mode ------------
d="$TMPROOT/a"
mkdir -p "$d"
printf '%s' "$base_pam" >"$d/login"
chmod 644 "$d/login"
run_stage 0 1 "$d"
grep -Fq 'auth       optional     pam_gnome_keyring.so' "$d/login" ||
    fail "basic: auth hook missing"
grep -Fq 'session    optional     pam_gnome_keyring.so auto_start' "$d/login" ||
    fail "basic: session hook missing"
grep -Fq 'pam_nologin.so' "$d/login" || fail "basic: original content lost"
[[ -f "$d/login.awtarchy-backup" ]] || fail "basic: backup not created"
if grep -Fq 'pam_gnome_keyring.so' "$d/login.awtarchy-backup"; then
    fail "basic: backup should hold the pre-change original"
fi
[[ "$(stat -c '%a' "$d/login")" == 644 ]] || fail "basic: mode not preserved"
if compgen -G "$d/.login.awtarchy.*" >/dev/null; then
    fail "basic: leftover staging files"
fi

# --- Scenario B: idempotent (second run does not duplicate hooks) --------
d="$TMPROOT/b"
mkdir -p "$d"
printf '%s' "$base_pam" >"$d/login"
chmod 644 "$d/login"
run_stage 0 1 "$d"
first="$(grep -c 'pam_gnome_keyring.so' "$d/login")"
run_stage 0 1 "$d"
second="$(grep -c 'pam_gnome_keyring.so' "$d/login")"
[[ "$first" == "$second" ]] || fail "idempotency: hooks were duplicated"

# --- Scenario C: refuses a symlinked login file --------------------------
d="$TMPROOT/c"
mkdir -p "$d"
printf '%s' "$base_pam" >"$d/real-login"
chmod 644 "$d/real-login"
ln -s "$d/real-login" "$d/login"
run_stage 0 1 "$d"
if grep -Fq 'pam_gnome_keyring.so' "$d/real-login"; then
    fail "symlink: write went through the symlinked login file"
fi
[[ -L "$d/login" ]] || fail "symlink: login should remain a symlink"

# --- Scenario D: refuses a symlinked backup path -------------------------
d="$TMPROOT/d"
mkdir -p "$d"
printf '%s' "$base_pam" >"$d/login"
chmod 644 "$d/login"
printf 'untouched' >"$d/backup-target"
ln -s "$d/backup-target" "$d/login.awtarchy-backup"
run_stage 0 1 "$d"
if grep -Fq 'pam_gnome_keyring.so' "$d/login"; then
    fail "backup-symlink: write proceeded despite a symlinked backup"
fi
[[ "$(cat "$d/backup-target")" == "untouched" ]] ||
    fail "backup-symlink: the symlink target was written"

# --- Scenario E: pre-existing hooks are a no-op (no backup created) ------
d="$TMPROOT/e"
mkdir -p "$d"
printf '%s\nauth       optional     pam_gnome_keyring.so\n' "$base_pam" >"$d/login"
chmod 644 "$d/login"
before="$(cat "$d/login")"
run_stage 0 1 "$d"
after="$(cat "$d/login")"
[[ "$before" == "$after" ]] || fail "preexisting-hooks: file was modified"
[[ ! -e "$d/login.awtarchy-backup" ]] ||
    fail "preexisting-hooks: backup created for a no-op change"

# --- Scenario F: Ly install skips the stage ------------------------------
d="$TMPROOT/f"
mkdir -p "$d"
printf '%s' "$base_pam" >"$d/login"
chmod 644 "$d/login"
run_stage 1 1 "$d"
if grep -Fq 'pam_gnome_keyring.so' "$d/login"; then
    fail "ly-skip: hooks added although Ly owns keyring PAM"
fi

# --- Scenario G: disabled feature skips the stage ------------------------
d="$TMPROOT/g"
mkdir -p "$d"
printf '%s' "$base_pam" >"$d/login"
chmod 644 "$d/login"
run_stage 0 0 "$d"
if grep -Fq 'pam_gnome_keyring.so' "$d/login"; then
    fail "disabled: hooks added although ENABLE_KEYRING_PAM=0"
fi

# --- Scenario H: missing login file is handled gracefully ----------------
d="$TMPROOT/h"
mkdir -p "$d"
run_stage 0 1 "$d"   # must warn and return, not crash

printf '%s\n' 'PASS: keyring PAM stage refuses symlinks, backs up once, and replaces atomically'
