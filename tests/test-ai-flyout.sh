#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
QML_DIR="${ROOT}/config/quickshell/awtarchy"
SCRIPT_DIR="${ROOT}/config/hypr/scripts"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

require_file() {
  [[ -f "$1" ]] || fail "missing file: ${1#"$ROOT"/}"
}

require_source() {
  local file="$1" expected="$2" description="${3:-missing required source}"
  grep -Fq -- "$expected" "$file" || fail "$description"
}

require_count() {
  local file="$1" expected="$2" needle="$3" description="${4:-unexpected match count}" count
  count="$(grep -Fc -- "$needle" "$file" || true)"
  [[ "$count" -eq "$expected" ]] || fail "$description (expected $expected, found $count)"
}

AI_MENU="${QML_DIR}/AiMenu.qml"
AI_STATE="${QML_DIR}/AiState.qml"
BAR="${QML_DIR}/Bar.qml"
BAR_STATE="${QML_DIR}/BarState.qml"
FLYOUT_SETTINGS="${QML_DIR}/FlyoutSettings.qml"
QUICK_SETTINGS="${QML_DIR}/QuickSettings.qml"
MANAGER="${QML_DIR}/FlyoutManager.qml"
SHELL="${QML_DIR}/shell.qml"
PREPARE="${SCRIPT_DIR}/quickshell_flyout_prepare.sh"
POSITION="${SCRIPT_DIR}/quickshell_flyout_position.sh"
APP_STATE="${SCRIPT_DIR}/quickshell_application_state.sh"
SHARED_STATE="${ROOT}/config/awtarchy/scripts/quickshell_application_state.sh"
RUNTIME_RULES="${SCRIPT_DIR}/quickshell_runtime_rules.sh"

for file in "$AI_MENU" "$AI_STATE" "$BAR" "$BAR_STATE" "$FLYOUT_SETTINGS" \
  "$QUICK_SETTINGS" "$MANAGER" "$SHELL" \
  "$PREPARE" "$POSITION" "$APP_STATE" "$SHARED_STATE" "$RUNTIME_RULES"; do
  require_file "$file"
done

# The desktop shell owns one bounded, read-only status process. It never
# duplicates backend lifecycle logic or claims unsupported active state.
require_source "$AI_STATE" 'readonly property int refreshIntervalMs: 30000'
require_source "$AI_STATE" 'readonly property int processTimeoutMs: 16000'
require_source "$AI_STATE" 'if (statusReader.running) {'
require_source "$AI_STATE" 'refreshPending = true;'
require_source "$AI_STATE" 'Qt.callLater(() => root.refresh());'
require_source "$AI_STATE" 'statusReader.exec([awtarchyCommand, "ai", "bar-status"]);'
require_source "$AI_STATE" 'interval: root.processTimeoutMs'
require_source "$AI_STATE" 'statusReader.signal(15);'
require_source "$AI_STATE" 'statusReader.running = false;'
require_source "$AI_STATE" 'property int request: -1'
require_source "$AI_STATE" 'const request = statusReader.request;'
require_source "$AI_STATE" 'root.finishRefresh(request, 1, true);'
require_source "$AI_STATE" 'if (request !== activeStatusAttempt || request < 0)'
require_count "$AI_STATE" 1 'Qt.callLater(() => root.refresh());' \
  'AI status timeout and normal exit must share one pending refresh path'
require_source "$AI_STATE" 'generating: "unavailable"'
require_source "$AI_STATE" 'Active generation: unavailable'
require_source "$AI_STATE" 'Number(value.schema) === 2 || Number(value.schema) === 3'
require_source "$AI_STATE" 'function validThermal('
require_source "$AI_STATE" 'GPU thermal management: '
require_source "$AI_STATE" 'value.manual_max === undefined || value.manual_max === null'
require_source "$AI_STATE" 'value.workload_mode === "ai-only" || value.workload_mode === "any"'
require_source "$AI_STATE" 'manual maximum fan: on (held for '
require_source "$AI_STATE" '· manual max fan on'
require_source "$AI_STATE" 'parseStatus(statusOutput.text)'
require_source "$AI_STATE" 'stdout: StdioCollector {'
require_source "$AI_STATE" 'waitForEnd: true'
require_source "$AI_STATE" 'function hasRunningService()'
require_source "$AI_STATE" 'function runningBackendNames()'
require_source "$AI_STATE" 'return "󰚩";'
if grep -Fq 'return providerLines().join("\n")' "$AI_STATE"; then
    echo "AI hover must not dump advanced diagnostics" >&2
    exit 1
