# AGENTS.md

Guidance for AI coding agents and LLMs working in the Awtarchy repository.

This file describes project-specific architecture, invariants, workflows, and validation expectations. It is intentionally separate from any user's general LLM personality or custom instructions.

## Core rule

Inspect the current repository before acting.

Awtarchy changes quickly. Current code, tests, CI, Git state, and the exact requested branch/tag/release take precedence over remembered architecture, old conversations, old release behavior, or assumptions based on similar projects.

If this file conflicts with the current implementation, verify the implementation and update this file as part of the relevant work when appropriate.

## Merge and release authorization

Apply the user's authorization to the requested operation and work. The maintainer now requires one explicit **final** approval before each new merge/release delivery, even when earlier conversation granted broad permission to proceed when checks look good.

**Final approval checkpoint (maintainer decision, 2026-11-22):** Finish scoped fixes and validation on a testing branch, verify the live issue/PR release-readiness gate (normally only #229 and #295 may remain open; v4.4.0 had a historical one-time exception, and any proposed v4.4.1 exception requires separate exact-version approval), and present unresolved runtime risks. Before merging for publication or enabling any release publisher, ask one brief version-specific question, for example: **"v4.4.0 is ready. Approve merge and release?"** Stop until the maintainer explicitly approves. A previous open-ended instruction to release "if everything looks good" is not final approval for a new candidate. Avoid repeatedly asking while work is incomplete; ask only once the candidate is genuinely ready.

- **Implementation is not publication.** A request to investigate, fix, revise, implement, or test permits that scoped work and appropriate feature branches/pull requests; it does not by itself authorize merging to the default branch, creating a tag, or publishing a release.
- **Awtarchy release terminology:** When the maintainer asks for a "minor release" without specifying a version, treat that as a small patch release: increment only the last numeric component by 1 (for example, `v4.3.1` to `v4.3.2`). Do **not** interpret "minor" as a SemVer middle-component bump unless the maintainer explicitly specifies that version.
- **Delivery instructions and final checkpoint.** An explicit, version-specific response to the final approval question authorizes that exact merge and release. A broad earlier instruction to proceed "if everything looks good" permits preparation and validation, not publication. For unrelated direct-main requests, follow the exact authorized target without interpreting that as release approval.
- **Candidate changes require renewed approval.** If a version, scope, release target, or required issue/PR completion state changes after the final approval, stop and re-present the final candidate. Generic encouragement such as "continue", "working" or "looks good" never substitutes for this maintainer's explicit approval to publish.
- **Honor pauses and cancellations.** "Wait", "hold off", or similar pauses publication until the user signals resumption; cancellation or an explicit "do not release" withdraws that permission. If the requested release's scope, target, or version changes materially, seek fresh authorization before publication.
- **Authorization is single-use, not a standing mandate.** Once the authorized merge or release is completed, its approval is consumed. A follow-up correction after publication requires new approval to merge or publish, even if it relates to the same feature. Generic praise such as "perfect" or "that works" does not authorize a *new* merge or release.
- **Testing is not a mandatory user checkpoint.** The user may authorize a merge/release without manual runtime testing. Perform available automated checks when practical, distinguish CI/static checks from actual runtime testing, and disclose any important unverified behavior. Do not block solely for missing user testing when the user explicitly chooses to proceed; disclose substantive test failures rather than silently treating them as success.
- **Publishing workflows are publication actions.** Do not create or trigger a one-use release bridge, automatic publisher, tag, GitHub Release, or other distribution publication without an active authorization for that particular publication. Drafting notes, choosing a candidate version, and preparing a normal feature PR do not by themselves require release approval.
- **When no delivery approval exists, stop before delivery.** Leave implementation on the requested branch or a normal review branch/PR and report what is awaiting authorization. Preserve existing repository-specific validation, tagging, security, and release-note requirements when proceeding with an authorized operation.

### Version-specific v4.4.0 deferral (maintainer direction, 2026-11-22)

The maintainer elected to publish v4.4.0 after live validation of the final
Quick Settings reset fix and to plan remaining **unresolved** issues for v4.4.1.
This is a *single-release exception*, not a general weakening of the strict
release gate. Only v4.4.0's publisher may call
`tests/release-tools/check-release-readiness.py --version v4.4.0`, which allows
the exact issue IDs #347, #348, #349, #352, #354, #355, #383, #384, #386,
#389, #396 and #397 to remain open as the v4.4.1 backlog. The script must
still fail for every other open issue and **every** open PR, including drafts.
Calls without the version flag, and any later release such as v4.4.1, retain
the original #229/#295-only exceptions.

These deferred issues are **not fixed** by being permitted through the gate.
Record and disclose their unresolved state in v4.4.0 release notes. Do not
close/reopen them temporarily to game the gate, and do not present their
acceptance tests as runtime verified without evidence. Any change to the
deferral list, publisher, or proposed release target is a new candidate that
requires renewed final approval under the checkpoint above. Retire the
version-specific publishing workflow after successful publication.

### Conditional v4.4.1 release proposal (requires explicit final approval)

The v4.4.1 preparation branch proposes a **single-release-only** exception for
open issues #383 (physical Umbriel capture-pixel testing), #386 (reported,
unreproduced HDR switching on gaming hardware) and #397 (upstream portal
requester-relative OBS picker placement). They are **not fixed** merely
because an exact-version release gate can defer them. The maintained
implementation/regression issues #347, #348, #349, #352, #354 and #355
were independently reviewed and closed as source/CI-validated, with any
unperformed physical Sway/runtime tests expressly disclosed on their issues.

This is not advance permission to ship. The candidate must be reviewed,
validated, and explicitly approved for **v4.4.1** by the maintainer before
merging or creating/enabling a release publisher. The proposed
`tests/release-tools/check-release-readiness.py --version v4.4.1` accepts only
those three specified issues plus the existing #229/#295 exceptions. Every
other open issue and **every** open PR (including draft PR #417) still blocks.
Calls without a version, or for any version without its own named
approval, keep the original #229/#295-only gate. Recheck live status
immediately before writing a release.

Release notes must plainly state that a native capture rule's existence does
not prove screenshot/OBS/portal pixel exclusion; an Umbriel runtime result
must not be invented. Do not close deferred issues, imply HDR was diagnosed,
or route all portal pickers to workspace 10. Require fresh final approval if
the candidate's version, issue set, privacy claims or publisher scope changes.

### Proposed v4.4.2 one-release Yazi customization patch

The v4.4.1 release was published with #383, #386 and #397 still open. The
Yazi starter patch proposed as v4.4.2 does **not** diagnose or fix those
issues. Its proposed `--version v4.4.2` release gate permits only those
three IDs plus the historical #229/#295 exemptions; every other open
issue or PR blocks publication. The exception applies **only** to
v4.4.2. Neither the patch nor its release gate closes any open issue.

Before merging the release-preparation PR or enabling the v4.4.2
publisher, verify the candidate and ask for the maintainer's explicit
**final v4.4.2 approval** under the release checkpoint. The WGDot
v4.9.0 release is separate and does not authorize this publication.
Do not claim an HDR fix, live screenshot recording verification, or
a requester-aware portal fix.

### Approved v4.4.3 one-release deferral

The maintainer confirmed laptop runtime testing of PR #420 and explicitly
approved merging and publishing v4.4.3 with only upstream-dependent #397
remaining open beyond historical exemptions #229/#295. The exact-version
gate must reject every other open issue and every open PR. No later release
inherits this exception. The affected CachyOS machine has not yet confirmed
the flyout fix. Do not claim requester-aware portal placement is fixed.

### Approved v4.4.4 one-release deferral

The maintainer explicitly approved v4.4.4 restoring native per-window
floating controls in all three compositors, with #397 remaining open
beyond historical exemptions #229/#295. Global Floating Windows mode
remains owned by Quick Settings. Preserve the v4.4.3 Umbriel flyout
fixes. The v4.4.4-only gate rejects every other open issue and all open
PRs; no future release inherits this exception. Full candidate and main
CI must pass before delivery; physical runtime retesting of the restored
shortcuts is not yet recorded.

### Approved v4.4.5 one-release deferral

The maintainer confirmed the laptop's direct Umbriel customization survived
the three-way update in PR #422 (gap 12 and personal comment retained,
upstream documentation present, merged status, native config validation
passed) and explicitly approved v4.4.5 with upstream-dependent #397 deferred.
The exact-version gate still rejects every other non-exempt issue and every
open PR. This does not authorize any future release or close #397.
Physical confirmation of launcher geometry and Qt theming on the affected
CachyOS machine is still outstanding. Require successful candidate and exact
main CI before publication.

### v4.4.6 stability scope: #397 deferred

