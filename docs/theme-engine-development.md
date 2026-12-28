# Theme engine development

The development branch connects a compositor-neutral, data-only theme
library to the native Quickshell picker, existing compositor apply/restore
adapters, and staged updater rendering. The integrated feature is still
under development; do not treat the branch as release-ready.

- User theme library: `$XDG_DATA_HOME/awtarchy/themes/library.json` (default
  `~/.local/share/awtarchy/themes/library.json`), separate from managed stock
  themes. Atomic locked writes; installed community palettes have stable IDs.
- Registry: official Omarchy v1 catalog, explicit refresh, offline cache,
  validated colors and pinned commit provenance. Browse website:
  https://themes.omarchy.org/
- URL install: public HTTPS GitHub repositories with a root colors.toml;
  reads the pinned regular file as data. No cloning, execution, hooks, app
  configuration, or third-party scripts. Legacy ANSI colors and current
  named roles are supported; legacy Alacritty-only repos remain unsupported.
- Community base palettes and reversible user overrides are separate. Personal
  copies are independently editable. Explicit source updates preserve overrides;
  the read-only update plan distinguishes unmodified, modified and active themes.
  Removal refuses a theme selected by another compositor. The manager can
  switch the current session to a valid fallback before uninstalling.
  Order can mix stock and imported IDs.
- Renderer produces validated Quickshell roles, border colors and a complete
  Foot palette. Missing neutral and bright roles are derived, not copied from
  unrelated themes. Export emits a flat Omarchy-compatible color table.

## Approved interaction design (2026-12-15)

- Keep the compact quick switcher and offer a larger native Quickshell theme
  manager. Keyboard and mouse navigation, responsive filtering, drag and
  keyboard reordering, per-theme source links and the Omarchy website link.
  Preserve window size and keep the manager open after actions.
- Install and apply immediately by default. Keep a visible Undo action and
  straightforward uninstall. Removing an active theme first switches to a
  valid previous/fallback theme, updates any affected compositor selections,
  and verifies successful application; failure must leave the installed theme
  and selection recoverable. Never delete stock themes.
- Fonts must have independent appearance controls (including the Quickshell bar),
  never be changed by color themes, and preserve the existing font by default.
  The bar font selector uses installed Qt font families; Nerd Font glyphs and
  custom workspace icons retain the original font. Reset restores the default.
  Other application and shell font controls remain separate future work.
- Live desktop color preview with explicit Apply and Cancel/rollback. Stock
  and community themes can receive reversible overrides without modifying
  their original files. Personal copies, manual color editing and palette
  generation from an accent or wallpaper are supported goals.
- Share the selected theme across compositors by default, with an independent
  selection option. Existing separate selections must not be silently
  discarded during migration. The manager now provides a shared/independent
  switch. Existing optional-compositor selections infer independent mode;
  a single-selection installation defaults to shared. Enabling shared mode
  uses the current theme and transactionally mirrors saved selections; other
  compositor sessions adopt it at their next login.
- Wallpaper is independent by default. Offer explicit wallpaper selection and
  an optional remembered association for a theme/monitor. Applying a color
  theme must not change the wallpaper unless the user opted into that theme's
  wallpaper association.
- Theme supported application colors by default, with individual exclusions.
  Preserve all non-color application settings, cursor theme, fonts, blur,
  transparency, border thickness, corners, workspace icons and bar geometry.
  Foot and Micro opt-outs are implemented for theme selection and login;
  staged updates preserve the excluded Foot palette when a selected theme
  is rendered. Micro settings are not managed by the updater. Community and
  personal themes generate a dedicated Micro true-color scheme; stock themes
  retain their original scheme. Existing user-created files are not replaced.
  Micro sessions may require reopening to use the new scheme.
  GTK 3/4 named colors and GTK4 CSS variables are generated in a delimited
  user stylesheet block. Qt5/Qt6 use generated color schemes selected through
  qtct, preserving Kvantum, icons, fonts, and unrelated settings. Both have
  independent toolkit-level opt-outs. Custom widget styles and applications
  may ignore these palettes; existing processes may require reopening.
  Staged updates preserve excluded Qt palette selections without copying
  unrelated settings. Native GTK/Qt rendering still requires validation.
