#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -ne 0 && -n "$XDG_RUNTIME_DIR" ]]
cd "$1"
foot --version
foot --check-config --config="$PWD/config/foot/foot.ini"
# Validate the per-window pairing opacity flags against the shipped config,
# without opening a display or creating a real pairing code.
foot --check-config --config="$PWD/config/foot/foot.ini" \
  --override=colors-dark.alpha=1.0 --override=colors-light.alpha=1.0
foot --check-config --config="$PWD/config/hypr/scripts/awtarchy-polkit-agent/foot.ini"
generated="$(mktemp -d)"
python3 compositors/sway/render-quickshell.py \
  --source config/quickshell/awtarchy \
  --dest "$generated/awtarchy-sway" \
  --bridge-dir compositors/sway
for filename in \
    SwayFlyoutWindow.qml ScreenSharePicker.qml Launcher.qml ClipboardMenu.qml \
    Notifications.qml QuickSettings.qml ScreenshotSoundSettings.qml NetworkMenu.qml \
    BluetoothMenu.qml BatteryMenu.qml PowerMenu.qml KeyboardLockState.qml shell.qml \
    DisplayScaleSettings.qml FloatingWindowsState.qml FloatingWindowsCard.qml CursorThemeSettings.qml; do
  /usr/lib/qt6/bin/qmlformat \
    "$generated/awtarchy-sway/$filename" >/dev/null
done
python3 compositors/umbriel/render-quickshell.py \
  --repo "$PWD" --dest "$generated/awtarchy-umbriel"
for filename in QuickSettings.qml GameCursorLockCard.qml GameCursorLockState.qml CursorThemeSettings.qml; do
  /usr/lib/qt6/bin/qmlformat "$generated/awtarchy-umbriel/$filename" >/dev/null
done
install -d -m 0700 "$XDG_RUNTIME_DIR"
# Arch Sway carries file capabilities that GitHub container policy
# cannot grant. A non-capability copy can still validate config.
install -m 0755 "$(command -v sway)" "$XDG_RUNTIME_DIR/sway-validator"
"$XDG_RUNTIME_DIR/sway-validator" -C -c compositors/sway/config
# The one native Ly session must resolve the same Awtarchy profile.
mkdir -p "$XDG_RUNTIME_DIR/sway/awtarchy/config"
cp compositors/sway/native-config "$XDG_RUNTIME_DIR/sway/config"
# The installed profile is nested one level deeper than the source.
# Validate the same exact include path used by Ly and TTY.
sed 's|^include ../workspaces$|include ../../workspaces|' \
  compositors/sway/config >"$XDG_RUNTIME_DIR/sway/awtarchy/config/config"
cp compositors/sway/outputs "$XDG_RUNTIME_DIR/sway/awtarchy/config/outputs"
: >"$XDG_RUNTIME_DIR/sway/workspaces"
"$XDG_RUNTIME_DIR/sway-validator" -C -c "$XDG_RUNTIME_DIR/sway/config"
# Test nondefault independent modifiers using the real native parser.
sed -e 's/^set \$alt Mod1$/set $alt Mod3/' \
    -e 's/^set \$mouse Mod4$/set $mouse Mod1/' \
    "$XDG_RUNTIME_DIR/sway/awtarchy/config/config" >"$XDG_RUNTIME_DIR/sway/awtarchy/config/custom-modifiers"
"$XDG_RUNTIME_DIR/sway-validator" -C -c "$XDG_RUNTIME_DIR/sway/awtarchy/config/custom-modifiers"
mkdir -p "$XDG_RUNTIME_DIR/sway/awtarchy-trial"
printf '%s\n' '# Awtarchy legacy session compatibility entrypoint. Original retained in backup.' 'include ../awtarchy/config/config' >"$XDG_RUNTIME_DIR/sway/awtarchy-trial/config"
"$XDG_RUNTIME_DIR/sway-validator" -C -c "$XDG_RUNTIME_DIR/sway/awtarchy-trial/config"
# Validate the precise two-monitor profile with the real compositor.
python - "$XDG_RUNTIME_DIR/sway-monitors.config" <<'PY'
import importlib.util
from pathlib import Path
import sys
root = Path.cwd()
module_path = root / "compositors/sway/import-hypr-monitors.py"
spec = importlib.util.spec_from_file_location("sway_import", module_path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
base = (root / "compositors/sway/config").read_text(encoding="utf-8")
modes = [
    "output DP-1 mode 1920x1080@400.002Hz position 0 1080 scale 1.0",
    "output DP-3 mode 1920x1080@239.761Hz position 0 0 scale 1.0",
]
Path(sys.argv[1]).write_text(mod.insert_profile(base, modes), encoding="utf-8")
PY
"$XDG_RUNTIME_DIR/sway-validator" -C -c "$XDG_RUNTIME_DIR/sway-monitors.config"
printf 'PASS: current Arch Foot, generated Sway QML and native Sway configs\n'
