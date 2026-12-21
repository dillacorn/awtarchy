#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PICKER="${ROOT}/config/quickshell/awtarchy/ThemePicker.qml"
CATALOG="${ROOT}/config/hypr/scripts/quickshell_theme_catalog.sh"
QUICK_SETTINGS="${ROOT}/config/quickshell/awtarchy/QuickSettings.qml"
SHELL_QML="${ROOT}/config/quickshell/awtarchy/shell.qml"
THEME_SELECT="${ROOT}/config/hypr/scripts/theme_select.sh"
MANAGED_HISTORY="${ROOT}/local/share/awtarchy/quickshell-managed-history.sha256"
PERMANENT_CI="${ROOT}/.forgejo/ci/validate-static.sh"
INVENTORY="${ROOT}/.forgejo/ci/integration-tests.txt"
managed_history_missing=0

fail() {
    printf 'FAIL: %s\n' "$*" >&2
    exit 1
}

require_picker() {
    local needle="$1" message="$2"
    grep -Fq -- "$needle" "$PICKER" || fail "$message"
}

require_managed_hash() {
    local file="$1" rel="$2" hash entry
    hash="$(sha256sum "$file" | awk '{print $1}')"
    entry="${hash}"$'\t'"${rel}"
    if ! grep -Fxq -- "$entry" "$MANAGED_HISTORY"; then
        printf 'FAIL: managed history missing %s: %s\n' "$rel" "$hash" >&2
        managed_history_missing=1
    fi
}

require_picker 'quickshell_theme_catalog.sh' 'ThemePicker does not use the theme catalog helper'
require_picker 'active-theme' 'ThemePicker does not read active-theme identity'
require_picker 'GridView {' 'ThemePicker is not a visual grid browser'
require_picker 'function applySelectedTheme()' 'ThemePicker has no explicit selected-theme apply function'
require_picker 'applyProcess.exec(["python3", root.engineBackend, "session-apply", selected.name])' 'ThemePicker does not delegate apply to the existing helper'
require_picker '"Apply Theme"' 'ThemePicker has no explicit Apply Theme control'
require_picker '"Browse Omarchy"' 'Missing native community browser'
require_picker '"https://themes.omarchy.org/"' 'Missing official marketplace link'
require_picker '"install-url"' 'Missing repository URL installation'
require_picker '"reorder"' 'Missing installed theme ordering'
require_picker '"Undo"' 'Missing undo control'
require_picker 'manage("undo", ["session-undo"])' 'Undo must use the recovery transaction'
require_picker '"session-undo-status"' 'Missing persisted Undo availability'
require_picker '"wallpaper-info"' 'Missing per-output association data'
require_picker '"wallpaper-association"' 'Missing association actions'
require_picker '"Remember current"' 'Missing remember current wallpaper'
require_picker 'root.changeWallpaperAssociation("choose-only")' 'Missing selection-only association picker'
require_picker '"wallpaper-assets"' 'Missing pinned source wallpaper gallery'
require_picker 'root.changeWallpaperAssociation("apply-now")' 'Missing independent one-off wallpaper application'
require_picker 'Change with theme: Off' 'Missing independent wallpaper opt-in'
require_picker 'wallpaperOutputTouched = false;' 'Wallpaper output default is not reset when the browser opens'
require_picker 'root.wallpaperOutputTouched = true' 'Manual wallpaper output selection is not preserved'
require_picker 'pickerWindow.screen.name' 'Wallpaper output does not default to the output hosting the manager'
require_picker 'wallpaperCard.asset.thumbnail_uri || wallpaperCard.asset.uri' 'Wallpaper grid does not use cached thumbnails'
if grep -Fq 'rows.length ? 0 : -1' "$PICKER"; then
    fail 'Wallpaper output still falls back silently to the first output'
