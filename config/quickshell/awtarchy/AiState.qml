pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root

    readonly property int refreshIntervalMs: 30000
    readonly property int processTimeoutMs: 16000
    readonly property string awtarchyCommand: (Quickshell.env("HOME") || "") + "/.local/bin/awtarchy"
    property var statusData: emptyStatus()
    property bool statusLoading: false
    property bool refreshPending: false
    property int statusRevision: 0
    property int statusAttempt: 0
    property int activeStatusAttempt: -1
    property string statusError: ""

    readonly property bool available: statusData.available === true && statusError.length === 0
    readonly property bool compactAvailable: available && compactIndicatorText().length > 0
    readonly property string compactText: available ? compactIndicatorText() : ""
    readonly property string barTooltip: available ? tooltipText() : "AI backend status unavailable"
    readonly property string barForeground: available && hasRunningService()
        ? Theme.foreground : Theme.muted

    function emptyProbe() {
        return ({state: "unavailable", models: [], reason: "status unavailable"});
    }

    function emptyResident() {
        return ({state: "unavailable", models: [], reason: "residency not verified"});
    }

    function emptyStatus() {
        return ({
            schema: 0,
            available: false,
            ollama: ({
                service: "Unavailable", endpoint: "unavailable", configured_models: [],
                served: emptyProbe(), resident: emptyResident()
            }),
            llama_cpp: ({service: "Unavailable", served: emptyProbe()}),
            strata: ({
                state: "CLI not installed", cli_installed: false, service: "Unknown",
                status: ({state: "not-installed", serving: null, launches: [], reason: ""})
            }),
            basalt: ({command: "", service: "unmanaged"}),
            thermal: emptyThermal(),
            providers: [],
            generating: "unavailable",
            sleep_guard: null,
            limitations: []
        });
    }

    function emptyThermal() {
        return ({
            enabled: false, monitor_running: false, intervention_active: false,
            monitor_unit_state: "unknown", monitor_persistence: "unknown",
            stale: false, warnings: [], gpus: [], updated: null,
            workload_mode: "ai-only", manual_max: null
        });
    }

    function validProbe(value) {
        return value && typeof value === "object" && !Array.isArray(value)
            && typeof value.state === "string" && Array.isArray(value.models);
    }

    function validResident(value) {
        return validProbe(value) && value.models.every(item => item && typeof item === "object"
            && typeof item.name === "string");
    }

    function validThermal(value) {
        return value && typeof value === "object" && !Array.isArray(value)
            && typeof value.enabled === "boolean"
            && typeof value.monitor_running === "boolean"
            && typeof value.intervention_active === "boolean"
            && (value.monitor_unit_state === undefined
                || typeof value.monitor_unit_state === "string")
            && (value.monitor_persistence === undefined
                || typeof value.monitor_persistence === "string")
            && (value.stale === undefined || typeof value.stale === "boolean")
            && (value.workload_mode === undefined
                || value.workload_mode === "ai-only" || value.workload_mode === "any")
            && (value.manual_max === undefined || value.manual_max === null
                || (typeof value.manual_max === "object" && !Array.isArray(value.manual_max)
                    && (value.manual_max.requested === undefined
                        || typeof value.manual_max.requested === "boolean")
                    && (value.manual_max.active === undefined
                        || typeof value.manual_max.active === "boolean")
                    && (value.manual_max.gpus === undefined
                        || (Array.isArray(value.manual_max.gpus)
                            && value.manual_max.gpus.every(item => typeof item === "string")))))
            && Array.isArray(value.warnings)
            && value.warnings.every(item => typeof item === "string")
            && Array.isArray(value.gpus)
            && value.gpus.every(item => item && typeof item === "object"
                && typeof item.id === "string");
    }

    // Issue #80: optional sleep-guard snapshot. A missing or malformed value
    // simply hides the guard line; the authoritative suspend verdict stays
    // with the compositor idle guards.
    function validSleepGuard(value) {
        return value && typeof value === "object" && !Array.isArray(value)
            && typeof value.enabled === "boolean"
            && typeof value.state === "string"
            && (value.backends === undefined || Array.isArray(value.backends));
    }

    function validStatus(value) {
        return value && typeof value === "object" && !Array.isArray(value)
            && (Number(value.schema) === 2 || Number(value.schema) === 3
                || Number(value.schema) === 4) && value.available === true
            && value.ollama && typeof value.ollama === "object"
            && validProbe(value.ollama.served) && validResident(value.ollama.resident)
            && value.llama_cpp && typeof value.llama_cpp === "object"
            && validProbe(value.llama_cpp.served)
            && value.strata && typeof value.strata === "object"
            && value.strata.status && typeof value.strata.status === "object"
            && Array.isArray(value.strata.status.launches)
            && value.basalt && typeof value.basalt === "object"
            && (Number(value.schema) === 2 || validThermal(value.thermal))
            && (value.sleep_guard === undefined || value.sleep_guard === null
                || validSleepGuard(value.sleep_guard))
            && Array.isArray(value.providers)
            && value.providers.every(item => item && typeof item === "object"
                && validProbe(item.served));
    }

    function parseStatus(text) {
        if (!text || text.length === 0)
            return emptyStatus();
        try {
            const value = JSON.parse(text);
            if (!validStatus(value))
                return emptyStatus();
            if (value.thermal === undefined || value.thermal === null
                    || !validThermal(value.thermal))
                value.thermal = emptyThermal();
            if (value.sleep_guard !== undefined && value.sleep_guard !== null
                    && !validSleepGuard(value.sleep_guard))
                value.sleep_guard = null;
            return value;
        } catch (error) {
            console.warn("Awtarchy Quickshell: invalid AI status:", error);
            return emptyStatus();
        }
    }

    function refresh() {
        if (statusReader.running) {
            refreshPending = true;
            return;
        }
        statusAttempt++;
        activeStatusAttempt = statusAttempt;
        statusLoading = true;
        statusError = "";
        statusTimeout.restart();
        statusReader.request = statusAttempt;
        statusReader.exec([awtarchyCommand, "ai", "bar-status"]);
    }

    function finishRefresh(request, exitCode, timedOut) {
        if (request !== activeStatusAttempt || request < 0)
            return;
        activeStatusAttempt = -1;
        statusTimeout.stop();
        statusLoading = false;
        if (timedOut === true || exitCode !== 0) {
            statusData = emptyStatus();
            statusError = timedOut === true
                ? "AI status command timed out" : "AI status command failed";
            statusRevision++;
        } else {
            statusData = parseStatus(statusOutput.text);
            statusError = validStatus(statusData) ? "" : "AI status is unavailable";
            statusRevision++;
        }
        if (refreshPending) {
            refreshPending = false;
            Qt.callLater(() => root.refresh());
        }
    }

    function hasRunningService() {
        return runningBackendNames().length > 0;
    }

    function runningBackendNames() {
        if (!available)
            return [];
        const names = [];
        if (String(statusData.ollama.service) === "Running")
            names.push("Ollama");
        if (String(statusData.llama_cpp.service) === "Running")
            names.push("llama.cpp");
        if (String(statusData.strata.service) === "Serving")
            names.push("Strata");
        return names.sort((left, right) => {
            const a = left.toLowerCase();
            const b = right.toLowerCase();
            return a < b ? -1 : (a > b ? 1 : 0);
        });
    }

    function confirmedResidentModelNames() {
        if (!available || String(statusData.ollama.service) !== "Running")
            return [];
        const resident = statusData.ollama.resident;
        if (!validResident(resident) || String(resident.state) !== "ok")
            return [];
        return resident.models
            .map(item => String(item.name))
            .filter(name => name.length > 0);
    }

    function compactIndicatorText() {
        if (!available)
            return "";
        return "󰚩";
    }

    function probeText(probe, emptyLabel) {
        if (!validProbe(probe))
            return emptyLabel;
        const state = String(probe.state);
        const models = Array.isArray(probe.models) ? probe.models : [];
        if (state === "ok")
            return models.length > 0 ? "served: " + models.join(", ") : "no models reported";
        if (state === "not-probed")
            return "not probed" + (probe.reason ? " (" + String(probe.reason) + ")" : "");
        return "unavailable" + (probe.reason ? " (" + String(probe.reason) + ")" : "");
    }

    function residentText(resident) {
        if (!validResident(resident))
            return "not verified";
        const state = String(resident.state);
        const models = Array.isArray(resident.models) ? resident.models : [];
        if (state === "ok" && models.length === 0)
            return "verified: none resident";
        if (state !== "ok")
            return "unverified" + (resident.reason ? " (" + String(resident.reason) + ")" : "");
        return models.map(item => {
            const vram = Number(item.vram_bytes) || 0;
            return String(item.name) + (vram > 0 ? " (VRAM " + String(item.vram_bytes) + " B)" : " (RAM)");
        }).join(", ");
    }

    function overviewRows() {
        if (!available)
            return [];
        const rows = [];
        const ollama = statusData.ollama;
        const resident = confirmedResidentModelNames();
        rows.push({
            backend: "ollama", label: "Ollama", state: String(ollama.service),
            detail: resident.length > 0 ? "Loaded: " + resident.join(", ")
                : ollama.service === "Running" && ollama.resident.state === "ok" ? "No models loaded" : ""
        });
        const llama = statusData.llama_cpp;
        const units = Array.isArray(llama.units) ? llama.units : [];
        rows.push({
            backend: "llama_cpp", label: "llama.cpp",
            state: llama.service === "Ambiguous" ? (units.length || "Multiple") + " services" : String(llama.service),
            detail: llama.service === "Ambiguous" ? "Select a service to manage"
                : llama.served.state === "ok" ? llama.served.models.join(", ") : ""
        });
        const strata = statusData.strata;
        if (strata.cli_installed) {
            const launches = strata.status.launches.map(item => String(item.name));
            rows.push({backend: "strata", label: "Strata",
                state: String(strata.service) === "Unknown" ? "Status unavailable" : String(strata.service),
                detail: launches.length > 0 ? launches.join(", ") : ""});
        }
        if (String(statusData.basalt.command).length > 0)
            rows.push({backend: "basalt", label: "Basalt", state: "Installed", detail: ""});
        return rows;
    }

    function thermalOverview() {
        const t = statusData.thermal;
        if (!available || !t)
            return "GPU status unavailable";
        const temps = t.gpus.slice(0, 3).map(gpu => {
            const temperature = typeof gpu.hottest_temp === "number"
                ? (gpu.hottest_temp / 1000).toFixed(0) + "°C" : "temperature unavailable";
            const rpm = typeof gpu.fan_rpm === "number" ? " · " + gpu.fan_rpm + " RPM" : "";
            return temperature + rpm;
        });
        const protection = t.enabled ? (t.monitor_unit_state === "failed" ? "Monitor failed"
                : !t.monitor_running ? "Monitor offline"
                : t.stale === true ? "Monitor stale"
                : t.intervention_active ? "Fan intervention active" : "Protection on")
            : "Protection off";
        const manual = t.manual_max;
        const manualActive = manual && (manual.active === true || manual.requested === true);
        return (temps.length > 0 ? temps.join(" / ") + " · " : "") + protection
            + (manualActive && t.enabled ? " · manual max fan on" : "");
    }

    function providerLines() {
        if (!available)
            return ["AI backend status unavailable."];
        const lines = [];
        const ollama = statusData.ollama;
        lines.push("Ollama: " + String(ollama.service)
            + " · endpoint " + String(ollama.endpoint));
        lines.push("  configured: " + (ollama.configured_models.length > 0
            ? ollama.configured_models.join(", ") : "none"));
        lines.push("  " + probeText(ollama.served, "served: unavailable"));
        lines.push("  resident: " + residentText(ollama.resident));
        lines.push("llama.cpp service: " + String(statusData.llama_cpp.service));
        lines.push("  " + probeText(statusData.llama_cpp.served, "served: unavailable"));
        const strata = statusData.strata;
        const strataStatus = strata.status;
        lines.push("Strata: " + (strata.cli_installed === true
            ? "CLI installed · native status " + String(strataStatus.state)
            : "CLI not installed"));
        if (strata.cli_installed === true && Array.isArray(strataStatus.launches)
                && strataStatus.launches.length > 0) {
            lines.push("  native launches: " + strataStatus.launches.map(item =>
                String(item.name) + " (" + String(item.state) + ")").join(", "));
        }
        lines.push("Basalt: " + (String(statusData.basalt.command).length > 0
            ? "command available · unmanaged" : "not installed"));
        const thermal = statusData.thermal;
        if (thermal && thermal.enabled === true) {
            lines.push("GPU thermal management: enabled"
                + (thermal.monitor_unit_state === "failed" ? " · monitor failed"
                    : !thermal.monitor_running ? " · monitor not running"
                    : thermal.stale === true ? " · monitor stale" : " · monitor running")
                + " · " + (thermal.workload_mode === "any"
                    ? "any workload" : "AI backends only"));
            const thermalManual = thermal.manual_max;
            if (thermalManual && (thermalManual.active === true || thermalManual.requested === true)) {
                const manualGpus = Array.isArray(thermalManual.gpus) && thermalManual.gpus.length > 0
                    ? thermalManual.gpus.join(", ") : "the selected GPU(s)";
                lines.push("  manual maximum fan: on (held for " + manualGpus
                    + "); maximum fan speed cannot guarantee safe temperatures");
            }
            if (thermal.intervention_active === true) {
                const healthy = thermal.monitor_running && thermal.stale !== true
                    && thermal.monitor_unit_state !== "failed";
                lines.push(healthy
                    ? "  fan intervention active: selected GPU fans held at maximum until protection releases, is disabled, or the monitor stops"
                    : "  previous fan intervention recorded; active cooling is unverified");
            }
            const thermalWarnings = thermal.warnings.filter(item => item.length > 0);
            for (const warning of thermalWarnings.slice(0, 4))
                lines.push("  warning: " + warning);
            if (thermalWarnings.length > 4)
                lines.push("  and " + String(thermalWarnings.length - 4) + " more warnings");
        } else if (thermal && thermal.enabled === false) {
            lines.push("GPU thermal management: disabled");
        } else {
            lines.push("GPU thermal management: status unavailable");
        }
        const configuredProviders = statusData.providers.filter(item => item.id !== "ollama");
        if (configuredProviders.length > 0) {
            const configured = configuredProviders.map(item => {
                const models = Array.isArray(item.configured_models)
                    ? item.configured_models : [];
                return String(item.id || "provider") + ": "
                    + (models.length > 0 ? models.join(", ") : "no configured models")
                    + " · " + probeText(item.served, "served unavailable");
            });
            lines.push("Configured providers: " + configured.join(" · "));
        }
        lines.push("Active generation: unavailable");
        lines.push("Serving does not prove RAM/VRAM residency or active generation.");
        return lines;
    }

    function tooltipText() {
        if (!available)
            return "AI status unavailable";
        const lines = ["AI status"];
        const model = typeof statusData.default_model === "string" ? statusData.default_model : "";
        if (model.length > 0)
            lines.push("Default: " + model);
        lines.push("Ollama: " + String(statusData.ollama.service));
        const resident = statusData.ollama.resident;
        if (String(resident.state) === "ok")
            lines.push("  Loaded: " + (resident.models.length > 0
                ? String(resident.models.length) + " model(s)" : "none"));
        lines.push("llama.cpp: " + String(statusData.llama_cpp.service));
        if (statusData.strata.cli_installed)
            lines.push("Strata: " + String(statusData.strata.service));
        if (String(statusData.basalt.command).length > 0)
            lines.push("Basalt: installed (unmanaged)");
        const thermal = statusData.thermal;
        if (thermal) {
            lines.push("Thermal protection: " + (thermal.enabled
                ? (thermal.monitor_unit_state === "failed" ? "on, monitor failed"
                    : !thermal.monitor_running ? "monitor offline"
                    : thermal.stale === true ? "on, monitor stale"
                    : thermal.intervention_active ? "fan intervention" : "on")
                : "off"));
            const tooltipManual = thermal.manual_max;
            if (thermal.enabled && tooltipManual
                    && (tooltipManual.active === true || tooltipManual.requested === true))
                lines.push("  Manual maximum fan: on");
            for (const gpu of thermal.gpus.slice(0, 2)) {
                if (typeof gpu.hottest_temp === "number")
                    lines.push("  GPU hottest: " + (gpu.hottest_temp / 1000).toFixed(0) + " °C");
            }
            if (thermal.warnings.length > 0 && thermal.enabled)
                lines.push("Thermal notice — see AI controls");
        }
        const sleepGuard = statusData.sleep_guard;
        if (sleepGuard && sleepGuard.enabled === true
                && String(sleepGuard.state) === "processing")
            lines.push("Sleep prevented: AI processing");
        else if (sleepGuard && sleepGuard.enabled === true
                && String(sleepGuard.state) === "unknown")
            lines.push("AI sleep guard: activity unverified");
        lines.push("Click for models and controls");
        return lines.join("\n");
    }

    Process {
        id: statusReader
        property int request: -1
        stdout: StdioCollector {
            id: statusOutput
            waitForEnd: true
        }
        onExited: (exitCode, exitStatus) => {
            root.finishRefresh(
                statusReader.request,
                exitCode === 0 && exitStatus === 0 ? exitCode : 1,
                false
            );
        }
    }

    Timer {
        id: statusTimeout
        interval: root.processTimeoutMs
        repeat: false
        onTriggered: {
            const request = statusReader.request;
            if (statusReader.running) {
                statusReader.signal(15);
                statusReader.running = false;
            }
            root.finishRefresh(request, 1, true);
        }
    }

    Timer {
        interval: root.refreshIntervalMs
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }
}
