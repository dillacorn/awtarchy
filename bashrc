# shellcheck shell=bash
# github.com/dillacorn/awtarchy
# ~/.bashrc - User-specific Bash configuration

# Only run if shell is interactive
[[ $- != *i* ]] && return

# --- Aliases ---
# Colorize common commands for better visibility
alias ls='ls --color=auto'
alias grep='grep --color=auto'

# Flatpak alias to always use --user flag on non-Btrfs systems
alias flatpak='flatpak --user'

# Shortcut to launch Hyprland under Wayland session
alias hypr='XDG_SESSION_TYPE=wayland exec start-hyprland'

# --- Environment Variables ---
# Default editor for command-line editing. Read Awtarchy preferences if available.
_awtarchy_default_apps="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/default_applications.py"
if [[ -r "$_awtarchy_default_apps" ]] && command -v python3 >/dev/null 2>&1; then
  _awtarchy_editor="$(python3 "$_awtarchy_default_apps" get editor 2>/dev/null)"
  export EDITOR="${_awtarchy_editor:-micro}"
else
  export EDITOR=/usr/bin/micro
fi
export VISUAL="${VISUAL:-$EDITOR}"
unset _awtarchy_default_apps _awtarchy_editor

# GTK theme for graphical apps
export GTK_THEME=Materia-dark

# --- Prompt ---
# PS1 defines the command prompt appearance
# \w = full current working directory path
# \$ = shows '#' for root, '$' for normal user
# Icon can be customized, examples: 󰞷 (penguin), , λ, etc.
PS1='󰞷 \w\$ '

# --- Functions ---

# Foot's terminfo may be missing on SSH targets such as embedded devices.
# Keep Foot's local TERM and substitute a portable value for SSH only.
ssh() {
  case ${TERM:-} in
    foot|foot-direct)
      TERM=xterm-256color command ssh "$@"
      ;;
    *)
      command ssh "$@"
      ;;
  esac
}

# Run a command in the background, redirecting output to a log file
background() {
  if [ $# -lt 1 ]; then
    echo "Usage: background <command> [args...]"
    return 1
  fi

  # Sanitize command name for log filename (replace '/' with '_')
  local cmd_name="${1//\//_}"

  # Run command detached from terminal, log output in ~/.cache/
  nohup "$@" > ~/.cache/"$cmd_name".log 2>&1 < /dev/null &

  echo "$1 started in background. Logs: ~/.cache/$cmd_name.log"
}

dryrun() {
    # Check if file exists and is readable
    if [[ ! -f "$1" || ! -r "$1" ]]; then
        echo -e "\033[1;31m✘ Error: '$1' is not a readable script file\033[0m" >&2
        return 1
    fi

    local script_name
    script_name=$(basename "$1")
    echo -e "\n\033[1;33m🏗️  DRY RUN: \033[1;37m${script_name}\033[0m"

    # Syntax & lint check using ShellCheck
    echo -e "\n\033[1;34m🔎 ShellCheck Analysis:\033[0m"
    if command -v shellcheck >/dev/null 2>&1; then
        if shellcheck "$1"; then
            echo -e "\033[1;32m✓ ShellCheck passed (no issues)\033[0m"
        else
            echo -e "\n\033[1;31m✘ ShellCheck found issues\033[0m" >&2
            return 1
        fi
    else
        echo -e "\033[1;31m✘ ShellCheck is not installed. Install it first:\033[0m"
        echo "  pacman -S shellcheck   # Arch"
        echo "  apt install shellcheck # Debian/Ubuntu"
        return 1
    fi

    # Command analysis with improved detection
    echo -e "\n\033[1;34m📊 Operations Analysis:\033[0m"

    declare -A categories=(
        ["🔧 System Modifications"]='sudo|install|ch(mod|own)|ufw|mount'
        ["📦 Package Management"]='yay|pacman|makepkg|flatpak|dnf|apt'
        ["🗂️  File Operations"]='rm\>|mv\>|cp\>|mkdir|ln\>'
        ["🔄 Git Operations"]='git\s+(clone|push|pull|reset|checkout)'
        ["🌐 Network Operations"]='curl\>|wget\>|ssh\>|scp\>'
    )

    local found_operations=false
    for category in "${!categories[@]}"; do
        local matches
        matches=$(grep -E --color=always -n "${categories[$category]}" "$1")
        if [[ -n "$matches" ]]; then
            found_operations=true
            echo -e "\n\033[1;35m${category}:\033[0m"
            echo "$matches" | while read -r line; do
                echo -e "  \033[1;36mLine ${line%%:*}\033[0m: ${line#*:}"
            done
        fi
    done

    if ! $found_operations; then
        echo -e "\033[1;37mNo potentially impactful operations found\033[0m"
    fi

    echo -e "\n\033[1;33m💡 Dry run complete. To execute:\033[0m\n\033[1;32m./${script_name}\033[0m"
}

# Retire public AurGuard commands from shells that source this file after an update.
unset -f \
  aurguard aurguardtest aurverify aurinstall aurup aurunsafe aurcheck \
  aurremove auruninstall yay paru 2>/dev/null

# --- AUR helper policy ---
# Translate supported transactions instead of scanning one checkout and letting
# yay/paru build another. No unrecognized install options reach a raw helper.
_awtarchy_aur_helper_is_allowed() {
  (( $# > 0 )) || return 1

  local first="$1"
  shift
  local arg
  case "$first" in
    -Ss|-Si|-Sl|-Sg|-Sp|--query|--remove|-P|--show-stats|--help|-h|--version|-V)
      ;;
    *)
      [[ "$first" =~ ^-[QR][a-z]*$ ]] || return 1
      ;;
  esac

  # Query/removal operands and ordinary non-operation options only. In
  # particular, never allow a second operation to escape into the helper.
  for arg in "$@"; do
    case "$arg" in
      --|--quiet|--info|--list|--search|--explicit|--foreign|--native|--unrequired|--upgrades|\
      --recursive|--nosave|--cascade|--nodeps|--print|--noconfirm|--confirm|\
      --color|--color=always|--color=never|--color=auto|-q)
        ;;
      -*) return 1 ;;
    esac
  done
  return 0
}

