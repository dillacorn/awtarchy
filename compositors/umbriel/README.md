# Umbriel in Awtarchy

[Umbriel](https://github.com/noctalia-dev/umbriel) is one of Awtarchy's three maintained compositors: **Umbriel, Sway, and Hyprland**.

## Install and start

Open `awtarchy compositor` and select **Install Umbriel**. Awtarchy installs the official Arch Extra packages `umbriel` and `xdg-desktop-portal-umbriel` when needed, uses its native Ly session, and stages a dedicated Quickshell profile. It does not replace another compositor or its configuration.

Existing Awtarchy-managed Umbriel installations using the AUR Git packages migrate both packages during an approved interactive update. When updating from Umbriel, save your work, approve the migration, then log out and back in and repeat the update to finish. Other running Umbriel sessions must be closed first. Awtarchy automatically approves the two Git package replacements; review the normal full system upgrade and any unrelated recovery prompts. Do not uninstall the old packages first. Personal configuration is retained.

For an incomplete installation, if Hyprland or Sway is also installed, use
**Remove Umbriel** and then **Install Umbriel**. Removal keeps personal Umbriel
files and shared dependencies; installation restores missing managed files and
validates session setup. Incompatible personalized configurations are preserved
and may need manual review. There is no separate repair menu action.

From a local TTY, type `umbriel` with no arguments to enter the same upstream `start-umbriel` session. The user-local launcher delegates all non-TTY launches and arguments to `/usr/bin/umbriel`, so existing IPC commands retain their meaning. Ly remains optional.

For native mouse curves, hardware DPI/rotation and Proton launch options, see the [Libinput / Maccel Manager](../../UPDATING.md#libinput--maccel-manager). Umbriel supports converted custom curves through `awtarchy mouse`.

## Managed paths

- `~/.config/umbriel/config.toml` includes the native fragments in `~/.config/umbriel/awtarchy/config/`; Umbriel-only helpers live in `awtarchy/scripts/` and static files in `awtarchy/assets/`. Old managed root files are retained on migration.
- `~/.config/quickshell/awtarchy-umbriel/` holds the separate Quickshell shell.
- `~/.local/state/awtarchy/umbriel-managed-baseline.json` records managed hashes.

### Config map

| Setting | Where to edit |
| --- | --- |
| Native keybindings, submaps, layout, window rules and animations | `~/.config/umbriel/awtarchy/config/config.toml` |
| Guarded initial display-only import | `~/.config/umbriel/awtarchy/config/display.toml` (preserved once created) |
| Saved `wdisplays` changes | `~/.config/umbriel/awtarchy/config/display-settings.toml` (user-owned; optional late include) |
| Native colors and cursor | `~/.config/umbriel/awtarchy/config/config.toml` |
| Generated theme fallback (theme picker-owned) | `~/.config/umbriel/awtarchy/config/theme.toml` |
| Idle timeout policy | `~/.config/umbriel/awtarchy/scripts/swayidle.conf` |
| Quickshell layout | Shared Awtarchy Quickshell state, not a source compositor config |

`~/.config/umbriel/config.toml` is the native entrypoint. The installed
`awtarchy/config/`, `awtarchy/scripts/`, and `awtarchy/assets/` directories
hold native includes, executable adapters, and static assets, respectively.
Upgrades preserve historical flat files for customized entrypoints.

Only the initial installation with no existing Umbriel display state can
read another compositor's verified connected modes, positions and compatible
transforms. Source-compositor disabled outputs, workspace assignments, input,
shortcuts and window rules are never copied. Fractional scale remains
Umbriel-owned (default 1.0 unless verified live); source VRR preferences are
used only when Umbriel confirms support for that physical output. Duplicate
Hyprland output declarations or ambiguous saved layouts fall back to native
safe defaults. An existing `display.toml`, older imported profile or user-owned
`display-settings.toml` is retained through managed updates, not reimported.

`awtarchy review` and `awtarchy update` include an installed managed Umbriel profile. Upgrades preserve older Umbriel profiles as a fallback and adopt their checksum baseline. Personalized legacy files are copied only when safe; unknown Umbriel configurations are never silently overwritten.

## Zoom and picture-in-picture

Super+= and Super+- magnify the output under the pointer using native zoom actions; Super+Backspace resets it. These bindings also work in noalt mode. Umbriel uses its native zoom step rather than Hyprland's configurable increments.

Browser Picture-in-Picture windows float at 25% of the usable output size and open pinned near the bottom-right.

## Native mouse modifier

Edit the existing [general] section in `~/.config/umbriel/awtarchy/config/config.toml`:

```toml
mod_key = "Alt" # Awtarchy default mode
# mod_key = "Super" # Awtarchy alternate modes
```

Both values are native settings (one is commented). Edit either value;
mode switching changes only the comment prefixes. Explicit keyboard bindings
are independent. To use one modifier in every mode, replace both marked
lines with a single ordinary `mod_key = "Super"` or another supported value.
Mode restoration removes an existing runtime override of general.mod_key
rather than masking the config with another override. Other overrides are
untouched. Invalid configurations or failed reloads stop the transition.

Mouse mode uses the Umbriel-only `wtype` dependency to hold the selected
native pointer modifier via an empty input pipe. No text is injected. The
helper exists only while the mouse submap is active, waits on native events
without polling, and closes the virtual keyboard on mode exit or compositor
disconnect. The managed lock exits mouse mode before locking. Keyboard input
can inherit the held modifier while mouse mode is enabled; turn the mode off
before normal typing. Supported virtual modifiers are Super, Alt, Ctrl, Shift
and AltGr (including their supported aliases). Unsupported values fail closed.
Use the mouse icon or Super+Alt+M to leave mouse mode. Managed Umbriel
install/update ensures `wtype`; it is not a Hyprland or Sway dependency.

## Appearance ownership

The generated theme include loads before the main native profile. Set native
`[colors]` or `[colors.border]` values directly in the main profile to override
only those colors. The theme picker continues to manage the remaining colors.
For native cursor control, change the cursor ownership comment to `native` and
edit `[input.cursor]` directly. Use `umbriel config unset input.cursor.theme`
once if a previous Quick Settings cursor override is active; the next login
honors the native ownership choice. The cursor variant controls are inactive
while native owns the cursor theme.

Super+A temporarily overrides `animation.enabled`; use
`umbriel config unset animation.enabled` to restore the file value without
logging out. The opt-in Disable Num Lock at session start UI setting also uses
an explicit runtime override; turn it off and relogin or unset only
`input.keyboard.numlock_toggle` to restore the native Num Lock setting.

## Differences

Umbriel has native window animations, multi-GPU support, VRR/tearing options and a distinct workspace/output API. Awtarchy maps the supported Hyprland shortcuts, sound preferences, themes, floating utilities, and Quickshell controls into Umbriel-native equivalents. Incompatible compositor features are documented in [COMPOSITOR_PARITY.md](../COMPOSITOR_PARITY.md).

When launched through **Super+Ctrl+M**, `wdisplays` now saves successfully applied output changes on normal close into `awtarchy/config/display-settings.toml`, without rewriting workspace rules or other compositor settings. The native config loads this user-owned file after the initial display profile. Changes made using an independently launched `wdisplays` process are temporary unless explicitly saved with `python3 ~/.config/umbriel/awtarchy/scripts/display-settings.py save`. If you customized the native Umbriel config, include the optional display file yourself; Awtarchy will not overwrite that config. Disconnected monitors, custom saved files, and configuration validation failures are protected. The shared Quickshell bar also exposes a read-only AI status flyout. Umbriel renders it through the existing protected XDG Quickshell path with the dedicated app ID and native window rules; actual screenshot, OBS and portal pixel exclusion still requires physical verification. Other Quickshell flyouts remain anchored to the bar and are not ordinary movable windows. GPU performance, sched-ext activation and sound playback can vary by host.

## WireGuard and privacy

Sway and Umbriel stage the shared WireGuard backend at
`~/.config/awtarchy/scripts/quickshell_wireguard.sh` for the existing
`~/vpn/*.conf` / `wg-quick` profile workflow. Umbriel's normal Quickshell
network flyout remains capture-visible because it is a layer-shell surface;
its original layer-shell VPN section remains *permanently unmapped*. The VPN
shield instead opens a dedicated Quickshell `FloatingWindow` with pinned app ID
`awtarchy-umbriel-quickshell`. A native Umbriel `block_capture = true`
window rule protects that **XDG toplevel**, not the Network layer. Before any
VPN profile is rendered, the privacy gate verifies the rule and generated
Quickshell app ID, then requires a successful compositor configuration reload.
Missing or invalid protection leaves the private window closed with an
explanation. This requires on-device screenshot/OBS verification before the
protected VPN window can be treated as runtime-confirmed.

The separate `awtarchy-vpn-editor` Foot window has its own capture rule.
Umbriel renders the editable Awtarchy flyouts, including **Awtarchy AI**, as
protected XDG toplevels. Their eye controls remain independent, and actual
screenshot, OBS and portal pixel exclusion must be verified on the physical
host. Sway keeps its VPN layer-shell panel disabled.

## Lock, power and idle

The **Super+P** Power Menu uses six keyboard actions: **L** locks, **H** hibernates, **R** reboots, **S** shuts down, **O** logs out, and **Z** suspends. The Lock, Hibernate and Suspend actions use the private Umbriel `lock.sh` and `lock-manager.sh` scripts, which require confirmed Quickshell `WlSessionLock.secure` before sleep; there is no insecure fallback. Reboot and Shutdown retain systemd commands, while Logout calls Umbriel's native `session-quit skip-confirmation` IPC rather than depending on `XDG_SESSION_ID`. A failure to acquire a secure lock must refuse sleeping.

In Quick Settings → Awtarchy, choose **Display timeout** from the presets or
enter a custom duration in minutes. The setting edits only this profile's
native display-off listener; the other idle timers are unchanged. **Never**
disables the ordinary display-off listener, not the independent four-hour
protected-session safeguard. The Keep Awake display allowance remains a
separate preference, off by default. Unrecognized or customized listener
syntax is left for native editing.

Edit the timeout values directly in `~/.config/umbriel/awtarchy/scripts/swayidle.conf`.
After editing, run `python3 ~/.config/umbriel/awtarchy/scripts/idle-manager.py start`
in the active Umbriel session or relogin; the manager replaces only its own changed policy.
Umbriel runs one supervised `swayidle` instance per Wayland session. Its default policy is to lock at **3 minutes**, turn displays off at **4 minutes**, and request suspend at **9 minutes**; resume turns displays back on using native Umbriel DPMS IPC. Automatic idle actions honor Wayland idle inhibition, Awtarchy's manual Keep Awake setting, active OBS output, Teams for Linux inhibitors, and normal logind sleep inhibitors. The idle-eye hover card adds a persistent **Allow screen timeout while idle inhibitor is on** option, off by default. While Keep Awake or Always Awake is active and that option is enabled, the display power-off timeout keeps operating at its normal time — after the verified secure lock — while the automatic lock and suspend actions stay deferred and active OBS/Teams/game/video protection still applies. The system stays awake for background work; this option never changes the suspend policy. An explicit Power Menu Suspend is a user-initiated action and follows the existing Awtarchy manual-suspend policy. Runtime lock authentication and GPU suspend/resume must be tested on the physical host.

## Upstream

- [Umbriel source](https://github.com/noctalia-dev/umbriel)
- [Umbriel documentation](https://docs.noctalia.dev/umbriel/)
- [Arch Extra: Umbriel](https://archlinux.org/packages/extra/x86_64/umbriel/)
- [Arch Extra: Umbriel portal](https://archlinux.org/packages/extra/x86_64/xdg-desktop-portal-umbriel/)

## Game Cursor Lock

Disabled by default for managed Umbriel profiles. The selected state is stored in `~/.config/umbriel/awtarchy/config/game-cursor-rules.toml` and persists across logins and updates. Updates migrate the previous unmodified enabled default to Off; an earlier explicit On selection identical to that old default cannot be distinguished from it. Native window rules confine recognized focused games, including Gamescope, Steam numeric application IDs and windows reporting game content. Dialogs and arbitrary Wine executable names are excluded. Focus/workspace shortcuts still release compositor confinement. Quick Settings (Window Behavior section) or Super+F12 (Super+Alt+F12 in mouse/VM modes) toggles the same saved preference; press again to restore. Disabling removes only Awtarchy's game rules, not pointer locks requested by games or separate personal rules. Some games do not advertise a recognized identity; they keep native pointer behavior. No animation settings are changed.
