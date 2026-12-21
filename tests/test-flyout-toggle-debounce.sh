#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
QML_DIR="${ROOT}/config/quickshell/awtarchy"
MANAGER="${QML_DIR}/FlyoutManager.qml"
SHELL="${QML_DIR}/shell.qml"
LAUNCHER="${QML_DIR}/Launcher.qml"
QUICK_SETTINGS="${QML_DIR}/QuickSettings.qml"
NOTIFICATIONS="${QML_DIR}/Notifications.qml"
CLIPBOARD="${QML_DIR}/ClipboardMenu.qml"
BAR="${QML_DIR}/Bar.qml"
BAR_BUTTON="${QML_DIR}/BarButton.qml"
TOGGLE="${ROOT}/config/hypr/scripts/toggle_animations.sh"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

require_source() {
  local file="$1" expected="$2" description="$3"
  grep -Fq -- "$expected" "$file" || fail "$description"
}

require_source "$MANAGER" 'readonly property int toggleDebounceMs: 0' \
  'flyout manager still imposes an artificial toggle cooldown'
require_source "$MANAGER" 'function acceptToggle(surface)' \
  'flyout manager is missing the shared toggle gate'
require_source "$MANAGER" 'if (toggleDebounceMs <= 0)' \
  'flyout manager does not bypass timestamp bookkeeping when cooldown is disabled'

require_source "$BAR_BUTTON" 'signal hoverEntered()' \
  'bar buttons do not expose a flyout prewarm hover hook'
require_source "$BAR_BUTTON" 'root.hoverEntered();' \
  'bar buttons do not emit the flyout prewarm hover hook'
for hook in \
  'Launcher.prewarmForScreen(bar.screen)' \
  'QuickSettings.prewarmForScreen(bar.screen)' \
  'AiMenu.prewarmForScreen(bar.screen)' \
  'BatteryMenu.prewarmForScreen(bar.screen)' \
  'NetworkMenu.prewarmForScreen(bar.screen)' \
  'BluetoothMenu.prewarmForScreen(bar.screen)' \
  'ClipboardMenu.prewarmForScreen(bar.screen)' \
  'Notifications.prewarmForItem(bar.screen, notificationButton)'
do
  require_source "$BAR" "$hook" "bar is missing prewarm hook: $hook"
done
require_source "$BAR" \
  'Notifications.prewarmForItem(bar.screen, notificationButtonVertical)' \
  'vertical notification button is missing its exact-anchor prewarm hook'

require_source "${QML_DIR}/Launcher.qml" \
  'FlyoutManager.acceptToggle("launcher")' \
  'application launcher bar path bypasses the toggle gate'
python3 - "$LAUNCHER" <<'PY'
import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
match = re.search(r'function toggleFocused\(\) \{(?P<body>.*?)\n    \}', text, re.S)
if match is None:
    raise SystemExit("FAIL: launcher toggleFocused() function is missing")
if 'FlyoutManager.acceptToggle("launcher")' in match.group("body"):
    raise SystemExit("FAIL: launcher keyboard/IPC toggle is still debounced")
PY
require_source "${QML_DIR}/QuickSettings.qml" \
  'FlyoutManager.acceptToggle("quick-settings")' \
  'quick settings bypasses the toggle gate'
require_source "${QML_DIR}/AiMenu.qml" \
  'FlyoutManager.acceptToggle("ai")' \
  'AI flyout bypasses the toggle gate'
require_source "${QML_DIR}/NetworkMenu.qml" \
  'FlyoutManager.acceptToggle("network")' \
  'network flyout bypasses the toggle gate'
require_source "${QML_DIR}/BluetoothMenu.qml" \
  'FlyoutManager.acceptToggle("bluetooth")' \
  'Bluetooth flyout bypasses the toggle gate'
require_source "${QML_DIR}/BatteryMenu.qml" \
  'FlyoutManager.acceptToggle("battery")' \
  'Battery flyout bypasses the toggle gate'
require_source "${QML_DIR}/ClipboardMenu.qml" \
  'FlyoutManager.acceptToggle("clipboard")' \
  'clipboard flyout bypasses the toggle gate'
