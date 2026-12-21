#!/usr/bin/env bash
# Isolated Sway profile install; no Hyprland or unknown custom file overwritten.
set -euo pipefail
fail() { printf 'Sway trial setup: %s\n' "$*" >&2; return 1; }
[[ $# -eq 1 ]] || { fail 'Usage: setup.sh --check|--install'; exit 2; }
case "$1" in --check|--install) action="$1" ;; *) fail 'Unknown action'; exit 2 ;; esac
[[ "$(id -u)" != 0 && -f /etc/arch-release ]] || { fail 'Use a normal Arch/CachyOS user'; exit 1; }
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)"
src="$repo/compositors/sway"
tty_source="$src/tty-launch.sh"
tty_dir="$HOME/.local/bin"
tty_launcher="$tty_dir/sway"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
profile="$config/sway/awtarchy"
trial="$profile/scripts"
config_dir="$profile/config"
# Never seed a fresh stock profile over an older Sway installation that
# contains saved monitor output and personalized scripts. Update-sway's
# manifest-aware path performs that migration; install remains create-only.
if [[ -e "$config/sway/awtarchy-trial/config" &&
      ! -e "$config_dir/config" ]]; then
    fail "Previous Sway profile detected; use the preserve-first update-sway workflow"
    exit 1
fi
native_source="$src/native-config"
native_config="$config/sway/config"
shell_dir="$config/quickshell/awtarchy-sway"
portal="$config/xdg-desktop-portal/sway-portals.conf"
screencast_chooser="$config/xdg-desktop-portal-wlr/sway"
for directory in "$config" "$config/awtarchy" "$config/awtarchy/scripts" "$config/sway" "$profile" "$config_dir" "$trial" "$profile/assets" "$config/quickshell" "$shell_dir" "$config/xdg-desktop-portal" "$config/xdg-desktop-portal-wlr"; do
    [[ ! -L "$directory" && ( ! -e "$directory" || -d "$directory" ) ]] || { fail "Unsafe directory: $directory"; exit 1; }
done
[[ -f "$native_source" && ! -L "$native_source" ]] ||
    { fail "Missing native Sway config source"; exit 1; }
[[ ! -e "$native_config" && ! -L "$native_config" ||
   -f "$native_config" || -L "$native_config" ]] ||
    { fail "Unsafe native Sway config directory; refusing"; exit 1; }
[[ -f "$tty_source" && ! -L "$tty_source" ]] && bash -n "$tty_source" ||
    { fail "Missing or invalid Sway TTY entry"; exit 1; }
for directory in "$HOME/.local" "$tty_dir"; do
    [[ ! -L "$directory" && ( ! -e "$directory" || -d "$directory" ) ]] ||
        { fail "Unsafe user launcher directory: $directory"; exit 1; }
done
[[ -x /usr/bin/sway ]] || { fail "Native /usr/bin/sway is unavailable"; exit 1; }
for bin in sway swaymsg qs foot nwg-displays python3 jq flock grim slurp wl-copy; do
    command -v "$bin" >/dev/null 2>&1 || { fail "Missing package tool $bin"; exit 1; }
done
temp="$(mktemp -d)"
trap 'rm -rf -- "$temp"' EXIT
python3 "$src/render-quickshell.py" --source "$repo/config/quickshell/awtarchy" --dest "$temp/awtarchy-sway" --bridge-dir "$src" || { fail 'Quickshell render failed'; exit 1; }
python3 "$src/render-manager.py" --source "$repo/config/hypr/scripts/quickshell.sh" --dest "$temp/quickshell.sh" || { fail 'Quickshell manager render failed'; exit 1; }
bash -n "$temp/quickshell.sh" || { fail 'Rendered manager syntax invalid'; exit 1; }
# Validate the source config with the source-tree relative include first.
sway -C -c "$src/config" || { fail 'Sway configuration rejected; nothing changed'; exit 1; }
sources=(config desktop-tools.py awtwall.sh session.sh ipc.sh launcher.sh power.sh clipboard.sh notifications.sh quick-settings.sh application-state.sh cursor-theme.sh cursor-theme.py cursor_common.py portal_session.py default-apps.sh mode-state.sh mode-help.sh mode-control.sh portal-chooser.py idle-manager.py idle-action.sh swayidle.conf lock.sh lock-manager.sh lock-capture.sh sensitive-capture.sh runtime-rules.sh position.sh capture.sh keyboard-state.py mime-parity.py login-sound.sh scheduler.sh quicksettings.sh quicksettings.py native-settings.py monitor-info.py workspace-state.py theme-apply.sh theme-colors.sh toggle-utility.py diagnose.sh ddc.sh sway-portals.conf focus-cycle.py screencast-chooser.conf outputs)
targets=()
for name in "${sources[@]}"; do
    source_file="$src/$name"
    case "$name" in cursor_common.py|portal_session.py|desktop-tools.py) source_file="$repo/compositors/$name" ;; esac
    [[ -f "$source_file" && ! -L "$source_file" ]] || { fail "Missing source $name"; exit 1; }
    case "$name" in
        config) target="$config_dir/config" ;;
        outputs) target="$config_dir/outputs" ;;
        sway-portals.conf) target="$portal" ;;
        screencast-chooser.conf) target="$screencast_chooser" ;;
        *) target="$trial/$name" ;;
    esac
    targets+=("$target")
    if [[ -e "$target" || -L "$target" ]]; then
        [[ -f "$target" && ! -L "$target" ]] || { fail "Unsafe destination $target"; exit 1; }
        if [[ "$name" == config ]]; then
            grep -Fqx '# Awtarchy Sway dual-compositor trial. Does not touch Hyprland.' "$target" || { fail 'Unknown existing Sway config'; exit 1; }
        fi
    fi