fi
require_picker 'id: appColorsMenu' 'Missing separate application color menu'
require_picker 'onClicked: appColorsMenu.open()' 'Application color menu has no reachable opener'
require_picker 'id: themeWallpaperMenu' 'Missing dedicated wallpaper gallery menu'
require_picker 'root.changeWallpaperAssociation("remove")' 'Missing association removal'
require_picker 'root.applyMessage(result, false)' 'Missing wallpaper application outcome'
require_picker 'InlineColorPicker {' 'Missing graphical color picker'
require_picker '"preview-palette"' 'Missing read-only palette preview'
require_picker '"--complete"' 'Missing exact terminal/border preview data'
require_picker 'root.draftPreview = result;' 'Missing complete preview binding'
require_picker 'draftPreview = ({});' 'Complete preview cannot be cleared'
require_picker 'root.previewBorder("inactive")' 'Missing inactive border preview'
require_picker 'root.previewFoot("background")' 'Missing terminal preview'
require_picker '"preview-terminal"' 'Missing native Foot preview process'
require_picker 'nativeTerminalProcess.write(JSON.stringify({foot: result.foot, borders: result.borders})' 'Missing live native preview palette updates'
require_picker 'root.previewApplication(' 'Missing native application palette samples'
require_picker 'previewError.text.trim()' 'Current draft render failure is not surfaced'
require_picker 'stopTerminalPreview();' 'Missing native preview cleanup'
require_picker '"selection-mode"' 'Missing compositor selection preferences'
require_picker '"create-accent"' 'Missing accent theme creation'
require_picker '"choose-wallpaper-accent"' 'Missing selection-only wallpaper accent generation'
require_picker 'function reorderTheme(source, target)' 'Missing drag ordering'
require_picker 'FloatingWindow {' 'Theme manager is not a native toplevel'
require_picker 'onWidthChanged: root.rememberWindowSize()' 'Native resizing is not persisted'
require_picker 'onHeightChanged: root.rememberWindowSize()' 'Native resizing is not persisted'
require_picker 'flickable: themeOptions' 'Theme controls have no draggable scrollbar'
require_picker 'flickable: themeGrid' 'Theme grid has no draggable scrollbar'
require_picker 'id: gridViewport' 'Missing dedicated theme grid viewport'
require_picker 'Layout.minimumHeight: 120' 'Theme grid can collapse below usable height'
require_picker 'id: optionsViewport' 'Missing dedicated editor viewport'
require_picker 'id: customizationMenu' 'Missing independent theme editor panel'
require_picker 'id: fontsMenu' 'Missing dedicated fonts panel'
require_picker 'onClicked: fontsMenu.open()' 'Fonts panel has no opener'
require_picker 'component ThemedTextField: Basic.TextField' 'URL input lacks explicit theme styling'
require_picker 'component ThemedComboBox: Basic.ComboBox' 'Dropdowns lack explicit theme styling'
require_picker 'source: String(card.theme.preview || "")' 'Installed cards hide official artwork'
require_picker 'id: fontControls' 'Missing font controls'
require_picker 'editable: true' 'Missing searchable font selection'
require_picker 'function fitManagerToScreen(target)' 'Missing adaptive manager size'
if grep -Fq 'fontPanelOpen' "$PICKER"; then
    fail 'Obsolete inline font expansion state remains'
fi
if grep -Fq 'managerMode' "$PICKER"; then
    fail 'Theme manager still has a hidden Manage mode'
