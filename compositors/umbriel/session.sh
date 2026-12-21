#!/usr/bin/env bash
# Umbriel-only startup. No modifications to Hyprland, Sway or Mango sessions.
set -euo pipefail
[[ -n "${WAYLAND_DISPLAY:-}" ]] || { printf 'Umbriel session requires Wayland\n' >&2; false; }
command -v umbriel >/dev/null 2>&1 || { printf 'Umbriel binary missing\n' >&2; false; }
# Native Umbriel normally publishes IPC before autostart. A transient query
# failure must not skip the entire desktop shell on a slow GPU initialization.
ipc_ready=0
for _ in 1 2 3 4 5; do
    if timeout 1 umbriel outputs --json >/dev/null 2>&1; then
        ipc_ready=1
        break
    fi
    sleep 0.2
done
if (( ipc_ready == 0 )); then
    printf 'Umbriel IPC unavailable at autostart; attempting Quickshell anyway.\n' >&2
fi
export QT_QPA_PLATFORMTHEME=qt5ct:qt6ct
export QT6CT_PLATFORM_PLUGIN=qt6ct
export GDK_BACKEND=wayland,x11
export MOZ_ENABLE_WAYLAND=1
# Firefox's portal wake lock can silently fail under wlroots-compatible WMs.
# Native Wayland idle-inhibit lets the compositor re-arm timers on video pause.
export MOZ_WAKE_LOCK_TYPE=WaylandIdleInhibit
# Use the native socket published by start-umbriel, with the documented
# per-display path as a fallback.
export UMBRIEL_SOCKET="${UMBRIEL_SOCKET:-${XDG_RUNTIME_DIR:-/run/user/${UID}}/umbriel-$WAYLAND_DISPLAY.sock}"
session_env=(WAYLAND_DISPLAY UMBRIEL_SOCKET XDG_CURRENT_DESKTOP XDG_SESSION_ID XDG_SESSION_TYPE
             QT_QPA_PLATFORMTHEME QT6CT_PLATFORM_PLUGIN GDK_BACKEND
             MOZ_ENABLE_WAYLAND MOZ_WAKE_LOCK_TYPE)
if command -v dbus-update-activation-environment >/dev/null 2>&1; then
    dbus-update-activation-environment --systemd "${session_env[@]}" || true
fi
# start-umbriel has already imported graphical session values to systemd.
# Start the shared Awtarchy agent only after the session environment is imported.
# Type=notify means start returns only after PolicyKit registration succeeds.
auth_ready=0
if [[ -n ${XDG_SESSION_ID:-} ]] &&
   systemctl --user daemon-reload &&
   [[ "$(systemctl --user show -p Type --value awtarchy-polkit-agent.service)" == notify ]] &&
   systemctl --user import-environment WAYLAND_DISPLAY UMBRIEL_SOCKET XDG_CURRENT_DESKTOP XDG_SESSION_ID XDG_SESSION_TYPE; then
    systemctl --user reset-failed awtarchy-polkit-agent.service >/dev/null 2>&1 || true
    if systemctl --user restart awtarchy-polkit-agent.service; then
        auth_ready=1
    elif ! systemctl --user stop awtarchy-polkit-agent.service; then
        # Do not start a competing agent if the failed service cannot be stopped.
        auth_ready=2
    fi
fi
if (( auth_ready == 0 )); then
    printf 'Umbriel: Awtarchy authentication unavailable; using LXQt fallback.\n' >&2
    if command -v lxqt-policykit-agent >/dev/null 2>&1; then
        lxqt-policykit-agent >/dev/null 2>&1 &
    else
        printf 'Umbriel: lxqt-policykit-agent missing; graphical privilege prompts are unavailable.\n' >&2
    fi
elif (( auth_ready == 2 )); then
    printf 'Umbriel: Awtarchy authentication service could not be stopped; inspect its user journal.\n' >&2
fi
scripts="${XDG_CONFIG_HOME:-$HOME/.config}/umbriel/awtarchy/scripts"
# One-shot portal reconciliation; a failure must never skip desktop startup.
if [[ -f "$scripts/portal_session.py" && ! -L "$scripts/portal_session.py" ]]; then
    python3 "$scripts/portal_session.py" || true
