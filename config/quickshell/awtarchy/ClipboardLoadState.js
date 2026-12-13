function parseRecord(line) {
    var value;
    try {
        value = JSON.parse(String(line || "").trim());
    } catch (error) {
        return null;
    }

    if (!value || typeof value !== "object"
            || typeof value.index !== "number"
            || !isFinite(value.index)
            || Math.floor(value.index) !== value.index
            || value.index < 0
            || typeof value.label !== "string"
            || typeof value.binary !== "boolean")
        return null;

    var key = String(value.index);
    if (value.key !== undefined) {
        if (typeof value.key !== "string"
                || !/^id:[0-9]+:(?:[0-9a-f]{40}|-)$/.test(value.key)
                || (value.key.endsWith(":-") === value.binary))
            return null;
        key = value.key;
    }
    return {
        index: value.index,
        key: key,
        label: value.label,
        thumb: typeof value.thumb === "string" ? value.thumb : "",
        binary: value.binary
    };
}

function appendRecord(entries, line) {
    var current = Array.isArray(entries) ? entries : [];
    var record = parseRecord(line);
    return record ? current.concat([record]) : current.slice();
}

function recordKey(entry) {
    return String(entry.key === undefined ? entry.index : entry.key);
}

function stableKey(key) {
    return /^id:[0-9]+:(?:[0-9a-f]{40}|-)$/.test(String(key));
}

// Commit metadata in one coherent snapshot. Reuse unchanged objects and the
// array itself, so reopening an unchanged history does not churn delegates.
function reconcileSnapshot(previous, incoming) {
    var current = Array.isArray(previous) ? previous : [];
    var next = Array.isArray(incoming) ? incoming : [];
    var byKey = Object.create(null);
    current.forEach(function(entry) { byKey[recordKey(entry)] = entry; });
    var merged = next.map(function(entry) {
        var old = byKey[recordKey(entry)];
        if (!old || old.label !== entry.label || old.binary !== entry.binary)
            return entry;
        var thumb = entry.thumb || (stableKey(recordKey(entry)) ? old.thumb : "");
        if (old.index === entry.index && old.thumb === thumb)
            return old;
        return Object.assign({}, entry, { thumb: thumb });
    });
    if (merged.length === current.length
            && merged.every(function(entry, index) { return entry === current[index]; }))
        return current;
    return merged;
}

function updateThumbnail(entries, index, path) {
    var current = Array.isArray(entries) ? entries : [];
    var requestedIndex = String(index);
    var thumbnailPath = String(path || "").trim();

    return current.map(function(entry) {
        if (!entry || recordKey(entry) !== requestedIndex || thumbnailPath.length === 0)
            return entry;
        return Object.assign({}, entry, { thumb: thumbnailPath });
    });
}

function removeRecord(entries, index) {
    var current = Array.isArray(entries) ? entries : [];
    var requestedIndex = String(index);
    if (!stableKey(requestedIndex) && !/^[0-9]+$/.test(requestedIndex))
        return current.slice();

    return current.filter(function(entry) {
        return !entry || recordKey(entry) !== requestedIndex;
    });
}

function enqueueThumbnail(queue, known, index) {
    var nextQueue = Array.isArray(queue) ? queue.slice() : [];
    var nextKnown = Object.assign({}, known || {});
    var key = String(index);
    if (!stableKey(key) && !/^[0-9]+$/.test(key))
        return { queue: nextQueue, known: nextKnown };
    if (nextKnown[key] === true)
        return { queue: nextQueue, known: nextKnown };

    nextKnown[key] = true;
    nextQueue.push(index);
    return { queue: nextQueue, known: nextKnown };
}

function globMatch(value, pattern) {
    var text = String(value || "").toLowerCase();
    var parts = String(pattern || "").toLowerCase().split("*");
    var escaped = parts.map(function(part) {
        return part.replace(/[\\^$.*+?()[\]{}|]/g, "\\$&");
    });
    return new RegExp("^" + escaped.join(".*") + "$").test(text);
}

function requestListLoad(processRunning, processStopping) {
    var running = processRunning === true;
    var stopping = processStopping === true;
    return {
        startNow: !running && !stopping,
        stopNow: running && !stopping,
        restartPending: running || stopping
    };
}

function finishListLoad(restartPending, windowVisible) {
    var startNext = restartPending === true && windowVisible === true;
    return {
        startNext: startNext,
        keepLoading: startNext
    };
}

if (typeof module !== "undefined") {
    module.exports = {
        parseRecord: parseRecord,
        stableKey: stableKey,
        recordKey: recordKey,
        reconcileSnapshot: reconcileSnapshot,
        appendRecord: appendRecord,
        updateThumbnail: updateThumbnail,
        removeRecord: removeRecord,
        enqueueThumbnail: enqueueThumbnail,
        globMatch: globMatch,
        requestListLoad: requestListLoad,
        finishListLoad: finishListLoad
    };
}
