#!/usr/bin/env bash

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
INSTALLER="${ROOT}/awtarchy-install.sh"
LAUNCHER="${ROOT}/local/bin/awtarchy"
RUNTIME="${ROOT}/local/share/awtarchy/awtarchy-runtime.sh"
QUICKSETTINGS="${ROOT}/config/hypr/scripts/hypr_quicksettings_core.sh"
WIREGUARD="${ROOT}/config/hypr/scripts/quickshell_wireguard.sh"
WIREGUARD_PRIVILEGED="${ROOT}/local/libexec/awtarchy/wireguard-helper"
SCXCTL_PRIVILEGED="${ROOT}/local/libexec/awtarchy/scxctl-helper"
USB_HELPER="${ROOT}/config/hypr/scripts/usb_refresh_fixer.sh"
GIF_CAPTURE="${ROOT}/config/hypr/scripts/gif_capture.sh"
RESIZE_TOGGLE="${ROOT}/config/hypr/scripts/toggle_resize_if_ok.sh"
VALIDATE_WORKFLOW="${ROOT}/.forgejo/workflows/validate-private-source.yml"
NATIVE_WORKFLOW="${ROOT}/.forgejo/workflows/validate-native-arch.yml"
TMPD="$(mktemp -d)"
trap 'rm -rf -- "$TMPD"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

assert_contains() {
  local file="$1" needle="$2"
  grep -Fq -- "$needle" "$file" \
    || fail "${file#"${ROOT}/"} is missing required security boundary: ${needle}"
}

assert_not_contains() {
  local file="$1" needle="$2"
  ! grep -Fq -- "$needle" "$file" \
    || fail "${file#"${ROOT}/"} still contains unsafe behavior: ${needle}"
}

bash -n "$INSTALLER"
bash -n "$LAUNCHER"
bash -n "$RUNTIME"
bash -n "$QUICKSETTINGS"
bash -n "$WIREGUARD"
bash -n "$GIF_CAPTURE"
bash -n "$RESIZE_TOGGLE"

# AUR builds may ask for the invoking user's existing sudo authorization, but
# the installer must never create a temporary unrestricted NOPASSWD account.
assert_not_contains "$RUNTIME" 'NOPASSWD: ALL'
assert_not_contains "$RUNTIME" 'create_temp_sudoers_for_aur'
assert_contains "$RUNTIME" 'ensure_aur_sudo_access()'

# Once a launcher/runtime is target-user-owned, root must only invoke it after
# dropping to that target user. Maintenance config operations are user-scoped.
assert_contains "$INSTALLER" 'run_as_target env -u XDG_DATA_HOME -u XDG_STATE_HOME'
# shellcheck disable=SC2016
assert_contains "$INSTALLER" 'run_as_target install -m 0755 "$LAUNCHER_SOURCE" "${bin_dir}/awtarchy"'
# shellcheck disable=SC2016
assert_contains "$INSTALLER" 'run_as_target install -m 0755 "$RUNTIME_SOURCE" "${data_dir}/awtarchy-runtime.sh"'
# shellcheck disable=SC2016
assert_not_contains "$INSTALLER" '  install -m 0755 "$LAUNCHER_SOURCE" "${bin_dir}/awtarchy"'
assert_contains "$RUNTIME" 'drop_update_privileges()'
assert_contains "$LAUNCHER" 'drop_launcher_privileges()'
# shellcheck disable=SC2016
assert_not_contains "$RUNTIME" 'chown -R "${TARGET_USER}:${TARGET_USER}" "${HOME_DIR}/.ssh"'

# A sudo-invoked maintenance launcher must re-exec as the invoking desktop
# user before it creates a VPN directory or performs its own updater writes.
python3 - "$LAUNCHER" <<'PY'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")
main = text.index("main() {")
drop = text.index('drop_launcher_privileges "$@"', main)
init = text.index("init_target", drop)
vpn = text.index("ensure_vpn_directory", init)
if not main < drop < init < vpn:
    raise SystemExit("launcher privilege drop does not precede user-home operations")
PY

launcher_fixture="${TMPD}/awtarchy-root-entry"
launcher_fakebin="${TMPD}/launcher-fakebin"
launcher_home="${TMPD}/launcher-home"
launcher_runuser_log="${TMPD}/launcher-runuser.log"
mkdir -p -- "$launcher_fakebin" "$launcher_home"
# shellcheck disable=SC2016
sed \
  -e "s|/usr/bin/runuser|${launcher_fakebin}/runuser|g" \
  -e "s|/usr/bin/getent|${launcher_fakebin}/getent|g" \
  -e 's/${EUID} -ne 0/${AWTARCHY_TEST_EUID:-${EUID}} -ne 0/' \
  "$LAUNCHER" >"$launcher_fixture"