done
workspace_source="$repo/compositors/sway/workspaces"
workspace_target="$config/sway/workspaces"
[[ -f "$workspace_source" && ! -L "$workspace_source" ]] || {
    fail "Missing Sway workspace source"; exit 1;
}
[[ ! -e "$workspace_target" && ! -L "$workspace_target" ||
   ( -f "$workspace_target" && ! -L "$workspace_target" ) ]] || {
    fail "Unsafe Sway workspace destination"; exit 1;
}
# Share default-application preferences and launching across all WMs.
# The shared helper is installed separately, without touching old Hyprland dots.
shared_app_source="$repo/config/awtarchy/scripts/default_applications.py"
shared_app_target="$config/awtarchy/scripts/default_applications.py"
shared_sound_source="$repo/config/awtarchy/scripts/screenshot_sound.sh"
shared_sound_target="$config/awtarchy/scripts/screenshot_sound.sh"
shared_login_source="$repo/config/awtarchy/scripts/login_sound.sh"
shared_login_target="$config/awtarchy/scripts/login_sound.sh"
shared_foot_source="$repo/config/awtarchy/scripts/foot_theme_live.py"
shared_foot_target="$config/awtarchy/scripts/foot_theme_live.py"
shared_restore_source="$repo/config/awtarchy/scripts/quickshell_theme_restore.sh"
shared_restore_target="$config/awtarchy/scripts/quickshell_theme_restore.sh"
shared_state_source="$repo/config/awtarchy/scripts/quickshell_application_state.sh"
shared_state_target="$config/awtarchy/scripts/quickshell_application_state.sh"
shared_idle_source="$repo/config/awtarchy/scripts/idle_inhibitor_global.sh"
shared_idle_target="$config/awtarchy/scripts/idle_inhibitor_global.sh"
shared_obs_source="$repo/config/awtarchy/scripts/obs_output_active.sh"
shared_obs_target="$config/awtarchy/scripts/obs_output_active.sh"
shared_volume_source="$repo/config/awtarchy/scripts/quickshell_volume.sh"
shared_volume_target="$config/awtarchy/scripts/quickshell_volume.sh"
shared_awtwall_source="$repo/config/awtarchy/scripts/awtwall.sh"
shared_awtwall_target="$config/awtarchy/scripts/awtwall.sh"
shared_wireguard_source="$repo/config/awtarchy/scripts/quickshell_wireguard.sh"
shared_wireguard_target="$config/awtarchy/scripts/quickshell_wireguard.sh"
shared_lock_focus_source="$repo/config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"
shared_lock_focus_target="$config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"
shared_tips_source="$repo/config/hypr/scripts/awtarchy-tips-tui.sh"
shared_tips_target="$config/awtarchy/scripts/awtarchy-tips-tui.sh"
# Hardware telemetry and the Foot terminal wrapper are compositor-neutral.
# Sway-only installs must provide both without requiring Hyprland dotfiles.
for helper in default_terminal.sh idle_media_guard.py play_pause.sh cpu_temp.sh system_temperatures.sh memory_topology.sh quickshell_battery_care.sh quickshell_battery_health.sh; do
    src="$repo/config/awtarchy/scripts/$helper"
    dest="$config/awtarchy/scripts/$helper"
    [[ -f "$src" && ! -L "$src" ]] || { fail "Missing safe shared helper: $helper"; exit 1; }
    [[ ! -L "$dest" && ( ! -e "$dest" || -f "$dest" ) ]] ||
        { fail "Unsafe shared helper destination: $helper"; exit 1; }
