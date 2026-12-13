#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
STATE_SCRIPT="${ROOT}/config/hypr/scripts/quickshell_application_state.sh"
BAR_STATE="${ROOT}/config/quickshell/awtarchy/BarState.qml"
QUICK_SETTINGS="${ROOT}/config/quickshell/awtarchy/QuickSettings.qml"
FLYOUT_SETTINGS="${ROOT}/config/quickshell/awtarchy/FlyoutSettings.qml"
LAYOUT_EDITOR="${ROOT}/config/quickshell/awtarchy/QuickSettingsLayoutEditor.qml"
HISTORY="${ROOT}/local/share/awtarchy/quickshell-managed-history.sha256"

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }
contains() { grep -Fq -- "$2" "$1" || fail "$3"; }
not_contains() { if grep -Fq -- "$2" "$1"; then fail "$3"; fi; }

DEFAULT_ORDER='["brightness","output-volume","bar","display-effects","submap","wallpaper","awtarchy","smtty","scheduler","numlock","title-bars"]'
CUSTOM_ORDER='["bar","brightness","output-volume","display-effects","submap","wallpaper","awtarchy","title-bars","numlock","scheduler","smtty"]'
HIDDEN='["scheduler","smtty"]'

[[ -f $LAYOUT_EDITOR ]] || fail 'Quick Settings layout editor component is missing'
contains "$BAR_STATE" 'quick_settings_layouts: {}' \
  'BarState does not own persisted per-monitor Quick Settings layouts'
contains "$BAR_STATE" 'function quickSettingsLayoutFor(name)' \
  'BarState does not expose normalized per-monitor Quick Settings layout state'
contains "$QUICK_SETTINGS" 'function quickSettingsSectionRow(sectionId)' \
  'Quick Settings sections do not derive rows from the per-monitor layout'
contains "$QUICK_SETTINGS" 'function quickSettingsSectionVisible(sectionId)' \
  'Quick Settings sections do not derive visibility from the per-monitor layout'
contains "$QUICK_SETTINGS" 'FlyoutEdgeLayout.sectionRow(bottomEdgeLayout, index, visibleOrder.length)' \
  'Quick Settings custom order no longer preserves existing top/bottom edge inversion'
contains "$QUICK_SETTINGS" '"save-quick-settings-layout"' \
  'Quick Settings Save does not persist the current layout draft'
contains "$QUICK_SETTINGS" '"copy-flyout-with-layout"' \
  'Copy to Displays does not include the current Quick Settings layout draft'
contains "$QUICK_SETTINGS" '"reset-quick-settings-layout"' \
  'Reset Quick Settings does not restore the stock layout'

contains "$FLYOUT_SETTINGS" 'property var quickSettingsOrder: []' \
  'Quick Settings flyout settings do not accept the current section order'
contains "$FLYOUT_SETTINGS" 'property var quickSettingsHidden: []' \
  'Quick Settings flyout settings do not accept current hidden sections'
contains "$FLYOUT_SETTINGS" 'signal quickSettingsVisibilityRequested(string sectionId, bool visible)' \
  'Quick Settings flyout settings do not expose direct per-section visibility toggles'
contains "$FLYOUT_SETTINGS" 'model: root.quickSettingsOrder' \
  'Quick Settings settings page does not render all section toggles inline'
contains "$FLYOUT_SETTINGS" 'label: root.quickSettingsSectionLabel(String(modelData))' \
  'inline Quick Settings section toggles are not labeled from their section ids'
contains "$FLYOUT_SETTINGS" 'active: root.quickSettingsSectionVisible(String(modelData))' \
  'inline Quick Settings section toggles do not show current visibility state'
contains "$FLYOUT_SETTINGS" 'root.quickSettingsVisibilityRequested(sectionId, !shown)' \
  'inline Quick Settings section toggles do not change section visibility directly'
contains "$FLYOUT_SETTINGS" 'label: "Reorder…"' \
  'Quick Settings settings page does not retain a compact path to section reordering'
contains "$FLYOUT_SETTINGS" 'label: "Stock Layout"' \
  'Quick Settings settings page does not expose an inline stock-layout reset'
not_contains "$FLYOUT_SETTINGS" 'label: "Customize Layout…"' \
  'Quick Settings settings page still hides section visibility behind Customize Layout'