- Automatically update unmodified community themes on a bounded refresh
  during ordinary use, not via a new background service. Customized themes
  require manual approval and keep overrides. Active theme updates need
  transactional application and recovery, not a silent live rewrite.
  Registry themes are checked on opening the full manager, with a daily
  refresh bound and an explicit refresh control. Updates to the current theme
  roll back the library and local config on failure. Themes selected only in
  another compositor are deferred. URL-only themes are checked in bounded
  daily batches of up to four repositories, with explicit manual updates
  available. Cached URL metadata is never used to apply a palette.

Implemented integration: installed/community browsing, URL install and apply,
source and website links, move earlier/later, previous-selection Undo,
basic imported-theme HEX editing, current-session removal with a fallback,
guarded application with file snapshots and best-effort live rollback.
All three adapters can resolve library palettes; staged updater rendering
reads the library as the target user without making it managed data.

Remaining:
live compositor-border preview and native terminal-preview validation,
per-application exclusions beyond Foot/Micro and individual toolkit generations, and native
GTK/Qt rendering and full updater integration validation.
The manager supports a dedicated drag grip for reordering the unfiltered
installed list, keyboard reorder buttons, and a centered resize grip with
persisted dimensions. Awtwall selection-only mode can sample an accent from a
local PNG/JPEG/WebP image without changing the desktop wallpaper. The ordinary
Wallpaper button opens Awtwall independently.
Personal themes can now be generated from a single accent in dark/light mode
or duplicated from a community/personal theme. Awtwall 3.1.0 provides the
public wallpaper state and exact-output application API. Associations are
stored separately from source palettes in the user theme library. Explicit
selection applies enabled associations after successful color application;
source updates, color edits, selection-mode changes and uninstall fallback do
not apply wallpapers. The backend persists session-bound Undo intent and
acknowledged changes under XDG_STATE_HOME/awtarchy, restores recorded paths
and backends only, and reports missing, disconnected, independently changed
or unrecoverable selections. Older Awtwall installations leave colors usable.
The Quickshell manager has a Theme wallpaper panel with an explicit theme
label, output selector, remember/choose, enable/disable and remove controls.
Undo uses the recovery transaction and displays wallpaper outcomes. Native
GUI interaction and wallpaper backend behavior still require runtime testing.
Awtwall 3.1.1 adds the read-only wallpaper-directory API used for exporting theme images. New release targets declare the minimum in the shared launcher; the updater enforces it for the exact packaged Awtwall installation.

Awtwall reports saved selections and backend acknowledgments, not visual state;
its per-call serialization cannot make multiple calls atomic against a
standalone picker. Never read or write its private TSV state.
Built-in color overrides retain distinct shell, border and Foot palette roles,
keep stock files untouched, and provide a reset action. Active edits use the
guarded apply transaction; release staging overlays only the edited roles.
The existing InlineColorPicker supplies HSV and HEX editing without changing
other theme roles. A debounced, read-only preview overlays Quickshell colors
in memory and clears on cancel, close or save. No unsaved palette reaches
managed configuration or the theme library. Terminal ANSI colors and borders
are rendered in exact in-manager samples. Open Foot preview launches one
native disposable terminal with a private temporary config and updates only
its own ANSI palette over an editor-owned socket. Closing or saving the editor
ends the lease; existing terminal sessions are never recolored by preview.
Hyprland also previews native active/inactive border colors on that exact
Foot process via per-window properties, without changing global colors or
configuration. Closing the preview destroys the temporary window and its
properties. Sway and Umbriel still use in-manager border samples: Sway does
not expose the live client-color palette via standard IPC and Umbriel uses
a watched theme file. Do not transiently overwrite those global settings
without reliable recovery. Native border behavior remains unverified. Saving imported
or stock edits and resetting source overrides use the guarded transaction.
Focused CI now parses ThemePicker, Theme, Bar, BarButton and InlineColorPicker
with the Qt parser for all three compositor variants; the release native
parser inventory includes those files too. Real compositor runtime behavior
remains to be verified.
GTK 3, GTK 4, Qt 5 and Qt 6 now have separate palette switches. Legacy
GTK/Qt group preferences migrate to both generations, and the legacy group
commands still set both. Excluded Qt generations alone retain their selected
palette keys during staging. Toolkit-wide settings cannot distinguish two
applications using the same toolkit; arbitrary per-app exclusion is not yet
implemented. Third-party configuration files are never executed.

## Trusted application-adapter registry

