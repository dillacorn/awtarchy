#!/usr/bin/env python3
"""Exercise the actual theme viewports with the Qt Quick layout engine."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "config/quickshell/awtarchy"
source = (SOURCE / "ThemePicker.qml").read_text(encoding="utf-8")
start = source.index("                Item {\n                    id: gridViewport\n")
end = source.index("                RowLayout {\n                    Layout.fillWidth: true\n                    readonly property var selected:", start)
viewports = source[start:end]
nav_start = source.index("    function gridNeighbor(")
nav_end = source.index("    function showInstalled(", nav_start)
navigation = source[nav_start:nav_end]
drag_start = source.index('    function dragTargetAt(')
drag_end = source.index('    function chooseWallpaperAccent(', drag_start)
drag = source[drag_start:drag_end]
# Keep the production modal's geometry and visibility bindings. Substitute
# editor contents rather than requiring the entire Quickshell singleton.
popup_start = source.index("            Popup {\n                id: customizationMenu\n")
popup_end = source.index("                contentItem: ColumnLayout {", popup_start)
editor = source[popup_start:popup_end].replace("parent: pickerSurface", "parent: pickerWindow")
editor = editor.replace("                onOpened: themeOptions.contentY = 0\n", "")
editor += """
                contentItem: Item {}
            }
"""
# Use the production viewport, grid, scrollbar and sizing bindings. Substitute
# fixed-height controls for unrelated Quickshell-only content.
fixture = """
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import QtTest

