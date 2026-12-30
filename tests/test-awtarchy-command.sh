#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME_SOURCE="${ROOT}/local/share/awtarchy/awtarchy-runtime.sh"
INSTALLER_SOURCE="${ROOT}/awtarchy-install.sh"
LAUNCHER_SOURCE="${ROOT}/local/bin/awtarchy"
TMP="$(mktemp -d)"
TEST_USER=""
TEST_MAIN_COMMIT="2222222222222222222222222222222222222222"
TEST_RELEASE_COMMIT="3333333333333333333333333333333333333333"

cleanup() {
  if [[ -n ${TEST_USER:-} ]] && command -v sudo >/dev/null 2>&1; then
    sudo userdel "$TEST_USER" >/dev/null 2>&1 || true
  fi
  if command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
    sudo rm -rf -- "$TMP"
  else
    rm -rf -- "$TMP"
  fi
}
trap cleanup EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

assert_file() {
  [[ -f $1 ]] || fail "missing file: $1"
}

assert_executable() {
  [[ -x $1 ]] || fail "not executable: $1"
}

bash -n "$INSTALLER_SOURCE"
bash -n "$RUNTIME_SOURCE"
bash -n "$LAUNCHER_SOURCE"

python3 - "$LAUNCHER_SOURCE" "$RUNTIME_SOURCE" <<'PY'
from pathlib import Path
import re
import sys


def function_body(text: str, name: str) -> str:
    start = text.find(f"{name}() {{")
    if start < 0:
        raise SystemExit(f"missing shell function: {name}")
    search_from = start + len(f"{name}() {{")
    next_function = re.search(
        r"(?m)^[A-Za-z_][A-Za-z0-9_]*\(\) \{$",
        text[search_from:],
    )
    end = len(text) if next_function is None else search_from + next_function.start()
    return text[start:end]


def assert_wrap(text: str, name: str, count_expr: str) -> None:
    body = function_body(text, name)
    up_wrap = f"else\n          index=$(({count_expr} - 1))"
    down_wrap = "else\n          index=0"
    if up_wrap not in body or down_wrap not in body:
        raise SystemExit(f"{name} does not wrap Up/Down navigation")


launcher = Path(sys.argv[1]).read_text(encoding="utf-8")
runtime = Path(sys.argv[2]).read_text(encoding="utf-8")

assert_wrap(launcher, "single_select_menu", "${#items[@]}")
for function, count_expr in (
    ("single_select_menu", "${#items[@]}"),
    ("summary_toggle_menu", "${#labels_ref[@]}"),
    ("edit_package_group", "${#view_indices[@]}"),
    ("package_picker", "${#view_indices[@]}"),
    ("review_plan", "${#classes[@]}"),
):
    assert_wrap(runtime, function, count_expr)
PY

grep -Fq 'install_awtarchy_command_stage()' "$RUNTIME_SOURCE" \
  || fail "runtime is missing the command installation stage"
grep -Fq 'install_awtarchy_command_stage' "$RUNTIME_SOURCE" \
  || fail "runtime does not call the command installation stage"
grep -Fq 'AWTARCHY_REPO_DIR' "$RUNTIME_SOURCE" \
  || fail "runtime does not accept the installer source directory"
grep -Fq 'ensure_quickshell_update_prerequisites()' "$RUNTIME_SOURCE" \
  || fail "repository runtime is missing native Quickshell migration prerequisites"
grep -Fq 'start_quickshell_update_shell()' "$RUNTIME_SOURCE" \
  || fail "repository runtime is missing native Quickshell startup validation"
grep -Fq 'render_theme_target()' "$RUNTIME_SOURCE" \
  || fail "repository runtime is missing data-only Quickshell theme generation"
! grep -Fq 'awtarchy-runtime-quickshell.' "$INSTALLER_SOURCE" \
  || fail "installer still generates a separate temporary Quickshell runtime"
python3 - "$RUNTIME_SOURCE" <<'PY'
from pathlib import Path
import re
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")
legacy = {"waybar", "waybar-git", "fuzzel", "wlogout", "mako", "wofi"}
legacy_connectivity = {"network-manager-applet", "blueman"}
window = re.search(r'"Window Management:([^"]+)"', text)
utilities = re.search(r'"Utilities:([^"]+)"', text)
aur = re.search(r'declare -a PACKAGES_AUR=\(\n(?P<body>.*?)\n\)', text, re.S)
config_dirs = re.search(r'local -a config_dirs=\(([^)]*)\)', text)
if not (window and utilities and aur and config_dirs):
    raise SystemExit("native runtime install-selection anchors are missing")
