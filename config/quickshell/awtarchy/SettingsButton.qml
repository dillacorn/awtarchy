import QtQuick
import QtQuick.Controls

Rectangle {
    id: root

    property string label: ""
    property string tooltip: ""
    property bool active: false
    property bool available: true
    property int textSize: 10
    property int horizontalPadding: 14
    signal clicked()

    Accessible.name: tooltip.length > 0 ? tooltip : label
    ToolTip.visible: root.visible && buttonMouse.containsMouse && root.tooltip.length > 0
    ToolTip.delay: 350
    ToolTip.text: root.tooltip

    implicitWidth: Math.max(28, buttonLabel.implicitWidth + horizontalPadding)
    implicitHeight: 26
    color: active ? Theme.focus
        : (buttonMouse.containsMouse && available ? Theme.subtleHover : "transparent")
    opacity: available ? 1 : 0.4
    border.width: 1
    border.color: active ? Theme.focus : Theme.muted
    radius: 0

    Text {
        id: buttonLabel
        anchors.centerIn: parent
        width: Math.max(0, parent.width - 8)
        text: root.label
        color: Theme.foreground
        font.family: Theme.textFontFamily(root.label)
        font.pixelSize: root.textSize
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    MouseArea {
        id: buttonMouse
        anchors.fill: parent
        enabled: root.available
        hoverEnabled: enabled
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: root.clicked()
    }
}
