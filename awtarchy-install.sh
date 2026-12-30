#!/usr/bin/env bash
# github.com/dillacorn/awtarchy
# awtarchy-install.sh
# Install-only entrypoint for applying the Awtarchy overlay.

set -Eeuo pipefail
IFS=$'\n\t'
umask 022

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_SOURCE="${SCRIPT_DIR}/local/share/awtarchy/awtarchy-runtime.sh"
LAUNCHER_SOURCE="${SCRIPT_DIR}/local/bin/awtarchy"
USB_HELPER_SOURCE="${SCRIPT_DIR}/config/hypr/scripts/usb_refresh_fixer.sh"
WIREGUARD_HELPER_SOURCE="${SCRIPT_DIR}/local/libexec/awtarchy/wireguard-helper"
SCXCTL_HELPER_SOURCE="${SCRIPT_DIR}/local/libexec/awtarchy/scxctl-helper"
SYSTEM_BIN_DIR="${AWTARCHY_SYSTEM_BIN_DIR:-/usr/local/bin}"
SYSTEM_LIBEXEC_DIR="/usr/local/libexec/awtarchy"
SUDOERS_DIR="/etc/sudoers.d"
TARGET_USER=""
TARGET_HOME=""
REINSTALL=0
DRY_RUN_REQUESTED=0
ARGS=()

usage() {
  cat <<'EOF_USAGE'
Usage:
  sudo ./awtarchy-install.sh
  sudo ./awtarchy-install.sh --no-reboot
  ./awtarchy-install.sh --dry-run
  sudo ./awtarchy-install.sh --reinstall
  ./awtarchy-install.sh --help

This script only installs Awtarchy. After installation, use the `awtarchy`
command for updates, config resets, review mode, version checks, and backup cleanup.

On an existing Awtarchy install, running this script WITHOUT --reinstall only
repairs/refreshes the awtarchy command and runtime. It does not reinstall
packages or replace managed configs.

Options:
  --reinstall    FULL AWTARCHY REINSTALL: rerun package installation and managed
                 config installation. This is NOT command/runtime repair.
EOF_USAGE
}

validate_runtime_source() {
  bash -n "$RUNTIME_SOURCE" || {
    printf 'ERROR: Awtarchy runtime failed Bash syntax validation.\n' >&2
    exit 1
  }
}

resolve_target() {
  if [[ ${EUID} -eq 0 && -n ${SUDO_USER:-} && ${SUDO_USER} != root ]]; then
    TARGET_USER="$SUDO_USER"
    TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6 || true)"
  else
    TARGET_USER="${USER:-$(id -un)}"
    TARGET_HOME="${HOME:-}"
  fi

  [[ -n $TARGET_USER ]] || {
    printf 'ERROR: Could not determine the target user.\n' >&2
    exit 1
  }
  [[ -n $TARGET_HOME && -d $TARGET_HOME ]] || {
    printf 'ERROR: Could not determine the home directory for %s.\n' "$TARGET_USER" >&2
    exit 1
  }
}

run_as_target() {
  if [[ ${EUID} -eq 0 && $TARGET_USER != root ]]; then
    runuser -u "$TARGET_USER" -- "$@"
  else
    "$@"
  fi
}

