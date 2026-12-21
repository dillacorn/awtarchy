#!/usr/bin/env bash
# Persist Quickshell application launcher settings.

set -euo pipefail

CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"
STATE_FILE="${CACHE_HOME}/awtarchy/quickshell-state.json"
STATE_LOCK_FILE="${STATE_FILE}.lock"
QUICKSHELL_SCRIPT="${HYPR_QUICKSHELL_SCRIPT:-${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/quickshell.sh}"

MIN_WIDTH=1
MAX_WIDTH=16384
MIN_HEIGHT=1
MAX_HEIGHT=16384
MIN_TEXT_SCALE=50
MAX_TEXT_SCALE=200
MIN_ICON_SCALE=50
MAX_ICON_SCALE=200
SAVE_VERSION=2
QUICK_SETTINGS_LAYOUT_SAVE_VERSION=1
LOCKSCREEN_ANIMATIONS_JSON='["random","swarm","edges","center","split","off"]'
LOCKSCREEN_ENTRY_TRANSITIONS_JSON='["fade","pixel","edges","wipe"]'
LOCKSCREEN_BACKGROUNDS_JSON='["black","wallpaper","color"]'
LOCKSCREEN_WALLPAPER_FITS_JSON='["cover","contain"]'
LOCKSCREEN_OVERLAY_MODES_JSON='["none","dark","light"]'
LOCKSCREEN_BLUR_STYLES_JSON='["smooth","pixelated"]'
LOCKSCREEN_WEATHER_UNITS_JSON='["auto","fahrenheit","celsius"]'
LOCKSCREEN_LAYOUT_KEYS_JSON='["logo","time","date","username","weather","password"]'
LOCKSCREEN_LAYOUT_DEFAULT_JSON='{"logo":{"x":0.5,"y":0.34,"scale":1,"stretch_x":1,"stretch_y":1,"opacity":100,"color":"auto"},"time":{"x":0.5,"y":0.51,"scale":1,"stretch_x":1,"stretch_y":1,"opacity":100,"color":"auto"},"date":{"x":0.5,"y":0.555,"scale":1,"stretch_x":1,"stretch_y":1,"opacity":100,"color":"auto"},"username":{"x":0.5,"y":0.595,"scale":1,"stretch_x":1,"stretch_y":1,"opacity":100,"color":"auto"},"weather":{"x":0.5,"y":0.635,"scale":1,"stretch_x":1,"stretch_y":1,"opacity":100,"color":"auto"},"password":{"x":0.5,"y":0.7,"scale":1,"stretch_x":1,"stretch_y":1,"opacity":100,"color":"auto"}}'
LOCKSCREEN_CUSTOM_IMAGE_MAX=12
LOCKSCREEN_SAVED_PROFILE_MAX=32
LOCKSCREEN_CUSTOM_IMAGE_SPAWNS_JSON='["none","pixel-warp","closest-edge","top","bottom","left","right"]'
LOCKSCREEN_VISUALIZER_SHAPES_JSON='["straight","arc","circle"]'
LOCKSCREEN_VISUALIZER_DEFAULT_JSON='{"enabled":false,"x":0.5,"y":0.8,"scale":1,"stretch_x":1,"stretch_y":1,"opacity":100,"color":"auto","bands":16,"gap":4,"height":100,"sensitivity":180,"shape":"straight","bend":45,"performance":"balanced"}'
CURSOR_VARIANTS_JSON='["ice","classic","amber","ice-sharp","classic-sharp","amber-sharp","ice-right","classic-right","amber-right","ice-sharp-right","classic-sharp-right","amber-sharp-right"]'
QUICK_SETTINGS_SECTIONS_JSON='["brightness","output-volume","bar","display-effects","submap","wallpaper","awtarchy","smtty","scheduler","numlock","title-bars"]'
WORKSPACE_STYLES_JSON='["awtarchy","numbers","icons","workflow","phases","custom-symbol"]'
WORKSPACE_ICON_STYLES_JSON='["off","awtarchy","workflow","phases","custom-symbol"]'
TMP_FILE=""

need() {
    command -v "$1" >/dev/null 2>&1 || {
        printf 'quickshell_application_state.sh: missing: %s\n' "$1" >&2
        exit 127
    }
}

need jq
need flock

cleanup() {
    [[ -z "$TMP_FILE" ]] || rm -f -- "$TMP_FILE"
}

trap cleanup EXIT

bootstrap_state() {
    mkdir -p "$(dirname "$STATE_FILE")"

    if [[ ! -e "$STATE_FILE" && ! -L "$STATE_FILE" ]]; then
        if [[ -x "$QUICKSHELL_SCRIPT" ]]; then
            "$QUICKSHELL_SCRIPT" dump-state >/dev/null 2>&1 || true
        fi
    fi
}

ensure_state_locked() {
    if [[ ! -e "$STATE_FILE" && ! -L "$STATE_FILE" ]]; then
        new_tmp
        printf '{"enabled":true,"monitors":{},"launcher_sizes":{},"update_notifications_enabled":true}\n' >"$TMP_FILE"
        commit_tmp
    elif [[ -L "$STATE_FILE" || ! -f "$STATE_FILE" ]] ||
        ! jq -es 'length == 1 and (.[0] | type == "object")' "$STATE_FILE" >/dev/null 2>&1; then
        printf 'Invalid Quickshell state; preserved for recovery: %s\n' "$STATE_FILE" >&2
        return 1
    fi
}

new_tmp() {
    TMP_FILE="$(mktemp "${STATE_FILE}.tmp.XXXXXX")"
}

commit_tmp() {
    mv -f -- "$TMP_FILE" "$STATE_FILE"
    TMP_FILE=""
}

validate_int_range() {
    local value="$1" min="$2" max="$3" label="$4"
    [[ $value =~ ^[0-9]+$ ]] || {
        printf '%s must be an integer\n' "$label" >&2
        exit 2
    }
    (( value >= min && value <= max )) || {
        printf '%s must be %d-%d\n' "$label" "$min" "$max" >&2
        exit 2
    }
}

validate_lockscreen_animation() {
    local value="$1"
    if ! jq -e -n \
        --arg value "$value" \
        --argjson allowed "$LOCKSCREEN_ANIMATIONS_JSON" \
        '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid lockscreen animation: %s\n' "$value" >&2
        exit 2
    fi
}

validate_lockscreen_entry_transition() {
    local value="$1"
    if ! jq -e -n \
        --arg value "$value" \
        --argjson allowed "$LOCKSCREEN_ENTRY_TRANSITIONS_JSON" \
        '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid lockscreen entry transition: %s\n' "$value" >&2
        exit 2
    fi
}

validate_cursor_variant() {
    local value="$1"
    if ! jq -e -n \
        --arg value "$value" \
        --argjson allowed "$CURSOR_VARIANTS_JSON" \
        '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid cursor variant: %s\n' "$value" >&2
        exit 2
    fi
}

set_cursor_theme() {
    local value="$1"
    validate_cursor_variant "$value"
    new_tmp
    jq --arg value "$value" '.cursor_variant = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}
validate_workspace_style() {
    local style="$1"
    if ! jq -e -n \
        --arg style "$style" \
        --argjson allowed "$WORKSPACE_STYLES_JSON" \
        '$allowed | index($style) != null' >/dev/null 2>&1; then
        printf 'invalid workspace style: %s\n' "$style" >&2
        exit 2
    fi
}

validate_identity_label() {
    local value="$1" label="$2"
    if ! jq -e -n --arg value "$value" '
        ($value | explode) as $points
        | ($points | length) >= 1
        and ($points | length) <= 8
        and ($value | test("\\S"))
        and ($value | contains("\n") | not)
        and ($value | contains("\r") | not)
        and ($points | all(. >= 32 and (. < 127 or . > 159)))
    ' >/dev/null 2>&1; then
        printf '%s must be 1-8 Unicode code points with visible content and no line breaks or control characters\n' "$label" >&2
        exit 2
    fi
}

validate_workspace_icon_style() {
    local style="$1"
    if ! jq -e -n \
        --arg style "$style" \
        --argjson allowed "$WORKSPACE_ICON_STYLES_JSON" \
        '$allowed | index($style) != null' >/dev/null 2>&1; then
        printf 'invalid workspace icon style: %s\n' "$style" >&2
        exit 2
    fi
}

set_lockscreen_animation() {
    local value="$1"
    validate_lockscreen_animation "$value"
    new_tmp
    jq --arg value "$value" '.lockscreen_animation = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_lockscreen_entry_transition() {
    local value="$1"
    validate_lockscreen_entry_transition "$value"
    new_tmp
    jq --arg value "$value" '.lockscreen_entry_transition = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_lockscreen_logo_physics_hz() {
    local value="$1"
    case "$value" in
        30|60|90) ;;
        *)
            printf 'lockscreen logo physics Hz must be 30, 60, or 90\n' >&2
            exit 2
            ;;
    esac
    new_tmp
    jq --argjson value "$value" '.lockscreen_logo_physics_hz = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_lockscreen_option() {
    local field="$1" value="$2" label="$3" enabled
    case "$field" in
        lockscreen_audio_reactive|lockscreen_mouse_interactive|lockscreen_show_logo|lockscreen_show_time|lockscreen_show_date|lockscreen_show_username|lockscreen_show_weather) ;;
        *)
            printf 'unsupported lockscreen option: %s\n' "$field" >&2
            exit 2
            ;;
    esac
    enabled="$(parse_bool "$value" "$label")"
    new_tmp
    jq --arg field "$field" --argjson enabled "$enabled" '.[$field] = $enabled' \
        "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

lockscreen_composition_defaults() {
    jq -cn '{
        lockscreen_wallpaper_fit: "cover",
        lockscreen_wallpaper_focal_x: 0.5,
        lockscreen_wallpaper_focal_y: 0.5,
        lockscreen_overlay_mode: "none",
        lockscreen_overlay_strength: 0,
        lockscreen_wallpaper_blur: 10,
        lockscreen_blur_style: "pixelated",
        lockscreen_background_opacity_previous: 100,
    }'
}

validate_lockscreen_wallpaper_fit() {
    local value="$1"
    if ! jq -e -n --arg value "$value" --argjson allowed "$LOCKSCREEN_WALLPAPER_FITS_JSON"         '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid lockscreen wallpaper fit: %s\n' "$value" >&2
        exit 2
    fi
}

validate_lockscreen_overlay_mode() {
    local value="$1"
    if ! jq -e -n --arg value "$value" --argjson allowed "$LOCKSCREEN_OVERLAY_MODES_JSON"         '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid lockscreen overlay mode: %s\n' "$value" >&2
        exit 2
    fi
}

validate_lockscreen_blur_style() {
    local value="$1"
    if ! jq -e -n --arg value "$value" --argjson allowed "$LOCKSCREEN_BLUR_STYLES_JSON" \
        '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid lockscreen blur style: %s\n' "$value" >&2
        exit 2
    fi
}

normalize_unit_interval() {
    local value="$1" label="$2" normalized
    if ! normalized="$(jq -er -n --arg value "$value" '
        ($value | tonumber?) as $number
        | if $number != null and $number >= 0 and $number <= 1 then $number
          else error("out of range") end
    ' 2>/dev/null)"; then
        printf '%s must be 0-1\n' "$label" >&2
        exit 2
    fi
    printf '%s' "$normalized"
}