fi
require_picker '"set-manager-size"' 'Missing persisted manager dimensions'
require_picker '"set-app", "gtk3"' 'Missing GTK 3 palette exclusion'
require_picker '"set-app", "gtk4"' 'Missing GTK 4 palette exclusion'
require_picker '"set-app", "qt5"' 'Missing Qt 5 palette exclusion'
require_picker '"set-app", "qt6"' 'Missing Qt 6 palette exclusion'
require_picker '"set-app", "speedcrunch"' 'Missing SpeedCrunch palette exclusion'
require_picker '"set-app", "btop"' 'Missing Btop palette exclusion'
require_picker '"set-generic-font"' 'Missing generic font controls'
require_picker '"set-terminal-font"' 'Missing terminal font controls'
require_picker '"duplicate"' 'Missing personal theme duplication'
require_picker '"session-library-edit"' 'Imported theme edits bypass the apply transaction'
require_picker 'root.requestedPreviewRevision !== root.previewRevision' 'Stale previews are not rejected'
require_picker 'Theme.previewPalette = ({});' 'Preview cannot be cleared'
grep -Fq 'property var previewPalette: ({})' "$ROOT/config/quickshell/awtarchy/Theme.qml" || fail 'Missing in-memory shell preview'
require_picker '"set-bar-font"' 'Missing independent bar font setting'
require_picker 'Qt.fontFamilies()' 'Bar font selector does not use installed fonts'
grep -Fq 'return Theme.barFontFamily;' "$ROOT/config/quickshell/awtarchy/BarButton.qml" || fail 'Bar text does not honor selected font'
grep -Fq 'return Theme.fontFamily;' "$ROOT/config/quickshell/awtarchy/BarButton.qml" || fail 'Bar icon font was not preserved'
require_picker 'text: "Cancel"' 'ThemePicker has no explicit Cancel control'
require_picker 'Qt.Key_Left' 'ThemePicker lacks left grid navigation'
require_picker 'Qt.Key_Right' 'ThemePicker lacks right grid navigation'
require_picker 'Qt.Key_Up' 'ThemePicker lacks up grid navigation'
require_picker 'Qt.Key_Down' 'ThemePicker lacks down grid navigation'
require_picker 'Qt.Key_Home' 'ThemePicker lacks Home navigation'
require_picker 'Qt.Key_End' 'ThemePicker lacks End navigation'
require_picker 'Qt.Key_Return' 'ThemePicker lacks Enter apply behavior'
require_picker 'target: "themes"' 'ThemePicker themes IPC target was removed'
require_picker 'text: "Active"' 'ThemePicker does not mark the active theme'
require_picker 'palette.background' 'Theme cards do not use catalog preview colors'
require_picker 'palette.foreground' 'Theme cards do not preview foreground color'
require_picker 'palette.focus' 'Theme cards do not preview focus color'
require_picker 'palette.urgent' 'Theme cards do not preview urgent color'
require_picker 'palette.charging' 'Theme cards do not preview charging color'
require_picker 'palette.muted' 'Theme cards do not preview muted color'
require_picker 'function activateThemeCard(index)' 'ThemePicker has no selected-card activation helper'
require_picker 'if (selectedIndex === index)' 'ThemePicker does not apply an already-selected theme card'
require_picker 'root.activateThemeCard(card.index)' 'Theme card click does not use selected-card activation'
require_picker 'onPressAndHold: mouse =>' 'Missing whole-card long-press reorder'
require_picker 'root.finishThemeDrag(mapToItem(themeGrid, mouse.x, mouse.y))' 'Missing release-to-reorder'
require_picker 'if (!held && !root.draggedThemeName.length)' 'Reorder can accidentally apply the theme'
require_picker 'onCanReorderChanged: if (!canReorder) cancelThemeDrag()' 'Incompatible mode changes cannot cancel drag'
require_picker 'root.updateThemeDrag(point)' 'Missing drag edge scrolling'
if grep -Fq 'text: "≡"' "$PICKER"; then
    fail 'Obsolete dedicated reorder grip still visible'
fi
require_picker '"Active theme: " + root.activeDisplayName' 'ThemePicker header does not render active theme as one inline label'

# Issue #64 phase 1: quick uninstall with confirmation and scroll-aware keyboard navigation.
require_picker 'case Qt.Key_U:' 'Missing U quick-uninstall shortcut'
require_picker 'U: uninstall hovered / selected theme' 'Shortcut help does not document the U uninstall key'
require_picker 'id: uninstallConfirmMenu' 'Missing uninstall confirmation dialog'
require_picker 'root.confirmUninstall()' 'Uninstall confirmation lacks a confirm action'
require_picker 'root.cancelUninstall()' 'Uninstall confirmation lacks a cancel action'
require_picker 'manage("remove", ["session-remove", name, "--fallback", previousThemeName])' 'Confirmed uninstall must reuse the session-remove transaction'
require_picker 'onEntered: root.hoveredThemeName = card.theme.name' 'U shortcut does not target the hovered theme'
require_picker 'function uninstallTarget()' 'U shortcut lacks hovered-or-selected target resolution'
require_picker 'uninstallConfirmMenu.visible || draggedThemeName.length' 'Shortcut guard does not cover the uninstall confirmation dialog'
require_picker 'function selectionVisible()' 'Grid navigation lacks scroll-aware selection detection'
require_picker 'function firstVisibleIndex()' 'Grid navigation lacks a visible-row anchor for arrow keys'
require_picker 'root.requestUninstall(root.contextThemeName)' 'Context-menu uninstall bypasses the confirmation dialog'
require_picker 'onClicked: root.requestUninstall(parent.selected.name)' 'Detail-panel uninstall bypasses the confirmation dialog'
if grep -Fq 'onClicked: root.manage("remove"' "$PICKER"; then
    fail 'An uninstall control still removes themes without confirmation'
