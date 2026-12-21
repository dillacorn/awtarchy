// Execute the actual QML JavaScript save and writer-completion functions in
// an isolated context. The fake Process controls completion/failure timing;
// this tests state transitions, not Qt compositor rendering.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const root = path.resolve(__dirname, "..");
const roles = [
    ["Launcher", "launcher"], ["ClipboardMenu", "clipboard"],
    ["Notifications", "notifications"], ["QuickSettings", "quick-settings"],
    ["NetworkMenu", "network"], ["BluetoothMenu", "bluetooth"],
    ["BatteryMenu", "battery"], ["AiMenu", "ai"],
];

function fixture(name, role) {
    const src = fs.readFileSync(path.join(root, "config/quickshell/awtarchy", name + ".qml"), "utf8");
    const processId = role === "launcher" ? "sizeStateWriter" : "stateWriter";
    const calls = [];
    let remaps = 0;
    const context = {
        activeMonitorName: "DP-1", settingsDirty: true, displaySettingsGeneration: 1,
        pendingDisplaySave: null, pendingDisplayCopy: null, pendingCaptureSave: null,
        pendingUpdateNotificationSave: null, pendingLayoutSave: null,
        pendingPresetApply: null, pendingPresetSave: false, layoutEditorOpen: false, layoutBusy: false,
        stateCommandQueue: [], activeStateCommand: "",
        captureAllowedOverride: 1, privacyRemapPending: false,
        updateNotificationsEnabled: true, updateNotificationsOverride: 1,
        savedLayout: { order: ["bar", "brightness"], hidden: [] },
        alignContentToBar() {},
        copyTargetNames() { return ["DP-2", "DP-3"]; }, targetSelected() { return true; },
        clearCopyTargets() {}, copySettingsOpen: true,
        layoutOrderDraft: ["brightness", "output-volume", "bar", "display-effects",
                           "submap", "wallpaper", "awtarchy", "smtty", "scheduler",
                           "numlock", "title-bars"],
        layoutHiddenDraft: ["scheduler"],
        savedView: { width: 400, height: 500, textScale: 100, iconScale: 100, captureAllowed: false },
        liveWidth: 420, liveHeight: 582, livePanelWidth: 420, livePanelHeight: 582,
        configuredPanelWidth: 420, configuredPanelHeight: 582,
        panelWidthOverride: 400, panelHeightOverride: 500,
        effectiveTextScale: 110, effectiveIconScale: 120,
        centerOnScreen: true, requestedPlacement: "center", savedPlacement: "top",
        effectivePopupLimit: 5, effectivePopupPosition: "bottom-right",
        resetSizeDraftPending: role === "quick-settings", resetResizePending: false,
        settingsMessage: "", stateScript: "/fixture/backend.sh",
        runtimeRulesScript: "/fixture/rules.sh", configHome: "/fixture/config",
        captureAllowed: true,
        monitorNames() { return ["DP-1", "DP-2", "DP-3"]; },
        BarState: { refresh() {}, quickSettingsPresets() {
            return [{ name: "Gaming", order: ["bar", "brightness"], hidden: ["brightness"] }];
        } },
        privacyRuleUpdater: { exec() { remaps++; } },
        Qt: { callLater(callback) { callback(); } },
    };
    const proc = { running: false, exec(args) { this.running = true; calls.push(Array.from(args)); } };
    context[processId] = proc;
    context.root = context;
    vm.createContext(context);
    const functions = ["acceptDraftAsSaved", "finishDisplaySave", "saveDisplaySettings", "queueStateCommand", "runNextStateCommand",
                      "finishDisplayCopy", role === "launcher" ? "applyCopySettings" : "copyDisplaySettings",
                      "toggleCaptureAllowed", "finishCaptureSave"];
    if (role === "notifications") functions.push("toggleUpdateNotifications", "finishUpdateNotificationSave");
    if (role === "quick-settings") functions.push("persistQuickSettingsLayout", "resetQuickSettingsLayout", "finishLayoutSave", "saveLayoutPreset", "applyLayoutPreset");
    for (const fn of functions) {
        const pattern = new RegExp("    function " + fn + "\\([^\\n]*\\) \\{[\\s\\S]*?\\n    \\}");
        const match = src.match(pattern);
        assert.ok(match, name + " lacks " + fn);
        vm.runInContext(match[0].trim(), context);
    }
    const start = src.indexOf("        id: " + processId + "\n");
    assert.ok(start >= 0, name);
    const handler = src.slice(start).match(/onExited: \(exitCode, exitStatus\) => \{([\s\S]*?)\n        \}/);
    assert.ok(handler, name + " lacks process acknowledgment");
    vm.runInContext("function complete(exitCode, exitStatus) {" + handler[1] + "\n}", context);
    function finish(code, status) {
        proc.running = false;
        context.complete(code, status);
    }
    return { context, calls, finish, remaps: () => remaps };
}