chmod 0755 "$launcher_fixture"
cat >"$launcher_fakebin/getent" <<EOF_GETENT
#!/usr/bin/bash -p
set -euo pipefail
if [[ \${1:-} == passwd && \${2:-} == awtarchytest ]]; then
  printf '%s:x:1000:1000:Awtarchy test:%s:/bin/bash\n' awtarchytest '$launcher_home'
  exit 0
fi
exec /usr/bin/getent "\$@"
EOF_GETENT
cat >"$launcher_fakebin/runuser" <<'EOF_RUNUSER'
#!/usr/bin/bash -p
set -euo pipefail
printf '%s\n' "$@" >"${AWTARCHY_TEST_RUNUSER_LOG:?}"
EOF_RUNUSER
chmod 0755 "$launcher_fakebin/getent" "$launcher_fakebin/runuser"
printf 'printf unsafe >"%s"\n' "$TMPD/launcher-startup-ran" >"$TMPD/launcher-bash-env"
env \
  "PATH=$launcher_fakebin:$PATH" \
  HOME=/root \
  USER=root \
  SUDO_USER=awtarchytest \
  SUDO_UID=1000 \
  BASH_ENV="$TMPD/launcher-bash-env" \
  AWTARCHY_TEST_EUID=0 \
  "AWTARCHY_TEST_RUNUSER_LOG=$launcher_runuser_log" \
  "$launcher_fixture" version
grep -Fxq -- '-u' "$launcher_runuser_log" \
  || fail 'root launcher did not invoke runuser'
grep -Fxq -- 'awtarchytest' "$launcher_runuser_log" \
  || fail 'root launcher did not select SUDO_USER'
grep -Fxq -- "HOME=$launcher_home" "$launcher_runuser_log" \
  || fail 'root launcher did not restore the target account home'
grep -Fxq -- 'version' "$launcher_runuser_log" \
  || fail 'root launcher did not preserve command arguments during privilege drop'
[[ ! -e $launcher_home/vpn ]] \
  || fail 'root launcher touched the target home before dropping privileges'
[[ ! -e "$TMPD/launcher-startup-ran" ]] \
  || fail 'launcher ran untrusted Bash startup code before the privilege drop'
rm -f -- "$launcher_runuser_log"
if env -u SUDO_USER -u SUDO_UID HOME="$launcher_home" USER=root \
  AWTARCHY_TEST_EUID=0 AWTARCHY_TEST_RUNUSER_LOG="$launcher_runuser_log" \
  "$launcher_fixture" version >"$TMPD/root-launcher.out" 2>&1; then
  fail 'direct root launcher was accepted'
fi
grep -Fq 'Run Awtarchy as your desktop user' "$TMPD/root-launcher.out" \
  || fail 'direct root launcher did not refuse before entering maintenance'
[[ ! -e $launcher_runuser_log && ! -e $launcher_home/vpn ]] \
  || fail 'direct root launcher reached user-owned state'
if env HOME="$launcher_home" USER=root SUDO_USER=awtarchytest SUDO_UID=2000 \
  AWTARCHY_TEST_EUID=0 AWTARCHY_TEST_RUNUSER_LOG="$launcher_runuser_log" \
  "$launcher_fixture" version >"$TMPD/root-launcher.out" 2>&1; then
  fail 'launcher accepted conflicting sudo account and UID'
fi
[[ ! -e $launcher_runuser_log ]] || fail 'mismatched sudo identity reached user code'

# Remote candidate scripts are data under review, not code to execute before
# the user has accepted the operation.
# shellcheck disable=SC2016
assert_not_contains "$RUNTIME" 'bash "$quickshell_helper"'
assert_contains "$RUNTIME" 'render_theme_target()'

# User-owned baseline state and TSV rows cannot escape the explicitly managed
# home-relative path set.
assert_contains "$RUNTIME" 'validate_managed_relative_path()'
assert_contains "$RUNTIME" 'validate_plan_row()'

# Stable release labels remain release based, while archive bytes are bound to
# the immutable commit resolved for that tag and every tar member is checked.
assert_contains "$RUNTIME" 'resolve_release_tag_commit()'
assert_contains "$RUNTIME" 'validate_source_archive()'

# Both immutable-revision download paths must enforce the same archive safety
# invariants before extracting or activating candidate code.
python3 - "$LAUNCHER" "$RUNTIME" "$TMPD" <<'PY'
import gzip
import io
from pathlib import Path
import sys
import tarfile

directory = Path(sys.argv[3])
def function(source, name):
    text = Path(source).read_text(encoding="utf-8")
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start) + 3
    return text[start:end]

(directory / "archive-validators.sh").write_text(
    function(sys.argv[1], "archive_topdir") + "\n"
    + function(sys.argv[2], "validate_source_archive"),
    encoding="utf-8",
)

def regular(name, data=b"x"):
    item = tarfile.TarInfo(name)
    item.size = len(data)
    return item, io.BytesIO(data)