done
[[ -f "$shared_app_source" && ! -L "$shared_app_source" ]] ||
    { fail "Missing shared default-applications helper"; exit 1; }
[[ ! -e "$shared_app_target" && ! -L "$shared_app_target" ||
   ( -f "$shared_app_target" && ! -L "$shared_app_target" ) ]] ||
    { fail "Unsafe shared default-applications destination"; exit 1; }
[[ -f "$shared_sound_source" && ! -L "$shared_sound_source" ]] ||
    { fail "Missing safe shared screenshot sound helper"; exit 1; }
[[ ! -e "$shared_sound_target" && ! -L "$shared_sound_target" ||
   ( -f "$shared_sound_target" && ! -L "$shared_sound_target" ) ]] ||
    { fail "Unsafe shared screenshot sound destination"; exit 1; }
[[ -f "$shared_login_source" && ! -L "$shared_login_source" ]] ||
    { fail "Missing safe shared login sound source"; exit 1; }
[[ ! -e "$shared_login_target" && ! -L "$shared_login_target" ||
   ( -f "$shared_login_target" && ! -L "$shared_login_target" ) ]] ||
    { fail "Unsafe shared login sound destination"; exit 1; }
[[ -f "$shared_foot_source" && ! -L "$shared_foot_source" ]] ||
    { fail "Missing safe shared Foot theme helper"; exit 1; }
[[ ! -e "$shared_foot_target" && ! -L "$shared_foot_target" ||
   ( -f "$shared_foot_target" && ! -L "$shared_foot_target" ) ]] ||
    { fail "Unsafe shared Foot theme destination"; exit 1; }
[[ -f "$shared_restore_source" && ! -L "$shared_restore_source" ]] ||
    { fail "Missing safe shared theme restore helper"; exit 1; }
[[ ! -e "$shared_restore_target" && ! -L "$shared_restore_target" ||
   ( -f "$shared_restore_target" && ! -L "$shared_restore_target" ) ]] ||
    { fail "Unsafe shared theme restore destination"; exit 1; }
[[ -f "$shared_state_source" && ! -L "$shared_state_source" ]] ||
    { fail "Missing safe shared Quickshell state helper"; exit 1; }
[[ ! -e "$shared_state_target" && ! -L "$shared_state_target" ||
   ( -f "$shared_state_target" && ! -L "$shared_state_target" ) ]] ||
    { fail "Unsafe shared Quickshell state destination"; exit 1; }
[[ -f "$shared_idle_source" && ! -L "$shared_idle_source" ]] ||
    { fail "Missing safe shared idle inhibitor source"; exit 1; }
[[ ! -e "$shared_idle_target" && ! -L "$shared_idle_target" ||
   ( -f "$shared_idle_target" && ! -L "$shared_idle_target" ) ]] ||
    { fail "Unsafe shared idle inhibitor destination"; exit 1; }
[[ -f "$shared_obs_source" && ! -L "$shared_obs_source" ]] ||
    { fail "Missing safe shared OBS guard source"; exit 1; }
[[ ! -e "$shared_obs_target" && ! -L "$shared_obs_target" ||
   ( -f "$shared_obs_target" && ! -L "$shared_obs_target" ) ]] ||
    { fail "Unsafe shared OBS guard destination"; exit 1; }
[[ -f "$shared_volume_source" && ! -L "$shared_volume_source" ]] ||
    { fail "Missing safe shared volume helper source"; exit 1; }
[[ ! -e "$shared_volume_target" && ! -L "$shared_volume_target" ||
   ( -f "$shared_volume_target" && ! -L "$shared_volume_target" ) ]] ||
    { fail "Unsafe shared volume helper destination"; exit 1; }
[[ -f "$shared_awtwall_source" && ! -L "$shared_awtwall_source" ]] ||
    { fail "Missing safe shared Awtwall helper source"; exit 1; }
[[ ! -e "$shared_awtwall_target" && ! -L "$shared_awtwall_target" ||
   ( -f "$shared_awtwall_target" && ! -L "$shared_awtwall_target" ) ]] ||
    { fail "Unsafe shared Awtwall helper destination"; exit 1; }
[[ -f "$shared_wireguard_source" && ! -L "$shared_wireguard_source" ]] ||
    { fail "Missing safe shared WireGuard helper source"; exit 1; }