for (const [name, role] of roles) {
    // Normal exit with failure: keep original saved view, allow retry,
    // and never issue a success message or refresh privacy rules.
    let f = fixture(name, role), c = f.context;
    c.saveDisplaySettings();
    assert.equal(f.calls.length, 1, name);
    assert.equal(f.calls[0][0], "bash", name);
    assert.ok(f.calls[0].includes("keep"), name);
    assert.ok(c.settingsMessage.startsWith("Saving "), name);
    assert.equal(c.savedView.width, 400, name);
    c.saveDisplaySettings();
    assert.equal(f.calls.length, 1, name + " duplicate save");
    f.finish(9, 0);
    assert.equal(c.savedView.width, 400, name);
    assert.equal(c.pendingDisplaySave, null, name);
    assert.match(c.settingsMessage, /failed/, name);
    assert.equal(f.remaps(), 0, name);
    if (role === "quick-settings") assert.equal(c.resetSizeDraftPending, true);

    // A later successful write acknowledges the snapshot rather than
    // subsequent UI edits or an unrelated changed capture permission.
    c.saveDisplaySettings();
    c.liveWidth = c.livePanelWidth = 600;
    c.effectiveTextScale = 150;
    c.savedView.captureAllowed = true;
    f.finish(0, 0);
    assert.equal(c.savedView.width, 420, name);
    assert.equal(c.savedView.textScale, 110, name);
    assert.equal(c.savedView.captureAllowed, true, name);
    assert.ok(c.settingsMessage.startsWith("Saved "), name);
    if (role === "launcher") assert.equal(c.savedPlacement, "center");
    if (role === "notifications") {
        assert.equal(c.savedView.popupLimit, 5);
        assert.equal(c.savedView.popupPosition, "bottom-right");
        assert.deepEqual(f.calls[0].slice(-3), ["keep", "5", "bottom-right"]);
    }

    // Abnormal termination, even when an exit code is zero, is failure.
    f = fixture(name, role); c = f.context;
    c.saveDisplaySettings();
    f.finish(0, 1);
    assert.equal(c.savedView.width, 400, name);
    assert.match(c.settingsMessage, /failed/, name);

    // A completion from an older monitor/view must not overwrite the new
    // monitor's draft or saved settings.
    f = fixture(name, role); c = f.context;
    c.saveDisplaySettings();
    c.activeMonitorName = "DP-2";
    c.displaySettingsGeneration++;
    c.savedView = { width: 700, height: 800, textScale: 90, captureAllowed: false };
    c.settingsMessage = "";
    f.finish(0, 0);
    assert.equal(c.savedView.width, 700, name);
    assert.equal(c.settingsMessage, "", name);
    assert.equal(c.pendingDisplaySave, null, name);
    // Cross-monitor copies must acknowledge one successful write, not
    // optimistic success or a partial second operation.
    f = fixture(name, role); c = f.context;
    const copy = () => role === "launcher" ? c.applyCopySettings() : c.copyDisplaySettings(["DP-2", "DP-3"]);
    copy();
    assert.equal(f.calls.length, 1, name);
    assert.match(c.settingsMessage, /^Copying /, name);
    copy();
    assert.equal(f.calls.length, 1, name + " duplicate copy");
    f.finish(1, 0);
    assert.match(c.settingsMessage, /Copy failed/, name);
    assert.equal(c.pendingDisplayCopy, null, name);
    copy();
    f.finish(0, 0);
    assert.match(c.settingsMessage, /^Copied .* to 2 displays$/, name);
    assert.equal(f.calls.length, 2, name);
    assert.equal(c.savedView.width, 400, name + " source view must remain unchanged");
    if (role === "notifications")
        assert.equal(f.calls[0][2], "copy-flyout-with-popup-position");
    if (role === "quick-settings")
        assert.equal(f.calls[0][2], "copy-flyout-with-layout");
    copy();
    c.activeMonitorName = "DP-4";
    c.displaySettingsGeneration++;
    c.settingsMessage = "";
    f.finish(0, 0);
    assert.equal(c.settingsMessage, "", name + " old copy completion");
    // Immediate controls persist without a separate Save click, but a failed
    // write must not change the acknowledged preference or remap the window.
    f = fixture(name, role); c = f.context;
    c.savedView.captureAllowed = true;
    c.toggleCaptureAllowed();
    assert.equal(c.captureAllowedOverride, 1, name);
    assert.equal(c.savedView.captureAllowed, true, name);
    assert.equal(c.privacyRemapPending, false, name);
    c.toggleCaptureAllowed();
    assert.equal(f.calls.length, 1, name);
    f.finish(1, 0);
    assert.equal(c.captureAllowedOverride, 1, name);
    assert.equal(c.savedView.captureAllowed, true, name);
    assert.equal(f.remaps(), 0, name);
    assert.match(c.settingsMessage, /failed/, name);
    c.toggleCaptureAllowed();
    f.finish(0, 0);
    assert.equal(c.captureAllowedOverride, 0, name);
    assert.equal(c.savedView.captureAllowed, false, name);
    assert.equal(c.privacyRemapPending, true, name);
    assert.equal(f.remaps(), 1, name);
    if (role === "notifications") {
        f = fixture(name, role); c = f.context;
        c.toggleUpdateNotifications();
        assert.equal(c.updateNotificationsOverride, 1);
        f.finish(1, 0);
        assert.equal(c.updateNotificationsOverride, 1);
        c.toggleUpdateNotifications();
        f.finish(0, 0);
        assert.equal(c.updateNotificationsOverride, 0);
    }
    if (role === "quick-settings") {
        f = fixture(name, role); c = f.context;
        c.persistQuickSettingsLayout();
        assert.deepEqual(Array.from(c.savedLayout.hidden), []);
        f.finish(1, 0);
        assert.deepEqual(Array.from(c.layoutHiddenDraft), []);
        assert.deepEqual(Array.from(c.layoutOrderDraft), ["bar", "brightness"]);
        c.layoutHiddenDraft = ["brightness"];
        c.persistQuickSettingsLayout();
        f.finish(0, 0);
        assert.deepEqual(Array.from(c.savedLayout.hidden), ["brightness"]);
        c.layoutHiddenDraft = [];
        c.resetQuickSettingsLayout();
        f.finish(1, 0);
        assert.deepEqual(Array.from(c.savedLayout.hidden), ["brightness"]);
        assert.deepEqual(Array.from(c.layoutHiddenDraft), ["brightness"]);
        c.resetQuickSettingsLayout();
        c.activeMonitorName = "DP-4";
        c.displaySettingsGeneration++;
        c.savedLayout = { order: ["bar"], hidden: ["brightness"] };
        f.finish(0, 0);
        assert.deepEqual(Array.from(c.savedLayout.order), ["bar"]);

        // A preset is a layout-only snapshot, acknowledged by the existing
        // serialized state writer. Failed and foreign-display applications
        // never change the active display draft.
        f = fixture(name, role); c = f.context;
        c.saveLayoutPreset("Gaming layout");
        assert.equal(c.pendingPresetSave, true);
        assert.ok(f.calls[0].includes("save-quick-settings-preset"));
        f.finish(0, 0);
        assert.equal(c.pendingPresetSave, false);
        c.applyLayoutPreset("Gaming", ["DP-2"]);
        assert.equal(c.pendingLayoutSave, null);
        f.finish(0, 0);
        assert.deepEqual(Array.from(c.layoutHiddenDraft), ["scheduler"]);
        c.applyLayoutPreset("Gaming", ["DP-1", "DP-2", "DP-3"]);
        assert.ok(c.pendingLayoutSave);
        f.finish(1, 0);
        assert.deepEqual(Array.from(c.savedLayout.hidden), []);
        c.applyLayoutPreset("Gaming", ["DP-1"]);
        f.finish(0, 0);
        assert.deepEqual(Array.from(c.layoutHiddenDraft), ["brightness"]);
        assert.equal(c.savedView.width, 400);
        assert.equal(c.pendingPresetApply, null);
    }
    console.log("PASS: " + name + " save/copy/immediate failure, snapshot, retry and monitor isolation");
}
