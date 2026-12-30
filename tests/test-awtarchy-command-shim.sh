#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALLER_SOURCE="${ROOT}/awtarchy-install.sh"
TMP="$(mktemp -d)"

cleanup() {
  rm -rf -- "$TMP"
}
trap cleanup EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

assert_executable() {
  [[ -x $1 ]] || fail "not executable: $1"
}

assert_contains() {
  grep -Fq -- "$2" "$1" || fail "missing expected text in $1: $2"
}

bash -n "$INSTALLER_SOURCE"

repo="${TMP}/repo"
mkdir -p "$repo/local/bin" "$repo/local/share/awtarchy"
cp -- "$INSTALLER_SOURCE" "$repo/awtarchy-install.sh"

cat >"$repo/local/bin/awtarchy" <<'EOF_LAUNCHER'
#!/usr/bin/env bash
printf 'Awtarchy local launcher reached: %s\n' "$*"
EOF_LAUNCHER
chmod 0755 "$repo/local/bin/awtarchy"

cat >"$repo/local/share/awtarchy/awtarchy-runtime.sh" <<'EOF_RUNTIME'
#!/usr/bin/env bash
set -Eeuo pipefail
[[ -x ${AWTARCHY_EXPECTED_SYSTEM_SHIM:?} ]]
grep -Fq '# Awtarchy user-local command shim' "$AWTARCHY_EXPECTED_SYSTEM_SHIM"
printf 'Fresh-install runtime reached after system shim creation.\n'
EOF_RUNTIME
chmod 0755 "$repo/local/share/awtarchy/awtarchy-runtime.sh"
# Keep the command-shim fixture minimal while supplying the new mandatory
# stable compositor launch sources.
cp -- "$ROOT/local/share/awtarchy/awtarchy-compositor-stable.sh" \
  "$repo/local/share/awtarchy/awtarchy-compositor-stable.sh"
cp -- "$ROOT/local/share/awtarchy/awtarchy-compositor-manager.sh" \
  "$repo/local/share/awtarchy/awtarchy-compositor-manager.sh"

existing_home="${TMP}/existing-home"
existing_bin="${TMP}/existing-system-bin"
mkdir -p \
  "$existing_home/.local/bin" \
  "$existing_home/.local/share/awtarchy" \
  "$existing_home/.local/state/awtarchy" \
  "$existing_home/.config/foot" \
  "$existing_home/.config/quickshell/awtarchy" \
  "$existing_home/.config/hypr" \
  "$existing_bin"
cp -- "$repo/local/bin/awtarchy" "$existing_home/.local/bin/awtarchy"
cp -- "$repo/local/share/awtarchy/awtarchy-runtime.sh" \
  "$existing_home/.local/share/awtarchy/awtarchy-runtime.sh"
chmod 0755 \
  "$existing_home/.local/bin/awtarchy" \
  "$existing_home/.local/share/awtarchy/awtarchy-runtime.sh"
# This fixture is a genuinely completed desktop, not merely a launcher.
: >"$existing_home/.local/state/awtarchy/config-version"
: >"$existing_home/.config/foot/foot.ini"
: >"$existing_home/.config/quickshell/awtarchy/shell.qml"
: >"$existing_home/.config/hypr/hyprland.lua"
cat >"$existing_bin/pacman" <<'EOF_PACKAGES'
#!/usr/bin/env bash
[[ "${1:-}" == -Qq ]] || exit 1
shift
for pkg in "$@"; do
  case "$pkg" in foot|quickshell|hyprland) ;; *) exit 1 ;; esac
done
EOF_PACKAGES
chmod 0755 "$existing_bin/pacman"

existing_output="$(
  PATH="$existing_bin:$PATH" \
  HOME="$existing_home" \
  USER="$(id -un)" \
  AWTARCHY_SYSTEM_BIN_DIR="$existing_bin" \
    bash "$repo/awtarchy-install.sh"
)"
assert_executable "$existing_bin/awtarchy"
assert_contains "$existing_bin/awtarchy" '# Awtarchy user-local command shim'
assert_contains "$existing_bin/awtarchy" '/usr/bin/getent'
assert_contains "$existing_bin/awtarchy" '/usr/bin/runuser'
grep -Fq 'Awtarchy is already installed' <<<"$existing_output" \
  || fail 'installer did not retain existing-install detection'

