#!/usr/bin/env bash
# Sway-only startup. The Hyprland shell/profile and agent remain untouched.
set -euo pipefail
[[ "${XDG_CURRENT_DESKTOP:-}" == sway && -n "${SWAYSOCK:-}" && -n "${WAYLAND_DISPLAY:-}" ]] || {
    printf 'Not an active Sway Wayland session\n' >&2; exit 1;
}
# Also cover the live Sway Quickshell launcher and D-Bus activation;
# the privileged Ly wrapper adopts this for every app on the next login.
export QT_QPA_PLATFORMTHEME=qt5ct:qt6ct
# Applies to native Sway apps and D-Bus/systemd-launched Firefox instances.
export MOZ_WAKE_LOCK_TYPE=WaylandIdleInhibit
# Update D-Bus/systemd-launched desktop apps as well as direct Sway exec
# children. The root-owned Ly session wrapper exports the Qt/GTK theme first.
# Missing variables are ignored by these environment import helpers.
session_environment=(
    WAYLAND_DISPLAY SWAYSOCK XDG_CURRENT_DESKTOP XDG_SESSION_DESKTOP
    XDG_SESSION_ID XDG_SESSION_TYPE QT_QPA_PLATFORM QT_QPA_PLATFORMTHEME
    QT6CT_PLATFORM_PLUGIN QT_AUTO_SCREEN_SCALE_FACTOR
    QT_WAYLAND_DISABLE_WINDOWDECORATION GTK_THEME XCURSOR_THEME
    XCURSOR_SIZE GDK_BACKEND CLUTTER_BACKEND MOZ_ENABLE_WAYLAND
    MOZ_WAKE_LOCK_TYPE
)
if command -v dbus-update-activation-environment >/dev/null 2>&1; then
    dbus-update-activation-environment --systemd "${session_environment[@]}" || true
fi
systemctl --user import-environment "${session_environment[@]}" || true
# Start the shared Awtarchy agent only after the session environment is imported.
# Type=notify means start returns only after PolicyKit registration succeeds.
auth_ready=0
if [[ -n ${XDG_SESSION_ID:-} ]] &&
   systemctl --user daemon-reload &&
   [[ "$(systemctl --user show -p Type --value awtarchy-polkit-agent.service)" == notify ]] &&
   systemctl --user import-environment WAYLAND_DISPLAY SWAYSOCK XDG_CURRENT_DESKTOP XDG_SESSION_ID XDG_SESSION_TYPE; then
    systemctl --user reset-failed awtarchy-polkit-agent.service >/dev/null 2>&1 || true
    if systemctl --user restart awtarchy-polkit-agent.service; then
        auth_ready=1
    elif ! systemctl --user stop awtarchy-polkit-agent.service; then
        # Do not start a competing agent if the failed service cannot be stopped.
        auth_ready=2
    fi
fi
if (( auth_ready == 0 )); then
    printf 'Sway: Awtarchy authentication unavailable; using LXQt fallback.\n' >&2
    if command -v lxqt-policykit-agent >/dev/null 2>&1; then
        lxqt-policykit-agent >/dev/null 2>&1 &
    else
        printf 'Sway: lxqt-policykit-agent missing; graphical privilege prompts are unavailable.\n' >&2
    fi
elif (( auth_ready == 2 )); then
    printf 'Sway: Awtarchy authentication service could not be stopped; inspect its user journal.\n' >&2
fi
trial="${XDG_CONFIG_HOME:-$HOME/.config}/sway/awtarchy/scripts"
# One-shot portal reconciliation; a failure must never skip desktop startup.
if [[ -f "$trial/portal_session.py" && ! -L "$trial/portal_session.py" ]]; then
    python3 "$trial/portal_session.py" || true
fi
# One restore attempt per login after Sway IPC is available; never on reload.
if [[ -f "$trial/mode-state.sh" && ! -L "$trial/mode-state.sh" ]]; then
    bash "$trial/mode-state.sh" restore ||
        printf 'Sway: saved input mode could not be restored; native mode retained.\n' >&2
fi
theme_restore="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/quickshell_theme_restore.sh"
if [[ -f "$theme_restore" && ! -L "$theme_restore" ]]; then
    bash "$theme_restore" ||
        printf 'Sway: selected theme could not be restored; keeping existing application colors.\n' >&2
fi
# On existing personalized profiles the new reload hook may be absent.
# Reapply before Quickshell starts on login; the helper is serialized.
if [[ -f "$trial/cursor-theme.sh" && ! -L "$trial/cursor-theme.sh" ]]; then
    bash "$trial/cursor-theme.sh" reapply ||
        printf 'Sway: saved cursor could not be restored.\n' >&2
fi
manager="$trial/quickshell.sh"
# Align folder-opening XDG MIME with the existing Awtarchy file-manager
# preference. Only inode/directory is changed, with a backup; any explicit
# desktop-specific override and all unrelated associations are preserved.
if [[ -f "$trial/mime-parity.py" && ! -L "$trial/mime-parity.py" ]]; then
    python3 "$trial/mime-parity.py" apply ||
        printf 'Sway: unable to align directory MIME default; leaving user associations unchanged.\n' >&2
fi
if [[ -f "$manager" && ! -L "$manager" ]] && bash "$manager" start; then
    printf 'Sway trial Quickshell control endpoint reports ready\n'
    # Sway config starts session.sh with exec, not exec_always.
    # Never replay on swaymsg reload or a Quickshell restart.
    if [[ -f "$trial/login-sound.sh" && ! -L "$trial/login-sound.sh" ]]; then
        bash "$trial/login-sound.sh" >/dev/null 2>&1 &
    fi
else
    # A separate swaybar/mako fallback masks broken Quickshell startup and
    # lets another notification daemon claim org.freedesktop.Notifications.
    # Leave the compositor and terminal usable; the user can fix the shell.
    printf 'Sway trial Quickshell failed; inspect the Sway Quickshell log.\n' >&2
fi
if command -v wl-paste >/dev/null 2>&1 && command -v cliphist >/dev/null 2>&1; then
    wl-paste --type text --watch cliphist store >/dev/null 2>&1 &
    wl-paste --type image --watch cliphist store >/dev/null 2>&1 &
fi
if command -v awww-daemon >/dev/null 2>&1 && command -v awww >/dev/null 2>&1; then
    awww-daemon >/dev/null 2>&1 &
    # The same native adapter as the Sway keybindings selects the packaged
    # Awtwall before a user-local executable. Never bypass it on login.
    awtwall_launcher="$trial/awtwall.sh"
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
