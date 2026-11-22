# Umbriel in Awtarchy

[Umbriel](https://github.com/noctalia-dev/umbriel) is one of Awtarchy's three maintained compositors: **Umbriel, Sway, and Hyprland**. The project has no preferred default compositor.

## Install and start

Open `awtarchy compositor` and select **Install Umbriel**. Awtarchy installs the supported upstream `umbriel-git` package when needed, uses its native Ly session, and stages a dedicated Quickshell profile. It does not replace another compositor or its configuration.

For an incomplete installation, if Hyprland or Sway is also installed, use
**Remove Umbriel** and then **Install Umbriel**. Removal keeps personal Umbriel
files and shared dependencies; installation restores missing managed files and
validates session setup. Incompatible personalized configurations are preserved
and may need manual review. There is no separate repair menu action.

From a local TTY, type `umbriel` with no arguments to enter the same upstream `start-umbriel` session. The user-local launcher delegates all non-TTY launches and arguments to `/usr/bin/umbriel`, so existing IPC commands retain their meaning. Ly remains optional.

## Managed paths

- `~/.config/umbriel/config.toml` includes the native Awtarchy Umbriel profile, its independent `awtarchy/display.toml` and separate theme/window-rule includes.
- `~/.config/quickshell/awtarchy-umbriel/` holds the separate Quickshell shell.
- `~/.local/state/awtarchy/umbriel-managed-baseline.json` records managed hashes.

### Config map

| Setting | Where to edit |
| --- | --- |
| Native keybindings, submaps, layout, window rules and animations | `~/.config/umbriel/awtarchy/config.toml` |
| Umbriel display profile | `~/.config/umbriel/awtarchy/display.toml` (one-time guarded initial import; existing saved state wins) |
| Saved `wdisplays` changes | `~/.config/umbriel/awtarchy/display-settings.toml` (user-owned; optional late include) |
| Border and appearance theme | `~/.config/umbriel/awtarchy/theme.toml` |
| Quickshell layout | Shared Awtarchy Quickshell state, not a source compositor config |

`~/.config/umbriel/config.toml` is the native entrypoint. The future
`config/scripts/assets` reorganization is tracked in #354; this change
only makes the current configuration easier to navigate.

`awtarchy review` and `awtarchy update` include an installed managed Umbriel profile. Upgrades retain old `~/.config/umbriel/awtarchy-trial/` files as a fallback and adopt their checksum baseline. Personalized legacy files are copied only when safe; unknown Umbriel configurations are never silently overwritten.

The older `awtarchy/migrated.toml` may contain imported keybindings and window rules. It is preserved as historical data, **not** loaded as a live include. Only its compatible `[output]` values are eligible for guarded extraction into the new display profile. Hyprland/Sway keybindings, window rules, input and appearance are never imported; native Umbriel settings remain authoritative.

## Differences

Umbriel has native window animations, multi-GPU support, VRR/tearing options and a distinct workspace/output API. Awtarchy maps the supported Hyprland shortcuts, sound preferences, themes, floating utilities, and Quickshell controls into Umbriel-native equivalents. Incompatible compositor features are documented in [COMPOSITOR_PARITY.md](../COMPOSITOR_PARITY.md).

When launched through **Super+Ctrl+M**, `wdisplays` now saves successfully applied output changes on normal close into `awtarchy/display-settings.toml`, without rewriting workspace rules or other compositor settings. The native config loads this user-owned file after the initial display profile. Changes made using an independently launched `wdisplays` process are temporary unless explicitly saved with `python3 ~/.config/umbriel/awtarchy/display-settings.py save`. If you customized the native Umbriel config, include the optional display file yourself; Awtarchy will not overwrite that config. Disconnected monitors, custom saved files, and configuration validation failures are protected. Quickshell layer-shell flyouts are anchored to the bar and are not ordinary movable windows. GPU performance, sched-ext activation and sound playback can vary by host.

## Lock, power and idle

The **Super+P** Power Menu uses six keyboard actions: **L** locks, **H** hibernates, **R** reboots, **S** shuts down, **O** logs out, and **Z** suspends. The Lock, Hibernate and Suspend actions use the private Umbriel `lock.sh` and `lock-manager.sh` scripts, which require confirmed Quickshell `WlSessionLock.secure` before sleep; there is no insecure fallback. Reboot and Shutdown retain systemd commands, while Logout calls Umbriel's native `session-quit skip-confirmation` IPC rather than depending on `XDG_SESSION_ID`. A failure to acquire a secure lock must refuse sleeping.

Umbriel runs one supervised `swayidle` instance per Wayland session. Its default policy is to lock at **3 minutes**, turn displays off at **4 minutes**, and request suspend at **9 minutes**; resume turns displays back on using native Umbriel DPMS IPC. Automatic idle actions honor Wayland idle inhibition, Awtarchy's manual Keep Awake setting, active OBS output, Teams for Linux inhibitors, and normal logind sleep inhibitors. An explicit Power Menu Suspend is a user-initiated action and follows the existing Awtarchy manual-suspend policy. Runtime lock authentication and GPU suspend/resume must be tested on the physical host.

## Upstream

- [Umbriel source](https://github.com/noctalia-dev/umbriel)
- [Umbriel documentation](https://docs.noctalia.dev/umbriel/)
- [AUR umbriel-git](https://aur.archlinux.org/packages/umbriel-git)