# The root-owned shim must drop privileges before it opens a user-writable
# launcher. Use a rewritten test fixture so this boundary is exercised without
# requiring a real sudo-capable account on the test host.
shim_fixture="${TMP}/awtarchy-root-shim"
shim_fakebin="${TMP}/shim-fakebin"
shim_user_home="${TMP}/shim-user-home"
shim_runuser_log="${TMP}/shim-runuser.log"
shim_root_marker="${TMP}/shim-user-launcher-ran-as-root"
mkdir -p "$shim_fakebin" "$shim_user_home/.local/bin"
# shellcheck disable=SC2016
sed \
  -e "s|/usr/bin/getent|${shim_fakebin}/getent|g" \
  -e "s|/usr/bin/runuser|${shim_fakebin}/runuser|g" \
  -e 's/${EUID} -eq 0/${AWTARCHY_TEST_EUID:-${EUID}} -eq 0/g' \
  "$existing_bin/awtarchy" >"$shim_fixture"
chmod 0755 "$shim_fixture"
cat >"$shim_fakebin/getent" <<EOF_GETENT
#!/usr/bin/bash -p
set -euo pipefail
if [[ \${1:-} == passwd && \${2:-} == awtarchytest ]]; then
  printf '%s:x:1000:1000:Awtarchy test:%s:/bin/bash\n' awtarchytest '$shim_user_home'
  exit 0
fi
exit 2
EOF_GETENT
cat >"$shim_fakebin/runuser" <<'EOF_RUNUSER'
#!/usr/bin/bash -p
set -euo pipefail
printf '%s\n' "$@" >"${AWTARCHY_TEST_RUNUSER_LOG:?}"
EOF_RUNUSER
cat >"$shim_user_home/.local/bin/awtarchy" <<EOF_UNTRUSTED
#!/usr/bin/env bash
printf '%s\n' root >'$shim_root_marker'
EOF_UNTRUSTED
chmod 0755 \
  "$shim_fakebin/getent" \
  "$shim_fakebin/runuser" \
  "$shim_user_home/.local/bin/awtarchy"
printf 'printf unsafe >"%s"\n' "$TMP/shim-startup-ran" >"$TMP/shim-bash-env"
env \
  HOME="$shim_user_home" \
  USER=root \
  SUDO_USER=awtarchytest \
  SUDO_UID=1000 \
  BASH_ENV="$TMP/shim-bash-env" \
  AWTARCHY_TEST_EUID=0 \
  AWTARCHY_TEST_RUNUSER_LOG="$shim_runuser_log" \
  "$shim_fixture" version
[[ ! -e $shim_root_marker ]] \
  || fail 'root-owned system shim executed the user-writable launcher before dropping privileges'
grep -Fxq -- '-u' "$shim_runuser_log" \
  || fail 'root-owned system shim did not invoke runuser'
grep -Fxq -- 'awtarchytest' "$shim_runuser_log" \
  || fail 'root-owned system shim did not select the validated SUDO_USER'
grep -Fxq -- "$shim_user_home/.local/bin/awtarchy" "$shim_runuser_log" \
  || fail 'root-owned system shim did not pass the validated user launcher to runuser'
grep -Fxq -- 'version' "$shim_runuser_log" \
  || fail 'root-owned system shim did not preserve launcher arguments'
[[ ! -e "$TMP/shim-startup-ran" ]] || fail 'system shim ran untrusted Bash startup before dropping privileges'
rm -f -- "$shim_runuser_log"
if env HOME="$shim_user_home" USER=root SUDO_USER=awtarchytest SUDO_UID=2000 \
  AWTARCHY_TEST_EUID=0 AWTARCHY_TEST_RUNUSER_LOG="$shim_runuser_log" \
  "$shim_fixture" version >"$TMP/shim-refusal.out" 2>&1; then
  fail 'system shim accepted conflicting sudo account and UID'
fi
[[ ! -e $shim_runuser_log && ! -e $shim_root_marker ]] || fail 'mismatched sudo identity reached user code'