require_source "${QML_DIR}/Notifications.qml" \
  'FlyoutManager.acceptToggle("notifications")' \
  'notifications flyout bypasses the toggle gate'

python3 - "$QUICK_SETTINGS" "$NOTIFICATIONS" "$CLIPBOARD" <<'PY'
import re
import sys

for path in sys.argv[1:]:
    text = open(path, encoding="utf-8").read()
    match = re.search(r'function toggleFocused\(\) \{(?P<body>.*?)\n    \}', text, re.S)
    if match is None:
        raise SystemExit(f"FAIL: {path} is missing toggleFocused()")
    if 'FlyoutManager.acceptToggle(' in match.group("body"):
        raise SystemExit(f"FAIL: {path} keyboard/IPC toggle is still debounced")

for path in sys.argv[1:3]:
    text = open(path, encoding="utf-8").read()
    if 'function toggle(): void { root.toggleFocused(); }' not in text:
        raise SystemExit(f"FAIL: {path} IPC toggle does not use the undebounced focused path")
PY
require_source "${QML_DIR}/PowerMenu.qml" \
  'FlyoutManager.acceptToggle("power")' \
  'power menu bypasses the toggle gate'
require_source "${QML_DIR}/PowerMenu.qml" \
  'radius: 0' \
  'power menu action tiles are still rounded'
if grep -Fq -- 'radius: 20' "${QML_DIR}/PowerMenu.qml"; then
  fail 'power menu still contains the old rounded action-tile radius'
fi

# The power menu actions stay on one focused display, while every other screen
# receives the same dim shade without gaining keyboard focus or duplicate action
# controls.
require_source "${QML_DIR}/PowerMenu.qml" \
  'readonly property color shadeColor:' \
  'power menu does not own one shared shade color'
require_source "${QML_DIR}/PowerMenu.qml" \
  'id: secondaryShadeVariants' \
  'power menu does not create per-screen secondary shades'
require_source "${QML_DIR}/PowerMenu.qml" \
  'model: Quickshell.screens' \
  'power menu secondary shades do not cover all connected screens'
require_source "${QML_DIR}/PowerMenu.qml" \
  'screen: modelData' \
  'power menu secondary shade is not bound to its screen'
require_source "${QML_DIR}/PowerMenu.qml" \
  'modelData.name !== powerWindow.screen.name' \
  'power menu secondary shade does not exclude the focused action screen'
require_source "${QML_DIR}/PowerMenu.qml" \
  'focusable: false' \
  'power menu secondary shades can steal keyboard focus'
shade_color_uses="$(grep -Fc -- 'color: root.shadeColor' "${QML_DIR}/PowerMenu.qml" || true)"
[[ "$shade_color_uses" -eq 2 ]] \
  || fail 'power menu focused and secondary surfaces do not share the same shade color'
action_models="$(grep -Fc -- 'model: root.actions' "${QML_DIR}/PowerMenu.qml" || true)"
[[ "$action_models" -eq 1 ]] \
  || fail 'power menu duplicates action controls across monitors'

require_source "${QML_DIR}/Bar.qml" \
  'onClicked: PowerMenu.toggleForScreen(bar.screen)' \
  'bar power button does not use the damped toggle path'

require_source "${QML_DIR}/QuickSettings.qml" \
  'label: "Themes"' \
  'quick settings do not expose the theme picker'
require_source "${QML_DIR}/FlyoutSettings.qml" \
  'signal themePickerRequested()' \
  'flyout settings do not expose the theme-picker request signal'
require_source "${QML_DIR}/QuickSettings.qml" \
  'onThemePickerRequested: root.openThemeMenu()' \
  'quick settings do not handle the theme-picker request'
require_source "${QML_DIR}/QuickSettings.qml" \
  'ThemePicker.toggleForScreen(activeScreen);' \
  'quick settings do not toggle the theme picker on their active display'
require_source "${QML_DIR}/ThemePicker.qml" \
  'function openForScreen(target)' \
  'theme picker cannot target the Quick Settings display'

require_source "$MANAGER" \
  'readonly property string animationStatePath: runtimeDir + "/hypr-animations-enabled"' \
  'shared animation-state path is missing'
require_source "$MANAGER" \
  'readonly property bool animationsEnabled: animationStateFile.text().trim() !== "0"' \
  'shared animation-state gate is missing'