fi
# Restore the independent noalt preference once after IPC is ready, then publish
# the actual native mode before Quickshell reads bar state.
if [[ -f "$scripts/mode-control.py" && ! -L "$scripts/mode-control.py" ]]; then
    python3 "$scripts/mode-control.py" restore || \
        printf 'Umbriel saved input mode could not be restored; native mode retained.\n' >&2
fi
theme_restore="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/quickshell_theme_restore.sh"
if [[ -f "$theme_restore" && ! -L "$theme_restore" ]]; then
    bash "$theme_restore" ||
        printf 'Umbriel: selected theme could not be restored; keeping existing application colors.\n' >&2
fi
# Replay the saved Bibata choice through Umbriel IPC, before Quickshell
# paints its first frame. Never alter the user's native configuration files.
if [[ -f "$scripts/cursor-theme.py" && ! -L "$scripts/cursor-theme.py" ]]; then
    python3 "$scripts/cursor-theme.py" reapply ||
        printf 'Umbriel: saved cursor could not be restored; check native cursor settings.\n' >&2
fi
manager="$scripts/quickshell.sh"
quickshell_ready=0
if [[ ! -L "$manager" && -f "$manager" ]]; then
    if bash "$manager" start; then
        quickshell_ready=1
        # Play once on initial session startup, never on a Quickshell reload.
        if [[ -f "$scripts/login-sound.sh" && ! -L "$scripts/login-sound.sh" ]]; then
            bash "$scripts/login-sound.sh" >/dev/null 2>&1 &
        fi
    fi
else
    printf 'Umbriel Quickshell manager missing or unsafe: %s\n' "$manager" >&2
fi
if (( quickshell_ready == 0 )); then
    printf 'Umbriel Quickshell failed; inspect ~/.cache/awtarchy/quickshell-umbriel.log\n' >&2
    # Keep a visible terminal available when the shell cannot start. Unlike
    # a second bar or notifier, this does not compete with the Quickshell UI.
    if command -v foot >/dev/null 2>&1; then
        foot --app-id awtarchy-umbriel-recovery \
             --title 'Awtarchy Umbriel recovery' >/dev/null 2>&1 &
    fi
fi
idle_manager="$scripts/idle-manager.py"
if [[ -f "$idle_manager" && ! -L "$idle_manager" ]]; then
    python3 "$idle_manager" start ||
        printf 'Umbriel idle policy failed to start; see ~/.cache/awtarchy/swayidle-umbriel.log\n' >&2
fi
if command -v wl-paste >/dev/null && command -v cliphist >/dev/null; then
    wl-paste --type text --watch cliphist store >/dev/null 2>&1 &
    wl-paste --type image --watch cliphist store >/dev/null 2>&1 &
fi
if command -v awww-daemon >/dev/null; then
    awww-daemon >/dev/null 2>&1 &
    awtwall_launcher="$scripts/awtwall.sh"
    if [[ -f "$awtwall_launcher" && ! -L "$awtwall_launcher" &&
          -s "$HOME/.config/awtwall/backend_state.tsv" ]]; then
        bash "$awtwall_launcher" --restore >/dev/null 2>&1 &
    fi
fi

# Launch independent login utilities once from the compositor startup hook.
# Neither is replayed by a Quickshell restart or compositor configuration reload.
if [[ -x "$HOME/.local/bin/awtarchy" && ! -L "$HOME/.local/bin/awtarchy" ]]; then
    "$HOME/.local/bin/awtarchy" launch --autostart >/dev/null 2>&1 &
fi
# The Tips TUI is staged in the shared directory; the historical Hyprland
# path remains a compatibility fallback for installs that have not been
# re-provisioned yet (issue #107).
tips_script="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/awtarchy-tips-tui.sh"
if [[ ! -f "$tips_script" || -L "$tips_script" ]]; then
    tips_script="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/awtarchy-tips-tui.sh"
fi
tips_disabled="${XDG_STATE_HOME:-$HOME/.local/state}/hypr/awtarchy-tips-disabled"
if [[ -f "$tips_script" && ! -L "$tips_script" && ! -e "$tips_disabled" && ! -L "$tips_disabled" ]] &&
   command -v foot >/dev/null 2>&1; then
    foot --app-id awtarchy-tips-tui --title awtarchy-tips-tui bash "$tips_script" --autostart >/dev/null 2>&1 &
fi
