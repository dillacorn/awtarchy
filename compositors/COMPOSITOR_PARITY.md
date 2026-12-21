# Optional compositor parity inventory
<!-- Installed Sway/Umbriel login MP3 assets live under
     ~/.config/sway/awtarchy/assets and ~/.config/umbriel/awtarchy/assets.
     Legacy compositor-root MP3 files remain supported, not deleted. -->

Authoritative reference: `config/hypr/hyprland.lua`, its
`config/hypr/scripts/` helpers and `config/quickshell/awtarchy/`.
Entries below distinguish implementation from hardware/session confirmation.

| Function | Sway | Umbriel |
| --- | --- | --- |
| Optional session/install | Adapted | Adapted; experimental; reinstall through Remove then Install (personal files preserved) |
| Default/noalt/mouse/vm shortcuts | Native modes, adapted | Native submaps, adapted |
| Alt/Super+Ctrl window resize (arrows/hjkl) | Native 30px width/height shrink-grows in default/noalt modes; runtime verify | Dwindle uses live IPC to move an adjacent divider in the physical arrow direction from either side; floats and other layouts retain ±3% primary/secondary extent; runtime verify |
| btop, Wiremix and wdisplays floating/toggle | Sway IPC; runtime verify | Umbriel IPC; fixed imported-chord collision; runtime verify |
| Super+O dedicated OpenCode toggle | Native IPC move to invoking workspace; close local client only with verified shared-service mode, otherwise scratchpad; ignore tiled clients | Close remote dedicated client and relaunch with native continuation when shared-service mode is verified; otherwise native minimize/restore and move; ignore tiled clients; misrouted launches may require focus-based relocation; runtime verify |
| Per-compositor display editor persistence | `nwg-displays` saves private Sway `outputs` and `workspaces` includes; a one-time Hyprland import transfers only connected display attributes, never workspace mappings or disabled-output policy; runtime verify | `wdisplays` launched by Awtarchy saves changed output fields into a late, user-owned TOML include; guarded first-install cross-WM import ignores disabled-output and workspace policy, gates source VRR on verified Umbriel capability; reload/login runtime verify |
| Bar rotate/flip/autohide shortcuts | Quickshell control IPC; verify | Quickshell control IPC; verify |
| Bar Alt+left drag | Layer-shell; no continuous lift | Layer-shell, visual press feedback; verify |
| Launcher/clipboard/network/Bluetooth resize | Layer-shell, staged | Layer-shell, live; verify |
| Notification Center resize | Layer-shell, staged | Live, fixed edge anchor during drag; verify |
| Reachable local workspaces | Native numbered workspaces | Global named 1–10 plus distinct dot-marked active/occupied native local workspaces; click/scroll/bracket navigation resolves stable identities; inactive empty sentinels remain hidden |
| App workspace assignments (1-10) | Native app_id/XWayland class and title rules aligned with Hyprland, including YouTube Music/Telegram Web; CI contract, runtime verify | Native app_id/title rules aligned with Hyprland, including XWayland `com.github.th_ch.youtube_music` → workspace 5; CI contract, runtime verify |
| Focus on hover | Native Sway policy | Native sloppy focus |
| Tiled-border drag without modifier | Compositor limitation | Compositor limitation |
| Hyprland pointer-only mouse submap | Super drag required | Umbriel-only virtual modifier via wtype; physical integration verification pending |
| Global floating-only preference | Persistent Sway-only preference; native new-window IPC listener while Quickshell is active; runtime verify | User verified working |
| Inline display scale | Native Sway readback and saved per-output scale; runtime verify | Native backend; runtime verify |
| Quickshell DDC brightness | Adapted | User verified working |
| Screen-share guard | No verified application capture exclusions | Native `block_capture` application-window guard; protected Awtarchy XDG flyouts use a separate window rule, not layer-shell exclusion; capture pixels require live acceptance |
| Flyout capture eyes (#383) | Disabled with explicit hover explanation; no verified layer-shell capture exclusion | Functional independent persisted eyes restored on converted XDG flyout windows protected by native `block_capture`; actual screenshot/OBS/portal privacy requires live verification |
| Network VPN private panel (#384) | Generated UI blocks unsupported layer capture; existing helper fails closed | Network layer-shell VPN section stays hidden; dedicated capture-protected XDG private panel uses a fail-closed config/live-rule preflight; direct capture pixel check remains a separate runtime requirement |
| Per-monitor bar/flyout state | Shared Quickshell manager | Shared Quickshell manager |
| AI status indicator/flyout (#68) | Shared read-only status owner and managed terminal lifecycle; Sway layer-shell rendering; runtime verify | Shared read-only status owner and managed terminal lifecycle; protected XDG rendering; capture pixels require live verification |
| Screenshot sounds and login audio | Shared sound/login backend and compositor-specific managed MP3; runtime verify | Shared sound/login backend and compositor-specific managed MP3; runtime verify |
| Bar volume and audio limit | Shared `~/.config/awtarchy/scripts/quickshell_volume.sh` (also used by Hyprland); runtime verify | Same shared helper; runtime verify |
| Qalc calculator | Native Qalc with `autocalc on`, retaining terminal scrollback | Shared Qalc launcher enables `autocalc on` in all calculator bindings; runtime verify |
| Foot terminal utility / smtty | Shared `~/.config/awtarchy/scripts/default_terminal.sh` (avoids Hyprland-only files); runtime verify | Same shared helper; runtime verify |
| sched-ext Quick Settings | Shared trusted scheduler bridge; runtime verify | Shared trusted scheduler bridge; runtime verify |
| Window placement preview tint | Native Sway behavior | `colors.insert_hint` follows selected active border, 50% alpha; runtime verify |
| Personal file/config preservation | Managed checksum; direct native edits retained | Three-way main TOML merge; managed checksum |
| Explicit managed reset | Private config, scripts/assets and shell code restored with backups; separate display/workspace files preserved | Same reset contract; separate display/preferences preserved |

The compositor menu presents **Install Umbriel** when the package is absent
and **Remove Umbriel** only when Hyprland or Sway remains installed. To retry
an incomplete installation, remove Umbriel and then install it again. Removal
keeps personal configurations and shared dependencies; installation stages
missing Awtarchy files and validates the native package-owned session. An
incompatible personalized native config is preserved and may require manual
review. The general config updater still does not adopt an Umbriel
installation with no managed baseline.

Opening the interactive `awtarchy` maintenance menu also checks the
installed Hyprland, Sway and Umbriel managed files offline. For Sway and
Umbriel, an existing, trustworthy compositor checksum manifest, a surviving
byte-verified native config/session launcher, and cached exact stock content
allow **missing files only** to be restored, including native entrypoints and
user-local TTY launchers. A package or leftover Quickshell/audio file alone
does not prove a recoverable managed installation. The cache is recorded by
normal compositor install/update, not downloaded from `main` by the menu.
Unknown, custom, untracked, linked and existing files are preserved. Unsafe
or missing checksums and stock data produce a review/update warning instead
of an improvised repair. Package-owned `/usr/share/wayland-sessions`
entries remain read-only; Ly is not required for a TTY launch. Health repair
does not run for `awtarchy status`, `version`, `help` or unattended
maintenance commands, and never installs packages, uses sudo or probes GPUs.

Screen Share Guard and flyout eyes address different compositor surfaces.
Umbriel documents `block_capture` for normal application `[[window_rule]]`
entries, not for layer-shell surfaces. To restore functional eyes without
claiming unsupported layer-shell protection, Awtarchy now renders its
Umbriel flyouts as XDG windows using the dedicated protected Quickshell
app-id and native first-frame placement. The eye controls persist independently;
when capture is allowed, the backend must follow the explicit public state.
The private VPN view is a separate protected XDG window; its original network
layer-shell section remains unmapped and its preflight fails closed if the
native/effective capture exclusion cannot be verified. These implementation
checks do not prove what pixels a screenshot, OBS recording, or portal stream
will contain on a physical laptop. #383 remains open for that validation.

## Keyboard shortcut parity audit

Audited against `config/hypr/hyprland.lua` on this branch. Native-key
equivalence is separate from tested runtime success. Sway's `outputs` and
`../workspaces` includes can be user-modified. Umbriel's generated
`display.toml` contains only output settings; the native Umbriel profile
owns keybindings and window rules. An initial import may use verified
Hyprland/Sway monitor values, never source keybindings. Existing Umbriel
display state takes priority. These source checks do not prove live behavior.

| Hyprland shortcut family | Sway | Umbriel |
| --- | --- | --- |
| Launcher Alt+P / Super+D (NoAlt: Super+D) | Quickshell, no extra alias | Quickshell, no extra alias |
| Power, clipboard, notifications, theme, browser, terminal, file manager | Adapted Quickshell; ordinary terminal uses shared default-app resolver | Adapted Quickshell; ordinary terminal uses shared default-app resolver |
| Theme selection across compositor relogin | Restores `active-theme-sway` (first-install fallback: `active-theme`); Foot/Micro and Sway Quickshell palette restored before shell start | Restores `active-theme-umbriel` (first-install fallback: `active-theme`); Foot/Micro, Umbriel Quickshell and native border palette restored before shell start |
| Super+Alt+E lockscreen layout editor; Super+Alt+Equal/Minus output brightness | Adapted compositor-local IPC and Sway-aware DDC | Adapted compositor-local IPC and Umbriel-aware DDC |
| Super+W/Shift+W/Ctrl+W/Alt+W wallpaper picker/random variants | Awtwall via packaged-binary preference | Awtwall via packaged-binary preference |
| Window focus/move arrows + hjkl; numbered workspaces, transfers, display moves | Native Sway (including Ctrl+Shift+brackets) | Native Umbriel (including Ctrl+Shift+brackets) |
| Alt/Super+Ctrl window resize; Alt+Y/O/U/I; Super equivalents in noalt | Native shrink/grow 30 px | Divider-direction-aware Dwindle helper; native fractional floating resize |
| Modifier-free tiled edge resize (Hyprland resize_on_border) | Native tiled divider resize differs; unchanged | Native input.tiled_edge_resize enabled by stock policy; personal overrides preserved; physical runtime verification pending |
| Alt+Shift+R / Super+Shift+R flip focused split | `split toggle`; explicit reload moved to Super+Alt+Shift+R | `layout-toggle-split` |
| Alt+R / Super+R Hyprland `swapsplit` | Native swap of two immediate tiled siblings; non-binary and ambiguous cases unchanged | Native directional swap only when exactly two ordinary visible Dwindle tiles prove the split; nested topology not exposed; ambiguous cases unchanged |
| Alt+Tab, floating/fullscreen, scratchpad, pinned, window switching | Native or Sway-only helper, geometry differences | Native or Umbriel helper, geometry differences |
| Default/noalt/mouse/vm modes | Native modes; one global native pointer modifier, Super by stock policy; no simultaneous Alt/Super or Super+Alt modifier parity | Native submaps; mouse mode holds the configured virtual pointer modifier; one native pointer modifier (Alt default, Super alternate modes); no simultaneous Alt/Super or VM Super+Alt pointer parity |
| Media keys | Shared Spotify / YouTube Music / other play-pause priority; native window PID adapter and metadata fallback | Same shared priority and native PID adapter; next/previous remain native playerctl |
| Desktop zoom | No native pointer-following magnification | Native Super+Equal/Minus/Backspace in default/noalt; advanced steps and rigid toggle not ported |
| Super+Alt+Q force kill | Not ported; native kill is graceful close | Native focused-client window-kill (not a pointer picker), no repeat, default/noalt only |
| Color picker, QR scan, GIF capture, debug | Same picker and shared native capture adapter; QR/GIF also in VM; native version/window diagnostics | Same picker and shared native capture adapter; QR/GIF also in VM; native window diagnostics; Super+F12 reserved for game cursor confinement |
| Night light manual temperature | Session-owned Wayland gamma client, 250K adjustments and toggle; no Hyprland schedule import | Same; hardware gamma/HDR support depends on output; no Hyprland schedule import |
| Digital vibrance | Stock Sway has no compositor screen shader | Native screen presets with Hyprland strengths, initially off; personal effects are preserved. Session-local selection; active effects disable direct scanout |
| Additional documented shortcuts | Print screenshot and Super+Alt+Shift+R reload | Print screenshot and game cursor confinement (Super+F12; Super+Alt+F12 in mouse/VM) |
| Hyprland power-menu-fast raw-key submap | Quickshell power menu; exact raw-key sequence unverified | L/H/R/S/O/Z command and rendered-QML keyboard contracts tested offline; actual input focus/runtime unverified |
| Native secure lock and guarded idle suspend | Sway private lock manager and `swayidle` with manual/OBS/Teams and explicit mapped game/visible playing video guards; native Firefox Wayland idle-inhibit env, deferred suspend retry, fail-closed suspend guard that requires a confirmed-off inhibitor verdict and revalidates after the secure lock, timestamped `awtarchy-idle` journal forensics, and input-only four-hour display guard; optional persistent allow-screen-timeout while the idle inhibitor is on, off by default and display-power-off only (runtime verify) | Umbriel private secure lock manager and `swayidle` (3m/4m/9m), native DPMS, Keep Awake/OBS/Teams/logind and explicit mapped game/visible playing video guards; native Firefox Wayland idle-inhibit env, deferred suspend retry, fail-closed suspend guard that requires a confirmed-off inhibitor verdict and revalidates after the secure lock, timestamped `awtarchy-idle` journal forensics, and input-only four-hour display guard; optional persistent allow-screen-timeout while the idle inhibitor is on, off by default and display-power-off only (GPU runtime verify) |
| AI inference sleep guard | Shared suspend-only `ai_activity_guard.py` check in the deferred-suspend chain: active Strata/llama.cpp native work defers, unknown fails closed, Ollama/Basalt explicitly unsupported; display timeout, lock and explicit sleep unaffected; configurable on/off (runtime suspend verify pending) | Same shared guard and suspend-only chain with the same guarantees and limits (runtime suspend verify pending) |
| Initial lock password-feedback display | Focused output captured from Sway IPC before WlSessionLock via the shared staged focus helper (legacy Hyprland path kept as fallback); mask-only feedback routed to that display, safe fallback; runtime verify | Focused output captured from Umbriel IPC before WlSessionLock via the shared staged focus helper (legacy Hyprland path kept as fallback); mask-only feedback routed to that display, safe fallback; runtime verify |

Retired Fuzzel is deliberately excluded from the Sway/Umbriel installer
package lists, setup prerequisites and keybindings. Historical cleanup
and obsolete-package references in the Awtarchy updater remain intentional.
The shared optional-compositor capture adapter uses the same Wayland capture protocols as existing screenshots. QR copies decoded text only; GIF records a selected region, stops on repeat or after ten minutes, and encodes locally. Night light uses a session-scoped transient gamma service; an active service is not proof of a physical gamma ramp change. No personal gamma process or remote service is stopped. Manual color and capture behavior still require physical testing.

Advanced magnification controls, Hyprbars, the Hyprland force-kill pointer picker
and simultaneous mouse modifiers are intentional compositor differences, not
outstanding parity requirements. Preserve native zoom and Umbriel game cursor
confinement. Workspace mixing is retired from managed Hyprland configuration;
installed personal copies remain untouched.

Live validation must still confirm the Quickshell editor, wallpaper, resize
repeats, mode transitions, display-targeted DDC and effective includes.

Before any new compositor release, audit all Hyprland-generated bindings,
include order, UI controls and compositor-specific limitations per `AGENTS.md`.
Umbriel's native entrypoint loads the generated theme fallback before the
editable main config, then display, capture, floating and game cursor rules,
and optionally user-owned display settings. Native color values in the main
config take precedence; the remaining theme colors are UI-owned. Both native
profiles expose cursor ownership; Sway also exposes border color ownership.
The ordinary display timeout (stock 4 minutes) is editable from Quick Settings → Awtarchy on all three compositors. Presets, custom minutes and Never update only the active profile's native display-off listener. The four-hour protected safety timer remains independent; explicit native configurations that are not recognized are preserved. Idle timeout configuration remains editable in each profile's scripts/swayidle.conf. The
retired `migrated.toml` is **not** loaded as a general configuration fragment;
only guarded first-install display data may be staged. Native Awtarchy
shortcuts remain authoritative and cannot be replaced by imported bindings.
