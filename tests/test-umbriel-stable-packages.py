#!/usr/bin/env python3
"""Exercise the real stable Umbriel transaction function without host changes."""
import errno
import os
import pty
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "local/share/awtarchy/awtarchy-package-reconcile.sh").read_text()
guard = "umbriel_migration_session_guard() {" + source.split(
    "umbriel_migration_session_guard() {", 1
)[1].split("\n}\n", 1)[0] + "\n}\n"
function = guard + "install_umbriel_stable() {" + source.split(
    "install_umbriel_stable() {", 1
)[1].split("\n}\n", 1)[0] + "\n}\n"
fixture = r'''
set -euo pipefail
installed="$1"
XDG_CURRENT_DESKTOP="$2"
running="$3"
result="$4"
post="$5"
log() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; return 1; }
have() { return 0; }
# Model the real pacman behavior observed on a Git-package installation.
# Targeted queries succeed for provided names, but return the actual name.
pacman() {
  [[ "$1" == -Qq || "$1" == -Q ]] || return 2
  if [[ "$installed" == QUERY_ERROR ]]; then return 2; fi
  local name wanted="${2:-}"
  if [[ -z "$wanted" ]]; then
    for name in $installed; do printf '%s\n' "$name"; done
    return 0
  fi
  for name in $installed; do
    if [[ "$name" == "$wanted" ]]; then printf '%s\n' "$name"; return 0; fi
  done
  for name in $installed; do
    if [[ "$name" == "$wanted-git" ]]; then printf '%s\n' "$name"; return 0; fi
  done
  return 1
}
package_installed() { pacman -Q "$1" >/dev/null 2>&1; }
pgrep() {
  if [[ "$running" == 0 ]]; then printf '%s\n' "${fixture_pids:-1234}"; fi
  return "$running"
}
stat() {
  case "$*" in
    '-c %u -- /proc/1234') printf '%s\n' "${fixture_owner:-$EUID}" ;;
    '-Lc %d:%i -- /proc/1234/exe') printf '%s\n' "${fixture_running_inode:-1:42}" ;;
    '-Lc %d:%i -- /usr/bin/umbriel') printf '%s\n' '1:42' ;;
    *) return 2 ;;
  esac
}
recover_package_disk_headroom() { echo HEADROOM; }
confirm_nvidia_system_upgrade() { echo NVIDIA; }
cleanup_nvidia_pending_snapshot() { echo CLEANUP; }
offer_nvidia_post_upgrade_choice() { echo POST; return "$post"; }
pacman_install_with_recovery() {
  printf 'TRANSACTION %s\n' "$*"
  [[ "$result" != fail ]] || return 1
  [[ "$result" != unchanged ]] || return 0
  if [[ "$result" == query-error ]]; then installed=QUERY_ERROR; return 0; fi
  if [[ "$result" == wrong-provider ]]; then
    installed="umbriel-custom xdg-desktop-portal-umbriel-custom"
    return 0
  fi
  installed="umbriel xdg-desktop-portal-umbriel"
}
'''
# die must behave like the production fatal exit, not a recoverable function.
fixture = fixture.replace('return 1; }\nhave()', 'exit 1; }\nhave()')
def run(installed="", desktop="", running="1", result="ok", post="0", tty=True, **env):
    args = ["bash", "-c", fixture + function + "\ninstall_umbriel_stable\n",
            "fixture", installed, desktop, running, result, post]
    environment = {**os.environ, **env}
    if not tty:
        p = subprocess.run(args, input="", text=True, capture_output=True, timeout=10, env=environment)
        return p.returncode, p.stdout + p.stderr
    master, slave = pty.openpty()
    try:
        p = subprocess.run(args, stdin=slave, stdout=slave, stderr=slave, timeout=10, env=environment)
        os.close(slave)
        slave = None
        chunks = []
        while True:
            try:
                data = os.read(master, 4096)
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                break
            if not data:
                break
            chunks.append(data)
        return p.returncode, b"".join(chunks).decode()
    finally:
        if slave is not None:
            os.close(slave)
        os.close(master)

pair = "umbriel xdg-desktop-portal-umbriel"
legacy = "umbriel-git xdg-desktop-portal-umbriel-git"
transaction = "TRANSACTION -Syu --needed extra/umbriel extra/xdg-desktop-portal-umbriel"
for initial in ("", legacy, "umbriel xdg-desktop-portal-umbriel-git", "umbriel"):
    rc, out = run(initial)
    assert rc == 0 and transaction in out and "POST" in out, (rc, out)
    assert "--noconfirm" not in out and out.count("TRANSACTION") == 1, out
