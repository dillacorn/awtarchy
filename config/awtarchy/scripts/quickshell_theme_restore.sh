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
# New installations restore the selected theme under the same locks and
# rollback contract as interactive selection. Keep the legacy fallback only
# for installations that have not yet received the engine.
engine="$config_home/awtarchy/scripts/theme_engine.py"
if [[ -e "$engine" || -L "$engine" ]]; then
    [[ -f "$engine" && ! -L "$engine" && -O "$engine" ]] || exit 1
    python3 -I "$engine" session-restore >/dev/null
    exit
fi
desktop="${XDG_CURRENT_DESKTOP:-}"
desktop="${desktop,,}"
case "$desktop" in
    hyprland*)
        state_file="$state_dir/active-theme"
        fallback=""
        backend="$config_home/hypr/scripts/quickshell_theme_apply.sh"
        ;;
    sway)
        state_file="$state_dir/active-theme-sway"
        fallback="$state_dir/active-theme"
        backend="$config_home/sway/awtarchy/scripts/theme-apply.sh"
        ;;
    umbriel)
        state_file="$state_dir/active-theme-umbriel"
        fallback="$state_dir/active-theme"
        backend="$config_home/umbriel/awtarchy/scripts/theme-apply.sh"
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
# Match the theme catalog's Unicode-aware filename policy regardless
# of the current shell locale (e.g. catppuccin-frappé).
if ! python3 - "$theme" <<'PY'
import sys
name = sys.argv[1]
sys.exit(0 if (1 <= len(name) <= 100 and name[0].isalnum()
               and all(c.isalnum() or c in "-._" for c in name)) else 1)
PY
then
    printf 'Invalid selected Awtarchy theme in %s\n' "$state_file" >&2
    exit 1
fi
theme_file="$config_home/hypr/themes/$theme"
if [[ -e "$theme_file" || -L "$theme_file" ]]; then
    [[ -f "$theme_file" && ! -L "$theme_file" && -O "$theme_file" ]] || {
        printf 'Unsafe Awtarchy theme source: %s\n' "$theme" >&2
        exit 1
    }
else
    engine="$config_home/awtarchy/scripts/theme_engine.py"
    if [[ -f "$engine" && ! -L "$engine" && -O "$engine" ]]; then
        python3 "$engine" bundle "$theme" >/dev/null || {
            printf 'Missing or unsafe Awtarchy theme source: %s\n' "$theme" >&2
            exit 1
        }
    else
        printf 'Missing or unsafe Awtarchy theme source: %s\n' "$theme" >&2
        exit 1
    fi
fi
[[ -f "$backend" && ! -L "$backend" && -O "$backend" ]] || {
    printf 'Missing or unsafe compositor theme backend: %s\n' "$backend" >&2
    exit 1
}
bash "$backend" --login-restore "$theme"
