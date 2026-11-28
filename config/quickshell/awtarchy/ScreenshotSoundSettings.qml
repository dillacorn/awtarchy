import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io

// Shared session and screenshot sound preferences for all three compositors.
// Screenshot playback confirms a captured image, never a Satty save event.
ColumnLayout {
    id: root

    property int textSize: 10
    property bool expanded: false
    property bool loaded: false
    property string message: ""
    property bool sessionLoaded: false
    property var sessionValues: ({ lock: true, unlock: true,
                                  custom: { login: false, lock: false, unlock: false } })
    property string sessionMessage: ""
    property string sessionError: ""
    property string sessionOperation: ""
    property string editEvent: ""
    signal browseRequested(string event)
    readonly property bool sessionAvailable: sessionLoaded && !sessionReader.running && !sessionWriter.running
    property var values: ({ enabled: true, login: true, direct: true, satty: true, print: true })
    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME")
        || (Quickshell.env("HOME") + "/.config")
    // One preference owner and executable for all three compositor sessions.
    readonly property string helper: configHome
        + "/awtarchy/scripts/screenshot_sound.sh"

    Layout.fillWidth: true
    spacing: 3

    function refresh() {
        refreshSession();
        if (reader.running || writer.running)
            return;
        reader.exec(["bash", helper, "get"]);
    }

    function screenshotSoundEnabled(key) {
        return Boolean(values.enabled && values[key]);
    }

    function change(key) {
        if (!loaded || reader.running || writer.running)
            return;
        // The master is a mute, not a destructive reset of capture choices.
        if (key !== "enabled" && key !== "login" && !values.enabled)
            return;
        const next = !Boolean(values[key]);
        message = "";
        writer.exec(["bash", helper, "set", key, next ? "true" : "false"]);
    }

    function refreshSession() {
        if (!sessionReader.running && !sessionWriter.running)
            sessionReader.exec(["bash", helper, "session-get"]);
    }

    function sessionAction(action, event, value) {
        if (!sessionAvailable)
            return;
        sessionMessage = "";
        sessionError = "";
        sessionOperation = action;
        const args = ["bash", helper, action, event];
        if (value !== undefined)
            args.push(value);
        sessionWriter.exec(args);
    }

    function editSound(event) {
        if (!sessionAvailable)
            return;
        editEvent = event;
        customPathInput.text = "";
    }

    Component.onCompleted: refresh()

    Process {
        id: sessionReader
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const parsed = JSON.parse(text.trim());
                    for (const key of ["lock", "unlock"]) {
                        if (typeof parsed[key] !== "boolean")
                            throw new Error("Invalid session sound preference");
                    }
                    for (const key of ["login", "lock", "unlock"]) {
                        if (typeof parsed.custom[key] !== "boolean")
                            throw new Error("Invalid custom sound status");
                    }
                    root.sessionValues = parsed;
                    root.sessionLoaded = true;
                } catch (error) {
                    root.sessionLoaded = false;
                    root.sessionMessage = "Session sound preferences unavailable";
                }
            }
        }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0) {
                root.sessionLoaded = false;
                root.sessionMessage = "Session sound preferences unavailable";
            }
        }
    }

    Process {
        id: sessionWriter
        stderr: StdioCollector {
            onStreamFinished: root.sessionError = text.trim()
        }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0)
                root.sessionMessage = root.sessionError || "Unable to change or play sound";
            else if (root.sessionOperation === "session-import"
                     || root.sessionOperation === "session-choose")
                root.editEvent = "";
            Qt.callLater(() => root.refreshSession());
        }
    }

    Process {
        id: reader
        stdout: StdioCollector {
            onStreamFinished: {
                try {
                    const parsed = JSON.parse(text.trim());
                    for (const key of ["enabled", "login", "direct", "satty", "print"]) {
                        if (typeof parsed[key] !== "boolean")
                            throw new Error("invalid screenshot sound state");
                    }
                    root.values = parsed;
                    root.loaded = true;
                    root.message = "";
                } catch (error) {
                    root.loaded = false;
                    root.message = "Screenshot sound preferences unavailable";
                }
            }
        }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0) {
                root.loaded = false;
                root.message = "Screenshot sound preferences unavailable";
            }
        }
    }

    Process {
        id: writer
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0)
                root.message = "Unable to save screenshot sound preferences";
            // Re-read actual persisted state instead of assuming the write succeeded.
            Qt.callLater(() => root.refresh());
        }
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 6

        Text {
            text: "Sound"
            color: Theme.foreground
            font.family: Theme.fontFamily
            font.pixelSize: root.textSize
            font.bold: true
        }
        Item { Layout.fillWidth: true }

        Text {
            text: "Login"
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: root.textSize
        }
        SettingsButton {
            label: !root.loaded ? "N/A" : (root.values.login ? "On" : "Off")
            active: root.loaded && root.values.login
            available: root.loaded && !reader.running && !writer.running
            textSize: root.textSize
            onClicked: root.change("login")
        }

        Text {
            text: "Screenshots"
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: root.textSize
        }
        SettingsButton {
            label: !root.loaded ? "N/A" : (root.values.enabled ? "On" : "Off")
            active: root.loaded && root.values.enabled
            available: root.loaded && !reader.running && !writer.running
            textSize: root.textSize
            onClicked: root.change("enabled")
        }

        SettingsButton {
            label: root.expanded ? "Less" : "Options"
            active: root.expanded
            textSize: root.textSize
            onClicked: root.expanded = !root.expanded
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        visible: root.expanded
        spacing: 5

        Repeater {
            model: [
                { key: "login", label: "Startup / login" },
                { key: "lock", label: "Lock" },
                { key: "unlock", label: "Unlock" }
            ]
            ColumnLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 3

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 6
                    Text {
                        Layout.fillWidth: true
                        text: modelData.label + " sound"
                        color: Theme.foreground
                        font.family: Theme.fontFamily
                        font.pixelSize: root.textSize
                    }
                    Text {
                        text: !root.sessionLoaded ? "N/A"
                            : root.sessionValues.custom[modelData.key] ? "Custom" : "Default"
                        color: Theme.muted
                        font.family: Theme.fontFamily
                        font.pixelSize: root.textSize
                    }
                    SettingsButton {
                        visible: modelData.key !== "login"
                        label: !root.sessionLoaded ? "N/A"
                            : root.sessionValues[modelData.key] ? "On" : "Off"
                        active: root.sessionLoaded && Boolean(root.sessionValues[modelData.key])
                        available: root.sessionAvailable
                        textSize: root.textSize
                        onClicked: root.sessionAction("session-set", modelData.key,
                            root.sessionValues[modelData.key] ? "false" : "true")
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Item { Layout.fillWidth: true }
                    SettingsButton {
                        label: "Choose"
                        available: root.sessionAvailable
                        textSize: root.textSize
                        onClicked: root.editSound(modelData.key)
                    }
                    SettingsButton {
                        label: "Preview"
                        available: root.sessionAvailable
                        textSize: root.textSize
                        onClicked: root.sessionAction("session-preview", modelData.key)
                    }
                    SettingsButton {
                        label: "Restore"
                        available: root.sessionAvailable && root.sessionValues.custom[modelData.key]
                        textSize: root.textSize
                        onClicked: root.sessionAction("session-reset", modelData.key)
                    }
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            visible: root.editEvent.length > 0
            spacing: 4

            Text {
                Layout.fillWidth: true
                text: "Choose " + root.editEvent + " audio (PCM WAV, MP3, FLAC, OGG or Opus; "
                    + (root.editEvent === "login" ? "30" : "5") + " sec max)"
                color: Theme.muted
                font.family: Theme.fontFamily
                font.pixelSize: root.textSize
                wrapMode: Text.Wrap
            }
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 28
                color: Theme.background
                border.width: 1
                border.color: customPathInput.activeFocus ? Theme.focus : Theme.muted
                TextInput {
                    id: customPathInput
                    anchors.fill: parent
                    anchors.margins: 5
                    enabled: root.sessionAvailable
                    color: Theme.foreground
                    font.family: Theme.fontFamily
                    font.pixelSize: root.textSize
                    verticalAlignment: TextInput.AlignVCenter
                    selectByMouse: true
                    clip: true
                    onAccepted: {
                        if (text.trim().length > 0)
                            root.sessionAction("session-import", root.editEvent, text);
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                SettingsButton {
                    label: "Browse"
                    available: root.sessionAvailable
                    textSize: root.textSize
                    onClicked: root.browseRequested(root.editEvent)
                }
                SettingsButton {
                    label: "Apply path"
                    available: root.sessionAvailable && customPathInput.text.trim().length > 0
                    textSize: root.textSize
                    onClicked: root.sessionAction("session-import", root.editEvent, customPathInput.text)
                }
                SettingsButton {
                    label: "Cancel"
                    available: root.sessionAvailable
                    textSize: root.textSize
                    onClicked: root.editEvent = ""
                }
            }
        }
        Text {
            Layout.fillWidth: true
            visible: root.sessionMessage.length > 0 || sessionWriter.running
            text: sessionWriter.running ? "Audio operation in progress..." : root.sessionMessage
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: root.textSize
            wrapMode: Text.Wrap
        }

        Repeater {
            model: [
                { key: "direct", label: "Focused display (Super+Shift+D)" },
                { key: "satty", label: "Satty captures (area, window, display)" },
                { key: "print", label: "Print Screen (Sway)" }
            ]
            RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 6

                Text {
                    Layout.fillWidth: true
                    text: modelData.label
                    color: Theme.foreground
                    font.family: Theme.fontFamily
                    font.pixelSize: root.textSize
                    wrapMode: Text.Wrap
                }

                SettingsButton {
                    label: !root.loaded ? "Unavailable"
                        : (root.screenshotSoundEnabled(modelData.key) ? "On" : "Off")
                    active: root.loaded && root.screenshotSoundEnabled(modelData.key)
                    available: root.loaded && root.values.enabled && !reader.running && !writer.running
                    textSize: root.textSize
                    onClicked: root.change(modelData.key)
                }
            }
        }

    }

    Text {
        Layout.fillWidth: true
        visible: root.message.length > 0
        text: root.message
        color: Theme.muted
        font.family: Theme.fontFamily
        font.pixelSize: root.textSize
        wrapMode: Text.Wrap
    }
}
