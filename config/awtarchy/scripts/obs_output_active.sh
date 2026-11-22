#!/usr/bin/env bash
# Shared OBS activity detection for Sway/Umbriel. Same established OBS
# log parsing as Hyprland. OBS without active output is not an inhibitor.
set -euo pipefail

OBS_LOG_FILE_OVERRIDE="${OBS_LOG_FILE_OVERRIDE:-}"
OBS_PROCESS_REQUIRED="${OBS_PROCESS_REQUIRED:-1}"

obs_pids() {
    {
        pgrep -u "$(id -u)" -x obs 2>/dev/null || true
        pgrep -u "$(id -u)" -x obs-studio 2>/dev/null || true
    } |
        awk '/^[0-9]+$/ && !seen[$0]++'
}

obs_process_is_running() {
    obs_pids | grep -qE '^[0-9]+$'
}

obs_current_log() {
    local pid fd target
    local directory file modified
    local newest=""
    local newest_modified=-1

    if [[ -n "$OBS_LOG_FILE_OVERRIDE" ]]; then
        [[ -r "$OBS_LOG_FILE_OVERRIDE" ]] || return 1
        printf '%s\n' "$OBS_LOG_FILE_OVERRIDE"
        return 0
    fi

    while IFS= read -r pid; do
        [[ "$pid" =~ ^[0-9]+$ ]] || continue

        for fd in "/proc/${pid}/fd/"*; do
            target="$(
                readlink -f -- "$fd" 2>/dev/null ||
                    true
            )"

            case "$target" in
                */obs-studio/logs/*.txt)
                    if [[ -r "$target" ]]; then
                        printf '%s\n' "$target"
                        return 0
                    fi
                    ;;
            esac
        done
    done < <(obs_pids)

    for directory in \
        "$HOME/.config/obs-studio/logs" \
        "$HOME/.var/app/com.obsproject.Studio/config/obs-studio/logs"
    do
        [[ -d "$directory" ]] || continue

        shopt -s nullglob

        for file in "$directory"/*.txt; do
            modified="$(
                stat -c '%Y' -- "$file" 2>/dev/null ||
                    printf '%s' -1
            )"

            [[ "$modified" =~ ^[0-9]+$ ]] || continue

            if (( modified > newest_modified )); then
                newest="$file"
                newest_modified="$modified"
            fi
        done
    done

    [[ -n "$newest" && -r "$newest" ]] || return 1
    printf '%s\n' "$newest"
}

obs_output_states() {
    local log_file

    if [[ "$OBS_PROCESS_REQUIRED" != "0" ]] &&
       ! obs_process_is_running
    then
        return 1
    fi

    log_file="$(obs_current_log)" || return 1

    awk '
        /==== Recording Start/ {
            recording = 1
        }

        /==== Recording Stop/ {
            recording = 0
        }

        /==== Streaming Start/ {
            streaming = 1
        }

        /==== Streaming Stop/ {
            streaming = 0
        }

        /User stopped the stream/ {
            streaming = 0
        }

        /streaming stop requested/ {
            streaming = 0
        }

        /Output '\''[^'\'']*stream[^'\'']*'\'': stopping/ {
            streaming = 0
        }

        /==== Replay Buffer Start/ {
            replay = 1
        }

        /==== Replay Buffer Stop/ {
            replay = 0
        }

        /Starting Virtual Camera output/ {
            virtual_camera = 1
        }

        /starting virtual-output/ {
            virtual_camera = 1
        }

        /Failed to start virtual camera/ {
            virtual_camera = 0
        }

        /Output '\''virtualcam_output'\'': stopping/ {
            virtual_camera = 0
        }

        /virtual-output stop/ {
            virtual_camera = 0
        }

        END {
            separator = ""

            if (recording) {
                printf "%srecording", separator
                separator = ","
            }

            if (streaming) {
                printf "%sstreaming", separator
                separator = ","
            }

            if (replay) {
                printf "%sreplay-buffer", separator
                separator = ","
            }

            if (virtual_camera) {
                printf "%svirtual-camera", separator
                separator = ","
            }

            if (separator != "") {
                printf "\n"
            }
        }
    ' "$log_file"
}

obs_output_is_active() {
    local states

    states="$(
        obs_output_states 2>/dev/null ||
            true
    )"

    [[ -n "$states" ]]
}

case "${1:-}" in
    obs-active) obs_output_is_active ;;
    *) printf "Usage: obs_output_active.sh obs-active\n" >&2; exit 2 ;;
esac