fi
require_source "$AI_STATE" 'statusData.strata.service) === "Serving"'
require_source "$AI_MENU" 'model: AiState.overviewRows()'
require_source "$AI_MENU" 'visible: root.diagnosticsOpen'
require_source "$AI_MENU" 'root.openManagedAiAction(["llama", "menu"])'
require_source "$AI_MENU" 'root.openManagedAiAction(["thermal"])'
require_source "$AI_MENU" 'Capture protected · click eye to allow screenshots'
require_source "$AI_STATE" 'function thermalOverview()'
require_source "$AI_MENU" 'AiState.confirmedResidentModelNames()'
require_source "$AI_MENU" 'root.openManagedAiAction(["models", "unload", modelData])'
if python3 - "$AI_STATE" <<'PY'
import re
import sys
text = open(sys.argv[1], encoding="utf-8").read()
functions = dict(re.findall(
    r'    function (?P<name>\w+)\(\) \{(?P<body>.*?)\n    \}', text, re.S))
for name in ("hasRunningService", "runningBackendNames", "confirmedResidentModelNames"):
    body = functions[name]
    if "cli_installed" in body or "basalt.command" in body:
        raise SystemExit(1)
raise SystemExit(0)
PY
then
  :
else
  fail 'AI status treats installed tools as running backends'
fi

# The compact indicator is conditional, theme-aware, and absent when status is
# unavailable rather than displaying a fabricated state.
require_source "$AI_STATE" 'readonly property bool compactAvailable:'
require_source "$AI_STATE" 'readonly property string barForeground:'
require_source "$BAR" 'visible: AiState.compactAvailable'
require_source "$BAR" 'label: AiState.compactText'
require_source "$BAR" 'foreground: AiState.barForeground'
require_source "$BAR" 'tooltip: AiState.barTooltip'
require_count "$BAR" 2 'onClicked: AiMenu.toggleForScreen(bar.screen)' \
  'AI flyout click binding must exist in both bar layouts'
require_count "$BAR" 2 'onRightClicked: AiMenu.toggleForScreen(bar.screen)' \
  'AI flyout right-click binding must exist in both bar layouts'

# AI uses the established managed flyout ownership, lifecycle, sizing, capture
# and persistence contracts instead of a second state owner.
require_source "$MANAGER" 'if (surface === "ai")'
require_source "$MANAGER" 'return "Awtarchy AI";'
require_source "$SHELL" 'if (surface === "ai")'
require_source "$SHELL" 'return AiMenu;'
require_source "$SHELL" 'readonly property bool aiReady: AiMenu !== null'
require_source "$AI_MENU" 'FlyoutManager.claim("ai", targetScreen.name);'
require_source "$AI_MENU" 'FlyoutManager.release("ai");'
require_source "$AI_MENU" 'FlyoutManager.acceptToggle("ai")'
require_source "$AI_MENU" 'Keys.onEscapePressed: root.close()'
require_source "$AI_MENU" 'CaptureEyeButton {'
require_source "$AI_MENU" 'enabled: FlyoutManager.animationsEnabled'
require_source "$AI_MENU" 'FloatingWindow {'
require_source "$AI_MENU" 'title: "Awtarchy AI"'
require_count "$AI_MENU" 1 'FloatingWindow {' \
  'AI flyout must expose exactly one toplevel for renderer transformations'

require_source "$BAR_STATE" 'readonly property int referenceAiWidth:'
require_source "$BAR_STATE" 'readonly property int referenceAiHeight:'
require_source "$BAR_STATE" 'ai_views: {}'
require_source "$BAR_STATE" 'function aiViewFor(name)'
require_source "$APP_STATE" "ai) printf 'ai_views\\n'"
require_source "$APP_STATE" 'clipboard|notifications|launcher|network|bluetooth|battery|ai)'
# The shared state backend (what the Sway/Umbriel application-state adapters
# forward to) must carry the same AI flyout support as the Hyprland copy.
# Drift here silently breaks the AI capture eye and AI display saves on the
# optional compositors, because their QML still calls set-capture/save-flyout ai.
require_source "$SHARED_STATE" "ai) printf 'ai_views\\n'"
require_source "$SHARED_STATE" 'clipboard|notifications|launcher|network|bluetooth|battery|ai)'
require_source "$AI_MENU" '"save-flyout", "ai", monitor,'
require_source "$AI_MENU" '["set-capture", "ai", next ? "true" : "false"]'