On 2026-11-24 the maintainer explicitly requested resolving the stability
issues before the next release, excluding the upstream Umbriel OBS picker
limitation (#397). Carry only that issue forward for v4.4.6. This is a
scope decision, not authorization to merge, tag, or publish. All other
non-permanent issues and all PRs must satisfy the normal release gate;
require exact candidate CI and final version-specific approval.

### Proposed v4.4.7 Quick Settings scope

The maintainer physically confirmed improved brightness and cursor selection
on the combined Umbriel testing branch and requested a small release with a
conservative NVIDIA telemetry mitigation. The proposed exact-version gate
carries #397 (upstream OBS placement), #432 (remaining comprehensive audit),
and #433 (reported NVIDIA temperature behavior awaiting hardware evidence).
The mitigation is not a confirmed resolution of the reported GPU issue.
No exception is approved merely by preparing this candidate; the maintainer
must explicitly approve the version and these named deferrals after CI.
All other non-permanent issues and all open PRs must satisfy the normal gate.
No future release inherits this exception.

### Proposed v4.4.8 compositor reset and media parity scope

The two independently tested fixes (#438, #440) are staged for combined
validation. Proposed v4.4.8-only deferrals are #397 (upstream OBS picker),
#432 (remaining Quick Settings audit), and #433 (NVIDIA hardware confirmation).
The final exact-version approval must explicitly cover these deferrals.
Do not enable a publisher or merge to main before that approval. No open
PR or other non-permanent issue may remain at publication. Require combined
candidate and exact main CI; native desktop reset and media-key testing are
not yet confirmed. No later release inherits this exception.

## Supplemental LLM working guidance

The project maintainer also publishes general evidence-first LLM working guidance at:

https://github.com/dillacorn/LLM-personality

Agents with access to that repository may consult it for additional guidance on evidence gathering, target fidelity, troubleshooting, scoped execution, validation, and communication style. It reflects working practices used while developing Awtarchy and can provide useful context for how changes are expected to be approached.

This external guidance is supplemental, not a dependency or source of Awtarchy implementation truth. Do not block work if it is unavailable. When instructions conflict, the current user request, exact requested target, current Awtarchy code/tests/CI/Git state, and this repository's project-specific guidance take precedence over the external personality repository.

Do not copy external instructions into Awtarchy source files or expand task scope solely because the external repository recommends a general workflow.

## Project identity

- Awtarchy is an overlay environment for Arch Linux. It is not a Linux distribution and does not ship its own ISO.
- Supported installation bases are vanilla Arch Linux (recommended, manually or via `archinstall`) and CachyOS. Keep CachyOS-specific handling non-destructive toward distro-owned defaults.
- The project maintains Umbriel, Sway, and Hyprland compositor sessions with Quickshell, and its installation, update, reset, review, troubleshooting, and backup-management tooling. The project does not designate a preferred default; the current initial installer still preselects Hyprland and adds Umbriel through compositor management.
- The repository is designed for users comfortable with TTY login, shell interaction, Arch Linux maintenance, and direct configuration.
- Awtarchy is a local open-source utility. Do not introduce hosted-service assumptions or telemetry/data-collection behavior without an explicit project decision.

## System map

Use this only as an orientation map. Inspect the files themselves before making changes.

```text
Vanilla Arch Linux / CachyOS
    |
    v
awtarchy-install.sh
    |
    +--> local/share/awtarchy/awtarchy-runtime.sh
    |       |
    |       +--> package/install logic
    |       +--> managed configuration
    |       +--> update/reset/review/troubleshoot/backup logic
    |
    +--> local/bin/awtarchy
            |
            v
      ~/.local/bin/awtarchy
            |
            v
      installed awtarchy-runtime.sh

Desktop configuration
    |
    +--> config/hypr/hyprland.lua
    +--> config/hypr/scripts/
    +--> config/quickshell/awtarchy/

Validation
    |
    +--> tests/
    +--> .forgejo/workflows/
```

## Current architecture

Do not assume old Awtarchy architecture still exists. Inspect these current entrypoints first.

### Installer

`awtarchy-install.sh`

- Install-only entrypoint.
- Applies the Awtarchy overlay.
- `--dry-run` previews installation behavior.
- On an existing Awtarchy installation, running it without `--reinstall` repairs/refreshes the installed command and runtime rather than reinstalling packages or replacing managed configs.
- `--reinstall` intentionally performs the full installer path.

### Installed maintenance command

`local/bin/awtarchy`

- Source for the installed `~/.local/bin/awtarchy` command.
- Handles maintenance-command startup, self-refresh behavior, installed state, release/config state, and git-testing state.
- The updater/launcher can refresh from `main` independently of the currently installed configuration release.

### Internal runtime

`local/share/awtarchy/awtarchy-runtime.sh`

- Internal install and maintenance runtime used by the installer/command architecture.
- Contains package catalogs, installer UI/state, update/reset/review behavior, backup handling, troubleshooting, and supporting logic.
- It is large by design. Do not split or substantially reorganize it merely for stylistic reasons.

### Hyprland

`config/hypr/hyprland.lua`

- Primary Hyprland configuration.
- Uses the project's `hl.*` Lua-style configuration API.
- Contains monitor defaults, environment, permissions, autostart, look/feel, input, bindings, submaps, and related desktop behavior.
- Preserve the existing Lua configuration approach unless a task explicitly changes that architecture.

### Shared compositor scripts

Genuinely compositor-neutral user helpers are progressively staged under
`~/.config/awtarchy/scripts/` from `config/awtarchy/scripts/`. Shared helpers include `default_applications.py`, which owns shared app preferences
at `~/.config/awtarchy/default-applications.json`, and `screenshot_sound.sh`,
which owns the compositor-neutral screenshot/login sound settings and playback.
The compositor-neutral `login_sound.sh` provides the Sway/Umbriel
login MP3 playback, audio readiness handling, once-per-session lock and
shared mute preference. New audio files live under
`~/.config/sway/awtarchy/assets/` or
`~/.config/umbriel/awtarchy/assets/`; older compositor-root MP3 files
remain untouched and are used only when the new source is absent.
The native `login-sound.sh` paths are adapters;
do not generate Umbriel login code by rewriting Sway source text.
The compositor-neutral `foot_theme_live.py` provides live Foot recoloring for
all sessions under the same shared directory, while the historical Hyprland
path remains a Python-compatible adapter for existing callers. The
compositor-aware `quickshell_theme_restore.sh` is also shared; Sway/Umbriel
session startup, the Hyprland Quickshell manager, and the post-update theme
restore use the single shared implementation. The old Hyprland path is kept
as a Bash-compatible adapter.
The `quickshell_application_state.sh` implementation is also installed in
the shared Awtarchy directory. Sway and Umbriel use tiny native
`application-state.sh` adapters to supply their own Quickshell manager path;
the original Hyprland state script remains unchanged for compatibility.
Do not make optional compositor application-state saves depend on installed
Hyprland scripts.
Awtwall executable selection is shared at
`~/.config/awtarchy/scripts/awtwall.sh`. Hyprland wallpaper shortcuts and
startup restoration also use it; Sway and Umbriel retain
their native `awtwall.sh` paths as compatibility adapters. Do not call
shadowing user-local Awtwall when the packaged binary exists. All managed interactive launch paths use the shared Nerd Font default while preserving explicit Unicode overrides. For targets with this default, approved updates must upgrade an existing exact `awtwall` package to at least 3.0.1 through aur-scan and verify the installed version before applying configs. Keep Awtwall optional; do not install it when absent, downgrade newer versions, or replace custom manual installations.
The compositor-neutral WireGuard backend lives at
`~/.config/awtarchy/scripts/quickshell_wireguard.sh`. Sway and Umbriel
Quickshell VPN sections must reference that shared script, not an optional
Hyprland dotfile. This backend operates the existing `~/vpn/*.conf`
`wg-quick` workflow rather than NetworkManager. Sway's layer-shell VPN stays fail-closed. Umbriel's original layer-shell VPN
view remains permanently unmapped; a separate Quickshell XDG `FloatingWindow`
with pinned app ID `awtarchy-umbriel-quickshell` is protected by a native
`block_capture` window rule. The Umbriel sensitive-capture gate verifies the
installed rule and generated QML and reloads native config *before* allowing
VPN profile data to map. The guard must continue to fail closed on missing or
customized state; neither the bar nor ordinary layer-shell flyouts inherit
this protection. The separate `awtarchy-vpn-editor` Foot window has its own
`block_capture` rule. Do not claim that VPN capture protection works on a
real compositor until screencopy/OBS verification is complete. Keep the
user-owned VPN profiles and privileged WireGuard helper unchanged.
The compositor-neutral OBS active-output guard lives at
`~/.config/awtarchy/scripts/obs_output_active.sh` for Sway and Umbriel.
Optional compositor sessions must not rely on installed Hyprland idle scripts.
Hyprland retains its existing native OBS detector for compatibility.
The compositor-neutral `idle_inhibitor_global.sh` is likewise staged under
`~/.config/awtarchy/scripts/`; `SystemState.qml` and both Sway/Umbriel idle
actions must use that shared backend. Keep the legacy Hyprland copy for
existing entrypoints. Never claim manual idle inhibition works from a stock
config that assumes an optional compositor has Hyprland scripts installed.
Shared hardware telemetry (`cpu_temp.sh`, `system_temperatures.sh`,
`memory_topology.sh`, `quickshell_battery_health.sh`, and
`quickshell_battery_care.sh`) is staged under `~/.config/awtarchy/scripts/`.
Quickshell on Hyprland, Sway and Umbriel refers to those shared paths.
Keep the historical Hyprland copies for compatibility; native optional
compositor installs and preserve-mode updates must not require them.
Hyprland, Sway and Umbriel call the same installed implementations through
native entrypoints where required. The historical Hyprland
source copy is retired. A successful, accepted managed update removes the
installed legacy duplicate only when it is target-user-owned, byte-identical
to the shared helper, unreferenced by known live configurations, and neither
the file nor its relevant parent directories are symlinks. Personalized,
linked, referenced, or unrecognized old copies remain untouched.

Firefox video idle parity on Sway and Umbriel uses the native/session-scoped
`MOZ_WAKE_LOCK_TYPE=WaylandIdleInhibit` environment setting. Keep Firefox's
native Wayland idle-inhibit protocol responsible for timer re-arming after
playback ends; do not replace it with a timeout-only one-shot guard that
could leave a previously deferred lock untriggered until user activity.
For Umbriel, declare the variable in native `compositors/umbriel/config.toml`
`[environment]` as well as importing it through the session helper so direct
Umbriel `spawn` launchers inherit it. Sway sets it in the Ly/TTY wrapper
before starting its compositor. Hyprland's existing media guard is separate. Sway and Umbriel also use the shared
`idle_media_guard.py` selective timeout guard for windowed/Xwayland games,
visible playing browser/video windows, and audio-only exclusions. Preserve
native inhibitor handling. The generated optional shells recheck only a
swayidle-deferred suspend while the compositor's native idle monitor remains
idle, and use an input-only four-hour display safeguard. Do not claim
identical native inhibitor attribution or physical timer behavior without
runtime evidence; older protocols cannot deliver input-only notifications.

Keep native IPC/session adapters in their compositor directories. Do not
silently overwrite customized shared helpers or create another Quickshell
state owner. When adding shared code, update both first-install and managed
upgrade paths, and test optional-compositor-only installations.

### Optional compositor sources

`compositors/sway/` and `compositors/umbriel/`

- Repository source trees for optional compositors, including their session
  setup, shell rendering, migration helpers, and integration tests.
- Do not recreate a `trials/` source directory in the main repository.
- Keep the Hyprland source in `config/hypr/` unless a separately
  scoped change explicitly migrates that installer-managed tree.
- Repository layout changes must not rewrite personal compositor state in
  `~/.config/hypr/`, `~/.config/sway/`, or `~/.config/umbriel/`.
- Native Sway and Umbriel installed profiles now use dedicated `awtarchy/config/`,
  `awtarchy/scripts/`, and `awtarchy/assets/` directories. Installed native
  entrypoints include their own compositor's organized configuration.
- Earlier `awtarchy-trial` directories stay in place during checksum-aware,
  preservation-first migrations. Never overwrite or delete personalized legacy
  state, and keep historical compatibility detection separate from active paths.
- Native Umbriel TOML fragments now reside in
  `~/.config/umbriel/awtarchy/config/`. Native session adapters are under
  `~/.config/umbriel/awtarchy/scripts/`; old flat scripts stay
  on disk during upgrades for personalized config compatibility. The sync tool reads prior
  `awtarchy/*.toml` files, preserves modified content, migrates the optional
  user-authored display editor include, and retains original paths.
  Old files must never be removed automatically.
- The primary Umbriel config.toml supports direct personal edits. Preserve-mode
  staging uses the pristine stock ancestor (content-addressed snapshots), a
  three-way text merge, and conservative historical recovery for provably
  independent personal settings when a baseline is absent. Validate the
  effective native include stack, back up before replacing, and abort the
  Umbriel component on conflicts or untrusted ancestry before shell staging.
  Never mark a merged user file as pristine stock. Do not require custom.toml.
- The managed Sway main config also uses a verified stock ancestor and a
  three-way merge. Preserve the one-time imported monitor block, keep stock
  snapshots separate from personalized results, and validate before staging.
  A missing recorded ancestor or overlapping change requires manual review;
  untracked personal profiles remain user-owned.
- Native Umbriel and Sway configuration must be directly customizable, as in
  Hyprland. Do not hide configurable native policy in scripts or apply stale
  runtime overrides that mask edits. Helpers may validate, automate native
  edits and restore explicitly chosen UI state; document ownership and preserve
  unrelated settings. Umbriel mode changes switch only explicitly marked native
  mod_key assignments; a single unmarked assignment remains user-controlled.
  Umbriel-only mouse mode may hold that configured modifier via wtype's
  virtual keyboard; never inject text or require privileged input access.
  Bind the helper lifetime to the native submap/session, release it before
  managed locking, and fail closed without affecting Sway or Hyprland.
- Both optional profiles expose explicit native versus Quick Settings cursor
  ownership. Sway exposes border color ownership; Umbriel loads its generated
  theme before the main profile so direct color values win. Preserve the
  existing selected UI palettes, pointer confinement, and explicit session
  animation/Num Lock toggles; document the exact override reset path. Keep
  idle timeout policy editable without changing the guarded action scripts.
- Explicit clean reset must reach all installed managed compositors. Preview
  and approve optional profile resets before primary writes; use the existing
  per-component transactions and backups. Reset known private main configs,
  scripts, assets and shell code, not separately saved display/workspace state,
  user-owned native entrypoints, shared personal helpers, or legacy originals.
  Normal updates remain preservation-first; older release helpers that lack
  reset support must not silently substitute preserve mode.

### Mandatory compositor-parity integration contract

Integrating a new compositor requires a complete audit of shared Hyprland
desktop behavior, not merely a successful compositor/session startup.
Parity does not require duplicating every compositor-specific feature.
Preserve working native pointer behavior unless a defect is demonstrated;
maintainer-accepted differences are intentional, not migration backlog.
Perform this audit for every optional compositor when building, upgrading
or debugging it:

1. Read the **entire** `config/hypr/hyprland.lua`, including generated bind
   loops, default/noalt/mouse/vm submaps, window rules, display preferences,
   environment and autostart. Follow referenced utilities in
   `config/hypr/scripts/` and enumerate all shortcuts and behaviors.
2. Compare with the **effective** optional-compositor configuration, including
   the native config and all later includes, especially generated imports.
   Test duplicate chords after merging all layers and submaps. Never allow
   migration to replace a working native helper with a generic command.
3. Audit every shared Quickshell experience: bar position, rotate/flip,
   autohide, Alt+drag, workspace navigation, utility toggles, launcher,
   quick settings, flyout sizing and save, notifications, clipboard, network,
   Bluetooth, themes, brightness, screen capture, screen sharing and lock.
   Verify the keyboard shortcut **and** UI button for each action.
4. Classify each behavior as **native parity**, **adapted parity**,
   **upstream limitation**, **intentional difference**, or **not implemented**.
   Do not claim unsupported operations work. Expose honest limitation text
   and preserve alternatives; do not add workarounds for accepted differences.
5. Verify current upstream IPC and Wayland behavior, including success with
   empty stdout, exact window identity, focus, placement, modifier grabs,
   and layer-shell geometry. A spawned process is not evidence of a floating
   window or a functioning toggle.
6. Test final rendered QML, load/include precedence, shortcut aliases,
   submaps, focused-monitor routing, launch/floating/closing lifecycle,
   per-monitor persisted state and preservation of personalized files.
   A test of one config source does not establish the effective runtime bind.
7. Run relevant syntax, integration and CI tests against the exact target.
   Clearly distinguish automated validation from real compositor runtime
   checks with pointer gestures, monitor changes and gaming.
8. Preserve other compositors and personal config; use the managed update
   path, never an unapproved reset. Do not merge, release or publish without
   express authorization.

Maintain the inventory in `compositors/COMPOSITOR_PARITY.md`. Recheck it
against the actual Hyprland source on every compositor change; do not make
the user rediscover omitted functions or undocumented incompatibilities.

### Quickshell

`config/quickshell/awtarchy/`

- Main Awtarchy shell/UI implementation.
- Includes the bar, launcher, flyouts, notifications, battery/network/audio surfaces, quick settings, and related UI state.
- Supporting shell integration lives primarily under `config/hypr/scripts/`.

Important current state owners include:

- `BarState.qml`: persistent bar/flyout sizing, placement, monitor-specific UI state, and related shell preferences. Its persisted state is under `$XDG_CACHE_HOME/awtarchy/quickshell-state.json` or the equivalent `~/.cache` fallback.
- `FlyoutManager.qml`: active flyout ownership, monitor targeting, cross-flyout handoff, focus-safe closing, and toggle debouncing.
- `BatteryState.qml`: shared battery/UPower state and battery time/charging estimates used by battery UI surfaces.

Before adding new persistent or shared UI state, inspect the existing singleton/state owner first. Do not create a second source of truth for behavior an existing state object already owns.

### PolicyKit authentication

Awtarchy owns its desktop PolicyKit authentication agent for Hyprland, Sway and Umbriel instead of delegating normal authentication to `polkit-gnome` or LXQt.

Repository sources:

- `config/hypr/scripts/awtarchy-polkit-agent/agent.py`: persistent headless system-bus registration and the PolicyKit/PAM authentication conversation.
- `config/hypr/scripts/awtarchy-polkit-agent/tui.py`: short-lived real terminal authentication UI, keyboard/mouse handling, and exact-window Hyprland, Sway and Umbriel lifecycle.
- `config/hypr/scripts/awtarchy-polkit-agent/launcher.sh`: validates the trusted runtime, sanitizes current-user Foot appearance values, and starts the isolated headless Python backend.
- `config/hypr/scripts/awtarchy-polkit-agent/foot.ini`: root-owned fallback terminal configuration for transient authentication windows.
- `config/hypr/scripts/awtarchy-polkit-agent/awtarchy-polkit-agent.service`: supervised headless user service.

Installed trusted runtime:

- `/usr/local/libexec/awtarchy/polkit-agent/`
- `/usr/local/lib/systemd/user/awtarchy-polkit-agent.service`

Important invariants:

- `polkit` and `python-gobject` are explicit Arch package dependencies. `polkit-gnome` is retired and may exist only as a controlled migration fallback.
- The persistent service is a headless `python3 -I .../agent.py` backend. Foot must not exist merely because the PolicyKit agent is idle.
- The real authentication frontend is a dedicated transient Foot terminal. Quickshell/QML does not participate in authentication and must not be reintroduced as an authentication backend/frontend without an explicit architecture change.
- The Python backend exports `org.freedesktop.PolicyKit1.AuthenticationAgent` on the system bus and uses `PolkitAgent.Session` for the PAM conversation.
- Each active request creates one anonymous inherited `AF_UNIX` `SOCK_SEQPACKET` socketpair between the root-owned backend and root-owned TUI. It has no filesystem path, listener, or reusable endpoint. The submitted response travels TUI -> anonymous socketpair -> `PolkitAgent.Session.response()` and nowhere else.
- Never log, persist, shell-expand, write to temporary files, pass in argv/environment, send through `sudo -S`, expose through a named/filesystem socket, or otherwise duplicate authentication responses.
- Each supported compositor starts/restarts `awtarchy-polkit-agent.service` only after importing its own graphical session environment. The service reports ready only after PolicyKit registration. Do not globally enable the unit at `default.target` or reuse a different compositor's IPC identity. Sway and Umbriel retain LXQt only as a startup fallback if the shared agent cannot register; do not launch both agents intentionally.
- Authentication Python, launcher code, TUI code, and fallback Foot configuration must run from the root-owned, non-user-writable runtime under `/usr/local`. Do not execute the live agent from `~/.config`, and do not add user-controlled Python/library/plugin search paths to the agent process.
- User Foot configuration may influence only explicitly sanitized visual appearance values. Shell commands, bindings, environment entries, plugins, and other executable configuration must never enter the authentication runtime.
- During authentication, target/focus/resize only the exact `awtarchy-polkit-agent` window. On success, cancellation, final denial, frontend crash, or backend cancellation, the transient TUI/Foot process must terminate completely. Do not park it on a special workspace or expose it as a scratchpad/task window.
- Preserve the approved terminal behavior: fixed 900x520 geometry, Details collapsed initially, targeted password-field/status redraws, SGR mouse support, keyboard navigation, three password attempts, real PAM status/error messages, and an `Authenticating` spinner with no artificial success delay.
- Backend diagnostics belong in the user journal. Python warnings/tracebacks must not appear in the authentication terminal's normal buffer.
- Migration must stop only the exact retired GNOME agent binary, verify the supervised headless Python backend, and restore GNOME when activation fails.
- Automatic `polkit-gnome` package removal is allowed only when Awtarchy recorded ownership of that package, live activation succeeded, and every rollback-capable update validation/cleanup step has already completed.
- Changes to this architecture require the focused PolicyKit contracts under `tests/` and permanent CI validation to remain aligned with the implementation.

### Runtime and integration helpers

`config/hypr/scripts/`

- Hyprland/Quickshell integration and desktop helpers.
- Prefer existing helpers and established state paths over creating parallel mechanisms.
- Before adding a new helper, search for an existing script or runtime function that already owns the behavior.

### Tests and CI

`tests/`

`.forgejo/workflows/`

- Tests and CI are part of the project's behavioral specification.
- Read the affected tests before changing behavior they cover.
- Current CI explicitly asserts that a root `awtarchy.sh` file does not exist.
- Do not recreate, restore, or target a root `awtarchy.sh` based on older Awtarchy history or remembered architecture.
- Internal runtime help text or legacy compatibility references do not imply that a root `awtarchy.sh` source file should exist.

## Repository source vs installed system

Do not assume a repository file and the currently installed/active copy are identical.

Important distinctions:

- `local/bin/awtarchy` is repository source for the installed `~/.local/bin/awtarchy` command.
- `local/share/awtarchy/awtarchy-runtime.sh` is repository source for the installed runtime under the user's local data directory.
- Repository configuration under `config/` is source-managed content; the active user's configuration normally lives under `~/.config/` after installation/update.
- The installed maintenance command/runtime can refresh from `main` while the installed managed configuration remains associated with a stable release.
- User-owned state, current installed files, repository source, and published release content are separate evidence sources.

For runtime troubleshooting, inspect the installed state when possible. Do not infer the active system solely from the current repository checkout.

## Installed state model

Awtarchy deliberately keeps command/runtime state separate from managed configuration state.

Current important state files include:

- `~/.local/state/awtarchy/command-version`: identifies installed maintenance-command/runtime state and revision.
- `~/.local/state/awtarchy/config-version`: identifies installed configuration release/testing state.
- `~/.local/state/awtarchy/git-testing`: records active Git-testing branch/revision and stable-release context when Git testing is in use.
- `~/.local/state/awtarchy/baseline/`: updater baseline/metadata state used by managed update behavior.

Do not collapse these concepts into one "installed version" value. When debugging version/update behavior, identify which state is being discussed: command/runtime, stable config release, Git-testing config, or baseline/managed history.

Quickshell updater migration also uses:

`local/share/awtarchy/quickshell-managed-history.sha256`

This is managed-history data used to recognize known Awtarchy-managed Quickshell-era file states. Treat changes to it as updater/migration changes, not incidental generated-file cleanup. Inspect the updater tests before changing or regenerating it.

## Stable release vs runtime updates

Stable configuration and the maintenance runtime intentionally have different lifecycles.

- Stable `awtarchy update`, `reset`, and `review` operate on published release configuration.
- The maintenance command/runtime can receive fixes from `main` independently.
- **Default runtime-test instruction: run `awtarchy`.** Ordinary interactive menu entry automatically checks and refreshes the installed maintenance command/runtime from the selected update provider's `main` before opening the menu. After a runtime-only fix reaches that main, tell the maintainer to run `awtarchy` and select the relevant menu item. Do not routinely prescribe `awtarchy self-update`, `awtarchy forgejo self-update`, a managed-config update, or a version check first. A saved Forgejo source selection already supplies Forgejo main; no prefix is needed.
- Exceptions: automatic menu refresh is intentionally skipped for login autostart, `AWTARCHY_SKIP_UPDATE_CHECK=1`, and an installed named non-main development-command pin; a failed remote check may leave the installed menu in use. Direct subcommands do not necessarily perform the ordinary menu refresh. Use explicit refresh or revision diagnostics only when an evidenced exception, failure, source mismatch, or specific verification requirement warrants it. Inspect `refresh_menu_updater_if_available`, `installed_development_branch`, and the no-argument dispatch in `local/bin/awtarchy` if this behavior changes.
- Git-testing managed configuration does not itself pin the installed command/runtime. Some actions, including Kernel Management, use the installed reconciler rather than the Git-testing revision. Verify the action's routing before giving branch-testing instructions; do not imply a managed-config update installs a new command/runtime. Do not merge solely to test a branch unless explicitly authorized.
- Do not assume the currently installed config tag contains the latest updater/runtime fix.
- Do not assume the current `main` configuration has been released merely because the runtime refreshes from `main`.
- A branch is not a release tag. Stable `--tag` behavior is for exact published releases.

When changing this model, inspect `local/bin/awtarchy`, the runtime updater implementation, `tests/test-awtarchy-git-mode.sh`, updater/migration tests, and current release behavior together.

## Git-testing model

`awtarchy git` is an explicit unreleased testing mode and must remain separate from stable update/reset behavior.

Current tests enforce important safety properties:

- a selected remote branch is resolved explicitly;
- an exact commit override requires the selected branch;
- exact commits use a full 40-character SHA rather than an abbreviated SHA;
- the selected commit must belong to the selected branch;
- stable update paths must not accept hidden Git-testing commit overrides;
- repository branches must not be accepted as stable release tags.

Do not weaken these boundaries to make testing more convenient. If Git-testing behavior changes intentionally, update the implementation and focused tests together.

## Source-of-truth priority

When sources disagree, use this order unless the task explicitly targets historical behavior:

1. Exact user-requested target and current Git state.
2. Current implementation on that target.
3. Tests and CI that exercise the implementation.
4. Current release/tag metadata when release behavior is involved.
5. Current repository documentation.
6. Recent relevant Git history.
7. This `AGENTS.md` file.
8. Memory, prior conversations, or older architecture knowledge.

Never let memory override inspectable repository evidence.

## Target fidelity

The target named by the user is binding.

Before any write, verify the exact:

- repository;
- branch, tag, commit, PR, or release;
- file or artifact;
- relevant version/ref;
- surrounding implementation context.

Do not silently substitute a nearby target because it is easier to access.

Examples of forbidden substitution:

- release notes -> `README.md`;
- requested release -> another release or a recreated tag;
- testing branch -> `main`;
- named config -> a similar config;
- installed runtime -> repository source with assumed equivalence;
- exact file -> replacement file with a similar role.

If the exact target cannot be reached, leave other targets untouched and report the blocker.

After a write, re-read or otherwise verify the same exact target.

## Investigation vs modification

Treat these requests as read-only unless the user explicitly asks for changes:

- review;
- investigate;
- diagnose;
- explain;
- compare;
- research;
- plan.

When a user clearly requests a fix, change, update, or creation, perform the scoped change and validation without unnecessary reconfirmation.

Do not turn investigation into opportunistic cleanup.

## Change discipline

- Preserve existing behavior unless the requested change requires altering it.
- Make the smallest complete change that solves the verified problem.
- Preserve unrelated user-facing behavior and user-selected configuration.
- Do not rewrite unrelated sections while fixing a localized issue.
- Follow existing architecture, naming, helpers, state files, and workflows before inventing new ones.
- Do not invent package names, Arch/AUR availability, Hyprland keys, Quickshell APIs, config paths, commands, environment variables, services, or Git refs.
- Verify external APIs/package/config behavior when it may have changed.
- Preserve comments that encode real compatibility or safety rationale unless they are demonstrably obsolete.

## Managed configuration and updater work

Updater/reset behavior is high-risk because Awtarchy intentionally manages user configuration while also preserving selected user state and backups.

Before modifying update/reset/migration behavior:

- inspect the current installed-command path;
- inspect the runtime implementation;
- inspect relevant state/baseline/managed-history behavior;
- inspect migration and updater tests;
- determine which files are release-managed and which state is intentionally user-owned;
- understand backup/restore behavior before changing overwrite policy.

Do not fix updater failures by indiscriminately deleting user state or replacing all user configuration unless that behavior is explicitly intended and tested.

When recovery behavior is requested, preserve a safe rollback/fallback path where practical.

### Private development and public distribution

The private Git service may be used for development branches, CI, and
maintainer-only release candidates. GitHub remains the default public
distribution and update source. Never hard-code the private server, private
account credentials, or a personal update preference into distributed
configuration. A private source must be explicitly selected by its user and
must survive managed configuration updates without becoming part of the
managed baseline. Unprefixed maintenance commands use GitHub by default,
including when private credentials are saved, unless the user explicitly saves
Forgejo as their preferred private provider through the maintenance menu or source select.
Ordinary update notifications continue to refer to GitHub. Explicit github/forgejo
prefixes override the preference for one invocation; the legacy gitea spelling,
stored provider value and capability markers remain compatible with prior releases; invalid credentials or
unavailable private repositories must fail closed. Source switching must preserve
saved credentials and respect existing update/recovery locks.
Carry the provider guard through updater refresh and runtime selection; when
private credentials exist, refuse older code that would implicitly switch to
Gitea. Preserve the original provider on deferred update continuation. Never
delete stored private credentials as a side effect of a GitHub operation.

Keep branch testing, published stable releases, and release candidates
distinct. Use private branches for ordinary testing; a private prerelease
can mark an independently reviewable candidate, not a stable update.
Forgejo is the private development and release source; GitHub is public distribution.
After explicit approval for both destinations, complete the private stable release,
then use the private Forgejo `dillacorn/github-publisher` repository for GitHub
delivery. Read its `AGENTS.md`, `README.md`, and current `publish.yml` before
publication. Dispatch the existing reusable publisher on its validated main;
provide the pinned private/public main SHAs, exact successful publisher regression
and source validation run IDs (full integration/native Arch baseline plus exact scoped maintenance evidence where permitted), reviewed public paths, and descriptive
commit subject. Preserve its protected public CI files and never push private
history or bypass a publisher denial. Do not ask the maintainer to SSH for public
commit delivery, transfer credentials, or manually repeat CI already proven for the
exact approved candidate.

The public snapshot has its own single-parent commit, not the private commit SHA.
Match release-managed source contents and approved notes, excluding only reviewed
publisher-policy differences. Pin and verify each immutable tag against its own
approved destination commit. Snapshot publication alone does not create a release.
Maintainer decision (2026-12-10): keep GitHub release creation and release-note edits
manual via the authenticated `gh` CLI on OMV; do not implement a release-writing
workflow unless explicitly requested later. After the publisher succeeds, verify
the public commit and approved release-managed contents. Supply one guarded subshell
command that checks host/account/repository, pinned target and absent or existing
tag as appropriate, validates the approved notes against the prior stable body,
runs authenticated release readiness immediately before the write, and re-reads
the release, tag and notes after writing. Never print credentials or terminate the
operator's interactive shell. Verify the returned evidence independently. Never
create GitHub Actions publishers, auto-mirror, move existing tags, or copy private
infrastructure details into public history.
Approval for both destinations may be collected together for the exact version
and candidate; it is not standing permission for future versions.

Private transport is unprivileged, HTTPS-only, and read-only. Keep the
repository selection and its credential local, owner-only, and separate
from release-managed files. Do not place credentials in source archives,
remotes, argument vectors, logs, or CI fixtures. Resolve releases through
published metadata and actual Git refs (including peeled annotated tags),
verify exact commit identity, and retain existing archive validation and
personal-file preservation. A local transport test is not evidence of live
server compatibility or desktop update success.

## Primary terminal and optional Alacritty

- Foot from the official Arch repository is the Awtarchy-managed primary terminal. Fresh installs and desktop updates must ensure `foot` is installed before activating Foot-specific config, terminal helpers, or PolicyKit.
- Never select or install `alacritty-graphics` or `alacritty` as an Awtarchy default. Existing installations of either package remain optional and **must never be uninstalled automatically** during install, update, reset, Git testing, cleanup, or reconciliation.
- The previously managed `~/.config/alacritty/` directory belongs to the user after the Foot migration. Keep its configuration and customizations, including the prior 0.85 terminal transparency, instead of deleting it during a managed-file source removal. Awtarchy no longer updates this config. Users may manually add their own Alacritty Hyprland shortcut.
- The Foot `[colors-dark] alpha=0.85` setting matches the previous Alacritty `[window] opacity=0.85`; Hyprland compositor blur is configured globally. Do not add another 0.85 per-terminal window opacity rule: this would multiply opacity.
- Awtarchy's nine built-in themes ship complete 18-color `config/foot/themes/*.ini` palettes from the former Alacritty schemes. Both installer/updater theme rendering and user-triggered switching must apply these palettes without modifying optional Alacritty configuration. Foot loads `foot.ini` at startup; the Awtarchy theme switcher also sends OSC 4/10/11 color changes to eligible current-user Foot-owned PTYs for live updates without terminating shells or losing scrollback. Never send these escape codes to non-Foot terminals or the isolated PolicyKit frontend. A live palette change does not reload non-color Foot settings.
- Maintain explicit tests for Foot installation and old Alacritty package/config preservation.

## Yazi

The commented `config/yazi/custom.lua` lives in GitHub as a starter
template, **not** a release-managed file. The fresh installer copies it
only if `~/.config/yazi/custom.lua` is absent. The update target/baseline
explicitly omits it, then seeds it only if absent after a successful update.
Preserve mode, clean reset and repeated updates must never overwrite it or
user-owned `~/.config/yazi/custom/*.lua` modules. The single custom.lua
can explicitly load any number of named Lua modules via `dofile`; do not
introduce automatic discovery or unchecked execution. Keep coverage in
`tests/test-yazi-custom-extension.py` and `tests/test-yazi-installation.sh`.

The managed Git/stable updater's `--mode preserve` must retain personalized
`~/.config/yazi/` files **in place**. Yazi users customize Awtarchy-managed
Lua, keymaps, theme files and plugin sources; a sibling `.backup` alone does
not preserve their active behavior. In preserve mode, the `USER`, `LEGACY`,
`BOTH` and `ORPHANED` update-plan classes for Yazi remain untouched,
with clear manual-merge warnings. `NEW` and `OUTDATED` stock files still
update, and the user's explicit `--mode clean` remains available. Never
auto-delete a modified retired Yazi plugin. Keep the regression coverage
in `tests/test-yazi-installation.sh` when changing updater classifications.

### Rename text selection

WGDot-aligned input editing: Ctrl+A resets an old visual anchor and selects the entire field; Backspace/Delete remove only the active visual selection or their usual single character, with a final native `insert` clearing a pending delete operation. Ctrl+Z dispatches `escape`, `undo`, `insert --append` so native text undo works within unsubmitted Yazi rename/create/tab-name prompts; it must never be bound in manager mode or represented as undo for committed filesystem changes. Plain Left/Right, Ctrl+Left/Right and Home/End continue canceling selection before movement. Ctrl+T creates a tab from an explicit current-folder target through `AwtarchyYaziCreateCurrentTab()` (Yazi `tab_create` with `raw = true`) so the new tab automatically follows its folder name instead of inheriting the source tab's custom name. Keep current word-selection bindings, including the known Yazi stable reverse-direction off-by-one limitation (`NCTH yes` can select `H yes` / `NCTH y` when reversing Ctrl+Shift+Arrows). Native Yazi input selection and Foot terminal mouse-selected text are separate; do not claim mouse selection cancels the prior Ctrl+A visual anchor without an upstream input API. Preserve Awtarchy-specific Foot, Wayland clipboard, tab manager, and mouse-restore integration.

Yazi native single-file Rename from lowercase r, F2, and item context menu temporarily disables Yazi's terminal mouse reporting so Foot can drag-select displayed text with the pointer; Ctrl+Shift+C copies terminal selection and Ctrl+Shift+V pastes through the terminal. Yazi's own Shift+Left/Right selects characters; Ctrl+Shift+Left/Right extends by one adjacent word per press (using the same native `backward lean` / `forward lean --end-of-word` boundaries as Ctrl+Left/Right), maintaining the visual selection anchor. Rightward selection starts with `move 1` before `visual` to account for Insert-to-Normal cursor offset. Do not map these shortcuts to `move bol`/`move eol`. Ctrl+C uses native input yank rather than the manager's file-URI copy, and Ctrl+V uses native input paste. Ordinary cursor movement (arrows, Ctrl+arrows, Home/End) restores insert mode after visual selection so terminal paste works without reopening Rename. **Do not use plain input-layer lua for Esc/Enter restoration:** Yazi ignores it in input Insert mode; use `app:lua "AwtarchyYaziRenameRestoreMouse()"` before input close/submit/escape. Preserve all four native mouse tracking modes, restore on input Esc/Enter/Ctrl+[, never release reporting for bulk rename, retain native collision checks and manager click behavior, and do not override Root:click(). This feature uses the existing Foot terminal clipboard and must not change global terminal bindings, Wayland file clipboard handling, or launch persistent helpers.



- `config/yazi/init.lua` defines `Linemode:size_and_mtime`, and `config/yazi/yazi.toml` selects it so normal rows show Yazi-readable file size plus compact `M/D/YY` modified date metadata. Ordinary directories default to natural-name sorting with directories first; entering exactly `~/Downloads` applies modified-time newest-first through Yazi's native `sort` action without changing the custom linemode, so opportunistic folder counts remain visible. Keep manual native comma sorting available. Keep detailed modified date/time in the bottom status for only the highlighted item, default that clock to 24-hour time, and preserve the `m t` 24h/12h toggle with its Help description. Persist the choice through Yazi's retained DDS static message `@awtarchy-yazi-time-format`; do not add a parallel hard-coded state file or filesystem polling. Keep the Lua implementation aligned with Arch's current stable Yazi API rather than assuming nightly behavior; Yazi 26.9.1 exposes row mtime as `self._file.cha.mtime` and highlighted-item mtime as `hovered.cha.mtime`.
- Preserve native Yazi `a` create, `/` find, `n` next match, `N` previous match, lowercase `g` Go To prefix, `gg` top, and uppercase `G` bottom behavior. Use native `arrow prev` / `arrow next` for wraparound Up/Down and `k`/`j` movement through `AwtarchyYaziArrow`, so pending Shift ranges are discarded before moving; do not add custom navigation hacks for Caps Lock mistakes.
- Keep Yazi Enter context-aware: Enter descends into a highlighted directory and otherwise opens the highlighted file normally. Preserve normal single-click selection. A second left-click on an already highlighted item must not act until Mouse1 is released: releasing on a directory enters it, releasing on a file opens it, and starting a drag cancels that pending open. Middle-clicking a directory opens it in a new Yazi tab. Left- or right-clicking the visible current-directory header path copies the current directory through native `copy dirpath` and shows a short `Copied to clipboard: <path>` notification. Right-clicking an already-selected item must preserve the full selection; right-clicking an unselected item must collapse the action target to that item. On Linux, right-click actions use the same compatibility-first custom Lua `Modal` pattern proven on Windows: `Current:click()` / `Entity:click()` open `AwtarchyYaziContextMenu`, the modal renders and clicks rows directly, and upstream `Root:click()` remains untouched so Yazi discovers the modal through its native `reflow()` routing. `Root:move()` may forward hover movement while the menu is visible. Do not route the context popup through `ya.which()`, do not replace `Root:redraw()`, `Root:layout()`, or `Root:reflow()`, and do not inject or reserve popup geometry inside Current/Parent panes. Context-menu rows must stay action-only and directly mouse-clickable; keyboard shortcut directions belong in Yazi Help instead of duplicated inline columns or a clipping-prone footer. Every ordinary item/folder context menu must expose a `Help` action that opens native Help. Keep `Ctrl+C`/`Ctrl+X`/`Ctrl+V` on Yazi copy/cut/paste semantics, with `Ctrl+C` also mirroring file URIs to the Wayland clipboard through the existing `wl-copy` path; do not reuse `Ctrl+X` as clear-selection. Keep `Ctrl+Space` as individual keyboard toggle selection. Shift+Up/Down now draws a transient inclusive highlight (not a native selection); **Space commits** the entire range through Yazi's native visual selection mode and restores normal mode, **Esc cancels** just the preview without changing already-selected files, and ordinary Up/Down or j/k cancels the preview before continuing native wraparound navigation. Normal Space outside the preview still toggles the hovered file. Use the stable Yazi `cx.tabs.idx` and `ipairs(cx.active.current.files)` for range positions and validate hovered item/cwd/tab before commit; do not infer modifier key-release events. Stable Yazi currently parses Ctrl/Shift mouse modifiers internally but does not expose them to Lua, so do not claim Ctrl+click or Shift+click support until that API exists. Do not replace manager `Esc`: it must retain upstream cancel/clear behavior. `q` provides the managed quit-or-mark chooser: `q q` sets a session-only Quick Mark, `q y` confirms ordinary quit, and `q n`/Esc cancel. `Q` toggles Quick Mark and the per-tab return directory, while `g q` jumps to the mark and `g Q` performs confirmed quit without writing the cwd file. Other confirmation dialogs keep their native controls. Because `Ctrl+C` is repurposed from upstream tab-close to file copy, keep `Ctrl+W` as the replacement: close the current tab when multiple tabs exist, otherwise use the same quit confirmation. Multi-selection status may show only the cheap selected-item count, not recursive aggregate size. Keep `d d` and physical `Delete` on the managed two-row delete modal: `Move to trash` is selected by default, Up/Down moves between it and `Permanently delete...`, Enter submits the highlighted row, Esc cancels, `y` selects trash, and `D` selects permanent delete. Outside the modal, `y` must remain normal Yazi yank/copy and `D` must remain the direct native permanent-delete path. The trash row is itself the confirmation and may use forced trash; the permanent row must still invoke Yazi's native permanent-delete confirmation. Keep `g r` as file-only recently-opened history: record only files actually opened through managed Yazi open paths, including Enter/double-click/Open with, never directory navigation; plugin command arguments must preserve full local/network paths rather than dropping arguments after the plugin verb; retain up to 1000 newest unique paths in `~/.local/state/yazi/awtarchy-recent-files.txt` (or `$XDG_STATE_HOME/yazi/...`) and materialize them on `g r` into the real local folder `$XDG_STATE_HOME/yazi/collections/Recently Opened` (falling back to `~/.local/state/yazi/...`); Enter/second-click resolves the marker and reveals the real file, middle-click opens its parent in a new tab and reveals it, deleting a marker removes only the recent-history entry, stale targets are pruned on activation, and DDS remains only live cross-instance state fan-out. Do not reintroduce a custom VFS provider for this collection. ZIP creation/extraction stays in Yazi Lua, uses the managed official Arch `7zip` package directly, avoids destructive archive-name collisions, and exposes both extract-here and extract-to-folder. Internal drag-to-folder stays in Yazi: Mouse1-down captures either the clicked unselected item or an already-selected group; `Current:drag()` starts a dim terminal-native filename/count ghost (clearing prior ghost rectangles), cancels pending click-open, and valid release over a directory in the current pane or left parent pane offers an adjacent Copy/Move menu via native Yazi tasks. The parent pane treats folder rows as destinations, file rows and blank space as their containing parent directory, and rejects collection markers, same-directory no-ops, and descendants of dragged folders. The Copy/Move menu labels destination folder names and supports Up/Down, Enter, Esc, without repurposing Alt+C/Alt+M or Left. `d p` opens the same Copy/Move menu to parent from current selection or hovered item. Esc cancels an active drag/menu without moving files or clearing the existing selection. Outbound OS drag is intentionally separate and explicit: `d g` and the managed item context menu's `Drag out...` action invoke the vendored `drag.yazi` plugin, which launches the managed `ripdrag` package as a compact one-shot drag surface for the current selection or hovered item. Do not auto-launch ripdrag from `Current:drag()`, replace internal Copy/Move drag with ripdrag, synthesize pointer input, or add a persistent global hook. Keep the outbound helper opt-in and short-lived. Keep blank-space actions on native create/paste plus Awtarchy's existing default-terminal resolver in the current directory, and keep `t e` as Terminal-here keyboard parity. Use stable `Entity:click()` / `Current:click()` / `cha.is_dir` APIs for manager mouse routing. Keep context-menu mouse handling narrow and direct: the Modal child owns only its own rows, while all ordinary clicks continue through upstream Root/manager routing. Do not add a context-specific `Root:click()` bridge, do not reserve rows, mutate Root layout, or inject the popup into Current/Parent panes.
- Keep the extended Yazi file-manager UX self-contained and stable-API compatible: `g b` explicitly enters the persistent bookmark collection, while uppercase `B` toggles that collection and returns to the exact source directory remembered per Yazi tab; lowercase `b` bookmarks/unbookmarks the highlighted real file or folder, and the blank-space/current-folder context menu may use `B` for the current directory. `g r` explicitly enters Recent files, while uppercase `R` toggles Recents with the same per-tab return behavior; lowercase `r` is Rename and `F2` remains an alias. Keep `g` for Go/navigation semantics and do not restore `g B` as a bookmark mutation binding; precise file/folder bookmarking remains available from the managed item context menu; keep up to 1000 bookmarks in `~/.local/state/yazi/awtarchy-bookmarks.txt` (or `$XDG_STATE_HOME/yazi/...`), represent bookmarked directories as marker directories and files as marker files, make Enter/second-click resolve the marker and navigate to the real target without opening bookmarked files, middle-click open the target in a new tab, and deleting a marker remove only the bookmark entry. Do not reintroduce a custom VFS provider for this collection; DDS only fans live changes across running instances, and `Ctrl+F` opens a compact `Name search` / `Content search` chooser and dispatches Yazi's native `search` action with `via = "fd"` / `via = "rg"`; `fd` is a required Arch dependency because native `s` and managed filename search rely on it. Fresh install must guarantee it, and stable/Git-testing updates must install it before applying a target that contains the managed fd search; package reconciliation must also classify it as required when missing. Do not model fd/rg as plugins. The header breadcrumb is clickable: navigating upward by clicking an ancestor may retain the former deeper path as a dim forward trail, which must clear when navigation leaves that path. Render active header command suffixes such as `(filter: ...)`, search, and find in a distinct command color rather than the cwd color. Preserve native visual selection on `v` and native paste on `p`; use `m v` to toggle the preview pane and `m x` to maximize/restore preview, with manager Esc restoring a maximized preview before otherwise dispatching normal Yazi `escape`. Right Arrow enters directories but maximizes a visible file preview; Left Arrow restores a maximized preview before otherwise leaving to the parent directory. Preview ratio changes must dispatch Yazi's app-layer `app:resize` and rely on that native action's built-in reflow + `mgr:peek`; do not add a second delayed cache deletion/forced peek, because redundant image/PDF regeneration causes lag and flicker. Managed text wrapping must reflow to the new width. Keep image preview bounds large enough for a maximized pane, but do not claim arbitrary image upscaling: stable Yazi's built-in image renderer downsizes to fit and does not enlarge source images beyond their native pixel size. For maximized text previews, expose the managed `Select text [m c]` control; `m c` must also work directly on any highlighted text-like file without requiring maximize first. Use MIME when available plus a conservative text-extension/name fallback, warn instead of silently returning on unsupported files, clear the terminal before rendering, suspend Yazi into a blocking plain-text shell view, let terminal mouse selection work while Foot copies with Ctrl+Shift+C, and accept either Enter or Esc to return to Yazi. Do not globally remap Ctrl+C or enable terminal-wide auto-copy. The preview pane also reserves a compact bottom-right, non-overlapping clickable Nerd Font control using `󰹶` for maximize and `󰘕` for restore; it invokes the same maximize action and must not overlay preview content. The current-file pane reserves its own bottom row with a compact `󰞔` button while preview is visible and `󰞓` while hidden, positioned at the right edge immediately beside the preview pane; clicking it toggles preview visibility and must not cover file rows. `Ctrl+T` and `t t` create new tabs in the current directory, `Ctrl+W` closes the active tab while retaining last-tab quit confirmation, and `Ctrl+1` through `Ctrl+9` switch directly to Yazi tabs. Keep tab organization native: left-dragging a tab **live-reorders** it before Mouse1 release via adjacent `tab_swap` actions so intervening tabs shift naturally; use visible tab-name midpoints (including the final rightmost tab) and a short mouse deadband to avoid jitter. Style the active dragged tab distinctly with native text attributes and reset on release. Middle-clicking a tab pins or unpins the hovered tab using stable `tostring(tab.id.value)` without changing focus. Right-clicking a tab opens the existing native tab-name input for that hovered tab, including inactive tabs, and targets its stable ID without switching focus. Canceling or closing a tab while the input is open must not rename another tab. A pinned tab's monochrome Nerd Font `󰐃` inherits the exact active/inactive label color, reserves width before truncation, and remains visible with only one tab. `t r` renames the focused tab near the tab bar, preserving custom names in saved pins. Native left-drag reordering and tab hit-testing must retain their rendered geometry. `Ctrl+A` uses native `toggle_all` so an empty selection becomes select-all while an existing selection can be inverted, and `i` mirrors Tab for file information with `i` also closing the spot layer. Native Help must accept mouse-wheel scrolling without changing ordinary manager/preview wheel behavior. Keep context menus selection/type-aware, including native bulk rename for multi-selection, and expose `Open PCManFM-Qt here` on ordinary item/folder context menus without adding a keybinding. Preserve ordinary popup `Copy current directory path` via an exact CWD snapshot and native `ya.clipboard`, independent of selected items. Preview-pane right-click has a separate snapshot-target menu: a text/image/PDF preview targets the current hovered file, a directory preview child row targets that child, and blank directory-preview space targets the directory. Never use `Entity:click` for preview right-click, because it changes manager selection. Preview menu actions: text-like files offer `Open in Micro` and `Copy text contents`; files and folders offer `Copy file/folder to clipboard` with Wayland `text/uri-list` through the existing `wl-copy`, `Copy path` via `ya.clipboard`, `Open containing folder in PCManFM-Qt` (no unsupported `--select` promise), **`Open terminal here` for actual previewed folder targets only** (launching Awtarchy's default terminal in the snapshotted folder with POSIX-safe shell quoting), and snapshotted metadata `Details` Keep a compact native ` [t e]` terminal button at the bottom-left of the current file-list pane, using the existing Awtarchy terminal selector (`$HOME/.config/hypr/scripts/default_terminal.sh`). When `m x` maximizes preview and hides current/parent panes, show that same control at the bottom-left of the preview footer while retaining `m c` text selection and `m x` maximize controls. Register the buttons as native Yazi clickable children without interfering with outbound `d g` ripdrag. . Size-limit text copying at 8 MiB, recognize text via MIME plus conservative extension fallback, and preserve the exact clicked path when running actions. Mouse1 on the preview outside an open popup dismisses it like Esc and consumes the click; with no popup, the default native preview click behavior continues. For text/file clipboard commands, pass paths to `sh` through `Command:arg` positional arguments, percent-encode the URI bytes and do not interpolate raw paths into shell command strings.  Keep managed Yazi cell styling square: `theme.toml` removes rounded/powerline caps from tabs, mode/status cells, and current-pane indicator padding; custom context-menu borders use `ui.Border.PLAIN`, with an action-only body and no duplicated shortcut column/footer. `g m` opens the managed Linux mount menu using `udisksctl`/PolicyKit without collecting sudo passwords in Yazi. Git status signs must augment, not replace, the existing size/date linemode. Background task state should remain event-driven through `cx.tasks.summary`; `w` remains the native task manager key and clicking the active task status may open it. Managed Yazi plugins remain vendored in Awtarchy rather than introducing an implicit `ya pkg` network step during updates.


- Keep the Yazi preview controls self-teaching without changing the existing bottom-row architecture: the current-pane visibility control must show `󰞔 [m v]` while preview is visible and `󰞓 [m v]` while hidden; the preview-pane maximize control must show `󰹶 [m x]` normally and `󰘕 [m x]` while maximized. Keep the maximized text control as `Select text [m c]`. Reserve enough width for each shortcut hint and keep the maximize control from overlapping the text-selection control on narrow panes.
- Updating managed `.config/yazi/...` files must not require Yazi to be closed and must not terminate running Yazi processes. Existing sessions may continue using the old in-memory configuration until restarted. When an applied plan changes managed Yazi configuration, complete the update normally and print a concise restart notice afterward. Review-only mode remains non-mutating and does not need a restart notice.

- Yazi workspace state lives under `$XDG_STATE_HOME/yazi` (default `~/.local/state/yazi`), never release-managed dotfiles. Vendored `tab-workspaces.yazi` owns named group snapshots and independent per-pin records. `T`/`t g` toggle the Saved Tab Groups directory, `t s` saves the ordered unpinned tabs and focused tab with custom names, `t p` toggles a pin, and `t r` renames the focused tab. Loading groups respects Yazi's nine-tab maximum, gives saved group tabs priority, leaves overflow pins persisted but suspended, and must not create an extra blank tab. The Pinned Tabs collection provides activation/unpin without deleting filesystem targets. Startup restoration must preserve the original opening tab, verify asynchronous creation and associate `tab.id.value` rather than userdata pointer strings. Right-click pin actions must serialize the hovered stable ID in the plugin action's single argument payload. `Ctrl+W` on a pinned tab distinguishes closing only this session from unpin-and-close. Preserve Linux-native Foot mouse restoration, Wayland clipboard, preview, current file drag and tab drag behavior. The default official Arch `yazi` package is required for fresh installs and pre-apply maintenance updates; reconcile missing installations safely without rebuilding the overlay.

## Quickshell and desktop UI work

For Quickshell, bar, launcher, flyout, and quick-settings changes:

- inspect the actual QML component and its supporting scripts/state first;
- inspect shared singleton/state owners before introducing duplicate state;
- preserve existing edge/orientation behavior unless intentionally changing it;
- check top/bottom/left/right layouts when the feature is edge-sensitive;
- consider keyboard focus, pointer interaction, toggle/debounce behavior, spawn/despawn lifecycle, and multi-monitor state where applicable;
- prefer one existing source of state over duplicated QML/shell state;
- keep the Caps Lock bar indicator conditional and immediately before the idle inhibitor, with no visible slot while off and normal foreground styling while on;
- keep keyboard lock state shared across per-output bars and event-driven; do not replace the Caps Lock event path with timer polling;
- Keep Always Awake session-only unless the user explicitly clicks its visible lock control. Show that control only while Always Awake is active; unlocked uses normal foreground styling, locked uses the urgent/red theme color. Persist the locked state under Awtarchy state, restore Always Awake after a new session when locked, and clear persistence when the user unlocks it or disables Always Awake.
- do not assume visual correctness from static code inspection alone.

`FlyoutManager.qml` intentionally coordinates flyout focus/handoffs to avoid focus gaps and cursor/window focus side effects. Treat lifecycle changes there as behavioral changes and validate them with the focused flyout tests.

Use existing tests as regression guards and add focused coverage when a bug can be reproduced deterministically.

## Hyprland work

- Treat `config/hypr/hyprland.lua` as the current primary configuration format.
- Follow existing `hl.*` conventions instead of converting sections back to `hyprland.conf` syntax.
- Verify current Hyprland syntax and behavior when version-sensitive.
- Keep persistent global Floating Windows spawn-mode changes exclusively in Quick Settings; the bar indicator may open Quick Settings, but must not change the mode directly. Retain the distinct native focused-window float/tile controls in all compositors (Super+F, Alt+F, noalt Super+F, VM Super+Alt+F, and existing Hyprland mouse/title-bar controls). Do not bind a shortcut to persistent global floating-spawn mode. Preserve automatic floating rules, fullscreen, dragging, and resizing.
- Plugin behavior may depend on Hyprland/hyprpm ABI state. Inspect current plugin/reload helpers before changing plugin startup behavior.
- Do not resurrect temporary regression patches after upstream behavior no longer requires them.

## Packages and installation

- Package lists live in the current runtime implementation. Inspect them rather than copying package lists from documentation or memory.
- Distinguish official Arch packages, AUR packages, and Flatpak application IDs.
- Do not silently move a package between these sources.
- Maintainer-approved Umbriel migration: on an approved interactive update of a managed Umbriel installation, replace the exact AUR `umbriel-git` and `xdg-desktop-portal-umbriel-git` packages with their official Arch Extra counterparts automatically. Do not offer an Umbriel package-channel choice or separate replacement confirmations. Preserve the full system upgrade review, unrelated pacman questions, NVIDIA recovery, exact installed-name verification, and native config validation. The interactive updater may migrate one verified current user-owned Umbriel session in place after a save-work/restart warning; direct compositor management and foreign or multiple sessions retain the active-session guard. Stage the native-validated next-login profile transactionally, with Awtwall compatibility ensured first, and defer primary config acceptance until a fresh Umbriel login and repeat update. Never explicitly reload old Umbriel or restart its shell during migration. Never use blanket conflict approval or remove the Git packages in a separate transaction.
- Preserve laptop/desktop, GPU, filesystem, optional-package, and user-choice behavior unless the requested task changes it.
- A required Arch package download that fails with a confirmed HTTP 404 during updater preflight may trigger exactly one automatic full `pacman -Syyu --noconfirm` database refresh/system upgrade and one retry of the original install. Never use standalone `pacman -Sy`, never repeat the full upgrade after a second 404, and never launch automatic recovery for unrelated pacman errors. Preserve user configurations on failure and cover the recovery paths in CI.
- Feature dependencies declared in `REQUIRED_AUR_PACKAGES` are not optional picker choices. Fresh installs, package reconciliation, stable updates, and Git-testing updates must ensure those dependencies before applying managed configuration that requires them; keep optional/default AUR choices separate so users can still deselect non-required applications.
- Installation assumptions must remain compatible with minimal vanilla Arch and officially supported CachyOS; respect existing CachyOS drivers, mirrors, networking, login managers, and other user-owned state.
- RNNoise microphone suppression is optional and defaults off. Manage only `~/.config/pipewire/pipewire.conf.d/99-input-denoising.conf`; never overwrite unrelated PipeWire/WirePlumber config. Use the official `noise-suppression-for-voice` package and 48 kHz filter-chain form, default to mono, expose explicit mono/stereo/disable/restart controls, leave capture routing device-agnostic unless adopting an existing compatible explicit target, restart the active user PipeWire/WirePlumber stack after changes, validate the virtual `rnnoise_source`, and warn that active games/VOIP/browsers/recording applications may need restarting. When a live audio session is available, enabling RNNoise must remember the prior default microphone and select `rnnoise_source` as the default source; disabling must restore the remembered source when it is still available. Updates must skip the setup prompt when a healthy existing compatible RNNoise setup is already active and repair its default-source selection without pinning a physical capture device.

## Git workflow

Before Git writes, verify repository, current branch/ref, remote state, and the requested destination.

- Use testing branches when the user requests testing/isolation.
- If the user explicitly requests a direct `main` change, `main` is the target.
- Do not merge merely because a branch passes tests unless merge was requested or already authorized by the user's workflow instruction.
- Do not force-push, rewrite history, delete branches/tags/releases, or recreate published artifacts unless explicitly requested.
- Keep commit messages concise and human-readable.
- Preserve unrelated working changes.

## Releases and tags

### Mandatory open-work release gate

**No Awtarchy stable release may be published while any GitHub issue or pull
request remains open, except issues #229 and #295.** This includes draft PRs,
active regression investigations, and issues whose code is staged but not
runtime-confirmed. CI success and a mergeable PR never substitute for closing
required work with supporting evidence.

Before creating **any** new release/tag, query the live repository using
`GH_TOKEN=<authenticated-token> GITHUB_REPOSITORY=dillacorn/awtarchy python3
tests/release-tools/check-release-readiness.py`; its nonzero status is a hard
publication stop. Automated publishers must run that script **immediately
before the release write**, in addition to verifying full CI for the exact main SHA (an identical approved candidate SHA is sufficient),
release notes, target SHA and existing tag state. A failed API request or
ambiguous issue inventory blocks publication. No version increment, merge,
or temporary workaround bypasses this rule. Do not claim unfinished issues
are fixed to clear a release gate.

All historical one-use publishing workflows through v4.3.9 are retired so
cleanup cannot accidentally trigger republication of deleted old releases.
Future publishing workflows must implement the live release-readiness gate.
This does not retroactively unpublish v4.3.9 (published before the new gate).


### Standard stable release notes

Published GitHub and Forgejo Release bodies are the authoritative release notes for their respective publications. Do not maintain or recreate a top-level `RELEASE_NOTES/` directory or commit per-version release drafts to the repository. Prepare proposed notes and retrieve the previous published stable body into temporary files for validation and publication. Historical release-note samples used by regression tests belong only under `tests/fixtures/`.

Inspect the latest published stable release for release-specific context, but do not blindly copy its structure, length, or repeated setup text. `INSTALL.md` and `UPDATING.md` are the canonical user instructions for installation and maintenance; release notes should link to them instead of duplicating them.

A normal Awtarchy stable release body must include:

- an H1 release title beginning with `# Awtarchy vX.Y.Z`; any descriptive suffix such as `Yazi` or `Quickshell` must match the actual GitHub Release title and must not be hard-coded to one component;
- a short overview of the release;
- an **Install and update** section linking to the canonical `main` versions of `INSTALL.md` and `UPDATING.md`; it may also include `awtarchy update` inline for convenience;
- feature/change sections appropriate to the release;
- no **Post-release updates** section or placeholder. Managed configuration is delivered from immutable published release tags, so any merged change to release-managed configuration that users should receive through normal stable update/reset must be published as a new patch/minor/major release first.

Write release notes in the maintainer's natural voice: plain, concise, user-facing English that sounds like a developer explaining the release to users, not an engineering audit. Prefer a short overview and brief, categorized bullets describing what was added, fixed, removed, or materially improved and how to use it. Explain technical details only when a user needs them to understand a change, compatibility limitation, or required action. Do not pad the notes with implementation terminology, internal test details, or repeated assurances.

**Compare the final release candidate against the previous publicly published stable release.** Verify the actual release-to-release diff and describe only net user-visible changes that ship in the new release. A feature introduced in this development cycle is new, even if it was repeatedly revised before release. Do not list fixes to bugs introduced and resolved during that same cycle, intermediate designs, private testing-release replacements, failed CI runs, reverted work, or development chronology. Do not describe something as a fix or improvement to an existing feature unless users of the prior public stable release could have experienced the old behavior. Summarize the final feature once. Apply this rule to both private Forgejo and public GitHub stable release notes, using the previous public stable release as the baseline rather than a private iteration of the upcoming version.

Maintainer decision (2026-12-10): stable release notes are a user-facing changelog, not a validation report. Omit the Validation section, test counts, internal CI status, maintainer testing anecdotes, private development infrastructure and maintainer-only migrations. Keep required installation/update links and only consequential limitations or migration instructions that affect users of this release. Record mandatory CI, runtime coverage and readiness evidence separately in private review/CI records; all pre-publication checks remain mandatory. Historical release notes may retain their original Validation sections. No arbitrary word-count ceiling; longer notes are justified only by meaningful release scope or information users actually need.

Installation and update procedures belong in `INSTALL.md` and `UPDATING.md`. Repeat procedural detail in release notes only when that release itself changes the procedure and users need migration-specific instructions.

### Mandatory stable release gate

Release-note structure is enforced mechanically. Do not rely on memory or a manually repeated checklist when creating or editing a stable release.

Before any `gh release create` or `gh release edit` operation:

1. Save the proposed release body to a file.
2. Save the latest published stable release body to a second file for context/comparison.
3. Run the permanent validator and require a zero exit status:

```bash
python3 tests/release-tools/validate-stable-release-notes.py \
  --version vX.Y.Z \
  --title "Awtarchy vX.Y.Z <release theme>" \
  --notes /path/to/proposed-release.md \
  --previous /path/to/previous-stable-release.md
```

A release bridge or other automated release writer must run this validator as a hard pre-write dependency and pass the actual GitHub Release title with `--title`. If validation fails, the release write must not execute. The validator enforces the versioned H1/title match plus objective structure such as canonical guide links; Validation is not required (historical notes remain valid), and the retired Post-release updates section remains forbidden; it must not impose an arbitrary word-count limit.

After publishing or editing a release, re-read the complete published body into a file and run the same validator against that published body before declaring the release complete. Continue to verify the release name, draft/prerelease state, target commit, and tag SHA separately; release-note validation does not replace tag/target verification.

`tests/test-stable-release-notes-validator.sh` and `tests/test-install-update-docs.sh` are the permanent regression guards for this contract. Update the validator and its tests together when the intentionally supported stable-release structure changes.

A GitHub release, Git tag, branch, release notes body, and repository documentation are different targets.

Do not use post-release release-note entries as a delivery mechanism. Awtarchy stable update/reset/review reads managed configuration from immutable published release tags; editing an existing release body does not change the files users receive. If a merged change affects release-managed configuration and should reach normal users, publish a new semantic stable release after the change is tested and approved. Runtime/maintenance-command fixes may still refresh from `main` where the current architecture explicitly supports that independent lifecycle, but they must not be presented as a "post-release patch" to the previous configuration release.

When working on a release:

- identify the exact release/tag first;
- inspect the published target where possible;
- edit only the requested release artifact;
- do not move or recreate a tag just to change release notes;
- do not substitute `README.md` for release notes;
- do not increment the version unless explicitly requested;
- verify the published release state after modification.

### Editing an existing published release body

Use an authenticated direct Release API or `gh release` CLI operation with explicit approval for the exact existing release. Do not create GitHub Actions release bridges or substitute another ref, README edit, or recreated tag. Use the maintainer-approved OMV `gh` CLI procedure for GitHub release writes; the private publisher delivers source commits only.

- Before writing, record the exact release name, target, and tag SHA with `gh release view` and authenticated tag lookup. Preserve unrelated release-note sections.
- Run the mandatory release readiness and release-note validators from the current checkout before editing.
- Edit only the existing body with `gh release edit <tag> --notes-file <file>` or the corresponding direct API.
- Re-read the complete published body, rerun the note validator, and verify the tag SHA and release metadata remain unchanged.

Release/update behavior may include post-release runtime changes from `main`; inspect current implementation and release state rather than assuming the tag contains every updater fix.

## Live update acceptance

For an active managed Sway or Umbriel session, the component journal must remain recoverable through native config reload, exact Quickshell profile restart, IPC readiness and the keep/rollback decision. The primary update must not finalize before this decision. Keep inactive component updates separate after acceptance; never claim an inactive session was tested live. Preserve custom manager files, reject foreign sessions, and report incomplete recovery rather than claiming rollback. Noninteractive or explicit yes updates must not prompt. This is managed-file rollback, not a package or arbitrary application-state rollback.

## Validation strategy

Choose validation that can actually prove the requested claim.

### Always useful

- inspect the final diff/change;
- verify the exact target after writing;
- run `git diff --check` when operating in a local checkout or equivalent whitespace validation when available.

### Bash

For changed Bash files, use relevant combinations of:

```text
bash -n <changed-file>
shellcheck <changed-file>
```

Respect existing project-specific ShellCheck exclusions from CI rather than "fixing" deliberate patterns blindly.

### User-facing troubleshooting commands (Bash and Fish)

Awtarchy supports Arch Linux and CachyOS; never assume the user's interactive shell is Bash. CachyOS users may run Fish. Prefer commands whose outer syntax works in both shells (for example a direct `python3 -c '...'` command). When Bash syntax is required, provide an explicit, correctly quoted `bash -c '...'` invocation, with substitutions, Bash variable expansions, traps, subshells and any heredoc entirely inside the Bash program. Do not paste Bash-only assignments, subshell groups or heredocs directly into Fish. Do not tell users to change their login shell, replace their interactive shell, or run exit/logout. Preserve the interactive session on error. Check paste-ready diagnostics with both Bash and Fish when available; if a shell could not be checked, disclose that limitation. For Discord handoffs, provide literal fenced code blocks that can be copied intact. Keep read-only diagnostics separate from changes, narrow their output to relevant non-secret fields, and request only evidence that materially affects the next decision.

### Tests

Run the narrowest directly affected test(s) first, then broader tests when the scope warrants it.

For every behavioral change, establish the failure and expected invariant before editing. Prefer executable regression tests against the real changed scripts/helpers or rendered QML with isolated HOME/XDG state and controlled IPC/package fixtures, rather than tests that only search source text. Include the relevant negative paths and combinations: fresh install vs old/customized state, repeat updates and rollback, missing/malformed state, failed and interrupted writes, concurrency, legacy/current preference schema, monitor changes, multi-output isolation, compositor differences, and Bash/Fish entrypoints. Use deterministic fixtures, bounded process waits and explicit expected outcomes; protect the user's real filesystem, packages, display and session. Verify that unrelated valid preferences remain unchanged and fail closed on privacy/security-sensitive errors. Preserve intentional immediate controls separately from explicit-save drafts.

Use evidence tiers appropriate to the change: syntax/static checks; real backend execution and fault-injection; actual generated compositor configuration validation; headless/nested compositor or disposable VM integration where available; then physical desktop/hardware testing only when necessary. Report what each tier proves and what it cannot prove. Prefer a compact consolidated manual test only for remaining runtime risks after automated validation. Do not claim a simulated run is a full desktop or hardware test, or that any suite proves absence of all bugs. If a bug is found, retain a regression reproducer and add it to the relevant CI path with the fix; do not weaken or bypass tests just to pass CI.

Relevant test families include, but are not limited to:

- installer/command/updater integration;
- Quickshell lifecycle and production readiness;
- updater migration/bootstrap behavior;
- Git-testing mode and stable-release separation;
- bar/flyout/input behavior;
- battery/network/audio helpers;
- security boundaries;
- troubleshooting;
- Lua validation.

Private validation runs on Forgejo only. Do not create or enable GitHub Actions workflows, automated issue publishers, or unattended release publishers. Use the explicitly dispatched private publisher for approved GitHub delivery as specified above. The historical complete validation inventory remains in Git at commit `61324849d4b3f3a0cda97beb67a8e8ea07b32510` (the former `.github/workflows/` directory). Port and verify applicable tests locally or in Forgejo; focused private CI is not full validation. Use scoped development checks according to the verified push diff. Choose the smallest validation scope that establishes the requested claim. Do not dispatch full CI for release metadata edits, prose-only instructions, or isolated release-note tooling changes. Review the exact diff and reuse a verified full baseline when runtime and security boundaries are unchanged. Published release-body edits require the note validator, authenticated readiness and tag/metadata readback, not application CI. Documentation/AGENTS.md changes require diff and relevant document/link checks; release-note validator/test changes require their dedicated regression tests. The maintenance profile covers these paths and the scope-selection contracts (review changes to CI routing explicitly; never use the exemption for changes to runtime test coverage, runner isolation or credential handling). Prefer the trusted scoped review branch `agent/awtarchy-docs-ci` for maintenance pushes with a known previous SHA. During implementation and maintainer desktop testing, use focused tests first, including the directly affected regression and any generated metadata/checksum assertions. Do not repeatedly dispatch full integration/native Arch CI after each development correction. An explicitly authorized testing-only fast-forward to private `main` may precede complete release CI: review the exact candidate, perform available focused checks, disclose failures and unrun checks, and keep publication blocked. This exception is not permission to merge without approval, ignore known unsafe behavior, weaken tests, or bypass necessary security/installer/updater validation before testing; run broader checks earlier when concrete risk requires them. Once the maintainer confirms the desktop update is satisfactory, run full integration and native Arch once on the final stable release candidate before release approval. Reuse exact successful runs, and rerun affected validation if the candidate changes. Unknown ancestry, file-type or mode changes fall back to full validation when needed to establish safety or release readiness. Manual dispatch of the existing integration workflow deliberately means full validation; do not dispatch it for a scoped maintenance task. Every new stable release still requires full integration and native Arch evidence at the exact approved release revision plus the release gate. Fast-forward only and reuse exact successful candidate evidence: no repeat CI merely because a ref changes. For non-runtime maintenance publication, reuse the full baseline and exact scoped candidate run through the publisher's reviewed path policy. Never substitute a scoped pass for required full validation; document unavailable coverage.

Failure diagnostics remain local; do not reintroduce hosted automated issue reporting, pending submission prompts or network submission hooks. Historical client releases and deployed service retirement are separate from source changes.

### Runtime claims

Static checks, syntax validation, lint, and CI do not automatically prove interactive Hyprland/Quickshell runtime behavior.

If a claim depends on real compositor, hardware, suspend/resume, GPU, display, audio, Bluetooth, battery firmware, or other host-specific behavior:

- exhaust available automated checks first;
- distinguish simulated/tested behavior from real runtime confirmation;
- use user-provided runtime output as evidence;
- request the smallest consolidated runtime test only when tools cannot prove the behavior.

Do not call a runtime issue fixed merely because the code looks correct.

## Security and privilege boundaries

Awtarchy contains privileged installation and helper paths.

- Preserve privilege dropping and target-user resolution behavior.
- Treat sudoers, root helpers, system paths, permissions, and command execution boundaries as security-sensitive.
- Do not weaken validation merely to make a test or install path easier.
- Inspect `tests/test-security-boundaries.sh` and relevant helper-specific tests when changing privileged behavior.
- Never expose credentials, tokens, SSH keys, or secrets in logs, commits, release notes, or responses.

## Documentation discipline

Documentation should describe the current project, not remembered historical architecture.

- Keep human-facing docs, menus, help, alerts and commit/release notes concise. Preserve essential safeguards and detailed technical context in reference guides. In README documentation lists, link guides by their exact filenames and add short descriptions.
- Keep install directions consistent with the supported fresh-Arch installation model.
- Distinguish stable release instructions from unreleased `main` behavior.
- Do not claim a feature is released merely because it exists on `main`.
- When documentation and implementation diverge, determine which is intended before changing either.

## Maintaining this file

This is a living guide, not an inventory of every feature.

Update `AGENTS.md` when any of these materially change:

- architecture or major entrypoints;
- ownership of shared/persistent state;
- managed-vs-user-owned configuration boundaries;
- updater, stable-release, or Git-testing model;
- security/privilege boundaries;
- important compatibility invariants;
- required validation strategy;
- a recurring agent mistake reveals a missing project rule.

Do not update it merely because a normal UI feature, label, package, animation, or localized implementation detail changed unless that change establishes a durable rule future agents need to know.

Prefer durable rules and pointers to source-of-truth files over exhaustive inventories. Do not turn this file into a changelog, package manifest, or duplicate of the README/tests.

The goal is simple: give an unfamiliar agent enough verified project context to avoid damaging assumptions, then make it inspect the actual target before it acts.

- Sway native config is staged to `~/.config/sway/awtarchy/config/config`, outputs to `~/.config/sway/awtarchy/config/outputs`, and native adapter scripts to `~/.config/sway/awtarchy/scripts/`. The old `awtarchy-trial` profile must remain intact during upgrades. `sync.py` may copy only verified or personalized old data to the new tree; it must not replace an untracked native include or user-owned output.
