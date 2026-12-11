#!/usr/bin/env bash
# Read-only Umbriel and Ly session discovery diagnostic.
set -euo pipefail

printf '\n=== PACKAGES ===\n'
for package in umbriel-git umbriel ly; do
    pacman -Q "$package" 2>&1 || true
done

printf '\n=== UMBRIEL COMMANDS ===\n'
for binary in umbriel start-umbriel; do
    command -v "$binary" || true
done

printf '\n=== PACKAGE SESSION FILE ===\n'
entry=/usr/share/wayland-sessions/umbriel.desktop
if [[ -f "$entry" && ! -L "$entry" ]]; then
    stat -c 'Modified: %y\nPath: %n' -- "$entry"
    grep -E '^(Name|Exec|DesktopNames|Type|TryExec|Hidden|NoDisplay)=' -- "$entry" || true
    pacman -Qo -- "$entry" 2>&1 || true
else
    printf 'Missing/unsafe: %s\n' "$entry"
fi

printf '\n=== OTHER UMBRIEL SESSION FILES ===\n'
for dir in /usr/local/share/wayland-sessions "$HOME/.local/share/wayland-sessions"; do
    if [[ -d "$dir" && ! -L "$dir" ]]; then
        find "$dir" -maxdepth 1 -type f -name '*umbriel*.desktop' -print
    fi
done

printf '\n=== LY SESSION SOURCES ===\n'
for config in /etc/ly/config.lua /etc/ly/config.ini; do
    if [[ -f "$config" && ! -L "$config" ]]; then
        printf '%s\n' "$config"
        grep -nE '^[[:space:]]*waylandsessions[[:space:]]*=' -- "$config" || true
    fi
done

printf '\n=== AWTARCHY LY SESSION DIRECTORY ===\n'
dir=/etc/ly/awtarchy-wayland-sessions
if [[ -d "$dir" && ! -L "$dir" ]]; then
    stat -c 'Owner UID: %u | Mode: %a | Path: %n' -- "$dir"
    for desktop in "$dir"/*.desktop; do
        [[ -e "$desktop" || -L "$desktop" ]] || continue
        printf '\n%s\n' "$desktop"
        if [[ -L "$desktop" ]]; then
            printf 'Linked to: %s\n' "$(readlink -- "$desktop")"
        fi
        if [[ -f "$desktop" ]]; then
            grep -E '^(Name|Exec|DesktopNames)=' -- "$desktop" || true
        fi
    done
else
    printf 'Missing or unsafe: %s\n' "$dir"
fi

printf '\n=== LY SERVICE STATE ===\n'
if command -v systemctl >/dev/null 2>&1; then
    systemctl show ly.service --no-pager -p ActiveState -p ActiveEnterTimestamp 2>&1 || true
fi

printf '\n=== UMBRIEL MANAGED SESSION ===\n'
managed="${XDG_CONFIG_HOME:-$HOME/.config}/umbriel/awtarchy/scripts"
for script in session.sh quickshell.sh mode-control.py workspace-events.py; do
    path="$managed/$script"
    if [[ -f "$path" && ! -L "$path" ]]; then
        printf 'Present: %s\n' "$path"
    else
        printf 'Missing or unsafe: %s\n' "$path"
    fi
done
shell_file="${XDG_CONFIG_HOME:-$HOME/.config}/quickshell/awtarchy-umbriel/shell.qml"
if [[ -f "$shell_file" && ! -L "$shell_file" ]]; then
    printf 'Present: %s\n' "$shell_file"
else
    printf 'Missing or unsafe: %s\n' "$shell_file"
fi

printf '\n=== UMBRIEL MANAGED BASELINE ===\n'
baseline_dir="$HOME/.local/state/awtarchy"
managed_baseline="$baseline_dir/umbriel-managed-baseline.json"
legacy_baseline="$baseline_dir/umbriel-trial-baseline.json"
if [[ -f "$managed_baseline" && ! -L "$managed_baseline" ]]; then
    printf 'Present: %s\n' "$managed_baseline"
elif [[ -f "$legacy_baseline" && ! -L "$legacy_baseline" ]]; then
    printf 'Present (legacy): %s\n' "$legacy_baseline"
else
    printf 'Missing managed baseline. With Hyprland or Sway installed, remove and reinstall Umbriel from awtarchy compositor management; personalized files remain preserved.\n'
fi

printf '\n=== UMBRIEL CONFIG VALIDATION ===\n'
if command -v umbriel >/dev/null 2>&1; then
    timeout 8 umbriel --version 2>&1 || true
    timeout 8 umbriel config validate --json 2>&1 || true
    desktop="${XDG_CURRENT_DESKTOP:-}"
    if [[ "${desktop,,}" == umbriel && -n "${WAYLAND_DISPLAY:-}" ]]; then
        printf 'Umbriel live IPC (session available):\n'
        printf '\n=== UMBRIEL CURRENT OUTPUT STATE ===\n'
        timeout 8 umbriel outputs --json 2>&1 || true
        printf '\n=== UMBRIEL CURRENT HDR / COLOR STATE (READ ONLY) ===\n'
        timeout 8 umbriel color --json 2>&1 || true
        printf 'One snapshot cannot establish repeated HDR transitions. Do not change monitor settings from this diagnostic.\n'
        timeout 8 umbriel submap --json 2>&1 || true
    else
        printf 'No active Umbriel environment; live IPC is not checked.\n'
    fi
fi

printf '\n=== NVIDIA / DRM STATUS (READ ONLY) ===\n'
if command -v nvidia-smi >/dev/null 2>&1; then
    timeout 8 nvidia-smi --query-gpu=name,driver_version --format=csv,noheader 2>&1 || true
fi
if [[ -r /sys/module/nvidia_drm/parameters/modeset ]]; then
    printf 'nvidia_drm.modeset='
    cat /sys/module/nvidia_drm/parameters/modeset
fi
if [[ -d /dev/dri/by-path ]]; then
    ls -l /dev/dri/by-path 2>&1 || true
fi

printf '\n=== STARTUP LOGS ===\n'
cache="${XDG_CACHE_HOME:-$HOME/.cache}"
for log in "$cache/umbriel/umbriel.log" \
           "$cache/umbriel/umbriel-stderr.log" \
           "$cache/awtarchy/quickshell-umbriel.log"; do
    if [[ -f "$log" && ! -L "$log" ]]; then
        printf '\n--- %s (last 60 lines) ---\n' "$log"
        tail -n 60 -- "$log"
    else
        printf 'Unavailable: %s\n' "$log"
    fi
done
if command -v journalctl >/dev/null 2>&1; then
    printf '\n--- umbriel.service (last 40 lines, current boot) ---\n'
    journalctl --user -b -u umbriel.service -n 40 --no-pager 2>&1 || true
fi

printf '\n=== CONCLUSION BOUNDARY ===\n'
printf 'Ly loads session directories when its interface initializes.\n'
printf 'This report does not prove the running Ly process has re-scanned them.\n'
printf 'Never restart Ly from an active graphical session just to refresh its list.\n'