contains "$QUICK_SETTINGS" 'quickSettingsOrder: root.layoutOrderDraft' \
  'Quick Settings does not pass the current section order into inline settings toggles'
contains "$QUICK_SETTINGS" 'quickSettingsHidden: root.layoutHiddenDraft' \
  'Quick Settings does not pass hidden sections into inline settings toggles'
contains "$QUICK_SETTINGS" 'onQuickSettingsVisibilityRequested: (sectionId, visible) =>' \
  'Quick Settings does not wire inline section toggles to immediate persistence'
contains "$QUICK_SETTINGS" 'root.setQuickSettingsSectionVisible(sectionId, visible)' \
  'Quick Settings inline section toggles bypass the established visibility path'
contains "$QUICK_SETTINGS" 'onQuickSettingsLayoutResetRequested: root.resetQuickSettingsLayoutDraft()' \
  'Quick Settings inline Stock Layout does not use the established reset path'

contains "$LAYOUT_EDITOR" 'signal moveRequested(string sectionId, int delta)' \
  'layout toolbar does not expose selected-section reordering'
contains "$QUICK_SETTINGS" 'id: layoutOverlay' \
  'direct editing does not overlay the actual Quick Settings cards'
contains "$QUICK_SETTINGS" 'model: settingsColumn.editableCards' \
  'direct editing is not attached to the actual card objects'
contains "$QUICK_SETTINGS" 'root.finishLayoutDrag()' \
  'drag release does not persist the selected card position'
contains "$QUICK_SETTINGS" 'root.setQuickSettingsSectionVisible(sectionOverlay.sectionId, !sectionOverlay.shown)' \
  'direct edit eye toggle does not use the established visibility writer'
contains "$LAYOUT_EDITOR" 'root.moveRequested(root.selectedSection, -1)' \
  'layout toolbar lacks the fixed selected-section up control'
contains "$LAYOUT_EDITOR" 'root.moveRequested(root.selectedSection, 1)' \
  'layout toolbar lacks the fixed selected-section down control'
contains "$LAYOUT_EDITOR" 'root.confirmReset = false; root.resetRequested();' \
  'stock layout reset does not require confirmation in the toolbar'
contains "$BAR_STATE" 'function quickSettingsPresets()' \
  'BarState does not expose normalized named presets'
contains "$QUICK_SETTINGS" '"save-quick-settings-preset"' \
  'named preset save is not wired to the state writer'
contains "$QUICK_SETTINGS" '"copy-quick-settings-layout", JSON.stringify(preset.order)' \
  'preset application does not use layout-only copying'

if grep -Fq 'quickSettingsSectionRow("power-mode")' "$QUICK_SETTINGS"; then
  fail 'inert Power Mode compatibility host is still exposed as a customizable section'
fi
if grep -Fq '"power-mode",' "$BAR_STATE"; then
  fail 'BarState still includes inert Power Mode in the default Quick Settings section order'
fi
if grep -Fq '"power-mode"' "$STATE_SCRIPT"; then
  fail 'application-state validator still accepts inert Power Mode as a Quick Settings section'
fi

for section in \
  brightness output-volume bar display-effects submap \
  wallpaper awtarchy smtty scheduler numlock title-bars
do
  contains "$QUICK_SETTINGS" "quickSettingsSectionRow(\"${section}\")" \
    "Quick Settings section ${section} is not wired to dynamic row ordering"
  contains "$QUICK_SETTINGS" "quickSettingsSectionVisible(\"${section}\")" \
    "Quick Settings section ${section} is not wired to per-monitor visibility"
done

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/cache/awtarchy" "$TMP/home"
STATE_FILE="$TMP/cache/awtarchy/quickshell-state.json"

cat >"$STATE_FILE" <<'JSON'
{
  "enabled": true,
  "monitors": {"DP-1": {"position": "bottom"}},
  "quick_settings_views": {"DP-1": {"width": 900, "height": 800, "saved": true, "save_version": 2}},
  "unrelated": {"preserve": "yes"}
}
JSON

run_state() {
  env \
    HOME="$TMP/home" \
    XDG_CACHE_HOME="$TMP/cache" \
    HYPR_QUICKSHELL_SCRIPT="$TMP/missing-quickshell.sh" \
    bash "$STATE_SCRIPT" "$@"
}

run_state save-quick-settings-layout DP-1 "$CUSTOM_ORDER" "$HIDDEN"