[[ ! -e "$shared_wireguard_target" && ! -L "$shared_wireguard_target" ||
   ( -f "$shared_wireguard_target" && ! -L "$shared_wireguard_target" ) ]] ||
    { fail "Unsafe shared WireGuard helper destination"; exit 1; }
[[ -f "$shared_lock_focus_source" && ! -L "$shared_lock_focus_source" ]] ||
    { fail "Missing safe shared lock focus helper source"; exit 1; }
[[ ! -e "$shared_lock_focus_target" && ! -L "$shared_lock_focus_target" ||
   ( -f "$shared_lock_focus_target" && ! -L "$shared_lock_focus_target" ) ]] ||
    { fail "Unsafe shared lock focus helper destination"; exit 1; }
[[ -f "$shared_tips_source" && ! -L "$shared_tips_source" ]] ||
    { fail "Missing safe Awtarchy Tips TUI source"; exit 1; }
[[ ! -e "$shared_tips_target" && ! -L "$shared_tips_target" ||
   ( -f "$shared_tips_target" && ! -L "$shared_tips_target" ) ]] ||
    { fail "Unsafe Awtarchy Tips TUI destination"; exit 1; }
# Sway-only installations must receive the exact Awtarchy login MP3.
# Never depend on the user's installed Hyprland configuration.
login_audio_source="$repo/config/hypr/sounds/awtarchy-login.mp3"
login_audio_target="$config/sway/awtarchy/assets/awtarchy-login.mp3"
[[ -f "$login_audio_source" && ! -L "$login_audio_source" ]] || {
    fail "Missing exact Awtarchy login audio source"; exit 1;
}
[[ ! -e "$login_audio_target" && ! -L "$login_audio_target" ||
   ( -f "$login_audio_target" && ! -L "$login_audio_target" ) ]] || {
    fail "Unsafe Sway login audio destination"; exit 1;
}
# Stage exact branch-matched controller sources into the isolated Sway tree.
# Never overwrite installed Hyprland helper scripts or unknown Sway files.
ddc_sources=(ddc_brightness.sh hypr-ddc-brightness.sh screenshot_sound.sh hypr_quicksettings_core.sh hypr_quicksettings.sh)
for name in "${ddc_sources[@]}"; do
    source="$repo/config/hypr/scripts/$name"
    target="$trial/$name"
    [[ -f "$source" && ! -L "$source" ]] || { fail "Unsafe shared helper source: $source"; exit 1; }
    [[ ! -e "$target" && ! -L "$target" || ( -f "$target" && ! -L "$target" ) ]] || {
        fail "Unsafe shared helper destination: $target"; exit 1;
    }
done
for file in "$temp/quickshell.sh" "$temp/awtarchy-sway/"*; do
    if [[ "$file" == "$temp/quickshell.sh" ]]; then target="$trial/quickshell.sh"; else target="$shell_dir/${file##*/}"; fi
    [[ ! -e "$target" && ! -L "$target" || ( -f "$target" && ! -L "$target" ) ]] || { fail "Unsafe generated destination: $target"; exit 1; }
done
if [[ "$action" == --check ]]; then
    printf 'PASS: Sway config accepted, isolated UI generated, paths checked\n'
    exit 0
fi
for directory in "$config" "$config/awtarchy" "$config/awtarchy/scripts" "$config/sway" "$profile" "$config_dir" "$trial" "$profile/assets" "$config/quickshell" "$shell_dir" "$config/xdg-desktop-portal" "$config/xdg-desktop-portal-wlr"; do
    [[ -d "$directory" ]] || mkdir -m 0700 -- "$directory"
done
# An installed config lives one directory deeper than the checkout's
# isolated source. Only adjust the known native workspace include.
[[ $(grep -Fxc 'include ../workspaces' "$src/config") -eq 1 ]] ||
    { fail "Unknown Sway workspace include; refusing relocation"; exit 1; }
sed 's|^include ../workspaces$|include ../../workspaces|' "$src/config" >"$temp/installed-config"
for i in "${!sources[@]}"; do
    name="${sources[$i]}"
    target="${targets[$i]}"
    [[ ! -e "$target" ]] || continue
    case "$name" in *.sh) perms=0755 ;; *) perms=0644 ;; esac
    source_file="$src/$name"
    case "$name" in cursor_common.py|portal_session.py|desktop-tools.py) source_file="$repo/compositors/$name" ;; esac
    [[ "$name" == config ]] && source_file="$temp/installed-config"
    install -m "$perms" -- "$source_file" "$target"
