pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    readonly property string themePath: (Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")) + "/quickshell/awtarchy/theme.json"

    FileView {
        id: themeFile
        path: root.themePath
        watchChanges: true
        blockLoading: true
        printErrors: false
        onFileChanged: reload()
    }

    function data() {
        const text = themeFile.text();
        if (!text || text.length === 0)
            return ({});

        try {
            return JSON.parse(text);
        } catch (error) {
            console.warn("Awtarchy Quickshell: invalid theme.json:", error);
            return ({});
        }
    }

    // The editor owns this transient overlay. It is never written to theme.json.
    property var previewPalette: ({})

    function value(name, fallback) {
        const preview = previewPalette[name];
        if (typeof preview === "string" && /^#[0-9a-fA-F]{6}$/.test(preview))
            return preview;
        const theme = data();
        return theme[name] || fallback;
    }

    readonly property color background: value("background", "#353535")
    readonly property color hover: value("hover", "#404040")
    readonly property color focus: value("focus", "#4a4a4a")
    readonly property color active: value("active", "#2b2b2b")
    readonly property color urgent: value("urgent", "#ff5555")
    readonly property color charging: value("charging", "#6a9955")
    readonly property color critical: value("critical", "#ff5555")
    readonly property color foreground: value("foreground", "#d0d0d0")
    readonly property color dark: value("dark", "#1a1a1a")
    readonly property color muted: value("muted", "#4a4a4a")

    // Match the current Waybar CSS interaction states.
    readonly property color subtleHover: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.08)
    readonly property color subtleActive: Qt.rgba(foreground.r, foreground.g, foreground.b, 0.10)
    readonly property color strongHover: Qt.rgba(115 / 255, 121 / 255, 148 / 255, 0.25)

    // Fuzzel and Mako use the configured background without transparency.
    readonly property color popupBackground: background

    // Match the existing wlogout button CSS exactly.
    readonly property color popupButton: Qt.rgba(active.r, active.g, active.b, 0.85)
    readonly property color popupButtonHover: Qt.rgba(focus.r, focus.g, focus.b, 0.92)

    readonly property string fontFamily: "NotoSansM Nerd Font Mono"
    readonly property string barFontPath: (Quickshell.env("XDG_STATE_HOME") || (Quickshell.env("HOME") + "/.local/state")) + "/awtarchy/bar-font.json"

    FileView {
        id: barFontFile
        path: root.barFontPath
        watchChanges: true
        blockLoading: true
        printErrors: false
        onFileChanged: reload()
    }

    function refreshBarFont() { barFontFile.reload(); }

    readonly property string barFontFamily: {
        try {
            const preferences = JSON.parse(barFontFile.text() || "{}");
            const family = preferences.bar_font;
            if (typeof family === "string" && family.length > 0 && family.length <= 160
                    && Array.from(Qt.fontFamilies()).indexOf(family) >= 0)
                return family;
        } catch (error) {
            // Missing or invalid appearance preferences retain the stock font.
        }
        return fontFamily;
    }
    readonly property string fontPreferencesPath: barFontPath.replace(/bar-font\.json$/, "font-preferences.json")
    readonly property string terminalFontPath: barFontPath.replace(/bar-font\.json$/, "foot-font.json")
    FileView {
        id: appearanceFonts
        path: root.fontPreferencesPath
        watchChanges: true
        blockLoading: true
        printErrors: false
        onFileChanged: reload()
    }
    FileView {
        id: terminalFonts
        path: root.terminalFontPath
        watchChanges: true
        blockLoading: true
        printErrors: false
        onFileChanged: reload()
    }
    function refreshAppearanceFonts() {
        appearanceFonts.reload();
        terminalFonts.reload();
    }
    function fontState(file) {
        try { return JSON.parse(file.text() || "{}") || ({}); }
        catch (error) { return ({}); }
    }
    function availableFont(family) {
        return typeof family === "string" && family.length > 0 && family.length <= 160
            && Array.from(Qt.fontFamilies()).indexOf(family) >= 0 ? family : fontFamily;
    }
    readonly property string interfaceFontFamily: availableFont(fontState(appearanceFonts).interface_font)
    readonly property string monospaceFontFamily: availableFont(fontState(appearanceFonts).monospace_font)
    readonly property string terminalFontFamily: availableFont(fontState(terminalFonts).family)
    readonly property int terminalFontSize: {
        const size = Number(fontState(terminalFonts).size);
        return Number.isInteger(size) && size >= 6 && size <= 40 ? size : 12;
    }
    function textFontFamily(text) {
        return /[\uF000-\uF8FF\u{F0000}-\u{FFFFF}]/u.test(String(text))
            ? fontFamily : interfaceFontFamily;
    }
    readonly property int fontPixelSize: 14
}