configure_test_system_root() {
  local test_root="${AWTARCHY_TEST_SYSTEM_ROOT:-}"
  [[ -n $test_root ]] || return 0
  [[ ${EUID} -eq 0 && $test_root == /tmp/* && $test_root != /tmp ]] || {
    printf 'ERROR: AWTARCHY_TEST_SYSTEM_ROOT is restricted to a root-run /tmp test directory.\n' >&2
    exit 1
  }
  SYSTEM_LIBEXEC_DIR="${test_root}/usr/local/libexec/awtarchy"
  SUDOERS_DIR="${test_root}/etc/sudoers.d"
}

source_git() {
  local -a command=(git -C "$SCRIPT_DIR" "$@")

  if [[ ${EUID} -eq 0 && -n ${TARGET_USER:-} && $TARGET_USER != root ]]; then
    if command -v runuser >/dev/null 2>&1; then
      runuser -u "$TARGET_USER" -- "${command[@]}"
    elif command -v sudo >/dev/null 2>&1; then
      sudo -u "$TARGET_USER" -H -- "${command[@]}"
    else
      return 1
    fi
  else
    "${command[@]}"
  fi
}

ensure_vpn_directory() {
  local vpn_dir="${TARGET_HOME}/vpn"
  run_as_target install -d -m 0700 "$vpn_dir"
}

state_value() {
  local key="$1" file="$2"
  [[ -r $file ]] || return 1
  sed -n "s/^${key}=//p" "$file" | head -n1
}

installed_command_exists() {
  [[ -x "${TARGET_HOME}/.local/bin/awtarchy" \
    && -f "${TARGET_HOME}/.local/share/awtarchy/awtarchy-runtime.sh" ]]
}

installed_desktop_ready() {
  # A maintenance command is not proof that the desktop was installed.
  # Older completed installations have these managed files even before a
  # dedicated completion marker existed. Do not silently reinstall a
  # partially configured desktop and overwrite the user's dotfiles.
  local config_dir="${TARGET_HOME}/.config"
  [[ -f "${TARGET_HOME}/.local/state/awtarchy/config-version" \
    && -f "${config_dir}/foot/foot.ini" \
    && -f "${config_dir}/quickshell/awtarchy/shell.qml" ]] || return 1
  # An interrupted install may have copied configuration but never
  # installed the required desktop packages. Reject that as maintenance-only.
  command -v pacman >/dev/null 2>&1 || return 1
  pacman -Qq foot quickshell >/dev/null 2>&1 || return 1
  if [[ -f "${config_dir}/hypr/hyprland.lua" ]] \
    && pacman -Qq hyprland >/dev/null 2>&1; then
    return 0
  fi
  if [[ -f "${config_dir}/sway/awtarchy/config/config" \
        || -f "${config_dir}/sway/awtarchy-trial/config" ]] \
    && pacman -Qq sway >/dev/null 2>&1; then
    return 0
  fi
  return 1
}

legacy_install_evidence_present() {
  # Evidence must belong to this user and include a desktop config.
  # A system-wide package record must never establish that a first install
  # completed, or that another account has Awtarchy installed.
  [[ -f "${TARGET_HOME}/.config/hypr/hyprland.lua" \
    || -f "${TARGET_HOME}/.config/sway/awtarchy/config/config" \
    || -f "${TARGET_HOME}/.config/sway/awtarchy-trial/config" ]] || return 1

  [[ -f "${TARGET_HOME}/.cache/awtarchy/version" ]] && return 0
  [[ -d "${TARGET_HOME}/.local/state/awtarchy/baseline" ]] && return 0
  [[ -f "${TARGET_HOME}/.local/state/awtarchy/hardware-state" ]] && return 0

  if [[ -f "${TARGET_HOME}/.bashrc" \
    && -f "${TARGET_HOME}/.config/hypr/hyprland.lua" \
    && -f "${TARGET_HOME}/.config/waybar/config" ]] \
    && grep -Fq 'github.com/dillacorn/awtarchy' "${TARGET_HOME}/.bashrc";
  then
    return 0
  fi
  return 1
}

legacy_install_exists() {
  legacy_install_evidence_present || return 1
  # Legacy releases may predate Foot and Quickshell. Require the actual
  # compositor package instead; do not misclassify a partially copied
  # configuration as a complete legacy desktop.
  command -v pacman >/dev/null 2>&1 || return 1
  if [[ -f "${TARGET_HOME}/.config/hypr/hyprland.lua" ]] \
    && pacman -Qq hyprland >/dev/null 2>&1; then
    return 0
  fi
  if [[ -f "${TARGET_HOME}/.config/sway/awtarchy/config/config" \
        || -f "${TARGET_HOME}/.config/sway/awtarchy-trial/config" ]] \
    && pacman -Qq sway >/dev/null 2>&1; then
    return 0
  fi
  return 1
}

source_branch() {
  local branch=""
  if command -v git >/dev/null 2>&1 \
    && source_git rev-parse --is-inside-work-tree >/dev/null 2>&1;
  then
    branch="$(source_git branch --show-current 2>/dev/null || true)"
    [[ -n $branch ]] && printf '%s\n' "$branch"
  fi
}

is_unreleased_git_source() {
  local branch=""
  branch="$(source_branch)"
  [[ -n $branch && $branch != main ]]
}

source_release_tag() {
  local source_name="${SCRIPT_DIR##*/}" tag=""

  if is_unreleased_git_source; then
    printf '%s\n' unreleased
    return 0
  fi

  if [[ -n ${AWTARCHY_INSTALL_TAG:-} ]]; then
    printf '%s\n' "$AWTARCHY_INSTALL_TAG"
    return 0
  fi

  if [[ $source_name == awtarchy-* ]]; then
    tag="${source_name#awtarchy-}"
    [[ -n $tag ]] && {
      printf '%s\n' "$tag"
      return 0
    }
  fi

  if command -v git >/dev/null 2>&1 \
    && source_git rev-parse --is-inside-work-tree >/dev/null 2>&1;
  then
    tag="$(source_git tag --points-at HEAD 2>/dev/null \
      | grep -E '^v[0-9]+([.][0-9]+)*([._+-].*)?$' \
      | head -n1 || true)"
    [[ -n $tag ]] && {
      printf '%s\n' "$tag"
      return 0
    }
  fi

  printf '%s\n' unreleased
}

source_revision() {
  if command -v git >/dev/null 2>&1 \
    && source_git rev-parse --is-inside-work-tree >/dev/null 2>&1;
  then
    source_git rev-parse HEAD 2>/dev/null || true
    return 0
  fi

  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$RUNTIME_SOURCE" | awk '{print $1}'
  fi
}

legacy_config_tag() {
  local tag="" file=""
  for file in \
    "${TARGET_HOME}/.local/state/awtarchy/config-version" \
    "${TARGET_HOME}/.local/state/awtarchy/baseline/metadata" \
    "${TARGET_HOME}/.cache/awtarchy/version"
  do
    tag="$(state_value tag "$file" 2>/dev/null || true)"
    [[ -n $tag ]] && {
      printf '%s\n' "$tag"
      return 0
    }
  done
  printf '%s\n' unknown
}

write_version_file() {
  local destination="$1" tag="$2" revision="${3:-}" timestamp_key="$4" branch="${5:-}"
  local destination_dir temporary
  destination_dir="$(dirname -- "$destination")"
  run_as_target install -d -m 0755 -- "$destination_dir"
  temporary="$(run_as_target mktemp --tmpdir="$destination_dir" '.version.tmp.XXXXXX')"
  {
    printf 'tag=%s\n' "$tag"
    [[ -n $revision ]] && printf 'revision=%s\n' "$revision"
    [[ -n $branch && $branch != main ]] && printf 'branch=%s\n' "$branch"
    printf '%s=%s\n' "$timestamp_key" "$(date -Iseconds)"
  } | run_as_target tee "$temporary" >/dev/null
  run_as_target chmod 0644 "$temporary"
  run_as_target mv -Tf -- "$temporary" "$destination"
}

install_system_launcher() {
  local destination="${SYSTEM_BIN_DIR}/awtarchy"
  local marker='# Awtarchy user-local command shim'
  local temporary=""

  if [[ ${EUID} -ne 0 && -z ${AWTARCHY_SYSTEM_BIN_DIR:-} ]]; then
    printf 'WARNING: Could not install the system command shim without sudo.\n' >&2
    printf 'Ensure %s is included in PATH.\n' "${TARGET_HOME}/.local/bin" >&2
    return 0
  fi

  if [[ -e $destination || -L $destination ]]; then
    if [[ ! -f $destination || -L $destination ]] || ! grep -Fq "$marker" "$destination" 2>/dev/null; then
      printf 'WARNING: Refusing to replace an existing non-Awtarchy command: %s\n' \
        "$destination" >&2
      printf 'Ensure %s is included in PATH.\n' "${TARGET_HOME}/.local/bin" >&2
      return 0
    fi
  fi

  if [[ $EUID -eq 0 && -z ${AWTARCHY_SYSTEM_BIN_DIR:-} ]]; then
    ensure_trusted_installer_directory "$SYSTEM_BIN_DIR" 0755 || {
      printf 'ERROR: System command directory is not trusted.\n' >&2
      return 1
    }
  else
    install -d -m 0755 "$SYSTEM_BIN_DIR"
  fi
  temporary="$(mktemp "${SYSTEM_BIN_DIR}/.awtarchy.tmp.XXXXXX")"
  cat >"$temporary" <<'EOF_SHIM'
#!/usr/bin/bash -p
# Awtarchy user-local command shim

set -Eeuo pipefail

if [[ ${EUID} -eq 0 ]]; then
  target_user="${SUDO_USER:-}"
  passwd_entry=""
  account=""
  uid=""
  target_home=""

  [[ $target_user =~ ^[A-Za-z_][A-Za-z0-9_.-]*[$]?$ && $target_user != root &&
     ${SUDO_UID:-} =~ ^[0-9]+$ ]] || {
    printf 'ERROR: Refusing to run a user-local Awtarchy command as root.\n' >&2
    exit 1
  }
  passwd_entry="$(/usr/bin/getent passwd "$target_user" || true)"
  IFS=: read -r account _ uid _ _ target_home _ <<<"$passwd_entry"
  [[ $account == "$target_user" \
    && $account =~ ^[A-Za-z_][A-Za-z0-9_.-]*\$?$ \
    && $uid =~ ^[0-9]+$ \
    && $uid -ne 0 \
    && $uid == "${SUDO_UID:-}" \
    && $target_home == /* \
    && $target_home != / \
    && -d $target_home ]] || {
    printf 'ERROR: Could not validate the invoking user before running Awtarchy.\n' >&2
    exit 1
  }

  target="${target_home}/.local/bin/awtarchy"
  if [[ -x $target && $target != "${BASH_SOURCE[0]}" ]]; then
    exec /usr/bin/runuser -u "$account" -- /usr/bin/env \
      -u SUDO_COMMAND -u SUDO_USER -u SUDO_UID -u SUDO_GID \
      -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME -u XDG_CACHE_HOME \
      HOME="$target_home" USER="$account" LOGNAME="$account" \
      PATH=/usr/local/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin \
      "$target" "$@"
  fi

  printf 'ERROR: Awtarchy is not installed for %s: %s\n' "$account" "$target" >&2
  exit 127
fi

target="${HOME}/.local/bin/awtarchy"

if [[ -x $target && $target != "${BASH_SOURCE[0]}" ]]; then
  exec "$target" "$@"
fi

printf 'ERROR: Awtarchy is not installed for %s: %s\n' \
  "${USER:-current user}" "$target" >&2
exit 127
EOF_SHIM
  chmod 0755 "$temporary"
  if [[ ${EUID} -eq 0 ]]; then
    chown root:root "$temporary"
  fi
  mv -Tf -- "$temporary" "$destination"
}

# Walk existing parents before provisioning any privileged path. An existing
# directory's ownership/mode is a trust decision, not something to silently
# repair with install -d. Only the explicitly isolated /tmp CI root is exempt
# from checking ancestors outside that test tree.
ensure_trusted_installer_directory() {
  local directory="$1" create_mode="$2" parent metadata mode

  [[ $directory == /* ]] || return 1
  if [[ $directory != / && $directory != "${AWTARCHY_TEST_SYSTEM_ROOT:-}" ]]; then
    parent="${directory%/*}"
    ensure_trusted_installer_directory "${parent:-/}" 0755 || return 1
  fi
  [[ ! -L $directory ]] || return 1
  if [[ ! -e $directory ]]; then
    /usr/bin/install -d -m "$create_mode" -o root -g root -- "$directory" || return 1
  fi
  [[ -d $directory && ! -L $directory ]] || return 1
  metadata="$(/usr/bin/stat -c '%u:%g:%a' -- "$directory")" || return 1
  mode="${metadata##*:}"
  [[ $metadata =~ ^0:0:[0-7]{3,4}$ ]] && (( (8#$mode & 8#022) == 0 ))
}

# The installer and updater both verify bytes after copying to root-owned
# storage. Do not syntax-check mutable source and then trust a separate copy.
install_trusted_helper() {
  local source="$1" destination="$2" interpreter="$3"
  local temporary expected actual metadata
  [[ -f $source && ! -L $source ]] || return 1
  expected="$(/usr/bin/sha256sum -- "$source")" || return 1
  temporary="$(/usr/bin/mktemp "${destination%/*}/.${destination##*/}.XXXXXX")" || return 1
  if ! /usr/bin/install -m 0600 -o root -g root -- "$source" "$temporary" ||
     ! actual="$(/usr/bin/sha256sum -- "$temporary")" ||
     [[ ${actual%% *} != "${expected%% *}" ]] ||
     [[ $(/usr/bin/stat -c '%u:%g:%a' -- "$temporary") != 0:0:600 ]] ||
     [[ $(/usr/bin/head -n1 -- "$temporary") != "$interpreter" ]]; then
    /usr/bin/rm -f -- "$temporary"
    return 1
  fi
  if [[ $interpreter == '#!/usr/bin/bash -p' ]]; then
    /usr/bin/bash -p -n "$temporary" || { /usr/bin/rm -f -- "$temporary"; return 1; }
  else
    /usr/bin/python3 -I -B -c 'import pathlib,sys; compile(pathlib.Path(sys.argv[1]).read_bytes(), sys.argv[1], "exec")' "$temporary" ||
      { /usr/bin/rm -f -- "$temporary"; return 1; }
  fi
  if ! /usr/bin/chmod 0755 -- "$temporary" ||
     ! /usr/bin/mv -Tf -- "$temporary" "$destination"; then
    /usr/bin/rm -f -- "$temporary"
    return 1
  fi
  actual="$(/usr/bin/sha256sum -- "$destination")" || return 1
  metadata="$(/usr/bin/stat -c '%u:%g:%a' -- "$destination")" || return 1
  [[ ! -L $destination && $metadata == 0:0:755 && ${actual%% *} == "${expected%% *}" ]]
}

install_usb_refresh_helper() {
  local destination="${SYSTEM_LIBEXEC_DIR}/usb-refresh-fixer"
  local wireguard_destination="${SYSTEM_LIBEXEC_DIR}/wireguard-helper"
  local scxctl_destination="${SYSTEM_LIBEXEC_DIR}/scxctl-helper"
  local sudoers_file="${SUDOERS_DIR}/awtarchy-usb-refresh-${TARGET_USER}"
  local legacy_sudoers_file="${SUDOERS_DIR}/usb_refresh_fixer-${TARGET_USER}"
  local temporary="" rule="" metadata="" expected_hash="" installed_hash=""
  local helper_command="/usr/local/libexec/awtarchy/usb-refresh-fixer"

  [[ $TARGET_USER != root ]] || return 0
  [[ ${EUID} -eq 0 ]] || {
    printf 'WARNING: USB refresh helper requires a root-run installer.\n' >&2
    return 0
  }
  [[ $TARGET_USER =~ ^[a-z_][a-z0-9_-]*[$]?$ ]] || {
    printf 'ERROR: Refusing unsafe target username for USB refresh policy: %s\n' "$TARGET_USER" >&2
    exit 1
  }
  [[ -f $USB_HELPER_SOURCE && ! -L $USB_HELPER_SOURCE ]] || {
    printf 'ERROR: Missing or unsafe USB refresh helper source: %s\n' "$USB_HELPER_SOURCE" >&2
    exit 1
  }
  [[ $(head -n1 -- "$USB_HELPER_SOURCE") == '#!/usr/bin/bash -p' ]] || {
    printf 'ERROR: USB refresh helper must use isolated /usr/bin/bash startup.\n' >&2
    exit 1
  }
  bash -n "$USB_HELPER_SOURCE" || {
    printf 'ERROR: USB refresh helper failed Bash syntax validation.\n' >&2
    exit 1
  }
  [[ -f $WIREGUARD_HELPER_SOURCE && ! -L $WIREGUARD_HELPER_SOURCE ]] || {
    printf 'ERROR: Missing or unsafe WireGuard helper source: %s\n' "$WIREGUARD_HELPER_SOURCE" >&2
    exit 1
  }
  /usr/bin/python3 -I -B - "$WIREGUARD_HELPER_SOURCE" <<'PY' || {
from pathlib import Path
import sys
compile(Path(sys.argv[1]).read_text(encoding="utf-8"), sys.argv[1], "exec")
PY
    printf 'ERROR: WireGuard helper failed Python syntax validation.\n' >&2
    exit 1
  }
  [[ -f $SCXCTL_HELPER_SOURCE && ! -L $SCXCTL_HELPER_SOURCE ]] || {
    printf 'ERROR: Missing or unsafe scxctl helper source: %s\n' "$SCXCTL_HELPER_SOURCE" >&2
    exit 1
  }
  [[ $(head -n1 -- "$SCXCTL_HELPER_SOURCE") == '#!/usr/bin/bash -p' ]] || {
    printf 'ERROR: scxctl helper must use isolated /usr/bin/bash startup.\n' >&2
    exit 1
  }
  bash -n "$SCXCTL_HELPER_SOURCE" || {
    printf 'ERROR: scxctl helper failed Bash syntax validation.\n' >&2
    exit 1
  }

  if ! ensure_trusted_installer_directory "$SUDOERS_DIR" 0750 ||
     ! ensure_trusted_installer_directory "$SYSTEM_LIBEXEC_DIR" 0755; then
    printf 'ERROR: USB refresh system directories must be trusted root-owned directories.\n' >&2
    exit 1
  fi
  if [[ -L $sudoers_file ]] ||
     { [[ -e $sudoers_file ]] &&
       { [[ ! -f $sudoers_file ]] || [[ $(/usr/bin/stat -c '%u:%g:%a' -- "$sudoers_file") != 0:0:440 ]]; }; }; then
    printf 'ERROR: Refusing an unsafe existing USB refresh sudoers policy.\n' >&2
    exit 1
  fi
  if ! install_trusted_helper "$USB_HELPER_SOURCE" "$destination" '#!/usr/bin/bash -p' ||
     ! install_trusted_helper "$WIREGUARD_HELPER_SOURCE" "$wireguard_destination" '#!/usr/bin/python3 -I' ||
     ! install_trusted_helper "$SCXCTL_HELPER_SOURCE" "$scxctl_destination" '#!/usr/bin/bash -p'; then
    printf 'ERROR: Privileged helper activation could not be verified.\n' >&2
    return 1
  fi

  rule="${TARGET_USER} ALL=(root) NOPASSWD: ${helper_command} refresh *, ${helper_command} refresh-audio *, ${helper_command} refresh-audio-default *, ${helper_command} audio-default *, ${helper_command} refresh-all"
  expected_hash="$(printf '%s\n' "$rule" | /usr/bin/sha256sum)"
  temporary="$(/usr/bin/mktemp "${SUDOERS_DIR}/.awtarchy-usb-refresh.XXXXXX")"
  if ! printf '%s\n' "$rule" >"$temporary" ||
     ! /usr/bin/chmod 0440 -- "$temporary" ||
     ! /usr/bin/chown root:root -- "$temporary"; then
    /usr/bin/rm -f -- "$temporary"
    printf 'ERROR: Could not stage the USB refresh sudoers policy.\n' >&2
    exit 1
  fi
  metadata="$(/usr/bin/stat -c '%u:%g:%a' -- "$temporary")" || metadata=""
  installed_hash="$(/usr/bin/sha256sum -- "$temporary")" || installed_hash=""
  if [[ $metadata != 0:0:440 || ${expected_hash%% *} != "${installed_hash%% *}" ]] ||
     ! visudo -cf "$temporary" >/dev/null; then
    /usr/bin/rm -f -- "$temporary"
    printf 'ERROR: Generated USB refresh sudoers policy is invalid or unverified.\n' >&2
    exit 1
  fi
  if ! /usr/bin/mv -Tf -- "$temporary" "$sudoers_file"; then
    /usr/bin/rm -f -- "$temporary"
    printf 'ERROR: Could not install the USB refresh sudoers policy.\n' >&2
    exit 1
  fi
  metadata="$(/usr/bin/stat -c '%u:%g:%a' -- "$sudoers_file")" || metadata=""
  installed_hash="$(/usr/bin/sha256sum -- "$sudoers_file")" || installed_hash=""
  if [[ $metadata != 0:0:440 || ${expected_hash%% *} != "${installed_hash%% *}" ]]; then
    printf 'ERROR: Installed USB refresh sudoers policy could not be verified.\n' >&2
    exit 1
  fi
  /usr/bin/rm -f -- "$legacy_sudoers_file"
}

repair_target_ownership() {
  [[ ${EUID} -eq 0 ]] || return 0

  local path
  for path in \
    "${TARGET_HOME}/.local/bin" \
    "${TARGET_HOME}/.local/bin/awtarchy" \
    "${TARGET_HOME}/.local/share/awtarchy" \
    "${TARGET_HOME}/.local/share/awtarchy/awtarchy-runtime.sh" \
    "${TARGET_HOME}/.local/state/awtarchy" \
    "${TARGET_HOME}/.local/state/awtarchy/command-version" \
    "${TARGET_HOME}/.local/state/awtarchy/config-version"
  do
    [[ -e $path || -L $path ]] || continue
    chown -h "${TARGET_USER}:${TARGET_USER}" "$path"
  done
}

# Register the exact unreleased checkout only when explicitly selected.
# Installing this command does not install packages or replace managed configs.
install_trial_compositor_command() {
  [[ "$(source_branch)" == SwayWM_Migration_Trial_Investigation ]] || return 0
  local helper="$SCRIPT_DIR/local/share/awtarchy/awtarchy-compositor-manager.sh"
  local dest="$TARGET_HOME/.local/share/awtarchy/awtarchy-compositor-manager.sh"
  local source_marker="$TARGET_HOME/.local/state/awtarchy/compositor-trial-source"
  [[ -f "$helper" && ! -L "$helper" ]] || {
    printf 'ERROR: Sway trial management backend missing.\n' >&2
    return 1
  }
  bash -n "$helper" || return 1
  run_as_target install -d -m 0755 "$TARGET_HOME/.local/share/awtarchy" "$TARGET_HOME/.local/state/awtarchy"
  run_as_target install -m 0755 "$helper" "$dest"
  printf '%s\n' "$SCRIPT_DIR" | run_as_target tee "$source_marker" >/dev/null
  run_as_target chmod 0644 "$source_marker"
  printf 'Registered Sway trial compositor menu from %s\n' "$SCRIPT_DIR"
}

refresh_existing_command() {
  local bin_dir="${TARGET_HOME}/.local/bin"
  local data_dir="${TARGET_HOME}/.local/share/awtarchy"
  local state_dir="${TARGET_HOME}/.local/state/awtarchy"
  local command_version="${state_dir}/command-version"
  local command_tag revision

  bash -n "$RUNTIME_SOURCE" || {
    printf 'ERROR: Awtarchy runtime failed Bash syntax validation.\n' >&2
    exit 1
  }
  bash -n "$LAUNCHER_SOURCE" || {
    printf 'ERROR: Awtarchy command failed Bash syntax validation.\n' >&2
    exit 1
  }

  run_as_target install -d -m 0755 "$bin_dir" "$data_dir" "$state_dir"
  local source_helper="$SCRIPT_DIR/local/share/awtarchy/awtarchy-source.py"
  if [[ -f "$source_helper" && ! -L "$source_helper" ]]; then
    run_as_target install -m 0644 "$source_helper" "${data_dir}/awtarchy-source.py"
  elif [[ -e "$TARGET_HOME/.local/state/awtarchy/private-update-source.json" || -L "$TARGET_HOME/.local/state/awtarchy/private-update-source.json" ]]; then
    printf 'ERROR: Installer predates configured private source support.\n' >&2
    return 1
  fi
  local vaur_helper="$SCRIPT_DIR/local/share/awtarchy/awtarchy-vaur.py"
  if [[ -f "$vaur_helper" && ! -L "$vaur_helper" ]]; then
    run_as_target install -m 0644 "$vaur_helper" "${data_dir}/awtarchy-vaur.py"
  fi
  run_as_target install -m 0755 "$LAUNCHER_SOURCE" "${bin_dir}/awtarchy"
  run_as_target install -m 0755 "$RUNTIME_SOURCE" "${data_dir}/awtarchy-runtime.sh"

  # Stable compositor tooling is installed even for Hyprland-only users.
  # The old branch-specific manager, if present, remains untouched.
  local stable_compositor="$SCRIPT_DIR/local/share/awtarchy/awtarchy-compositor-stable.sh"
  local core_compositor="$SCRIPT_DIR/local/share/awtarchy/awtarchy-compositor-manager.sh"
  for helper in "$stable_compositor" "$core_compositor"; do
    if [[ ! -f "$helper" || -L "$helper" ]] || ! bash -n "$helper"; then
      printf 'ERROR: Invalid stable compositor source: %s\n' "$helper" >&2
      return 1
    fi
  done
  run_as_target install -m 0755 "$stable_compositor" "${data_dir}/awtarchy-compositor-stable.sh"
  run_as_target install -m 0755 "$core_compositor" "${data_dir}/awtarchy-compositor-core.sh"

  install_trial_compositor_command

  command_tag="$(source_release_tag)"
  revision="$(source_revision)"
  write_version_file "$command_version" "$command_tag" "$revision" installed_at "$(source_branch || true)"
  repair_target_ownership

  if is_unreleased_git_source; then
    printf 'Installed the unreleased Awtarchy branch runtime from %s without replacing it from main.\n' \
      "$(source_branch)"
  else
    printf '%s\n' "Verifying the Awtarchy command against the current main updater..."
    if ! run_as_target env -u XDG_DATA_HOME -u XDG_STATE_HOME \
      HOME="$TARGET_HOME" USER="$TARGET_USER" LOGNAME="$TARGET_USER" \
      "${bin_dir}/awtarchy" self-update
    then
      printf '%s\n' "ERROR: Could not verify the Awtarchy command against the current main updater." >&2
      exit 1
    fi
    repair_target_ownership
  fi
  if [[ $TARGET_USER != root ]] && grep -Fq 'ai_launchers_sync() {' "${bin_dir}/awtarchy"; then
    if ! run_as_target env -u XDG_DATA_HOME -u XDG_STATE_HOME HOME="$TARGET_HOME" USER="$TARGET_USER" LOGNAME="$TARGET_USER" "${bin_dir}/awtarchy" ai launchers sync; then
      printf 'WARN: AI launcher registration incomplete. Run awtarchy ai launchers sync as the desktop user.\n' >&2
    fi
  fi
}

show_existing_install_message() {
  if is_unreleased_git_source; then
    local testing_branch testing_commit
    testing_branch="$(source_branch)"
    testing_commit="$(source_revision)"
    [[ "$testing_commit" =~ ^[0-9a-fA-F]{40}$ ]] || testing_commit=unknown

    cat <<EOF_MESSAGE
Awtarchy is already installed for ${TARGET_USER}.

The installed launcher/runtime were refreshed from this unreleased source:

  ${testing_branch}@${testing_commit}

No packages or managed configs were changed.

  awtarchy                 Open the maintenance menu
  awtarchy git             Select and test an unreleased remote branch
  awtarchy git review --branch ${testing_branch} --commit ${testing_commit}
  awtarchy version         Show updater, release, and Git-testing state

Ordinary menu entry retains this development command. Explicit stable
refresh/update/reset/review operations still use main and published releases.

Command/runtime repair uses this script WITHOUT --reinstall:

  sudo ./awtarchy-install.sh

WARNING: --reinstall means a FULL AWTARCHY REINSTALL. It reruns package and
managed-config installation. It is not needed to repair or refresh the command.
EOF_MESSAGE
    return 0
  fi

  cat <<EOF_MESSAGE
Awtarchy is already installed for ${TARGET_USER}.

The installed launcher/runtime were refreshed from the current main updater.
No packages or managed configs were changed.

  awtarchy                 Open the maintenance menu
  awtarchy review          Review the latest release without applying it
  awtarchy update          Update from the latest release
  awtarchy version         Show updater and config release status

Command/runtime repair uses this script WITHOUT --reinstall:

  sudo ./awtarchy-install.sh

WARNING: --reinstall means a FULL AWTARCHY REINSTALL. It reruns package and
managed-config installation. It is not needed to repair or refresh the command.
EOF_MESSAGE
}

show_legacy_dry_run_message() {
  cat <<EOF_MESSAGE
An existing legacy Awtarchy installation was detected for ${TARGET_USER}.

No files were changed because --dry-run was used. Run this once to install the
new maintenance command without changing packages or managed configs:

  sudo ./awtarchy-install.sh

Future updates will then use:

  awtarchy

Do not add --reinstall for command migration. --reinstall performs the full
Awtarchy package and managed-config installation.
EOF_MESSAGE
}

migrate_legacy_install() {
  local bin_dir="${TARGET_HOME}/.local/bin"
  local data_dir="${TARGET_HOME}/.local/share/awtarchy"
  local state_dir="${TARGET_HOME}/.local/state/awtarchy"
  local command_version="${state_dir}/command-version"
  local config_version="${state_dir}/config-version"
  local command_tag config_tag revision

  bash -n "$RUNTIME_SOURCE" || {
    printf 'ERROR: Awtarchy runtime failed Bash syntax validation.\n' >&2
    exit 1
  }
  bash -n "$LAUNCHER_SOURCE" || {
    printf 'ERROR: Awtarchy command failed Bash syntax validation.\n' >&2
    exit 1
  }

  run_as_target install -d -m 0755 "$bin_dir" "$data_dir" "$state_dir"
  local source_helper="$SCRIPT_DIR/local/share/awtarchy/awtarchy-source.py"
  if [[ -f "$source_helper" && ! -L "$source_helper" ]]; then
    run_as_target install -m 0644 "$source_helper" "${data_dir}/awtarchy-source.py"
  elif [[ -e "$TARGET_HOME/.local/state/awtarchy/private-update-source.json" || -L "$TARGET_HOME/.local/state/awtarchy/private-update-source.json" ]]; then
    printf 'ERROR: Installer predates configured private source support.\n' >&2
    return 1
  fi
  local vaur_helper="$SCRIPT_DIR/local/share/awtarchy/awtarchy-vaur.py"
  if [[ -f "$vaur_helper" && ! -L "$vaur_helper" ]]; then
    run_as_target install -m 0644 "$vaur_helper" "${data_dir}/awtarchy-vaur.py"
  fi
  run_as_target install -m 0755 "$LAUNCHER_SOURCE" "${bin_dir}/awtarchy"
  run_as_target install -m 0755 "$RUNTIME_SOURCE" "${data_dir}/awtarchy-runtime.sh"

  command_tag="$(source_release_tag)"
  revision="$(source_revision)"
  write_version_file "$command_version" "$command_tag" "$revision" installed_at "$(source_branch || true)"

  if [[ ! -f $config_version ]]; then
    config_tag="$(legacy_config_tag)"
    write_version_file "$config_version" "$config_tag" "" migrated_at
  fi

  repair_target_ownership
  refresh_existing_command

  cat <<EOF_MESSAGE
Existing legacy Awtarchy installation detected for ${TARGET_USER}.

Installed the new maintenance command:

  ${bin_dir}/awtarchy

No packages or managed configs were changed.

Do NOT use --reinstall to repair the command. --reinstall performs a FULL
Awtarchy package and managed-config installation.
EOF_MESSAGE
}

confirm_full_reinstall() {
  (( REINSTALL == 1 && DRY_RUN_REQUESTED == 0 )) || return 0

  cat >&2 <<'EOF_WARNING'

WARNING: FULL AWTARCHY REINSTALL REQUESTED

--reinstall does NOT reinstall only the awtarchy command.
It reruns the complete Awtarchy installer, including package handling and
managed configuration installation.

For command/runtime repair on an existing install, cancel this and run:
  sudo ./awtarchy-install.sh
EOF_WARNING

  if [[ ${AWTARCHY_CONFIRM_FULL_REINSTALL:-0} == 1 ]]; then
    return 0
  fi

  [[ -r /dev/tty && -w /dev/tty ]] || {
    printf 'ERROR: Full reinstall requires interactive confirmation or AWTARCHY_CONFIRM_FULL_REINSTALL=1.\n' >&2
    exit 2
  }

  printf '\nType FULL REINSTALL to continue: ' >/dev/tty
  local answer=""
  IFS= read -r answer </dev/tty || true
  if [[ "$answer" != "FULL REINSTALL" ]]; then
    printf 'Full Awtarchy reinstall canceled.\n' >&2
    exit 2
  fi
}

[[ -f $RUNTIME_SOURCE ]] || {
  printf 'ERROR: Missing installer runtime: %s\n' "$RUNTIME_SOURCE" >&2
  exit 1
}
[[ -f $LAUNCHER_SOURCE ]] || {
  printf 'ERROR: Missing maintenance command: %s\n' "$LAUNCHER_SOURCE" >&2
  exit 1
}

while (( $# )); do
  case "$1" in
    -h|--help|help)
      usage
      exit 0
      ;;
    install)
      shift
      ;;
    --reinstall)
      REINSTALL=1
      shift
      ;;
    --dry-run|--test)
      DRY_RUN_REQUESTED=1
      ARGS+=("$1")
      shift
      ;;
    update|reset|review|git|clean-backups|version|check-update|self-update|update-reset-backup|update-backup-cleaner)
      printf 'ERROR: %s is a maintenance command. Run it through: awtarchy %s\n' "$1" "$1" >&2
      exit 2
      ;;
    *)
      ARGS+=("$1")
      shift
      ;;
  esac