Item {
    id: root
    width: 1120
    height: 760
    property bool browseMode: false
    property bool createPanelOpen: false
    property string editorThemeName: ""
    property string wallpaperThemeName: ""
    property string draggedThemeName: ""
    property string dragTargetName: ""
    property real dragSourceContentY: 0
    property point dragStartPoint: Qt.point(-1, -1)
    property point dragViewportPoint: Qt.point(-1, -1)
    property bool dragSettling: false
    readonly property int dragSourceIndex: themes.findIndex(t => t.name === draggedThemeName)
    readonly property int dragTargetIndex: themes.findIndex(t => t.name === dragTargetName)
    property string activeThemeName: ""
    property var themes: displayedThemes
    QtObject { id: catalogProcess; property bool running: false }
    function activateThemeCard(index) { if (index === selectedIndex) applied++; else selectIndex(index); }
    property int selectedIndex: 0
    property bool canReorder: true
    property string reordered: ""
    property int applied: 0
    property int contextIndex: -1
    function openThemeContext(index) { contextIndex = index; selectIndex(index); }
    function selectedTheme() { return displayedThemes[selectedIndex] || null; }
    function selectIndex(index) { selectedIndex = Math.max(-1, Math.min(displayedThemes.length - 1, index)); }
    function reorderTheme(source, target) { reordered = source + ":" + target; }
    function applySelectedTheme() { applied++; }
""" + navigation + drag + """
    property int optionsContentHeight: 96
    property var displayedThemes: Array.from({length: 13}, (_, i) => ({name: "theme-" + i, palette: {background:"#202020", active:"#222222", focus:"#668899", foreground:"#ffffff", hover:"#333333", muted:"#555555", urgent:"#ff0000", charging:"#00ff00"}}))

    Item {
        id: pickerWindow
        anchors.fill: parent
""" + editor + """
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 10
            Item { Layout.preferredHeight: 42; Layout.fillWidth: true }
            Item { Layout.preferredHeight: 26; Layout.fillWidth: true }
            Item { Layout.preferredHeight: 34; Layout.fillWidth: true }
            Item { Layout.preferredHeight: 26; Layout.fillWidth: true; visible: !root.browseMode }
""" + viewports + """
            Item { Layout.preferredHeight: 26; Layout.fillWidth: true }
            Item { Layout.preferredHeight: 42; Layout.fillWidth: true }
            Item { Layout.preferredHeight: 1; Layout.fillWidth: true }
            Item { Layout.preferredHeight: 46; Layout.fillWidth: true }
        }
    }
    TestCase {
        name: "ThemeViewport"
        when: windowShown

        function checkViewport(w, h, expanded, browse) {
            root.width = w;
            root.height = h;
            root.editorThemeName = expanded ? "theme-0" : "";
            root.optionsContentHeight = expanded ? 900 : 96;
            root.browseMode = browse;
            wait(100);
            tryCompare(themeGrid, "count", 13);
            tryVerify(function() { return themeGrid.height >= 120 && themeGrid.width > 0; });
            compare(themeGrid.height, gridViewport.height);
            verify(gridViewport.y + gridViewport.height <= pickerWindow.height, "grid outside window");
            tryCompare(customizationMenu, "visible", expanded && !browse);
            if (customizationMenu.visible) {
                verify(customizationMenu.width <= pickerWindow.width - 24);
                verify(customizationMenu.height <= pickerWindow.height - 24);
                verify(customizationMenu.height >= Math.min(400, pickerWindow.height - 24));
            }
            console.log("viewport", w, h, expanded, browse, themeGrid.height,
                themeGrid.count, "editor visible", customizationMenu.visible);
            return themeGrid.height;
        }

        function test_drag_reordering() {
            root.width = 1120;
            root.height = 760;
            root.editorThemeName = "";
            root.browseMode = false;
            root.reordered = "";
            root.applied = 0;
            root.selectIndex(0);
            themeGrid.positionViewAtBeginning();
            wait(150);
            const x = themeGrid.cellWidth / 2;
            const y = themeGrid.cellHeight / 2;
            compare(root.dragSlot(1, 0, 3), 0);
            compare(root.dragSlot(1, 3, 0), 2);
            mousePress(themeGrid, x, y, Qt.LeftButton);
            tryCompare(root, "draggedThemeName", "theme-0", 1000);
            mouseMove(themeGrid, x + themeGrid.cellWidth, y);
            tryCompare(root, "dragTargetName", "theme-1");
            compare(root.dragOffset(1).x, -themeGrid.cellWidth);
            mouseRelease(themeGrid, x + themeGrid.cellWidth, y, Qt.LeftButton);
            tryCompare(root, "reordered", "theme-0:theme-1");
            compare(root.applied, 0);
            compare(root.draggedThemeName, "");
        }

        function test_keyboard_navigation() {
            root.width = 1120;
            root.height = 760;
            root.editorThemeName = "";
            root.browseMode = false;
            wait(100);
            compare(root.gridNeighbor(0, 13, 4, -1, 0), 3);
            compare(root.gridNeighbor(3, 13, 4, 1, 0), 0);
            compare(root.gridNeighbor(3, 13, 4, 0, -1), 12);
            compare(root.gridNeighbor(12, 13, 4, 0, 1), 0);
            compare(root.gridNeighbor(12, 13, 4, 1, 0), 12);
            compare(root.gridNeighbor(0, 0, 4, 1, 0), -1);
            root.selectIndex(0);
            themeGrid.forceActiveFocus();
            tryCompare(themeGrid, "activeFocus", true);
            keyClick(Qt.Key_Left);
            compare(root.selectedIndex, themeGrid.columnCount - 1);
            keyClick(Qt.Key_Right);
            compare(root.selectedIndex, 0);
            keyClick(Qt.Key_Space);
            compare(root.applied, 0);
            keyClick(Qt.Key_Return);
            compare(root.applied, 1);
            keyClick(Qt.Key_F10, Qt.ShiftModifier);
            compare(root.contextIndex, 0);
            mouseClick(themeGrid, themeGrid.cellWidth * 1.5, themeGrid.cellHeight / 2, Qt.RightButton);
            compare(root.contextIndex, 1);
            root.selectIndex(0);
            keyClick(Qt.Key_Right, Qt.ShiftModifier);
            compare(root.reordered, "theme-0:theme-1");
            root.canReorder = false;
            root.reordered = "";
            keyClick(Qt.Key_Right, Qt.ShiftModifier);
            compare(root.reordered, "");
            root.canReorder = true;
        }

        function test_resize_and_modes() {
            const initial = checkViewport(1120, 760, false, false);
            verify(initial >= 250, "default window should show more than one card row");
            checkViewport(700, 500, false, false);
            checkViewport(700, 500, true, false);
            const expanded = checkViewport(1120, 760, true, false);
            compare(expanded, initial, "modal editor must not shrink the grid");
            compare(checkViewport(1120, 760, false, false), initial,
                "closing the editor must restore all grid space");
            verify(checkViewport(1600, 1000, false, false) >= 380,
                "large window should display two complete rows");
            checkViewport(700, 500, false, true);
            compare(checkViewport(1120, 760, false, false), initial,
                "returning from community browse must restore the installed grid");
        }
    }
}
"""

with tempfile.TemporaryDirectory(prefix="awtarchy-theme-layout-") as tmp:
    path = Path(tmp)
    (path / "tst_theme_layout.qml").write_text(fixture, encoding="utf-8")
    (path / "ListScrollBar.qml").write_bytes((SOURCE / "ListScrollBar.qml").read_bytes())
    (path / "qmldir").write_text("singleton Theme 1.0 Theme.qml\n", encoding="utf-8")
    (path / "Theme.qml").write_text(
        'pragma Singleton\nimport QtQuick\nQtObject {\n'
        'property color subtleHover: "#333333"\nproperty color foreground: "#ffffff"\n'
        'property color muted: "#666666"\nproperty color popupBackground: "#101010"\n'
        'property color focus: "#668899"\nproperty color hover: "#333333"\n'
        'property color active: "#222222"\nproperty color charging: "#00ff00"\n'
        'property color dark: "#101010"\nfunction textFontFamily(text) { return "Sans Serif"; }\n}\n', encoding="utf-8")
    runtime = path / "runtime"
    runtime.mkdir(mode=0o700)
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software",
               XDG_RUNTIME_DIR=str(runtime))
    subprocess.run(["/usr/lib/qt6/bin/qmltestrunner", "-input", str(path / "tst_theme_layout.qml")],
                   check=True, env=env, timeout=60)