# Header save/gear controls must use the same Nerd Font glyphs as every other
# managed flyout (save U+F0C7 floppy, gear U+F013 cog). A non-rendering save
# glyph leaves the save button invisible and an empty gear label leaves an
# icon-less gear button (the rc.3 AI-flyout regression).
if python3 - "$AI_MENU" <<'PY'
import re
import sys

lines = open(sys.argv[1], encoding="utf-8").read().splitlines()
lookup = {}
for i, line in enumerate(lines):
    m = re.search(r'label:\s*"(.*)"', line)
    if not m:
        continue
    for j in range(i + 1, min(len(lines), i + 9)):
        cm = re.search(r'onClicked:\s*root\.(\w+)\(', lines[j])
        if cm:
            lookup.setdefault(cm.group(1), m.group(1))
            break

expected = {"saveDisplaySettings": "\uf0c7", "toggleSettings": "\uf013"}
for fn, want in expected.items():
    got = lookup.get(fn)
    if got != want:
        sys.stderr.write(
            "AI flyout %s button glyph is %s, expected %s\n" % (
                fn,
                ",".join("U+%04X" % ord(c) for c in got) if got else "EMPTY/absent",
                ",".join("U+%04X" % ord(c) for c in want)))
        raise SystemExit(1)
raise SystemExit(0)
PY
then
  :
else
  fail 'AI flyout save/gear buttons must use the standard flyout glyphs'
fi

# AI bar-visibility toggle: one persisted global flag (default visible) gated
# into the bar indicator and exposed as a single-button control in both the AI
# flyout and Quick Settings settings panels.
require_source "$BAR_STATE" 'function aiBarVisible()'
require_source "$BAR_STATE" 'ai_bar_visible: true'
require_count "$BAR" 2 'visible: AiState.compactAvailable && BarState.aiBarVisible()' \
  'AI bar-visibility gate must apply in both bar layouts'
require_count "$APP_STATE" 1 'set_ai_bar_visible()' \
  'exactly one AI bar-visibility writer in the Hyprland state backend'
require_count "$APP_STATE" 1 '    set-ai-bar-visible)' \
  'exactly one AI bar-visibility case in the Hyprland state backend'
require_count "$SHARED_STATE" 1 'set_ai_bar_visible()' \
  'exactly one AI bar-visibility writer in the shared state backend'
require_count "$SHARED_STATE" 1 '    set-ai-bar-visible)' \
  'exactly one AI bar-visibility case in the shared state backend'

# Functional: each state writer copy (Hyprland and the shared Sway/Umbriel
# backend) persists the AI bar flag and the AI capture surface while preserving
# unrelated keys. The shared copy previously rejected 'ai' as a capture surface,
# which left the AI flyout capture eye inert on the optional compositors.
visibility_home="$(mktemp -d)"
trap 'rm -rf -- "$visibility_home"' EXIT
mkdir -p -- "$visibility_home/.cache/awtarchy" "$visibility_home/.config"
run_visibility_state() {
  local writer="$1"; shift
  env HOME="$visibility_home" \
    XDG_CACHE_HOME="$visibility_home/.cache" \
    XDG_CONFIG_HOME="$visibility_home/.config" \
    HYPR_QUICKSHELL_SCRIPT=/bin/false \
    bash "$writer" "$@"
}
for state_writer in "$APP_STATE" "$SHARED_STATE"; do
  writer_name="${state_writer#${ROOT}/config/}"
  printf '%s\n' '{"enabled":true,"monitors":{},"launcher_sizes":{},"update_notifications_enabled":true}' \
    >"$visibility_home/.cache/awtarchy/quickshell-state.json"
  run_visibility_state "$state_writer" set-ai-bar-visible false
  jq -e '.ai_bar_visible == false and .update_notifications_enabled == true' \
    "$visibility_home/.cache/awtarchy/quickshell-state.json" >/dev/null \
    || fail "$writer_name did not persist ai_bar_visible=false"
  run_visibility_state "$state_writer" set-ai-bar-visible true
  jq -e '.ai_bar_visible == true' \
    "$visibility_home/.cache/awtarchy/quickshell-state.json" >/dev/null \
    || fail "$writer_name did not persist ai_bar_visible=true"
  run_visibility_state "$state_writer" set-capture ai false
  jq -e '.capture_allowed.ai == false' \
    "$visibility_home/.cache/awtarchy/quickshell-state.json" >/dev/null \
    || fail "$writer_name did not persist capture_allowed.ai=false"
  run_visibility_state "$state_writer" set-capture ai true
  jq -e '.capture_allowed.ai == true' \
    "$visibility_home/.cache/awtarchy/quickshell-state.json" >/dev/null \
    || fail "$writer_name did not persist capture_allowed.ai=true"