for retired in legacy | legacy_connectivity:
    if (
        retired in window.group(1).split()
        or retired in utilities.group(1).split()
        or retired in aur.group("body").split()
        or retired in config_dirs.group(1).split()
    ):
        raise SystemExit(f"retired shell dependency is still selected: {retired}")
if "quickshell" not in window.group(1).split():
    raise SystemExit("quickshell is missing from the native runtime")
if "upower" not in utilities.group(1).split():
    raise SystemExit("upower is missing from the native runtime")
if "quickshell" not in config_dirs.group(1).split():
    raise SystemExit("quickshell config is missing from fresh-install targets")
PY
grep -Fq 'refresh_existing_command()' "$INSTALLER_SOURCE" \
  || fail "installer does not refresh an existing command"
grep -Fq 'UPDATER_BRANCH="main"' "$LAUNCHER_SOURCE" \
  || fail "maintenance command does not pin updater refreshes to main"
grep -Fq 'commits/${UPDATER_BRANCH}' "$LAUNCHER_SOURCE" \
  || fail "maintenance command does not resolve the main updater head"
grep -Fq 'private_source github-archive "$commit" "$archive"' "$LAUNCHER_SOURCE" \
  || fail "maintenance command does not pin updater downloads to an exact main commit"
grep -Fq 'refresh_menu_updater_if_available()' "$LAUNCHER_SOURCE" \
  || fail "bare maintenance menu has no main-head refresh check"
# The matching-revision fast path must also verify that the VAUR helper exists.
# Its healthy/no-download and missing-helper behavior is exercised by
# test-vaur-updater-repair.sh.
grep -Fq 'if [[ $installed == "$remote" ]] && vaur_helper_ready; then return 0; fi' "$LAUNCHER_SOURCE" \
  || fail "bare maintenance menu lacks the healthy same-revision download fast path"
grep -Fq 'AWTARCHY_SKIP_UPDATE_CHECK=1 exec "${TARGET_HOME}/.local/bin/awtarchy"' "$LAUNCHER_SOURCE" \
  || fail "bare maintenance menu performs a redundant second main-head check after refreshing"

python3 - "$LAUNCHER_SOURCE" <<'PY'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")
main_start = text.index('\nmain() {\n')
case_start = text.index('    "")\n', main_start)
case_end = text.index('      ;;', case_start)
case = text[case_start:case_end]
refresh = case.find('refresh_menu_updater_if_available')
menu = case.find('maintenance_menu')
if refresh < 0 or menu < 0 or refresh >= menu:
    raise SystemExit('bare awtarchy must refresh the maintenance launcher before drawing the menu')
PY

release_root="${TMP}/awtarchy-${TEST_RELEASE_COMMIT}"
mkdir -p "$release_root"
tar --exclude='.git' -C "$ROOT" -cf - . | tar -C "$release_root" -xf -
cp "$ROOT/tests/fixture-github-source.py" "$release_root/local/share/awtarchy/awtarchy-source.py"
tar -czf "${TMP}/release.tar.gz" -C "$TMP" "$(basename "$release_root")"
STABLE_INSTALLER="${release_root}/awtarchy-install.sh"

main_parent="${TMP}/main-archive"
main_root="${main_parent}/awtarchy-${TEST_MAIN_COMMIT}"
mkdir -p "$main_root"
tar --exclude='.git' -C "$ROOT" -cf - . | tar -C "$main_root" -xf -
cp "$ROOT/tests/fixture-github-source.py" "$main_root/local/share/awtarchy/awtarchy-source.py"
tar -czf "${TMP}/main.tar.gz" -C "$main_parent" "$(basename "$main_root")"

