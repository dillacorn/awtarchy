# Awtarchy compositor script layout

This is an **incremental**, preservation-first transition (#354, #355).
The existing Hyprland and optional-compositor helper paths remain supported
while source paths, installed baselines, and Quickshell integrations move.

| Responsibility | Installed location |
| --- | --- |
| Compositor-neutral scripts | `~/.config/awtarchy/scripts/` |
| Shared default-app launcher | `~/.config/awtarchy/scripts/default_applications.py` |
| Shared default-app preferences | `~/.config/awtarchy/default-applications.json` (user-owned) |
| Hyprland-native IPC / window actions | `~/.config/hypr/scripts/` |
| Sway-native IPC / windows / display helper | `~/.config/sway/awtarchy-trial/` (legacy path until #354) |
| Umbriel-native IPC / windows / display helper | `~/.config/umbriel/awtarchy/` |
| Shared Quickshell bar/flyout preferences | `~/.cache/awtarchy/quickshell-state.json` or XDG_CACHE_HOME equivalent |

Only truly compositor-neutral helpers belong in the shared directory.
Native commands must use the active compositor's IPC and fail visibly
when that session is unavailable. Do not copy another compositor's
keybindings, window rules, animations or input settings.

**Compatibility:** `~/.config/hypr/scripts/default_applications.py`
remains as an existing legacy entrypoint for personalized scripts.
New built-in callers use the shared path; normal updates preserve
customized files and do not reset stored preferences. Broader `config`,
`scripts`, and `assets` directory moves are tracked separately in #354.