done
[[ -e "$workspace_target" ]] || install -m 0644 -- "$workspace_source" "$workspace_target"
# Preserve a customized shared helper; do not adopt a user-owned replacement.
[[ -e "$shared_app_target" ]] ||
    install -m 0644 -- "$shared_app_source" "$shared_app_target"
[[ -e "$shared_sound_target" ]] ||
    install -m 0755 -- "$shared_sound_source" "$shared_sound_target"
[[ -e "$shared_login_target" ]] ||
    install -m 0755 -- "$shared_login_source" "$shared_login_target"
[[ -e "$shared_foot_target" ]] ||
    install -m 0755 -- "$shared_foot_source" "$shared_foot_target"
[[ -e "$shared_restore_target" ]] ||
    install -m 0755 -- "$shared_restore_source" "$shared_restore_target"
[[ -e "$shared_state_target" ]] ||
    install -m 0755 -- "$shared_state_source" "$shared_state_target"
[[ -e "$shared_idle_target" ]] ||
    install -m 0755 -- "$shared_idle_source" "$shared_idle_target"
[[ -e "$shared_obs_target" ]] ||
    install -m 0755 -- "$shared_obs_source" "$shared_obs_target"
[[ -e "$shared_volume_target" ]] ||
    install -m 0755 -- "$shared_volume_source" "$shared_volume_target"
[[ -e "$shared_awtwall_target" ]] ||
    install -m 0755 -- "$shared_awtwall_source" "$shared_awtwall_target"
[[ -e "$shared_wireguard_target" ]] ||
    install -m 0755 -- "$shared_wireguard_source" "$shared_wireguard_target"
# Issue #107: the secure-lock focused-output helper and the Tips TUI must
# reach Sway-only installs without depending on Hyprland dotfiles.
[[ -e "$shared_lock_focus_target" ]] ||
    install -m 0755 -- "$shared_lock_focus_source" "$shared_lock_focus_target"
[[ -e "$shared_tips_target" ]] ||
    install -m 0755 -- "$shared_tips_source" "$shared_tips_target"
for helper in default_terminal.sh idle_media_guard.py play_pause.sh cpu_temp.sh system_temperatures.sh memory_topology.sh quickshell_battery_care.sh quickshell_battery_health.sh; do
    src="$repo/config/awtarchy/scripts/$helper"
    dest="$config/awtarchy/scripts/$helper"
    [[ -e "$dest" ]] || install -m 0755 -- "$src" "$dest"
done
# The Arch-provided Sway Ly entry reads ~/.config/sway/config. Link only
# through a plain, managed include, without replacing a personal Sway config.
if [[ ! -e "$native_config" && ! -L "$native_config" ]]; then
    install -m 0644 -- "$native_source" "$native_config"
elif [[ -L "$native_config" ]] || ! cmp -s -- "$native_source" "$native_config"; then
    printf 'PRESERVE: personal Sway entry config %s; native Ly session will use it.\n' "$native_config"
fi
# Leave package-owned /usr/bin/sway untouched and preserve custom commands.
[[ -d "$HOME/.local" ]] || mkdir -m 0700 -- "$HOME/.local"
[[ -d "$tty_dir" ]] || mkdir -m 0700 -- "$tty_dir"
if [[ ! -e "$tty_launcher" && ! -L "$tty_launcher" ]]; then
    install -m 0755 -- "$tty_source" "$tty_launcher"
elif [[ -f "$tty_launcher" && ! -L "$tty_launcher" ]] &&
     cmp -s -- "$tty_source" "$tty_launcher"; then
    chmod u+x -- "$tty_launcher"
else
    printf 'PRESERVE: custom user sway command at %s; not overwritten.\n' "$tty_launcher"
fi
for name in "${ddc_sources[@]}"; do
    [[ -e "$trial/$name" ]] || install -m 0755 -- "$repo/config/hypr/scripts/$name" "$trial/$name"
done
[[ -e "$login_audio_target" ]] ||
    install -m 0644 -- "$login_audio_source" "$login_audio_target"
[[ -e "$trial/quickshell.sh" ]] || install -m 0755 -- "$temp/quickshell.sh" "$trial/quickshell.sh"
for file in "$temp/awtarchy-sway/"*; do
    target="$shell_dir/${file##*/}"
    [[ -e "$target" ]] || install -m 0644 -- "$file" "$target"
done
printf 'PASS: Sway trial staged, existing compositor and personal files preserved\n'