require_source "$MANAGER" \
  'property FileView animationStateFile: FileView {' \
  'flyout manager must own FileView through an explicit QtObject property'
require_source "$MANAGER" \
  'path: root.animationStatePath' \
  'shared animation-state FileView does not use the Super+A state path'
require_source "$MANAGER" \
  'watchChanges: true' \
  'shared animation-state file is not watched for Super+A changes'
for flyout in QuickSettings.qml AiMenu.qml NetworkMenu.qml BluetoothMenu.qml BatteryMenu.qml ClipboardMenu.qml Notifications.qml; do
  path="${QML_DIR}/${flyout}"
  require_source "$path" 'property bool panelPresented: false' \
    "${flyout} is missing local panel presentation state"
  require_source "$path" 'readonly property int panelFadeDuration: 140' \
    "${flyout} fade duration does not match the launcher"
  require_source "$path" 'opacity: root.panelPresented ? 1 : 0' \
    "${flyout} panel opacity is not driven locally"
  require_source "$path" 'Behavior on opacity {' \
    "${flyout} panel is missing an opacity behavior"
  require_source "$path" 'enabled: FlyoutManager.animationsEnabled' \
    "${flyout} fade does not honor Super+A"
  require_source "$path" 'duration: root.panelFadeDuration' \
    "${flyout} fade does not use the local duration"
  require_source "$path" 'easing.type: Easing.OutCubic' \
    "${flyout} fade easing does not match the launcher"
  if grep -Fq -- 'closeFadePending' "$path"; then
    fail "${flyout} still keeps a transparent mapped window alive during close"
  fi
  if grep -Fq -- 'closeFadeTimer' "$path"; then
    fail "${flyout} still delays unmapping after the panel fades"
  fi
  if grep -Fq -- 'Qt.callLater(() => root.panelPresented = true);' "$path"; then
    fail "${flyout} still maps a transparent panel before starting the fade"
  fi
  case "$flyout" in
    QuickSettings.qml) window_id='quickSettingsWindow' ;;
    AiMenu.qml) window_id='aiWindow' ;;
    NetworkMenu.qml) window_id='networkWindow' ;;
    BluetoothMenu.qml) window_id='bluetoothWindow' ;;
    BatteryMenu.qml) window_id='batteryWindow' ;;
    ClipboardMenu.qml) window_id='clipboardWindow' ;;
    Notifications.qml) window_id='centerWindow' ;;
  esac
  presented_line="$(grep -nF -- 'panelPresented = true;' "$path" | head -n1 | cut -d: -f1)"
  visible_line="$(grep -nF -- "${window_id}.visible = true;" "$path" | head -n1 | cut -d: -f1)"
  if [[ "$flyout" == "QuickSettings.qml" || "$flyout" == "AiMenu.qml" \
      || "$flyout" == "NetworkMenu.qml" || "$flyout" == "BluetoothMenu.qml" \
      || "$flyout" == "BatteryMenu.qml" ]]; then
    [[ -n "$presented_line" && -n "$visible_line" && "$visible_line" -lt "$presented_line" ]] \
      || fail "${flyout} does not map before starting its visible fade"
  else
    [[ -n "$presented_line" && -n "$visible_line" && "$presented_line" -lt "$visible_line" ]] \
      || fail "${flyout} does not start panel presentation before mapping the window"
  fi
done

if grep -Fq -- 'managedFlyoutWindow(' "$SHELL"; then
  fail 'shell still contains the broken singleton-child window lookup'
fi
if grep -Fq -- 'windowLookupRevision' "$MANAGER"; then
  fail 'flyout manager still contains obsolete window lookup revision state'
fi

require_source "$LAUNCHER" \
  'duration: 140' \
  'launcher reference fade duration changed unexpectedly'
require_source "$LAUNCHER" \
  'easing.type: Easing.OutCubic' \
  'launcher reference fade easing changed unexpectedly'
require_source "$TOGGLE" \
  'hypr-animations-enabled' \
  'Super+A animation state file changed unexpectedly'

printf '%s\n' 'Flyout rapid-toggle, prewarm, fade, and blur lifecycle regression test passed.'
