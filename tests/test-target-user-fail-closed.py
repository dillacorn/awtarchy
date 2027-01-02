#!/usr/bin/env python3
"""Regression coverage for issue #106: fail-closed target-user resolution.

Running the Awtarchy runtime directly as root without SUDO_USER used to
guess the first uid>=1000 account from /etc/passwd, which could place managed
configuration, state and AUR/backup activity in the wrong user's home on a
multi-user machine. Every root-without-SUDO_USER path now fails closed with
actionable instructions; the explicit updater test-harness hook is the only
sanctioned exception.
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "local/share/awtarchy/awtarchy-runtime.sh"
source = RUNTIME.read_text()

# The uid>=1000 guessing heuristic must be gone everywhere.
assert "$3 >= 1000" not in source
assert "$3>=1000" not in source
assert "pick_run_user_from_getent" not in source

def extract(name):
    pattern = "^" + re.escape(name) + r"\(\) \{$(.*?)^\}$"
    match = re.search(pattern, source, re.MULTILINE | re.DOTALL)
    assert match, name
    return f"{name}() {{{match.group(1)}}}"

init = extract("init_target_user")

# init_target_user: fail closed without SUDO_USER, honor only the explicit
# test-harness hook.
assert '[[ "${EUID}" -eq 0 && -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]' in init
assert '[[ -n "${AWTARCHY_TEST_TARGET_USER:-}" ]]' in init
assert "Do not run Awtarchy config maintenance directly as root." in init
assert 'TARGET_USER="${AWTARCHY_TEST_TARGET_USER}"' in init
assert "reconcile_baseline_leftovers ||" in init

# Install questionnaire and backup cleaner: no guessing.
install = extract("detect_target_user_install")
assert "Run with sudo from the user account to install for." in install
cleaner = extract("run_backup_cleaner_entry")
assert "Do not run the Awtarchy backup cleaner directly as root." in cleaner
assert "awk" not in cleaner

# AUR build user context: fail closed, test harness excepted.
assert "Do not run Awtarchy AUR maintenance directly as root." in source
assert '[[ "${AWTARCHY_TEST_TARGET_USER:-}" == "root" ]]' in source

HARNESS = f"""#!/usr/bin/env bash
set -Eeuo pipefail
ts() {{ date +%F_%H%M%S; }}
stamp() {{ date +%Y%m%d-%H%M%S; }}
log() {{ :; }}
warn() {{ :; }}
die() {{ printf 'ERROR: %s\\n' "$*" >&2; exit 1; }}
need_cmd() {{ command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"; }}
REVIEW_ONLY=0
getent() {{
  if [[ "${{1:-}}" == passwd && -n "${{2:-}}" ]]; then
    printf 'stub:x:1000:1000:Stub:%s:/bin/bash\\n' "${{STUB_HOME:?}}"
    return 0
  fi
  command getent "$@"
}}
{extract("acquire_lock")}
{extract("reconcile_baseline_leftovers")}
{init}
init_target_user
printf 'TARGET_USER=%s\\n' "$TARGET_USER"
printf 'HOME_DIR=%s\\n' "$HOME_DIR"
"""

def run(env_extra, *, sudo_user=None, test_target=None):
    env = {k: v for k, v in os.environ.items()
           if k not in ("SUDO_USER", "AWTARCHY_TEST_TARGET_USER")}
    env["STUB_HOME"] = STUB_HOME
    if sudo_user is not None:
        env["SUDO_USER"] = sudo_user
    if test_target is not None:
        env["AWTARCHY_TEST_TARGET_USER"] = test_target
    env.update(env_extra)
    return subprocess.run(["bash", HARNESS_PATH], capture_output=True,
                          text=True, env=env, timeout=30)

with tempfile.TemporaryDirectory(prefix="awtarchy-target-user-") as tmp:
    base = Path(tmp)
    HARNESS_PATH = str(base / "harness.sh")
    STUB_HOME = str(base / "stub-home")
    Path(STUB_HOME).mkdir()
    Path(HARNESS_PATH).write_text(HARNESS)

    # Ordinary (non-root) invocation is unchanged.
    if os.geteuid() != 0:
        expected_user = os.environ.get("USER")
        if not expected_user:
            expected_user = subprocess.run(
                ["id", "-un"], capture_output=True, text=True,
                check=True).stdout.strip()
        result = run({})
        assert result.returncode == 0, result.stderr
        assert f"TARGET_USER={expected_user}" in result.stdout

    # Root-only branches: the production fail-closed path and the sanctioned
    # test-harness hook.
    if os.geteuid() == 0:
        result = run({}, sudo_user=None, test_target=None)
        assert result.returncode == 1, result
        assert "Do not run Awtarchy config maintenance directly as root." \
            in result.stderr, result.stderr
        # A root SUDO_USER is not a target; only a real invoking user is.
        result = run({}, sudo_user="root", test_target=None)
        assert result.returncode == 1, result
        assert "directly as root" in result.stderr, result.stderr
        # The explicit updater test harness hook is honored.
        result = run({}, sudo_user=None, test_target="root")
        assert result.returncode == 0, result.stderr
        assert "TARGET_USER=root" in result.stdout, result.stdout
        result = run({}, sudo_user=None, test_target="stubuser")
        assert result.returncode == 0, result.stderr
        assert "TARGET_USER=stubuser" in result.stdout, result.stdout
        # SUDO_USER from a real sudo invocation still wins.
        result = run({}, sudo_user="invokinguser", test_target=None)
        assert result.returncode == 0, result.stderr
        assert "TARGET_USER=invokinguser" in result.stdout, result.stdout

print("PASS: root-without-SUDO_USER target resolution fails closed with "
      "actionable guidance; the test-harness hook and sudo paths are preserved")
