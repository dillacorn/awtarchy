import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root

    property bool active: false
    property int textScale: 100
    property int iconScale: 100

    readonly property string cursorLockState: GameCursorLockState.state
    readonly property bool operationBusy: GameCursorLockState.busy

    Layout.fillWidth: true
    Layout.preferredHeight: content.implicitHeight + 16
    color: Theme.popupButton
    border.width: 1
    border.color: Theme.active

    function scaledText(baseSize) {
        return Math.max(8, Math.round(baseSize * textScale / 100));
    }

    function statusLabel() {
        if (cursorLockState === "enabled")
            return "On";
        if (cursorLockState === "disabled")
            return "Off";
        if (cursorLockState === "unavailable")
            return "Unavailable";
        return "Checking…";
    }

    function requestToggle() {
        GameCursorLockState.toggle();
    }

    onActiveChanged: {
        if (!active)
            return;
        GameCursorLockState.clearFeedback();
        Qt.callLater(() => GameCursorLockState.refresh());
    }

    ColumnLayout {
        id: content
        anchors.fill: parent
        anchors.margins: 8
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            spacing: 8

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1

                Text {
                    Layout.fillWidth: true
                    text: "Game Cursor Lock"
                    color: Theme.foreground
                    font.family: Theme.fontFamily
                    font.pixelSize: root.scaledText(12)
                    font.bold: true
                }

                Text {
                    Layout.fillWidth: true
                    text: "Umbriel pointer confinement"
                    color: Theme.muted
                    font.family: Theme.fontFamily
                    font.pixelSize: root.scaledText(8)
                }
            }

            Text {
                text: root.statusLabel()
                color: root.cursorLockState === "enabled" ? Theme.foreground : Theme.muted
                font.family: Theme.fontFamily
                font.pixelSize: root.scaledText(8)
                font.bold: root.cursorLockState === "enabled"
            }

            SettingsButton {
                label: root.cursorLockState === "enabled" ? "Disable" : "Enable"
                active: root.cursorLockState === "enabled"
                textSize: root.scaledText(9)
                enabled: GameCursorLockState.available && !root.operationBusy
                onClicked: root.requestToggle()
            }
        }

        Text {
            Layout.fillWidth: true
            text: GameCursorLockState.errorMessage.length > 0
                ? GameCursorLockState.errorMessage
                : (GameCursorLockState.message.length > 0
                    ? GameCursorLockState.message
                    : (root.cursorLockState === "enabled"
                        ? "Keeps the cursor inside recognized, focused games, including menus. SUPER+F12 toggles the saved preference; workspace/focus shortcuts still work."
                        : "Awtarchy confinement is off. Games retain their own native pointer locks. SUPER+F12 re-enables confinement."))
            color: GameCursorLockState.errorMessage.length > 0
                ? Theme.urgent
                : Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: root.scaledText(8)
            wrapMode: Text.Wrap
        }
    }
}
