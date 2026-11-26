pragma Singleton

import QtQuick
import Quickshell

// No native global spawn-mode adapter yet. Never read another
// compositor's saved state or invoke its configuration writer.
Singleton {
    readonly property string state: "unavailable"
    readonly property string message: ""
    readonly property string errorMessage: ""
    readonly property bool enabled: false
    readonly property bool available: false
    readonly property bool busy: false
    function clearFeedback() {}
    function refresh() {}
    function setEnabled(enabled) {}
    function toggle() {}
}