normalize_percent_integer() {
    local value="$1" label="$2"
    [[ "$value" =~ ^[0-9]+$ ]] || {
        printf '%s must be an integer\n' "$label" >&2
        exit 2
    }
    local numeric=$((10#$value))
    (( numeric >= 0 && numeric <= 100 )) || {
        printf '%s must be 0-100\n' "$label" >&2
        exit 2
    }
    printf '%d' "$numeric"
}

normalize_lockscreen_blur_integer() {
    local value="$1" label="$2"
    [[ "$value" =~ ^[0-9]+$ ]] || {
        printf '%s must be an integer\n' "$label" >&2
        exit 2
    }
    local numeric=$((10#$value))
    (( numeric >= 0 && numeric <= 200 )) || {
        printf '%s must be 0-200\n' "$label" >&2
        exit 2
    }
    printf '%d' "$numeric"
}

normalize_lockscreen_visualizer_json() {
    local value="$1"
    jq -ce -n \
        --argjson candidate "$value" \
        --argjson defaults "$LOCKSCREEN_VISUALIZER_DEFAULT_JSON" \
        --argjson shapes "$LOCKSCREEN_VISUALIZER_SHAPES_JSON" '
        def allowed_keys: ["bands", "bend", "color", "enabled", "gap", "height", "opacity", "performance", "scale", "sensitivity", "shape", "stretch_x", "stretch_y", "x", "y"];
        if ($candidate | type) != "object"
            or (($candidate | keys - allowed_keys | length) != 0)
        then error("invalid lockscreen visualizer")
        else
            ($candidate.enabled // $defaults.enabled) as $enabled
            | ($candidate.x // $defaults.x) as $x
            | ($candidate.y // $defaults.y) as $y
            | ($candidate.scale // $defaults.scale) as $scale
            | ($candidate.stretch_x // $defaults.stretch_x) as $stretch_x
            | ($candidate.stretch_y // $defaults.stretch_y) as $stretch_y
            | ($candidate.opacity // $defaults.opacity) as $opacity
            | ($candidate.color // $defaults.color) as $color
            | ($candidate.bands // $defaults.bands) as $bands
            | ($candidate.gap // $defaults.gap) as $gap
            | ($candidate.height // $defaults.height) as $height
            | ($candidate.sensitivity // $defaults.sensitivity) as $sensitivity
            | ($candidate.shape // $defaults.shape) as $shape
            | ($candidate.bend // $defaults.bend) as $bend
            | ($candidate.performance // $defaults.performance) as $performance
            | if
                ($enabled | type) == "boolean"
                and ($x | type) == "number" and $x >= 0.05 and $x <= 0.95
                and ($y | type) == "number" and $y >= 0.08 and $y <= 0.92
                and ($scale | type) == "number" and $scale >= 0.5 and $scale <= 100
                and ($stretch_x | type) == "number" and $stretch_x >= 0.25 and $stretch_x <= 4
                and ($stretch_y | type) == "number" and $stretch_y >= 0.25 and $stretch_y <= 4
                and ($opacity | type) == "number" and $opacity >= 5 and $opacity <= 100
                and ($color | type) == "string"
                and ($color == "auto" or ($color | test("^#[0-9A-Fa-f]{6}$")))
                and ($bands | type) == "number" and ($bands | floor) == $bands and $bands >= 4 and $bands <= 64
                and ($gap | type) == "number" and ($gap | floor) == $gap and $gap >= 0 and $gap <= 24
                and ($height | type) == "number" and ($height | floor) == $height and $height >= 25 and $height <= 300
                and ($sensitivity | type) == "number" and ($sensitivity | floor) == $sensitivity and $sensitivity >= 25 and $sensitivity <= 300
                and ($shape | type) == "string" and ($shapes | index($shape) != null)
                and ($bend | type) == "number" and ($bend | floor) == $bend and $bend >= -2000 and $bend <= 2000
                and ($performance == "balanced" or $performance == "responsive" or $performance == "high")
              then {
                enabled: $enabled,
                x: $x,
                y: $y,
                scale: $scale,
                stretch_x: $stretch_x,
                stretch_y: $stretch_y,
                opacity: $opacity,
                color: (if $color == "auto" then "auto" else ($color | ascii_downcase) end),
                bands: $bands,
                gap: $gap,
                height: $height,
                sensitivity: $sensitivity,
                shape: $shape,
                bend: $bend,
                performance: $performance
              }
              else error("invalid lockscreen visualizer")
              end
        end
    '
}

set_lockscreen_visualizer_enabled() {
    local enabled current normalized
    enabled="$(parse_bool "$1" 'lockscreen visualizer enabled')"
    current="$(jq -c --argjson defaults "$LOCKSCREEN_VISUALIZER_DEFAULT_JSON" \
        '.lockscreen_visualizer // $defaults' "$STATE_FILE")"
    if ! normalized="$(normalize_lockscreen_visualizer_json "$current" 2>/dev/null)"; then
        normalized="$LOCKSCREEN_VISUALIZER_DEFAULT_JSON"
    fi
    new_tmp
    jq --argjson visualizer "$normalized" --argjson enabled "$enabled" '
        .lockscreen_visualizer = ($visualizer | .enabled = $enabled)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_lockscreen_background_opacity() {
    local value
    value="$(normalize_percent_integer "$1" 'lockscreen background opacity')"
    new_tmp
    jq --argjson value "$value" '
        if $value < 100 then .lockscreen_background_opacity_previous = $value else . end
        | .lockscreen_background_opacity = $value
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

validate_lockscreen_background() {
    local value="$1"
    if ! jq -e -n \
        --arg value "$value" \
        --argjson allowed "$LOCKSCREEN_BACKGROUNDS_JSON" \
        '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid lockscreen background: %s\n' "$value" >&2
        exit 2
    fi
}

set_lockscreen_background() {
    local value="$1"
    validate_lockscreen_background "$value"
    new_tmp
    jq --arg value "$value" '.lockscreen_background = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

validate_lockscreen_hex_color() {
    local value="$1" label="$2"
    [[ "$value" =~ ^#[0-9A-Fa-f]{6}$ ]] || {
        printf '%s must be #RRGGBB\n' "$label" >&2
        exit 2
    }
}

set_lockscreen_background_color() {
    local value="${1,,}"
    validate_lockscreen_hex_color "$value" 'lockscreen background color'
    new_tmp
    jq --arg value "$value" '.lockscreen_background_color = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

normalize_lockscreen_wallpaper_path() {
    local value="$1" resolved
    [[ -n "$value" ]] || {
        printf '%s' ''
        return 0
    }
    [[ "$value" == /* && "$value" != *$'\n'* && "$value" != *$'\r'*         && -f "$value" && -r "$value" ]] || {
        printf 'lockscreen wallpaper must be a readable absolute local file\n' >&2
        exit 2
    }
    resolved="$(readlink -f -- "$value" 2>/dev/null || true)"
    [[ -n "$resolved" && "$resolved" == /* && -f "$resolved" && -r "$resolved" ]] || {
        printf 'lockscreen wallpaper could not be resolved\n' >&2
        exit 2
    }
    printf '%s' "$resolved"
}

set_lockscreen_wallpaper() {
    local path
    path="$(normalize_lockscreen_wallpaper_path "$1")"
    [[ -n "$path" ]] || {
        printf 'lockscreen wallpaper is required\n' >&2
        exit 2
    }
    new_tmp
    jq --arg path "$path" '
        .lockscreen_wallpaper_path = $path
        | .lockscreen_background = "wallpaper"
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

validate_lockscreen_weather_units() {
    local value="$1"
    if ! jq -e -n \
        --arg value "$value" \
        --argjson allowed "$LOCKSCREEN_WEATHER_UNITS_JSON" \
        '$allowed | index($value) != null' >/dev/null 2>&1; then
        printf 'invalid lockscreen weather units: %s\n' "$value" >&2
        exit 2
    fi
}

normalize_lockscreen_weather_location() {
    local value="$1" normalized
    normalized="$(jq -nr --arg value "$value" '$value | gsub("^\\s+|\\s+$"; "")')"
    if ! jq -e -n --arg value "$normalized" '
        ($value | explode) as $points
        | ($points | length) <= 96
        and ($points | all(. >= 32 and (. < 127 or . > 159)))
    ' >/dev/null 2>&1; then
        printf 'lockscreen weather location must be at most 96 Unicode code points with no control characters\n' >&2
        exit 2
    fi
    printf '%s' "$normalized"
}

set_lockscreen_weather_location() {
    local normalized
    normalized="$(normalize_lockscreen_weather_location "$1")"
    new_tmp
    jq --arg value "$normalized" '.lockscreen_weather_location = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

normalize_lockscreen_layout_json() {
    local value="$1"
    jq -ce -n \
        --argjson candidate "$value" \
        --argjson keys "$LOCKSCREEN_LAYOUT_KEYS_JSON" '
        def allowed_keys: ["color", "opacity", "scale", "stretch_x", "stretch_y", "x", "y"];
        if (
            ($candidate | type) == "object"
            and (($candidate | keys | sort) == ($keys | sort))
            and all($keys[];
                . as $key
                | ($candidate[$key] | type) == "object"
                and (($candidate[$key] | keys - allowed_keys | length) == 0)
                and ($candidate[$key].x | type) == "number"
                and ($candidate[$key].y | type) == "number"
                and (($candidate[$key].scale // 1) | type) == "number"
                and (($candidate[$key].stretch_x // 1) | type) == "number"
                and (($candidate[$key].stretch_y // 1) | type) == "number"
                and (($candidate[$key].opacity // 100) | type) == "number"
                and (($candidate[$key] | has("color") | not)
                    or (($candidate[$key].color | type) == "string"
                        and ($candidate[$key].color == "auto"
                            or ($candidate[$key].color | test("^#[0-9A-Fa-f]{6}$")))))
                and (($candidate[$key].scale // 1) >= 0.50)
                and (($candidate[$key].scale // 1) <= 100.00)
                and (($candidate[$key].stretch_x // 1) >= 0.25)
                and (($candidate[$key].stretch_x // 1) <= 4.00)
                and (($candidate[$key].stretch_y // 1) >= 0.25)
                and (($candidate[$key].stretch_y // 1) <= 4.00)
                and (($candidate[$key].opacity // 100) >= 5)
                and (($candidate[$key].opacity // 100) <= 100)
                and (if $key == "password" then
                    $candidate[$key].x >= 0.15 and $candidate[$key].x <= 0.85
                    and $candidate[$key].y >= 0.20 and $candidate[$key].y <= 0.86
                else
                    $candidate[$key].x >= 0.05 and $candidate[$key].x <= 0.95
                    and $candidate[$key].y >= 0.08 and $candidate[$key].y <= 0.92
                end)
            )
        ) then
            reduce $keys[] as $key ({};
                .[$key] = {
                    x: $candidate[$key].x,
                    y: $candidate[$key].y,
                    scale: ($candidate[$key].scale // 1),
                    stretch_x: ($candidate[$key].stretch_x // 1),
                    stretch_y: ($candidate[$key].stretch_y // 1),
                    opacity: ($candidate[$key].opacity // 100),
                    color: ($candidate[$key].color // "auto")
                })
        else
            error("invalid lockscreen layout")
        end
    '
}

normalize_lockscreen_custom_images_json() {
    local value="$1" normalized count index path resolved
    if ! normalized="$(jq -ce -n \
        --argjson candidate "$value" \
        --argjson maximum "$LOCKSCREEN_CUSTOM_IMAGE_MAX" \
        --argjson spawns "$LOCKSCREEN_CUSTOM_IMAGE_SPAWNS_JSON" '
        def keys_ok: ["id", "opacity", "path", "rotation", "scale", "spawn_animation", "stretch_x", "stretch_y", "visible", "x", "y"];
        if (($candidate | type) == "array"
            and ($candidate | length) <= $maximum
            and ([ $candidate[].id ] | length) == ([ $candidate[].id ] | unique | length)
            and all($candidate[];
                (. | type) == "object"
                and ((. | keys - keys_ok | length) == 0)
                and (.id | type) == "string"
                and (.id | test("^image-[A-Za-z0-9_-]{1,64}$"))
                and (.path | type) == "string"
                and (.path | startswith("/"))
                and (.path | contains("://") | not)
                and (.path | test("[\u0000-\u001f\u007f-\u009f]") | not)
                and (.x | type) == "number" and .x >= 0.05 and .x <= 0.95
                and (.y | type) == "number" and .y >= 0.08 and .y <= 0.92
                and (.scale | type) == "number" and .scale >= 0.50 and .scale <= 100.00
                and (.stretch_x | type) == "number" and .stretch_x >= 0.25 and .stretch_x <= 4.00
                and (.stretch_y | type) == "number" and .stretch_y >= 0.25 and .stretch_y <= 4.00
                and (.opacity | type) == "number" and .opacity >= 5 and .opacity <= 100
                and ((.rotation // 0) | type) == "number"
                and (.rotation // 0) >= -180 and (.rotation // 0) <= 180
                and ((.spawn_animation // "none") | type) == "string"
                and ((.spawn_animation // "none") as $spawn | ($spawns | index($spawn) != null))
                and (.visible | type) == "boolean"))
        then [$candidate[] | . + {
            rotation: (.rotation // 0),
            spawn_animation: (.spawn_animation // "none")
        }]
        else error("invalid custom images") end
    ' 2>/dev/null)"; then
        printf 'invalid lockscreen custom images\n' >&2
        exit 2
    fi

    count="$(jq -r 'length' <<<"$normalized")"
    for ((index = 0; index < count; ++index)); do
        path="$(jq -r --argjson index "$index" '.[$index].path' <<<"$normalized")"
        [[ -f "$path" && -r "$path" ]] || {
            printf 'lockscreen custom image must be a readable absolute local file\n' >&2
            exit 2
        }
        resolved="$(readlink -f -- "$path" 2>/dev/null || true)"
        [[ -n "$resolved" && "$resolved" == /* && -f "$resolved" && -r "$resolved" ]] || {
            printf 'lockscreen custom image could not be resolved\n' >&2
            exit 2
        }
        normalized="$(jq -c --argjson index "$index" --arg path "$resolved" '.[$index].path = $path' <<<"$normalized")"
    done
    printf '%s' "$normalized"
}


validate_lockscreen_profile_layout_section() {
    local value="$1"
    jq -e -n --argjson candidate "$value" '
        def layout_keys: ["logo", "time", "date", "username", "weather", "password"];
        def valid_color($value):
            ($value | type) == "string"
            and ($value == "auto" or ($value | test("^#[0-9A-Fa-f]{6}$")));
        def valid_transform($value; $password):
            ($value | type) == "object"
            and (($value | keys - ["color", "opacity", "rotation", "scale", "stretch_x", "stretch_y", "x", "y"] | length) == 0)
            and ($value.x | type) == "number"
            and ($value.y | type) == "number"
            and ($value.scale | type) == "number"
            and ($value.stretch_x | type) == "number"
            and ($value.stretch_y | type) == "number"
            and ($value.opacity | type) == "number"
            and ($value.rotation | type) == "number"
            and valid_color($value.color)
            and ($value.x >= (if $password then 0.15 else 0.05 end))
            and ($value.x <= (if $password then 0.85 else 0.95 end))
            and ($value.y >= (if $password then 0.20 else 0.08 end))
            and ($value.y <= (if $password then 0.86 else 0.92 end))
            and ($value.scale >= 0.5 and $value.scale <= 100)
            and ($value.stretch_x >= 0.25 and $value.stretch_x <= 4)
            and ($value.stretch_y >= 0.25 and $value.stretch_y <= 4)
            and ($value.opacity >= 5 and $value.opacity <= 100)
            and ($value.rotation >= -180 and $value.rotation <= 180);
        ($candidate | type) == "object"
        and ($candidate.lockscreen_layout | type) == "object"
        and (($candidate.lockscreen_layout | keys | sort) == (layout_keys | sort))
        and all(layout_keys[]; . as $key | valid_transform($candidate.lockscreen_layout[$key]; $key == "password"))
    ' >/dev/null 2>&1
}

normalize_lockscreen_profile_json() {
    local value="$1" normalized wallpaper count index path resolved zone

    if ! value="$(jq -ce '
        if type != "object" then error("invalid lockscreen profile")
        elif has("lockscreen_password_feedback_mode") then
            del(.lockscreen_password_mask_mode)
        elif has("lockscreen_password_mask_mode") then
            .lockscreen_password_feedback_mode = .lockscreen_password_mask_mode
            | del(.lockscreen_password_mask_mode)
        else
            .lockscreen_password_feedback_mode = "squares"
        end
    ' <<<"$value" 2>/dev/null)"; then
        printf 'invalid lockscreen profile: schema\n' >&2
        return 2
    fi

    if ! validate_lockscreen_profile_layout_section "$value"; then
        printf 'invalid lockscreen profile: layout\n' >&2
        return 2
    fi

    if ! normalized="$(jq -ce -n --argjson candidate "$value" '
        def profile_keys: [
            "lockscreen_animation",
            "lockscreen_background",
            "lockscreen_background_color",
            "lockscreen_background_opacity",
            "lockscreen_background_opacity_previous",
            "lockscreen_blur_style",
            "lockscreen_clock_format",
            "lockscreen_custom_images",
            "lockscreen_custom_texts",
            "lockscreen_entry_transition",
            "lockscreen_entry_transition_duration",
            "lockscreen_layout",
            "lockscreen_overlay_mode",
            "lockscreen_overlay_strength",
            "lockscreen_password_mask_character",
            "lockscreen_password_feedback_mode",
            "lockscreen_show_date",
            "lockscreen_show_logo",
            "lockscreen_show_time",
            "lockscreen_show_username",
            "lockscreen_show_weather",
            "lockscreen_timezone_clocks",
            "lockscreen_visualizer",
            "lockscreen_wallpaper_fit",
            "lockscreen_wallpaper_focal_x",
            "lockscreen_wallpaper_focal_y",
            "lockscreen_wallpaper_path",
            "lockscreen_wallpaper_blur",
            "lockscreen_weather_units"
        ];
        def layout_keys: ["logo", "time", "date", "username", "weather", "password"];
        def valid_color($value):
            ($value | type) == "string"
            and ($value == "auto" or ($value | test("^#[0-9A-Fa-f]{6}$")));
        def valid_transform($value; $password):
            ($value | type) == "object"
            and (($value | keys - ["color", "opacity", "rotation", "scale", "stretch_x", "stretch_y", "x", "y"] | length) == 0)
            and ($value.x | type) == "number"
            and ($value.y | type) == "number"
            and ($value.scale | type) == "number"
            and ($value.stretch_x | type) == "number"
            and ($value.stretch_y | type) == "number"
            and ($value.opacity | type) == "number"
            and ($value.rotation | type) == "number"
            and valid_color($value.color)
            and ($value.x >= (if $password then 0.15 else 0.05 end))
            and ($value.x <= (if $password then 0.85 else 0.95 end))
            and ($value.y >= (if $password then 0.20 else 0.08 end))
            and ($value.y <= (if $password then 0.86 else 0.92 end))
            and ($value.scale >= 0.5 and $value.scale <= 100)
            and ($value.stretch_x >= 0.25 and $value.stretch_x <= 4)
            and ($value.stretch_y >= 0.25 and $value.stretch_y <= 4)
            and ($value.opacity >= 5 and $value.opacity <= 100)
            and ($value.rotation >= -180 and $value.rotation <= 180);
        def no_controls($value):
            ($value | explode | all(. >= 32 and (. < 127 or . > 159)));
        def valid_optional_path($value):
            ($value | type) == "string"
            and ($value == "" or (
                ($value | startswith("/"))
                and ($value | contains("://") | not)
                and no_controls($value)
            ));
        def valid_custom_images($items):
            ($items | type) == "array"
            and ($items | length) <= 12
            and ([ $items[].id ] | length) == ([ $items[].id ] | unique | length)
            and all($items[];
                (. | type) == "object"
                and ((. | keys - ["id", "opacity", "path", "rotation", "scale", "spawn_animation", "spawn_timing", "stretch_x", "stretch_y", "visible", "x", "y"] | length) == 0)
                and (.id | type) == "string" and (.id | test("^image-[A-Za-z0-9_-]{1,64}$"))
                and valid_optional_path(.path) and (.path != "")
                and (.x | type) == "number" and .x >= 0.05 and .x <= 0.95
                and (.y | type) == "number" and .y >= 0.08 and .y <= 0.92
                and (.scale | type) == "number" and .scale >= 0.5 and .scale <= 100
                and (.stretch_x | type) == "number" and .stretch_x >= 0.25 and .stretch_x <= 4
                and (.stretch_y | type) == "number" and .stretch_y >= 0.25 and .stretch_y <= 4
                and (.opacity | type) == "number" and .opacity >= 5 and .opacity <= 100
                and (.rotation | type) == "number" and .rotation >= -180 and .rotation <= 180
                and (.spawn_animation | type) == "string"
                and (.spawn_animation as $spawn | ["none", "pixel-warp", "closest-edge", "top", "bottom", "left", "right"] | index($spawn) != null)
                and (.spawn_timing | type) == "string"
                and (.spawn_timing as $timing | ["during-logo", "after-logo"] | index($timing) != null)
                and (.visible | type) == "boolean");
        def valid_timezone_clocks($items):
            ($items | type) == "array"
            and ($items | length) <= 12
            and ([ $items[].id ] | length) == ([ $items[].id ] | unique | length)
            and all($items[];
                (. | type) == "object"
                and ((. | keys - ["color", "format", "id", "opacity", "rotation", "scale", "show_label", "stretch_x", "stretch_y", "timezone", "visible", "x", "y"] | length) == 0)
                and (.id | type) == "string" and (.id | test("^timezone-[A-Za-z0-9_-]{1,64}$"))
                and (.timezone | type) == "string" and (.timezone | length) > 0
                and (.timezone | startswith("/") | not) and (.timezone | contains("..") | not)
                and no_controls(.timezone)
                and (.format == "24h" or .format == "12h")
                and (.show_label | type) == "boolean"
                and (.x | type) == "number" and .x >= 0.05 and .x <= 0.95
                and (.y | type) == "number" and .y >= 0.08 and .y <= 0.92
                and (.scale | type) == "number" and .scale >= 0.5 and .scale <= 100
                and (.stretch_x | type) == "number" and .stretch_x >= 0.25 and .stretch_x <= 4
                and (.stretch_y | type) == "number" and .stretch_y >= 0.25 and .stretch_y <= 4
                and (.opacity | type) == "number" and .opacity >= 5 and .opacity <= 100
                and (.rotation | type) == "number" and .rotation >= -180 and .rotation <= 180
                and valid_color(.color)
                and (.visible | type) == "boolean");
        def valid_custom_texts($items):
            ($items | type) == "array"
            and ($items | length) <= 12
            and ([ $items[].id ] | length) == ([ $items[].id ] | unique | length)
            and all($items[];
                (. | type) == "object"
                and ((. | keys - ["alignment", "color", "id", "opacity", "randomize", "rotation", "scale", "stretch_x", "stretch_y", "text", "variants", "visible", "x", "y"] | length) == 0)
                and (.id | type) == "string" and (.id | test("^text-[A-Za-z0-9_-]{1,64}$"))
                and (.text | type) == "string" and (.text | length) <= 4096
                and (.variants | type) == "array" and (.variants | length) <= 32
                and all(.variants[]; type == "string" and length <= 4096)
                and (.randomize | type) == "boolean"
                and (.alignment as $alignment | ["left", "center", "right"] | index($alignment) != null)
                and (.x | type) == "number" and .x >= 0.05 and .x <= 0.95
                and (.y | type) == "number" and .y >= 0.08 and .y <= 0.92
                and (.scale | type) == "number" and .scale >= 0.5 and .scale <= 100
                and (.stretch_x | type) == "number" and .stretch_x >= 0.25 and .stretch_x <= 4
                and (.stretch_y | type) == "number" and .stretch_y >= 0.25 and .stretch_y <= 4
                and (.opacity | type) == "number" and .opacity >= 5 and .opacity <= 100
                and (.rotation | type) == "number" and .rotation >= -180 and .rotation <= 180
                and valid_color(.color)
                and (.visible | type) == "boolean");
        def valid_visualizer($value):
            ($value | type) == "object"
            and (($value | keys - ["bands", "bend", "color", "enabled", "gap", "height", "opacity", "performance", "rotation", "scale", "sensitivity", "shape", "stretch_x", "stretch_y", "x", "y"] | length) == 0)
            and ($value.enabled | type) == "boolean"
            and ($value.x | type) == "number" and $value.x >= 0.05 and $value.x <= 0.95
            and ($value.y | type) == "number" and $value.y >= 0.08 and $value.y <= 0.92
            and ($value.scale | type) == "number" and $value.scale >= 0.5 and $value.scale <= 100
            and ($value.stretch_x | type) == "number" and $value.stretch_x >= 0.25 and $value.stretch_x <= 4
            and ($value.stretch_y | type) == "number" and $value.stretch_y >= 0.25 and $value.stretch_y <= 4
            and ($value.opacity | type) == "number" and $value.opacity >= 5 and $value.opacity <= 100
            and ($value.rotation | type) == "number" and $value.rotation >= -180 and $value.rotation <= 180
            and valid_color($value.color)
            and ($value.bands | type) == "number" and ($value.bands | floor) == $value.bands and $value.bands >= 4 and $value.bands <= 64
            and ($value.gap | type) == "number" and ($value.gap | floor) == $value.gap and $value.gap >= 0 and $value.gap <= 24
            and ($value.height | type) == "number" and ($value.height | floor) == $value.height and $value.height >= 25 and $value.height <= 300
            and ($value.sensitivity | type) == "number" and ($value.sensitivity | floor) == $value.sensitivity and $value.sensitivity >= 25 and $value.sensitivity <= 300
            and (["straight", "arc", "circle"] | index($value.shape) != null)
            and ($value.bend | type) == "number" and ($value.bend | floor) == $value.bend and $value.bend >= -2000 and $value.bend <= 2000
            and (["balanced", "responsive", "high"] | index($value.performance) != null);
        if
            ($candidate | type) == "object"
            and (($candidate | keys | sort) == (profile_keys | sort))
            and ($candidate.lockscreen_layout | type) == "object"
            and (($candidate.lockscreen_layout | keys | sort) == (layout_keys | sort))
            and all(layout_keys[]; . as $key | valid_transform($candidate.lockscreen_layout[$key]; $key == "password"))
            and ($candidate.lockscreen_show_logo | type) == "boolean"
            and ($candidate.lockscreen_show_time | type) == "boolean"
            and ($candidate.lockscreen_show_date | type) == "boolean"
            and ($candidate.lockscreen_show_username | type) == "boolean"
            and ($candidate.lockscreen_show_weather | type) == "boolean"
            and valid_custom_images($candidate.lockscreen_custom_images)
            and valid_timezone_clocks($candidate.lockscreen_timezone_clocks)
            and valid_custom_texts($candidate.lockscreen_custom_texts)
            and valid_visualizer($candidate.lockscreen_visualizer)
            and (["black", "wallpaper", "color"] | index($candidate.lockscreen_background) != null)
            and ($candidate.lockscreen_background_color | type) == "string"
            and ($candidate.lockscreen_background_color | test("^#[0-9A-Fa-f]{6}$"))
            and valid_optional_path($candidate.lockscreen_wallpaper_path)
            and ($candidate.lockscreen_background != "wallpaper" or $candidate.lockscreen_wallpaper_path != "")
            and (["cover", "contain"] | index($candidate.lockscreen_wallpaper_fit) != null)
            and ($candidate.lockscreen_wallpaper_focal_x | type) == "number" and $candidate.lockscreen_wallpaper_focal_x >= 0 and $candidate.lockscreen_wallpaper_focal_x <= 1
            and ($candidate.lockscreen_wallpaper_focal_y | type) == "number" and $candidate.lockscreen_wallpaper_focal_y >= 0 and $candidate.lockscreen_wallpaper_focal_y <= 1
            and ($candidate.lockscreen_background_opacity | type) == "number" and ($candidate.lockscreen_background_opacity | floor) == $candidate.lockscreen_background_opacity and $candidate.lockscreen_background_opacity >= 0 and $candidate.lockscreen_background_opacity <= 100
            and ($candidate.lockscreen_background_opacity_previous | type) == "number" and ($candidate.lockscreen_background_opacity_previous | floor) == $candidate.lockscreen_background_opacity_previous and $candidate.lockscreen_background_opacity_previous >= 0 and $candidate.lockscreen_background_opacity_previous <= 100
            and (["none", "dark", "light"] | index($candidate.lockscreen_overlay_mode) != null)
            and ($candidate.lockscreen_overlay_strength | type) == "number" and ($candidate.lockscreen_overlay_strength | floor) == $candidate.lockscreen_overlay_strength and $candidate.lockscreen_overlay_strength >= 0 and $candidate.lockscreen_overlay_strength <= 100
            and ($candidate.lockscreen_wallpaper_blur | type) == "number" and ($candidate.lockscreen_wallpaper_blur | floor) == $candidate.lockscreen_wallpaper_blur and $candidate.lockscreen_wallpaper_blur >= 0 and $candidate.lockscreen_wallpaper_blur <= 200
            and (["smooth", "pixelated"] | index($candidate.lockscreen_blur_style) != null)
            and (["auto", "fahrenheit", "celsius"] | index($candidate.lockscreen_weather_units) != null)
            and (["random", "swarm", "edges", "center", "split", "off"] | index($candidate.lockscreen_animation) != null)
            and (["fade", "pixel", "edges", "wipe"] | index($candidate.lockscreen_entry_transition) != null)
            and ($candidate.lockscreen_entry_transition_duration | type) == "number"
            and ($candidate.lockscreen_entry_transition_duration | floor) == $candidate.lockscreen_entry_transition_duration
            and $candidate.lockscreen_entry_transition_duration >= 800 and $candidate.lockscreen_entry_transition_duration <= 6000
            and (["squares", "dots", "custom", "sparks", "mini-flash", "hidden"] | index($candidate.lockscreen_password_feedback_mode) != null)
            and ($candidate.lockscreen_password_mask_character | type) == "string"
            and (($candidate.lockscreen_password_mask_character | explode | length) == 1)
            and (($candidate.lockscreen_password_mask_character | explode | .[0]) > 32)
            and ((($candidate.lockscreen_password_mask_character | explode | .[0]) < 127) or (($candidate.lockscreen_password_mask_character | explode | .[0]) > 159))
            and (["24h", "12h"] | index($candidate.lockscreen_clock_format) != null)
        then $candidate else error("invalid lockscreen profile") end
    ' 2>/dev/null)"; then
        printf 'invalid lockscreen profile: schema\n' >&2
        return 2
    fi

    wallpaper="$(jq -r '.lockscreen_wallpaper_path' <<<"$normalized")"
    if [[ -n "$wallpaper" ]]; then
        [[ -f "$wallpaper" && -r "$wallpaper" ]] || {
            printf 'lockscreen wallpaper must be a readable absolute local file\n' >&2
            return 2
        }
        resolved="$(readlink -f -- "$wallpaper" 2>/dev/null || true)"
        [[ -n "$resolved" && -f "$resolved" && -r "$resolved" ]] || {
            printf 'lockscreen wallpaper could not be resolved\n' >&2
            return 2
        }
        normalized="$(jq -c --arg path "$resolved" '.lockscreen_wallpaper_path = $path' <<<"$normalized")"
    fi

    count="$(jq -r '.lockscreen_custom_images | length' <<<"$normalized")"
    for ((index = 0; index < count; ++index)); do
        path="$(jq -r --argjson index "$index" '.lockscreen_custom_images[$index].path' <<<"$normalized")"
        [[ -f "$path" && -r "$path" ]] || {
            printf 'lockscreen custom media must be a readable absolute local file\n' >&2
            return 2
        }
        resolved="$(readlink -f -- "$path" 2>/dev/null || true)"
        [[ -n "$resolved" && -f "$resolved" && -r "$resolved" ]] || {
            printf 'lockscreen custom media could not be resolved\n' >&2
            return 2
        }
        normalized="$(jq -c --argjson index "$index" --arg path "$resolved" '.lockscreen_custom_images[$index].path = $path' <<<"$normalized")"
    done

    count="$(jq -r '.lockscreen_timezone_clocks | length' <<<"$normalized")"
    for ((index = 0; index < count; ++index)); do
        zone="$(jq -r --argjson index "$index" '.lockscreen_timezone_clocks[$index].timezone' <<<"$normalized")"
        [[ -f "/usr/share/zoneinfo/$zone" ]] || {
            printf 'lockscreen timezone is unavailable: %s\n' "$zone" >&2
            return 2
        }
    done

    printf '%s' "$normalized"
}

normalize_lockscreen_monitor_overrides_json() {
    local value="$1" candidate result key profile normalized
    if ! candidate="$(jq -ce 'if type == "object" then . else error("invalid overrides") end' <<<"$value" 2>/dev/null)"; then
        printf 'invalid lockscreen monitor overrides\n' >&2
        return 2
    fi

    result='{}'
    while IFS= read -r key; do
        if ! jq -e -n --arg key "$key" '
            ($key | explode | length) >= 1
            and ($key | explode | length) <= 128
            and all($key | explode[]; . >= 32 and (. < 127 or . > 159))
        ' >/dev/null 2>&1; then
            printf 'invalid lockscreen monitor name\n' >&2
            return 2
        fi
        profile="$(jq -c --arg key "$key" '.[$key]' <<<"$candidate")"
        normalized="$(normalize_lockscreen_profile_json "$profile")" || return $?
        result="$(jq -c --arg key "$key" --argjson profile "$normalized" '. + {($key): $profile}' <<<"$result")"
    done < <(jq -r 'keys[]' <<<"$candidate")

    printf '%s' "$result"
}

normalize_lockscreen_monitor_profiles_json() {
    normalize_lockscreen_monitor_overrides_json "$1"
}

normalize_lockscreen_saved_profiles_json() {
    local value="$1" candidate count index entry profile normalized result='[]'

    if ! candidate="$(jq -ce -n \
        --argjson candidate "$value" \
        --argjson maximum "$LOCKSCREEN_SAVED_PROFILE_MAX" '
        def valid_name($value):
            ($value | type) == "string"
            and ($value | explode | length) >= 1
            and ($value | explode | length) <= 64
            and ($value | test("[^[:space:]]"))
            and ($value | test("[[:cntrl:]]") | not);
        if
            ($candidate | type) == "array"
            and ($candidate | length) <= $maximum
            and all($candidate[];
                (. | type) == "object"
                and ((. | keys | sort) == (["id", "name", "profile"] | sort))
                and (.id | type) == "string"
                and (.id | test("^profile-[A-Za-z0-9_-]{1,64}$"))
                and valid_name(.name)
                and (.profile | type) == "object")
            and ([ $candidate[].id ] | length) == ([ $candidate[].id ] | unique | length)
            and ([ $candidate[].name | ascii_downcase ] | length)
                == ([ $candidate[].name | ascii_downcase ] | unique | length)
        then $candidate else error("invalid saved lockscreen profiles") end
    ' 2>/dev/null)"; then
        printf 'invalid saved lockscreen profiles\n' >&2
        return 2
    fi

    count="$(jq -r 'length' <<<"$candidate")"
    for ((index = 0; index < count; ++index)); do
        entry="$(jq -c --argjson index "$index" '.[$index]' <<<"$candidate")"
        profile="$(jq -c '.profile' <<<"$entry")"
        normalized="$(normalize_lockscreen_profile_json "$profile")" || return $?
        entry="$(jq -c --argjson profile "$normalized" '.profile = $profile' <<<"$entry")"
        result="$(jq -c --argjson entry "$entry" '. + [$entry]' <<<"$result")"
    done

    printf '%s' "$result"
}

save_lockscreen_saved_profiles() {
    local saved_profiles

    saved_profiles="$(normalize_lockscreen_saved_profiles_json "$1")" || return $?
    new_tmp
    jq --argjson saved_profiles "$saved_profiles" '
        .lockscreen_saved_profiles = $saved_profiles
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

save_lockscreen_editor_profiles() {
    local monitor_profiles last_edited saved_profiles=''
    local has_saved_profiles=false

    monitor_profiles="$(normalize_lockscreen_monitor_profiles_json "$1")" || return $?
    last_edited="$(normalize_lockscreen_profile_json "$2")" || return $?
    if (( $# >= 3 )); then
        saved_profiles="$(normalize_lockscreen_saved_profiles_json "$3")" || return $?
        has_saved_profiles=true
    fi

    new_tmp
    if [[ "$has_saved_profiles" == true ]]; then
        jq --argjson monitor_profiles "$monitor_profiles" \
            --argjson last_edited "$last_edited" \
            --argjson saved_profiles "$saved_profiles" '
            . + $last_edited
            | .lockscreen_monitor_profiles = $monitor_profiles
            | .lockscreen_last_edited_profile = $last_edited
            | .lockscreen_saved_profiles = $saved_profiles
            | del(.lockscreen_monitor_overrides, .lockscreen_password_mask_mode)
        ' "$STATE_FILE" >"$TMP_FILE"
    else
        jq --argjson monitor_profiles "$monitor_profiles" \
            --argjson last_edited "$last_edited" '
            . + $last_edited
            | .lockscreen_monitor_profiles = $monitor_profiles
            | .lockscreen_last_edited_profile = $last_edited
            | del(.lockscreen_monitor_overrides, .lockscreen_password_mask_mode)
        ' "$STATE_FILE" >"$TMP_FILE"
    fi
    commit_tmp
}

validate_lockscreen_layout() {
    local normalized
    if ! normalized="$(normalize_lockscreen_layout_json "$1" 2>/dev/null)"; then
        printf 'invalid lockscreen layout\n' >&2
        exit 2
    fi
}

save_lockscreen_layout() {
    local normalized
    if ! normalized="$(normalize_lockscreen_layout_json "$1" 2>/dev/null)"; then
        printf 'invalid lockscreen layout\n' >&2
        exit 2
    fi
    new_tmp
    jq --argjson value "$normalized" '.lockscreen_layout = $value' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

validate_lockscreen_editor_visibility() {
    local value="$1"
    if ! jq -e -n \
        --argjson candidate "$value" \
        --argjson keys "$LOCKSCREEN_LAYOUT_KEYS_JSON" '
        ($candidate | type) == "object"
        and (($candidate | keys | sort) == ($keys | sort))
        and all($keys[]; . as $key | ($candidate[$key] | type) == "boolean")
        and $candidate.password == true
    ' >/dev/null 2>&1; then
        printf 'invalid lockscreen editor visibility\n' >&2
        exit 2
    fi
}

save_lockscreen_editor() {
    local normalized visibility="$2" background="$3" background_color="${4,,}" wallpaper="$5"
    local wallpaper_fit="${6:-cover}"
    local focal_x="${7:-0.5}"
    local focal_y="${8:-0.5}"
    local overlay_mode="${9:-none}"
    local overlay_strength="${10:-0}"
    local wallpaper_blur="${11:-10}"
    local weather_units="${12:-auto}"
    local custom_images_input="${13:-[]}"
    local visualizer_input="${14:-$LOCKSCREEN_VISUALIZER_DEFAULT_JSON}"
    local background_opacity_input="${15:-100}"
    local entry_transition_input="${16:-}"
    local entry_transition_duration_input="${17:-1800}"
    local background_opacity_previous_input="${18:-100}"
    local blur_style="${19:-pixelated}"
    local custom_images visualizer background_opacity background_opacity_previous entry_transition entry_transition_duration
    if ! normalized="$(normalize_lockscreen_layout_json "$1" 2>/dev/null)"; then
        printf 'invalid lockscreen layout\n' >&2
        exit 2
    fi
    custom_images="$(normalize_lockscreen_custom_images_json "$custom_images_input")"
    visualizer="$(normalize_lockscreen_visualizer_json "$visualizer_input")"
    background_opacity="$(normalize_percent_integer "$background_opacity_input" 'lockscreen background opacity')"
    background_opacity_previous="$(normalize_percent_integer "$background_opacity_previous_input" 'lockscreen previous background opacity')"
    validate_int_range "$entry_transition_duration_input" 800 6000 'lockscreen entry transition duration'
    entry_transition_duration=$((10#$entry_transition_duration_input))
    if [[ -n "$entry_transition_input" ]]; then
        entry_transition="$entry_transition_input"
        validate_lockscreen_entry_transition "$entry_transition"
    else
        entry_transition="$(jq -r '.lockscreen_entry_transition // "fade"' "$STATE_FILE")"
        if ! jq -e -n --arg value "$entry_transition" \
            --argjson allowed "$LOCKSCREEN_ENTRY_TRANSITIONS_JSON" \
            '$allowed | index($value) != null' >/dev/null 2>&1; then
            entry_transition="fade"
        fi
    fi
    validate_lockscreen_editor_visibility "$visibility"
    validate_lockscreen_background "$background"
    validate_lockscreen_hex_color "$background_color" 'lockscreen background color'
    validate_lockscreen_wallpaper_fit "$wallpaper_fit"
    validate_lockscreen_overlay_mode "$overlay_mode"
    validate_lockscreen_blur_style "$blur_style"
    validate_lockscreen_weather_units "$weather_units"
    focal_x="$(normalize_unit_interval "$focal_x" 'lockscreen wallpaper focal x')"
    focal_y="$(normalize_unit_interval "$focal_y" 'lockscreen wallpaper focal y')"
    overlay_strength="$(normalize_percent_integer "$overlay_strength" 'lockscreen overlay strength')"
    wallpaper_blur="$(normalize_lockscreen_blur_integer "$wallpaper_blur" 'lockscreen wallpaper blur')"
    wallpaper="$(normalize_lockscreen_wallpaper_path "$wallpaper")"
    if [[ "$background" == 'wallpaper' && -z "$wallpaper" ]]; then
        printf 'wallpaper background requires a selected local image\n' >&2
        exit 2
    fi
    new_tmp
    jq \
        --argjson layout "$normalized" \
        --argjson visibility "$visibility" \
        --arg background "$background" \
        --arg background_color "$background_color" \
        --arg wallpaper "$wallpaper" \
        --arg wallpaper_fit "$wallpaper_fit" \
        --argjson focal_x "$focal_x" \
        --argjson focal_y "$focal_y" \
        --arg overlay_mode "$overlay_mode" \
        --argjson overlay_strength "$overlay_strength" \
        --argjson wallpaper_blur "$wallpaper_blur" \
        --arg blur_style "$blur_style" \
        --arg weather_units "$weather_units" \
        --argjson custom_images "$custom_images" \
        --argjson visualizer "$visualizer" \
        --argjson background_opacity "$background_opacity" \
        --argjson background_opacity_previous "$background_opacity_previous" \
        --arg entry_transition "$entry_transition" \
        --argjson entry_transition_duration "$entry_transition_duration" '
        .lockscreen_layout = $layout
        | .lockscreen_custom_images = $custom_images
        | .lockscreen_visualizer = $visualizer
        | .lockscreen_background_opacity = $background_opacity
        | .lockscreen_background_opacity_previous = $background_opacity_previous
        | .lockscreen_entry_transition = $entry_transition
        | .lockscreen_entry_transition_duration = $entry_transition_duration
        | .lockscreen_show_logo = $visibility.logo
        | .lockscreen_show_time = $visibility.time
        | .lockscreen_show_date = $visibility.date
        | .lockscreen_show_username = $visibility.username
        | .lockscreen_show_weather = $visibility.weather
        | .lockscreen_background = $background
        | .lockscreen_background_color = $background_color
        | .lockscreen_wallpaper_path = $wallpaper
        | .lockscreen_wallpaper_fit = $wallpaper_fit
        | .lockscreen_wallpaper_focal_x = $focal_x
        | .lockscreen_wallpaper_focal_y = $focal_y
        | .lockscreen_overlay_mode = $overlay_mode
        | .lockscreen_overlay_strength = $overlay_strength
        | .lockscreen_wallpaper_blur = $wallpaper_blur
        | .lockscreen_blur_style = $blur_style
        | .lockscreen_weather_units = $weather_units
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}
reset_lockscreen_presentation() {
    new_tmp
    jq --argjson layout "$LOCKSCREEN_LAYOUT_DEFAULT_JSON" \
        --argjson visualizer "$LOCKSCREEN_VISUALIZER_DEFAULT_JSON" '
        .lockscreen_animation = "split"
        | .lockscreen_entry_transition = "fade"
        | .lockscreen_entry_transition_duration = 1800
        | .lockscreen_logo_physics_hz = 30
        | .lockscreen_audio_reactive = true
        | .lockscreen_mouse_interactive = true
        | .lockscreen_show_logo = true
        | .lockscreen_show_time = false
        | .lockscreen_show_date = false
        | .lockscreen_show_username = false
        | .lockscreen_show_weather = false
        | .lockscreen_background = "black"
        | .lockscreen_background_color = "#000000"
        | .lockscreen_wallpaper_path = ""
        | .lockscreen_wallpaper_fit = "cover"
        | .lockscreen_wallpaper_focal_x = 0.5
        | .lockscreen_wallpaper_focal_y = 0.5
        | .lockscreen_overlay_mode = "none"
        | .lockscreen_overlay_strength = 0
        | .lockscreen_wallpaper_blur = 10
        | .lockscreen_blur_style = "pixelated"
        | .lockscreen_weather_units = "auto"
        | .lockscreen_weather_location = ""
        | .lockscreen_layout = $layout
        | .lockscreen_custom_images = []
        | .lockscreen_visualizer = $visualizer
        | .lockscreen_background_opacity = 100
        | .lockscreen_background_opacity_previous = 100
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_workspace_numbers() {
    local value="$1" enabled
    case "$value" in
        1|true|on) enabled=true ;;
        0|false|off) enabled=false ;;
        *)
            printf 'workspace numbers must be true or false\n' >&2
            exit 2
            ;;
    esac
    new_tmp
    jq --argjson enabled "$enabled" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | .bar_appearance.workspace_numbers_enabled = $enabled
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_workspace_icon_style() {
    local style="$1"
    validate_workspace_icon_style "$style"
    new_tmp
    jq --arg style "$style" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | .bar_appearance.workspace_icon_style = $style
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_workspace_style() {
    local style="$1"
    validate_workspace_style "$style"
    new_tmp
    jq --arg style "$style" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | .bar_appearance.workspace_style = $style
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_workspace_custom_label() {
    local value="$1"
    validate_identity_label "$value" 'workspace custom label'
    new_tmp
    jq --arg value "$value" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | .bar_appearance.workspace_custom_label = $value
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

clear_workspace_custom_label() {
    new_tmp
    jq '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | del(.bar_appearance.workspace_custom_label)
        | if (.bar_appearance | length) == 0 then del(.bar_appearance) else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_workspace_override() {
    local workspace="$1" value="$2"
    validate_int_range "$workspace" 1 10 'workspace'
    validate_identity_label "$value" 'workspace override'
    new_tmp
    jq \
        --arg workspace "$workspace" \
        --arg value "$value" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | .bar_appearance.workspace_overrides = (if (.bar_appearance.workspace_overrides | type) == "object"
            then .bar_appearance.workspace_overrides else {} end)
        | .bar_appearance.workspace_overrides[$workspace] = $value
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

clear_workspace_override() {
    local workspace="$1"
    validate_int_range "$workspace" 1 10 'workspace'
    new_tmp
    jq --arg workspace "$workspace" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | .bar_appearance.workspace_overrides = (if (.bar_appearance.workspace_overrides | type) == "object"
            then .bar_appearance.workspace_overrides else {} end)
        | del(.bar_appearance.workspace_overrides[$workspace])
        | if (.bar_appearance.workspace_overrides | length) == 0
            then del(.bar_appearance.workspace_overrides) else . end
        | if (.bar_appearance | length) == 0 then del(.bar_appearance) else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

clear_workspace_overrides() {
    new_tmp
    jq '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | del(.bar_appearance.workspace_overrides)
        | if (.bar_appearance | length) == 0 then del(.bar_appearance) else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_ai_bar_visible() {
    local visible
    visible="$(parse_bool "$1" 'AI bar visibility')"
    new_tmp
    jq --argjson visible "$visible" '.ai_bar_visible = $visible' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_bar_workspace_visible() {
    local workspace="$1" value="$2" visible
    validate_int_range "$workspace" 1 10 'workspace'
    visible="$(parse_bool "$value" 'workspace bar visibility')"
    new_tmp
    jq \
        --argjson workspace "$workspace" \
        --argjson visible "$visible" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | ((if (.bar_appearance.hidden_workspaces | type) == "array"
            then .bar_appearance.hidden_workspaces else [] end)
            | map(tonumber? // empty)
            | map(select(. >= 1 and . <= 10))
            | unique | sort) as $current
        | (if $visible
            then ($current | map(select(. != $workspace)))
            else (($current + [$workspace]) | unique | sort)
          end) as $next
        | if ($next | length) == 0
            then del(.bar_appearance.hidden_workspaces)
            else .bar_appearance.hidden_workspaces = $next
          end
        | if (.bar_appearance | length) == 0 then del(.bar_appearance) else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_launcher_icon() {
    local value="$1"
    validate_identity_label "$value" 'launcher icon'
    new_tmp
    jq --arg value "$value" '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | .bar_appearance.launcher_icon = $value
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_launcher_icon() {
    new_tmp
    jq '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | del(.bar_appearance.launcher_icon)
        | if (.bar_appearance | length) == 0 then del(.bar_appearance) else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_workspace_icons() {
    new_tmp
    jq '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | del(
            .bar_appearance.workspace_style,
            .bar_appearance.workspace_numbers_enabled,
            .bar_appearance.workspace_icon_style,
            .bar_appearance.workspace_custom_label,
            .bar_appearance.workspace_overrides
        )
        | if (.bar_appearance | length) == 0 then del(.bar_appearance) else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_bar_icons() {
    new_tmp
    jq '
        .bar_appearance = (if (.bar_appearance | type) == "object" then .bar_appearance else {} end)
        | del(
            .bar_appearance.workspace_style,
            .bar_appearance.workspace_numbers_enabled,
            .bar_appearance.workspace_icon_style,
            .bar_appearance.workspace_custom_label,
            .bar_appearance.workspace_overrides,
            .bar_appearance.launcher_icon
        )
        | if (.bar_appearance | length) == 0 then del(.bar_appearance) else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

lock_size() {
    local monitor="$1" width="$2" height="$3"
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    validate_int_range "$width" "$MIN_WIDTH" "$MAX_WIDTH" 'width'
    validate_int_range "$height" "$MIN_HEIGHT" "$MAX_HEIGHT" 'height'
    new_tmp
    jq \
        --arg monitor "$monitor" \
        --argjson width "$width" \
        --argjson height "$height" \
        --argjson save_version "$SAVE_VERSION" '
        def accepted: type == "object" and
            ((.saved == true and ((.save_version | tonumber?) // 0) >= $save_version) or .locked == true);
        .launcher_sizes = (if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
        | .launcher_sizes[$monitor] = ((if (.launcher_sizes[$monitor] | accepted)
            then .launcher_sizes[$monitor] else {} end) + {
            width:$width,
            height:$height,
            locked:true,
            saved:true
        })
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

unlock_size() {
    local monitor="$1"
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    new_tmp
    jq --arg monitor "$monitor" '
        .launcher_sizes = (if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
        | .launcher_sizes[$monitor] = ((if (.launcher_sizes[$monitor] | type) == "object"
            then .launcher_sizes[$monitor] else {} end)
            | del(.width, .height, .locked))
        | if (.launcher_sizes[$monitor] | length) == 0
            then del(.launcher_sizes[$monitor])
            else .
          end
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_locks() {
    new_tmp
    jq '
        .launcher_sizes = ((if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
            | with_entries(.value = (if (.value | type) == "object"
                then (.value | del(.width, .height, .locked)) else {} end))
            | with_entries(select((.value | length) > 0)))
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_scales() {
    local monitor="$1" text_scale="$2" icon_scale="$3"
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    validate_int_range "$text_scale" "$MIN_TEXT_SCALE" "$MAX_TEXT_SCALE" 'text scale'
    validate_int_range "$icon_scale" "$MIN_ICON_SCALE" "$MAX_ICON_SCALE" 'icon scale'
    new_tmp
    jq \
        --arg monitor "$monitor" \
        --argjson text_scale "$text_scale" \
        --argjson icon_scale "$icon_scale" '
        .launcher_sizes = (if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
        | .launcher_sizes[$monitor] = ((if (.launcher_sizes[$monitor] | type) == "object"
            then .launcher_sizes[$monitor] else {} end) + {
            text_scale:$text_scale,
            icon_scale:$icon_scale
        })
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_centered() {
    local monitor="$1" value="$2" centered
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }

    case "$value" in
        1|true|on) centered=true ;;
        0|false|off) centered=false ;;
        *)
            printf 'centered must be true or false\n' >&2
            exit 2
            ;;
    esac

    new_tmp
    jq \
        --arg monitor "$monitor" \
        --argjson centered "$centered" '
        .launcher_sizes = (if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
        | .launcher_sizes[$monitor] = ((if (.launcher_sizes[$monitor] | type) == "object"
            then .launcher_sizes[$monitor] else {} end) + {
            centered:$centered
        })
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

save_view() {
    local monitor="$1" width="$2" height="$3" text_scale="$4" icon_scale="$5" value="$6" capture_value="${7:-}" centered capture
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    validate_int_range "$width" "$MIN_WIDTH" "$MAX_WIDTH" 'width'
    validate_int_range "$height" "$MIN_HEIGHT" "$MAX_HEIGHT" 'height'
    validate_int_range "$text_scale" "$MIN_TEXT_SCALE" "$MAX_TEXT_SCALE" 'text scale'
    validate_int_range "$icon_scale" "$MIN_ICON_SCALE" "$MAX_ICON_SCALE" 'icon scale'

    case "$value" in
        1|true|on) centered=true ;;
        0|false|off) centered=false ;;
        *)
            printf 'centered must be true or false\n' >&2
            exit 2
            ;;
    esac

    case "$capture_value" in
        ""|keep) capture=null ;;
        1|true|on) capture=true ;;
        0|false|off) capture=false ;;
        *)
            printf 'capture allowed must be true or false\n' >&2
            exit 2
            ;;
    esac

    new_tmp
    jq \
        --arg monitor "$monitor" \
        --argjson width "$width" \
        --argjson height "$height" \
        --argjson text_scale "$text_scale" \
        --argjson icon_scale "$icon_scale" \
        --argjson centered "$centered" \
        --argjson capture "$capture" \
        --argjson save_version "$SAVE_VERSION" '
        .launcher_sizes = (if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
        | .launcher_sizes[$monitor] = (((if (.launcher_sizes[$monitor] | type) == "object"
            then .launcher_sizes[$monitor] else {} end) + {
            width:$width,
            height:$height,
            text_scale:$text_scale,
            icon_scale:$icon_scale,
            centered:$centered,
            saved:true,
            save_version:$save_version
        }) | del(.locked))
        | if $capture == null then . else
            .capture_allowed = (if (.capture_allowed | type) == "object" then .capture_allowed else {} end)
            | .capture_allowed.launcher = $capture
          end
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

flyout_key() {
    case "$1" in
        clipboard) printf 'clipboard_views\n' ;;
        notifications) printf 'notification_views\n' ;;
        quick-settings) printf 'quick_settings_views\n' ;;
        network) printf 'network_views\n' ;;
        bluetooth) printf 'bluetooth_views\n' ;;
        battery) printf 'battery_views\n' ;;
        ai) printf 'ai_views\n' ;;
        *) printf 'invalid flyout: %s\n' "$1" >&2; exit 2 ;;
    esac
}

capture_key() {
    case "$1" in
        clipboard|notifications|launcher|network|bluetooth|battery|ai) printf '%s\n' "$1" ;;
        quick-settings) printf 'quick_settings\n' ;;
        *) printf 'invalid capture surface: %s\n' "$1" >&2; exit 2 ;;
    esac
}

parse_bool() {
    case "$1" in
        1|true|on) printf 'true\n' ;;
        0|false|off) printf 'false\n' ;;
        *) printf '%s must be true or false\n' "$2" >&2; exit 2 ;;
    esac
}

set_update_notifications() {
    local enabled
    enabled="$(parse_bool "$1" 'update notifications')"
    new_tmp
    jq --argjson enabled "$enabled" \
        '.update_notifications_enabled = $enabled' \
        "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_clock_date() {
    local monitor="$1" value="$2" clock_date
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    clock_date="$(parse_bool "$value" 'clock date')"
    new_tmp
    jq \
        --arg monitor "$monitor" \
        --argjson clock_date "$clock_date" '
        .monitors = (if (.monitors | type) == "object" then .monitors else {} end)
        | .monitors[$monitor] = ((if (.monitors[$monitor] | type) == "object"
            then .monitors[$monitor] else {} end) + {clock_date:$clock_date})
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_capture() {
    local surface="$1" value="$2" surface_key capture
    surface_key="$(capture_key "$surface")"
    capture="$(parse_bool "$value" 'capture allowed')"
    new_tmp
    jq \
        --arg surface_key "$surface_key" \
        --argjson capture "$capture" '
        .capture_allowed = (if (.capture_allowed | type) == "object" then .capture_allowed else {} end)
        | .capture_allowed[$surface_key] = $capture
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

save_flyout() {
    local flyout="$1" monitor="$2" width="$3" height="$4" text_scale="$5" icon_scale="$6" capture_value="$7" popup_limit="${8:-}" popup_position="${9:-}"
    local view_key surface_key capture popup_limit_json=null
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    view_key="$(flyout_key "$flyout")"
    surface_key="$(capture_key "$flyout")"
    if [[ "$capture_value" == keep ]]; then
        capture=null
    else
        capture="$(parse_bool "$capture_value" 'capture allowed')"
    fi
    validate_int_range "$width" "$MIN_WIDTH" "$MAX_WIDTH" 'width'
    validate_int_range "$height" "$MIN_HEIGHT" "$MAX_HEIGHT" 'height'
    validate_int_range "$text_scale" "$MIN_TEXT_SCALE" "$MAX_TEXT_SCALE" 'text scale'
    validate_int_range "$icon_scale" "$MIN_ICON_SCALE" "$MAX_ICON_SCALE" 'icon scale'
    if [[ "$flyout" == notifications && -n "$popup_limit" ]]; then
        validate_int_range "$popup_limit" 1 20 'notification popup limit'
        popup_limit_json="$popup_limit"
    elif [[ -n "$popup_limit" ]]; then
        printf 'popup limit is only valid for notifications\n' >&2
        exit 2
    fi
    if [[ -n "$popup_position" ]]; then
        [[ "$flyout" == notifications ]] || { printf 'popup position is only valid for notifications\n' >&2; exit 2; }
        case "$popup_position" in
            automatic|top-left|top-center|top-right|bottom-left|bottom-center|bottom-right) ;;
            *) printf 'invalid notification popup position: %s\n' "$popup_position" >&2; exit 2 ;;
        esac
    fi

    new_tmp
    jq \
        --arg view_key "$view_key" \
        --arg surface_key "$surface_key" \
        --arg monitor "$monitor" \
        --argjson width "$width" \
        --argjson height "$height" \
        --argjson text_scale "$text_scale" \
        --argjson icon_scale "$icon_scale" \
        --argjson capture "$capture" \
        --argjson popup_limit "$popup_limit_json" \
        --arg popup_position "$popup_position" \
        --argjson save_version "$SAVE_VERSION" '
        .[$view_key] = (if (.[$view_key] | type) == "object" then .[$view_key] else {} end)
        | .[$view_key][$monitor] = {
            width:$width,
            height:$height,
            text_scale:$text_scale,
            icon_scale:$icon_scale,
            saved:true,
            save_version:$save_version
        }
        | if $capture == null then . else
            .capture_allowed = (if (.capture_allowed | type) == "object" then .capture_allowed else {} end)
            | .capture_allowed[$surface_key] = $capture
          end
        | if $popup_limit == null then . else
            .notification_popup_limit = $popup_limit
            | .notification_popup_limit_save_version = $save_version
            | .notification_views = ((if (.notification_views | type) == "object"
                then .notification_views else {} end)
                | with_entries(.value = (if (.value | type) == "object"
                    then (.value | del(.popup_limit)) else .value end)))
          end
        | if $popup_position == "" then . else
            .notification_popup_positions = (if (.notification_popup_positions | type) == "object"
                then .notification_popup_positions else {} end)
            | if $popup_position == "automatic" then del(.notification_popup_positions[$monitor])
              else .notification_popup_positions[$monitor] = $popup_position end
          end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_notification_popup_limit() {
    local popup_limit="$1"
    validate_int_range "$popup_limit" 1 20 'notification popup limit'
    new_tmp
    jq \
        --argjson popup_limit "$popup_limit" \
        --argjson save_version "$SAVE_VERSION" '
        .notification_popup_limit = $popup_limit
        | .notification_popup_limit_save_version = $save_version
        | .notification_views = ((if (.notification_views | type) == "object" then .notification_views else {} end)
            | with_entries(.value = (if (.value | type) == "object"
                then (.value | del(.popup_limit)) else .value end)))
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_notification_popup_position() {
    local monitor="$1" position="$2"
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    case "$position" in
        automatic|top-left|top-center|top-right|bottom-left|bottom-center|bottom-right) ;;
        *)
            printf 'invalid notification popup position: %s\n' "$position" >&2
            exit 2
            ;;
    esac

    new_tmp
    jq \
        --arg monitor "$monitor" \
        --arg position "$position" '
        .notification_popup_positions = (if (.notification_popup_positions | type) == "object"
            then .notification_popup_positions else {} end)
        | if $position == "automatic" then del(.notification_popup_positions[$monitor])
          else .notification_popup_positions[$monitor] = $position
          end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

copy_flyout() {
    local flyout="$1" width="$2" height="$3" text_scale="$4" icon_scale="$5"
    local extra="$6" popup_position="" order_json='[]' hidden_json='[]'
    shift 6
    case "$extra" in
        geometry) ;;
        popup-position)
            [[ "$flyout" == notifications && $# -ge 2 ]] || exit 2
            popup_position="$1"
            shift
            case "$popup_position" in
                automatic|top-left|top-center|top-right|bottom-left|bottom-center|bottom-right) ;;
                *) printf 'invalid notification popup position: %s\n' "$popup_position" >&2; exit 2 ;;
            esac
            ;;
        layout)
            [[ "$flyout" == quick-settings && $# -ge 3 ]] || exit 2
            order_json="$1"
            hidden_json="$2"
            shift 2
            validate_quick_settings_layout "$order_json" "$hidden_json"
            ;;
        *) exit 2 ;;
    esac
    local -a targets=("$@")
    local view_key targets_json
    (( ${#targets[@]} > 0 )) || { printf 'at least one target monitor is required\n' >&2; exit 2; }
    view_key="$(flyout_key "$flyout")"
    validate_int_range "$width" "$MIN_WIDTH" "$MAX_WIDTH" 'width'
    validate_int_range "$height" "$MIN_HEIGHT" "$MAX_HEIGHT" 'height'
    validate_int_range "$text_scale" "$MIN_TEXT_SCALE" "$MAX_TEXT_SCALE" 'text scale'
    validate_int_range "$icon_scale" "$MIN_ICON_SCALE" "$MAX_ICON_SCALE" 'icon scale'
    targets_json="$(jq -cn --args '$ARGS.positional' -- "${targets[@]}")"

    new_tmp
    jq \
        --arg view_key "$view_key" \
        --argjson targets "$targets_json" \
        --argjson width "$width" \
        --argjson height "$height" \
        --argjson text_scale "$text_scale" \
        --argjson icon_scale "$icon_scale" \
        --argjson save_version "$SAVE_VERSION" \
        --arg extra "$extra" \
        --arg popup_position "$popup_position" \
        --argjson order "$order_json" \
        --argjson hidden "$hidden_json" \
        --argjson layout_version "$QUICK_SETTINGS_LAYOUT_SAVE_VERSION" '
        .[$view_key] = (if (.[$view_key] | type) == "object" then .[$view_key] else {} end)
        | .[$view_key] = reduce $targets[] as $monitor
            (.[$view_key]; .[$monitor] = {
                width:$width,
                height:$height,
                text_scale:$text_scale,
                icon_scale:$icon_scale,
                saved:true,
                save_version:$save_version
            })
        | if $extra == "popup-position" then
            .notification_popup_positions = (if (.notification_popup_positions | type) == "object"
                then .notification_popup_positions else {} end)
            | .notification_popup_positions = reduce $targets[] as $monitor
                (.notification_popup_positions;
                    if $popup_position == "automatic" then del(.[$monitor])
                    else .[$monitor] = $popup_position end)
          elif $extra == "layout" then
            .quick_settings_layouts = (if (.quick_settings_layouts | type) == "object"
                then .quick_settings_layouts else {} end)
            | .quick_settings_layouts = reduce $targets[] as $monitor
                (.quick_settings_layouts; .[$monitor] = {
                    order:$order, hidden:$hidden, save_version:$layout_version
                })
          else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_flyout() {
    local flyout="$1" monitor="$2" view_key surface_key
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    view_key="$(flyout_key "$flyout")"
    surface_key="$(capture_key "$flyout")"

    new_tmp
    jq \
        --arg view_key "$view_key" \
        --arg surface_key "$surface_key" \
        --arg monitor "$monitor" '
        .[$view_key] = (if (.[$view_key] | type) == "object" then .[$view_key] else {} end)
        | del(.[$view_key][$monitor])
        | .capture_allowed = (if (.capture_allowed | type) == "object" then .capture_allowed else {} end)
        | .capture_allowed[$surface_key] = false
        | if $view_key == "notification_views" then
            del(.notification_popup_limit, .notification_popup_limit_save_version)
            | .notification_views = (.notification_views
                | with_entries(.value = (if (.value | type) == "object"
                    then (.value | del(.popup_limit)) else .value end)))
            | .notification_popup_positions = (if (.notification_popup_positions | type) == "object"
                then .notification_popup_positions else {} end)
            | del(.notification_popup_positions[$monitor])
          else . end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

validate_quick_settings_layout() {
    local order_json="$1" hidden_json="$2"

    if ! jq -e -n \
        --argjson allowed "$QUICK_SETTINGS_SECTIONS_JSON" \
        --argjson order "$order_json" \
        --argjson hidden "$hidden_json" '
        ($order | type) == "array"
        and ($hidden | type) == "array"
        and ($order | length) == ($allowed | length)
        and ($order | unique | length) == ($allowed | length)
        and (($order - $allowed) | length) == 0
        and (($allowed - $order) | length) == 0
        and ($hidden | unique | length) == ($hidden | length)
        and (($hidden - $allowed) | length) == 0
        and ($hidden | length) < ($allowed | length)
    ' >/dev/null 2>&1; then
        printf 'invalid Quick Settings layout\n' >&2
        exit 2
    fi
}

save_quick_settings_layout() {
    local monitor="$1" order_json="$2" hidden_json="$3"
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    validate_quick_settings_layout "$order_json" "$hidden_json"

    new_tmp
    jq \
        --arg monitor "$monitor" \
        --argjson order "$order_json" \
        --argjson hidden "$hidden_json" \
        --argjson save_version "$QUICK_SETTINGS_LAYOUT_SAVE_VERSION" '
        .quick_settings_layouts = (if (.quick_settings_layouts | type) == "object"
            then .quick_settings_layouts else {} end)
        | .quick_settings_layouts[$monitor] = {
            order:$order,
            hidden:$hidden,
            save_version:$save_version
        }
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

copy_quick_settings_layout() {
    local order_json="$1" hidden_json="$2"
    shift 2
    local -a targets=("$@")
    local targets_json

    (( ${#targets[@]} > 0 )) || {
        printf 'at least one target monitor is required\n' >&2
        exit 2
    }
    validate_quick_settings_layout "$order_json" "$hidden_json"
    targets_json="$(jq -cn --args '$ARGS.positional' -- "${targets[@]}")"

    new_tmp
    jq \
        --argjson targets "$targets_json" \
        --argjson order "$order_json" \
        --argjson hidden "$hidden_json" \
        --argjson save_version "$QUICK_SETTINGS_LAYOUT_SAVE_VERSION" '
        .quick_settings_layouts = (if (.quick_settings_layouts | type) == "object"
            then .quick_settings_layouts else {} end)
        | .quick_settings_layouts = reduce $targets[] as $monitor
            (.quick_settings_layouts;
                .[$monitor] = {
                    order:$order,
                    hidden:$hidden,
                    save_version:$save_version
                })
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

save_quick_settings_preset() {
    local name="$1" order_json="$2" hidden_json="$3"
    [[ "$name" =~ ^[a-zA-Z0-9][a-zA-Z0-9\ _.-]{0,47}$ ]] || {
        printf 'invalid layout preset name\n' >&2; exit 2;
    }
    validate_quick_settings_layout "$order_json" "$hidden_json"
    new_tmp
    jq -e --arg name "$name" --argjson order "$order_json" --argjson hidden "$hidden_json" '
        .quick_settings_layout_presets = (if (.quick_settings_layout_presets | type) == "object"
            then .quick_settings_layout_presets else {} end)
        | if (.quick_settings_layout_presets | has($name))
            then error("layout preset already exists")
          elif (.quick_settings_layout_presets | length) >= 32
            then error("too many layout presets")
          else .quick_settings_layout_presets[$name] = {order:$order, hidden:$hidden, save_version:1}
          end
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_quick_settings_layout() {
    local monitor="$1"
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }

    new_tmp
    jq --arg monitor "$monitor" '
        .quick_settings_layouts = (if (.quick_settings_layouts | type) == "object"
            then .quick_settings_layouts else {} end)
        | del(.quick_settings_layouts[$monitor])
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_monitor() {
    local monitor="$1"
    [[ -n "$monitor" ]] || { printf 'monitor is required\n' >&2; exit 2; }
    new_tmp
    jq --arg monitor "$monitor" '
        .launcher_sizes = (if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
        | del(.launcher_sizes[$monitor])
        | .capture_allowed = (if (.capture_allowed | type) == "object" then .capture_allowed else {} end)
        | .capture_allowed.launcher = false
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

copy_view() {
    local width="$1" height="$2" text_scale="$3" icon_scale="$4"
    shift 4
    local -a targets=("$@")
    local targets_json

    (( ${#targets[@]} > 0 )) || {
        printf 'at least one target monitor is required\n' >&2
        exit 2
    }
    validate_int_range "$width" "$MIN_WIDTH" "$MAX_WIDTH" 'width'
    validate_int_range "$height" "$MIN_HEIGHT" "$MAX_HEIGHT" 'height'
    validate_int_range "$text_scale" "$MIN_TEXT_SCALE" "$MAX_TEXT_SCALE" 'text scale'
    validate_int_range "$icon_scale" "$MIN_ICON_SCALE" "$MAX_ICON_SCALE" 'icon scale'
    targets_json="$(jq -cn --args '$ARGS.positional' -- "${targets[@]}")"

    new_tmp
    jq \
        --argjson targets "$targets_json" \
        --argjson width "$width" \
        --argjson height "$height" \
        --argjson text_scale "$text_scale" \
        --argjson icon_scale "$icon_scale" \
        --argjson save_version "$SAVE_VERSION" '
        .launcher_sizes = (if (.launcher_sizes | type) == "object" then .launcher_sizes else {} end)
        | .launcher_sizes = reduce $targets[] as $monitor
            (.launcher_sizes;
                .[$monitor] as $current
                | .[$monitor] = (((if ($current | type) == "object" and
                    (($current.saved == true and (($current.save_version | tonumber?) // 0) >= $save_version)
                        or $current.locked == true) then $current else {} end) + {
                    width:$width,
                    height:$height,
                    text_scale:$text_scale,
                    icon_scale:$icon_scale,
                    saved:true,
                    save_version:$save_version
                }) | del(.locked)))
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_all() {
    new_tmp
    jq '
        .launcher_sizes = {}
        | .capture_allowed = (if (.capture_allowed | type) == "object" then .capture_allowed else {} end)
        | .capture_allowed.launcher = false
        | del(.application_view)
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

# Legacy commands remain accepted so older local helpers do not fail during the
# testing branch transition. Launcher dimensions are no longer read globally.
set_field() {
    local field="$1" value="$2" min max label
    case "$field" in
        width) min=$MIN_WIDTH; max=$MAX_WIDTH; label='width' ;;
        height) min=$MIN_HEIGHT; max=$MAX_HEIGHT; label='height' ;;
        text_size) min=10; max=28; label='text size' ;;
        icon_size) min=12; max=48; label='icon size' ;;
        *) printf 'invalid field: %s\n' "$field" >&2; exit 2 ;;
    esac
    validate_int_range "$value" "$min" "$max" "$label"
    new_tmp
    jq --arg field "$field" --argjson value "$value" '
        .application_view = (.application_view // {})
        | .application_view[$field] = $value
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_size() {
    local width="$1" height="$2"
    validate_int_range "$width" "$MIN_WIDTH" "$MAX_WIDTH" 'width'
    validate_int_range "$height" "$MIN_HEIGHT" "$MAX_HEIGHT" 'height'
    new_tmp
    jq --argjson width "$width" --argjson height "$height" '
        .application_view = (.application_view // {})
        | .application_view.width = $width
        | .application_view.height = $height
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

set_all() {
    local width="$1" height="$2" text_size="$3" icon_size="$4"
    validate_int_range "$width" "$MIN_WIDTH" "$MAX_WIDTH" 'width'
    validate_int_range "$height" "$MIN_HEIGHT" "$MAX_HEIGHT" 'height'
    validate_int_range "$text_size" 10 28 'text size'
    validate_int_range "$icon_size" 12 48 'icon size'
    new_tmp
    jq \
        --argjson width "$width" \
        --argjson height "$height" \
        --argjson text_size "$text_size" \
        --argjson icon_size "$icon_size" '
        .application_view = {
            width:$width,
            height:$height,
            text_size:$text_size,
            icon_size:$icon_size
        }
    ' "$STATE_FILE" >"$TMP_FILE"
    commit_tmp
}

reset_defaults() {
    reset_all
}

bootstrap_state
exec 9>"$STATE_LOCK_FILE"
flock -x 9
ensure_state_locked

cmd="${1:-}"
case "$cmd" in
    set-cursor-theme)
        [[ -n ${2:-} ]] || exit 2
        set_cursor_theme "$2"
        ;;
    set-lockscreen-animation)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_animation "$2"
        ;;
    set-lockscreen-entry-transition)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_entry_transition "$2"
        ;;
    set-lockscreen-logo-physics-hz)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_logo_physics_hz "$2"
        ;;
    set-lockscreen-visualizer-enabled)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_visualizer_enabled "$2"
        ;;
    set-lockscreen-background-opacity)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_background_opacity "$2"
        ;;
    set-lockscreen-audio-reactive)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_option lockscreen_audio_reactive "$2" 'lockscreen audio reactive'
        ;;
    set-lockscreen-mouse-interactive)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_option lockscreen_mouse_interactive "$2" 'lockscreen mouse interactive'
        ;;
    set-lockscreen-show-logo)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_option lockscreen_show_logo "$2" 'lockscreen show logo'
        ;;
    set-lockscreen-show-time)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_option lockscreen_show_time "$2" 'lockscreen show time'
        ;;
    set-lockscreen-show-date)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_option lockscreen_show_date "$2" 'lockscreen show date'
        ;;
    set-lockscreen-show-username)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_option lockscreen_show_username "$2" 'lockscreen show username'
        ;;
    set-lockscreen-show-weather)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_option lockscreen_show_weather "$2" 'lockscreen show weather'
        ;;
    set-lockscreen-background)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_background "$2"
        ;;
    set-lockscreen-background-color)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_background_color "$2"
        ;;
    set-lockscreen-wallpaper)
        [[ -n ${2:-} ]] || exit 2
        set_lockscreen_wallpaper "$2"
        ;;
    set-lockscreen-weather-location)
        [[ $# -eq 2 ]] || exit 2
        set_lockscreen_weather_location "$2"
        ;;
    save-lockscreen-layout)
        [[ -n ${2:-} ]] || exit 2
        save_lockscreen_layout "$2"
        ;;
    save-lockscreen-editor)
        case "$#" in
            6|12|13|14|16|17|18|19|20) ;;
            *) exit 2 ;;
        esac
        save_lockscreen_editor "${@:2}"
        ;;
    save-lockscreen-editor-profiles)
        case "$#" in
            3) save_lockscreen_editor_profiles "$2" "$3" ;;
            4) save_lockscreen_editor_profiles "$2" "$3" "$4" ;;
            *) exit 2 ;;
        esac
        ;;
    save-lockscreen-saved-profiles)
        [[ $# -eq 2 ]] || exit 2
        save_lockscreen_saved_profiles "$2"
        ;;
    reset-lockscreen-presentation)
        reset_lockscreen_presentation
        ;;
    set-workspace-numbers)
        [[ -n ${2:-} ]] || exit 2
        set_workspace_numbers "$2"
        ;;
    set-workspace-icon-style)
        [[ -n ${2:-} ]] || exit 2
        set_workspace_icon_style "$2"
        ;;
    set-workspace-style)
        [[ -n ${2:-} ]] || exit 2
        set_workspace_style "$2"
        ;;
    set-workspace-custom-label)
        [[ -n ${2:-} ]] || exit 2
        set_workspace_custom_label "$2"
        ;;
    clear-workspace-custom-label)
        clear_workspace_custom_label
        ;;
    set-ai-bar-visible)
        [[ $# -eq 2 ]] || exit 2
        set_ai_bar_visible "$2"
        ;;
    set-bar-workspace-visible)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_bar_workspace_visible "$2" "$3"
        ;;
    set-workspace-override)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_workspace_override "$2" "$3"
        ;;
    clear-workspace-override)
        [[ -n ${2:-} ]] || exit 2
        clear_workspace_override "$2"
        ;;
    clear-workspace-overrides)
        clear_workspace_overrides
        ;;
    set-launcher-icon)
        [[ -n ${2:-} ]] || exit 2
        set_launcher_icon "$2"
        ;;
    reset-launcher-icon)
        reset_launcher_icon
        ;;
    reset-workspace-icons)
        reset_workspace_icons
        ;;
    reset-bar-icons)
        reset_bar_icons
        ;;
    lock-size)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} ]] || exit 2
        lock_size "$2" "$3" "$4"
        ;;
    unlock-size)
        [[ -n ${2:-} ]] || exit 2
        unlock_size "$2"
        ;;
    reset-locks)
        reset_locks
        ;;
    set-scales)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} ]] || exit 2
        set_scales "$2" "$3" "$4"
        ;;
    set-centered)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_centered "$2" "$3"
        ;;
    save-view)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} && -n ${5:-} && -n ${6:-} && -n ${7:-} ]] || exit 2
        save_view "$2" "$3" "$4" "$5" "$6" "$7" "${8:-}"
        ;;
    save-flyout)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} && -n ${5:-} && -n ${6:-} && -n ${7:-} && -n ${8:-} ]] || exit 2
        save_flyout "$2" "$3" "$4" "$5" "$6" "$7" "$8" "${9:-}" "${10:-}"
        ;;
    set-update-notifications)
        [[ -n ${2:-} ]] || exit 2
        set_update_notifications "$2"
        ;;
    set-clock-date)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_clock_date "$2" "$3"
        ;;
    set-notification-popup-limit)
        [[ -n ${2:-} ]] || exit 2
        set_notification_popup_limit "$2"
        ;;
    set-notification-popup-position)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_notification_popup_position "$2" "$3"
        ;;
    copy-flyout)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} && -n ${5:-} && -n ${6:-} && -n ${7:-} ]] || exit 2
        copy_flyout "$2" "$3" "$4" "$5" "$6" geometry "${@:7}"
        ;;
    copy-flyout-with-popup-position)
        [[ $# -ge 7 ]] || exit 2
        copy_flyout notifications "$2" "$3" "$4" "$5" popup-position "${@:6}"
        ;;
    copy-flyout-with-layout)
        [[ $# -ge 8 ]] || exit 2
        copy_flyout quick-settings "$2" "$3" "$4" "$5" layout "${@:6}"
        ;;
    reset-flyout)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        reset_flyout "$2" "$3"
        ;;
    set-capture)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_capture "$2" "$3"
        ;;
    save-quick-settings-layout)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} ]] || exit 2
        save_quick_settings_layout "$2" "$3" "$4"
        ;;
    copy-quick-settings-layout)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} ]] || exit 2
        copy_quick_settings_layout "$2" "$3" "${@:4}"
        ;;
    save-quick-settings-preset)
        [[ $# -eq 4 ]] || exit 2
        save_quick_settings_preset "$2" "$3" "$4"
        ;;
    reset-quick-settings-layout)
        [[ -n ${2:-} ]] || exit 2
        reset_quick_settings_layout "$2"
        ;;
    copy-view)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} && -n ${5:-} && -n ${6:-} ]] || exit 2
        copy_view "$2" "$3" "$4" "$5" "${@:6}"
        ;;
    reset-monitor)
        [[ -n ${2:-} ]] || exit 2
        reset_monitor "$2"
        ;;
    reset-all)
        reset_all
        ;;
    set)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_field "$2" "$3"
        ;;
    set-size)
        [[ -n ${2:-} && -n ${3:-} ]] || exit 2
        set_size "$2" "$3"
        ;;
    set-all)
        [[ -n ${2:-} && -n ${3:-} && -n ${4:-} && -n ${5:-} ]] || exit 2
        set_all "$2" "$3" "$4" "$5"
        ;;
    reset)
        reset_defaults
        ;;
    *)
        printf 'usage: %s {set-cursor-theme <ice|classic>|set-lockscreen-animation <random|swarm|edges|center|split|off>|set-lockscreen-entry-transition <fade|pixel|edges|wipe>|set-lockscreen-logo-physics-hz <30|60|90>|set-lockscreen-visualizer-enabled <true|false>|set-lockscreen-background-opacity <0-100>|set-lockscreen-audio-reactive <true|false>|set-lockscreen-mouse-interactive <true|false>|set-lockscreen-show-logo <true|false>|set-lockscreen-show-time <true|false>|set-lockscreen-show-date <true|false>|set-lockscreen-show-username <true|false>|set-lockscreen-show-weather <true|false>|set-lockscreen-background <black|wallpaper|color>|set-lockscreen-background-color <#RRGGBB>|set-lockscreen-wallpaper <absolute_path>|set-lockscreen-weather-location <location>|save-lockscreen-layout <json>|save-lockscreen-editor <layout_json> <visibility_json> <background> <background_color> <wallpaper_path>|reset-lockscreen-presentation|set-workspace-numbers <true|false>|set-ai-bar-visible <true|false>|set-bar-workspace-visible <1-10> <true|false>|set-workspace-icon-style <style>|set-workspace-style <legacy-style>|set-workspace-custom-label <label>|clear-workspace-custom-label|set-workspace-override <1-10> <label>|clear-workspace-override <1-10>|clear-workspace-overrides|set-launcher-icon <label>|reset-launcher-icon|reset-workspace-icons|reset-bar-icons|save-view <MON> <width> <height> <text_percent> <icon_percent> <centered> [capture_allowed]|save-flyout <TYPE> <MON> <width> <height> <text_percent> <icon_percent> <capture_allowed> [popup_limit]|set-update-notifications <true|false>|set-clock-date <MON> <true|false>|set-notification-popup-limit <1-20>|set-notification-popup-position <MON> <automatic|top-left|top-center|top-right|bottom-left|bottom-center|bottom-right>|copy-flyout <TYPE> <width> <height> <text_percent> <icon_percent> <MON>...|reset-flyout <TYPE> <MON>|set-capture <TYPE> <true|false>|save-quick-settings-layout <MON> <order_json> <hidden_json>|copy-quick-settings-layout <order_json> <hidden_json> <MON>...|save-quick-settings-preset <NAME> <order_json> <hidden_json>|reset-quick-settings-layout <MON>|lock-size <MON> <width> <height>|unlock-size <MON>|set-scales <MON> <text_percent> <icon_percent>|set-centered <MON> <true|false>|copy-view <width> <height> <text_percent> <icon_percent> <MON>...|reset-monitor <MON>|reset-all|reset-locks|set <field> <value>|set-size <width> <height>|set-all <width> <height> <text_size> <icon_size>|reset}\n' "${0##*/}" >&2
        exit 2
        ;;
esac
