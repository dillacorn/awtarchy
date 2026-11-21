# Umbriel in Awtarchy

[Umbriel](https://github.com/noctalia-dev/umbriel) is an optional Awtarchy compositor alongside Hyprland (default) and Sway.

## Install and start

Open `awtarchy compositor` and select **Install Umbriel**. Awtarchy installs the supported upstream `umbriel-git` package when needed, uses its native Ly session, and stages a dedicated Quickshell profile. It does not replace another compositor or its configuration.

From a local TTY, type `umbriel` with no arguments to enter the same upstream `start-umbriel` session. The user-local launcher delegates all non-TTY launches and arguments to `/usr/bin/umbriel`, so existing IPC commands retain their meaning. Ly remains optional.

## Managed paths

- `~/.config/umbriel/config.toml` is the Awtarchy-managed native include list.
- `~/.config/umbriel/awtarchy/config.toml` owns Awtarchy's Umbriel keybinds, animations, workspace rules, and window rules.
- `~/.config/umbriel/outputs.toml` and `~/.config/umbriel/workspaces.toml` are **optional, user-owned** machine settings. Awtarchy never creates or overwrites them.
- `~/.config/quickshell/awtarchy-umbriel/` holds the separate Quickshell shell.
- `~/.local/state/awtarchy/umbriel-managed-baseline.json` records managed hashes.

`awtarchy review` and `awtarchy update` include an installed managed Umbriel profile. Upgrades retain old `~/.config/umbriel/awtarchy-trial/` files as a fallback and adopt their checksum baseline. Personalized legacy files are copied only when safe; unknown Umbriel configurations are never silently overwritten. Older `awtarchy/migrated.toml` and `awtarchy/workspace-home` files remain untouched for reference, but are not included, regenerated, or used by normal installation, updates, or repair. A customized root `config.toml` is preserved and requires manual review to drop any historical migration include.

## Display and workspace preferences

Umbriel uses its native display modes, positions, scaling, and dynamic workspace behavior. Awtarchy's default profile creates named workspaces `1` through `10` **on each dynamic output** so its existing numeric-name shortcuts and application routing remain usable without another compositor's configuration. Names are output-local, not a guessed machine-wide workspace home.

For a specific monitor, create `~/.config/umbriel/outputs.toml`, for example:

```toml
[output."DP-1"]
mode = "1920x1080@144"
position = [0, 0]
scale = 1.0
```

To pin a fixed named inventory to that output, create `~/.config/umbriel/workspaces.toml`:

```toml
[output."DP-1"]
workspaces = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]
```

Replace `DP-1` with a connector reported by `umbriel outputs`. Configure the other outputs' inventories explicitly if unique names across displays are needed. Files are merged by Umbriel in include order; they can be absent on a fresh install. Check the full configuration with `umbriel config validate`. Never place a `[keybinds]` override in an output/workspace file unless intentionally changing native bindings.

## Differences

Umbriel has native window animations, multi-GPU support, VRR/tearing options and a distinct workspace/output API. Awtarchy maps the supported Hyprland shortcuts, sound preferences, themes, floating utilities, and Quickshell controls into Umbriel-native equivalents. Incompatible compositor features are documented in [COMPOSITOR_PARITY.md](../COMPOSITOR_PARITY.md).

Output changes made with `wdisplays` do not automatically save Awtarchy TOML workspace rules. Quickshell layer-shell flyouts are anchored to the bar and are not ordinary movable windows. GPU performance, sched-ext activation and sound playback can vary by host.

## Upstream

- [Umbriel source](https://github.com/noctalia-dev/umbriel)
- [Umbriel documentation](https://docs.noctalia.dev/umbriel/)
- [AUR umbriel-git](https://aur.archlinux.org/packages/umbriel-git)