fakebin="${TMP}/fakebin"
mkdir -p "$fakebin"
cat >"${fakebin}/curl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
out=""
url=""
progress=0
speed_limit=""
speed_time=""
data_ref=""
while (( $# )); do
  case "$1" in
    -o|--output)
      out="$2"
      shift 2
      ;;
    -H|--connect-timeout|--max-time|--retry|--retry-delay)
      shift 2
      ;;
    --progress-bar)
      progress=1
      shift
      ;;
    --data-urlencode)
      data_ref="${2#ref=}"
      shift 2
      ;;
    --get|--silent|--show-error|-f|-L|-fL)
      shift
      ;;
    --speed-limit)
      speed_limit="$2"
      shift 2
      ;;
    --speed-time)
      speed_time="$2"
      shift 2
      ;;
    -*)
      shift
      ;;
    *)
      url="$1"
      shift
      ;;
  esac
done
printf '%s\n' "$url" >>"${AWTARCHY_TEST_CURL_LOG:?}"
if [[ $url == *'/releases/latest' ]]; then
  printf '%s\n' '{"tag_name":"v9.9.9"}'
  exit 0
fi
if [[ $url == 'https://api.github.com/repos/dillacorn/awtarchy/releases/tags/v9.9.9' ]]; then
  printf '%s\n' '{"tag_name":"v9.9.9","draft":false,"published_at":"2026-01-01T00:00:00Z"}'
  exit 0
fi
if [[ $url == 'https://api.github.com/repos/dillacorn/awtarchy/git/ref/tags/v9.9.9' ]]; then
  printf '{"object":{"type":"commit","sha":"%s"}}\n' \
    "${AWTARCHY_TEST_RELEASE_COMMIT:?}"
  exit 0
fi
if [[ $url == *'/contents/local/share/awtarchy/quickshell-managed-history.sha256' ]]; then
  [[ $data_ref == "${AWTARCHY_TEST_RELEASE_COMMIT:?}" ]] || exit 7
  exit 0
fi
if [[ $url == 'https://api.github.com/repos/dillacorn/awtarchy/commits/main' ]]; then
  printf '{"sha":"%s"}\n' "${AWTARCHY_TEST_MAIN_COMMIT:?}"
  exit 0
fi
[[ -n $out ]] || exit 2
(( progress == 1 )) || exit 3
[[ $speed_limit == 1024 ]] || exit 4
[[ $speed_time == 30 ]] || exit 5
if [[ $url == "https://github.com/dillacorn/awtarchy/archive/${AWTARCHY_TEST_MAIN_COMMIT:?}.tar.gz" ]]; then
  cp -- "${AWTARCHY_TEST_MAIN_ARCHIVE:?}" "$out"
  exit 0
fi
if [[ $url == "https://github.com/dillacorn/awtarchy/archive/${AWTARCHY_TEST_RELEASE_COMMIT:?}.tar.gz" ]]; then
  cp -- "${AWTARCHY_TEST_RELEASE_ARCHIVE:?}" "$out"
  exit 0
fi
exit 6
EOF
chmod 0755 "${fakebin}/curl"

cat >"${fakebin}/git" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} == ls-remote ]]; then
  shift
  while (( $# > 0 )); do
    case "$1" in
      --exit-code|--heads)
        shift
        ;;
      -*)
        shift
        ;;
      *)
        break
        ;;
    esac
  done

  remote="${1:-}"
  ref="${2:-}"
  [[ $remote == 'https://github.com/dillacorn/awtarchy.git' ]] || exit 2

  case "$ref" in
    refs/heads/main)
      printf '%s\trefs/heads/main\n' "${AWTARCHY_TEST_MAIN_COMMIT:?}"
      exit 0
      ;;
  esac

  exit 2
fi

/usr/bin/git "$@"
EOF
chmod 0755 "${fakebin}/git"

curl_log="${TMP}/curl.log"
: >"$curl_log"
common_test_env=(
  "PATH=${fakebin}:$PATH"
  "AWTARCHY_TEST_CURL_LOG=$curl_log"
  "AWTARCHY_TEST_MAIN_COMMIT=$TEST_MAIN_COMMIT"
  "AWTARCHY_TEST_RELEASE_COMMIT=$TEST_RELEASE_COMMIT"
  "AWTARCHY_TEST_MAIN_ARCHIVE=${TMP}/main.tar.gz"
  "AWTARCHY_TEST_RELEASE_ARCHIVE=${TMP}/release.tar.gz"
)