_awtarchy_aur_helper_guidance() {
  printf 'Awtarchy cannot safely translate this %s command. No raw AUR install was attempted.\n' "$1" >&2
  printf 'Use %s -S <package>, %s -Syu, %s -Sua, or aur-scan install <package>.\n' "$1" "$1" "$1" >&2
  printf 'Run aur-scan -h for upstream options.\n' >&2
  return 2
}

_awtarchy_aur_name_valid() {
  [[ ${#1} -le 256 && "$1" =~ ^[A-Za-z0-9@_+][A-Za-z0-9@._+-]*$ ]]
}

_awtarchy_aur_scanner_ready() {
  if ! type -P aur-scan >/dev/null 2>&1; then
    printf 'aur-scan is unavailable. AUR installation was not attempted. Repair aur-scanner first.\n' >&2
    return 127
  fi
}

_awtarchy_vaur_gate() {
  local marker="$HOME/.local/state/awtarchy/vaur-advisory.enabled"
  local declined="$HOME/.local/state/awtarchy/vaur-advisory.disabled"
  local helper="${XDG_DATA_HOME:-$HOME/.local/share}/awtarchy/awtarchy-vaur.py"
  # If setup/update ran unattended, offer the one-time choice on the next
  # genuinely interactive AUR transaction. Explicit opt-out has no overhead.
  if [[ ! -e "$marker" && ! -L "$marker" ]]; then
    if [[ -t 0 && ${1:-} != --noninteractive &&
          ! -e "$declined" && ! -L "$declined" &&
          -f "$helper" && ! -L "$helper" ]]; then
      /usr/bin/python3 "$helper" offer-existing || {
        local offer_rc=$?
        (( offer_rc != 130 )) || return 130
        printf 'VAUR preference could not be recorded. Local aur-scanner remains required.\n' >&2
      }
    fi
    [[ -e "$marker" || -L "$marker" ]] || return 0
  fi
  if [[ ! -f "$helper" || -L "$helper" ]]; then
    printf 'VAUR advisory helper unavailable. Repair the Awtarchy updater before retrying.\n' >&2
    return 1
  fi
  /usr/bin/python3 "$helper" gate "$@"
}

_awtarchy_aur_named_install() {
  local helper="$1"
  shift
  local arg catalog repo name version target probe end_options=0
  local -a official=() aur=() flags=() official_flags=() operands=()
  local -A repo_for=() available=()
  for arg in "$@"; do
    if (( ! end_options )); then
      case "$arg" in
        --) end_options=1; continue ;;
        --noconfirm) flags+=(--noconfirm); continue ;;
        --needed|--asdeps|--asexplicit) official_flags+=("$arg"); continue ;;
        -*) _awtarchy_aur_helper_guidance "$helper"; return 2 ;;
      esac
    fi
    # Validate the entire request before any package operation.
    name="${arg##*/}"
    repo="${arg%/*}"
    if ! _awtarchy_aur_name_valid "$name" ||
       { [[ "$arg" == */* ]] && { ! [[ "$repo" =~ ^[A-Za-z0-9][A-Za-z0-9._+-]*$ ]]; }; }; then
      _awtarchy_aur_helper_guidance "$helper"
      return 2
    fi
    operands+=("$arg")
  done
  (( ${#operands[@]} )) || { _awtarchy_aur_helper_guidance "$helper"; return 2; }

  # Exact package names in configured sync databases take precedence, as in
  # pacman. Do not use a helper's potentially configurable AUR/Repo search.
  # No database refresh: -S must not perform a partial system upgrade.
  if ! catalog="$(LC_ALL=C command pacman -Sl)" || [[ -z "$catalog" ]]; then
    printf 'Unable to read the official package databases. Run a full system update and retry.\n' >&2
    return 1
  fi
  while IFS=' ' read -r repo name version _; do
    if ! [[ "$repo" =~ ^[A-Za-z0-9][A-Za-z0-9._+-]*$ && -n "$version" ]] ||
       ! _awtarchy_aur_name_valid "$name"; then
      printf 'Unexpected official package database entry; installation not attempted.\n' >&2
      return 1
    fi
    available["$repo/$name"]=1
    if [[ -z ${repo_for[$name]:-} ]]; then repo_for["$name"]="$repo"; fi
  done <<< "$catalog"

  for target in "${operands[@]}"; do
    name="${target##*/}"
    if [[ "$target" == aur/* ]]; then
      aur+=("$name")
    elif [[ "$target" == */* ]]; then
      if [[ -z ${available[$target]:-} ]]; then
        printf 'Unknown repository package: %s. No installation attempted.\n' "$target" >&2
        return 1
      fi
      official+=("$target")
    elif [[ -n ${repo_for[$name]:-} ]]; then
      official+=("${repo_for[$name]}/$name")
    else
      # A group or virtual provider can be resolvable even without an exact
      # sync-database name. A print-only transaction disambiguates it without
      # installing anything. Only the exact "target not found" result permits
      # falling through to AUR; other errors may mean a broken local database.
      if probe="$(LC_ALL=C command pacman -Sp --noconfirm --print-format '%n' "$name" 2>&1)"; then
        official+=("$name")
      elif [[ "$probe" == "error: target not found: $name" ]]; then
        aur+=("$name")
      else
        printf 'Cannot resolve repository package: %s. No installation attempted.\n' "$name" >&2
        return 1
      fi
    fi
  done

  if (( ${#aur[@]} )); then
    if (( ${#official_flags[@]} )); then
      printf 'The requested install option is not supported by aur-scan; no installation attempted.\n' >&2
      _awtarchy_aur_helper_guidance "$helper"
      return 2
    fi
    _awtarchy_aur_scanner_ready || return $?
    # The scanner refuses repo roots, even if aur/ was specified. Reject
    # explicit AUR names which collide with a sync-database package up front.
    for name in "${aur[@]}"; do
      if [[ -n ${repo_for[$name]:-} ]]; then
        printf 'Cannot select an AUR package that conflicts with an official package: %s.\n' "$name" >&2
        return 2
      fi
    done
  fi
  if (( ${#official[@]} )); then
    if (( ${#aur[@]} )); then
      printf 'Installing official packages first; AUR packages will then use local aur-scanner protection.\n'
    fi
    command sudo pacman -S "${flags[@]}" "${official_flags[@]}" "${official[@]}" || return $?
  fi
  if (( ${#aur[@]} )); then
    # No scan-then-refetch handoff; the upstream installer owns the dependency
    # graph, exact checkout, pre-build gate and package build.
    local -a advisory_flags=()
    if (( ${#flags[@]} )); then advisory_flags+=(--noninteractive); fi
    _awtarchy_vaur_gate "${advisory_flags[@]}" "${aur[@]}" || return $?
    command aur-scan install "${flags[@]}" "${aur[@]}" || {
      local status=$?
      if (( ${#official[@]} )); then
        printf 'Official package installation succeeded; AUR installation did not complete.\n' >&2
      fi
      return "$status"
    }
  fi
  return 0
}

_awtarchy_aur_upgrade() {
  local helper="$1" operation="$2"
  shift 2
  local arg output error_file status name
  local -a flags=() updates=()
  local -A seen=()
  for arg in "$@"; do
    case "$arg" in
      --noconfirm) flags+=(--noconfirm) ;;
      *) _awtarchy_aur_helper_guidance "$helper"; return 2 ;;
    esac
  done
  _awtarchy_aur_scanner_ready || return $?

  # Refresh only as part of a full official upgrade. AUR-only requests do
  # not refresh the official package databases.
  if [[ "$operation" != -Sua && "$operation" != -Sau ]]; then
    command sudo pacman "$operation" "${flags[@]}" || return $?
  fi
  error_file="$(mktemp)" || return 1
  if output="$(command "$helper" -Quaq 2>"$error_file")"; then status=0; else status=$?; fi
  # Yay/Paru's documented empty-update convention is 1 with no output or
  # diagnostic. Anything else is not evidence of an empty update set.
  if [[ -s "$error_file" ]] || { (( status != 0 )) && { (( status != 1 )) || [[ -n "$output" ]]; }; }; then
    rm -f -- "$error_file"
    printf 'Unable to determine pending AUR updates. No AUR build attempted.\n' >&2
    return 1
  fi
  rm -f -- "$error_file"
  if [[ -n "$output" ]]; then
    while IFS= read -r name; do
      if ! _awtarchy_aur_name_valid "$name"; then
        printf 'Unexpected AUR update list; no AUR build attempted.\n' >&2
        return 1
      fi
      if [[ -z ${seen[$name]:-} ]]; then
        seen["$name"]=1
        updates+=("$name")
      fi
    done <<< "$output"
  fi
  if (( ${#updates[@]} )); then
    printf 'Checking %s pending AUR update(s) with local aur-scanner protection.\n' "${#updates[@]}"
    local -a advisory_flags=()
    if (( ${#flags[@]} )); then advisory_flags+=(--noninteractive); fi
    _awtarchy_vaur_gate "${advisory_flags[@]}" "${updates[@]}" || return $?
    command aur-scan install "${flags[@]}" "${updates[@]}" || {
      local scan_status=$?
      printf 'AUR updates did not complete; no unscanned helper fallback was attempted.\n' >&2
      return "$scan_status"
    }
  else
    printf 'No pending AUR updates reported by %s.\n' "$helper"
  fi
}

_awtarchy_run_aur_helper() {
  local helper="$1"
  shift

  if ! type -P "$helper" >/dev/null 2>&1; then
    printf '%s is not installed or not in PATH.\n' "$helper" >&2
    return 127
  fi
  if _awtarchy_aur_helper_is_allowed "$@"; then
    command "$helper" "$@"
    return $?
  fi

  if (( $# == 0 )); then
    _awtarchy_aur_upgrade "$helper" -Syu
    return $?
  fi
  case "$1" in
    -S|--sync) shift; _awtarchy_aur_named_install "$helper" "$@" ;;
    -Su|-Syu|-Suy|-Syyu|-Sua|-Sau)
      local operation="$1"
      shift
      _awtarchy_aur_upgrade "$helper" "$operation" "$@"
      ;;
    *) _awtarchy_aur_helper_guidance "$helper" ;;
  esac
}

yay() {
  _awtarchy_run_aur_helper yay "$@"
}

paru() {
  _awtarchy_run_aur_helper paru "$@"
}

aurhelp() {
  if ! type -P aur-scan >/dev/null 2>&1; then
    printf 'aur-scan is unavailable. Install the aur-scanner package first.\n' >&2
    return 127
  fi
  command aur-scan -h
}

aur() {
  if (( $# != 0 )); then
    printf 'Usage: aur\n' >&2
    printf 'Use aur-scan directly for scanner commands.\n' >&2
    return 1
  fi
  aurhelp
}

aurinstalled() {
  local output

  if ! output=$(command pacman -Qm 2>/dev/null); then
    printf 'Unable to query installed foreign packages with pacman.\n' >&2
    return 1
  fi

  if [[ -z "$output" ]]; then
    printf 'No foreign/AUR packages are currently installed.\n'
    return 0
  fi

  printf 'Installed foreign/AUR packages and versions:\n'
  printf '%s\n' "$output"
}

sysupdate() {
  sudo pacman -Syu
}
