#!/usr/bin/env python3
"""Fault-inject the shipped updater in disposable homes without invoking a live update."""
import fcntl
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()


def function(name):
    start = SOURCE.index("\n" + name + "() {\n") + 1
    return SOURCE[start:SOURCE.index("\n}\n", start) + 3]


def block(first, last):
    start = SOURCE.index(first)
    return SOURCE[start:SOURCE.index(last, start)]


class TransactionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "home"
        self.state = self.home / ".local/state/awtarchy"
        self.state.mkdir(parents=True)
        self.stage = self.root / "stage"
        self.stage.mkdir()

    def shell(self, script, *args):
        result = subprocess.run(["bash", "-c", r"""
set -Eeuo pipefail
HOME_DIR=$PWD/home
TMPD=$PWD/temp
mkdir -p "$TMPD"
STATE_DIR=$HOME_DIR/.local/state/awtarchy
TARGET_STAGE_HOME=$PWD/stage
BASELINE_HOME=$STATE_DIR/baseline/home
TARGET_USER=$(id -un)
USER=$TARGET_USER
REVIEW_ONLY=0
log() { :; }
warn() { printf '%s\n' "$*" >&2; }
die() { warn "$@"; exit 41; }
need_cmd() { command -v "$1" >/dev/null; }
stamp() { printf 20260101-010101; }
""" + script, "fixture", *args], cwd=self.root, text=True, capture_output=True,
                                env={"PATH": "/usr/bin:/bin", "HOME": str(self.home)}, timeout=10)
        return result

    def transaction(self, fault):
        files = (".bashrc", ".config/micro/bindings.json")
        plan = []
        for rel in files:
            live = self.home / rel
            stage = self.stage / rel
            live.parent.mkdir(parents=True, exist_ok=True)
            stage.parent.mkdir(parents=True, exist_ok=True)
            live.write_text("# original\n" if rel == ".bashrc" else "{}")
            stage.write_text("# new\n" if rel == ".bashrc" else
                             "bad json" if fault == "invalid" else '{"new":true}')
            plan.append("\t".join(map(str, ("USER", rel, live, stage, self.state / "baseline/home" / rel))))
        (self.root / "plan").write_text("\n".join(plan) + "\n")
        functions = "".join(function(name) for name in (
            "validate_managed_relative_path", "validate_plan_row", "apply_plan",
            "validate_candidate", "make_persistent_backup", "snapshot_for_rollback",
            "rollback_changes", "atomic_copy", "install_live_file", "remove_live_file"))
        return self.shell(functions + r"""
UPDATE_MODE=preserve
CHANGED=() FAILED=() BACKUPS=() ROLLBACK_PATHS=() REMOVED=() PRESERVED=()
fault=$1
cp() {
    local target=${!#}
    case "$fault:$target" in
        snapshot:*/rollback/home/.config/micro/bindings.json|backup:*/bindings.json.backup)
            return 1 ;;
        partial:*/micro/.awtarchy.tmp.*)
            printf 'partial' >"$target"
            return 1 ;;
    esac
    if [[ "$fault" == restore && "$*" == *"/rollback/home/.bashrc "* ]]; then return 1; fi
    command cp "$@"
}
rollback_quickshell_update() { rollback_changes; }
plan_file=$PWD/plan
if [[ "$fault" == restore ]]; then printf 'invalid' >"$TARGET_STAGE_HOME/.config/micro/bindings.json"; fi
""" + block('  log "Applying approved managed-file changes..."', '  # Preserve mode may'), fault)

    def test_copy_or_validation_failure_rolls_back_prior_rows(self):
        for fault in ("invalid", "snapshot", "backup", "partial"):
            with self.subTest(fault=fault):
                result = self.transaction(fault)
                self.assertEqual(result.returncode, 41, result.stderr)
                self.assertEqual((self.home / ".bashrc").read_text(), "# original\n")
                self.assertEqual((self.home / ".config/micro/bindings.json").read_text(), "{}")
                self.assertFalse(list(self.home.rglob(".awtarchy.tmp.*")))

    def test_restore_failure_preserves_recovery_copy_and_reports_failure(self):
        result = self.transaction("restore")
        self.assertEqual(result.returncode, 41, result.stderr)
        self.assertIn("Rollback incomplete", result.stderr)
        self.assertNotIn("files were rolled back", result.stderr)
        self.assertEqual((self.root / "temp/rollback/home/.bashrc").read_text(), "# original\n")

    def test_success_with_existing_backup(self):
        previous = self.home / ".bashrc.backup"
        previous.write_text("older")
        result = self.transaction("none")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(previous.read_text(), "older")
        self.assertEqual((self.home / ".bashrc.backup.20260101-010101").read_text(), "# original\n")
        self.assertEqual((self.home / ".bashrc").read_text(), "# new\n")

    def test_lock_precedes_recovery_and_cleanup(self):
        pending = self.state / "baseline.new"
        pending.mkdir()
        (self.state / "baseline").mkdir()
        marker = self.state / "quickshell-update-stopped"
        marker.touch()
        script = "".join(function(name) for name in (
            "init_target_user", "acquire_lock", "reconcile_baseline_leftovers"))
        script += r"""
getent() { printf 'user:x:1000:1000::%s:/bin/bash\n' "$HOME_DIR"; }
AWTARCHY_TEST_TARGET_USER=$USER
QUICKSHELL_UPDATE_RECOVERY_MARKER=""
trap '[[ -z "$QUICKSHELL_UPDATE_RECOVERY_MARKER" ]] || echo armed' EXIT
awtarchy_polkit_recover_session_environment() { :; }
""" + block("  init_target_user\n", "  recover_interrupted_quickshell_update \\")
        with (self.state / "awtarchy-update.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            result = self.shell(script)
            self.assertEqual(result.returncode, 41, result.stderr)
            self.assertIn("already running", result.stderr)
            self.assertNotIn("armed", result.stdout)
            self.assertTrue(pending.is_dir())
        review = self.shell("REVIEW_ONLY=1\n" + script)
        self.assertEqual(review.returncode, 41, review.stderr)
        self.assertNotIn("armed", review.stdout)
        self.assertTrue(marker.exists() and pending.is_dir())
        normal = self.shell(script)
        self.assertEqual(normal.returncode, 0, normal.stderr)
        self.assertFalse(pending.exists())
        self.assertIn("armed", normal.stdout)

    def test_desktop_repairs_consult_installed_home(self):
        for name in ("desktop-tools.py", "umbriel/mouse_modifier.py"):
            path = self.root / "compositors" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        script = r"""
repo_dir=$PWD
target_home=$TARGET_STAGE_HOME
pacman() { [[ $2 == umbriel || $2 == sway || -f "$PWD/$2" ]]; }
update_pacman_install_with_404_recovery() { touch "$PWD/$3"; }
record_managed_packages() { echo "$1"; }
prerequisites() {
""" + block("  # Repair portable utility dependencies", "  # Repair existing managed Umbriel") + "}\nprerequisites\n"
        for component in ("none", "umbriel", "sway"):
            with self.subTest(component=component):
                marker = self.state / (component + "-managed-baseline.json")
                marker.touch()
                result = self.shell(script)
                self.assertEqual(result.returncode, 0, result.stderr)
                expected = [] if component == "none" else ["hyprpicker", "zbar", "wf-recorder", "ffmpeg", "gammastep"]
                if component == "umbriel":
                    expected.append("wtype")
                self.assertEqual(result.stdout.splitlines(), expected)
                marker.unlink()
                for item in expected:
                    (self.root / item).unlink()


if __name__ == "__main__":
    unittest.main()