# Only these installer maintenance-mode tests model a completed desktop.
# Other updater cases retain their original fake command/runtime state.
installer_pacman_bin="${TMP}/installer-pacman-bin"
mkdir -p "$installer_pacman_bin"
cat >"$installer_pacman_bin/pacman" <<'EOF_INSTALLER_PACMAN'
#!/usr/bin/env bash
[[ "${1:-}" == -Qq ]] || exit 1
shift
for pkg in "$@"; do
  case "$pkg" in foot|quickshell|hyprland) ;; *) exit 1 ;; esac
done
EOF_INSTALLER_PACMAN
chmod 0755 "$installer_pacman_bin/pacman"

home="${TMP}/home"
mkdir -p "$home/.local/bin" "$home/.local/share/awtarchy" "$home/.local/state/awtarchy"
cp "$LAUNCHER_SOURCE" "$home/.local/bin/awtarchy"
cp "$RUNTIME_SOURCE" "$home/.local/share/awtarchy/awtarchy-runtime.sh"
cp "$ROOT/tests/fixture-github-source.py" "$home/.local/share/awtarchy/awtarchy-source.py"
chmod 0755 "$home/.local/bin/awtarchy" "$home/.local/share/awtarchy/awtarchy-runtime.sh"
printf 'tag=v0.0.0\nupdated_at=2000-01-01T00:00:00Z\n' >"$home/.local/state/awtarchy/command-version"
printf 'tag=v0.0.1\nupdated_at=2000-01-01T00:00:00Z\n' >"$home/.local/state/awtarchy/config-version"
mkdir -p "$home/.config/foot" "$home/.config/quickshell/awtarchy" "$home/.config/hypr"
: >"$home/.config/foot/foot.ini"
: >"$home/.config/quickshell/awtarchy/shell.qml"
: >"$home/.config/hypr/hyprland.lua"

version_output="$(
  env "${common_test_env[@]}" HOME="$home" USER="$(id -un)" \
    "$home/.local/bin/awtarchy" version
)"
grep -Fq 'Updater branch:     main' <<<"$version_output" \
  || fail "version did not report main as the updater source"
grep -Fq 'Updater commit:     unknown' <<<"$version_output" \
  || fail "legacy command state was not identified as an untracked updater"
grep -Fq "Remote main head:   ${TEST_MAIN_COMMIT}" <<<"$version_output" \
  || fail "version did not report the remote main updater head"
grep -Fq 'Config release:     v0.0.1' <<<"$version_output" \
  || fail "version did not report the installed config release"
grep -Fq 'Latest release:     v9.9.9' <<<"$version_output" \
  || fail "version did not report the latest config release"

env "${common_test_env[@]}" HOME="$home" USER="$(id -un)" \
  "$home/.local/bin/awtarchy" self-update

assert_executable "$home/.local/bin/awtarchy"
assert_executable "$home/.local/share/awtarchy/awtarchy-runtime.sh"
grep -Fxq 'tag=main' "$home/.local/state/awtarchy/command-version" \
  || fail "self-update did not record main as the updater source"
grep -Fxq "revision=${TEST_MAIN_COMMIT}" "$home/.local/state/awtarchy/command-version" \
  || fail "self-update did not record the exact main updater commit"
grep -Fxq 'tag=v0.0.1' "$home/.local/state/awtarchy/config-version" \
  || fail "self-update incorrectly changed config release state"
cmp -s "$home/.local/bin/awtarchy" "$main_root/local/bin/awtarchy" \
  || fail "self-update did not install the main updater launcher"
cmp -s \
  "$home/.local/share/awtarchy/awtarchy-runtime.sh" \
  "$main_root/local/share/awtarchy/awtarchy-runtime.sh" \
  || fail "self-update did not install the main updater runtime"
grep -Fxq "https://github.com/dillacorn/awtarchy/archive/${TEST_MAIN_COMMIT}.tar.gz" "$curl_log" \
  || fail "self-update did not download the exact main commit archive"

set +e
env "${common_test_env[@]}" HOME="$home" USER="$(id -un)" \
  "$home/.local/bin/awtarchy" self-update --tag v9.9.9 \
  >"${TMP}/self-update-tag.out" 2>&1
self_update_tag_rc=$?
set -e
(( self_update_tag_rc != 0 )) \
  || fail "self-update accepted a release tag even though updater source must remain main"
