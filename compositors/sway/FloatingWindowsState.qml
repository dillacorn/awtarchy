pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    property string savedState: "checking"
    property bool listenerReady: false
    property string message: ""
    property string errorMessage: ""

    readonly property string state: savedState === "enabled"
        ? (listenerReady ? "enabled" : (watcher.running ? "checking" : "unavailable"))
        : savedState
    readonly property bool enabled: state === "enabled"
    readonly property bool requestedEnabled: savedState === "enabled"
    readonly property bool available: savedState === "enabled" || savedState === "disabled"
    readonly property bool busy: statusRunner.running || actionRunner.running
    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME")
        || (Quickshell.env("HOME") + "/.config")
    readonly property string helper: configHome + "/sway/awtarchy/scripts/native-settings.py"

    function acceptState(value) {
        const next = String(value || "").trim();
        if (next !== "enabled" && next !== "disabled")
            return false;
        savedState = next;
        if (next === "enabled" && !watcher.running) {
            listenerReady = false;
            watcher.running = true;
        } else if (next === "disabled") {
            listenerReady = false;
            watcher.running = false;
        }
        return true;
    }

    function unavailable() {
        savedState = "unavailable";
        listenerReady = false;
        watcher.running = false;
    }

    function clearFeedback() {
        message = "";
        errorMessage = "";
    }

    function refresh() {
        if (!busy)
            statusRunner.exec(["python3", helper, "floating", "status"]);
    }

    function setEnabled(value) {
        if (busy || !available)
            return;
        clearFeedback();
        actionRunner.exec(["python3", helper, "floating", "set", value ? "on" : "off"]);
    }

    function toggle() {
        if (!available) {
            refresh();
            return;
        }
        setEnabled(!requestedEnabled);
    }

    Component.onCompleted: Qt.callLater(root.refresh)

    Process {
        id: statusRunner
        stdout: StdioCollector {
            onStreamFinished: {
                if (!root.acceptState(text))
                    root.unavailable();
            }
        }
        stderr: StdioCollector {
            onStreamFinished: {
                if (text.trim())
                    root.errorMessage = text.trim().split("\n")[0];
            }
        }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0)
                root.unavailable();
        }
    }

    Process {
        id: actionRunner
        stdout: StdioCollector {
            onStreamFinished: root.acceptState(text)
        }
        stderr: StdioCollector {
            onStreamFinished: {
                if (text.trim())
                    root.errorMessage = text.trim().split("\n")[0];
            }
        }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0 && !root.errorMessage)
                root.errorMessage = "Could not save Sway floating preference.";
            if (exitCode === 0 && !root.requestedEnabled)
                root.message = "Normal tiling restored for new windows.";
        }
    }

    Process {
        id: watcher
        command: ["python3", root.helper, "floating", "watch"]
        stdout: SplitParser {
            onRead: line => {
                if (line === "READY" && root.requestedEnabled) {
                    root.listenerReady = true;
                    root.message = "Floating Windows enabled.";
                } else if (line.startsWith("ERROR ")) {
                    root.errorMessage = line.slice(6);
                }
            }
        }
        stderr: SplitParser {
            onRead: line => {
                if (line.trim() && root.requestedEnabled)
                    root.errorMessage = line.trim();
            }
        }
        onExited: {
            root.listenerReady = false;
            if (root.requestedEnabled)
                root.errorMessage = "Sway floating listener stopped. Reopen Quick Settings to retry.";
        }
    }
}