Application preference IDs now come from a source-trusted registry (legacy
GTK/Qt group aliases remain supported). GTK and Qt palette generation uses
fixed adapter target selectors and per-target renderers. All enabled outputs
are snapshotted and rendered before any write, with the existing inner
rollback and outer compositor transaction retained. Foot and Micro remain
delegated to the existing compositor adapters during incremental migration.
Micro's generated scheme now uses a strict named-RGB template renderer;
unknown or malformed tokens fail, and theme data cannot execute expressions
or select destinations. The read-only `app-adapters` command exposes preference,
eligible configuration, executable discovery when applicable, and ownership
separately; toolkit configuration eligibility is not proof that an individual
application honors the palette.

The registry is Python source, not imported theme metadata. Local user-defined
templates, new application adapters and per-application toolkit isolation
remain future work. No parallel writes or live desktop behavior changes are
introduced by this migration.

## Native application palettes and independent appearance

SpeedCrunch and Btop use their native palette formats when their executable
and existing configuration are detected. The registry stages the reserved
awtarchy-generated scheme and changes only the native scheme selection key.
Foreign reserved schemes, linked files and ambiguous keys fail closed. The
generated files and personal settings are user-owned. No applications are
restarted or signaled. Running applications can retain or save an old scheme
selection; close/reopen or reapply with the application closed if needed.
SpeedCrunch's own palette exclusion is distinct from the shared Qt palette;
Btop transparency may still inherit the terminal colors.

Optional user-authored JSON role mappings live under
$XDG_CONFIG_HOME/awtarchy/theme-templates (default ~/.config).
speedcrunch.json and btop.json map existing native output color keys to
known palette roles, for example {"main_bg":"foreground"} for Btop. No code,
destination or arbitrary output key is accepted. Community themes cannot
supply these files.

The Fonts panel provides independent bar, interface, monospace and Foot
family/size controls. Interface and monospace preferences use a reserved
user Fontconfig rule, leaving other rules and explicit application fonts
untouched. Theme manager text and shared text buttons use the interface font;
private-use glyphs retain the established font. Foot changes only four
existing font keys, preserves the original list as fallback, and supports
exact reset. External edits are not silently overwritten. Managed updater
staging preserves those explicitly managed font keys independently of color.
New Foot windows use the preference; existing terminals are not restarted.
Native rendering and Fontconfig precedence still need desktop validation.

## Serialized restore, Undo recovery and palette parsing

Current installations route login and post-update session restore through the
same application and library locks as interactive changes. The selection is
read after acquiring the locks, the same file snapshots cover failures, and
login restore neither creates an Undo record nor applies associated wallpaper.
Legacy installations without the engine retain their existing restore path.
Excluded Foot and Micro settings are not snapshotted for writes.

An interrupted color Undo remains retryable while the applied theme is active.
A removed or invalid previous theme no longer produces a misleading color Undo;
acknowledged wallpaper recovery remains available separately. Wallpaper apply
and Undo recheck saved state per output immediately before mutation. The public
Awtwall API has no compare-and-swap operation, so an independent picker can
still race a request; unacknowledged requests are not treated as restored.

All compositor theme adapters now parse known palette assignments in one
awk scan instead of thirteen repeated scans. The shell palette is published
before secondary palette files, with the active selection acknowledgment
still after secondary writes. An isolated 30-run synthetic parser benchmark
on the development environment measured median 14.88 ms versus 2.59 ms;
this is not a native desktop or full theme-switch measurement. Writes remain
serialized. Hard process termination and power loss are not a fully durable
transaction; native preview and live desktop recovery still require testing.

## Preview lifetime and selection-independent updater preservation

A native Foot preview now reads the existing four validated font settings (if
present) into its private configuration. It watches the editor stdin lease
while waiting for the first socket connection, queues bounded early frames,
and closes without waiting for the mapping timeout when the editor closes
before sending any frame. Failed native border updates are not cached as
successful. Stale render responses remain ignored; a failed current render
clears the shell/terminal draft and reports the error. SpeedCrunch and Btop
samples use the same local role mappings as their native adapter, omit excluded
adapters and expose invalid mappings without starting the applications.

When an updater has no trusted selected theme, the staging renderer now
preserves the explicit Foot font keys, excluded Foot palette and excluded Qt
selection keys while leaving the release shell/native palette unchanged.
Legacy source trees without the theme engine keep their original behavior.
The isolated tests exercise early lease closure, exact preview palette roles,
read-only preview rendering, and selection-independent staging. Native visual
parity and process termination on a real desktop still require verification.