grep -Fq 'updater source is always main' "${TMP}/self-update-tag.out" \
  || fail "self-update did not explain that updater source is fixed to main"

HOME="$home" USER="$(id -un)" AWTARCHY_SKIP_UPDATE_CHECK=1 \
  "$home/.local/bin/awtarchy" help >/dev/null

printf '%s\n' '#!/usr/bin/env bash' 'exit 99' >"$home/.local/bin/awtarchy"
printf '%s\n' '#!/usr/bin/env bash' 'exit 98' >"$home/.local/share/awtarchy/awtarchy-runtime.sh"
chmod 0755 \
  "$home/.local/bin/awtarchy" \
  "$home/.local/share/awtarchy/awtarchy-runtime.sh"
printf 'tag=v0.0.0\nupdated_at=2000-01-01T00:00:00Z\n' \
  >"$home/.local/state/awtarchy/command-version"

existing_output="$(
  env "${common_test_env[@]}" "PATH=$installer_pacman_bin:$fakebin:$PATH" HOME="$home" USER="$(id -un)" \
    AWTARCHY_SYSTEM_BIN_DIR="${TMP}/existing-system-bin" \
    bash "$STABLE_INSTALLER"
)"
grep -Fq 'Awtarchy is already installed' <<<"$existing_output" \
  || fail "installer did not detect the existing command"
grep -Fq 'refreshed from the current main updater' <<<"$existing_output" \
  || fail "stable installer did not report the production updater source"
! grep -Fq 'quickshell-conversion-testing' <<<"$existing_output" \
  || fail "stable installer printed testing-branch instructions"
cmp -s "$home/.local/bin/awtarchy" "$main_root/local/bin/awtarchy" \
  || fail "installer did not leave the latest main updater launcher installed"
cmp -s \
  "$home/.local/share/awtarchy/awtarchy-runtime.sh" \
  "$main_root/local/share/awtarchy/awtarchy-runtime.sh" \
  || fail "installer did not leave the latest main updater runtime installed"
grep -Fxq 'tag=main' "$home/.local/state/awtarchy/command-version" \
  || fail "installer did not record main as the updater source"
grep -Fxq "revision=${TEST_MAIN_COMMIT}" "$home/.local/state/awtarchy/command-version" \
  || fail "installer did not record the latest main updater commit"
grep -Fxq 'tag=v0.0.1' "$home/.local/state/awtarchy/config-version" \
  || fail "command refresh changed the installed config release"

legacy_home="${TMP}/legacy-home"
mkdir -p "$legacy_home/.cache/awtarchy" "$legacy_home/.config/hypr"
: >"$legacy_home/.config/hypr/hyprland.lua"
printf 'tag=v0.8.0\nupdated_at=2000-01-01T00:00:00Z\n' \
  >"$legacy_home/.cache/awtarchy/version"
legacy_output="$(
  env "${common_test_env[@]}" "PATH=$installer_pacman_bin:$fakebin:$PATH" HOME="$legacy_home" USER="$(id -un)" \
    AWTARCHY_SYSTEM_BIN_DIR="${TMP}/legacy-system-bin" \
    AWTARCHY_INSTALL_TAG=v9.9.9 bash "$STABLE_INSTALLER"
)"
assert_executable "$legacy_home/.local/bin/awtarchy"
assert_executable "$legacy_home/.local/share/awtarchy/awtarchy-runtime.sh"
grep -Fxq 'tag=main' "$legacy_home/.local/state/awtarchy/command-version" \
  || fail "legacy migration did not finish on the main updater source"
grep -Fxq "revision=${TEST_MAIN_COMMIT}" "$legacy_home/.local/state/awtarchy/command-version" \
  || fail "legacy migration did not install the current main updater"
grep -Fxq 'tag=v0.8.0' "$legacy_home/.local/state/awtarchy/config-version" \
  || fail "legacy migration did not preserve the prior config release"
grep -Fq 'No packages or managed configs were changed' <<<"$legacy_output" \
  || fail "legacy migration did not explain its safe scope"
[[ -f "$legacy_home/.config/hypr/hyprland.lua" && ! -e "$legacy_home/.config/foot/foot.ini" ]] \
  || fail "legacy migration modified existing desktop config or installed new managed files"

