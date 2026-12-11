#!/usr/bin/env python3
"""Version-gated Awtwall upgrades must precede managed config activation."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
fn = re.search(r"(?ms)^ensure_awtwall_version_for_target\(\) \{\n.*?^}", runtime).group()
call = 'ensure_awtwall_version_for_target "$repo_dir"'
assert runtime.count(call) == 2  # normal update and active Umbriel restart staging
position = runtime.rindex(call)
assert runtime.rindex('if (( REVIEW_ONLY == 1 )); then', 0, position) < position
assert runtime.rindex('if ! review_plan "$plan_file" update; then', 0, position) < position
assert position < runtime.index('apply_plan "$plan_file"', position)
assert position < runtime.index('stop_quickshell_update_shell', position)

fixture = r'''
set -euo pipefail
repo="$1"; initial="$2"; upgraded="$3"; scenario="$4"
version="$initial"; provider=awtwall
if [[ "$scenario" == provider ]]; then provider=awtwall-git; fi
log() { printf 'LOG %s\n' "$*"; }
die() { printf 'ERROR %s\n' "$*" >&2; exit 1; }
pacman() {
  if [[ "$scenario" == inventory_error ]]; then return 2; fi
  case "$*" in
    -Qq)
      printf '%s\n' bash
      if [[ -n "$version" ]]; then printf '%s\n' "$provider"; fi
      ;;
    '-Q awtwall')
      if [[ "$scenario" == bad_identity ]]; then printf 'awtwall-git %s\n' "$version"
      else printf '%s %s\n' "$provider" "$version"; fi
      ;;
    *) return 2 ;;
  esac
}
vercmp() {
  if [[ "$scenario" == compare_error ]]; then return 2; fi
  [[ "$2" == 3.0.1 ]] || return 2
  case "$1" in
    2.9.0-1|3.0.0-1) printf '%s\n' -1 ;;
    3.0.1|3.0.1-1|3.0.2-1|4.0.0-1) printf '%s\n' 1 ;;
    *) return 2 ;;
  esac
}
run_target() {
  case "$*" in
    '/usr/bin/sudo -v')
      printf 'SUDO\n'; [[ "$scenario" != sudo_error ]]
      ;;
    '/usr/bin/aur-scan install awtwall --noconfirm')
      printf 'INSTALL\n'
      [[ "$scenario" != install_error ]] || return 1
      version="$upgraded"
      ;;
    *) return 2 ;;
  esac
}
ensure_update_aur_scanner() { printf 'SCANNER\n'; [[ "$scenario" != scanner_error ]]; }
start_update_aur_sudo_keepalive() { printf 'KEEPALIVE_START\n'; }
stop_update_aur_sudo_keepalive() { printf 'KEEPALIVE_STOP\n'; }
'''
with tempfile.TemporaryDirectory() as directory:
    repo = Path(directory)
    launcher = repo / "config/awtarchy/scripts/awtwall.sh"
    launcher.parent.mkdir(parents=True)
    launcher.write_bytes((ROOT / "config/awtarchy/scripts/awtwall.sh").read_bytes())

    def check(initial, upgraded, scenario="ok", success=True, install=False):
        result = subprocess.run(
            ["bash", "-c", fixture + "\n" + fn +
             '\nensure_awtwall_version_for_target "$repo"\nprintf "APPLY\\n"\n',
             "_", str(repo), initial, upgraded, scenario],
            text=True, capture_output=True, timeout=10)
        lines = result.stdout.splitlines()
        assert (result.returncode == 0) == success, (scenario, result)
        assert ("APPLY" in lines) == success, (scenario, result)
        assert ("INSTALL" in lines) == install, (scenario, result)
        assert lines.count("KEEPALIVE_START") == lines.count("KEEPALIVE_STOP"), result
        if install and success:
            assert any(line.startswith("LOG Verified installed Awtwall:") for line in lines)
        if not install and success:
            assert "SUDO" not in lines and "SCANNER" not in lines, result

    check("", "")
    check("3.0.1-1", "")
    check("4.0.0-1", "")
    check("3.0.0-1", "", "provider")
    check("2.9.0-1", "3.0.1-1", install=True)
    check("3.0.0-1", "3.0.2-1", install=True)
    check("3.0.0-1", "3.0.0-1", success=False, install=True)
    check("3.0.0-1", "", success=False, install=True)
    check("3.0.0-1", "", "install_error", success=False, install=True)
    for scenario in ("sudo_error", "scanner_error", "inventory_error",
                     "bad_identity", "compare_error"):
        check("3.0.0-1", "", scenario, success=False)
    launcher.write_text("# historical launcher\n")
    check("3.0.0-1", "", "inventory_error")

print("PASS: optional Awtwall version prerequisite, exact identity, scanner gate, failure isolation and no downgrade")