def make(name, entries):
    with tarfile.open(directory / f"{name}.tar.gz", "w:gz") as archive:
        for item, data in entries:
            archive.addfile(item, data)

make("valid", [regular("awtarchy-commit/local/bin/awtarchy")])
make("duplicate", [
    regular("awtarchy-commit/local/bin/awtarchy", b"a"),
    regular("awtarchy-commit/local/bin/awtarchy", b"b"),
])
make("control", [regular("awtarchy-commit/file\x1bname")])
make("dot", [regular("awtarchy-commit/./file")])
make("repeated-separator", [regular("awtarchy-commit//file")])
make("parent", [regular("awtarchy-commit/../file")])
make("multiple-roots", [regular("awtarchy-commit/file"), regular("other/file")])
link = tarfile.TarInfo("awtarchy-commit/link")
link.type = tarfile.SYMTYPE
link.linkname = "file"
make("symlink", [(link, None)])
large = tarfile.TarInfo("awtarchy-commit/oversized")
large.size = 2 * 1024 * 1024 * 1024 + 1
with gzip.open(directory / "oversized.tar.gz", "wb") as archive:
    archive.write(large.tobuf())
    archive.write(b"\0" * 1024)
PY
# shellcheck source=/dev/null
source "$TMPD/archive-validators.sh"
for validator in archive_topdir validate_source_archive; do
  [[ $("$validator" "$TMPD/valid.tar.gz" awtarchy-commit) == awtarchy-commit ]] \
    || fail "$validator rejected a safe immutable-revision archive"
  for fixture in duplicate control dot repeated-separator parent multiple-roots symlink oversized; do
    if "$validator" "$TMPD/$fixture.tar.gz" awtarchy-commit >/dev/null 2>&1; then
      fail "$validator accepted unsafe archive fixture: $fixture"
    fi
  done
  if "$validator" "$TMPD/valid.tar.gz" wrong-commit >/dev/null 2>&1; then
    fail "$validator accepted an unexpected revision root"
  fi
done
# shellcheck disable=SC2016
assert_contains "$RUNTIME" '/releases/tags/${tag_enc}'
# shellcheck disable=SC2016
assert_contains "$RUNTIME" '/git/ref/tags/${tag_enc}'
# shellcheck disable=SC2016
assert_not_contains "$RUNTIME" '/commits/${tag_enc}'
assert_contains "$RUNTIME" 'resolve_remote_testing_branch_head()'
assert_contains "$RUNTIME" 'testing_commit_belongs_to_branch()'

# Security status must use the same installed scanner as package builds,
# rather than accepting an arbitrary scanner earlier on the user PATH.
mkdir -p "$TMPD/scanner-bin" "$TMPD/scanner-shadow" "$TMPD/vaur-home"
cat >"$TMPD/scanner-shadow/aur-scan" <<'SCAN_SHADOW'
#!/usr/bin/bash -p
printf 'untrusted scanner\n'
SCAN_SHADOW
cat >"$TMPD/scanner-bin/aur-scan" <<'SCAN_REAL'
#!/usr/bin/bash -p
printf 'trusted scanner\n'
SCAN_REAL
chmod 0755 "$TMPD/scanner-shadow/aur-scan" "$TMPD/scanner-bin/aur-scan"
# Substitute only the fixed installed path for a local fixture. The actual
# production status implementation and its PATH lookup behavior are tested.
python3 - "$LAUNCHER" "$TMPD" <<'PY_FIXTURE'
from pathlib import Path
import sys
source = Path(sys.argv[1]).read_text()
directory = Path(sys.argv[2])
parts = []
for name in ("aur_security_vaur", "aur_security_status"):
    start = source.index(f"{name}() {{")
    end = source.index("\n}\n", start) + 3
    parts.append(source[start:end])