done
rm -rf -- "$visibility_home"

# Geometry and compositor runtime rules recognize the exact surface title.
require_source "$PREPARE" $'    ai)\n        title=\x27Awtarchy AI\x27'
require_source "$POSITION" $'    ai)\n        title=\x27Awtarchy AI\x27'
require_source "$RUNTIME_RULES" 'capture_allowed ai && ai_protected=false'
require_source "$RUNTIME_RULES" 'match = { title = \"^Awtarchy AI$\" }'
require_source "$RUNTIME_RULES" '^Awtarchy (Clipboard History|Notification Center|Quick Settings|Network|Bluetooth|Battery|AI)$'
require_source "$RUNTIME_RULES" '["Awtarchy AI"] = "corner"'
require_source "$RUNTIME_RULES" '["Awtarchy AI"] = "ai"'

# The status content uses the repository's existing local scroll component;
# importing QtQuick.Controls solely for ScrollBar is unnecessary here.
require_source "$AI_MENU" 'ListScrollBar {'
require_source "$AI_MENU" 'anchors.top: parent.top'
require_source "$AI_MENU" 'anchors.bottom: parent.bottom'
require_source "$AI_MENU" 'anchors.right: parent.right'
require_source "$AI_MENU" 'flickable: contentFlick'
if grep -Fq 'ScrollBar.vertical:' "$AI_MENU"; then
  fail 'AI flyout still uses the unimported QtQuick.Controls ScrollBar'
fi

# Lifecycle remains in the managed terminal. QML only launches the existing
# guarded CLI; it does not invoke sudo, systemctl, Strata or Basalt directly.
require_source "$AI_MENU" 'terminalLauncher'
require_source "$AI_MENU" 'awtarchyCommand, "ai", ...args'
require_source "$AI_MENU" 'root.openManagedAiAction(["service", "start"])'
require_source "$AI_MENU" 'root.openManagedAiAction(["service", "stop"])'
require_source "$AI_MENU" 'root.openManagedAiAction(["llama", "start"])'
require_source "$AI_MENU" 'root.openManagedAiAction(["llama", "stop"])'
require_source "$AI_MENU" 'root.openManagedAiAction(["strata"])'
require_source "$AI_MENU" 'root.openManagedAiAction(["basalt", "status"])'
require_source "$AI_MENU" 'root.openManagedAiAction(["menu"])'
if grep -Fq 'root.openManagedAiAction([])' "$AI_MENU"; then
  fail 'AI management still uses an invalid empty lifecycle argument vector'
fi
if grep -Eq 'systemctl|"[[:space:]]*sudo|strata[[:space:]]+launch|basalt[[:space:]]+[^[:space:]]' "$AI_MENU"; then
  fail 'AI flyout contains a direct lifecycle command'
fi

# Exercise the actual QML JavaScript overview against the reported rc.3 state.
node - "$AI_STATE" <<'JS'
const fs = require("fs");
const assert = require("assert");
const vm = require("vm");
const source = fs.readFileSync(process.argv[2], "utf8");
const functions = ["validProbe", "validResident", "confirmedResidentModelNames",
    "overviewRows", "thermalOverview"].map(name => {
    const start = source.indexOf("    function " + name + "(");
    assert(start >= 0, name);
    const end = source.indexOf("\n    }", start);
    assert(end >= 0, name);
    return source.slice(start, end + 6);
}).join("\n");
const statusData = {
    ollama: {service: "Running", resident: {state: "ok", models: []}},
    llama_cpp: {service: "Ambiguous", units: ["llama-server.service", "qwen4.service"],
                served: {state: "not-probed", models: []}},
    strata: {cli_installed: true, service: "Serving",
             status: {launches: [{name: "qwen4", state: "ready"}]}},
    basalt: {command: ""},
    thermal: {enabled: true, monitor_running: true, intervention_active: false,
              gpus: [{hottest_temp: 72000, fan_rpm: 1200}], warnings: []}
};
const context = vm.createContext({available: true, statusData});
vm.runInContext(functions, context);
const rows = context.overviewRows();
assert.equal(rows.length, 3);
assert.equal(rows[0].detail, "No models loaded");
assert.equal(rows[1].state, "2 services");
assert.equal(rows[2].state, "Serving");
assert.equal(rows[2].detail, "qwen4");
assert.equal(context.thermalOverview(), "72°C · 1200 RPM · Protection on");
// The manual maximum fan request surfaces in the compact overview only while
// protection is enabled.
statusData.thermal.manual_max = {requested: true, active: true, gpus: []};
assert.equal(context.thermalOverview(),
    "72°C · 1200 RPM · Protection on · manual max fan on");
