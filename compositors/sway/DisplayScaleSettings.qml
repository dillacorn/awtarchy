import QtQuick
import QtQuick.Layouts

// The native display editor owns Sway's user display file. Do not
// call the Hyprland scale writer from a Sway settings panel.
Item {
    id: root
    property string monitorName: ""
    property bool active: false
    implicitHeight: active ? content.implicitHeight + 12 : 0
    function resetTransientState() {}

    ColumnLayout {
        id: content
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 6
        spacing: 3
        Text {
            Layout.fillWidth: true
            text: "Display scale"
            color: Theme.foreground
            font.family: Theme.fontFamily
            font.pixelSize: 10
            font.bold: true
        }
        Text {
            Layout.fillWidth: true
            text: "Use the native Sway display editor (SUPER+CTRL+M, nwg-displays) to change scaling."
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: 9
            wrapMode: Text.Wrap
        }
    }
}
