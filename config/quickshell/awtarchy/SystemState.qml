pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io
import Quickshell.Services.Pipewire

Singleton {
    id: root

    property int cpuUsage: 0
    property int memoryUsage: 0
    property int memoryPopulatedSlots: -1
    property int memoryTotalSlots: -1
    property int memoryEmptySlots: -1
    property string memoryTopologySource: "unavailable"
    property string cpuTemp: "?°"
    property string gpuTemp: "N/A"
    property var driveTemps: []
    property var otherTemps: []
    property bool idleInhibited: false
    property string idleMode: "off"
    property bool alwaysAwakePersistent: false
    property bool idleDisplayTimeoutAllowed: false
    property string idleDisplayDuration: "unavailable"
    property string idleDisplayDurationMessage: ""
    readonly property bool idleDisplayDurationBusy: displayDurationRead.running || displayDurationWrite.running
    property bool idleBroken: false
    property bool idleReconcilePending: false
    property var coreUsage: ({})

    property real previousCpuTotal: 0
    property real previousCpuIdle: 0
    property var previousCoreTotals: ({})
    property var previousCoreIdles: ({})

    readonly property string cpuTooltip: buildCpuTooltip()
    readonly property string memoryTooltip: buildMemoryTooltip()
    readonly property string temperatureTooltip: buildTemperatureTooltip()
    readonly property string audioOutputName: buildAudioOutputName()

    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")
    readonly property string cpuTempScript: configHome + "/awtarchy/scripts/cpu_temp.sh"
    readonly property string systemTempScript: configHome + "/awtarchy/scripts/system_temperatures.sh"
    readonly property string memoryTopologyScript: configHome + "/awtarchy/scripts/memory_topology.sh"
    readonly property string idleScript: configHome + "/awtarchy/scripts/idle_inhibitor_global.sh"

    PwObjectTracker {
        objects: [Pipewire.defaultAudioSink]
    }

    Connections {
        target: Pipewire
        function onDefaultAudioSinkChanged() {
            Qt.callLater(root.clampAudioVolume);
        }
    }

    Connections {
        target: Pipewire.defaultAudioSink && Pipewire.defaultAudioSink.audio
            ? Pipewire.defaultAudioSink.audio
            : null
        function onVolumeChanged() {
            root.clampAudioVolume();
        }
    }

    Component.onCompleted: Qt.callLater(root.clampAudioVolume)

    Process {
        id: metricsProcess
        command: ["sh", "-c", "grep -E '^cpu([0-9]+)? ' /proc/stat; awk '/^MemTotal:/{t=$2}/^MemAvailable:/{a=$2}END{if(t>0)printf \"MEM %d\\n\",100*(t-a)/t}' /proc/meminfo"]
        stdout: StdioCollector {
            onStreamFinished: root.parseMetrics(text)
        }
    }

    Process {
        id: primaryTemperatureProcess
        command: ["sh", "-c", "if [ -x '" + root.systemTempScript + "' ]; then '" + root.systemTempScript + "' --primary; elif [ -x '" + root.cpuTempScript + "' ]; then printf 'CPU_TEMP '; '" + root.cpuTempScript + "'; printf 'GPU_TEMP N/A\\n'; else printf 'CPU_TEMP ?°\\nGPU_TEMP N/A\\n'; fi"]
        stdout: StdioCollector {
            onStreamFinished: root.parsePrimaryTemperatures(text)
        }
    }

    Process {
        id: secondaryTemperatureProcess
        command: ["sh", "-c", "if [ -x '" + root.systemTempScript + "' ]; then '" + root.systemTempScript + "' --secondary; fi"]
        stdout: StdioCollector {
            onStreamFinished: root.parseSecondaryTemperatures(text)
        }
    }

    Process {
        id: memoryTopologyProcess
        running: true
        command: ["sh", "-c", "if [ -x '" + root.memoryTopologyScript + "' ]; then '" + root.memoryTopologyScript + "'; else printf 'MEMORY_SLOTS\\t?\\t?\\t?\\tunavailable\\n'; fi"]
        stdout: StdioCollector {
            onStreamFinished: root.parseMemoryTopology(text)
        }
    }

    Process {
        id: idleStatusProcess
        // A missing script emits an explicit unavailable status instead of
        // empty stdout indistinguishable from a parse failure (issue #99).
        command: ["sh", "-c", "if [ -x '" + root.idleScript + "' ]; then '" + root.idleScript + "'; else printf '%s\\n' '{\"class\":[\"error\"],\"reason\":\"script-unavailable\"}'; fi"]
        stdout: StdioCollector { id: idleStatusOutput; waitForEnd: true }
        onExited: (exitCode, exitStatus) => {
            if (root.idleReconcilePending && !idleToggleProcess.running) {
                root.refreshIdleAfterToggle();
                return;
            }
            if (root.idleReconcilePending)
                return;
            const text = idleStatusOutput.text.trim();
            if (exitCode !== 0 || exitStatus !== 0 || text.length === 0) {
                // An unverifiable state is never a confident "deactivated".
                root.markIdleStatusUnknown();
                return;
            }
            try {
                const status = JSON.parse(text);
                const classes = status.class || [];
                const active = classes.indexOf("activated") >= 0;
                root.idleMode = root.normalizeIdleMode(status.mode || (active ? "keep-awake" : "off"));
                root.idleInhibited = root.idleMode !== "off";
                root.alwaysAwakePersistent = root.idleMode === "always-awake" && status.persistent === true;
                root.idleDisplayTimeoutAllowed = status.displayTimeout === "on";
                root.idleBroken = classes.indexOf("error") >= 0;
            } catch (error) {
                root.markIdleStatusUnknown();
            }
        }
    }

    // The active compositor's native policy is authoritative. Show only
    // acknowledged readback, and re-read when Quick Settings opens.
    Process {
        id: displayDurationRead
        command: [root.idleScript, "display-duration"]
        stdout: StdioCollector { id: displayDurationOutput; waitForEnd: true }
        onExited: (code, status) => {
            const value = displayDurationOutput.text.trim();
            root.idleDisplayDuration = code === 0 && status === 0
                && (value === "never" || /^[1-9][0-9]*$/.test(value))
                ? value : "unavailable";
        }
    }

    Process {
        id: displayDurationWrite
        stdout: StdioCollector { id: displayDurationAck; waitForEnd: true }
        stderr: StdioCollector { id: displayDurationError; waitForEnd: true }
        onExited: (code, status) => {
            root.idleDisplayDurationMessage = code === 0 && status === 0
                ? displayDurationAck.text.trim()
                : (displayDurationError.text.trim() || "Could not update display timeout");
            Qt.callLater(root.refreshDisplayDuration);
        }
    }

    function refreshDisplayDuration() {
        if (!root.idleDisplayDurationBusy)
            displayDurationRead.running = true;
    }

    function setDisplayDuration(value) {
        if (root.idleDisplayDurationBusy || root.idleDisplayDuration === "unavailable")
            return;
        const requested = String(value);
        if (requested !== "never" && (!/^[1-9][0-9]*$/.test(requested)
            || Number(requested) > 86400))
            return;
        root.idleDisplayDurationMessage = "Applying…";
        displayDurationWrite.exec([root.idleScript, "set-display-duration", requested]);
    }

    function displayDurationLabel() {
        if (root.idleDisplayDuration === "never")
            return "Never";
        if (root.idleDisplayDuration === "unavailable")
            return "Unavailable";
        const seconds = Number(root.idleDisplayDuration);
        return seconds % 60 === 0 ? String(seconds / 60) + " min" : String(seconds) + " sec";
    }

    Process {
        id: idleToggleProcess
        onExited: root.refreshIdleAfterToggle()
    }

    Timer {
        interval: 2000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: {
            if (!metricsProcess.running)
                metricsProcess.running = true;
            if (!idleStatusProcess.running && !idleToggleProcess.running && !root.idleReconcilePending)
                idleStatusProcess.running = true;
        }
    }

    Timer {
        interval: 4000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: {
            if (!primaryTemperatureProcess.running)
                primaryTemperatureProcess.running = true;
        }
    }

    Timer {
        interval: 10000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: {
            if (!secondaryTemperatureProcess.running)
                secondaryTemperatureProcess.running = true;
        }
    }

    function clampAudioVolume() {
        const sink = Pipewire.defaultAudioSink;
        if (!sink || !sink.audio)
            return;

        const maximum = AudioLimitState.limitPercent / 100;
        if (sink.audio.volume > maximum)
            sink.audio.volume = maximum;
    }

    function plainTemp(text) {
        const match = String(text || "").match(/(?:-?\d+°|N\/A|\?°)/);
        return match ? match[0] : String(text || "N/A");
    }

    function parseCpuLine(line) {
        const parts = line.trim().split(/\s+/);
        if (parts.length < 5)
            return null;
        const name = parts[0];
        const values = parts.slice(1).map(Number);
        const idle = values[3] + (values.length > 4 ? values[4] : 0);
        const total = values.reduce((sum, value) => sum + value, 0);
        return ({ name: name, idle: idle, total: total });
    }

    function parseSlotCount(value) {
        if (value === "?" || value === "")
            return -1;
        const parsed = Number(value);
        return Number.isNaN(parsed) ? -1 : Math.max(0, Math.round(parsed));
    }

    function parseMemoryTopology(text) {
        const lines = String(text || "").split("\n");
        for (let i = 0; i < lines.length; ++i) {
            if (!lines[i].startsWith("MEMORY_SLOTS\t"))
                continue;

            const parts = lines[i].split("\t");
            if (parts.length < 5)
                continue;

            root.memoryPopulatedSlots = parseSlotCount(parts[1]);
            root.memoryTotalSlots = parseSlotCount(parts[2]);
            root.memoryEmptySlots = parseSlotCount(parts[3]);
            root.memoryTopologySource = parts[4].trim() || "unavailable";
            return;
        }

        root.memoryPopulatedSlots = -1;
        root.memoryTotalSlots = -1;
        root.memoryEmptySlots = -1;
        root.memoryTopologySource = "unavailable";
    }

    function parseMetrics(text) {
        const lines = text.split("\n").filter(line => line.length > 0);
        const newCoreTotals = Object.assign({}, previousCoreTotals);
        const newCoreIdles = Object.assign({}, previousCoreIdles);
        const newCoreUsage = Object.assign({}, coreUsage);

        for (let i = 0; i < lines.length; ++i) {
            const line = lines[i];

            if (line.startsWith("cpu ")) {
                const cpu = parseCpuLine(line);
                if (cpu && previousCpuTotal > 0 && cpu.total > previousCpuTotal) {
                    const totalDelta = cpu.total - previousCpuTotal;
                    const idleDelta = cpu.idle - previousCpuIdle;
                    root.cpuUsage = Math.max(0, Math.min(100, Math.round(100 * (totalDelta - idleDelta) / totalDelta)));
                }
                if (cpu) {
                    root.previousCpuTotal = cpu.total;
                    root.previousCpuIdle = cpu.idle;
                }
            } else if (/^cpu\d+ /.test(line)) {
                const cpu = parseCpuLine(line);
                if (!cpu)
                    continue;
                const oldTotal = previousCoreTotals[cpu.name] || 0;
                const oldIdle = previousCoreIdles[cpu.name] || 0;
                if (oldTotal > 0 && cpu.total > oldTotal) {
                    const totalDelta = cpu.total - oldTotal;
                    const idleDelta = cpu.idle - oldIdle;
                    newCoreUsage[cpu.name] = Math.max(0, Math.min(100, Math.round(100 * (totalDelta - idleDelta) / totalDelta)));
                }
                newCoreTotals[cpu.name] = cpu.total;
                newCoreIdles[cpu.name] = cpu.idle;
            } else if (line.startsWith("MEM ")) {
                const value = Number(line.slice(4));
                if (!Number.isNaN(value))
                    root.memoryUsage = Math.max(0, Math.min(100, Math.round(value)));
            }
        }

        root.previousCoreTotals = newCoreTotals;
        root.previousCoreIdles = newCoreIdles;
        root.coreUsage = newCoreUsage;
    }

    function parsePrimaryTemperatures(text) {
        const lines = String(text || "").split("\n").filter(line => line.length > 0);

        for (let i = 0; i < lines.length; ++i) {
            const line = lines[i];
            if (line.startsWith("CPU_TEMP "))
                root.cpuTemp = line.slice(9).trim();
            else if (line.startsWith("GPU_TEMP "))
                root.gpuTemp = line.slice(9).trim();
        }
    }

    function parseSecondaryTemperatures(text) {
        const lines = String(text || "").split("\n").filter(line => line.length > 0);
        const newDriveTemps = [];
        const newOtherTemps = [];

        for (let i = 0; i < lines.length; ++i) {
            const line = lines[i];
            if (!line.startsWith("TEMP\t"))
                continue;

            const parts = line.split("\t");
            if (parts.length < 4)
                continue;

            const entry = ({
                label: parts[2].trim(),
                value: parts.slice(3).join("\t").trim()
            });
            if (!entry.label || !entry.value)
                continue;

            if (parts[1] === "Drive")
                newDriveTemps.push(entry);
            else if (parts[1] === "Other")
                newOtherTemps.push(entry);
        }

        root.driveTemps = newDriveTemps;
        root.otherTemps = newOtherTemps;
    }

    function buildCpuTooltip() {
        const names = Object.keys(coreUsage).sort((a, b) => Number(a.slice(3)) - Number(b.slice(3)));
        let lines = ["CPU usage: " + cpuUsage + "%"];

        for (let i = 0; i < names.length; ++i)
            lines.push(names[i].toUpperCase() + ": " + coreUsage[names[i]] + "%");

        return lines.join("\n");
    }

    function buildMemoryTooltip() {
        const lines = ["Memory usage: " + memoryUsage + "%"];

        if (memoryPopulatedSlots >= 0 && memoryTotalSlots >= 0 && memoryEmptySlots >= 0) {
            lines.push("DIMMs: " + memoryPopulatedSlots + " populated / " + memoryTotalSlots + " slots");
            lines.push("Empty slots: " + memoryEmptySlots);
        } else if (memoryPopulatedSlots >= 0) {
            lines.push("DIMMs detected: " + memoryPopulatedSlots + " populated");
            lines.push("Empty slots: unavailable");
        } else {
            lines.push("DIMM slots: unavailable");
        }

        return lines.join("\n");
    }

    function buildTemperatureTooltip() {
        const lines = [
            "CPU: " + plainTemp(cpuTemp),
            "GPU: " + plainTemp(gpuTemp)
        ];

        if (driveTemps.length > 0) {
            lines.push("", "Drives:");
            for (let i = 0; i < driveTemps.length; ++i)
                lines.push(driveTemps[i].label + ": " + plainTemp(driveTemps[i].value));
        }

        if (otherTemps.length > 0) {
            lines.push("", "Other:");
            for (let i = 0; i < otherTemps.length; ++i)
                lines.push(otherTemps[i].label + ": " + plainTemp(otherTemps[i].value));
        }

        return lines.join("\n");
    }

    function buildAudioOutputName() {
        const sink = Pipewire.defaultAudioSink;
        if (!sink)
            return "No audio output";

        const description = String(sink.description || "").trim();
        if (description.length > 0)
            return description;

        const nickname = String(sink.nickname || "").trim();
        if (nickname.length > 0)
            return nickname;

        const name = String(sink.name || "").trim();
        return name.length > 0 ? name : "Default audio output";
    }

    function normalizeIdleMode(mode) {
        const value = String(mode || "off");
        if (value === "keep-awake" || value === "always-awake")
            return value;
        return "off";
    }

    // Issue #99: empty, malformed or failed idle-status output means the
    // real state is unknown. Surface the distinct broken state instead of
    // a confident "deactivated" reading; the script-side suspend decision
    // chain stays fail-closed independently of this display.
    function markIdleStatusUnknown() {
        root.idleMode = "off";
        root.idleInhibited = false;
        root.alwaysAwakePersistent = false;
        root.idleDisplayTimeoutAllowed = false;
        root.idleBroken = true;
    }

    function refreshIdleAfterToggle() {
        if (!root.idleReconcilePending || idleToggleProcess.running || idleStatusProcess.running)
            return;
        root.idleReconcilePending = false;
        idleStatusProcess.running = true;
    }

    function setIdleMode(mode) {
        if (idleToggleProcess.running)
            return;

        const requested = root.normalizeIdleMode(mode);
        root.idleMode = requested;
        root.idleInhibited = requested !== "off";
        root.alwaysAwakePersistent = false;
        root.idleBroken = false;
        root.idleReconcilePending = true;
        idleToggleProcess.exec([idleScript, "set-mode", requested]);
    }

    function setAlwaysAwakePersistent(locked) {
        if (idleToggleProcess.running || root.idleMode !== "always-awake")
            return;
        root.alwaysAwakePersistent = Boolean(locked);
        root.idleBroken = false;
        root.idleReconcilePending = true;
        idleToggleProcess.exec([idleScript,
            root.alwaysAwakePersistent ? "lock-always-awake" : "unlock-always-awake"]);
    }

    // Issue #70: persistent "Allow screen timeout while idle inhibitor is on"
    // preference. The shared idle inhibitor backend owns the state; the next
    // status poll reconciles the optimistic value with the persisted result.
    function setIdleDisplayTimeoutAllowed(allowed) {
        if (idleToggleProcess.running)
            return;
        root.idleDisplayTimeoutAllowed = Boolean(allowed);
        root.idleBroken = false;
        root.idleReconcilePending = true;
        idleToggleProcess.exec([idleScript,
            "set-display-timeout", root.idleDisplayTimeoutAllowed ? "on" : "off"]);
    }

    function toggleIdle() {
        if (idleToggleProcess.running)
            return;
        root.idleInhibited = !root.idleInhibited;
        root.idleMode = root.idleInhibited ? "keep-awake" : "off";
        root.alwaysAwakePersistent = false;
        root.idleBroken = false;
        root.idleReconcilePending = true;
        idleToggleProcess.exec([idleScript, "toggle"]);
    }
}
