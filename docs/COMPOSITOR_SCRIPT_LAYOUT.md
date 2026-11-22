# Awtarchy compositor script layout

This is an **incremental**, preservation-first transition (#354, #355).
The existing Hyprland and optional-compositor helper paths remain supported
while source paths, installed baselines, and Quickshell integrations move.

| Responsibility | Installed location |
| --- | --- |
| Compositor-neutral scripts | `~/.config/awtarchy/scripts/` |
| Shared default-app launcher | `~/.config/awtarchy/scripts/default_applications.py` |
| Shared screenshot/login sound preferences and playback | `~/.config/awtarchy/scripts/screenshot_sound.sh` |
| One-shot video activity guard for Umbriel/Sway | `~/.config/awtarchy/scripts/video_activity.py` |
| Shared default-app preferences | `~/.config/awtarchy/default-applications.json` (user-owned) |
| Hyprland-native IPC / window actions | `~/.config/hypr/scripts/` |
| Sway-native IPC / windows / display helper | `~/.config/sway/awtarchy-trial/` (legacy path until #354) |
| Umbriel-native IPC / windows / display helper | `~/.config/umbriel/awtarchy/` |
| Shared Quickshell bar/flyout preferences | `~/.cache/awtarchy/quickshell-state.json` or XDG_CACHE_HOME equivalent |

Only truly compositor-neutral helpers belong in the shared directory.
The historical `hypr/scripts/screenshot_sound.sh`, Sway and Umbriel
private screenshot-sound entrypoints are compatibility dispatchers to the
single shared implementation. They preserve existing capture/Quick Settings
paths while installed source and state live under Awtarchy's shared tree.
Personalized old entrypoints remain protected by managed update baselines.

The video activity guard is a single, read-only Python helper. At an automatic
idle timeout it tests playing MPRIS video against currently visible native
Umbriel or Sway windows, including XWayland, to avoid treating paused, hidden,
or music-only playback as an unlimited wake lock. Hyprland retains its own
Hyprland-native media guard. This does not alter manual locking, portals,
or install a polling daemon.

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
native IPC scripts. Broader `config`, `scripts`, and `assets` directory
moves remain tracked separately in #354.