(directory / "aur-security-functions.sh").write_text(
    "\n".join(parts).replace("/usr/bin/aur-scan", str(directory / "scanner-bin/aur-scan"))
)
PY_FIXTURE
(
  # shellcheck source=/dev/null
  source "$TMPD/aur-security-functions.sh"
  output="$(PATH="$TMPD/scanner-shadow:$PATH" TARGET_HOME="$TMPD/vaur-home" aur_security_status)"
  grep -Fxq 'Local aur-scanner: trusted scanner' <<<"$output" \
    || fail 'AUR Security status accepted a PATH-shadowed scanner'
  mv "$TMPD/scanner-bin/aur-scan" "$TMPD/scanner-bin/aur-scan.disabled"
  if output="$(PATH="$TMPD/scanner-shadow:$PATH" TARGET_HOME="$TMPD/vaur-home" aur_security_status)"; then
    fail 'AUR Security status accepted shadow scanner when installed scanner was absent'
  fi
  grep -Fxq 'Local aur-scanner: unavailable' <<<"$output" \
    || fail 'AUR Security status did not report the missing installed scanner'
  mkdir -p "$TMPD/vaur-shadow"
  printf 'raise RuntimeError("unexpected module imported")\n' >"$TMPD/vaur-shadow/re.py"
  printf 'import re\nprint("trusted advisory helper")\n' >"$TMPD/vaur-home/awtarchy-vaur.py"
  output="$(PYTHONPATH="$TMPD/vaur-shadow" INSTALL_DIR="$TMPD/vaur-home" aur_security_vaur status)"
  [[ "$output" == 'trusted advisory helper' ]] \
    || fail 'VAUR advisory helper imported modules from an uncontrolled Python search path'
)
# shellcheck disable=SC2016
assert_not_contains "$LAUNCHER" 'command aur-scan'
# shellcheck disable=SC2016
assert_not_contains "$RUNTIME" '/usr/bin/python3 "$vaur_helper"'
# shellcheck disable=SC2016
assert_not_contains "$RUNTIME" '/usr/bin/python3 "$REPO_DIR/local/share/awtarchy/awtarchy-vaur.py"'
# shellcheck disable=SC2016
assert_not_contains "$RUNTIME" '/usr/bin/python3 "$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-vaur.py"'

# Sudoers staging is root-owned from creation through validation and rename.
# shellcheck disable=SC2016
assert_contains "$QUICKSETTINGS" 'sudo -n /usr/bin/mktemp "${sudoers_dir}/.${sudoers_name}.XXXXXX"'
# shellcheck disable=SC2016
assert_not_contains "$QUICKSETTINGS" 'printf '\''%s ALL=(root) NOPASSWD: /usr/bin/scxctl\n'\'' "$user" > "$tmpfile"'

# Verify the installer directory walk with simulated root metadata. Existing
# fixture directories are real; no privileged mkdir/chown is performed.
installer_tree="$TMPD/installer-tree"
mkdir -m 0750 -- "$installer_tree" "$installer_tree/etc" "$installer_tree/etc/sudoers.d"
cat >"$TMPD/installer-stat" <<'INSTALLER_STAT'
#!/usr/bin/bash -p
set -euo pipefail
target="${*: -1}"
owner=0
if [[ "${AWTARCHY_TEST_BAD_OWNER:-}" == "$target" ]]; then owner=1000; fi
printf '%s:0:%s\n' "$owner" "$(/usr/bin/stat -c %a -- "$target")"
INSTALLER_STAT
chmod 0755 "$TMPD/installer-stat"
python3 - "$INSTALLER" "$TMPD/installer-dir.sh" "$TMPD/installer-stat" <<'PY_INSTALLER_DIR'
from pathlib import Path
import re
import sys

text = Path(sys.argv[1]).read_text()
body = re.search(r"(?ms)^ensure_trusted_installer_directory\(\) \{\n.*?^}", text).group()
Path(sys.argv[2]).write_text(body.replace("/usr/bin/stat", sys.argv[3]) + "\n")
PY_INSTALLER_DIR
# shellcheck source=/dev/null
source "$TMPD/installer-dir.sh"
AWTARCHY_TEST_SYSTEM_ROOT="$installer_tree" \
  ensure_trusted_installer_directory "$installer_tree/etc/sudoers.d" 0755 \
  || fail 'installer rejected a trusted root directory'
[[ $(stat -c %a -- "$installer_tree/etc/sudoers.d") == 750 ]] \
  || fail 'installer changed trusted directory mode'
chmod 0777 -- "$installer_tree/etc"
if AWTARCHY_TEST_SYSTEM_ROOT="$installer_tree" \
  ensure_trusted_installer_directory "$installer_tree/etc/sudoers.d" 0750; then
  fail 'installer accepted a writable privileged directory ancestor'
fi
chmod 0750 -- "$installer_tree/etc"
if AWTARCHY_TEST_SYSTEM_ROOT="$installer_tree" AWTARCHY_TEST_BAD_OWNER="$installer_tree/etc" \
  ensure_trusted_installer_directory "$installer_tree/etc/sudoers.d" 0750; then
  fail 'installer accepted a nonroot privileged directory ancestor'
fi
mv -- "$installer_tree/etc" "$installer_tree/etc.real"
ln -s -- "$installer_tree/etc.real" "$installer_tree/etc"
if AWTARCHY_TEST_SYSTEM_ROOT="$installer_tree" \
  ensure_trusted_installer_directory "$installer_tree/etc/sudoers.d" 0755; then
  fail 'installer accepted a symbolic-link privileged directory ancestor'
fi
[[ $(stat -c %a -- "$installer_tree/etc.real/sudoers.d") == 750 ]] \
  || fail 'installer changed a symbolic-link directory target'
rm -- "$installer_tree/etc"
mv -- "$installer_tree/etc.real" "$installer_tree/etc"

