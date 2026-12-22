# Yazi development

Agent-facing behavioral specification for Awtarchy's managed Yazi file
manager. This was relocated from `AGENTS.md` (v4.8.3 cycle) so the
always-loaded project instructions stay focused on cross-cutting rules; read
this document whenever changing Yazi configuration, Lua, keymaps, themes, or
plugins. The durable ownership/updater/package invariants that affect the
updater and installer also remain summarized in `AGENTS.md` ("Yazi").

User-facing customization instructions live in `YAZI_CUSTOMIZATION.md`.
Regression coverage: `tests/test-yazi-custom-extension.py` and
`tests/test-yazi-installation.sh`.

## Ownership and update boundaries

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

Updating managed `.config/yazi/...` files must not require Yazi to be closed
and must not terminate running Yazi processes. Existing sessions may continue
using the old in-memory configuration until restarted. When an applied plan
changes managed Yazi configuration, complete the update normally and print a
concise restart notice afterward. Review-only mode remains non-mutating and
does not need a restart notice.

Managed Yazi plugins remain vendored in Awtarchy rather than introducing an
implicit `ya pkg` network step during updates.

## Rename and input text selection

WGDot-aligned input editing: Ctrl+A resets an old visual anchor and selects
the entire field; Backspace/Delete remove only the active visual selection or
their usual single character, with a final native `insert` clearing a pending
delete operation. Ctrl+Z dispatches `escape`, `undo`, `insert --append` so
native text undo works within unsubmitted Yazi rename/create/tab-name prompts;
it must never be bound in manager mode or represented as undo for committed
filesystem changes. Plain Left/Right, Ctrl+Left/Right and Home/End continue
canceling selection before movement. Ctrl+T creates a tab from an explicit
current-folder target through `AwtarchyYaziCreateCurrentTab()` (Yazi
`tab_create` with `raw = true`) so the new tab automatically follows its
folder name instead of inheriting the source tab's custom name. Keep current
word-selection bindings, including the known Yazi stable reverse-direction
off-by-one limitation (`NCTH yes` can select `H yes` / `NCTH y` when
reversing Ctrl+Shift+Arrows). Native Yazi input selection and Foot terminal
mouse-selected text are separate; do not claim mouse selection cancels the
prior Ctrl+A visual anchor without an upstream input API. Preserve
Awtarchy-specific Foot, Wayland clipboard, tab manager, and mouse-restore
integration.