rc, out = run(pair, desktop="Umbriel", tty=False)
assert rc == 0 and "TRANSACTION" not in out, out
for kwargs in ({"desktop": "Umbriel"}, {"running": "0"}, {"running": "2"}, {"tty": False}):
    rc, out = run(legacy, **kwargs)
    assert rc != 0 and "TRANSACTION" not in out, (kwargs, rc, out)
if os.geteuid() != 0:
    active = {"AWTARCHY_UMBRIEL_MIGRATION_PID": "1234", "WAYLAND_DISPLAY": "wayland-1"}
    rc, out = run(legacy, desktop="Umbriel", running="0", **active)
    assert rc == 0 and transaction in out, (rc, out)
    for override in ({"fixture_pids": "1234\n5678"}, {"fixture_owner": "0"},
                     {"fixture_running_inode": "1:99"}, {"WAYLAND_DISPLAY": ""},
                     {"AWTARCHY_UMBRIEL_MIGRATION_PID": "4321"}):
        rc, out = run(legacy, desktop="Umbriel", running="0", **{**active, **override})
        assert rc != 0 and transaction not in out, (override, rc, out)
rc, out = run(legacy, result="fail")
assert rc != 0 and "CLEANUP" in out and "Verified stable" not in out, out
rc, out = run(legacy, result="unchanged")
assert rc != 0 and "could not be verified" in out, out
rc, out = run(legacy, post="20")
assert rc == 20 and "Verified stable" not in out, out
rc, out = run("QUERY_ERROR")
assert rc != 0 and "TRANSACTION" not in out, out
for result in ("query-error", "wrong-provider"):
    rc, out = run(legacy, result=result)
    assert rc != 0 and "Verified stable" not in out, out

# Exercise the real updater orchestration as well as the package transaction.
# Both pre- and post-transaction previews must occur in the right order.
runtime_source = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
migration = "maybe_migrate_umbriel_stable_before_config() {" + runtime_source.split(
    "maybe_migrate_umbriel_stable_before_config() {", 1
)[1].split("\n}\n", 1)[0] + "\n}\n"
with tempfile.TemporaryDirectory(prefix="umbriel-updater-") as tmp:
    home = Path(tmp)
    state = home / ".local/state/awtarchy"
    state.mkdir(parents=True)
    (state / "umbriel-managed-baseline.json").write_text("{}")
    repo = home / "repo"
    share = repo / "local/share/awtarchy"
    share.mkdir(parents=True)
    (share / "awtarchy-runtime.sh").write_text("")
    (share / "awtarchy-package-reconcile.sh").write_text(
        "case x in\n    --umbriel-stable)\n      ;;\nesac\n")
    updater_fixture = r'''
HOME_DIR="$6"
repo_dir="$7"
ASSUME_YES=0
UPDATE_MODE=preserve
is_interactive() { return 0; }
warn() { :; }
umbriel_owned_update_pid() { printf '1234\n'; }
umbriel_update_binary_matches() { return "${fixture_binary_rc:-0}"; }
ask_yes_no() { [[ "$result" != canceled ]]; }
ensure_awtwall_version_for_target() { printf 'AWTWALL\n'; }
record_component_update() { printf 'COMPONENT %s\n' "$2"; }
run_target() {
  if [[ " $* " == *" apply "* ]]; then
    printf 'STAGE %s\n' "$installed"
    [[ " $* " != *" --live-preview "* && " $* " == *" -u UMBRIEL_SOCKET "* ]] || return 2
    [[ "$result" != stage-fail ]]
  else
    printf 'PREVIEW %s\n' "$installed"
  fi
}
bash() {
  if [[ "$1" == -n ]]; then command bash "$@"; return; fi
  [[ "$1" == "$repo_dir/local/share/awtarchy/awtarchy-package-reconcile.sh" &&
     "$2" == --umbriel-stable ]] || return 2
  printf 'MIGRATE %s\n' "$installed"
  if [[ "${XDG_CURRENT_DESKTOP,,}" == umbriel ]]; then
    [[ "${AWTARCHY_UMBRIEL_MIGRATION_PID:-}" == 1234 ]] || return 2
  else
    [[ -z "${AWTARCHY_UMBRIEL_MIGRATION_PID:-}" ]] || return 2
  fi
  [[ "$result" != fail ]] || return 1
  installed="umbriel xdg-desktop-portal-umbriel"
}
'''
    def update(initial, result="ok", desktop="", binary_rc="0"):
        return subprocess.run(
            ["bash", "-c", fixture + updater_fixture + migration
             + '\nmaybe_migrate_umbriel_stable_before_config "$repo_dir"\n',
             "fixture", initial, desktop, "1", result, "0", str(home), str(repo)],
            capture_output=True, text=True, timeout=10,
            env={**os.environ, "fixture_binary_rc": binary_rc})
    p = update(legacy)
    assert p.returncode == 0, p.stderr
    assert [line for line in p.stdout.splitlines()
            if line.startswith(("PREVIEW ", "MIGRATE "))] == [
                "PREVIEW " + legacy, "MIGRATE " + legacy, "PREVIEW " + pair], p.stdout
    for initial in (pair, "unrelated-package"):
        p = update(initial)
        assert p.returncode == 0 and "MIGRATE" not in p.stdout and "PREVIEW" not in p.stdout
    p = update("QUERY_ERROR")
    assert p.returncode != 0 and "MIGRATE" not in p.stdout
    p = update(legacy, result="fail")
    assert p.returncode != 0 and p.stdout.count("PREVIEW ") == 1, p.stdout
    p = update(legacy, desktop="umbriel")
    assert p.returncode == 21, (p.stdout, p.stderr)
    assert [line for line in p.stdout.splitlines()
            if line.startswith(("PREVIEW ", "AWTWALL", "MIGRATE ", "COMPONENT ", "STAGE "))] == [
                "PREVIEW " + legacy, "AWTWALL", "MIGRATE " + legacy,
                "PREVIEW " + pair, "COMPONENT pending", "STAGE " + pair], p.stdout
    p = update(pair, desktop="umbriel")
    assert p.returncode == 0 and "STAGE" not in p.stdout and "MIGRATE" not in p.stdout, p.stdout
    p = update(pair, desktop="umbriel", binary_rc="1")
    assert p.returncode == 21 and "STAGE " + pair in p.stdout and "MIGRATE" not in p.stdout, p.stdout
    p = update(legacy, desktop="umbriel", result="canceled")
    assert p.returncode != 0 and "MIGRATE" not in p.stdout and "STAGE" not in p.stdout, p.stdout
    p = update(legacy, desktop="umbriel", result="stage-fail")
    assert p.returncode != 0 and p.returncode != 21 and "COMPONENT review-required" in p.stdout, p.stdout
    p = update(legacy, desktop="umbriel", binary_rc="2")
    assert p.returncode != 0 and "MIGRATE" not in p.stdout and "STAGE" not in p.stdout, p.stdout
    p = update(legacy, desktop="umbriel", binary_rc="1")
    assert p.returncode != 0 and "MIGRATE" not in p.stdout and "STAGE" not in p.stdout, p.stdout