# Exercise the real scheduler policy transaction with simulated sudo and
# filesystem fixtures. No real /etc files, authentication or hardware are used.
scx_policy_dir="$TMPD/scheduler-sudoers"
mkdir -m 0750 -- "$scx_policy_dir"
python3 - "$QUICKSETTINGS" "$TMPD/scx-policy.sh" "$scx_policy_dir" <<'PY_SCX_POLICY'
from pathlib import Path
import re
import sys

text = Path(sys.argv[1]).read_text()
body = re.search(r"(?ms)^ensure_scxctl_nopasswd_rule\(\) \{\n.*?^}", text).group()
Path(sys.argv[2]).write_text(body.replace("/etc/sudoers.d", sys.argv[3]) + "\n")
PY_SCX_POLICY
(
  # shellcheck source=/dev/null
  source "$TMPD/scx-policy.sh"
  export TITLE='Scheduler fixture' SCXCTL_HELPER='/usr/local/libexec/awtarchy/scxctl-helper'
  # These mocks are called indirectly by the extracted scheduler transaction.
  # shellcheck disable=SC2317,SC2329
  have_cmd() { return 0; }
  # shellcheck disable=SC2317,SC2329
  scxctl_helper_is_safe() { return 0; }
  # shellcheck disable=SC2317,SC2329
  sudoers_included() { return 0; }
  # shellcheck disable=SC2317,SC2329
  sudo() {
    case "$1" in
      -v|-k) return 0 ;;
      -n) shift ;;
    esac
    local tool="${1##*/}" target
    shift
    case "$tool" in
      test) /usr/bin/test "$@" ;;
      stat)
        target="${*: -1}"
        printf '0:0:%s\n' "$(/usr/bin/stat -c %a -- "$target")"
        ;;
      mktemp|chmod|mv|rm|sha256sum) "/usr/bin/$tool" "$@" ;;
      chown) return 0 ;;
      tee)
        /usr/bin/tee "$@" || return 1
        if [[ "${SCX_TEST_TAMPER:-0}" == 1 ]]; then
          printf '%s\n' 'unexpected policy bytes' >>"${*: -1}"
        fi
        ;;
      visudo) [[ "${SCX_TEST_VISUDO_FAIL:-0}" != 1 ]] ;;
      scxctl-helper) [[ "$*" == list ]] ;;
      *) fail "unexpected simulated sudo operation: $tool" ;;
    esac
  }
  scx_policy_file="$scx_policy_dir/90-hypr-quicksettings-scxctl-$(id -un)"
  chmod 0777 -- "$scx_policy_dir"
  if ensure_scxctl_nopasswd_rule tty 1 >/dev/null; then
    fail 'scheduler policy writer accepted an unsafe sudoers directory'
  fi
  [[ ! -e "$scx_policy_file" ]] || fail 'unsafe directory received a policy'
  chmod 0750 -- "$scx_policy_dir"
  mv -- "$scx_policy_dir" "$scx_policy_dir.real"
  ln -s -- "$scx_policy_dir.real" "$scx_policy_dir"
  if ensure_scxctl_nopasswd_rule tty 1 >/dev/null; then
    fail 'scheduler policy writer accepted a symbolic-link sudoers directory'
  fi
  [[ ! -e "$scx_policy_file" ]] || fail 'symbolic-link directory received a policy'
  rm -- "$scx_policy_dir"
  mv -- "$scx_policy_dir.real" "$scx_policy_dir"
  printf '%s\n' 'sentinel' >"$TMPD/scx-policy-sentinel"
  ln -s -- "$TMPD/scx-policy-sentinel" "$scx_policy_file"
  if ensure_scxctl_nopasswd_rule tty 1 >/dev/null; then
    fail 'scheduler policy writer accepted a symbolic-link policy'
  fi
  [[ -L "$scx_policy_file" && $(<"$TMPD/scx-policy-sentinel") == sentinel ]] \
    || fail 'symbolic-link policy or target was modified'
  rm -- "$scx_policy_file"
  ensure_scxctl_nopasswd_rule tty 1 >/dev/null || fail "fresh scheduler policy install failed: ${MSG:-unknown}"
  [[ $(<"$scx_policy_file") == "$(id -un) ALL=(root) NOPASSWD: $SCXCTL_HELPER" ]] \
    || fail 'fresh scheduler policy differs from expected rule'
  chmod 0644 -- "$scx_policy_file"
  printf '%s\n' 'previous policy' >"$scx_policy_file"
  chmod 0440 -- "$scx_policy_file"
  if SCX_TEST_TAMPER=1 ensure_scxctl_nopasswd_rule tty 1 >/dev/null; then
    fail 'scheduler policy writer accepted mismatching staged bytes'
  fi
  [[ $(<"$scx_policy_file") == 'previous policy' ]] || fail 'tampered stage replaced existing policy'
  if SCX_TEST_VISUDO_FAIL=1 ensure_scxctl_nopasswd_rule tty 1 >/dev/null; then
    fail 'scheduler policy writer accepted a failed visudo check'
  fi
  [[ $(<"$scx_policy_file") == 'previous policy' ]] || fail 'invalid stage replaced existing policy'
  ensure_scxctl_nopasswd_rule tty 1 >/dev/null || fail "scheduler policy repair failed: ${MSG:-unknown}"
  [[ $(<"$scx_policy_file") == "$(id -un) ALL=(root) NOPASSWD: $SCXCTL_HELPER" ]] \
    || fail 'scheduler policy repair did not preserve exact restricted command'
  [[ $(stat -c %a -- "$scx_policy_file") == 440 ]] || fail 'scheduler policy repair used unsafe mode'
)
# No unvalidated staging file survives a failed or successful transaction.
[[ -z $(find "$scx_policy_dir" -maxdepth 1 -name '.*' -print -quit) ]] \
  || fail 'scheduler policy transaction left a staging file behind'

