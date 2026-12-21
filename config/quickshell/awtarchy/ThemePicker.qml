pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import QtQuick.Controls.Basic as Basic
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland

Singleton {
    id: root

    // Scope keyboard focus changes to this manager, not other flyouts.
    component ThemeButton: SettingsButton {
        id: control
        enabled: available
        activeFocusOnTab: available
        border.color: activeFocus ? Theme.foreground : (active ? Theme.focus : Theme.muted)
        Keys.onPressed: event => {
            if (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                event.accepted = true;
                if (available && !event.isAutoRepeat)
                    clicked();
            }
        }
    }

    component ThemedTextField: Basic.TextField {
        id: control
        palette.base: Theme.dark
        palette.window: Theme.popupBackground
        palette.button: Theme.active
        palette.text: Theme.foreground
        palette.windowText: Theme.foreground
        palette.buttonText: Theme.foreground
        palette.placeholderText: Theme.muted
        palette.highlight: Theme.focus
        palette.highlightedText: Theme.foreground
        palette.mid: Theme.muted
        palette.alternateBase: Theme.active
        font.family: Theme.interfaceFontFamily
        font.pixelSize: 14
        color: Theme.foreground
        placeholderTextColor: Theme.muted
        selectionColor: Theme.focus
        selectedTextColor: Theme.foreground
        selectByMouse: true
        padding: 8
        background: Rectangle {
            implicitHeight: 32
            color: Theme.dark
            border.width: 1
            border.color: control.activeFocus ? Theme.foreground : Theme.muted
        }
    }

    component ThemedComboBox: Basic.ComboBox {
        id: control
        palette.base: Theme.dark
        palette.window: Theme.popupBackground
        palette.button: Theme.active
        palette.text: Theme.foreground
        palette.windowText: Theme.foreground
        palette.buttonText: Theme.foreground
        palette.placeholderText: Theme.muted
        palette.highlight: Theme.focus
        palette.highlightedText: Theme.foreground
        palette.mid: Theme.muted
        palette.alternateBase: Theme.active
        font.family: Theme.interfaceFontFamily
        font.pixelSize: 14
        implicitHeight: Math.max(34, font.pixelSize * 2 + 8)
        leftPadding: 8
        rightPadding: 30
        indicator: Item {
            x: control.width - width - 4
            y: (control.height - height) / 2
            width: 23
            height: control.height - 6
            Rectangle {
                anchors.fill: parent
                color: control.down ? Theme.focus : control.hovered ? Theme.hover : Theme.active
                border.color: Theme.muted
                Text {
                    anchors.centerIn: parent
                    text: control.popup.visible ? "▴" : "▾"
                    font.pixelSize: 15
                    color: Theme.foreground
                }
            }
        }
        contentItem: TextInput {
            text: control.editable ? control.editText : control.displayText
            readOnly: !control.editable
            selectByMouse: control.editable
            font: control.font
            color: Theme.foreground
            selectionColor: Theme.focus
            selectedTextColor: Theme.foreground
            verticalAlignment: TextInput.AlignVCenter
            validator: control.validator
            inputMethodHints: control.inputMethodHints
            clip: true
        }
        delegate: Basic.ItemDelegate {
            required property var modelData
            required property int index
            width: control.width - 2
            text: String(modelData)
            highlighted: control.highlightedIndex === index
            font: control.font
            contentItem: Text {
                text: parent.text
                font: control.font
                color: Theme.foreground
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            background: Rectangle {
                color: parent.highlighted || parent.hovered ? Theme.focus : Theme.popupBackground
            }
        }
        popup: Basic.Popup {
            y: control.height
            width: control.width
            height: Math.min(280, contentItem.contentHeight + 2)
            padding: 1
            background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
            contentItem: ListView {
                clip: true
                model: control.popup.visible ? control.delegateModel : null
                currentIndex: control.highlightedIndex
                ScrollIndicator.vertical: Basic.ScrollIndicator {
                    contentItem: Rectangle { implicitWidth: 4; color: Theme.muted }
                }
            }
        }
        background: Rectangle {
            implicitHeight: 34
            color: Theme.dark
            border.width: 1
            border.color: control.activeFocus ? Theme.foreground : Theme.muted
        }
    }

    component ThemedSpinBox: Basic.SpinBox {
        id: control
        palette.base: Theme.dark
        palette.window: Theme.popupBackground
        palette.button: Theme.active
        palette.text: Theme.foreground
        palette.windowText: Theme.foreground
        palette.buttonText: Theme.foreground
        palette.placeholderText: Theme.muted
        palette.highlight: Theme.focus
        palette.highlightedText: Theme.foreground
        palette.mid: Theme.muted
        palette.alternateBase: Theme.active
        font.family: Theme.interfaceFontFamily
        font.pixelSize: 14
        background: Rectangle {
            implicitHeight: 32
            color: Theme.dark
            border.width: 1
            border.color: control.activeFocus ? Theme.foreground : Theme.muted
        }
    }

    property var themes: []
    property var communityThemes: []
    property bool browseMode: false
    property bool browseRefresh: false
    property string managerMessage: ""
    property string previousThemeName: ""
    property bool undoAvailable: false
    property string wallpaperThemeName: ""
    property string wallpaperThemeLabel: ""
    property string wallpaperOutputName: ""
    // True once the user picks an output manually; the host-screen default
    // and single-display fallback must never override an explicit choice.
    property bool wallpaperOutputTouched: false
    property var wallpaperAssociations: ({})
    property var wallpaperOutputs: []
    property string wallpaperInfoError: ""
    property var wallpaperAssets: []
    property var pendingWallpaperAction: null
    property string selectedWallpaperAsset: ""
    // Back-navigation state for the wallpaper browser: the manager selection
    // and grid scroll captured when the browser opens, restored on close.
    property string wallpaperReturnName: ""
    property real wallpaperReturnScroll: 0
    onWallpaperThemeNameChanged: {
        pendingWallpaperAction = null;
        selectedWallpaperAsset = "";
        if (!wallpaperThemeName.length && wallpaperReturnName.length) {
            const values = filteredThemes();
            const index = values.findIndex(theme => String(theme.name || "") === wallpaperReturnName);
            const scroll = wallpaperReturnScroll;
            wallpaperReturnName = "";
            if (index >= 0) {
                selectedIndex = index;
                Qt.callLater(() => {
                    if (pickerWindow.visible && themeGrid.count > 0)
                        themeGrid.contentY = scroll;
                });
            }
        }
    }
    onWallpaperOutputNameChanged: {
        pendingWallpaperAction = null;
        selectedWallpaperAsset = "";
    }
    property string wallpaperAssetMessage: ""
    readonly property var wallpaperRow: wallpaperOutputs.find(row => row.output === wallpaperOutputName) || null
    readonly property var wallpaperAssociation: wallpaperAssociations[wallpaperOutputName] || null
    property string pendingApplyName: ""
    property string applyTargetName: ""
    property string actionKind: ""
    property var availableUpdates: []
    property var appPreferences: ({foot: true, micro: true, gtk3: true, gtk4: true, qt5: true, qt6: true, speedcrunch: true, btop: true, vim: true, nvim: true})
    property var appAdapterStatus: []
    function adapterDetected(id) {
        const row = appAdapterStatus.find(item => item.id === id);
        return !!row && row.eligible;
    }
    property bool preferencesReady: false
    property string selectionMode: ""
    property bool createPanelOpen: false
    property string newAccent: "#8799dd"
    property int managerWidth: 1120
    property int managerHeight: 760
    property var savedManagerSize: null
    property bool sizeTrackingReady: false
    property bool wallpaperPickerSuspended: false
    property string draggedThemeName: ""
    property string dragTargetName: ""
    readonly property bool canReorder: !busy && !browseMode && !search.text.trim().length
    property point dragViewportPoint: Qt.point(-1, -1)
    property real dragSourceContentY: 0
    property point dragStartPoint: Qt.point(-1, -1)
    property bool dragSettling: false
    property var reorderRollback: null
    readonly property int dragSourceIndex: themes.findIndex(t => t.name === draggedThemeName)
    readonly property int dragTargetIndex: themes.findIndex(t => t.name === dragTargetName)
    onCanReorderChanged: if (!canReorder) cancelThemeDrag()
    property string reselectName: ""
    property string contextThemeName: ""
    readonly property var contextTheme: themes.find(theme => theme.name === contextThemeName) || null
    property string hoveredThemeName: ""
    property string uninstallTargetName: ""
    property var fontChoices: []
    property string editorThemeName: ""
    property string editorThemeKind: ""
    property var draftColors: ({})
    property var draftChanges: ({})
    property string editorRole: ""
    property bool liveShellPreview: true
    property bool terminalPreviewWanted: false
    property var draftPreview: ({})
    property int previewRevision: 0
    property int requestedPreviewRevision: -1
    property string requestedPreviewTheme: ""

    onEditorThemeNameChanged: clearPreview()
    onLiveShellPreviewChanged: {
        clearPreview(false);
        queuePreview();
    }
    readonly property bool busy: applyProcess.running || manageProcess.running || updatesProcess.running
        || wallpaperAccentProcess.running || wallpaperInfoProcess.running || wallpaperAssociationProcess.running
    readonly property string engineBackend: configHome + "/awtarchy/scripts/theme_engine.py"
    property string activeThemeName: ""
    readonly property string activeDisplayName: {
        const item = themes.find(theme => theme.name === activeThemeName);
        return item ? item.display_name : activeThemeName;
    }
    property int selectedIndex: -1
    property string catalogError: ""
    property bool catalogRefreshQueued: false
    readonly property var displayedThemes: filteredThemes()
    readonly property bool open: pickerWindow.visible

    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")
    readonly property string stateHome: Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")
    readonly property string catalogBackend: configHome + "/hypr/scripts/quickshell_theme_catalog.sh"
    readonly property string applyBackend: configHome + "/hypr/scripts/quickshell_theme_apply.sh"
    readonly property string activeThemePath: stateHome + "/awtarchy/active-theme"

    function focusedScreen() {
        const name = Hyprland.focusedMonitor ? Hyprland.focusedMonitor.name : "";
        const matches = Quickshell.screens.filter(screen => screen.name === name);
        return matches.length > 0 ? matches[0] : (Quickshell.screens.length > 0 ? Quickshell.screens[0] : null);
    }

    function filteredThemes() {
        const query = search.text.trim().toLowerCase();
        const values = browseMode ? communityThemes : themes;
        if (query.length === 0)
            return values;
        return values.filter(theme => {
            const name = String(theme.name || "").toLowerCase();
            const displayName = String(theme.display_name || theme.name || "").toLowerCase();
            return name.indexOf(query) >= 0 || displayName.indexOf(query) >= 0;
        });
    }

    function selectedTheme() {
        const values = filteredThemes();
        if (selectedIndex < 0 || selectedIndex >= values.length)
            return null;
        return values[selectedIndex];
    }

    function selectIndex(index) {
        const values = filteredThemes();
        if (values.length === 0) {
            selectedIndex = -1;
            return;
        }
        selectedIndex = Math.max(0, Math.min(values.length - 1, index));
        Qt.callLater(() => {
            if (selectedIndex >= 0 && selectedIndex < themeGrid.count)
                themeGrid.positionViewAtIndex(selectedIndex, GridView.Contain);
        });
    }


    function activateThemeCard(index) {
        if (selectedIndex === index) {
            applySelectedTheme();
            return;
        }
        selectIndex(index);
    }

    function resetSelection() {
        const values = filteredThemes();
        if (values.length === 0) {
            selectedIndex = -1;
            return;
        }

        let activeIndex = -1;
        if (activeThemeName.length > 0) {
            for (let index = 0; index < values.length; ++index) {
                if (String(values[index].name || "") === activeThemeName) {
                    activeIndex = index;
                    break;
                }
            }
        }
        selectIndex(activeIndex >= 0 ? activeIndex : 0);
    }

    function gridNeighbor(index, count, columns, dx, dy) {
        if (count <= 0)
            return -1;
        if (index < 0 || index >= count)
            return 0;
        const row = Math.floor(index / columns);
        const col = index % columns;
        const rows = Math.ceil(count / columns);
        if (dx) {
            const length = Math.min(columns, count - row * columns);
            return row * columns + (col + dx + length) % length;
        }
        const targetRow = (row + dy + rows) % rows;
        return Math.min(count - 1, targetRow * columns + col);
    }

    function gridRowAtViewportY(y) {
        const point = themeGrid.mapToItem(themeGrid.contentItem, 0, y);
        return Math.max(0, Math.floor((point.y - themeGrid.originY) / themeGrid.cellHeight));
    }

    function firstVisibleIndex() {
        if (displayedThemes.length === 0 || themeGrid.columnCount < 1)
            return -1;
        return Math.min(displayedThemes.length - 1, gridRowAtViewportY(0) * themeGrid.columnCount);
    }

    function selectionVisible() {
        if (selectedIndex < 0 || themeGrid.columnCount < 1)
            return true;
        const row = Math.floor(selectedIndex / themeGrid.columnCount);
        return row >= gridRowAtViewportY(0) && row <= gridRowAtViewportY(Math.max(0, themeGrid.height - 1));
    }

    function navigateGrid(event) {
        if (event.key === Qt.Key_Menu || (event.key === Qt.Key_F10 && event.modifiers === Qt.ShiftModifier)) {
            event.accepted = true;
            openThemeContext(selectedIndex);
            return;
        }
        const shift = event.modifiers === Qt.ShiftModifier;
        if (event.modifiers !== Qt.NoModifier && !shift)
            return;
        const dx = event.key === Qt.Key_Left ? -1 : (event.key === Qt.Key_Right ? 1 : 0);
        const dy = event.key === Qt.Key_Up ? -1 : (event.key === Qt.Key_Down ? 1 : 0);
        if (dx || dy) {
            event.accepted = true;
            // After a manual scroll the selection may sit off-screen; resume
            // navigation from the row the user is actually looking at.
            if (!shift && !selectionVisible()) {
                const visible = firstVisibleIndex();
                if (visible >= 0)
                    selectedIndex = visible;
            }
            const next = gridNeighbor(selectedIndex, displayedThemes.length, themeGrid.columnCount, dx, dy);
            if (shift) {
                if (canReorder && !draggedThemeName.length && next >= 0 && selectedTheme())
                    reorderTheme(selectedTheme().name, displayedThemes[next].name);
            } else
                selectIndex(next);
        } else if (!shift && (event.key === Qt.Key_Home || event.key === Qt.Key_End)) {
            selectIndex(event.key === Qt.Key_Home ? 0 : displayedThemes.length - 1);
            event.accepted = true;
        } else if (!shift && event.key === Qt.Key_Space) {
            selectIndex(themeGrid.currentIndex);
            event.accepted = true;
        } else if (!shift && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
            event.accepted = true;
            if (!event.isAutoRepeat && !draggedThemeName.length)
                applySelectedTheme();
        }
    }

    function showInstalled() {
        browseMode = false;
        search.text = "";
        resetSelection();
        loadCatalog();
        themeGrid.forceActiveFocus();
    }

    function browserShortcut(event) {
        // Every text-entry surface (search, URL, fonts, customization) is
        // covered here so single-letter shortcuts never fire while typing.
        if (search.activeFocus || urlInput.activeFocus
                || fontsMenu.visible || appColorsMenu.visible || customizationMenu.visible
                || contextMenu.visible || shortcutsMenu.visible
                || uninstallConfirmMenu.visible || draggedThemeName.length)
            return;
        if (themeWallpaperMenu.visible) {
            // Inside the wallpaper browser, Q and B go back to the theme
            // manager; dismissTop() closes any nested dialog first and
            // restores the captured selection and scroll. Other letters,
            // including repeats, stay inert so the browser never leaks
            // manager shortcuts.
            if ((event.key === Qt.Key_Q || event.key === Qt.Key_B) && !event.isAutoRepeat) {
                event.accepted = true;
                dismissTop();
            }
            return;
        }
        if (event.key === Qt.Key_Question && (event.modifiers === Qt.NoModifier || event.modifiers === Qt.ShiftModifier)) {
            shortcutsMenu.open();
            event.accepted = true;
            return;
        }
        if (event.modifiers !== Qt.NoModifier)
            return;
        switch (event.key) {
        case Qt.Key_F: search.forceActiveFocus(); break;
        case Qt.Key_P: urlInput.forceActiveFocus(); break;
        case Qt.Key_B:
            if (!busy) { openBrowse(communityThemes.length === 0); themeGrid.forceActiveFocus(); }
            break;
        case Qt.Key_I: if (!busy) showInstalled(); break;
        case Qt.Key_O: Quickshell.execDetached(["xdg-open", "https://themes.omarchy.org/"]); break;
        case Qt.Key_E: if (!busy && !browseMode) editSelected(); break;
        case Qt.Key_W: if (!busy && !browseMode) openWallpaperAssociations(); break;
        case Qt.Key_U:
            if (!busy && !browseMode) {
                const target = uninstallTarget();
                if (target)
                    requestUninstall(String(target.name || ""));
            }
            break;
        default: return;
        }
        event.accepted = true;
    }

    function loadCatalog() {
        if (catalogProcess.running) {
            catalogRefreshQueued = true;
            return;
        }
        catalogError = "";
        catalogProcess.exec(["bash", catalogBackend]);
    }

    function loadActiveTheme() {
        activeThemeName = "";
        activeThemeReader.exec(["cat", activeThemePath]);
    }

    function fitManagerToScreen(target) {
        sizeTrackingReady = false;
        const sw = target ? target.width : 1440;
        const sh = target ? target.height : 900;
        const maxWidth = Math.max(700, Math.min(2400, sw - 48));
        const maxHeight = Math.max(500, Math.min(1600, sh - 64));
        const preferred = savedManagerSize || [Math.round(sw * 0.82), Math.round(sh * 0.88)];
        managerWidth = Math.max(700, Math.min(maxWidth, preferred[0]));
        managerHeight = Math.max(500, Math.min(maxHeight, preferred[1]));
        sizeTrackingTimer.restart();
    }

    Timer {
        id: sizeTrackingTimer
        interval: 350
        onTriggered: root.sizeTrackingReady = true
    }

    function openForScreen(target) {
        if (wallpaperPickerSuspended || pickerWindow.visible)
            return;
        if (target)
            pickerWindow.screen = target;
        fitManagerToScreen(target || pickerWindow.screen);
        if (!fontChoices.length)
            fontChoices = Array.from(Qt.fontFamilies()).sort((a, b) => a.localeCompare(b));
        Qt.callLater(() => root.syncFontChoice());
        themeOptions.contentY = 0;
        search.text = "";
        browseMode = false;
        editorThemeName = "";
        createPanelOpen = false;
        managerMessage = "";
        wallpaperThemeName = "";
        refreshUndoStatus();
        pickerWindow.visible = true;
        FlyoutManager.claimOverlay("themes");
        loadActiveTheme();
        loadCatalog();
        loadPreferences();
        resetSelection();
        Qt.callLater(() => themeGrid.forceActiveFocus());
        // Do not hold up the first interactive paint with a network refresh.
        autoUpdateTimer.restart();
    }

    function openFocused() { openForScreen(focusedScreen()); }

    function openThemeContext(index) {
        if (busy || browseMode || draggedThemeName.length || index < 0)
            return;
        selectIndex(index);
        const item = selectedTheme();
        if (!item)
            return;
        contextThemeName = item.name;
        contextName.text = item.local_name || item.display_name || item.name;
        contextMenu.open();
    }

    function contextAction(kind, args) {
        reselectName = contextThemeName;
        contextMenu.close();
        manage(kind, args);
    }

    // Removal always passes through the confirmation dialog; the engine keeps
    // the active-theme and cross-session safeguards inside session-remove.
    function adjacentThemeName(name) {
        const index = themes.findIndex(theme => theme.name === name);
        if (index < 0)
            return "";
        const next = index + 1 < themes.length ? themes[index + 1] : (index > 0 ? themes[index - 1] : null);
        return next ? String(next.name || "") : "";
    }

    function uninstallTarget() {
        if (hoveredThemeName.length > 0) {
            const hovered = themes.find(theme => theme.name === hoveredThemeName);
            if (hovered)
                return hovered;
        }
        return selectedTheme();
    }

    function requestUninstall(name) {
        if (busy || browseMode || !name.length)
            return;
        const item = themes.find(theme => theme.name === name);
        if (!item || item.kind === "stock" || !item.colors)
            return;
        const index = displayedThemes.findIndex(theme => theme.name === name);
        if (index >= 0)
            selectIndex(index);
        uninstallTargetName = name;
    }

    function cancelUninstall() {
        uninstallTargetName = "";
    }

    function confirmUninstall() {
        const name = uninstallTargetName;
        uninstallTargetName = "";
        if (!name.length || busy || browseMode)
            return;
        reselectName = adjacentThemeName(name);
        manage("remove", ["session-remove", name, "--fallback", previousThemeName]);
        Qt.callLater(() => themeGrid.forceActiveFocus());
    }

    function chooseContextPreview() {
        const name = contextThemeName;
        contextMenu.close();
        wallpaperPickerSuspended = true;
        FlyoutManager.releaseOverlay("themes");
        pickerWindow.visible = false;
        contextAction("preview-image", ["local-details", name, "--preview", "choose"]);
    }

    function dismissTop() {
        for (const combo of [fontKind, fontChoice, personalMode, colorRole, wallpaperOutput]) {
            if (combo.popup.visible) {
                combo.popup.close();
                return;
            }
        }
        if (uninstallConfirmMenu.visible) {
            cancelUninstall();
            return;
        }
        if (shortcutsMenu.visible) shortcutsMenu.close();
        else if (contextMenu.visible) contextMenu.close();
        else if (fontsMenu.visible) fontsMenu.close();
        else if (appColorsMenu.visible) appColorsMenu.close();
        else if (wallpaperThemeName.length) wallpaperThemeName = "";
        else if (editorThemeName.length || createPanelOpen) {
            editorThemeName = "";
            createPanelOpen = false;
            clearPreview();
        } else if (draggedThemeName.length) cancelThemeDrag();
        else { close(); return; }
        Qt.callLater(() => themeGrid.forceActiveFocus());
    }

    function close() {
        contextMenu.close();
        shortcutsMenu.close();
        uninstallTargetName = "";
        wallpaperPickerSuspended = false;
        appColorsMenu.close();
        fontsMenu.close();
        createPanelOpen = false;
        autoUpdateTimer.stop();
        wallpaperThemeName = "";
        cancelThemeDrag();
        editorThemeName = "";
        clearPreview();
        FlyoutManager.releaseOverlay("themes");
        pickerWindow.visible = false;
        search.text = "";
    }

    function toggleForScreen(target) {
        if (pickerWindow.visible) {
            close();
            return;
        }
        openForScreen(target);
    }

    function toggleFocused() { toggleForScreen(focusedScreen()); }

    function applySelectedTheme() {
        if (draggedThemeName.length)
            return;
        const selected = pendingApplyName.length > 0 ? {name: pendingApplyName} : selectedTheme();
        if (!selected || busy)
            return;
        pendingApplyName = "";
        wallpaperThemeName = "";
        editorThemeName = "";
        clearPreview();
        if (browseMode) {
            if (themes.some(theme => theme.name === selected.name)) {
                browseMode = false;
                search.text = "";
                pendingApplyName = selected.name;
                applySelectedTheme();
            } else {
                manage("install", ["install-registry", selected.name]);
            }
            return;
        }
        applyTargetName = selected.name;
        applyProcess.exec(["python3", root.engineBackend, "session-apply", selected.name]);
    }

    function syncFontChoice() {
        const families = [Theme.barFontFamily, Theme.interfaceFontFamily,
                          Theme.monospaceFontFamily, Theme.terminalFontFamily];
        fontChoice.currentIndex = root.fontChoices.indexOf(families[fontKind.currentIndex]);
        terminalSize.value = Theme.terminalFontSize;
    }

    function loadPreferences() {
        if (!preferencesProcess.running) {
            preferencesReady = false;
            preferencesProcess.exec(["python3", engineBackend, "preferences"]);
        }
    }

    Timer {
        id: autoUpdateTimer
        interval: 1500
        repeat: false
        onTriggered: {
            if (root.draggedThemeName.length) {
                restart();
                return;
            }
            if (root.open && !root.busy && !root.browseMode && !root.editorThemeName.length
                    && !root.createPanelOpen && !fontsMenu.visible && !appColorsMenu.visible
                    && !contextMenu.visible && !shortcutsMenu.visible && !root.wallpaperThemeName.length)
                root.checkUpdates(false);
        }
    }

    function checkUpdates(force) {
        if (busy)
            return;
        editorThemeName = "";
        clearPreview();
        managerMessage = "Checking theme updates…";
        updatesProcess.exec(["python3", engineBackend, "sync-updates"].concat(force ? ["--refresh"] : []));
    }

    function openBrowse(refresh) {
        browseMode = true;
        wallpaperThemeName = "";
        editorThemeName = "";
        search.text = "";
        resetSelection();
        if (browseProcess.running)
            return;
        browseRefresh = refresh;
        managerMessage = refresh ? "Refreshing Omarchy themes…" : "Loading cached themes…";
        browseProcess.exec(["python3", engineBackend, "browse-picker"].concat(refresh ? ["--refresh"] : []));
    }

    function manage(kind, args) {
        if (busy)
            return;
        if (kind !== "stock-edit" && kind !== "library-edit")
            editorThemeName = "";
        clearPreview();
        actionKind = kind;
        managerMessage = kind === "install" ? "Installing theme…" : "Saving changes…";
        manageProcess.exec(["python3", engineBackend].concat(args));
    }

    function reorderTheme(source, target) {
        if (busy || browseMode || search.text.trim().length || source === target)
            return;
        const order = themes.map(theme => theme.name);
        const from = order.indexOf(source);
        const to = order.indexOf(target);
        if (from < 0 || to < 0)
            return;
        order.splice(from, 1);
        order.splice(to, 0, source);
        reorderRollback = themes;
        const reordered = themes.slice();
        reordered.splice(to, 0, reordered.splice(from, 1)[0]);
        themes = reordered;
        selectIndex(to);
        reselectName = source;
        manage("reorder", ["reorder", JSON.stringify(order)]);
    }

    // Compute slots independently of the animated delegate transforms.
    function dragTargetAt(point) {
        if (point.x < 0 || point.y < 0 || point.x >= themeGrid.width || point.y >= themeGrid.height)
            return "";
        const contentPoint = themeGrid.mapToItem(themeGrid.contentItem, point.x, point.y);
        const row = Math.floor((contentPoint.y - themeGrid.originY) / themeGrid.cellHeight);
        const column = Math.floor(contentPoint.x / themeGrid.cellWidth);
        const index = row * themeGrid.columnCount + column;
        if (row < 0 || row >= Math.ceil(themes.length / themeGrid.columnCount) || index < 0 || !themes.length)
            return "";
        return themes[Math.min(index, themes.length - 1)].name;
    }

    function dragSlot(index, source, target) {
        if (source < 0 || target < 0 || source === target)
            return index;
        if (index === source)
            return target;
        if (source < target && index > source && index <= target)
            return index - 1;
        if (target < source && index >= target && index < source)
            return index + 1;
        return index;
    }

    function dragOffset(index) {
        const source = dragSourceIndex;
        const target = dragTargetIndex;
        if (source < 0)
            return Qt.point(0, 0);
        if (index === source && !dragSettling)
            return Qt.point(dragViewportPoint.x - dragStartPoint.x,
                dragViewportPoint.y - dragStartPoint.y + themeGrid.contentY - dragSourceContentY);
        const slot = dragSlot(index, source, target);
        const columns = themeGrid.columnCount;
        return Qt.point((slot % columns - index % columns) * themeGrid.cellWidth,
            (Math.floor(slot / columns) - Math.floor(index / columns)) * themeGrid.cellHeight);
    }

    function beginThemeDrag(name, point) {
        if (!canReorder || dragSettling || catalogProcess.running)
            return false;
        themeGrid.cancelFlick();
        dragSourceContentY = themeGrid.contentY;
        dragStartPoint = point;
        draggedThemeName = name;
        updateThemeDrag(point);
        return true;
    }

    function updateThemeDrag(point) {
        if (dragSettling)
            return;
        dragViewportPoint = point;
        dragTargetName = dragTargetAt(point);
    }

    function cancelThemeDrag() {
        dragSettleTimer.stop();
        draggedThemeName = "";
        dragTargetName = "";
        dragSettling = false;
        dragViewportPoint = Qt.point(-1, -1);
    }

    function finishThemeDrag(point) {
        if (!draggedThemeName.length || dragSettling)
            return;
        updateThemeDrag(point);
        if (!canReorder || !dragTargetName.length)
            dragTargetName = draggedThemeName;
        dragSettling = true;
        dragSettleTimer.restart();
    }

    Timer {
        id: dragSettleTimer
        interval: 190
        onTriggered: {
            const source = root.draggedThemeName;
            const target = root.dragTargetName;
            root.cancelThemeDrag();
            if (source.length && target.length && root.canReorder)
                root.reorderTheme(source, target);
        }
    }

    // Scroll the installed grid while holding a card near either edge.
    // The source delegate remains cached until the mouse grab ends.
    Timer {
        interval: 30
        repeat: true
        running: root.draggedThemeName.length > 0 && !root.dragSettling && root.canReorder && pickerWindow.visible
        onTriggered: {
            const point = root.dragViewportPoint;
            if (point.x < 0 || point.x >= themeGrid.width || point.y < 0 || point.y >= themeGrid.height)
                return;
            const edge = Math.min(55, themeGrid.height / 3);
            const delta = point.y < edge ? -Math.ceil((edge - point.y) / 4)
                : (point.y > themeGrid.height - edge ? Math.ceil((point.y - themeGrid.height + edge) / 4) : 0);
            if (!delta)
                return;
            const minimum = themeGrid.originY;
            const maximum = Math.max(minimum, minimum + themeGrid.contentHeight - themeGrid.height);
            themeGrid.contentY = Math.max(minimum, Math.min(maximum, themeGrid.contentY + delta));
            root.updateThemeDrag(point);
        }
    }

    function chooseWallpaperAccent() {
        if (busy || wallpaperPickerSuspended)
            return;
        wallpaperPickerSuspended = true;
        FlyoutManager.releaseOverlay("themes");
        pickerWindow.visible = false;
        wallpaperAccentProcess.exec(["python3", engineBackend, "choose-wallpaper-accent"]);
    }

    Process {
        id: wallpaperAccentProcess
        stdout: StdioCollector { id: wallpaperAccentOutput }
        stderr: StdioCollector { id: wallpaperAccentError }
        onExited: (exitCode, exitStatus) => {
            if (!root.wallpaperPickerSuspended)
                return;
            root.wallpaperPickerSuspended = false;
            if (exitCode !== 0) {
                root.managerMessage = wallpaperAccentError.text.trim() || "Wallpaper selection failed.";
            } else {
                try {
                    const result = JSON.parse(wallpaperAccentOutput.text);
                    if (!result.cancelled) {
                        root.newAccent = result.accent;
                        root.managerMessage = "Wallpaper accent sampled; wallpaper unchanged.";
                    }
                } catch (error) {
                    root.managerMessage = "Could not read wallpaper accent.";
                }
            }
            pickerWindow.visible = true;
            FlyoutManager.claimOverlay("themes");
        }
    }

    Timer {
        id: sizeSaveTimer
        interval: 200
        repeat: false
        onTriggered: {
            if (sizeSaveProcess.running || root.busy) {
                restart();
                return;
            }
            sizeSaveProcess.exec(["python3", root.engineBackend, "set-manager-size",
                String(root.managerWidth), String(root.managerHeight)]);
        }
    }

    Process {
        id: sizeSaveProcess
        stderr: StdioCollector { id: sizeSaveError }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0)
                root.managerMessage = sizeSaveError.text.trim() || "Could not save manager dimensions.";
        }
    }

    function refreshUndoStatus() {
        undoAvailable = false;
        if (undoStatusProcess.running) {
            undoStatusTimer.restart();
            return;
        }
        undoStatusProcess.exec(["python3", engineBackend, "session-undo-status"]);
    }

    Timer {
        id: undoStatusTimer
        interval: 100
        repeat: false
        onTriggered: root.refreshUndoStatus()
    }

    Process {
        id: undoStatusProcess
        stdout: StdioCollector { id: undoStatusOutput }
        onExited: (exitCode, exitStatus) => {
            if (undoStatusTimer.running || applyProcess.running || manageProcess.running)
                return;
            root.undoAvailable = false;
            root.previousThemeName = "";
            if (exitCode !== 0)
                return;
            try {
                const result = JSON.parse(undoStatusOutput.text);
                root.undoAvailable = result.available === true;
                root.previousThemeName = root.undoAvailable ? String(result.previous || "") : "";
            } catch (error) {
                root.undoAvailable = false;
            }
        }
    }

    function undoSelection() {
        if (!undoAvailable || busy || undoStatusProcess.running)
            return;
        browseMode = false;
        wallpaperThemeName = "";
        manage("undo", ["session-undo"]);
    }

    function applyMessage(result, undo) {
        const walls = result.wallpapers || ({});
        const changed = undo ? (walls.restored || []) : (walls.applied || []);
        const skipped = walls.skipped || [];
        const warnings = walls.warnings || [];
        let lines = [undo ? "Theme Undo completed." : "Theme applied."];
        if (changed.length)
            lines.push((undo ? "Wallpapers restored: " : "Wallpapers applied: ") + changed.join(", "));
        if (skipped.length)
            lines.push("Wallpapers skipped: " + skipped.join(", "));
        return lines.concat(result.application_warnings || [], warnings).join("\n");
    }

    function openWallpaperAssociations() {
        const selected = selectedTheme();
        if (!selected || browseMode || busy)
            return;
        if (wallpaperThemeName === selected.name) {
            wallpaperThemeName = "";
            return;
        }
        editorThemeName = "";
        createPanelOpen = false;
        wallpaperReturnName = selected.name;
        wallpaperReturnScroll = themeGrid.contentY;
        wallpaperThemeName = selected.name;
        wallpaperThemeLabel = selected.display_name || selected.name;
        wallpaperOutputName = "";
        wallpaperOutputTouched = false;
        wallpaperAssociations = ({});
        wallpaperOutputs = [];
        wallpaperAssets = [];
        wallpaperAssetMessage = "";
        refreshWallpaperInfo();
        refreshWallpaperAssets();
    }

    function refreshWallpaperAssets() {
        if (!wallpaperThemeName.length || wallpaperAssetsProcess.running)
            return;
        wallpaperAssetMessage = "Loading theme wallpapers…";
        wallpaperAssetsProcess.themeId = wallpaperThemeName;
        wallpaperAssetsProcess.exec(["python3", engineBackend, "wallpaper-assets", wallpaperThemeName]);
    }

    Process {
        id: wallpaperAssetsProcess
        property string themeId: ""
        stdout: StdioCollector { id: wallpaperAssetsOutput }
        stderr: StdioCollector { id: wallpaperAssetsError }
        onExited: (exitCode, exitStatus) => {
            if (themeId !== root.wallpaperThemeName) {
                if (root.wallpaperThemeName.length)
                    Qt.callLater(() => root.refreshWallpaperAssets());
                return;
            }
            if (exitCode !== 0) {
                root.wallpaperAssetMessage = wallpaperAssetsError.text.trim() || "Could not load theme wallpapers.";
                return;
            }
            try {
                const result = JSON.parse(wallpaperAssetsOutput.text);
                if (result.theme !== themeId || !Array.isArray(result.assets))
                    throw new Error("Invalid wallpaper response");
                if (JSON.stringify(root.wallpaperAssets) !== JSON.stringify(result.assets))
                    root.wallpaperAssets = result.assets;
                root.wallpaperAssetMessage = result.warnings.length ? result.warnings.join("\n")
                    : (result.assets.length ? "Select an image to remember for this monitor." : "This theme has no bundled wallpapers.");
            } catch (error) {
                root.wallpaperAssetMessage = "Could not verify theme wallpapers.";
            }
        }
    }

    function refreshWallpaperInfo() {
        if (!wallpaperThemeName.length || wallpaperInfoProcess.running)
            return;
        wallpaperInfoError = "";
        wallpaperInfoProcess.themeId = wallpaperThemeName;
        wallpaperInfoProcess.exec(["python3", engineBackend, "wallpaper-info", wallpaperThemeName]);
    }

    Process {
        id: wallpaperInfoProcess
        property string themeId: ""
        stdout: StdioCollector { id: wallpaperInfoOutput }
        stderr: StdioCollector { id: wallpaperInfoStderr }
        onExited: (exitCode, exitStatus) => {
            if (themeId !== root.wallpaperThemeName) {
                if (root.wallpaperThemeName.length)
                    Qt.callLater(() => root.refreshWallpaperInfo());
                return;
            }
            if (exitCode !== 0) {
                root.wallpaperInfoError = wallpaperInfoStderr.text.trim() || "Wallpaper information unavailable.";
                root.wallpaperOutputs = [];
                root.wallpaperAssociations = ({});
                return;
            }
            try {
                const result = JSON.parse(wallpaperInfoOutput.text);
                const rows = result.outputs.slice();
                if (JSON.stringify(root.wallpaperAssociations) !== JSON.stringify(result.associations))
                    root.wallpaperAssociations = result.associations;
                for (const output of Object.keys(result.associations)) {
                    if (!rows.some(row => row.output === output))
                        rows.push({output: output, connected: false, path: null, backend: null});
                }
                rows.sort((a, b) => a.output.localeCompare(b.output));
                if (JSON.stringify(root.wallpaperOutputs) !== JSON.stringify(rows))
                    root.wallpaperOutputs = rows;
                root.wallpaperInfoError = result.error || "";
                let index = rows.findIndex(row => row.output === root.wallpaperOutputName);
                if (index < 0 && !root.wallpaperOutputTouched) {
                    // Default to the output hosting the theme manager, then
                    // the only display; never silently pick another output.
                    const host = pickerWindow.screen && pickerWindow.screen.name
                        ? String(pickerWindow.screen.name) : "";
                    index = host.length ? rows.findIndex(row => row.output === host) : -1;
                    if (index < 0 && rows.length === 1)
                        index = 0;
                }
                const next = index;
                if (wallpaperOutput.currentIndex !== next)
                    wallpaperOutput.currentIndex = next;
                if (root.wallpaperOutputName !== (next >= 0 ? rows[next].output : ""))
                    root.wallpaperOutputName = next >= 0 ? rows[next].output : "";
            } catch (error) {
                root.wallpaperInfoError = "Could not read wallpaper information.";
                root.wallpaperOutputs = [];
                root.wallpaperAssociations = ({});
            }
        }
    }

    function queueWallpaperAsset(asset, apply) {
        if (!wallpaperThemeName.length || !wallpaperRow || !wallpaperRow.connected)
            return;
        selectedWallpaperAsset = asset;
        pendingWallpaperAction = {theme: wallpaperThemeName, output: wallpaperOutputName,
            asset: asset, action: apply ? "apply-asset" : "select-asset"};
        flushWallpaperAction();
    }

    function flushWallpaperAction() {
        const request = pendingWallpaperAction;
        if (!request || busy)
            return;
        pendingWallpaperAction = null;
        if (request.theme === wallpaperThemeName && request.output === wallpaperOutputName)
            changeWallpaperAssociation(request.action, request.asset);
    }

    Timer {
        interval: 60
        repeat: true
        running: root.pendingWallpaperAction !== null
        onTriggered: root.flushWallpaperAction()
    }

    function changeWallpaperAssociation(action, asset) {
        if (busy || !wallpaperThemeName.length || !wallpaperOutputName.length)
            return;
        if (action === "choose-only") {
            wallpaperPickerSuspended = true;
            FlyoutManager.releaseOverlay("themes");
            pickerWindow.visible = false;
        }
        const args = ["python3", engineBackend, "wallpaper-association",
            wallpaperThemeName, wallpaperOutputName, action];
        if (asset)
            args.push("--asset", asset);
        wallpaperAssociationProcess.themeId = wallpaperThemeName;
        wallpaperAssociationProcess.exec(args);
    }

    Process {
        id: wallpaperAssociationProcess
        property string themeId: ""
        stdout: StdioCollector { id: wallpaperAssociationOutput }
        stderr: StdioCollector { id: wallpaperAssociationError }
        onExited: (exitCode, exitStatus) => {
            if (root.wallpaperPickerSuspended) {
                root.wallpaperPickerSuspended = false;
                pickerWindow.visible = true;
                FlyoutManager.claimOverlay("themes");
            }
            if (themeId !== root.wallpaperThemeName)
                return;
            if (exitCode !== 0) {
                root.managerMessage = wallpaperAssociationError.text.trim() || "Wallpaper association failed.";
            } else {
                try {
                    const result = JSON.parse(wallpaperAssociationOutput.text);
                    root.managerMessage = result.cancelled ? "Wallpaper selection cancelled."
                        : (result.exported ? "Exported: " + result.exported
                            : (result.applied_now ? "Wallpaper applied." : "Wallpaper preference saved. Current wallpaper unchanged."));
                } catch (error) {
                    root.managerMessage = "Could not verify wallpaper association.";
                }
            }
            Qt.callLater(() => {
                root.refreshWallpaperInfo();
                root.loadCatalog();
            });
        }
    }

    function editSelected() {
        const selected = selectedTheme();
        if (!selected || !selected.colors || browseMode)
            return;
        createPanelOpen = false;
        wallpaperThemeName = "";
        editorThemeName = selected.name;
        editorThemeKind = selected.kind;
        draftColors = Object.assign({}, selected.colors);
        draftChanges = ({});
        draftCopyName.text = (selected.display_name || selected.name) + " (copy)";
        editorRole = Object.keys(draftColors).sort()[0];
        colorRole.currentIndex = 0;
        themeColorPicker.setHex(draftColors[editorRole], false);
        queuePreview();
        Qt.callLater(() => themeOptions.contentY = 0);
    }

    function setDraftColor(value) {
        if (!/^#[0-9a-fA-F]{6}$/.test(value))
            return false;
        const colors = Object.assign({}, draftColors);
        const changes = Object.assign({}, draftChanges);
        colors[editorRole] = value.toLowerCase();
        changes[editorRole] = value.toLowerCase();
        draftColors = colors;
        draftChanges = changes;
        queuePreview();
        return true;
    }

    function stopTerminalPreview() {
        terminalPreviewWanted = false;
        if (nativeTerminalProcess.running)
            nativeTerminalProcess.running = false;
    }

    function toggleTerminalPreview() {
        if (terminalPreviewWanted) {
            stopTerminalPreview();
            return;
        }
        if (!draftPreview.foot || nativeTerminalProcess.running || busy)
            return;
        terminalPreviewWanted = true;
        nativeTerminalProcess.exec(["python3", engineBackend, "preview-terminal",
            JSON.stringify({foot: draftPreview.foot, borders: draftPreview.borders})]);
    }

    Process {
        id: nativeTerminalProcess
        stdinEnabled: true
        stderr: StdioCollector { id: nativeTerminalError
            onStreamFinished: {
                if (text.trim().length && root.terminalPreviewWanted)
                    root.managerMessage = text.trim();
            }
        }
        onStarted: {
            if (!root.terminalPreviewWanted) {
                running = false;
            } else if (root.draftPreview.foot) {
                write(JSON.stringify({foot: root.draftPreview.foot, borders: root.draftPreview.borders}) + "\n");
            }
        }
        onExited: (exitCode, exitStatus) => {
            if (root.terminalPreviewWanted && exitCode !== 0)
                root.managerMessage = nativeTerminalError.text.trim() || "Native terminal preview failed.";
            root.terminalPreviewWanted = false;
        }
    }

    function clearPreview(stopNative = true) {
        if (stopNative)
            stopTerminalPreview();
        ++previewRevision;
        previewTimer.stop();
        Theme.previewPalette = ({});
        draftPreview = ({});
    }

    function queuePreview() {
        ++previewRevision;
        if (pickerWindow.visible && editorThemeName.length && !busy)
            previewTimer.restart();
    }

    function requestPreview() {
        if (!pickerWindow.visible || !editorThemeName.length || busy)
            return;
        if (previewProcess.running) {
            previewTimer.restart();
            return;
        }
        requestedPreviewRevision = previewRevision;
        requestedPreviewTheme = editorThemeName;
        previewProcess.exec(["python3", engineBackend, "preview-palette",
                             editorThemeName, JSON.stringify(draftChanges), "--complete"]);
    }

    Timer {
        id: previewTimer
        interval: 90
        repeat: false
        onTriggered: root.requestPreview()
    }

    Process {
        id: previewProcess
        stdout: StdioCollector { id: previewOutput }
        stderr: StdioCollector { id: previewError }
        onExited: (exitCode, exitStatus) => {
            if (!pickerWindow.visible || root.busy
                    || root.requestedPreviewRevision !== root.previewRevision
                    || root.requestedPreviewTheme !== root.editorThemeName)
                return;
            if (exitCode !== 0) {
                root.clearPreview();
                root.managerMessage = previewError.text.trim() || "Could not render draft colors.";
                return;
            }
            try {
                const result = JSON.parse(previewOutput.text);
                if (!result || !result.palette || !result.foot || !result.borders)
                    throw new Error("Invalid preview");
                root.draftPreview = result;
                if (root.terminalPreviewWanted && nativeTerminalProcess.running)
                    nativeTerminalProcess.write(JSON.stringify({foot: result.foot, borders: result.borders}) + "\n");
                if (root.liveShellPreview)
                    Theme.previewPalette = result.palette;
            } catch (error) {
                root.clearPreview();
                root.managerMessage = "Invalid draft preview.";
            }
        }
    }

    function previewApplication(app, role, fallback) {
        const values = draftPreview.applications ? draftPreview.applications[app] : null;
        const value = values ? values[role] : "";
        return /^#[0-9a-fA-F]{6}$/.test(value) ? value : fallback;
    }

    function previewFoot(key) {
        const value = draftPreview.foot ? draftPreview.foot[key] : "";
        return /^[0-9a-fA-F]{6}$/.test(value) ? "#" + value : Theme.background;
    }

    function previewBorder(key) {
        const value = draftPreview.borders ? draftPreview.borders[key] : "";
        if (!/^[0-9a-fA-F]{8}$/.test(value))
            return Theme.muted;
        return Qt.rgba(parseInt(value.slice(0, 2), 16) / 255,
                       parseInt(value.slice(2, 4), 16) / 255,
                       parseInt(value.slice(4, 6), 16) / 255,
                       parseInt(value.slice(6, 8), 16) / 255);
    }

    function saveDraft() {
        if (Object.keys(draftChanges).length === 0) {
            editorThemeName = "";
            return;
        }
        if (editorThemeKind === "stock")
            manage("stock-edit", ["session-stock-edit", editorThemeName, JSON.stringify(draftChanges)]);
        else
            manage("library-edit", ["session-library-edit", editorThemeName, JSON.stringify(draftChanges)]);
    }

    IpcHandler {
        target: "themes"
        function toggle(): void { root.toggleFocused(); }
        function open(): void { root.openFocused(); }
        function close(): void { root.dismissTop(); }
        function status(): string {
            return JSON.stringify({installed: root.themes.length, displayed: root.displayedThemes.length,
                grid: themeGrid.count, browse: root.browseMode, loading: catalogProcess.running,
                error: root.catalogError, width: themeGrid.width, height: themeGrid.height,
                viewportHeight: gridViewport.height, optionsHeight: optionsViewport.height,
                customizationOpen: customizationMenu.visible, fontsOpen: fontsMenu.visible,
                windowHeight: pickerWindow.height, contentHeight: themeGrid.contentHeight});
        }
    }

    Process {
        id: catalogProcess
        stdout: StdioCollector { id: installedOutput }
        stderr: StdioCollector { id: installedError }
        onExited: (exitCode, exitStatus) => {
            const message = installedError.text.trim();
            if (exitCode !== 0) {
                root.catalogError = message || "Installed theme catalog failed (" + exitCode + ").";
                console.warn("Awtarchy ThemePicker:", root.catalogError);
            } else {
                try {
                    const parsed = JSON.parse(installedOutput.text);
                    if (!Array.isArray(parsed))
                        throw new Error("catalog root is not an array");
                    root.cancelThemeDrag();
                    root.themes = parsed;
                    root.catalogError = message;
                    const index = root.displayedThemes.findIndex(theme => theme.name === root.reselectName);
                    root.reselectName = "";
                    if (index >= 0)
                        root.selectIndex(index);
                    else
                        root.resetSelection();
                } catch (error) {
                    root.catalogError = "Could not read installed theme catalog: " + String(error);
                    console.warn("Awtarchy ThemePicker:", root.catalogError);
                }
            }
            if (root.catalogRefreshQueued) {
                root.catalogRefreshQueued = false;
                Qt.callLater(() => root.loadCatalog());
            }
        }
    }

    Process {
        id: activeThemeReader

        stdout: StdioCollector {
            onStreamFinished: {
                root.activeThemeName = text.trim();
                root.resetSelection();
            }
        }

        stderr: StdioCollector {}
    }

    Process {
        id: applyProcess
        stdout: StdioCollector { id: applyOutput }
        stderr: StdioCollector { id: applyError }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0) {
                root.managerMessage = applyError.text.trim() || "Theme application failed.";
                root.loadActiveTheme();
                return;
            }
            try {
                const result = JSON.parse(applyOutput.text);
                root.undoAvailable = result.undo_available === true;
                root.previousThemeName = root.undoAvailable ? String(result.previous || "") : "";
                root.activeThemeName = result.applied;
                root.managerMessage = root.applyMessage(result, false);
                root.loadCatalog();
                Qt.callLater(() => root.refreshUndoStatus());
            } catch (error) {
                root.managerMessage = "Could not verify applied theme.";
                root.loadActiveTheme();
            }
        }
    }

    Process {
        id: browseProcess
        stdout: StdioCollector { id: browseOutput }
        stderr: StdioCollector { id: browseError }
        onExited: (exitCode, exitStatus) => {
            if (exitCode === 0) {
                try {
                    const values = JSON.parse(browseOutput.text);
                    if (!Array.isArray(values))
                        throw new Error("Invalid catalog");
                    root.communityThemes = values;
                    root.managerMessage = values.length + " community themes";
                    root.resetSelection();
                } catch (error) {
                    root.managerMessage = "Could not read community themes.";
                }
            } else if (root.browseRefresh) {
                Qt.callLater(() => root.openBrowse(false));
            } else {
                root.managerMessage = browseError.text.trim() || "Community catalog unavailable.";
            }
        }
    }

    Process {
        id: preferencesProcess
        stdout: StdioCollector { id: preferencesOutput }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0) {
                root.managerMessage = "Could not read application preferences.";
                return;
            }
            try {
                root.appPreferences = JSON.parse(preferencesOutput.text);
                root.selectionMode = root.appPreferences.selection_mode;
                root.appAdapterStatus = root.appPreferences.adapter_status || [];
                if (!sizeSaveTimer.running && !sizeSaveProcess.running) {
                    root.savedManagerSize = root.appPreferences.manager_size_saved
                        ? root.appPreferences.manager_size : null;
                    root.fitManagerToScreen(pickerWindow.screen);
                }
                root.preferencesReady = true;
            } catch (error) {
                root.managerMessage = "Invalid application preferences.";
            }
        }
    }

    Process {
        id: updatesProcess
        stdout: StdioCollector { id: updatesOutput }
        stderr: StdioCollector { id: updatesError }
        onExited: (exitCode, exitStatus) => {
            if (exitCode !== 0) {
                root.managerMessage = updatesError.text.trim() || "Theme update check failed.";
                return;
            }
            try {
                const result = JSON.parse(updatesOutput.text);
                root.availableUpdates = result.available;
                const summary = result.updated.length + " updated; " + result.available.length + " available.";
                root.managerMessage = result.errors.length ? summary + " " + result.errors[0] : summary;
                root.loadCatalog();
            } catch (error) {
                root.managerMessage = "Could not read theme update results.";
            }
        }
    }

    Process {
        id: manageProcess
        stdout: StdioCollector { id: manageOutput }
        stderr: StdioCollector { id: manageError }
        onExited: (exitCode, exitStatus) => {
            if (root.actionKind === "preview-image" && root.wallpaperPickerSuspended) {
                root.wallpaperPickerSuspended = false;
                pickerWindow.visible = true;
                FlyoutManager.claimOverlay("themes");
            }
            if (exitCode !== 0) {
                root.managerMessage = manageError.text.trim() || "Theme action failed.";
                if (root.actionKind === "reorder" && root.reorderRollback !== null) {
                    root.themes = root.reorderRollback;
                    root.reorderRollback = null;
                    root.loadCatalog();
                }
                root.reselectName = "";
                Qt.callLater(() => root.refreshUndoStatus());
                return;
            }
            try {
                const result = JSON.parse(manageOutput.text);
                const kind = root.actionKind;
                if (kind === "reorder")
                    root.reorderRollback = null;
                root.managerMessage = result.cancelled ? "Selection cancelled." : "Changes saved.";
                if (kind === "undo") {
                    root.activeThemeName = result.applied;
                    root.undoAvailable = result.undo_available === true;
                    root.managerMessage = root.applyMessage(result, true);
                } else if (kind === "install") {
                    root.browseMode = false;
                    root.editorThemeName = "";
                    search.text = "";
                    urlInput.text = "";
                    root.pendingApplyName = result.id;
                    Qt.callLater(() => root.applySelectedTheme());
                } else if (kind === "selection-mode") {
                    root.selectionMode = result.selection_mode;
                    root.activeThemeName = result.active;
                    root.managerMessage = result.selection_mode === "shared" ? "Theme shared across compositor logins." : "Compositor selections are independent.";
                } else if (kind === "create" || kind === "duplicate") {
                    root.createPanelOpen = false;
                    root.managerMessage = "Personal theme created.";
                    root.pendingApplyName = result.id;
                    Qt.callLater(() => root.applySelectedTheme());
                } else if (kind === "font") {
                    Theme.refreshBarFont();
                    Theme.refreshAppearanceFonts();
                    root.managerMessage = "Font saved independently of colors. Applications may need reopening.";
                } else if (kind === "app") {
                    root.appPreferences = result;
                    root.managerMessage = "Application preference saved; applies on the next theme change.";
                } else if (kind === "update") {
                    root.availableUpdates = root.availableUpdates.filter(item => item.id !== result.id);
                    root.managerMessage = result.updated ? "Theme updated." : "Theme already current.";
                } else if (kind === "remove") {
                    root.activeThemeName = result.active;
                    if (root.previousThemeName === result.removed)
                        root.previousThemeName = "";
                } else if (kind === "stock-edit" || kind === "library-edit") {
                    root.editorThemeName = "";
                    root.activeThemeName = result.active;
                }
                if (kind !== "undo" && result.application_warnings && result.application_warnings.length)
                    root.managerMessage += "\n" + result.application_warnings.join("\n");
                root.loadCatalog();
                if (kind !== "install" && kind !== "create" && kind !== "duplicate")
                    Qt.callLater(() => root.refreshUndoStatus());
            } catch (error) {
                root.managerMessage = "Could not verify theme action.";
                if (root.actionKind === "reorder") {
                    if (root.reorderRollback !== null)
                        root.themes = root.reorderRollback;
                    root.reorderRollback = null;
                    root.loadCatalog();
                }
            }
        }
    }

    function rememberWindowSize() {
        if (!pickerWindow.visible || !preferencesReady || !sizeTrackingReady)
            return;
        const width = Math.round(pickerWindow.width);
        const height = Math.round(pickerWindow.height);
        if (width < 700 || width > 2400 || height < 500 || height > 1600)
            return;
        if (managerWidth === width && managerHeight === height)
            return;
        managerWidth = width;
        managerHeight = height;
        savedManagerSize = [width, height];
        sizeSaveTimer.restart();
    }

    FloatingWindow {
        id: pickerWindow
        visible: false
        title: "Awtarchy Theme Manager"
        color: "transparent"
        surfaceFormat.opaque: false
        implicitWidth: root.managerWidth
        implicitHeight: root.managerHeight
        minimumSize: Qt.size(700, 500)
        maximumSize: Qt.size(2400, 1600)
        onWidthChanged: root.rememberWindowSize()
        onHeightChanged: root.rememberWindowSize()
        onClosed: root.close()

        Rectangle {
            id: pickerSurface
            anchors.fill: parent
            color: Theme.popupBackground
            border.width: 1
            border.color: Theme.muted
            radius: 0
            focus: true
            Keys.priority: Keys.AfterItem
            Keys.onPressed: event => root.browserShortcut(event)

            Popup {
                id: shortcutsMenu
                parent: pickerSurface
                anchors.centerIn: parent
                modal: true
                focus: true
                closePolicy: Popup.NoAutoClose
                width: Math.min(parent.width - 24, 520)
                padding: 12
                background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
                contentItem: ColumnLayout {
                    Text {
                        Layout.fillWidth: true
                        text: "Keyboard shortcuts"
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        font.pixelSize: 18
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Tab / Shift+Tab: next / previous control\nF: search   P: URL   B: browse   I: installed\nO: Omarchy website   E: edit   W: wallpapers\nU: uninstall hovered / selected theme\nArrows: move with row/column wrapping\nShift+Arrows: reorder installed themes\nSpace: select   Enter: apply\nMenu / Shift+F10: theme actions\nEsc: dismiss top panel   ?: this help"
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        wrapMode: Text.Wrap
                        font.pixelSize: 14
                    }
                    ThemeButton { label: "Close"; onClicked: shortcutsMenu.close() }
                }
            }

            Popup {
                id: uninstallConfirmMenu
                parent: pickerSurface
                anchors.centerIn: parent
                modal: true
                focus: true
                closePolicy: Popup.NoAutoClose
                visible: root.uninstallTargetName.length > 0
                width: Math.min(parent.width - 24, 560)
                padding: 14
                background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
                onClosed: if (pickerWindow.visible) Qt.callLater(() => themeGrid.forceActiveFocus())
                Keys.onPressed: event => {
                    if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter
                            || (event.key === Qt.Key_Y && event.modifiers === Qt.NoModifier)) {
                        event.accepted = true;
                        if (!event.isAutoRepeat) root.confirmUninstall();
                    } else if (event.key === Qt.Key_N && event.modifiers === Qt.NoModifier) {
                        event.accepted = true;
                        root.cancelUninstall();
                    }
                }
                contentItem: ColumnLayout {
                    spacing: 10
                    Text {
                        Layout.fillWidth: true
                        text: "Uninstall theme"
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        font.pixelSize: 18
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Remove \"" + root.uninstallTargetName + "\"?"
                        textFormat: Text.PlainText
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        font.pixelSize: 14
                        wrapMode: Text.Wrap
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Enter/Y confirms, Esc/N cancels. If this theme is active, removal first switches to a valid fallback; sessions selected in another compositor stay protected."
                        color: Theme.muted
                        font.family: Theme.interfaceFontFamily
                        font.pixelSize: 12
                        wrapMode: Text.Wrap
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Item { Layout.fillWidth: true }
                        ThemeButton { label: "Cancel"; onClicked: root.cancelUninstall() }
                        ThemeButton { label: "Uninstall"; onClicked: root.confirmUninstall() }
                    }
                }
            }

            Popup {
                id: contextMenu
                parent: pickerSurface
                anchors.centerIn: parent
                modal: true
                focus: true
                closePolicy: Popup.NoAutoClose
                width: Math.min(parent.width - 24, 470)
                onOpened: Qt.callLater(() => contextApply.forceActiveFocus())
                padding: 12
                background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
                contentItem: ColumnLayout {
                    spacing: 6
                    Text {
                        Layout.fillWidth: true
                        text: root.contextTheme ? root.contextTheme.display_name : ""
                        textFormat: Text.PlainText
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        font.pixelSize: 18
                        elide: Text.ElideRight
                    }
                    ThemeButton { id: contextApply; label: "Apply"; Layout.fillWidth: true; onClicked: { contextMenu.close(); root.applySelectedTheme(); } }
                    ThemeButton { label: "Edit colors"; Layout.fillWidth: true; available: !!root.contextTheme && !!root.contextTheme.colors; onClicked: { contextMenu.close(); root.editSelected(); } }
                    ThemeButton {
                        label: "Reset colors"; Layout.fillWidth: true
                        available: !!root.contextTheme && !!root.contextTheme.modified
                        onClicked: {
                            const stock = root.contextTheme.kind === "stock";
                            root.contextAction(stock ? "stock-edit" : "library-edit", [stock ? "session-stock-edit" : "session-library-edit", root.contextThemeName, "{}", "--reset"]);
                        }
                    }
                    ThemedTextField { id: contextName; Layout.fillWidth: true; maximumLength: 160; placeholderText: "Local display name" }
                    RowLayout {
                        Layout.fillWidth: true
                        ThemeButton { label: "Rename"; available: contextName.text.trim().length > 0; onClicked: root.contextAction("rename", ["local-details", root.contextThemeName, "--name=" + contextName.text.trim()]) }
                        ThemeButton { label: "Reset name"; available: !!root.contextTheme && !!root.contextTheme.local_name; onClicked: root.contextAction("rename", ["local-details", root.contextThemeName, "--name="]) }
                        ThemeButton { label: "Duplicate"; available: !!root.contextTheme && !!root.contextTheme.colors && contextName.text.trim().length > 0; onClicked: root.contextAction("duplicate", ["duplicate", "--", root.contextThemeName, contextName.text.trim()]) }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        ThemeButton { label: "Choose preview…"; onClicked: root.chooseContextPreview() }
                        ThemeButton { label: "Reset preview"; available: !!root.contextTheme && root.contextTheme.local_preview; onClicked: root.contextAction("preview-reset", ["local-details", root.contextThemeName, "--preview", "reset"]) }
                    }
                    ThemeButton { label: "Theme wallpapers"; Layout.fillWidth: true; onClicked: { contextMenu.close(); root.openWallpaperAssociations(); } }
                    ThemeButton { label: "View source"; Layout.fillWidth: true; available: !!root.contextTheme && !!root.contextTheme.source; onClicked: Quickshell.execDetached(["xdg-open", root.contextTheme.source]) }
                    ThemeButton { label: "Update theme"; Layout.fillWidth: true; available: !!root.contextTheme && root.contextTheme.kind === "community"; onClicked: root.contextAction("update", ["session-update", root.contextThemeName]) }
                    ThemeButton { label: "Uninstall"; Layout.fillWidth: true; available: !!root.contextTheme && root.contextTheme.kind !== "stock"; onClicked: { contextMenu.close(); root.requestUninstall(root.contextThemeName); } }
                    ThemeButton { label: "Close"; Layout.fillWidth: true; onClicked: contextMenu.close() }
                }
            }

            Popup {
                id: fontsMenu
                parent: pickerSurface
                anchors.centerIn: parent
                modal: true
                focus: true
                closePolicy: Popup.NoAutoClose
                padding: 16
                width: Math.min(parent.width - 24, 1050)
                height: contentItem.implicitHeight + topPadding + bottomPadding
                background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
                onOpened: root.syncFontChoice()
                contentItem: ColumnLayout {
                    spacing: 12
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: "Fonts"
                            color: Theme.foreground
                            font.family: Theme.interfaceFontFamily
                            font.pixelSize: 20
                        }
                        ThemeButton { label: "Close"; onClicked: fontsMenu.close() }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Font preferences are independent of theme colors."
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        wrapMode: Text.Wrap
                    }
                    ColumnLayout {
                        id: fontControls
                        Layout.fillWidth: true
                        RowLayout {
                            Layout.fillWidth: true
                            ThemedComboBox {
                                id: fontKind
                                Layout.preferredWidth: 155
                                model: ["Bar", "Interface", "Monospace", "Terminal (Foot)"]
                                enabled: !root.busy
                                onActivated: root.syncFontChoice()
                            }
                            ThemedComboBox {
                                id: fontChoice
                                editable: true
                                Layout.fillWidth: true
                                model: root.fontChoices
                                enabled: !root.busy
                            }
                            ThemedSpinBox {
                                id: terminalSize
                                visible: fontKind.currentIndex === 3
                                from: 6
                                to: 40
                                value: 12
                                editable: true
                                enabled: !root.busy
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Item { Layout.fillWidth: true }
                            ThemeButton {
                                label: "Apply font"
                                available: root.fontChoices.includes(fontChoice.editText) && !root.busy
                                onClicked: {
                                    const family = fontChoice.editText;
                                    if (fontKind.currentIndex === 0)
                                        root.manage("font", ["set-bar-font", "--", family]);
                                    else if (fontKind.currentIndex === 3)
                                        root.manage("font", ["set-terminal-font", "--", family, String(terminalSize.value)]);
                                    else
                                        root.manage("font", ["set-generic-font", fontKind.currentIndex === 1 ? "interface" : "monospace", "--", family]);
                                }
                            }
                            ThemeButton {
                                label: "Reset font"
                                available: !root.busy
                                onClicked: {
                                    if (fontKind.currentIndex === 0)
                                        root.manage("font", ["set-bar-font", ""]);
                                    else if (fontKind.currentIndex === 3)
                                        root.manage("font", ["set-terminal-font", "", "0"]);
                                    else
                                        root.manage("font", ["set-generic-font", fontKind.currentIndex === 1 ? "interface" : "monospace", ""]);
                                }
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "12:34  Workspace 1    AaBb 012345"
                            color: Theme.foreground
                            font.family: fontChoice.editText || Theme.fontFamily
                            font.pixelSize: fontKind.currentIndex === 3 ? Math.round(terminalSize.value * 4 / 3) : 14
                        }
                        Text {
                            Layout.fillWidth: true
                            text: fontKind.currentIndex === 0 ? "Bar text only; icon glyphs remain unchanged."
                                : fontKind.currentIndex === 3 ? "New Foot windows only; reset restores the previous font list."
                                : "Generic Fontconfig preference; explicit application fonts stay unchanged. Restart applications as needed."
                            color: Theme.foreground
                            font.family: Theme.interfaceFontFamily
                            font.pixelSize: 11
                            wrapMode: Text.Wrap
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.managerMessage
                        textFormat: Text.PlainText
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        elide: Text.ElideRight
                    }
                }
            }

            Popup {
                id: customizationMenu
                parent: pickerSurface
                anchors.centerIn: parent
                modal: true
                focus: true
                closePolicy: Popup.NoAutoClose
                visible: pickerWindow.visible && !root.browseMode && (root.editorThemeName.length > 0 || root.createPanelOpen)
                padding: 12
                width: Math.min(parent.width - 24, 1150)
                height: Math.min(parent.height - 24, 850)
                background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
                onOpened: themeOptions.contentY = 0
                contentItem: ColumnLayout {
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: root.createPanelOpen ? "New theme" : "Edit theme colors"
                            color: Theme.foreground
                            font.family: Theme.interfaceFontFamily
                            font.pixelSize: 20
                        }
                        ThemeButton { label: "Close"; onClicked: { root.createPanelOpen = false; root.editorThemeName = ""; root.clearPreview(); } }
                    }
                    Item {
                        id: optionsViewport
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 120
                        Layout.preferredHeight: themeOptions.contentHeight

                        Flickable {
                            id: themeOptions
                            anchors.fill: parent
                            anchors.rightMargin: 17
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            contentWidth: width
                            contentHeight: optionsColumn.implicitHeight

                            ColumnLayout {
                                id: optionsColumn
                                width: themeOptions.width
                                spacing: 6
                                ColumnLayout {
                                    visible: !root.browseMode && root.createPanelOpen
                                    Layout.fillWidth: true
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        ThemedTextField {
                                            id: personalName
                                            Layout.fillWidth: true
                                            placeholderText: "Personal theme name"
                                            maximumLength: 160
                                        }
                                        ThemedComboBox {
                                            id: personalMode
                                            model: ["Dark", "Light"]
                                        }
                                    }
                                    InlineColorPicker {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: implicitHeight
                                        colorValue: root.newAccent
                                        onColorEdited: hex => root.newAccent = hex
                                    }
                                    Flow {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: implicitHeight
                                        spacing: 8
                                    ThemeButton {
                                        label: "Accent from wallpaper"
                                        available: !root.busy
                                        onClicked: root.chooseWallpaperAccent()
                                        tooltip: "Choose an image in Awtwall without applying it; sample a color for the new theme"
                                    }
                                    ThemeButton {
                                        label: "Create & apply"
                                        available: !root.busy && personalName.text.trim().length > 0
                                        onClicked: root.manage("create", ["create-accent"].concat(personalMode.currentIndex === 1 ? ["--light"] : []).concat(["--", personalName.text.trim(), root.newAccent]))
                                    }
                                    ThemeButton {
                                        label: "Duplicate selected"
                                        available: !root.busy && personalName.text.trim().length > 0
                                            && !!root.selectedTheme() && !!root.selectedTheme().colors
                                        onClicked: root.manage("duplicate", ["duplicate", "--", root.selectedTheme().name, personalName.text.trim()])
                                    }
                                    }
                                }

                                ColumnLayout {
                                    visible: root.editorThemeName.length > 0
                                    Layout.fillWidth: true
                                    ThemedComboBox {
                                        id: colorRole
                                        Layout.preferredWidth: 180
                                        model: Object.keys(root.draftColors).sort()
                                        onActivated: {
                                            root.editorRole = currentText;
                                            themeColorPicker.setHex(root.draftColors[currentText], false);
                                        }
                                    }
                                    InlineColorPicker {
                                        id: themeColorPicker
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: implicitHeight
                                        enabled: !root.busy
                                        onColorEdited: hex => root.setDraftColor(hex)
                                    }
                                    Flow {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: implicitHeight
                                        spacing: 8
                                    ThemeButton {
                                        label: root.liveShellPreview ? "Live shell preview: On" : "Live shell preview: Off"
                                        active: root.liveShellPreview
                                        available: !root.busy
                                        onClicked: root.liveShellPreview = !root.liveShellPreview
                                        tooltip: "Preview Quickshell colors; application colors change on Save"
                                    }
                                    ThemeButton {
                                        label: "Save colors"
                                        available: !root.busy
                                        onClicked: root.saveDraft()
                                    }
                                    ThemeButton {
                                        label: "Cancel edit"
                                        available: !root.busy
                                        onClicked: root.editorThemeName = ""
                                    }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true
                                        ThemedTextField {
                                            id: draftCopyName
                                            Layout.fillWidth: true
                                            placeholderText: "Personal copy name"
                                            maximumLength: 160
                                        }
                                        ThemeButton {
                                            label: "Save as personal"
                                            available: !root.busy && draftCopyName.text.trim().length > 0
                                            onClicked: root.manage("duplicate", ["duplicate", "--colors", JSON.stringify(root.draftChanges), "--", root.editorThemeName, draftCopyName.text.trim()])
                                        }
                                    }
                                }

                                // Exact terminal and border samples. No IPC or on-disk changes
                                // are needed to preview these roles before saving.
                                RowLayout {
                                    visible: root.editorThemeName.length > 0
                                        && !!root.draftPreview.foot
                                    Layout.fillWidth: true
                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 64
                                        color: root.previewFoot("background")
                                        border.width: 2
                                        border.color: root.previewBorder("active")
                                        ColumnLayout {
                                            anchors.fill: parent
                                            anchors.margins: 7
                                            spacing: 2
                                            Text {
                                                text: "Foot · focused window"
                                                color: root.previewFoot("foreground")
                                                font.family: Theme.monospaceFontFamily
                                                font.pixelSize: 12
                                            }
                                            Repeater {
                                                model: ["regular", "bright"]
                                                RowLayout {
                                                    required property string modelData
                                                    id: ansiRow
                                                    Layout.fillWidth: true
                                                    spacing: 2
                                                    Repeater {
                                                        model: 8
                                                        Rectangle {
                                                            required property int index
                                                            Layout.fillWidth: true
                                                            Layout.preferredHeight: 9
                                                            color: root.previewFoot(ansiRow.modelData + String(index))
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                    Rectangle {
                                        Layout.preferredWidth: 140
                                        Layout.preferredHeight: 64
                                        border.width: 2
                                        border.color: root.previewBorder("inactive")
                                        color: root.draftPreview.palette ? root.draftPreview.palette.background : Theme.background
                                        Text {
                                            anchors.centerIn: parent
                                            text: "Unfocused"
                                            color: root.draftPreview.palette ? root.draftPreview.palette.foreground : Theme.foreground
                                            font.family: Theme.textFontFamily(text)
                                            font.pixelSize: 12
                                        }
                                    }
                                    ColumnLayout {
                                        ThemeButton {
                                            label: root.terminalPreviewWanted ? "Close Foot preview" : "Open Foot preview"
                                            available: !root.busy && (root.terminalPreviewWanted || !nativeTerminalProcess.running)
                                                && !!root.draftPreview.foot
                                            onClicked: root.toggleTerminalPreview()
                                            tooltip: "Live Foot sample, with native preview-window borders on Hyprland; existing windows are untouched"
                                        }
                                        Text {
                                            text: "Desktop borders update on Save."
                                            color: Theme.foreground
                                            font.family: Theme.textFontFamily(text)
                                            font.pixelSize: 11
                                        }
                                    }
                                }

                                // Native palette samples are data-only, not running applications.
                                RowLayout {
                                    visible: root.editorThemeName.length > 0
                                        && !!root.draftPreview.applications
                                    Layout.fillWidth: true
                                    Repeater {
                                        model: ["speedcrunch", "btop"]
                                        Rectangle {
                                            required property string modelData
                                            id: sample
                                            readonly property var colors: root.draftPreview.applications
                                                ? root.draftPreview.applications[modelData] : null
                                            visible: !!colors
                                            Layout.fillWidth: true
                                            Layout.preferredHeight: visible ? 52 : 0
                                            color: root.previewApplication(modelData,
                                                modelData === "btop" ? "main_bg" : "background", Theme.background)
                                            border.width: 1
                                            border.color: Theme.muted
                                            ColumnLayout {
                                                anchors.fill: parent
                                                anchors.margins: 6
                                                spacing: 1
                                                Text {
                                                    Layout.fillWidth: true
                                                    text: sample.modelData === "btop" ? "Btop palette" : "SpeedCrunch palette"
                                                    color: root.previewApplication(sample.modelData,
                                                        sample.modelData === "btop" ? "title" : "primary", Theme.foreground)
                                                    font.family: Theme.interfaceFontFamily
                                                    font.pixelSize: 11
                                                }
                                                RowLayout {
                                                    visible: !!sample.colors && !sample.colors.error
                                                    Layout.fillWidth: true
                                                    Text {
                                                        text: sample.modelData === "btop" ? "CPU  42%" : "12 × 3 = 36"
                                                        color: root.previewApplication(sample.modelData,
                                                            sample.modelData === "btop" ? "main_fg" : "number", Theme.foreground)
                                                        font.family: Theme.monospaceFontFamily
                                                        font.pixelSize: 12
                                                    }
                                                    Repeater {
                                                        model: sample.modelData === "btop"
                                                            ? ["cpu_start", "cpu_mid", "cpu_end"] : ["function", "operator", "result"]
                                                        Rectangle {
                                                            required property string modelData
                                                            Layout.fillWidth: true
                                                            Layout.preferredHeight: 9
                                                            color: root.previewApplication(sample.modelData, modelData, Theme.muted)
                                                        }
                                                    }
                                                }
                                                Text {
                                                    visible: !!sample.colors && !!sample.colors.error
                                                    Layout.fillWidth: true
                                                    text: "Local palette mapping invalid"
                                                    color: Theme.urgent
                                                    font.family: Theme.interfaceFontFamily
                                                    font.pixelSize: 11
                                                }
                                            }
                                        }
                                    }
                                }


                            }
                        }
                        ListScrollBar {
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            anchors.right: parent.right
                            flickable: themeOptions
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.managerMessage
                        textFormat: Text.PlainText
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        elide: Text.ElideRight
                    }
                }
            }

            Popup {
                id: appColorsMenu
                parent: pickerSurface
                anchors.centerIn: parent
                modal: true
                focus: true
                closePolicy: Popup.NoAutoClose
                padding: 12
                width: Math.min(parent.width - 24, 580)
                height: contentItem.implicitHeight + topPadding + bottomPadding
                background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
                contentItem: ColumnLayout {
                    spacing: 10
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: "Application colors"
                            color: Theme.foreground
                            font.family: Theme.interfaceFontFamily
                            font.pixelSize: 17
                        }
                        ThemeButton { label: "Close"; onClicked: appColorsMenu.close() }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: "Choose which applications follow theme changes. Disabled applications retain their own colors."
                        color: Theme.muted
                        font.family: Theme.interfaceFontFamily
                        wrapMode: Text.Wrap
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: 8
                        rowSpacing: 8
                        ThemeButton {
                            Layout.fillWidth: true
                            label: root.appPreferences.foot ? "Foot: On" : "Foot: Off"
                            active: root.appPreferences.foot
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "foot", String(!root.appPreferences.foot)])
                            tooltip: "When off, leave the terminal's colors unchanged"
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: root.appPreferences.micro ? "Micro: On" : "Micro: Off"
                            active: root.appPreferences.micro
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "micro", String(!root.appPreferences.micro)])
                            tooltip: "When off, leave the editor's colorscheme unchanged"
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: root.appPreferences.gtk3 ? "GTK 3: On" : "GTK 3: Off"
                            active: root.appPreferences.gtk3
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "gtk3", String(!root.appPreferences.gtk3)])
                            tooltip: "GTK 3 applications share this toolkit palette; existing applications may need reopening"
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: root.appPreferences.gtk4 ? "GTK 4: On" : "GTK 4: Off"
                            active: root.appPreferences.gtk4
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "gtk4", String(!root.appPreferences.gtk4)])
                            tooltip: "GTK 4 applications share this toolkit palette; existing applications may need reopening"
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: root.appPreferences.qt5 ? "Qt 5: On" : "Qt 5: Off"
                            active: root.appPreferences.qt5
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "qt5", String(!root.appPreferences.qt5)])
                            tooltip: "Qt 5 applications share this toolkit palette; existing applications may need reopening"
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: root.appPreferences.qt6 ? "Qt 6: On" : "Qt 6: Off"
                            active: root.appPreferences.qt6
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "qt6", String(!root.appPreferences.qt6)])
                            tooltip: "Qt 6 applications share this toolkit palette; existing applications may need reopening"
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: "SpeedCrunch: " + (root.appPreferences.speedcrunch ? "On" : "Off")
                                + (root.adapterDetected("speedcrunch") ? "" : " (not detected)")
                            active: root.appPreferences.speedcrunch
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "speedcrunch", String(!root.appPreferences.speedcrunch)])
                            tooltip: "Native calculation palette; reopen or reselect its scheme. Shared Qt colors are controlled separately."
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: "Btop: " + (root.appPreferences.btop ? "On" : "Off")
                                + (root.adapterDetected("btop") ? "" : " (not detected)")
                            active: root.appPreferences.btop
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "btop", String(!root.appPreferences.btop)])
                            tooltip: "Native Btop palette; reopen after changes. Transparent background still inherits terminal colors."
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: "Vim: " + (root.appPreferences.vim ? "On" : "Off")
                                + (root.adapterDetected("vim") ? "" : " (not detected)")
                            active: root.appPreferences.vim
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "vim", String(!root.appPreferences.vim)])
                            tooltip: "Existing Vim configuration only; generated native scheme. Reopen Vim."
                        }
                        ThemeButton {
                            Layout.fillWidth: true
                            label: "Neovim: " + (root.appPreferences.nvim ? "On" : "Off")
                                + (root.adapterDetected("nvim") ? "" : " (not detected)")
                            active: root.appPreferences.nvim
                            available: root.preferencesReady && !root.busy
                            onClicked: root.manage("app", ["set-app", "nvim", String(!root.appPreferences.nvim)])
                            tooltip: "Existing unambiguous Neovim configuration only; generated native scheme. Reopen Neovim."
                        }
                    }
                }
            }

            Popup {
                id: themeWallpaperMenu
                parent: pickerSurface
                anchors.centerIn: parent
                modal: true
                focus: true
                closePolicy: Popup.NoAutoClose
                visible: pickerWindow.visible && root.wallpaperThemeName.length > 0
                onOpened: Qt.callLater(() => wallpaperGrid.forceActiveFocus())
                padding: 12
                width: Math.min(parent.width - 24, 1100)
                height: Math.min(parent.height - 24, 720)
                background: Rectangle { color: Theme.popupBackground; border.color: Theme.muted }
                contentItem: ColumnLayout {
                    spacing: 8
                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: "Wallpapers · " + root.wallpaperThemeLabel
                            textFormat: Text.PlainText
                            color: Theme.foreground
                            font.family: Theme.interfaceFontFamily
                            font.pixelSize: 17
                            elide: Text.ElideRight
                        }
                        ThemedComboBox {
                            id: wallpaperOutput
                            Layout.preferredWidth: 155
                            model: root.wallpaperOutputs.map(row => row.output + (row.connected ? "" : " (offline)"))
                            enabled: !root.busy
                            onActivated: {
                                root.wallpaperOutputTouched = true;
                                root.wallpaperOutputName = root.wallpaperOutputs[currentIndex].output;
                            }
                        }
                        ThemeButton {
                            label: "Close"
                            onClicked: root.wallpaperThemeName = ""
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.wallpaperInfoError || (root.wallpaperRow && root.wallpaperRow.connected
                            ? (root.wallpaperAssociation ? "Selected: " + root.wallpaperAssociation.path.split("/").pop()
                                : "No wallpaper selected for this theme and monitor.")
                            : "Choose a connected monitor.")
                        textFormat: Text.PlainText
                        color: root.wallpaperInfoError ? Theme.critical : Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        elide: Text.ElideRight
                    }
                    Item {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 100
                        Layout.preferredHeight: 360
                        GridView {
                            id: wallpaperGrid
                            anchors.fill: parent
                            anchors.rightMargin: 17
                            clip: true
                            cellWidth: width / Math.max(1, Math.floor(width / 230))
                            cellHeight: 155
                            model: root.wallpaperAssets
                            activeFocusOnTab: true
                            keyNavigationEnabled: false
                            property int columnCount: Math.max(1, Math.floor(width / 230))
                            Keys.onPressed: event => {
                                const dx = event.key === Qt.Key_Left ? -1 : event.key === Qt.Key_Right ? 1 : 0;
                                const dy = event.key === Qt.Key_Up ? -1 : event.key === Qt.Key_Down ? 1 : 0;
                                if (dx || dy) {
                                    currentIndex = root.gridNeighbor(currentIndex, count, columnCount, dx, dy);
                                    positionViewAtIndex(currentIndex, GridView.Contain);
                                    event.accepted = true;
                                } else if (currentIndex >= 0 && currentIndex < count &&
                                        (event.key === Qt.Key_Space || event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) {
                                    event.accepted = true;
                                    if (!event.isAutoRepeat)
                                        root.queueWallpaperAsset(root.wallpaperAssets[currentIndex].id, event.key !== Qt.Key_Space);
                                }
                            }
                            delegate: Item {
                                id: wallpaperCard
                                required property var modelData
                                required property int index
                                readonly property var asset: modelData
                                width: wallpaperGrid.cellWidth
                                height: wallpaperGrid.cellHeight
                                Rectangle {
                                    anchors.fill: parent
                                    anchors.margins: 4
                                    color: Theme.active
                                    readonly property bool selected: root.selectedWallpaperAsset === wallpaperCard.asset.id ||
                                        (root.wallpaperAssociation && root.wallpaperAssociation.path === wallpaperCard.asset.path)
                                    border.width: selected || wallpaperGrid.currentIndex === wallpaperCard.index ? 2 : 1
                                    border.color: selected ? Theme.charging : wallpaperGrid.currentIndex === wallpaperCard.index ? Theme.focus : Theme.muted
                                    Image {
                                        anchors.fill: parent
                                        anchors.margins: 5
                                        anchors.bottomMargin: 26
                                        source: wallpaperCard.asset.thumbnail_uri || wallpaperCard.asset.uri
                                        sourceSize.width: 500
                                        asynchronous: true
                                        fillMode: Image.PreserveAspectFit
                                    }
                                    Text {
                                        anchors.left: parent.left
                                        anchors.right: parent.right
                                        anchors.bottom: parent.bottom
                                        anchors.margins: 5
                                        text: wallpaperCard.asset.name
                                        textFormat: Text.PlainText
                                        color: Theme.foreground
                                        font.family: Theme.interfaceFontFamily
                                        elide: Text.ElideRight
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        enabled: !!root.wallpaperRow && root.wallpaperRow.connected
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: {
                                            wallpaperGrid.currentIndex = wallpaperCard.index;
                                            wallpaperGrid.forceActiveFocus();
                                            root.queueWallpaperAsset(wallpaperCard.asset.id, false);
                                        }
                                        onDoubleClicked: root.queueWallpaperAsset(wallpaperCard.asset.id, true)
                                    }
                                }
                            }
                        }
                        ListScrollBar {
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            anchors.right: parent.right
                            flickable: wallpaperGrid
                        }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.wallpaperAssetMessage
                        textFormat: Text.PlainText
                        color: Theme.muted
                        font.family: Theme.interfaceFontFamily
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        ThemeButton {
                            label: "Remember current"
                            available: !root.busy && !!root.wallpaperRow && root.wallpaperRow.connected && !!root.wallpaperRow.path
                            onClicked: root.changeWallpaperAssociation("remember-only")
                        }
                        ThemeButton {
                            label: "Choose local…"
                            available: !root.busy && !!root.wallpaperRow && root.wallpaperRow.connected
                            onClicked: root.changeWallpaperAssociation("choose-only")
                        }
                        ThemeButton {
                            label: "Export image"
                            available: !root.busy && wallpaperGrid.currentIndex >= 0 && wallpaperGrid.currentIndex < root.wallpaperAssets.length && !!root.wallpaperOutputName
                            onClicked: root.changeWallpaperAssociation("export-asset", root.wallpaperAssets[wallpaperGrid.currentIndex].id)
                            tooltip: "Copy the bundled image to Awtwall's configured wallpaper folder without overwriting a file."
                        }
                        ThemeButton {
                            label: "Refresh"
                            available: !wallpaperAssetsProcess.running && !root.busy
                            onClicked: { root.refreshWallpaperInfo(); root.refreshWallpaperAssets(); }
                        }
                        Item { Layout.fillWidth: true }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        ThemeButton {
                            label: root.wallpaperAssociation && root.wallpaperAssociation.enabled ? "Change with theme: On" : "Change with theme: Off"
                            active: !!root.wallpaperAssociation && root.wallpaperAssociation.enabled
                            available: !root.busy && !!root.wallpaperAssociation
                            onClicked: root.changeWallpaperAssociation(root.wallpaperAssociation.enabled ? "disable" : "enable")
                            tooltip: "Off by default; only enabled associations change wallpaper when applying a theme."
                        }
                        ThemeButton {
                            label: "Apply now"
                            available: !root.busy && !!root.wallpaperAssociation && !!root.wallpaperRow && root.wallpaperRow.connected
                            onClicked: root.changeWallpaperAssociation("apply-now")
                            tooltip: "Apply the selected wallpaper without changing the automatic switch setting."
                        }
                        ThemeButton {
                            label: "Remove association"
                            available: !root.busy && !!root.wallpaperAssociation
                            onClicked: root.changeWallpaperAssociation("remove")
                        }
                        Item { Layout.fillWidth: true }
                    }
                    Text {
                        Layout.fillWidth: true
                        text: root.managerMessage
                        textFormat: Text.PlainText
                        color: Theme.foreground
                        font.family: Theme.interfaceFontFamily
                        maximumLineCount: 2
                        wrapMode: Text.Wrap
                        elide: Text.ElideRight
                    }
                }
            }

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 12
                spacing: 10

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 42
                    spacing: 12

                    Text {
                        text: "Themes"
                        color: Theme.foreground
                        font.family: Theme.textFontFamily(text)
                        font.pixelSize: 20
                        font.weight: Font.DemiBold
                    }

                    Rectangle {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 160
                        Layout.preferredHeight: 36
                        color: Theme.active
                        border.width: 1
                        border.color: search.activeFocus ? Theme.foreground : Theme.muted
                        radius: 0
                        Text {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            text: "Search themes…"
                            color: Theme.muted
                            font.family: Theme.textFontFamily(text)
                            font.pixelSize: 14
                            verticalAlignment: Text.AlignVCenter
                            visible: search.text.length === 0
                        }

                        TextInput {
                            id: search
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            color: Theme.foreground
                            selectionColor: Theme.focus
                            selectedTextColor: Theme.foreground
                            font.family: Theme.textFontFamily(text)
                            font.pixelSize: 14
                            verticalAlignment: TextInput.AlignVCenter
                            clip: true

                            activeFocusOnTab: true
                            Keys.onPressed: event => {
                                if (event.key === Qt.Key_Down && event.modifiers === Qt.NoModifier) {
                                    themeGrid.forceActiveFocus();
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                    if (!event.isAutoRepeat)
                                        root.applySelectedTheme();
                                    event.accepted = true;
                                }
                            }

                            onTextChanged: root.resetSelection()
                        }
                    }

                    Text {
                        Layout.preferredWidth: 220
                        Layout.alignment: Qt.AlignVCenter
                        text: root.activeThemeName.length > 0 ? "Active theme: " + root.activeDisplayName : "Active theme: Unknown"
                        textFormat: Text.PlainText
                        color: Theme.muted
                        font.family: Theme.textFontFamily(text)
                        font.pixelSize: 12
                        font.weight: Font.Medium
                        horizontalAlignment: Text.AlignRight
                        elide: Text.ElideRight
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    ThemeButton {
                        label: "Installed"
                        active: !root.browseMode
                        available: !root.busy
                        onClicked: root.showInstalled()
                    }
                    ThemeButton {
                        label: "Browse Omarchy"
                        active: root.browseMode
                        available: !root.busy
                        onClicked: root.openBrowse(root.communityThemes.length === 0)
                    }
                    ThemeButton {
                        label: "Refresh"
                        available: root.browseMode && !browseProcess.running && !root.busy
                        onClicked: root.openBrowse(true)
                    }
                    ThemeButton {
                        label: "Open Omarchy website"
                        onClicked: Quickshell.execDetached(["xdg-open", "https://themes.omarchy.org/"])
                    }
                    Item { Layout.fillWidth: true }
                    ThemeButton {
                        label: "Check updates"
                        available: !root.busy
                        onClicked: root.checkUpdates(true)
                    }
                    ThemeButton {
                        label: "Undo"
                        available: root.undoAvailable && !root.busy && !undoStatusProcess.running
                        onClicked: root.undoSelection()
                        tooltip: "Restore the previous theme and its recorded wallpaper selections"
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    ThemedTextField {
                        id: urlInput
                        Layout.fillWidth: true
                        placeholderText: "Paste GitHub theme repository URL"
                        enabled: !root.busy
                        onAccepted: if (text.trim().length) root.manage("install", ["install-url", text.trim()])
                    }
                    ThemeButton {
                        label: "Install & apply"
                        horizontalPadding: 24
                        Layout.minimumWidth: implicitWidth
                        available: urlInput.text.trim().length > 0 && !root.busy
                        onClicked: root.manage("install", ["install-url", urlInput.text.trim()])
                    }
                }


                RowLayout {
                    visible: !root.browseMode
                    Layout.fillWidth: true
                    Item { Layout.fillWidth: true }
                    ThemeButton {
                        label: root.selectionMode === "shared" ? "Themes: Shared" : "Themes: Independent"
                        available: root.preferencesReady && !root.busy && root.activeThemeName.length > 0
                        onClicked: root.manage("selection-mode", ["selection-mode", root.selectionMode === "shared" ? "independent" : "shared"])
                        tooltip: "Shared uses the current theme at future logins on all compositors; independent preserves separate selections"
                    }
                    ThemeButton {
                        label: "Fonts"
                        available: !root.busy
                        onClicked: fontsMenu.open()
                    }
                    ThemeButton {
                        label: "Application colors"
                        onClicked: appColorsMenu.open()
                    }
                    ThemeButton {
                        label: "New theme"
                        active: root.createPanelOpen
                        available: !root.busy
                        onClicked: {
                            root.createPanelOpen = !root.createPanelOpen;
                            root.wallpaperThemeName = "";
                            root.editorThemeName = "";
                        }
                    }
                    ThemeButton {
                        label: "Wallpaper"
                        available: !root.busy
                        onClicked: {
                            root.close();
                            Quickshell.execDetached(["foot", "--app-id", "wallpicker", "bash", root.configHome + "/awtarchy/scripts/awtwall.sh", "--resume"]);
                        }
                        tooltip: "Open Awtwall separately; themes leave wallpapers unchanged unless explicitly associated"
                    }
                    ThemeButton {
                        label: "Theme wallpapers"
                        active: root.wallpaperThemeName.length > 0
                        available: !!root.selectedTheme() && !root.busy
                        onClicked: root.openWallpaperAssociations()
                        tooltip: "Preview the selected theme's wallpapers and optionally associate one with a monitor"
                    }

                }


                // A GridView has no useful implicit height. The anchored
                // viewport owns vertical layout allocation, not its scrollbar.
                Item {
                    id: gridViewport
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: 120
                    Layout.preferredHeight: 2 * themeGrid.cellHeight

                    GridView {
                        id: themeGrid
                        anchors.fill: parent
                        anchors.rightMargin: 17
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        cacheBuffer: root.draggedThemeName.length
                            ? Math.max(500, Math.abs(contentY - root.dragSourceContentY) + cellHeight * 2)
                            : 500
                        property int columnCount: Math.max(1, Math.floor(width / 245))
                        cellWidth: width / columnCount
                        cellHeight: 190
                        currentIndex: root.selectedIndex
                        activeFocusOnTab: true
                        keyNavigationEnabled: false
                        Keys.onPressed: event => root.navigateGrid(event)

                        model: root.displayedThemes

                        delegate: Item {
                            id: card
                            required property var modelData
                            required property int index
                            readonly property var theme: modelData
                            readonly property var palette: theme.palette || ({})
                            readonly property bool selected: index === root.selectedIndex
                            readonly property bool activeTheme: String(theme.name || "") === root.activeThemeName

                            width: themeGrid.cellWidth
                            height: themeGrid.cellHeight
                            z: root.draggedThemeName === card.theme.name ? 10 : 0
                            readonly property point visualOffset: root.dragOffset(index)
                            readonly property bool followPointer: root.draggedThemeName === card.theme.name && !root.dragSettling

                            Rectangle {
                                transform: Translate {
                                    x: card.visualOffset.x
                                    y: card.visualOffset.y
                                    Behavior on x {
                                        enabled: !card.followPointer && root.draggedThemeName.length > 0
                                        NumberAnimation { duration: 170; easing.type: Easing.OutCubic }
                                    }
                                    Behavior on y {
                                        enabled: !card.followPointer && root.draggedThemeName.length > 0
                                        NumberAnimation { duration: 170; easing.type: Easing.OutCubic }
                                    }
                                }
                                anchors.fill: parent
                                anchors.margins: 6
                                color: card.selected ? Theme.focus
                                    : (cardMouse.containsMouse ? Theme.hover : Theme.active)
                                opacity: root.draggedThemeName === card.theme.name ? 0.92 : 1
                                border.width: card.selected || root.dragTargetName === card.theme.name ? 2 : 1
                                border.color: root.dragTargetName === card.theme.name ? Theme.charging : (card.selected ? Theme.foreground : Theme.muted)
                                radius: 0
                                ColumnLayout {
                                    anchors.fill: parent
                                    anchors.margins: 7
                                    spacing: 6

                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        color: card.palette.background
                                        border.width: 1
                                        border.color: card.palette.focus
                                        radius: 0
                                        clip: true

                                        Rectangle {
                                            anchors.top: parent.top
                                            anchors.left: parent.left
                                            anchors.right: parent.right
                                            height: 24
                                            color: card.palette.active

                                            RowLayout {
                                                anchors.fill: parent
                                                anchors.leftMargin: 7
                                                anchors.rightMargin: 7
                                                spacing: 5

                                                Repeater {
                                                    model: ["1", "2", "3"]
                                                    Text {
                                                        required property string modelData
                                                        text: modelData
                                                        color: card.palette.foreground
                                                        font.family: Theme.textFontFamily(text)
                                                        font.pixelSize: 10
                                                        font.weight: Font.Bold
                                                    }
                                                }

                                                Item { Layout.fillWidth: true }

                                                Text {
                                                    text: "Awtarchy"
                                                    color: card.palette.foreground
                                                    font.family: Theme.textFontFamily(text)
                                                    font.pixelSize: 9
                                                    font.weight: Font.Medium
                                                }
                                            }
                                        }

                                        Rectangle {
                                            x: 12
                                            y: 38
                                            width: Math.max(54, parent.width * 0.42)
                                            height: Math.max(42, parent.height - 52)
                                            color: card.palette.active
                                            border.width: 2
                                            border.color: card.palette.focus
                                            radius: 0
                                            Rectangle {
                                                anchors.left: parent.left
                                                anchors.right: parent.right
                                                anchors.top: parent.top
                                                height: 13
                                                color: card.palette.focus
                                            }
                                        }

                                        Rectangle {
                                            x: Math.max(74, parent.width * 0.48)
                                            y: 48
                                            width: Math.max(48, parent.width * 0.38)
                                            height: Math.max(34, parent.height - 64)
                                            color: card.palette.hover
                                            border.width: 1
                                            border.color: card.palette.muted
                                            radius: 0
                                        }
                                        Image {
                                            anchors.fill: parent
                                            source: String(card.theme.preview || "")
                                            asynchronous: true
                                            cache: true
                                            fillMode: Image.PreserveAspectCrop
                                            visible: status === Image.Ready
                                        }
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 5

                                        Repeater {
                                            model: [
                                                card.palette.foreground,
                                                card.palette.focus,
                                                card.palette.urgent,
                                                card.palette.charging,
                                                card.palette.muted
                                            ]

                                            Rectangle {
                                                required property color modelData
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: 8
                                                color: modelData
                                                radius: 0
                                            }
                                        }
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: 6

                                        Text {
                                            Layout.fillWidth: true
                                            text: String(card.theme.display_name || card.theme.name || "Theme")
                                            textFormat: Text.PlainText
                                            color: Theme.foreground
                                            font.family: Theme.textFontFamily(text)
                                            font.pixelSize: 13
                                            font.weight: Font.DemiBold
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            visible: Number(card.theme.wallpaper_count || 0) > 0
                                            text: Number(card.theme.wallpaper_enabled || 0) > 0 ? "W+" : "W"
                                            color: Number(card.theme.wallpaper_enabled || 0) > 0 ? Theme.charging : Theme.foreground
                                            font.family: Theme.interfaceFontFamily
                                            font.pixelSize: 12
                                        }
                                        Rectangle {
                                            visible: card.activeTheme
                                            Layout.preferredWidth: 48
                                            Layout.preferredHeight: 20
                                            color: Theme.charging
                                            radius: 0
                                            Text {
                                                anchors.centerIn: parent
                                                text: "Active"
                                                color: Theme.dark
                                                font.family: Theme.textFontFamily(text)
                                                font.pixelSize: 10
                                                font.weight: Font.Bold
                                            }
                                        }
                                    }
                                }

                            }
                            // Keep the input surface stationary while its visual follows the mouse.
                            MouseArea {
                                    id: cardMouse
                                    anchors.fill: parent
                                    anchors.margins: 6
                                    hoverEnabled: true
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    pressAndHoldInterval: 350
                                    property bool held: false
                                    preventStealing: root.canReorder || held
                                    cursorShape: held ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                                    onEntered: root.hoveredThemeName = card.theme.name
                                    onExited: if (root.hoveredThemeName === card.theme.name)
                                        root.hoveredThemeName = ""
                                    onPressed: {
                                        held = false;
                                        themeGrid.forceActiveFocus();
                                    }
                                    onPressAndHold: mouse => {
                                        if (mouse.button !== Qt.LeftButton)
                                            return;
                                        held = root.beginThemeDrag(card.theme.name,
                                            mapToItem(themeGrid, mouse.x, mouse.y));
                                        mouse.accepted = held;
                                    }
                                    onPositionChanged: mouse => {
                                        if (pressed && held && root.draggedThemeName === card.theme.name)
                                            root.updateThemeDrag(mapToItem(themeGrid, mouse.x, mouse.y));
                                    }
                                    onReleased: mouse => {
                                        if (held && root.draggedThemeName === card.theme.name)
                                            root.finishThemeDrag(mapToItem(themeGrid, mouse.x, mouse.y));
                                    }
                                    onCanceled: {
                                        if (root.draggedThemeName === card.theme.name)
                                            root.cancelThemeDrag();
                                        held = false;
                                    }
                                    onClicked: mouse => {
                                        if (mouse.button === Qt.RightButton) {
                                            root.openThemeContext(card.index);
                                            return;
                                        }
                                        // Never apply a palette after a reorder gesture.
                                        if (!held && !root.draggedThemeName.length)
                                            root.activateThemeCard(card.index);
                                    }
                            }
                        }

                        onWidthChanged: Qt.callLater(() => {
                            root.cancelThemeDrag();
                            if (root.selectedIndex >= 0)
                                positionViewAtIndex(root.selectedIndex, GridView.Contain);
                        })
                    }

                    ListScrollBar {
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        flickable: themeGrid
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    readonly property var selected: root.selectedTheme()
                    ThemeButton {
                        label: "View source"
                        available: parent.selected !== null && !!parent.selected.source
                        onClicked: Quickshell.execDetached(["xdg-open", parent.selected.source])
                    }
                    ThemeButton {
                        label: parent.selected && root.availableUpdates.some(item => item.id === parent.selected.name)
                            ? "Update available" : "Update theme"
                        available: !root.browseMode && !!parent.selected && parent.selected.kind === "community" && !root.busy
                        onClicked: root.manage("update", ["session-update", parent.selected.name])
                        tooltip: "Update this theme without discarding personal color overrides"
                    }
                    ThemeButton {
                        label: "Edit colors"
                        available: !root.browseMode && !!parent.selected && !!parent.selected.colors && !root.busy
                        onClicked: root.editSelected()
                    }
                    ThemeButton {
                        label: "Reset colors"
                        available: !root.browseMode && !!parent.selected && (parent.selected.kind === "stock" || parent.selected.kind === "community") && !!parent.selected.modified && !root.busy
                        onClicked: {
                            const stock = parent.selected.kind === "stock";
                            root.manage(stock ? "stock-edit" : "library-edit",
                                [stock ? "session-stock-edit" : "session-library-edit", parent.selected.name, "{}", "--reset"]);
                        }
                        tooltip: "Restore this theme's original colors"
                    }
                    ThemeButton {
                        label: "Uninstall"
                        available: !root.browseMode && !!parent.selected && parent.selected.kind !== "stock" && !!parent.selected.colors && !root.busy
                        onClicked: root.requestUninstall(parent.selected.name)
                        tooltip: "Uninstall; switch to the previous valid theme first if active"
                    }
                    Item { Layout.fillWidth: true }
                }


                Text {
                    Layout.fillWidth: true
                    visible: root.managerMessage.length > 0
                    text: root.managerMessage
                    textFormat: Text.PlainText
                    color: Theme.foreground
                    font.family: Theme.textFontFamily(text)
                    font.pixelSize: 12
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    MouseArea {
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.NoButton
                        ToolTip.visible: containsMouse && parent.truncated
                        ToolTip.text: root.managerMessage
                    }
                }

                Text {
                    Layout.fillWidth: true
                    visible: root.catalogError.length > 0 || root.displayedThemes.length === 0
                    text: root.catalogError.length > 0
                        ? root.catalogError
                        : ((root.browseMode ? browseProcess.running : catalogProcess.running)
                            ? "Loading themes…"
                            : (search.text.trim().length ? "No themes match this search."
                                : (root.browseMode ? "No community themes available." : "No installed themes returned.")))
                    color: root.catalogError.length > 0 ? Theme.critical : Theme.muted
                    font.family: Theme.textFontFamily(text)
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 1
                    color: Theme.muted
                    opacity: 0.6
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 46
                    spacing: 10

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        readonly property var selected: root.selectedTheme()

                        Text {
                            Layout.fillWidth: true
                            text: parent.selected
                                ? String(parent.selected.display_name || parent.selected.name || "Theme")
                                : "No theme selected"
                            textFormat: Text.PlainText
                            color: Theme.foreground
                            font.family: Theme.textFontFamily(text)
                            font.pixelSize: 14
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                        }

                        Text {
                            Layout.fillWidth: true
                            text: root.browseMode
                                ? "F Search · P URL · I Installed · O Website · U Uninstall"
                                : "F Search · B Browse · E Edit · W Wallpapers · Shift+Arrows Reorder · U Uninstall"
                            color: Theme.muted
                            font.family: Theme.textFontFamily(text)
                            font.pixelSize: 11
                            elide: Text.ElideRight
                        }
                    }

                    ThemeButton {
                        label: "?"
                        tooltip: "Keyboard shortcuts"
                        onClicked: shortcutsMenu.open()
                    }

                    Rectangle {
                        Layout.preferredWidth: 86
                        Layout.preferredHeight: 34
                        activeFocusOnTab: true
                        Keys.onPressed: event => {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                                event.accepted = true;
                                if (!event.isAutoRepeat) root.close();
                            }
                        }
                        color: cancelMouse.containsMouse ? Theme.hover : Theme.active
                        border.width: 1
                        border.color: activeFocus ? Theme.foreground : Theme.muted
                        radius: 0
                        Text {
                            anchors.centerIn: parent
                            text: "Cancel"
                            color: Theme.foreground
                            font.family: Theme.textFontFamily(text)
                            font.pixelSize: 13
                            font.weight: Font.Medium
                        }

                        MouseArea {
                            id: cancelMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onClicked: root.close()
                        }
                    }

                    Rectangle {
                        Layout.minimumWidth: applyLabel.implicitWidth + 24
                        Layout.preferredWidth: Math.max(116, applyLabel.implicitWidth + 24)
                        Layout.preferredHeight: Math.max(34, applyLabel.implicitHeight + 12)
                        activeFocusOnTab: !!root.selectedTheme() && !root.busy
                        Keys.onPressed: event => {
                            if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
                                event.accepted = true;
                                if (!event.isAutoRepeat) root.applySelectedTheme();
                            }
                        }
                        color: applyMouse.containsMouse || activeFocus ? Theme.focus : Theme.active
                        border.width: 1
                        border.color: root.selectedTheme() ? Theme.foreground : Theme.muted
                        radius: 0
                        opacity: root.selectedTheme() ? 1 : 0.55

                        Text {
                            id: applyLabel
                            anchors.centerIn: parent
                            text: root.browseMode ? "Install & apply" : "Apply Theme"
                            color: Theme.foreground
                            font.family: Theme.textFontFamily(text)
                            font.pixelSize: 13
                            font.weight: Font.DemiBold
                        }

                        MouseArea {
                            id: applyMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            enabled: root.selectedTheme() !== null && !root.busy
                            onClicked: root.applySelectedTheme()
                        }
                    }
                }
            }
        }

        onVisibleChanged: {
            if (visible && !root.createPanelOpen && !root.editorThemeName.length && !root.wallpaperThemeName.length)
                Qt.callLater(() => themeGrid.forceActiveFocus());
            else if (!visible && !root.wallpaperPickerSuspended) {
                root.cancelThemeDrag();
                root.editorThemeName = "";
                root.createPanelOpen = false;
                root.clearPreview();
            }
        }
    }
}