# The old binary must not veto a read-only merge preview for the new
# grammar, but neither stable previews nor any apply may skip its parser.
sys.path.insert(0, str(ROOT / "compositors/umbriel"))
import sync
def package_query(installed):
    def query(args, **kwargs):
        assert args[:2] == ["pacman", "-Qq"], args
        if len(args) == 2:
            return subprocess.CompletedProcess(args, 0,
                                               "\n".join(sorted(installed)) + "\n", "")
        # Match the reported provider lookup: querying umbriel with only
        # umbriel-git installed returns the Git name and status zero.
        requested = args[2]
        actual = requested if requested in installed else requested + "-git"
        return subprocess.CompletedProcess(args, 0 if actual in installed else 1,
                                           actual + "\n" if actual in installed else "", "")
    return query

with patch.object(sync.shutil, "which", return_value="/usr/bin/pacman"):
    observed = package_query({"umbriel-git"})(["pacman", "-Qq", "umbriel"])
    assert observed.returncode == 0 and observed.stdout.strip() == "umbriel-git"
    for packages, expected in (
        ({"umbriel-git"}, True), ({"umbriel"}, False),
        ({"umbriel-git", "umbriel"}, False), (set(), False),
    ):
        with patch.object(sync.subprocess, "run", side_effect=package_query(packages)) as query:
            assert sync.native_validation_deferred("preview") is expected
            query.assert_called_once_with(["pacman", "-Qq"],
                                          capture_output=True, text=True, timeout=5)
            query.reset_mock()
            assert not sync.native_validation_deferred("apply")
            query.assert_not_called()
    with patch.object(sync.subprocess, "run", side_effect=subprocess.TimeoutExpired("pacman", 5)):
        assert not sync.native_validation_deferred("preview")
    with patch.object(sync.subprocess, "run",
                      return_value=subprocess.CompletedProcess(["pacman", "-Qq"], 2,
                                                               "umbriel-git\n", "")):
        assert not sync.native_validation_deferred("preview")
print("PASS: stable Umbriel install, migration, no-op, session guards and failure handling")