# The passwordless scheduler boundary is a fixed root-owned broker, not the
# complete external scxctl CLI. Exercise both accepted UI forms and malformed
# direct calls through the same broker parser.
[[ -f $SCXCTL_PRIVILEGED ]] || fail 'root-owned scxctl helper source is missing'
bash -n "$SCXCTL_PRIVILEGED"
[[ $(head -n1 "$SCXCTL_PRIVILEGED") == '#!/usr/bin/bash -p' ]] \
  || fail 'privileged scxctl helper does not use isolated Bash startup'
assert_contains "$QUICKSETTINGS" 'SCXCTL_HELPER="/usr/local/libexec/awtarchy/scxctl-helper"'
assert_not_contains "$QUICKSETTINGS" 'NOPASSWD: /usr/bin/scxctl'
assert_not_contains "$QUICKSETTINGS" 'sudo -n /usr/bin/scxctl'

scx_fixture="${TMPD}/scxctl-helper"
scx_log="${TMPD}/scxctl.log"
scx_fake="${TMPD}/scxctl"
sed "s|^SCXCTL=.*|SCXCTL=\"${scx_fake}\"|" "$SCXCTL_PRIVILEGED" >"$scx_fixture"
cat >"$scx_fake" <<'EOF_SCXCTL'
#!/usr/bin/bash -p
set -euo pipefail
printf '%s\n' "$@" >>"${AWTARCHY_TEST_SCXCTL_LOG:?}"
EOF_SCXCTL
chmod 0755 "$scx_fixture" "$scx_fake"
# Run only fake scheduler list or rejected USB operations; the fixture never
# touches real sched-ext or USB hardware. Neither helper should run startup
# hooks supplied in a caller-controlled environment.
printf 'printf unsafe >"%s"\n' "$TMPD/helper-bash-startup-ran" >"$TMPD/helper-bash-env"
env BASH_ENV="$TMPD/helper-bash-env" AWTARCHY_TEST_SCXCTL_LOG="$scx_log" \
  "$scx_fixture" list
[[ ! -e "$TMPD/helper-bash-startup-ran" ]] \
  || fail 'scxctl helper ran untrusted Bash startup code'
usb_fixture="$TMPD/usb-refresh-fixer"
sed "s|^PRIVILEGED_HELPER=.*|PRIVILEGED_HELPER=\"$usb_fixture\"|" "$USB_HELPER" >"$usb_fixture"
chmod 0755 "$usb_fixture"
if env BASH_ENV="$TMPD/helper-bash-env" "$usb_fixture" unsupported-operation >/dev/null 2>&1; then
  fail 'USB helper accepted an unsupported operation'
fi
[[ ! -e "$TMPD/helper-bash-startup-ran" ]] \
  || fail 'USB helper ran untrusted Bash startup code'
[[ $(head -n1 "$USB_HELPER") == '#!/usr/bin/bash -p' ]] \
  || fail 'USB helper does not use isolated Bash startup'
# shellcheck disable=SC2016
assert_contains "$SCXCTL_PRIVILEGED" '"$PYTHON" -I -B -c "$python_code"'

for command in \
  'list' \
  'get' \
  'stop' \
  'start --sched beerland' \
  'switch --sched lavd --args --performance'; do
  # The production caller passes each field as a separate argument.
  IFS=' ' read -r -a fields <<<"$command"
  AWTARCHY_TEST_SCXCTL_LOG="$scx_log" "$scx_fixture" "${fields[@]}" \
    || fail "privileged scxctl helper rejected supported form: $command"
done
for command in \
  'status' \
  'start --sched arbitrary' \
  'start --args unsafe' \
  'stop extra'; do
  IFS=' ' read -r -a fields <<<"$command"
  if AWTARCHY_TEST_SCXCTL_LOG="$scx_log" "$scx_fixture" "${fields[@]}" \
      >/dev/null 2>&1; then
    fail "privileged scxctl helper accepted unsupported form: $command"
  fi