legacy_dry_home="${TMP}/legacy-dry-home"
mkdir -p "$legacy_dry_home/.cache/awtarchy" "$legacy_dry_home/.config/hypr"
: >"$legacy_dry_home/.config/hypr/hyprland.lua"
printf 'tag=v0.8.0\n' >"$legacy_dry_home/.cache/awtarchy/version"
legacy_dry_output="$(
  PATH="$installer_pacman_bin:$fakebin:$PATH" HOME="$legacy_dry_home" USER="$(id -un)" \
    bash "$STABLE_INSTALLER" --dry-run
)"
[[ ! -e "$legacy_dry_home/.local/bin/awtarchy" ]] \
  || fail "legacy dry-run installed the maintenance command"
grep -Fq 'No files were changed because --dry-run was used' <<<"$legacy_dry_output" \
  || fail "legacy dry-run did not explain the migration"

# A checkout on any non-main branch must refresh the normal integrated command
# without replacing it from main or installing a second testing executable.
branch_source="${TMP}/unreleased-source"
mkdir -p "$branch_source"
tar --exclude='.git' -C "$ROOT" -cf - . | tar -C "$branch_source" -xf -
git -C "$branch_source" init -q -b feature/testing
git -C "$branch_source" add .
git -C "$branch_source" \
  -c user.name='Awtarchy Test' \
  -c user.email='awtarchy-test@example.invalid' \
  commit -qm 'Create unreleased installer fixture'
branch_revision="$(git -C "$branch_source" rev-parse HEAD)"
branch_home="${TMP}/branch-home"
mkdir -p \
  "$branch_home/.local/bin" \
  "$branch_home/.local/share/awtarchy" \
  "$branch_home/.local/state/awtarchy"
printf '%s\n' '#!/usr/bin/env bash' 'exit 91' >"$branch_home/.local/bin/awtarchy"
printf '%s\n' '#!/usr/bin/env bash' 'exit 92' \
  >"$branch_home/.local/share/awtarchy/awtarchy-runtime.sh"
chmod 0755 \
  "$branch_home/.local/bin/awtarchy" \
  "$branch_home/.local/share/awtarchy/awtarchy-runtime.sh"
printf 'tag=v2.0.0-1\nupdated_at=2000-01-01T00:00:00Z\n' \
  >"$branch_home/.local/state/awtarchy/config-version"
mkdir -p "$branch_home/.config/foot" "$branch_home/.config/quickshell/awtarchy" "$branch_home/.config/hypr"
: >"$branch_home/.config/foot/foot.ini"
: >"$branch_home/.config/quickshell/awtarchy/shell.qml"
: >"$branch_home/.config/hypr/hyprland.lua"
branch_curl_log="${TMP}/branch-curl.log"
: >"$branch_curl_log"
branch_output="$(
  env \
    "${common_test_env[@]}" \
    "PATH=$installer_pacman_bin:$fakebin:$PATH" \
    "HOME=$branch_home" \
    "USER=$(id -un)" \
    "LOGNAME=$(id -un)" \
    "AWTARCHY_TEST_CURL_LOG=$branch_curl_log" \
    "AWTARCHY_SYSTEM_BIN_DIR=${TMP}/branch-system-bin" \
    bash "$branch_source/awtarchy-install.sh"
)"
cmp -s "$branch_home/.local/bin/awtarchy" \
  "$branch_source/local/bin/awtarchy" \
  || fail "unreleased installer did not install the integrated command"
cmp -s "$branch_home/.local/share/awtarchy/awtarchy-runtime.sh" \
  "$branch_source/local/share/awtarchy/awtarchy-runtime.sh" \
  || fail "unreleased installer did not install the matching runtime"
grep -Fxq 'tag=unreleased' \
  "$branch_home/.local/state/awtarchy/command-version" \
  || fail "unreleased installer did not distinguish command state from a release"
grep -Fxq "revision=${branch_revision}" \
  "$branch_home/.local/state/awtarchy/command-version" \
  || fail "unreleased installer did not record its exact source revision"
grep -Fxq 'tag=v2.0.0-1' \
  "$branch_home/.local/state/awtarchy/config-version" \
  || fail "unreleased command refresh changed stable config state"
