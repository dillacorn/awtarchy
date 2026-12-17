#!/usr/bin/env bash

set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

CONFIG_HOME="$TMP/config"
BIN="$TMP/bin"
LOG="$TMP/calls.log"
COUNT="$TMP/qs-count"

mkdir -p "$CONFIG_HOME/hypr/scripts" "$CONFIG_HOME/awtarchy/scripts" "$BIN"
cp "$ROOT/config/awtarchy/scripts/theme_select.sh" "$CONFIG_HOME/awtarchy/scripts/theme_select.sh"

fail() {
    printf 'FAIL: %s\n' "$*" >&2
    exit 1
}

cat >"$BIN/qs" <<'EOF_QS'
#!/usr/bin/env bash
set -euo pipefail

count=0
if [[ -r "${AWTARCHY_TEST_QS_COUNT:?}" ]]; then
    read -r count <"${AWTARCHY_TEST_QS_COUNT}"
fi
count=$((count + 1))
printf '%s\n' "$count" >"${AWTARCHY_TEST_QS_COUNT}"

{
    printf 'qs'
    printf ' %s' "$@"
    printf '\n'
} >>"${AWTARCHY_TEST_LOG:?}"

if [[ ${AWTARCHY_TEST_QS_FAIL_FIRST:-0} == 1 && $count -eq 1 ]]; then
    exit 1
fi

if [[ " $* " == *" control ping "* ]]; then
    printf 'ok\n'
elif [[ -n ${AWTARCHY_TEST_QS_RESULT:-} ]]; then
    printf '%s\n' "$AWTARCHY_TEST_QS_RESULT"
fi
EOF_QS

cat >"$BIN/hyprctl" <<'EOF_HYPR'
#!/usr/bin/env bash
exit 0
EOF_HYPR

cat >"$CONFIG_HOME/hypr/scripts/quickshell.sh" <<'EOF_MANAGER'
#!/usr/bin/env bash
set -euo pipefail
{
    printf 'manager'
    printf ' %s' "$@"
    printf '\n'
} >>"${AWTARCHY_TEST_LOG:?}"
EOF_MANAGER

chmod 0755 "$BIN/qs" "$BIN/hyprctl" "$CONFIG_HOME/hypr/scripts/quickshell.sh"

TEST_ENV=(
    "XDG_CONFIG_HOME=$CONFIG_HOME"
    "PATH=$BIN:$PATH"
    "AWTARCHY_TEST_LOG=$LOG"
    "AWTARCHY_TEST_QS_COUNT=$COUNT"
    "AWTARCHY_TEST_QS_RESULT=true"
    "WAYLAND_DISPLAY=wayland-test"
    "XDG_CURRENT_DESKTOP=Hyprland"
)

run_script() {
    local script="$1"
    shift
    env "${TEST_ENV[@]}" "$@" bash "$ROOT/$script"
}

assert_hot_path() {
    local script="$1"
    shift
    : >"$LOG"
    rm -f -- "$COUNT"
    run_script "$script" "$@"
    if grep -Fq -- 'manager ' "$LOG"; then
        fail "$script invoked quickshell.sh on the running-shell hot path"
    fi
    grep -Fq -- 'qs -c awtarchy ipc call' "$LOG" \
        || fail "$script did not attempt direct Quickshell IPC"
}

for script in \
    config/hypr/scripts/quickshell_quick_settings_toggle.sh \
    config/hypr/scripts/quickshell_notifications_toggle.sh \
    config/hypr/scripts/quickshell_clipboard_toggle.sh \
    config/hypr/scripts/quickshell_lockscreen_editor.sh \
    config/hypr/scripts/theme_select.sh \
    config/hypr/scripts/quickshell_notification_dismiss.sh \
    config/hypr/scripts/quickshell_bar_flip.sh \
    config/hypr/scripts/quickshell_bar_rotate.sh \
    config/hypr/scripts/quickshell_bar_toggle.sh
do
    assert_hot_path "$script"
done

assert_hot_path config/hypr/scripts/quickshell_power_menu.sh

: >"$LOG"
rm -f -- "$COUNT"
run_script config/hypr/scripts/quickshell_quick_settings_toggle.sh AWTARCHY_TEST_QS_FAIL_FIRST=1
grep -Fq -- 'manager start' "$LOG" \
    || fail 'Quick Settings cold-start fallback did not invoke quickshell.sh start'
[[ "$(grep -Fc -- 'qs -c awtarchy ipc call quicksettings toggle' "$LOG")" -eq 2 ]] \
    || fail 'Quick Settings cold-start fallback did not retry IPC exactly once'

: >"$LOG"
rm -f -- "$COUNT"
run_script config/hypr/scripts/quickshell_bar_flip.sh AWTARCHY_TEST_QS_FAIL_FIRST=1
grep -Fq -- 'manager flip-focused' "$LOG" \
    || fail 'bar flip cold-start fallback did not preserve the manager command'