jq -e --argjson order "$CUSTOM_ORDER" --argjson hidden "$HIDDEN" '
  .quick_settings_layouts["DP-1"].order == $order
  and .quick_settings_layouts["DP-1"].hidden == $hidden
  and .quick_settings_layouts["DP-1"].save_version == 1
  and .unrelated.preserve == "yes"
  and .monitors["DP-1"].position == "bottom"
' "$STATE_FILE" >/dev/null \
  || fail 'valid per-monitor layout was not persisted without disturbing unrelated state'

run_state copy-quick-settings-layout "$CUSTOM_ORDER" "$HIDDEN" DP-2 DP-3
jq -e '
  .quick_settings_layouts["DP-2"] == .quick_settings_layouts["DP-1"]
  and .quick_settings_layouts["DP-3"] == .quick_settings_layouts["DP-1"]
' "$STATE_FILE" >/dev/null \
  || fail 'Quick Settings layout draft was not copied identically to target displays'

cp "$STATE_FILE" "$TMP/before-invalid.json"
for invalid_order in \
  '["brightness","brightness","bar","display-effects","submap","wallpaper","awtarchy","smtty","scheduler","numlock","title-bars"]' \
  '["brightness","output-volume","bar","display-effects","submap","wallpaper","awtarchy","smtty","scheduler","numlock","unknown"]' \
  '["brightness","output-volume","power-mode","bar","display-effects","submap","wallpaper","awtarchy","smtty","scheduler","numlock","title-bars"]'
do
  if run_state save-quick-settings-layout DP-1 "$invalid_order" '[]' >/dev/null 2>&1; then
    fail 'invalid Quick Settings section order was accepted'
  fi
done

if run_state save-quick-settings-layout DP-1 "$DEFAULT_ORDER" "$DEFAULT_ORDER" >/dev/null 2>&1; then
  fail 'layout that hides every Quick Settings section was accepted'
fi
cmp -s "$STATE_FILE" "$TMP/before-invalid.json" \
  || fail 'rejected Quick Settings layout modified persistent state'

run_state save-quick-settings-preset 'Gaming layout' "$CUSTOM_ORDER" "$HIDDEN"
jq -e --argjson order "$CUSTOM_ORDER" --argjson hidden "$HIDDEN" '
    .quick_settings_layout_presets["Gaming layout"] == {order:$order, hidden:$hidden, save_version:1}
    and .quick_settings_views["DP-1"].width == 900
    and .unrelated.preserve == "yes"
' "$STATE_FILE" >/dev/null || fail 'preset save changed unrelated state or lost layout'
if run_state save-quick-settings-preset 'Gaming layout' "$DEFAULT_ORDER" '[]' >/dev/null 2>&1; then
    fail 'duplicate named layout silently replaced existing preset'
fi
if run_state save-quick-settings-preset '../bad' "$DEFAULT_ORDER" '[]' >/dev/null 2>&1; then
    fail 'invalid preset name accepted'
fi
run_state reset-quick-settings-layout DP-1
jq -e '
  (.quick_settings_layouts["DP-1"] | not)
  and .quick_settings_layouts["DP-2"] != null
  and .unrelated.preserve == "yes"
' "$STATE_FILE" >/dev/null \
  || fail 'reset did not remove only the requested display layout'

# Managed history must recognize every stock file changed by this feature.
missing_history=0
for rel in \
  .config/hypr/scripts/quickshell_application_state.sh \
  .config/quickshell/awtarchy/BarState.qml \
  .config/quickshell/awtarchy/FlyoutSettings.qml \
  .config/quickshell/awtarchy/QuickSettings.qml \
  .config/quickshell/awtarchy/QuickSettingsLayoutEditor.qml
do
  source_file="${ROOT}/config/${rel#.config/}"
  digest="$(sha256sum "$source_file" | awk '{print $1}')"
  if ! grep -Fq -- "$digest"$'\t'"$rel" "$HISTORY"; then
    printf 'MISSING_HISTORY_HASH: %s\t%s\n' "$digest" "$rel" >&2
    missing_history=1
  fi
done
[[ $missing_history -eq 0 ]] \
  || fail 'managed history is missing current Quick Settings layout stock hashes'

printf '%s\n' 'PASS: Quick Settings exposes all 11 section toggles inline while preserving per-display reorder and persistence.'