grep -Fq "feature/testing@${branch_revision}" <<<"$branch_output" \
  || fail "unreleased installer did not identify its branch and exact revision"
grep -Fq 'awtarchy git review --branch feature/testing --commit' <<<"$branch_output" \
  || fail "unreleased installer did not explain integrated Git testing"
[[ ! -s $branch_curl_log ]] \
  || fail "unreleased installer unexpectedly refreshed from main"
[[ ! -e $branch_home/.local/bin/awtarchy-quickshell ]] \
  || fail "unreleased installer created the retired testing command"

set +e
maintenance_output="$(HOME="$home" USER="$(id -un)" bash "$INSTALLER_SOURCE" update 2>&1)"
maintenance_rc=$?
set -e
(( maintenance_rc == 2 )) || fail "installer accepted a maintenance command"
grep -Fq 'Run it through: awtarchy update' <<<"$maintenance_output" \
  || fail "installer maintenance redirect was unclear"

if command -v sudo >/dev/null 2>&1 && sudo -n true >/dev/null 2>&1; then
  TEST_USER="awtarchy-ci-${RANDOM}-$$"
  user_home="${TMP}/${TEST_USER}"
  runtime_dir="${TMP}/runtime-${TEST_USER}"
  sudo useradd -M -d "$user_home" -s /bin/bash "$TEST_USER"
  mkdir -p \
    "$user_home/.local/bin" \
    "$user_home/.local/share/awtarchy" \
    "$user_home/.local/state/awtarchy" \
    "$runtime_dir"
  cp "$LAUNCHER_SOURCE" "$user_home/.local/bin/awtarchy"
  cp "$RUNTIME_SOURCE" "$user_home/.local/share/awtarchy/awtarchy-runtime.sh"
  cp "$ROOT/tests/fixture-github-source.py" "$user_home/.local/share/awtarchy/awtarchy-source.py"
  chmod 0755 "$user_home/.local/bin/awtarchy" "$user_home/.local/share/awtarchy/awtarchy-runtime.sh"
  printf 'tag=main\nrevision=%s\nupdated_at=2000-01-01T00:00:00Z\n' "$TEST_MAIN_COMMIT" \
    >"$user_home/.local/state/awtarchy/command-version"
  sudo chown -R "$TEST_USER:$TEST_USER" "$user_home" "$runtime_dir"
  chmod 0755 "$TMP" "$fakebin"
  chmod 0644 "${TMP}/release.tar.gz" "${TMP}/main.tar.gz"

  launcher_hash_before="$(sha256sum "$user_home/.local/bin/awtarchy" | awk '{print $1}')"
  runtime_hash_before="$(sha256sum "$user_home/.local/share/awtarchy/awtarchy-runtime.sh" | awk '{print $1}')"

  sudo -u "$TEST_USER" env \
    "${common_test_env[@]}" \
    HOME="$user_home" \
    USER="$TEST_USER" \
    LOGNAME="$TEST_USER" \
    XDG_RUNTIME_DIR="$runtime_dir" \
    AWTARCHY_SKIP_UPDATE_CHECK=1 \
    "$user_home/.local/bin/awtarchy" update --tag v9.9.9

  assert_file "$user_home/.local/state/awtarchy/config-version"
  grep -Fxq 'tag=v9.9.9' "$user_home/.local/state/awtarchy/config-version" \
    || fail "config update wrote the wrong config release state"
  grep -Fxq 'tag=main' "$user_home/.local/state/awtarchy/command-version" \
    || fail "config update changed updater source state"
  grep -Fxq "revision=${TEST_MAIN_COMMIT}" "$user_home/.local/state/awtarchy/command-version" \
    || fail "config update changed updater commit state"

  launcher_hash_after="$(sha256sum "$user_home/.local/bin/awtarchy" | awk '{print $1}')"
  runtime_hash_after="$(sha256sum "$user_home/.local/share/awtarchy/awtarchy-runtime.sh" | awk '{print $1}')"
  [[ $launcher_hash_before == "$launcher_hash_after" ]] \
    || fail "config update replaced the command launcher while update checks were disabled"
  [[ $runtime_hash_before == "$runtime_hash_after" ]] \
    || fail "config update replaced the command runtime while update checks were disabled"
fi

printf 'Awtarchy command tests passed.\n'
