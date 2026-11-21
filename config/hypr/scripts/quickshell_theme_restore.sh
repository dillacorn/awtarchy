#!/usr/bin/env bash
# Restore the logged-in compositor's selected theme before starting its UI.
# Foot and Micro are shared applications; the theme selection is not.
set -euo pipefail

[[ $# -eq 0 ]] || { printf 'Usage: quickshell_theme_restore.sh\n' >&2; exit 2; }
[[ -n "${WAYLAND_DISPLAY:-}" ]] || {
    printf 'Theme restore requires an active Wayland session\n' >&2
    exit 1
}

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/awtarchy"
desktop="${XDG_CURRENT_DESKTOP,,}"
case "$desktop" in
    hyprland*)
        state_file="$state_dir/active-theme"
        fallback=""
        backend="$config_home/hypr/scripts/quickshell_theme_apply.sh"
        ;;
    sway)
        state_file="$state_dir/active-theme-sway"
        fallback="$state_dir/active-theme"
        backend="$config_home/sway/awtarchy-trial/theme-apply.sh"
        ;;
    umbriel)
        state_file="$state_dir/active-theme-umbriel"
        fallback="$state_dir/active-theme"
        backend="$config_home/umbriel/awtarchy/theme-apply.sh"
        ;;
    *)
        printf 'Unsupported Awtarchy theme session: %s\n' "$desktop" >&2
        exit 1
        ;;
esac

# Invalid compositor-local state must never be replaced by another
# compositor's theme. Fall back only when the local state is absent.
if [[ ! -e "$state_file" && ! -L "$state_file" && -n "$fallback" ]]; then
    state_file="$fallback"
fi
if [[ ! -e "$state_file" && ! -L "$state_file" ]]; then
    exit 0
fi
[[ -f "$state_file" && ! -L "$state_file" && -O "$state_file" && -r "$state_file" ]] || {
    printf 'Unsafe or unreadable active theme state: %s\n' "$state_file" >&2
    exit 1
}
IFS= read -r theme <"$state_file" || true
[[ ${#theme} -ge 1 && ${#theme} -le 100 && "$theme" =~ ^[[:alnum:]][[:alnum:]_.-]*$ ]] || {
    printf 'Invalid selected Awtarchy theme in %s\n' "$state_file" >&2
    exit 1
}
theme_file="$config_home/hypr/themes/$theme"
[[ -f "$theme_file" && ! -L "$theme_file" && -O "$theme_file" ]] || {
    printf 'Missing or unsafe Awtarchy theme source: %s\n' "$theme" >&2
    exit 1
}
[[ -f "$backend" && ! -L "$backend" && -O "$backend" ]] || {
    printf 'Missing or unsafe compositor theme backend: %s\n' "$backend" >&2
    exit 1
}
bash "$backend" --login-restore "$theme"