fi

# Issue #64 phase 2: topmost-first Escape stack and wallpaper browser back navigation.
require_picker 'function dismissTop()' 'Theme manager lacks a topmost-first escape stack'
require_picker 'for (const combo of [fontKind, fontChoice, personalMode, colorRole, wallpaperOutput])' 'Escape does not close nested combo popups first'
require_picker 'else if (wallpaperThemeName.length) wallpaperThemeName = "";' 'Escape does not close the wallpaper browser'
require_picker 'else if (editorThemeName.length || createPanelOpen) {' 'Escape does not close the theme editor'
require_picker 'Qt.callLater(() => themeGrid.forceActiveFocus());' 'Escape does not return focus to the theme manager'
require_picker 'property string wallpaperReturnName: ""' 'Wallpaper browser does not capture the return selection'
require_picker 'wallpaperReturnScroll = themeGrid.contentY;' 'Wallpaper browser does not capture the return scroll position'
require_picker 'themeGrid.contentY = scroll;' 'Wallpaper browser does not restore the scroll position'

python3 - "$PICKER" <<'PY' || fail 'browserShortcut/dismissTop do not scope wallpaper-browser back navigation correctly'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")

start = text.index("function browserShortcut(event) {")
end = text.index("\n    function ", start + 1)
block = text[start:end]
guard_start = block.index("if (search.activeFocus")
guard = block[guard_start:block.index("return;", guard_start)]
if "themeWallpaperMenu.visible" in guard:
    raise SystemExit("typing guard still blocks the wallpaper browser back keys")
browser_branch = block[block.index("if (themeWallpaperMenu.visible) {"):]
if "Qt.Key_Q || event.key === Qt.Key_B" not in browser_branch:
    raise SystemExit("wallpaper browser branch lacks Q/B back navigation")
if "dismissTop();" not in browser_branch:
    raise SystemExit("wallpaper browser back navigation does not reuse dismissTop")

dismiss_start = text.index("function dismissTop() {")
dismiss_end = text.index("\n    function ", dismiss_start + 1)
dismiss = text[dismiss_start:dismiss_end]
wallpaper_at = dismiss.index('wallpaperThemeName.length) wallpaperThemeName = ""')
editor_at = dismiss.index("editorThemeName.length || createPanelOpen")
if wallpaper_at >= editor_at:
    raise SystemExit("dismissTop does not close the wallpaper browser before the editor")
PY

if grep -Fq "find '" "$PICKER"; then
    fail 'ThemePicker still uses the old filename find command'
fi

if grep -Fq 'themeGrid.currentIndex = card.index' "$PICKER"; then
    fail 'Theme card hover directly overwrites GridView.currentIndex and breaks selected-index binding'
fi

if grep -Fq 'text: "Active theme"' "$PICKER"; then
    fail 'ThemePicker still uses the overlapping two-line active-theme header block'
fi

if grep -Fq 'event.key === Qt.Key_Escape' "$PICKER"; then
    fail 'ThemePicker still owns a duplicate local Escape close path'
fi

apply_calls="$(grep -Fc 'applyProcess.exec(' "$PICKER" || true)"
[[ "$apply_calls" == 1 ]] || fail "ThemePicker must have exactly one applyProcess.exec call, found ${apply_calls}"

python3 - "$PICKER" <<'PY'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")
start = text.find("function applySelectedTheme()")
if start < 0:
    raise SystemExit("missing applySelectedTheme")
next_function = text.find("\n    function ", start + 1)
block = text[start:] if next_function < 0 else text[start:next_function]
if 'applyProcess.exec(["python3", root.engineBackend, "session-apply", selected.name])' not in block:
    raise SystemExit("apply call exists outside applySelectedTheme")
PY

if ! grep -Fq 'ThemePicker.toggleForScreen(activeScreen)' "$QUICK_SETTINGS"; then
    fail 'Quick Settings no longer toggles ThemePicker for its active screen'
fi

