#!/usr/bin/env python3
"""Version-gated Awtwall upgrades must precede managed config activation."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
def function(name):
    return re.search(rf"(?ms)^{name}\(\) \{{\n.*?^}}", runtime).group()

fn = "\n".join(function(name) for name in (
    "awtwall_target_requirement", "awtwall_update_plan_note", "ensure_awtwall_version_for_target"))
assert "awtwall_plan_note=\"$(awtwall_update_plan_note \"$repo_dir\")\"" in runtime
assert "mouse_y - 6 - note_rows" in runtime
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
ASSUME_YES=0
if [[ "$scenario" == vaur_unattended ]]; then ASSUME_YES=1; fi
HOME_DIR="$repo/fixture-home"
mkdir -p "$HOME_DIR/.local/state/awtarchy"
if [[ "$scenario" == vaur_* ]]; then
  printf 'on\n' >"$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled"
else
  rm -f "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled"
fi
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
  case "$1:$2" in
    2.9.0-1:3.0.1|3.0.0-1:3.0.1|2.9.0-1:3.1.1|3.0.0-1:3.1.1|3.0.1-1:3.1.1|3.1.0-1:3.1.1) printf '%s\n' -1 ;;
    3.0.1:3.0.1|3.1.1:3.1.1) printf '%s\n' 0 ;;
    3.0.1-1:3.0.1|3.0.2-1:3.0.1|4.0.0-1:3.0.1|3.1.1-1:3.1.1|3.1.2-1:3.1.1|4.0.0-1:3.1.1) printf '%s\n' 1 ;;
    *) return 2 ;;
  esac
}
run_target() {
  case "$*" in
    '/usr/bin/python3 '*'/awtarchy-vaur.py gate awtwall')
      printf 'VAUR\n'; [[ "$scenario" != vaur_deferred && "$scenario" != vaur_unattended ]]
      ;;
    '/usr/bin/python3 '*'/awtarchy-vaur.py gate --noninteractive awtwall')
      printf 'VAUR_NONINTERACTIVE\n'; return 1
      ;;
    '/usr/bin/sudo -v')
      printf 'SUDO\n'; [[ "$scenario" != sudo_error ]]
      ;;
    '/usr/bin/aur-scan install awtwall --noconfirm')
      printf 'INSTALL\n'
      [[ "$scenario" != install_error ]] || return 1
      version="$upgraded"
      ;;
    '/usr/bin/timeout 15 /usr/bin/awtwall --wallpaper-directory')
      printf 'API\n' >&2
      [[ "$scenario" != api_error ]] || return 1
      case "$scenario" in
        api_invalid) printf '%s\n' '{"schema":1,"source":"other","path":"/tmp"}' ;;
        api_malformed) printf '%s\n' "not-json" ;;
        api_relative) printf '%s\n' '{"schema":1,"source":"awtwall-config","path":"relative"}' ;;
        *) printf '%s\n' '{"schema":1,"source":"awtwall-config","path":"/home/test/Pictures/wallpapers"}' ;;
      esac ;;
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

    def check(initial, upgraded, scenario="ok", success=True, install=False, api=False, note=None):
        result = subprocess.run(
            ["bash", "-c", fixture + "\n" + fn +
             '\nawtwall_update_plan_note "$repo"\nensure_awtwall_version_for_target "$repo"\nprintf "APPLY\\n"\n',
             "_", str(repo), initial, upgraded, scenario],
            text=True, capture_output=True, timeout=10)
        lines = result.stdout.splitlines()
        assert (result.returncode == 0) == success, (scenario, result)
        assert ("APPLY" in lines) == success, (scenario, result)
        assert ("INSTALL" in lines) == install, (scenario, result)
        assert ("API" in result.stderr.splitlines()) == api, (scenario, result)
        if note is not None:
            assert note in result.stdout, (scenario, result)
        assert lines.count("KEEPALIVE_START") == lines.count("KEEPALIVE_STOP"), result
        if scenario == "vaur_deferred":
            assert "VAUR" in lines and "SUDO" not in lines and "SCANNER" not in lines, result
        if scenario == "vaur_unattended":
            assert "VAUR_NONINTERACTIVE" in lines and "SUDO" not in lines and "SCANNER" not in lines, result
        if scenario == "vaur_allowed":
            assert lines.index("VAUR") < lines.index("SUDO") < lines.index("INSTALL"), result
        if scenario == "vaur_compatible":
            assert "VAUR" not in lines, result
        if install and success:
            assert any(line.startswith("LOG Verified installed Awtwall:") for line in lines)
        if not install and success:
            assert "SUDO" not in lines and "SCANNER" not in lines, result

    check("", "")
    check("3.1.1-1", "", api=True)
    check("3.1.1", "", api=True)
    check("4.0.0-1", "", api=True)
    check("3.0.0-1", "", "provider")
    check("2.9.0-1", "3.1.1-1", install=True, api=True, note="Required upgrade: Awtwall")
    check("3.0.1-1", "3.1.1-1", install=True, api=True)
    check("3.1.0-1", "3.1.2-1", install=True, api=True)
    check("3.1.0-1", "", "vaur_deferred", success=False)
    check("3.1.0-1", "", "vaur_unattended", success=False)
    check("3.1.0-1", "3.1.1-1", "vaur_allowed", install=True, api=True)
    check("3.1.1-1", "", "vaur_compatible", api=True)
    check("3.1.0-1", "3.1.0-1", success=False, install=True)
    check("3.1.0-1", "", success=False, install=True)
    check("3.1.0-1", "", "install_error", success=False, install=True)
    for scenario in ("sudo_error", "scanner_error", "inventory_error",
                     "bad_identity", "compare_error"):
        check("3.1.0-1", "", scenario, success=False)
    for scenario in ("api_error", "api_invalid", "api_malformed", "api_relative"):
        check("3.1.1-1", "", scenario, success=False, api=True)
        check("3.1.0-1", "3.1.1-1", scenario, success=False, install=True, api=True)

    # The explicit target contract must fail closed if corrupted or duplicated.
    launcher.write_text("# AWTARCHY_AWTWALL_MIN_VERSION=bad\n")
    check("3.1.1-1", "", success=False)
    launcher.write_text("# AWTARCHY_AWTWALL_MIN_VERSION=3.1.1\n" * 2)
    check("3.1.1-1", "", success=False)

    # Old immutable targets retain the previous icon compatibility gate and do
    # not probe the directory API which did not exist then.
    launcher.write_text('export WALLPICKER_ICONS="${WALLPICKER_ICONS:-nerd}"\n')
    check("3.0.1-1", "")
    check("3.0.0-1", "3.0.1-1", install=True)
    launcher.write_text("# historical launcher\n")
    check("3.0.1-1", "", "inventory_error")

print("PASS: optional Awtwall version prerequisite, exact identity, scanner gate, failure isolation and no downgrade")
