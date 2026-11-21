# Compositor utility audit (issue #356)

This inventory is based on the current repository sources. It distinguishes
small shell launchers from scripts where Bash would add fragile JSON/TOML
parsing, extra processes or weaker file-safety checks.

The installed locations are presently
`~/.config/sway/awtarchy-trial/` and
`~/.config/umbriel/awtarchy/`. They are **historical paths**, not the
proposed #354 layout. Shared, non-compositor-specific utilities should
progressively move to `~/.config/awtarchy/scripts/` (see #355).

## Sway

| Python source | Current purpose | Decision |
| --- | --- | --- |
| `focus-cycle.py` | Traverse focused workspace's tiling + floating IPC tree | **Keep Python:** structured JSON and exact window identity |
| `idle-manager.py` | Exact swayidle instance identity, locking, signal/state handling | **Keep Python:** lifecycle and failure isolation |
| `import-hypr-monitors.py` | Guarded initial display-only import, mode/connector validation and backup | **Keep Python:** safe decimal parsing, source inspection, atomic updates; no general config translation |
| `keyboard-state.py` | Read Caps Lock LEDs and emit Quickshell JSON | **Bash candidate, low priority:** already 13 lines with no child processes; a shell rewrite must be measurably simpler and preserve JSON shape |
| `mime-parity.py` | Default-app/MIME state reconciliation with ownership checks | **Keep Python:** structured state, safe writes |
| `monitor-info.py` | Transform Sway JSON output/workspace IPC to Quickshell contract | **Keep Python:** field/type normalization; a shell port adds `jq` |
| `portal-chooser.py` | Exact portal-provided screencast selection protocol | **Keep Python:** input boundaries, timed UI and escaping |
| `quicksettings.py` | Structured status and native action routing | **Keep Python** until a smaller native adapter interface exists |
| `render-manager.py` | Source-text transform of Hyprland manager into Sway variant | **Retire/consolidate candidate** under #355; not a Python-to-Bash rewrite |
| `render-quickshell.py` | Render native Sway Quickshell QML from shared shell | **Keep Python** pending replacement with stable shared QML/adapter interfaces |
| `stage-hyprland.py` | Managed-file preservation/atomic staging | **Keep Python:** ownership/safety |
| `sync.py` | Sway file manifest, baseline hashes, backups, upgrade validation | **Keep Python:** structured state and atomics |
| `toggle-utility.py` | Exact app identity, focus and floating/tiled lifecycle | **Keep Python:** Sway IPC JSON and race handling |
| `workspace-state.py` | Traverse authoritative workspace/container hierarchy | **Keep Python:** recursive JSON tree |

## Umbriel

| Python source | Current purpose | Decision |
| --- | --- | --- |
| `floating-windows.py` | Persist session floating preferences with locks | **Keep Python:** state and serialization |
| `migrate.py` | Interpret compatible installed display layouts | **Keep Python**, but **limit output to displays only** as in draft #359 |
| `mode-control.py` | Submap switching, bar state and IPC confirmation | **Keep Python:** consistency and structured results |
| `monitor-info.py` | Transform Umbriel outputs/workspaces IPC to Quickshell JSON | **Keep Python:** typed JSON normalization |
| `render-manager.py` | Rewrites Sway/Hyprland manager for Umbriel | **Retire/consolidate candidate** under #355 |
| `render-quickshell.py` | Umbriel Quickshell generation using Sway transformation | **Keep Python** until native shared QML adapters exist |
| `resize.py` | Dwindle geometry, active window and socket-based IPC | **Keep Python:** geometry, exact action boundaries |
| `screenshare-guard.py` | Safe application capture exclusion | **Keep Python:** structured policy and locking |
| `sync.py` | Umbriel atomic staging, checksum baselines, generated includes | **Keep Python:** parsing, preservation, renderer coordination |
| `theme-colors.py` | Convert theme state to native TOML/colors | **Keep Python:** structured parsing and atomic persistence |
| `toggle-utility.py` | Exact floating application identity and launch verification | **Keep Python:** window lifecycle, structured IPC |
| `workspace-events.py` | Persistent event socket, emit changed Quickshell state | **Keep Python:** event-driven state, not polling loops |
| `workspace-nav.py` | Select named workspaces across outputs using Umbriel IPC | **Keep Python:** JSON and error handling |
| `workspace-state.py` | Read Umbriel workspace/window records | **Keep Python:** structured IPC |

## Script placement policy

- **Shared:** pure default-application preferences, generic sound preferences,
  common configuration state helpers, and proven compositor-neutral launching.
  The first implementation is `config/awtarchy/scripts/default_applications.py`
  in draft #361; it installs at `~/.config/awtarchy/scripts/`.
- **Native:** IPC clients, session/window focus, output discovery, floating
  behavior and socket subscribers. Keep these local to the compositor.
- **Bash:** straightforward process launching, shell IPC command dispatch,
  session wiring and environment handling. Avoid a second Python wrapper
  when the existing Bash helper is already complete.
- **Python:** JSON/TOML parsing, checksum baselines, atomic file preservation,
  multi-step window identity and event/socket logic. Replacing this with
  grep/sed-based parsing increases risk.
- **Consolidation priority:** remove duplicated manager/QML source rewriting
  only after a stable shared Quickshell manager interface can preserve
  Hyprland, Sway and Umbriel behavior; do not swap it for a longer Bash
  text-rewriting script.

## Regression and performance gates

Existing targeted tests are under `tests/test-sway-*.py`,
`tests/test-umbriel-*.py` and `tests/test-compositor-migration.py`.
Before replacing an individual helper, add before/after fixtures for malformed
JSON, missing IPC, unusual app IDs, escaping, concurrent operations, exact
focus identity, and user-edited state. Measure process-start latency and
utility responsiveness on the **same host/session** before claiming a speedup.
Static CI alone cannot prove gaming/GUI runtime improvement.

This audit **does not authorize** a broad Python-to-Bash rewrite or a
directory move without the preservation-first work in #354/#355.
