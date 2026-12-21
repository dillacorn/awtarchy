# Awtarchy compositor script layout

This is an **incremental**, preservation-first transition (#354, #355).
The existing Hyprland and optional-compositor helper paths remain supported
while source paths, installed baselines, and Quickshell integrations move.

| Responsibility | Installed location |
| --- | --- |
| Compositor-neutral scripts | `~/.config/awtarchy/scripts/` |
| Shared default-app launcher | `~/.config/awtarchy/scripts/default_applications.py` |
| Shared screenshot/login sound preferences and playback | `~/.config/awtarchy/scripts/screenshot_sound.sh` |
| Shared Sway/Umbriel login-sound playback | `~/.config/awtarchy/scripts/login_sound.sh` |
| Shared default terminal launcher | `~/.config/awtarchy/scripts/default_terminal.sh` |
| Shared media play/pause priority | `~/.config/awtarchy/scripts/play_pause.sh` |
| Shared audio volume and output limit | `~/.config/awtarchy/scripts/quickshell_volume.sh` |
| Shared Awtwall wallpaper bridge | `~/.config/awtarchy/scripts/awtwall.sh` |
| Shared Sway/Umbriel WireGuard backend (Hyprland keeps its native entrypoint) | `~/.config/awtarchy/scripts/quickshell_wireguard.sh` |
| Shared live Foot terminal recoloring | `~/.config/awtarchy/scripts/foot_theme_live.py` |
| Compositor-aware theme restoration | `~/.config/awtarchy/scripts/quickshell_theme_restore.sh` |
| Shared Quickshell application state implementation | `~/.config/awtarchy/scripts/quickshell_application_state.sh` |
| Shared Keep Awake / Always Awake inhibitor backend | `~/.config/awtarchy/scripts/idle_inhibitor_global.sh` |
| Shared CPU/system temperatures and memory topology | `~/.config/awtarchy/scripts/{cpu_temp.sh,system_temperatures.sh,memory_topology.sh}` |
| Shared battery health and Battery Care telemetry | `~/.config/awtarchy/scripts/{quickshell_battery_health.sh,quickshell_battery_care.sh}` |
| Shared OBS output idle guard for Sway/Umbriel | `~/.config/awtarchy/scripts/obs_output_active.sh` |
| Shared secure-lock focused-output helper for Sway/Umbriel lock managers | `~/.config/awtarchy/scripts/quickshell_lock_focus_monitor.sh` |
| Awtarchy Tips TUI (provisioned for Sway/Umbriel from the Hyprland source) | `~/.config/awtarchy/scripts/awtarchy-tips-tui.sh` |
| Shared default-app preferences | `~/.config/awtarchy/default-applications.json` (user-owned) |
| Hyprland-native IPC / window actions | `~/.config/hypr/scripts/` |
| Sway-native config / helpers / static assets | `~/.config/sway/awtarchy/{config,scripts,assets}/` |
| Umbriel-native config / helpers / static assets | `~/.config/umbriel/awtarchy/{config,scripts,assets}/` |
| Shared Quickshell bar/flyout preferences | `~/.cache/awtarchy/quickshell-state.json` or XDG_CACHE_HOME equivalent |

Only truly compositor-neutral helpers belong in the shared directory.
Quickshell reads the shared telemetry paths for CPU/system temperatures,
memory topology, battery health, and Battery Care on every compositor.
Native Sway and Umbriel installers supply these from the same source, even
when Hyprland configuration is absent. Historical Hyprland copies remain
intact for personalized scripts and existing callers.
The historical `hypr/scripts/screenshot_sound.sh`, Sway and Umbriel
private screenshot-sound entrypoints are compatibility dispatchers to the
single shared implementation. The historical
`~/.config/hypr/scripts/foot_theme_live.py` remains a Python-compatible
adapter; all three compositor theme backends now call the shared Foot helper
so Sway-only and Umbriel-only installs do not rely on a Hyprland copy.
The compositor-aware theme restoration implementation is also shared, with
its old `hypr/scripts/quickshell_theme_restore.sh` retained as a compatibility
adapter. Login paths and live-update palette restoration call the shared
implementation directly. No compositor-specific theme preferences are merged. They preserve existing capture/Quick Settings
paths while installed source and state live under Awtarchy's shared tree.
Sway and Umbriel use private `application-state.sh` wrappers with the exact
compositor shell manager path, calling the one shared Quickshell state backend.
The original Hyprland state entrypoint remains installed and unchanged for
compatibility. Personal edits to compositor wrappers and shared destinations
remain protected by managed update baselines.
The bar's `SystemState.qml`, Sway/Umbriel idle guards and Hyprland's
idle-triggered bar-hiding action use the same shared idle inhibitor backend.
Hyprland's login sound reads the shared screenshot-sound preferences, and its
update notifications launch through the shared Foot helper. These active
callers do not require the old Hyprland duplicates; historical Hyprland
script entrypoints remain installed for existing user customizations.

Firefox's Umbriel/Sway wake-lock selection is a **native compositor/session environment** rule,
not a shared polling script. `MOZ_WAKE_LOCK_TYPE=WaylandIdleInhibit` forces
Firefox's Wayland idle-inhibit protocol instead of a portal backend that may
report success without inhibiting idle. Umbriel sets it in native TOML's
`[environment]` section **before its compositor spawns apps**. Both
compositor sessions import it into their app and D-Bus/systemd environments. Restart the compositor
session and every Firefox instance to test it. This keeps the native idle
timer lifecycle: playing video inhibits; paused video releases the inhibitor.
Hyprland's existing video guard remains unchanged.

Native commands must use the active compositor's IPC and fail visibly
when that session is unavailable. Do not copy another compositor's
keybindings, window rules, animations or input settings.

**Legacy duplicate cleanup:** The old
`~/.config/hypr/scripts/default_applications.py` source is retired. After
a successful accepted config update, Awtarchy deletes its installed copy
**only** when it is byte-identical to both the installed shared helper
and the verified update checkout source, owned by
the invoking user, not a symlink, and no known live desktop configuration
still references the old path. Modified copies, links and referenced copies
remain user-owned; no preference JSON is deleted. No cleanup occurs on
review, a rejected update or a rollback. This does not touch Hyprland
native IPC scripts. The Sway and Umbriel native directories are already organized; #354 also
audits installed callers and migrations to remove stale active paths without
deleting historic personalized files.