if [[ ${EUID} -eq 0 ]]; then
  set +e
  shim_output="$(
    env -i \
      HOME="$existing_home" \
      USER=root \
      PATH="$existing_bin:/usr/bin:/bin" \
        awtarchy version 2>&1
  )"
  shim_rc=$?
  set -e
  (( shim_rc != 0 )) \
    || fail 'system shim accepted a root invocation without a non-root SUDO_USER'
  grep -Fq 'Refusing to run a user-local Awtarchy command as root' <<<"$shim_output" \
    || fail 'root-only system shim failure did not explain the privilege boundary'

  nonroot_shim="${TMP}/awtarchy-nonroot-shim"
  # shellcheck disable=SC2016
  sed \
    -e 's/${EUID} -eq 0/${AWTARCHY_TEST_EUID:-${EUID}} -eq 0/g' \
    "$existing_bin/awtarchy" >"$nonroot_shim"
  chmod 0755 "$nonroot_shim"
  shim_output="$(
    env -i \
      HOME="$existing_home" \
      USER="$(id -un)" \
      PATH="$existing_bin:/usr/bin:/bin" \
      AWTARCHY_TEST_EUID=1000 \
        "$nonroot_shim" version
  )"
else
  shim_output="$(
    env -i \
      HOME="$existing_home" \
      USER="$(id -un)" \
      PATH="$existing_bin:/usr/bin:/bin" \
        awtarchy version
  )"
fi
grep -Fq 'Awtarchy local launcher reached: version' <<<"$shim_output" \
  || fail 'system shim did not dispatch a non-root call to the user-local command'

shim_hash_before="$(sha256sum "$existing_bin/awtarchy" | awk '{print $1}')"
PATH="$existing_bin:$PATH" \
HOME="$existing_home" \
USER="$(id -un)" \
AWTARCHY_SYSTEM_BIN_DIR="$existing_bin" \
  bash "$repo/awtarchy-install.sh" >/dev/null
shim_hash_after="$(sha256sum "$existing_bin/awtarchy" | awk '{print $1}')"
[[ $shim_hash_before == "$shim_hash_after" ]] \
  || fail 'rerunning the installer changed the system shim unexpectedly'

conflict_bin="${TMP}/conflict-system-bin"
mkdir -p "$conflict_bin"
printf '%s\n' '#!/usr/bin/env bash' 'exit 42' >"$conflict_bin/awtarchy"
chmod 0755 "$conflict_bin/awtarchy"
conflict_hash_before="$(sha256sum "$conflict_bin/awtarchy" | awk '{print $1}')"
conflict_output="$(
  PATH="$existing_bin:$PATH" \
  HOME="$existing_home" \
  USER="$(id -un)" \
  AWTARCHY_SYSTEM_BIN_DIR="$conflict_bin" \
    bash "$repo/awtarchy-install.sh" 2>&1
)"
conflict_hash_after="$(sha256sum "$conflict_bin/awtarchy" | awk '{print $1}')"
[[ $conflict_hash_before == "$conflict_hash_after" ]] \
  || fail 'installer overwrote an unrelated system command'
grep -Fq 'Refusing to replace an existing non-Awtarchy command' <<<"$conflict_output" \
  || fail 'installer did not explain the system-command conflict'

legacy_dry_home="${TMP}/legacy-dry-home"
legacy_dry_bin="${TMP}/legacy-dry-system-bin"
mkdir -p "$legacy_dry_home/.cache/awtarchy" "$legacy_dry_home/.config/hypr" "$legacy_dry_bin"
: >"$legacy_dry_home/.config/hypr/hyprland.lua"
printf 'tag=v0.8.0\n' >"$legacy_dry_home/.cache/awtarchy/version"
PATH="$existing_bin:$PATH" \
HOME="$legacy_dry_home" \
USER="$(id -un)" \
AWTARCHY_SYSTEM_BIN_DIR="$legacy_dry_bin" \
  bash "$repo/awtarchy-install.sh" --dry-run >/dev/null
[[ ! -e "$legacy_dry_bin/awtarchy" ]] \
  || fail 'dry-run installed the system command shim'

fresh_home="${TMP}/fresh-home"
fresh_bin="${TMP}/fresh-system-bin"
mkdir -p "$fresh_home" "$fresh_bin"
fresh_output="$(
  HOME="$fresh_home" \
  USER="$(id -un)" \
  AWTARCHY_SYSTEM_BIN_DIR="$fresh_bin" \
  AWTARCHY_EXPECTED_SYSTEM_SHIM="$fresh_bin/awtarchy" \
    bash "$repo/awtarchy-install.sh" --no-reboot
)"
assert_executable "$fresh_bin/awtarchy"
grep -Fq 'Fresh-install runtime reached after system shim creation.' <<<"$fresh_output" \
  || fail 'fresh install did not create the system shim before entering the runtime'

printf 'Awtarchy system command shim tests passed.\n'