## Desktop-testing corrections

The theme manager is now a normal compositor-managed floating toplevel with
one interface, independent scrollbars for the controls and virtualized theme
grid, and saved native resize dimensions. The shell continues to own the
Escape/overlay stack. Movement and floating/tiling are compositor operations;
no forced geometry is applied after mapping. Native window behavior remains
to be tested on the desktop.

Session transactions now preflight optional application adapters as complete
groups. Linked, foreign, malformed or unreadable targets skip that adapter
without changing its files, report the reason and leave other palettes usable.
Linked Foot/Micro targets and a foreign generated Micro scheme also skip their
own delegated adapter. Required compositor state remains fail-closed; actual
write failures still roll back the transaction rather than reporting success.
Direct legacy toolkit calls remain strict. No symlink is dereferenced for a
write, removed, or replaced. The new regression switches stock and imported
themes through each real compositor backend with a linked GTK4 stylesheet.

Installed-theme ordering uses a 350 ms whole-card press-and-hold gesture.
Ordinary short clicks retain selection/apply behavior; dragging highlights the
destination, scrolls near the grid edges, and cancels without applying on
release outside the grid. Filtering and community browsing disable reorder.
Keyboard reorder controls remain available. Pointer behavior needs native
runtime testing; the focused checks cover the QML and existing order backend.

The rc.2 desktop report confirmed that the installed catalog still contained
11 valid themes, but the manager did not display them. The frontend now
commits the catalog on process exit, keeps the last valid list on failure,
queues overlapping refreshes, uses a direct array-model binding, and reports
loading/failure separately. The `themes status` IPC returns list and grid
counts and geometry for desktop diagnostics. The precise desktop cause is
not yet established; runtime verification is required.

Umbriel's capture exemption is restricted to the exact native theme manager
app-id/title pair, and the VPN preflight continues to reject other capture
downgrades. The historical desktop ID is retained to avoid duplicates; its
visible name is Themes and the shared launcher opens the current compositor's
manager rather than toggling or starting a foreign compositor's shell. The
Install & apply controls size from their text metrics with padding.

The rc.3 desktop diagnostic confirmed a geometry failure: all 13 installed
themes were in the model, but the grid was only 4 pixels high. The dedicated
anchored grid viewport has an explicit minimum/preferred height, independent
of its scrollbar; the advanced options viewport is bounded. Font controls
are always visible in installed mode, outside the options scroll area, with
an editable family selector. Default window dimensions adapt to the focused
screen; explicit saved dimensions are respected and clamped to that screen.
A Qt Quick offscreen test exercises production viewports across resized
windows and expanded editor/community modes. Native compositor behavior
still requires desktop confirmation.

Application color switches now live in a dedicated in-window settings popup.
The main browser retains its toolbar, permanently visible font controls and
flexible theme grid. The advanced-options scroller only opens for actual
editing/creation. The theme wallpaper popup occupies its own gallery area.
Community wallpapers are discovered on demand from regular static images in
the installed revision's `backgrounds/` tree. Only verified bounded PNG/JPEG/
WebP blobs are saved under a content-addressed user-data directory; repository
scripts, SVG, videos, symlinks and other paths are not imported. Existing
installed themes need no reinstallation. Choosing an image creates a disabled
association by default; Apply now is a separate Awtwall API operation and
Change with theme explicitly enables automatic per-monitor switching. Old
associations are preserved, including files from older source commits. Network
failures and unsupported/oversized images are reported; the gallery is limited
to eight images, 12 MiB each and 48 MiB total per loaded revision. Native gallery
interaction, image decoding and Awtwall integration need desktop verification.

Desktop feedback from rc.4 confirms installed cards are visible. Explicit
Basic Qt controls use live Awtarchy palette and font bindings for URL,
dropdown and numeric input styling. Fonts and color editing/creation open
separate modal panels; the main grid does not share space with customization.
Installed community themes use official pinned Omarchy preview URLs, with
old records enriched read-only from the cached registry. New registry installs
retain the validated slug. Missing/offline artwork falls back to the existing
palette preview, and swatches reflect actual installed colors. Source artwork
can differ from locally customized palettes. Installed-catalog generation
performs no network requests. Image availability and native control appearance
still require desktop confirmation.
