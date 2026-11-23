pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import Quickshell as Qs
import Quickshell.Io

// Umbriel-only port of the existing opt-in "Disable Num Lock at session
// start" preference. Do not use Hyprland IPC or change XKB system settings.
Qs.Singleton {
    id: root

    property bool stateLoaded: false
    readonly property bool enabled: numlockSettings.disableNumlockAtSessionStart

    function enforce() {
        if (!enabled || offProcess.running)
            return false;
        offProcess.exec(["umbriel", "config", "set",
                         "input.keyboard.numlock_toggle", "false"]);
        return true;
    }

    FileView {
        id: settingsFile
        path: Qs.Quickshell.statePath("quick-settings-tweaks.json")
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
        onLoaded: {
            root.stateLoaded = true;
            if (root.enabled)
                Qt.callLater(root.enforce);
        }

        JsonAdapter {
            id: numlockSettings
            property bool disableNumlockAtSessionStart: false

            onDisableNumlockAtSessionStartChanged: {
                if (root.stateLoaded && disableNumlockAtSessionStart)
                    Qt.callLater(root.enforce);
            }
        }
    }

    Timer {
        interval: 1000
        repeat: true
        running: !root.stateLoaded
        onTriggered: settingsFile.reload()
    }

    Process {
        id: offProcess
        stderr: StdioCollector {
            onStreamFinished: {
                if (text.trim().length)
                    console.warn("Umbriel NumLock override failed:", text.trim());
            }
        }
    }
}