Yazi native single-file Rename from lowercase r, F2, and item context menu
temporarily disables Yazi's terminal mouse reporting so Foot can drag-select
displayed text with the pointer; Ctrl+Shift+C copies terminal selection and
Ctrl+Shift+V pastes through the terminal. Yazi's own Shift+Left/Right selects
characters; Ctrl+Shift+Left/Right extends by one adjacent word per press
(using the same native `backward lean` / `forward lean --end-of-word`
boundaries as Ctrl+Left/Right), maintaining the visual selection anchor.
Rightward selection starts with `move 1` before `visual` to account for
Insert-to-Normal cursor offset. Do not map these shortcuts to
`move bol`/`move eol`. Ctrl+C uses native input yank rather than the
manager's file-URI copy, and Ctrl+V uses native input paste. Ordinary cursor
movement (arrows, Ctrl+arrows, Home/End) restores insert mode after visual
selection so terminal paste works without reopening Rename. **Do not use
plain input-layer lua for Esc/Enter restoration:** Yazi ignores it in input
Insert mode; use `app:lua "AwtarchyYaziRenameRestoreMouse()"` before input
close/submit/escape. Preserve all four native mouse tracking modes, restore
on input Esc/Enter/Ctrl+[, never release reporting for bulk rename, retain
native collision checks and manager click behavior, and do not override
Root:click(). This feature uses the existing Foot terminal clipboard and must
not change global terminal bindings, Wayland file clipboard handling, or
launch persistent helpers.

## Linemode, sorting and status

- `config/yazi/init.lua` defines `Linemode:size_and_mtime`, and
  `config/yazi/yazi.toml` selects it so normal rows show Yazi-readable file
  size plus compact `M/D/YY` modified date metadata. Ordinary directories
  default to natural-name sorting with directories first; entering exactly
  `~/Downloads` applies modified-time newest-first through Yazi's native
  `sort` action without changing the custom linemode, so opportunistic folder
  counts remain visible. Keep manual native comma sorting available. Keep
  detailed modified date/time in the bottom status for only the highlighted
  item, default that clock to 24-hour time, and preserve the `m t` 24h/12h
  toggle with its Help description. Persist the choice through Yazi's retained
  DDS static message `@awtarchy-yazi-time-format`; do not add a parallel
  hard-coded state file or filesystem polling. Keep the Lua implementation
  aligned with Arch's current stable Yazi API rather than assuming nightly
  behavior; Yazi 26.9.1 exposes row mtime as `self._file.cha.mtime` and
  highlighted-item mtime as `hovered.cha.mtime`.
- Git status signs must augment, not replace, the existing size/date linemode.
- Keep managed Yazi cell styling square: `theme.toml` removes rounded/powerline
  caps from tabs, mode/status cells, and current-pane indicator padding; custom
  context-menu borders use `ui.Border.PLAIN`, with an action-only body and no
  duplicated shortcut column/footer.

## Navigation, selection and manager mouse

- Preserve native Yazi `a` create, `/` find, `n` next match, `N` previous
  match, lowercase `g` Go To prefix, `gg` top, and uppercase `G` bottom
  behavior. Use native `arrow prev` / `arrow next` for wraparound Up/Down and
  `k`/`j` movement through `AwtarchyYaziArrow`, so pending Shift ranges are
  discarded before moving; do not add custom navigation hacks for Caps Lock
  mistakes.
- Keep Yazi Enter context-aware: Enter descends into a highlighted directory
  and otherwise opens the highlighted file normally. Preserve normal
  single-click selection. A second left-click on an already highlighted item
  must not act until Mouse1 is released: releasing on a directory enters it,
  releasing on a file opens it, and starting a drag cancels that pending open.
  Middle-clicking a directory opens it in a new Yazi tab. Left- or
  right-clicking the visible current-directory header path copies the current
  directory through native `copy dirpath` and shows a short
  `Copied to clipboard: <path>` notification. Right-clicking an
  already-selected item must preserve the full selection; right-clicking an
  unselected item must collapse the action target to that item. On Linux,
  right-click actions use the same compatibility-first custom Lua `Modal`
  pattern proven on Windows: `Current:click()` / `Entity:click()` open
  `AwtarchyYaziContextMenu`, the modal renders and clicks rows directly, and
  upstream `Root:click()` remains untouched so Yazi discovers the modal through
  its native `reflow()` routing. `Root:move()` may forward hover movement while
  the menu is visible. Do not route the context popup through `ya.which()`, do
  not replace `Root:redraw()`, `Root:layout()`, or `Root:reflow()`, and do not
  inject or reserve popup geometry inside Current/Parent panes. Context-menu
  rows must stay action-only and directly mouse-clickable; keyboard shortcut
  directions belong in Yazi Help instead of duplicated inline columns or a
  clipping-prone footer. Every ordinary item/folder context menu must expose a
  `Help` action that opens native Help.
- Keep `Ctrl+C`/`Ctrl+X`/`Ctrl+V` on Yazi copy/cut/paste semantics, with
  `Ctrl+C` also mirroring file URIs to the Wayland clipboard through the
  existing `wl-copy` path; do not reuse `Ctrl+X` as clear-selection. Keep
  `Ctrl+Space` as individual keyboard toggle selection. Shift+Up/Down now draws
  a transient inclusive highlight (not a native selection); **Space commits**
  the entire range through Yazi's native visual selection mode and restores
  normal mode, **Esc cancels** just the preview without changing
  already-selected files, and ordinary Up/Down or j/k cancels the preview
  before continuing native wraparound navigation. Normal Space outside the
  preview still toggles the hovered file. Use the stable Yazi `cx.tabs.idx` and
  `ipairs(cx.active.current.files)` for range positions and validate hovered
  item/cwd/tab before commit; do not infer modifier key-release events. Stable
  Yazi currently parses Ctrl/Shift mouse modifiers internally but does not
  expose them to Lua, so do not claim Ctrl+click or Shift+click support until
  that API exists. Do not replace manager `Esc`: it must retain upstream
  cancel/clear behavior.
- `q` provides the managed quit-or-mark chooser: `q q` sets a session-only
  Quick Mark, `q y` confirms ordinary quit, and `q n`/Esc cancel. `Q` toggles
  Quick Mark and the per-tab return directory, while `g q` jumps to the mark
  and `g Q` performs confirmed quit without writing the cwd file. Other
  confirmation dialogs keep their native controls. Because `Ctrl+C` is
  repurposed from upstream tab-close to file copy, keep `Ctrl+W` as the
  replacement: close the current tab when multiple tabs exist, otherwise use
  the same quit confirmation. Multi-selection status may show only the cheap
  selected-item count, not recursive aggregate size.
- Keep `d d` and physical `Delete` on the managed two-row delete modal:
  `Move to trash` is selected by default, Up/Down moves between it and
  `Permanently delete...`, Enter submits the highlighted row, Esc cancels, `y`
  selects trash, and `D` selects permanent delete. Outside the modal, `y` must
  remain normal Yazi yank/copy and `D` must remain the direct native
  permanent-delete path. The trash row is itself the confirmation and may use
  forced trash; the permanent row must still invoke Yazi's native
  permanent-delete confirmation.
- `Ctrl+A` uses native `toggle_all` so an empty selection becomes select-all
  while an existing selection can be inverted, and `i` mirrors Tab for file
  information with `i` also closing the spot layer. Native Help must accept
  mouse-wheel scrolling without changing ordinary manager/preview wheel
  behavior. Keep context menus selection/type-aware, including native bulk
  rename for multi-selection, and expose `Open PCManFM-Qt here` on ordinary
  item/folder context menus without adding a keybinding.
- Keep blank-space actions on native create/paste plus Awtarchy's existing
  default-terminal resolver in the current directory, and keep `t e` as
  Terminal-here keyboard parity. Use stable `Entity:click()` /
  `Current:click()` / `cha.is_dir` APIs for manager mouse routing. Keep
  context-menu mouse handling narrow and direct: the Modal child owns only its
  own rows, while all ordinary clicks continue through upstream Root/manager
  routing. Do not add a context-specific `Root:click()` bridge, do not reserve
  rows, mutate Root layout, or inject the popup into Current/Parent panes.

## Collections: recents, bookmarks, search

- Keep `g r` as file-only recently-opened history: record only files actually
  opened through managed Yazi open paths, including Enter/double-click/Open
  with, never directory navigation; plugin command arguments must preserve full
  local/network paths rather than dropping arguments after the plugin verb;
  retain up to 1000 newest unique paths in
  `~/.local/state/yazi/awtarchy-recent-files.txt` (or
  `$XDG_STATE_HOME/yazi/...`) and materialize them on `g r` into the real local
  folder `$XDG_STATE_HOME/yazi/collections/Recently Opened` (falling back to
  `~/.local/state/yazi/...`); Enter/second-click resolves the marker and
  reveals the real file, middle-click opens its parent in a new tab and reveals
  it, deleting a marker removes only the recent-history entry, stale targets
  are pruned on activation, and DDS remains only live cross-instance state
  fan-out. Do not reintroduce a custom VFS provider for this collection.
- Keep the extended Yazi file-manager UX self-contained and stable-API
  compatible: `g b` explicitly enters the persistent bookmark collection, while
  uppercase `B` toggles that collection and returns to the exact source
  directory remembered per Yazi tab; lowercase `b` bookmarks/unbookmarks the
  highlighted real file or folder, and the blank-space/current-folder context
  menu may use `B` for the current directory. `g r` explicitly enters Recent
  files, while uppercase `R` toggles Recents with the same per-tab return
  behavior; lowercase `r` is Rename and `F2` remains an alias. Keep `g` for
  Go/navigation semantics and do not restore `g B` as a bookmark mutation
  binding; precise file/folder bookmarking remains available from the managed
  item context menu; keep up to 1000 bookmarks in
  `~/.local/state/yazi/awtarchy-bookmarks.txt` (or
  `$XDG_STATE_HOME/yazi/...`), represent bookmarked directories as marker
  directories and files as marker files, make Enter/second-click resolve the
  marker and navigate to the real target without opening bookmarked files,
  middle-click open the target in a new tab, and deleting a marker remove only
  the bookmark entry. Do not reintroduce a custom VFS provider for this
  collection; DDS only fans live changes across running instances.
- `Ctrl+F` opens a compact `Name search` / `Content search` chooser and
  dispatches Yazi's native `search` action with `via = "fd"` / `via = "rg"`;
  `fd` is a required Arch dependency because native `s` and managed filename
  search rely on it. Fresh install must guarantee it, and stable/Git-testing
  updates must install it before applying a target that contains the managed fd
  search; package reconciliation must also classify it as required when missing.
  Do not model fd/rg as plugins.
- `g m` opens the managed Linux mount menu using `udisksctl`/PolicyKit without
  collecting sudo passwords in Yazi.
- Background task state should remain event-driven through `cx.tasks.summary`;
  `w` remains the native task manager key and clicking the active task status
  may open it.

## Header, tabs and window chrome

- The header breadcrumb is clickable: navigating upward by clicking an ancestor
  may retain the former deeper path as a dim forward trail, which must clear
  when navigation leaves that path. Render active header command suffixes such
  as `(filter: ...)`, search, and find in a distinct command color rather than
  the cwd color.
- Preserve native visual selection on `v` and native paste on `p`; use `m v` to
  toggle the preview pane and `m x` to maximize/restore preview, with manager
  Esc restoring a maximized preview before otherwise dispatching normal Yazi
  `escape`. Right Arrow enters directories but maximizes a visible file
  preview; Left Arrow restores a maximized preview before otherwise leaving to
  the parent directory.
- `Ctrl+T` and `t t` create new tabs in the current directory, `Ctrl+W` closes
  the active tab while retaining last-tab quit confirmation, and `Ctrl+1`
  through `Ctrl+9` switch directly to Yazi tabs. Keep tab organization native:
  left-dragging a tab **live-reorders** it before Mouse1 release via adjacent
  `tab_swap` actions so intervening tabs shift naturally; use visible tab-name
  midpoints (including the final rightmost tab) and a short mouse deadband to
  avoid jitter. Style the active dragged tab distinctly with native text
  attributes and reset on release. Middle-clicking a tab pins or unpins the
  hovered tab using stable `tostring(tab.id.value)` without changing focus.
  Right-clicking a tab opens the existing native tab-name input for that
  hovered tab, including inactive tabs, and targets its stable ID without
  switching focus. Canceling or closing a tab while the input is open must not
  rename another tab. A pinned tab's monochrome Nerd Font `󰐃` inherits the
  exact active/inactive label color, reserves width before truncation, and
  remains visible with only one tab. `t r` renames the focused tab near the tab
  bar, preserving custom names in saved pins. Native left-drag reordering and
  tab hit-testing must retain their rendered geometry.

## Drag, clipboard and archives

- ZIP creation/extraction stays in Yazi Lua, uses the managed official Arch
  `7zip` package directly, avoids destructive archive-name collisions, and
  exposes both extract-here and extract-to-folder.
- Internal drag-to-folder stays in Yazi: Mouse1-down captures either the
  clicked unselected item or an already-selected group; `Current:drag()` starts
  a dim terminal-native filename/count ghost (clearing prior ghost rectangles),
  cancels pending click-open, and valid release over a directory in the current
  pane or left parent pane offers an adjacent Copy/Move menu via native Yazi
  tasks. The parent pane treats folder rows as destinations, file rows and blank
  space as their containing parent directory, and rejects collection markers,
  same-directory no-ops, and descendants of dragged folders. The Copy/Move menu
  labels destination folder names and supports Up/Down, Enter, Esc, without
  repurposing Alt+C/Alt+M or Left. `d p` opens the same Copy/Move menu to parent
  from current selection or hovered item. Esc cancels an active drag/menu
  without moving files or clearing the existing selection.
- Outbound OS drag is intentionally separate and explicit: `d g` and the
  managed item context menu's `Drag out...` action invoke the vendored
  `drag.yazi` plugin, which launches the managed `ripdrag` package as a compact
  one-shot drag surface for the current selection or hovered item. Do not
  auto-launch ripdrag from `Current:drag()`, replace internal Copy/Move drag
  with ripdrag, synthesize pointer input, or add a persistent global hook. Keep
  the outbound helper opt-in and short-lived.
- Preserve ordinary popup `Copy current directory path` via an exact CWD
  snapshot and native `ya.clipboard`, independent of selected items.
- For text/file clipboard commands, pass paths to `sh` through `Command:arg`
  positional arguments, percent-encode the URI bytes and do not interpolate raw
  paths into shell command strings. Size-limit text copying at 8 MiB, recognize
  text via MIME plus conservative extension fallback, and preserve the exact
  clicked path when running actions.

## Preview pane and controls

- Preview ratio changes must dispatch Yazi's app-layer `app:resize` and rely on
  that native action's built-in reflow + `mgr:peek`; do not add a second delayed
  cache deletion/forced peek, because redundant image/PDF regeneration causes
  lag and flicker. Managed text wrapping must reflow to the new width.
- Keep image preview bounds large enough for a maximized pane, but do not claim
  arbitrary image upscaling: stable Yazi's built-in image renderer downsizes to
  fit and does not enlarge source images beyond their native pixel size.
- For maximized text previews, expose the managed `Select text [m c]` control;
  `m c` must also work directly on any highlighted text-like file without
  requiring maximize first. Use MIME when available plus a conservative
  text-extension/name fallback, warn instead of silently returning on
  unsupported files, clear the terminal before rendering, suspend Yazi into a
  blocking plain-text shell view, let terminal mouse selection work while Foot
  copies with Ctrl+Shift+C, and accept either Enter or Esc to return to Yazi. Do
  not globally remap Ctrl+C or enable terminal-wide auto-copy.
- Preview-pane right-click has a separate snapshot-target menu: a text/image/PDF
  preview targets the current hovered file, a directory preview child row
  targets that child, and blank directory-preview space targets the directory.
  Never use `Entity:click` for preview right-click, because it changes manager
  selection. Preview menu actions: text-like files offer `Open in Micro` and
  `Copy text contents`; files and folders offer `Copy file/folder to clipboard`
  with Wayland `text/uri-list` through the existing `wl-copy`, `Copy path` via
  `ya.clipboard`, `Open containing folder in PCManFM-Qt` (no unsupported
  `--select` promise), **`Open terminal here` for actual previewed folder
  targets only** (launching Awtarchy's default terminal in the snapshotted
  folder with POSIX-safe shell quoting), and snapshotted metadata `Details`.
- Mouse1 on the preview outside an open popup dismisses it like Esc and
  consumes the click; with no popup, the default native preview click behavior
  continues.
- Keep the Yazi preview controls self-teaching without changing the existing
  bottom-row architecture: the current-pane visibility control must show
  `󰞔 [m v]` while preview is visible and `󰞓 [m v]` while hidden; the
  preview-pane maximize control must show `󰹶 [m x]` normally and `󰘕 [m x]`
  while maximized. Keep the maximized text control as `Select text [m c]`.
  Reserve enough width for each shortcut hint and keep the maximize control from
  overlapping the text-selection control on narrow panes.
- The preview pane also reserves a compact bottom-right, non-overlapping
  clickable Nerd Font control using `󰹶` for maximize and `󰘕` for restore; it
  invokes the same maximize action and must not overlay preview content. The
  current-file pane reserves its own bottom row with a compact `󰞔` button while
  preview is visible and `󰞓` while hidden, positioned at the right edge
  immediately beside the preview pane; clicking it toggles preview visibility
  and must not cover file rows.
- Keep a compact native ` [t e]` terminal button at the bottom-left of the
  current file-list pane, using the existing Awtarchy terminal selector
  (`$HOME/.config/hypr/scripts/default_terminal.sh`). When `m x` maximizes
  preview and hides current/parent panes, show that same control at the
  bottom-left of the preview footer while retaining `m c` text selection and
  `m x` maximize controls. Register the buttons as native Yazi clickable
  children without interfering with outbound `d g` ripdrag.

## Workspace and tab groups

Yazi workspace state lives under `$XDG_STATE_HOME/yazi` (default
`~/.local/state/yazi`), never release-managed dotfiles. Vendored
`tab-workspaces.yazi` owns named group snapshots and independent per-pin
records. `T`/`t g` toggle the Saved Tab Groups directory, `t s` saves the
ordered unpinned tabs and focused tab with custom names, `t p` toggles a pin,
and `t r` renames the focused tab. Loading groups respects Yazi's nine-tab
maximum, gives saved group tabs priority, leaves overflow pins persisted but
suspended, and must not create an extra blank tab. The Pinned Tabs collection
provides activation/unpin without deleting filesystem targets. Startup
restoration must preserve the original opening tab, verify asynchronous creation
and associate `tab.id.value` rather than userdata pointer strings. Right-click
pin actions must serialize the hovered stable ID in the plugin action's single
argument payload. `Ctrl+W` on a pinned tab distinguishes closing only this
session from unpin-and-close. Preserve Linux-native Foot mouse restoration,
Wayland clipboard, preview, current file drag and tab drag behavior.

## Required packages

The default official Arch `yazi` package is required for fresh installs and
pre-apply maintenance updates; reconcile missing installations safely without
rebuilding the overlay. `fd` is required for managed filename search (see
above). `7zip` is required for managed ZIP creation/extraction. `ripdrag` is
required only for the opt-in outbound `d g` drag surface.