: >"$LOG"
rm -f -- "$COUNT"
run_script config/hypr/scripts/quickshell_power_menu.sh AWTARCHY_TEST_QS_FAIL_FIRST=1
grep -Fq -- 'manager start' "$LOG" \
    || fail 'Power Menu cold-start fallback did not invoke quickshell.sh start'
[[ "$(grep -Fc -- 'qs -c awtarchy ipc call powermenu begin' "$LOG")" -eq 2 ]] \
    || fail 'Power Menu cold-start fallback did not retry begin IPC exactly once'

SHELL_QML="$ROOT/config/quickshell/awtarchy/shell.qml"
BAR_STATE="$ROOT/config/quickshell/awtarchy/BarState.qml"
QUICK_SETTINGS="$ROOT/config/quickshell/awtarchy/QuickSettings.qml"
LAUNCHER="$ROOT/config/quickshell/awtarchy/Launcher.qml"
CLIPBOARD="$ROOT/config/quickshell/awtarchy/ClipboardMenu.qml"
NOTIFICATIONS="$ROOT/config/quickshell/awtarchy/Notifications.qml"
NETWORK="$ROOT/config/quickshell/awtarchy/NetworkMenu.qml"
BLUETOOTH="$ROOT/config/quickshell/awtarchy/BluetoothMenu.qml"
BATTERY="$ROOT/config/quickshell/awtarchy/BatteryMenu.qml"

for method in flipBarFocused rotateBarFocused toggleBarAutoHideFocused; do
    grep -Fq -- "function ${method}()" "$SHELL_QML" \
        || fail "shell control path is missing ${method}()"
done

grep -Fq -- 'BarState.setLivePosition(monitor, target);' "$SHELL_QML" \
    || fail 'bar position hotkeys do not update live QML state first'
grep -Fq -- 'BarState.setLiveAutoHide(monitor, target);' "$SHELL_QML" \
    || fail 'bar auto-hide hotkey does not update live QML state first'
grep -Fq -- 'property var liveAutoHide: ({})' "$BAR_STATE" \
    || fail 'BarState is missing the live auto-hide override'
grep -Fq -- 'function reconcileHotkeyOverrides()' "$BAR_STATE" \
    || fail 'BarState does not reconcile hotkey overrides after persistence'
grep -Fq -- 'property var stateCache: ({})' "$BAR_STATE" \
    || fail 'BarState does not cache parsed shell state'
grep -Fq -- 'function rebuildStateCache()' "$BAR_STATE" \
    || fail 'BarState has no state-cache refresh path'
grep -Fq -- 'return stateCacheReady ? stateCache : emptyData();' "$BAR_STATE" \
    || fail 'BarState.data() still reparses state instead of returning the cache'

python3 - "$BAR_STATE" "$QUICK_SETTINGS" "$LAUNCHER" "$CLIPBOARD" "$NOTIFICATIONS" "$NETWORK" "$BLUETOOTH" "$BATTERY" <<'PY'
import re
import sys

bar_state = open(sys.argv[1], encoding="utf-8").read()
quick = open(sys.argv[2], encoding="utf-8").read()
launcher = open(sys.argv[3], encoding="utf-8").read()
clipboard = open(sys.argv[4], encoding="utf-8").read()
notifications = open(sys.argv[5], encoding="utf-8").read()
network = open(sys.argv[6], encoding="utf-8").read()
bluetooth = open(sys.argv[7], encoding="utf-8").read()
battery = open(sys.argv[8], encoding="utf-8").read()

for name in (
    "setLivePosition",
    "setLiveEnabled",
    "setLiveAutoHide",
    "setLiveBarSize",
    "setLiveIconScale",
    "setLiveBarTransparency",
):
    match = re.search(
        rf"function {name}\([^)]*\) \{{(?P<body>.*?)\n    \}}",
        bar_state,
        re.S,
    )
    if match is None:
        raise SystemExit(f"FAIL: BarState is missing {name}()")
    if "revision++" in match.group("body"):
        raise SystemExit(f"FAIL: {name}() still invalidates global BarState revision")

if bar_state.count("JSON.parse(text)") != 1:
    raise SystemExit("FAIL: BarState shell state is parsed in more than one path")