done
if AWTARCHY_TEST_SCXCTL_LOG="$scx_log" "$scx_fixture" \
    start --sched lavd --args $'ok\nunsafe' >/dev/null 2>&1; then
  fail 'privileged scxctl helper accepted control characters in scheduler args'
fi

# Cross-invocation PID/state files belong below a verified private desktop
# runtime directory. A symlinked XDG_RUNTIME_DIR must be rejected before either
# script reaches recorder or compositor commands.
assert_not_contains "$GIF_CAPTURE" '/tmp/gif-record-'
assert_not_contains "$RESIZE_TOGGLE" '/tmp/hypr-resize.'
assert_contains "$GIF_CAPTURE" 'XDG_RUNTIME_DIR'
assert_contains "$RESIZE_TOGGLE" 'XDG_RUNTIME_DIR'

runtime_fakebin="${TMPD}/runtime-fakebin"
runtime_safe="${TMPD}/runtime-safe"
runtime_link="${TMPD}/runtime-link"
runtime_marker="${TMPD}/runtime-command-ran"
mkdir -m 0700 -- "$runtime_fakebin" "$runtime_safe"
ln -s -- "$runtime_safe" "$runtime_link"
for command in wf-recorder ffmpeg notify-send jq pkill; do
  printf '%s\n' '#!/usr/bin/env bash' 'exit 0' >"${runtime_fakebin}/${command}"