statusData.thermal.manual_max = {requested: false, active: false, gpus: []};
assert.equal(context.thermalOverview(), "72°C · 1200 RPM · Protection on");
statusData.thermal.enabled = false;
statusData.thermal.manual_max = {requested: true, active: true, gpus: []};
// Readings still show while protection is off; the manual suffix never does.
assert.equal(context.thermalOverview(), "72°C · 1200 RPM · Protection off");
statusData.thermal.enabled = true;
statusData.thermal.manual_max = undefined;
statusData.strata.service = "Unknown";
statusData.strata.status.launches = [];
assert.equal(context.overviewRows()[2].state, "Status unavailable");
statusData.thermal.gpus = [];
assert.equal(context.thermalOverview(), "Protection on");
statusData.thermal.intervention_active = true;
assert.equal(context.thermalOverview(), "Fan intervention active");
statusData.thermal.stale = true;
assert.equal(context.thermalOverview(), "Monitor stale");
statusData.thermal.monitor_unit_state = "failed";
assert.equal(context.thermalOverview(), "Monitor failed");
statusData.thermal.monitor_unit_state = "inactive";
statusData.thermal.monitor_running = false;
assert.equal(context.thermalOverview(), "Monitor offline");
statusData.thermal.enabled = false;
assert.equal(context.thermalOverview(), "Protection off");
context.available = false;
assert.equal(context.overviewRows().length, 0);
JS

printf '%s\n' 'PASS: AI status owner, compact indicator and managed flyout integration.'

# Both deployed state backends must implement the identical shared command
# surface. Exercise actual writes (not only a static Hyprland assertion).
SHARED_STATE="$ROOT/config/awtarchy/scripts/quickshell_application_state.sh"
require_file "$SHARED_STATE"
cmp -s "$APP_STATE" "$SHARED_STATE" || fail 'shared preference backend drifted'
require_source "$AI_MENU" 'label: ""'
require_source "$AI_MENU" 'label: ""'
require_source "$AI_MENU" 'showAiVisibility: true'
require_source "$QML_DIR/QuickSettings.qml" 'onAiManagementRequested: root.openAiManagement()'
require_count "$BAR" 2 'visible: AiState.compactAvailable && BarState.aiBarVisible()'
require_source "$BAR_STATE" 'function setAiBarVisible(visible)'
require_source "$BAR_STATE" 'aiVisibilityAck.restart()'
require_source "$AI_MENU" '"--hold", "--no-profile"'
for helper in "$APP_STATE" "$SHARED_STATE"; do
    (
        temp="$(mktemp -d)"
        trap 'rm -rf -- "$temp"' EXIT
        export HOME="$temp" XDG_CACHE_HOME="$temp/cache" XDG_CONFIG_HOME="$temp/config"
        state="$XDG_CACHE_HOME/awtarchy/quickshell-state.json"
        bash "$helper" set-capture ai true
        bash "$helper" save-flyout ai DP-1 470 420 110 100 keep
        bash "$helper" copy-flyout ai 480 430 105 100 DP-2
        bash "$helper" set-ai-bar-visible false
        bash "$helper" save-quick-settings-preset 'Fixture' '["brightness","output-volume","bar","display-effects","submap","wallpaper","awtarchy","smtty","scheduler","numlock","title-bars"]' '[]'
        jq -e '.capture_allowed.ai == true and .ai_views["DP-1"].width == 470
            and .ai_views["DP-2"].width == 480 and .ai_bar_visible == false
            and .quick_settings_layout_presets.Fixture.order[0] == "brightness" and (.quick_settings_layout_presets.Fixture.order | length) == 11' "$state" >/dev/null
        bash "$helper" set-capture ai false
        bash "$helper" set-ai-bar-visible true
        jq -e '.capture_allowed.ai == false and .ai_bar_visible == true' "$state" >/dev/null
        before="$(sha256sum "$state")"
        if bash "$helper" set-ai-bar-visible invalid || bash "$helper" set-capture bogus true; then
            fail 'invalid preference input was accepted'
        fi
        [[ "$before" == "$(sha256sum "$state")" ]] || fail 'invalid write altered preferences'
    )
done
printf '%s\n' 'Shared AI preferences and alternative access verified.'
