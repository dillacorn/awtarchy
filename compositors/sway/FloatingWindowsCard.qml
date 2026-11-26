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
            text: "Window Behavior"
            color: Theme.foreground
            font.family: Theme.fontFamily
            font.pixelSize: Math.max(9, Math.round(12 * root.textScale / 100))
            font.bold: true
        }
        Text {
            Layout.fillWidth: true
            text: "Global floating spawn mode is not integrated in Sway Quick Settings. SUPER+F or ALT+F toggles the focused window. Existing automatic floating rules remain active."
            color: Theme.muted
            font.family: Theme.fontFamily
            font.pixelSize: Math.max(8, Math.round(9 * root.textScale / 100))
            wrapMode: Text.Wrap
        }
    }
}