python3 - "$QUICK_SETTINGS" <<'PY' || fail 'Quick Settings main panel still owns Escape instead of deferring to the application escape stack'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")
start = text.index("        Rectangle {\n            id: panel")
end = text.index("\n            MouseArea {", start)
block = text[start:end]
if "Keys.onEscapePressed:" in block:
    raise SystemExit(1)
PY

bash "$ROOT/tests/test-theme-overlay-escape.sh"

if ! grep -Fq '/awtarchy/scripts/theme_select.sh' "$THEME_SELECT"; then
    fail 'Legacy theme shortcut does not delegate to the shared launcher'
fi

require_picker 'model: root.displayedThemes' 'Grid does not consume the installed catalog binding'
require_picker 'Layout.minimumWidth: applyLabel.implicitWidth + 24' 'Apply label lacks dynamic padding'
require_picker 'function status(): string' 'Missing installed theme grid diagnostic'
require_picker 'if (wallpaperPickerSuspended || pickerWindow.visible)' 'Desktop open is not idempotent'

# Exercise real shared launcher with controlled IPC and no graphical session.
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/home/.config"
cat >"$tmp/bin/qs" <<'SH'
#!/usr/bin/env bash
set -eu
printf '%s\n' "$*" >>"$TEST_CALLS"
if [[ "$*" == *"control ping" ]]; then
    printf 'ok\n'
fi
SH
chmod +x "$tmp/bin/qs"
for pair in 'Hyprland:awtarchy' 'sway:awtarchy-sway' 'Umbriel:awtarchy-umbriel'; do
    desktop="${pair%:*}"
    instance="${pair#*:}"
    for method in open toggle; do
        : >"$tmp/calls"
        args=()
        [[ "$method" != open ]] || args=(--open)
        env HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/home/.config" WAYLAND_DISPLAY=wayland-test \
            XDG_CURRENT_DESKTOP="$desktop" TEST_CALLS="$tmp/calls" PATH="$tmp/bin:$PATH" \
            bash "$ROOT/config/awtarchy/scripts/theme_select.sh" "${args[@]}"
        grep -Fxq -- "-c $instance ipc call themes $method" "$tmp/calls" || fail "Wrong compositor/method: $pair $method"
        [[ "$(wc -l <"$tmp/calls")" -eq 2 ]] || fail 'Unexpected IPC calls'
    done
done
: >"$tmp/calls"
if env HOME="$tmp/home" XDG_CONFIG_HOME="$tmp/home/.config" WAYLAND_DISPLAY=wayland-test \
    XDG_CURRENT_DESKTOP=unknown TEST_CALLS="$tmp/calls" PATH="$tmp/bin:$PATH" \
    bash "$ROOT/config/awtarchy/scripts/theme_select.sh" --open; then
    fail 'Unknown compositor must not start another shell'
fi
[[ ! -s "$tmp/calls" ]] || fail 'Unknown compositor issued IPC'

require_managed_hash "$PICKER" '.config/quickshell/awtarchy/ThemePicker.qml'
for source in Theme.qml Bar.qml BarButton.qml; do
    require_managed_hash "$ROOT/config/quickshell/awtarchy/$source" ".config/quickshell/awtarchy/$source"
done
require_managed_hash "$CATALOG" '.config/hypr/scripts/quickshell_theme_catalog.sh'
require_managed_hash "$SHELL_QML" '.config/quickshell/awtarchy/shell.qml'
(( managed_history_missing == 0 )) || exit 1

for path in tests/test-quickshell-theme-catalog.sh tests/test-quickshell-theme-picker.sh config/hypr/scripts/quickshell_theme_catalog.sh; do
    grep -Fq "$path" "$PERMANENT_CI" || fail "Static CI does not cover $path"
done
# shellcheck disable=SC2016 # compare literal source code
grep -Fq 'bash -n "$file"' "$PERMANENT_CI" || fail 'Missing static syntax check'
# shellcheck disable=SC2016 # compare literal source code
grep -Fq 'shellcheck "${shell_sources[@]}"' "$PERMANENT_CI" || fail 'Missing ShellCheck'
for path in tests/test-quickshell-theme-catalog.sh tests/test-quickshell-theme-picker.sh; do
    grep -Fxq "bash $path" "$INVENTORY" || fail "Integration CI does not execute $path"
done

printf '%s\n' 'Quickshell visual theme picker contract test passed.'