required_quick = (
    "property string preparedOpenKey:",
    "property string preparedStateMonitor:",
    "property int preparedStateRevision:",
    "property bool secondaryCardsActive:",
    "function ensurePreparedState(targetScreen)",
    "function preparationForScreen(targetScreen)",
    "function prewarmFocused()",
    "id: prewarmProcess",
    "id: quickSettingsStartupPrewarm",
    "interval: 2400",
    "if (preparedOpenKey === preparation.key)",
    "finishPreparedOpen(0, true);",
    "id: quickSettingsOpenStatusRefresh",
    "interval: 160",
    "id: quickSettingsSecondaryCardsRefresh",
    "interval: 320",
    "function requestStatus(targetScreen, forceBrightness)",
    'refreshBrightness ? "refresh-brightness" : "cached-brightness"',
    "requestStatus(targetScreen);",
    "root.refreshStatus(true);",
)
for needle in required_quick:
    if needle not in quick:
        raise SystemExit(f"FAIL: Quick Settings preload contract missing: {needle}")

if 'prepareProcess.exec(preparation.args);' not in quick:
    raise SystemExit("FAIL: Quick Settings lost blocking prepare fallback for stale cache")
if 'root.prewarmEnabled = true;' not in quick:
    raise SystemExit("FAIL: Quick Settings startup warmup is not gated until login settles")
if 'preparedStateRevision === BarState.revision' not in quick:
    raise SystemExit("FAIL: Quick Settings does not reuse warmed state by BarState revision")
if quick.count('active: root.secondaryCardsActive') != 4:
    raise SystemExit("FAIL: Quick Settings secondary status cards are not deferred consistently")
if quick.count('active: quickSettingsWindow.visible') != 1:
    raise SystemExit("FAIL: unexpected immediate Quick Settings card activation remains")
if "enabled: FlyoutManager.animationsEnabled" not in quick:
    raise SystemExit("FAIL: Quick Settings no longer uses the launcher-style presentation fade")
if "duration: root.panelFadeDuration" not in quick:
    raise SystemExit("FAIL: Quick Settings presentation fade no longer uses the shared 140ms duration")
if "fastPresentation" in quick:
    raise SystemExit("FAIL: Quick Settings still bypasses its presentation fade for keyboard opens")

for name, text, startup_id, interval, finish_call in (
    ("Launcher", launcher, "launcherStartupPrewarm", "interval: 700", "finishPreparedOpen(0, true);"),
    ("Clipboard", clipboard, "clipboardStartupPrewarm", "interval: 1300", "finishPreparedOpen(0, true);"),
    ("Notifications", notifications, "notificationsStartupPrewarm", "interval: 1900", "finishPreparedCenterOpen(0, true);"),
):
    for needle in (
        "property string preparedOpenKey:",
        "property string pendingPrewarmKey:",
        "property bool prewarmEnabled:",
        "function prewarmFocused()",
        "id: prewarmProcess",
        f"id: {startup_id}",
        interval,
        finish_call,
        "prewarmProcess.running = false;",
    ):
        if needle not in text:
            raise SystemExit(f"FAIL: {name} prewarm contract missing: {needle}")
    if "prepareProcess.exec(preparation.args);" not in text:
        raise SystemExit(f"FAIL: {name} lost blocking prepare fallback for stale cache")

for name, text in (
    ("Network", network),
    ("Bluetooth", bluetooth),
    ("Battery", battery),
):
    for needle in (
        "property string preparedOpenKey:",
        "property string pendingPrewarmKey:",
        "function preparationForScreen(targetScreen)",
        "function prewarmForScreen(targetScreen)",
        "id: prewarmProcess",
        "if (preparedOpenKey === preparation.key)",
        "finishPreparedOpen(0, true);",
        "prewarmProcess.running = false;",
        "prepareProcess.exec(preparation.args);",
    ):
        if needle not in text:
            raise SystemExit(f"FAIL: {name} bar prewarm contract missing: {needle}")

if "function prewarmForScreen(targetScreen)" not in clipboard:
    raise SystemExit("FAIL: Clipboard has no exact-monitor bar-hover prewarm path")
if "function prewarmForItem(targetScreen, anchorItem)" not in notifications:
    raise SystemExit("FAIL: Notifications have no exact-anchor bar-hover prewarm path")
if "function prewarmForScreen(targetScreen, targetPlacement)" not in launcher:
    raise SystemExit("FAIL: Launcher has no exact-monitor bar-hover prewarm path")

if "property var incomingEntries: []" not in clipboard:
    raise SystemExit("FAIL: Clipboard does not retain a separate incoming refresh model")
if "id: clipboardListRefresh" not in clipboard or "interval: 120" not in clipboard:
    raise SystemExit("FAIL: Clipboard list refresh is not deferred behind the first frame")
if "incomingEntries = [];" not in clipboard:
    raise SystemExit("FAIL: Clipboard refresh does not reset only the incoming model")
if "entries = [];" in re.search(
        r"function startListLoadNow\(\) \{(?P<body>.*?)\n    \}", clipboard, re.S
    ).group("body"):
    raise SystemExit("FAIL: Clipboard still blanks retained rows before fresh data arrives")
PY

printf '%s\n' 'PASS: Quickshell hotkeys and bar flyouts use direct IPC, cached state, and exact-target prewarm'
