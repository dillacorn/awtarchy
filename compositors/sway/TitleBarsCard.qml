import QtQuick
import QtQuick.Layouts

Rectangle {
    id: root
    property bool active: false
    property int textScale: 100
    property int iconScale: 100
    Layout.fillWidth: true
    Layout.preferredHeight: content.implicitHeight + 16
    color: Theme.popupButton
    border.width: 1
    border.color: Theme.active

    ColumnLayout {
        id: content
        anchors.fill: parent
        anchors.margins: 8
        spacing: 4
        Text {
            Layout.fillWidth: true
            text: "Native Sway window borders"
            color: Theme.foreground
            font.family: Theme.fontFamily
            font.pixelSize: Math.max(9, Math.round(12 * root.textScale / 100))
            font.bold: true
        }
        Text {
            Layout.fillWidth: true
            text: "Sway uses native window decorations. The Hyprland title-bar plugin is not applicable. Change border preferences in your Sway configuration."
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: Math.max(8, Math.round(9 * root.textScale / 100))
            wrapMode: Text.Wrap
        }
    }
}