done
cat >"${runtime_fakebin}/slurp" <<'EOF_SLURP'
#!/usr/bin/env bash
: >"${AWTARCHY_TEST_RUNTIME_MARKER:?}"
exit 1
EOF_SLURP
cat >"${runtime_fakebin}/hyprctl" <<'EOF_HYPRCTL'
#!/usr/bin/env bash
: >"${AWTARCHY_TEST_RUNTIME_MARKER:?}"
printf '%s\n' null
EOF_HYPRCTL
chmod 0755 "$runtime_fakebin"/*

if env PATH="$runtime_fakebin:$PATH" HOME="$TMPD" USER="$(id -un)" \
    XDG_RUNTIME_DIR="$runtime_link" AWTARCHY_TEST_RUNTIME_MARKER="$runtime_marker" \
    bash "$GIF_CAPTURE" >/dev/null 2>&1; then
  fail 'GIF capture accepted a symlinked XDG runtime directory'
fi
[[ ! -e $runtime_marker ]] \
  || fail 'GIF capture reached recorder commands before rejecting unsafe runtime state'
if env PATH="$runtime_fakebin:$PATH" HOME="$TMPD" USER="$(id -un)" \
    XDG_RUNTIME_DIR="$runtime_link" AWTARCHY_TEST_RUNTIME_MARKER="$runtime_marker" \
    bash "$RESIZE_TOGGLE" >/dev/null 2>&1; then
  fail 'resize toggle accepted a symlinked XDG runtime directory'
fi
[[ ! -e $runtime_marker ]] \
  || fail 'resize toggle reached compositor commands before rejecting unsafe runtime state'

env PATH="$runtime_fakebin:$PATH" HOME="$TMPD" USER="$(id -un)" \
  XDG_RUNTIME_DIR="$runtime_safe" AWTARCHY_TEST_RUNTIME_MARKER="$runtime_marker" \
  bash "$GIF_CAPTURE" >/dev/null 2>&1 || true
[[ -d $runtime_safe/awtarchy ]] \
  || fail 'GIF capture did not create private Awtarchy runtime state'
[[ $(stat -c '%u:%a' "$runtime_safe/awtarchy") == "$(id -u):700" ]] \
  || fail 'Awtarchy desktop runtime state ownership or mode is unsafe'

# The privileged WireGuard process reopens and snapshots the profile itself;
# the user-owned wrapper never passes a mutable profile path to wg-quick.
[[ -f $WIREGUARD_PRIVILEGED ]] || fail 'root-owned WireGuard helper source is missing'
PYTHONDONTWRITEBYTECODE=1 python3 - "$WIREGUARD_PRIVILEGED" "$TMPD" <<'PY'
from importlib.machinery import SourceFileLoader
from pathlib import Path
import os
import signal
import sys

module = SourceFileLoader("awtarchy_wireguard_helper", sys.argv[1]).load_module()
home = Path(sys.argv[2]) / "home"
vpn = home / "vpn"
vpn.mkdir(parents=True, mode=0o700)
home.chmod(0o700)
vpn.chmod(0o700)
safe = vpn / "safe.conf"
safe.write_text("[Interface]\nPrivateKey = test\n", encoding="utf-8")
safe.chmod(0o600)
assert module.read_profile_snapshot(str(home), os.getuid(), "safe").startswith(b"[Interface]")

unsafe = vpn / "unsafe.conf"
unsafe.write_text("[Interface]\nPostUp = touch /tmp/pwned\n", encoding="utf-8")
unsafe.chmod(0o600)
try:
    module.read_profile_snapshot(str(home), os.getuid(), "unsafe")
except module.ProfileError:
    pass
else:
    raise SystemExit("privileged WireGuard helper accepted a command hook")

for index, directive in enumerate(
    (
        "PreUp # imported = touch /tmp/pwned",
        "PostUp#comment=touch /tmp/pwned",
        "PreDown \t# imported = touch /tmp/pwned",
        "PostDown #= touch /tmp/pwned",
    ),
    start=1,
):
    hidden = vpn / f"hidden{index}.conf"
    hidden.write_text(f"[Interface]\n{directive}\n", encoding="utf-8")
    hidden.chmod(0o600)
    try:
        module.read_profile_snapshot(str(home), os.getuid(), f"hidden{index}")
    except module.ProfileError:
        pass
    else:
        raise SystemExit(
            f"privileged WireGuard helper accepted a comment-obfuscated hook: {directive}"
        )

linked = vpn / "linked.conf"
linked.symlink_to(safe.name)
try:
    module.read_profile_snapshot(str(home), os.getuid(), "linked")
except (module.ProfileError, OSError):
    pass
else:
    raise SystemExit("privileged WireGuard helper followed a profile symlink")

# The profile is attacker-controlled user state. Opening a FIFO read-only
# must not wait for a writer before fstat can reject the non-regular file.
fifo = vpn / "fifo.conf"
os.mkfifo(fifo, 0o600)

def profile_open_timed_out(signum, frame):
    raise TimeoutError("privileged WireGuard helper blocked opening a FIFO")

signal.signal(signal.SIGALRM, profile_open_timed_out)
signal.alarm(2)
try:
    module.read_profile_snapshot(str(home), os.getuid(), "fifo")
except module.ProfileError:
    pass
else:
    raise SystemExit("privileged WireGuard helper accepted a FIFO")
finally:
    signal.alarm(0)
PY
# Direct execution of the privileged helper must ignore user Python startup
# and module search path overrides. Invalid arguments exercise startup only.
mkdir -p "$TMPD/wg-module-shadow"
printf '%s\n' 'raise RuntimeError("unexpected user module imported")' >"$TMPD/wg-module-shadow/re.py"
if PYTHONPATH="$TMPD/wg-module-shadow" "$WIREGUARD_PRIVILEGED" >"$TMPD/wg-startup.out" 2>&1; then
  fail 'WireGuard helper accepted missing arguments'
fi
grep -Fq 'usage: wireguard-helper' "$TMPD/wg-startup.out" \
  || fail 'WireGuard helper startup was affected by a user module path'
assert_contains "$WIREGUARD" 'WIREGUARD_HELPER="/usr/local/libexec/awtarchy/wireguard-helper"'
# shellcheck disable=SC2016
assert_not_contains "$WIREGUARD" 'exec pkexec "$WG_QUICK" "$action" "$conf"'

# Forgejo ignores workflow permissions. Restrict CI to trusted private pushes,
# temporary credentials, isolated runners, exact checkout and no publishers.
[[ ! -d "$ROOT/.github/workflows" ]] || fail 'GitHub Actions were restored'
[[ ! -d "$ROOT/.gitea" ]] || fail 'Retired Gitea CI was restored'
for workflow in "$VALIDATE_WORKFLOW" "$NATIVE_WORKFLOW"; do
  [[ -f "$workflow" ]] || fail 'Missing private validation workflow'
  assert_contains "$workflow" '  push:'
  assert_contains "$workflow" '    branches:'
  assert_contains "$workflow" '  workflow_dispatch:'
  assert_not_contains "$workflow" 'pull_request:'
  assert_not_contains "$workflow" 'pull_request_target:'
  assert_not_contains "$workflow" 'permissions:'
  # shellcheck disable=SC2016
  assert_contains "$workflow" 'JOB_TOKEN: ${{ secrets.FORGEJO_TOKEN }}'
  # shellcheck disable=SC2016
  assert_contains "$workflow" 'EXPECTED_SHA: ${{ forgejo.sha }}'
  assert_contains "$workflow" 'GIT_TERMINAL_PROMPT=0 git -c credential.helper='
  assert_contains "$workflow" 'test ! -e /etc/forgejo-runner'
  assert_contains "$workflow" 'test ! -e /etc/gitea-runner'
  assert_contains "$workflow" 'test ! -S /var/run/docker.sock'
  assert_contains "$workflow" 'http.followRedirects=false'
  # shellcheck disable=SC2016
  assert_contains "$workflow" 'test "$(git rev-parse HEAD)" = "$EXPECTED_SHA"'
  assert_not_contains "$workflow" 'uses:'
  assert_not_contains "$workflow" 'contents: write'
  assert_not_contains "$workflow" 'pull-requests: write'
done

printf 'PASS: installer, updater, and privileged helper security boundaries\n'
