#!/usr/bin/env python3
"""Exercise actual component progress helpers with disposable state (#425)."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "local/share/awtarchy/awtarchy-runtime.sh"
COMMAND = ROOT / "local/bin/awtarchy"


def hosted_real_sudo():
    """True only when a real non-root passwordless sudo is actually usable.

    The private Forgejo integration wrapper replaces sudo with a non-root
    stub while GITHUB_ACTIONS is set for runner compatibility, so the
    hosted-CI environment marker alone is no longer a valid precondition
    for the root handoff fixture. Probe the sudo the PATH resolves (#93
    full-CI triage).
    """
    if os.geteuid() == 0:
        return False
    try:
        probe = subprocess.run(["sudo", "-n", "true"],
                               capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def function(path, name):
    source = path.read_text()
    marker = "\n" + name + "() {\n"
    start = source.index(marker) + 1
    end = source.index("\n}\n", start) + 3
    return source[start:end]


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="awtarchy-component-")
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name)
        self.script = "\n".join((
            "set -euo pipefail",
            function(RUNTIME, "state_value"),
            function(RUNTIME, "record_component_update"),
            function(COMMAND, "component_version_status"),
            'STATE_DIR="$1"; shift',
            '"$@"',
        ))
        self.a = "a" * 40
        self.b = "b" * 40

    def call(self, *args, success=True):
        result = subprocess.run(
            ["bash", "-c", self.script, "fixture", str(self.state), *args],
            capture_output=True, text=True, timeout=5)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0, result.stdout)
        return result.stdout

    def record(self, component, phase, tag, revision, **kwargs):
        return self.call("record_component_update", component, phase, tag, revision, **kwargs)

    def status(self, component, tag, **kwargs):
        return self.call("component_version_status", component, tag, str(self.state), **kwargs)

    def read(self, component):
        return dict(line.split("=", 1) for line in
                    (self.state / f"{component}-component-update").read_text().splitlines())

    def test_failed_or_interrupted_update_keeps_previous_revision(self):
        for component in ("sway", "umbriel"):
            with self.subTest(component=component):
                self.assertIn("not recorded", self.status(component, "v4.4.5", success=False))
                self.record(component, "current", "v4.4.5", self.a)
                self.assertIn(self.a, self.status(component, "v4.4.5"))
                self.record(component, "pending", "v4.4.6", self.b)
                self.assertEqual(self.read(component)["applied_revision"], self.a)
                self.assertEqual(self.read(component)["attempted_revision"], self.b)
                self.assertIn("Incomplete", self.status(component, "v4.4.6", success=False))
                self.record(component, "review-required", "v4.4.6", self.b)
                self.assertIn("last successful v4.4.5", self.status(component, "v4.4.6", success=False))
                self.record(component, "current", "v4.4.6", self.b)
                self.assertIn(self.b, self.status(component, "v4.4.6"))

    def test_independent_components_and_git_testing(self):
        self.record("sway", "current", "v4.4.5", self.a)
        sway = (self.state / "sway-component-update").read_bytes()
        label = "test/branch@" + self.b
        self.record("umbriel", "pending", label, self.b)
        self.assertIn(label, self.status("umbriel", label, success=False))
        self.assertEqual((self.state / "sway-component-update").read_bytes(), sway)
        self.record("umbriel", "current", label, self.b)
        self.assertIn(label, self.status("umbriel", label))
        self.assertIn("differs", self.status("sway", label, success=False))

    def test_same_label_different_revision_requires_review(self):
        self.record("sway", "current", "v4.4.6", self.a)
        self.assertIn(self.a, self.call("component_version_status", "sway",
                                      "v4.4.6", str(self.state), self.a))
        self.assertIn("review required", self.call("component_version_status",
                      "sway", "v4.4.6", str(self.state), self.b, success=False))
        record = self.state / "sway-component-update"
        record.write_text(record.read_text().replace("attempted_revision=" + self.a,
                                                     "attempted_revision=" + self.b))
        self.assertIn("review required", self.status("sway", "v4.4.6", success=False))

    def test_primary_lock_is_session_independent_and_exclusive(self):
        import fcntl
        script = "\n".join((
            "set -euo pipefail",
            'need_cmd() { command -v "$1" >/dev/null; }',
            'die() { printf "%s\\n" "$*" >&2; return 1; }',
            function(RUNTIME, "acquire_lock"),
            'STATE_DIR="$1"; acquire_lock',
            'printf "acquired\\n"',
        ))
        env = dict(os.environ, XDG_RUNTIME_DIR=str(self.state / "another-session"))
        lock = self.state / "awtarchy-update.lock"
        with lock.open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = subprocess.run(["bash", "-c", script, "fixture", str(self.state)],
                                    env=env, capture_output=True, text=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("already running", result.stderr)
            self.assertNotIn("acquired", result.stdout)
        result = subprocess.run(["bash", "-c", script, "fixture", str(self.state)],
                                env=env, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("acquired", result.stdout)
        self.assertFalse((self.state / "another-session").exists())

    def test_atomic_primary_version_stamp(self):
        home = self.state / "home"
        directory = home / ".local/state/awtarchy"
        directory.mkdir(parents=True)
        dest = directory / "config-version"
        dest.write_text("tag=v4.4.5\nrevision=" + self.a + "\n")
        before = dest.read_bytes()
        script = "\n".join((
            "set -euo pipefail", 'ts() { printf fixture; }',
            function(RUNTIME, "write_version_stamp"),
            'HOME_DIR="$1"; TARGET_USER="$(id -un)"; shift',
            'write_version_stamp "$@"',
        ))
        fakebin = self.state / "fakebin"
        fakebin.mkdir()
        mv = fakebin / "mv"
        mv.write_text("#!/bin/sh\nprintf 'injected version rename failure\\n' >&2\nexit 71\n")
        mv.chmod(0o755)
        args = ["bash", "-c", script, "fixture", str(home), "v4.4.6", self.b]
        result = subprocess.run(args, env=dict(os.environ, PATH=str(fakebin) + os.pathsep + os.environ["PATH"]),
                                capture_output=True, text=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("injected version rename failure", result.stderr)
        self.assertEqual(dest.read_bytes(), before)
        self.assertFalse(list(directory.glob("config-version.tmp.*")))
        result = subprocess.run(args, capture_output=True, text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("revision=" + self.b, dest.read_text())

    def test_bad_targets_and_symlinks_are_not_overwritten(self):
        self.record("sway", "current", "v4.4.5", self.a)
        original = (self.state / "sway-component-update").read_bytes()
        self.record("sway", "pending", "v4.4.6", "invalid", success=False)
        self.record("sway", "invalid", "v4.4.6", self.b, success=False)
        self.record("sway", "pending", "bad\nlabel", self.b, success=False)
        self.assertEqual((self.state / "sway-component-update").read_bytes(), original)
        outside = self.state / "personal"
        outside.write_text("do not change")
        (self.state / "umbriel-component-update").symlink_to(outside)
        self.record("umbriel", "pending", "v4.4.6", self.b, success=False)
        self.assertEqual(outside.read_text(), "do not change")

    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS") == "true" and hosted_real_sudo(),
                         "root handoff fixture runs only on hosted non-root CI with a real sudo")
    def test_root_update_preserves_desktop_user_ownership(self):
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
        self.record("sway", "current", "v4.4.5", self.a)
        target = self.state / "sway-component-update"
        for phase in ("pending", "current"):
            result = subprocess.run(
                ["sudo", "-n", "env", "TARGET_USER=" + user,
                 "bash", "-c", self.script, "fixture", str(self.state),
                 "record_component_update", "sway", phase, "v4.4.6", self.b],
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(target.stat().st_uid, os.getuid())
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertEqual(self.read("sway")["state"], phase)
        self.assertIn(self.b, self.status("sway", "v4.4.6"))
        # Normal-user retries also accept the record from the root-run update.
        self.record("sway", "pending", "v4.4.7", self.a)
        self.assertEqual(self.read("sway")["applied_revision"], self.b)

    def test_optional_component_orchestration_matrix(self):
        # Execute the actual primary runtime's optional staging block. Only
        # the compositor subprocesses and package inventory are simulated.
        # The real component-record writer publishes state into a fixture.
        source = RUNTIME.read_text()
        start = source.index("  local optional_update_failed=0 component_failed=0 phase")
        end = source.index("  # Only after the approved live update is committed:", start)
        block = source[start:end]
        script = "\n".join((
            "set -euo pipefail",
            function(RUNTIME, "state_value"),
            function(RUNTIME, "record_component_update"),
            'HOME_DIR="$1"; STATE_DIR="$HOME_DIR/.local/state/awtarchy"; repo_dir="$2"',
            'source_label="$3"; archive_revision="$4"; installed_umbriel="$5"; failure="$6"; UPDATE_MODE="$7"',
            'active_component_preview=""; active_component_preview_status=0',
            'optional_reset_args=(); [[ "$UPDATE_MODE" != clean ]] || optional_reset_args=(--reset-managed)',
            'log() { :; }; warn() { printf "%s\\n" "$*" >&2; }',
            'pacman() { [[ "$1" == -Qq && "$2" == umbriel && "$installed_umbriel" == yes ]]; }',
            '''run_target() {
  local name=""
  case "$*" in
    *compositors/sway/sync.py*) name=sway ;;
    *compositors/umbriel/sync.py*) name=umbriel ;;
    *session-wrapper-update.sh*) name=wrapper ;;
    *legacy-session-cleanup.sh*) name=cleanup ;;
    *) return 99 ;;
  esac
  printf 'called=%s\n' "$name"
  if [[ "$name" == sway || "$name" == umbriel ]]; then
    if [[ "$UPDATE_MODE" == clean ]]; then
      [[ " $* " == *" --reset-managed "* ]] || return 96
    else
      [[ " $* " != *" --reset-managed "* ]] || return 96
    fi
  fi
  case "$name" in
    sway|umbriel)
      grep -Fxq state=pending "$STATE_DIR/$name-component-update" || return 98
      grep -Fxq "attempted_revision=$archive_revision" "$STATE_DIR/$name-component-update" || return 98
      [[ ! -e /proc/$$/fd/9 ]] || return 97
      ;;
  esac
  [[ "$name" != "$failure" ]]
}''',
            'stage() {',
            block,
            'return "$optional_update_failed"',
            '}',
            'exec 9>"$STATE_DIR/fixture.lock"; stage',
        ))
        for sway, umbriel, update_mode in (
                (sway, umbriel, mode)
                for sway, umbriel in ((False, False), (True, False), (False, True), (True, True))
                for mode in ("preserve", "clean")):
            failures = [""]
            if sway:
                failures.extend(("sway", "wrapper", "cleanup"))
            if umbriel:
                failures.append("umbriel")
            for failure in failures:
                with self.subTest(sway=sway, umbriel=umbriel, failure=failure, mode=update_mode):
                    with tempfile.TemporaryDirectory(dir=self.state) as temporary:
                        home = Path(temporary) / "home"
                        state = home / ".local/state/awtarchy"
                        state.mkdir(parents=True)
                        repo = Path(temporary) / "repo"
                        for relative in ("sway/sync.py", "sway/session-wrapper-update.sh",
                                         "sway/legacy-session-cleanup.sh", "umbriel/sync.py"):
                            file = repo / "compositors" / relative
                            file.parent.mkdir(parents=True, exist_ok=True)
                            file.touch()
                        for component, enabled in (("sway", sway), ("umbriel", umbriel)):
                            if enabled:
                                (state / f"{component}-managed-baseline.json").write_text("{}")
                                (state / f"{component}-component-update").write_text(
                                    "state=current\napplied=v4.4.5\napplied_revision=" + self.a + "\n")
                        label = "test/branch@" + self.b if failure else "v4.4.6"
                        result = subprocess.run(
                            ["bash", "-c", script, "fixture", str(home), str(repo), label,
                             self.b, "yes" if umbriel else "no", failure, update_mode],
                            capture_output=True, text=True, timeout=5)
                        self.assertEqual(result.returncode, int(bool(failure)),
                                         result.stdout + result.stderr)
                        for component, enabled in (("sway", sway), ("umbriel", umbriel)):
                            record = state / f"{component}-component-update"
                            if not enabled:
                                self.assertFalse(record.exists())
                                self.assertNotIn("called=" + component, result.stdout)
                                continue
                            values = dict(line.split("=", 1) for line in record.read_text().splitlines())
                            self.assertEqual(values["attempted"], label)
                            self.assertEqual(values["attempted_revision"], self.b)
                            failed = failure == component or (
                                component == "sway" and failure in ("wrapper", "cleanup"))
                            self.assertEqual(values["state"], "review-required" if failed else "current")
                            self.assertEqual(values["applied_revision"], self.a if failed else self.b)
                        # Primary and unrelated configuration never belongs to
                        # the optional transaction; even a failed component
                        # cannot prevent the other one from being attempted.
                        self.assertEqual(list(home.glob(".config/*")), [])

    def test_optional_reset_preflight_and_approval(self):
        # Run the real preflight block, not a reimplementation of its flags.
        source = RUNTIME.read_text()
        start = source.index("  local -a optional_reset_args=()")
        end = source.index('  if ! review_plan "$plan_file" update; then', start)
        block = source[start:end]
        script = "\n".join((
            "set -euo pipefail",
            'HOME_DIR="$1"; repo_dir="$2"; UPDATE_MODE="$3"; failure="$4"; consent="$5"',
            'log() { :; }; die() { printf "%s\\n" "$*" >&2; exit 42; }',
            'pacman() { [[ "$1" == -Qq && "$2" == umbriel ]]; }',
            '''run_target() {
  local component=""
  case "$*" in
    *compositors/sway/sync.py*' review '*) component=sway ;;
    *compositors/umbriel/sync.py*' preview '*) component=umbriel ;;
    *) return 91 ;;
  esac
  [[ " $* " == *" --reset-managed "* ]] || return 92
  printf 'preview=%s\\n' "$component"
  [[ "$component" != "$failure" ]]
}''',
            'ask_yes_no() { printf "approval\\n"; [[ "$consent" == yes ]]; }',
            'preflight() {',
            block,
            'printf "ready=%s\\n" "${optional_reset_args[*]}"',
            '}',
            'preflight',
        ))
        for sway, umbriel in ((False, False), (True, False), (False, True), (True, True)):
            for mode, failure, consent in (
                    ("preserve", "", "yes"), ("clean", "", "yes"),
                    ("clean", "", "no"), ("clean", "sway", "yes"),
                    ("clean", "umbriel", "yes")):
                with self.subTest(sway=sway, umbriel=umbriel, mode=mode,
                                  failure=failure, consent=consent):
                    with tempfile.TemporaryDirectory(dir=self.state) as temporary:
                        home = Path(temporary) / "home"
                        state = home / ".local/state/awtarchy"
                        state.mkdir(parents=True)
                        repo = Path(temporary) / "repo"
                        for component, enabled in (("sway", sway), ("umbriel", umbriel)):
                            if enabled:
                                (state / f"{component}-managed-baseline.json").write_text("{}")
                                helper = repo / f"compositors/{component}/sync.py"
                                helper.parent.mkdir(parents=True)
                                helper.touch()
                        result = subprocess.run(
                            ["bash", "-c", script, "fixture", str(home), str(repo),
                             mode, failure, consent], capture_output=True, text=True, timeout=5)
                        blocked = mode == "clean" and (
                            failure == "sway" and sway or
                            failure == "umbriel" and umbriel or
                            consent == "no" and (sway or umbriel))
                        self.assertEqual(result.returncode, 42 if blocked else 0,
                                         result.stdout + result.stderr)
                        if mode == "preserve":
                            self.assertEqual(result.stdout, "ready=\n")
                        elif not blocked:
                            self.assertEqual("preview=sway" in result.stdout, sway)
                            self.assertEqual("preview=umbriel" in result.stdout, umbriel)
                            self.assertEqual("approval" in result.stdout, sway or umbriel)
                            self.assertIn("ready=--reset-managed", result.stdout)
                        else:
                            self.assertNotIn("ready=", result.stdout)
                        self.assertFalse((home / ".config").exists())

    def test_component_staging_follows_primary_rollback_and_stamp(self):
        # Ordering invariant complements the real state helper tests above.
        source = RUNTIME.read_text()
        start = source.index("  if ! confirm_live_update_result; then")
        end = source.index("\nmain \"$@\"\n}", start)
        body = source[start:end]
        staging = body.index("  # Inactive component updates run")
        self.assertLess(body.index("remove_quickshell_update_legacy_files"), staging)
        self.assertLess(body.index("commit_baseline"), staging)
        self.assertLess(body.index('write_version_stamp "$source_label"'), staging)
        self.assertNotIn("rollback_quickshell_update", body[staging:])


if __name__ == "__main__":
    unittest.main(verbosity=2)
