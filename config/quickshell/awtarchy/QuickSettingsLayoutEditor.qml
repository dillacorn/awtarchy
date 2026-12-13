pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts

Item {
    id: root
    property string monitorName: ""
    property string selectedSection: ""
    property bool canMoveUp: false
    property bool canMoveDown: false
    property bool busy: false
    property var presets: []
    property var monitors: []
    property string message: ""
    property bool confirmReset: false
    property string presetMode: ""
    property int presetIndex: 0

    signal backRequested()
    signal moveRequested(string sectionId, int delta)
    signal resetRequested()
    signal savePresetRequested(string name)
    signal applyPresetRequested(string name, var targets)

    implicitHeight: controls.implicitHeight + 12
    onVisibleChanged: {
        confirmReset = false;
        presetMode = "";
        presetIndex = 0;
        presetName.text = "";
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.active
        border.width: 1
        border.color: Theme.focus
    }

    ColumnLayout {
        id: controls
        anchors.fill: parent
        anchors.margins: 6
        spacing: 5

        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            Text {
                Layout.fillWidth: true
                text: root.selectedSection ? root.selectedSection.replace(/-/g, " ") : "Select or drag a section"
                color: Theme.foreground
                font.family: Theme.fontFamily
                font.pixelSize: 11
                elide: Text.ElideRight
            }
            SettingsButton {
                label: "↑"
                available: root.canMoveUp && !root.busy
                textSize: 11
                onClicked: root.moveRequested(root.selectedSection, -1)
            }
            SettingsButton {
                label: "↓"
                available: root.canMoveDown && !root.busy
                textSize: 11
                onClicked: root.moveRequested(root.selectedSection, 1)
            }
            SettingsButton {
                label: "Stock Layout"
                visible: !root.confirmReset
                available: !root.busy
                textSize: 9
                onClicked: { root.confirmReset = true; root.presetMode = ""; }
            }
            SettingsButton {
                label: "Save preset"
                available: !root.busy
                active: root.presetMode === "save"
                textSize: 9
                onClicked: {
                    root.confirmReset = false;
                    root.presetMode = root.presetMode === "save" ? "" : "save";
                    if (root.presetMode === "save")
                        Qt.callLater(() => presetName.forceActiveFocus());
                }
            }
            SettingsButton {
                label: "Load preset"
                available: !root.busy && root.presets.length > 0
                active: root.presetMode === "load"
                textSize: 9
                onClicked: {
                    root.confirmReset = false;
                    root.presetMode = root.presetMode === "load" ? "" : "load";
                    root.presetIndex = 0;
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: root.confirmReset
            Text {
                Layout.fillWidth: true
                text: "Restore stock order and visibility on " + root.monitorName + "?"
                color: Theme.foreground
                font.family: Theme.fontFamily
                font.pixelSize: 10
                wrapMode: Text.Wrap
            }
            SettingsButton {
                label: "Yes"
                available: !root.busy
                onClicked: { root.confirmReset = false; root.resetRequested(); }
            }
            SettingsButton {
                label: "No"
                onClicked: root.confirmReset = false
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: root.presetMode === "save"
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 26
                color: Theme.popupBackground
                border.width: 1
                border.color: Theme.muted
                TextInput {
                    id: presetName
                    anchors.fill: parent
                    anchors.margins: 5
                    color: Theme.foreground
                    font.family: Theme.fontFamily
                    font.pixelSize: 10
                    maximumLength: 48
                    clip: true
                    selectByMouse: true
                    readonly property bool validName: /^[A-Za-z0-9][A-Za-z0-9 _.-]{0,47}$/.test(text.trim())
                        && !root.presets.some(preset => preset.name === text.trim())
                    Keys.onReturnPressed: event => {
                        if (validName && !root.busy)
                            root.savePresetRequested(text.trim());
                        event.accepted = true;
                    }
                    Text {
                        anchors.fill: parent
                        visible: !parent.text.length && !parent.activeFocus
                        text: "Preset name"
                        color: Theme.muted
                        font.family: Theme.fontFamily
                        font.pixelSize: 10
                    }
                }
            }
            SettingsButton {
                label: "Save"
                available: presetName.validName && !root.busy
                onClicked: root.savePresetRequested(presetName.text.trim())
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            visible: root.presetMode === "load" && root.presets.length > 0
            readonly property var chosen: root.presets[Math.min(root.presetIndex, Math.max(0, root.presets.length - 1))]
            id: loadControls
            RowLayout {
                Layout.fillWidth: true
                SettingsButton {
                    label: "‹"
                    available: root.presetIndex > 0 && !root.busy
                    onClicked: root.presetIndex--
                }
                Text {
                    Layout.fillWidth: true
                    text: loadControls.chosen ? loadControls.chosen.name + " (" + (root.presetIndex + 1) + "/" + root.presets.length + ")" : ""
                    color: Theme.foreground
                    font.family: Theme.fontFamily
                    font.pixelSize: 11
                    elide: Text.ElideRight
                }
                SettingsButton {
                    label: "›"
                    available: root.presetIndex + 1 < root.presets.length && !root.busy
                    onClicked: root.presetIndex++
                }
            }
            Flow {
                Layout.fillWidth: true
                Layout.preferredHeight: childrenRect.height
                spacing: 5
                Text {
                    text: "Apply to:"
                    color: Theme.foreground
                    font.family: Theme.fontFamily
                    font.pixelSize: 10
                }
                Repeater {
                    model: root.monitors
                    SettingsButton {
                        required property var modelData
                        label: String(modelData) + (String(modelData) === root.monitorName ? " (current)" : "")
                        available: !root.busy && Boolean(loadControls.chosen)
                        textSize: 9
                        onClicked: root.applyPresetRequested(loadControls.chosen.name, [String(modelData)])
                    }
                }
                SettingsButton {
                    label: "All displays"
                    available: !root.busy && root.monitors.length > 0 && Boolean(loadControls.chosen)
                    textSize: 9
                    onClicked: root.applyPresetRequested(loadControls.chosen.name, root.monitors.slice())
                }
            }
        }
        Text {
            Layout.fillWidth: true
            text: root.message.length ? root.message : "Drag sections to reorder. Use the eye to show or hide."
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: 9
            elide: Text.ElideRight
        }
    }
}