done

validate_runtime_source
resolve_target
configure_test_system_root
confirm_full_reinstall

# Reject partial installs BEFORE creating VPN directories, system launchers,
# privileged helper binaries, or a sudoers policy. Never silently overwrite
# user configuration to recover a partial first installation.
if (( REINSTALL == 0 )); then
  if installed_command_exists && ! installed_desktop_ready; then
    printf 'ERROR: Awtarchy command exists, but the desktop installation is incomplete.\n' >&2
    printf 'No files were changed. To complete a full install, run:\n' >&2
    printf '  sudo ./awtarchy-install.sh --reinstall\n' >&2
    exit 1
  fi
  if ! installed_command_exists && legacy_install_evidence_present && ! legacy_install_exists; then
    printf 'ERROR: Legacy Awtarchy state exists, but the compositor package is missing.\n' >&2
    printf 'No files were changed. Review personal configs before choosing a full reinstall:\n' >&2
    printf '  sudo ./awtarchy-install.sh --reinstall\n' >&2
    exit 1
  fi
fi

if (( DRY_RUN_REQUESTED == 0 )); then
  ensure_vpn_directory
  install_system_launcher
  install_usb_refresh_helper
fi

if (( REINSTALL == 0 )); then
  if installed_command_exists; then
    if (( DRY_RUN_REQUESTED == 1 )); then
      printf 'Awtarchy is already installed for %s. No files were changed because --dry-run was used.\n' \
        "$TARGET_USER"
    else
      refresh_existing_command
      show_existing_install_message
    fi
    exit 0
  fi

  if legacy_install_exists; then
    if (( DRY_RUN_REQUESTED == 1 )); then
      show_legacy_dry_run_message
    else
      migrate_legacy_install
    fi
    exit 0
  fi
fi

install_env=("AWTARCHY_REPO_DIR=$SCRIPT_DIR")
if is_unreleased_git_source; then
  install_env+=("AWTARCHY_SKIP_SELF_UPDATE=1")
fi

set +e
env "${install_env[@]}" bash "$RUNTIME_SOURCE" install "${ARGS[@]}"
status=$?
set -e
exit "$status"
