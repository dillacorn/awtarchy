--  ▄▄▄      ██     █ ▄▄▄█████ ▄▄▄      ██▀███  ▄████▄  ██  ██ ██   ██
--  ████▄     █  █  █ █  ██  █ ████▄    ██   ██ ██▀ ▀█  ██  ██  ██  ██
--  ██  ▀█▄  ██  █  ██   ██    ██  ▀█▄  ██  ▄█  ██    ▄ ██▀▀██   ██ ██
--  ██▄▄▄▄██ ██  █  ██   ██    ██▄▄▄▄██ ██▀▀█▄  ██▄ ▄██ ██  ██    ▐██
-- ███    ██  ███████    ██    ██    ██ ██   ██  ████▀  ██  ██    ██
--              ███                                              ██
--                                                               ██

-- github.com/dillacorn/awtarchy/tree/main/config/hypr

-- ───────────────────────────────────────────────────────────────────────────────
-- MONITORS
-- ───────────────────────────────────────────────────────────────────────────────

-- list displays: hyprctl monitors
-- example syntax: monitor=(name),(resolution@refresh),(position_0x0),(scale),(vrr,1/0 = enable/disable VRR)
-- disable display example syntax: monitor=(name),disable

hl.monitor({ output = "", mode = "preferred", position = "auto", scale = "auto", vrr = 0 })
hl.monitor({ output = "Virtual-1", mode = "1600x900@60", position = "auto", scale = 1, vrr = 0 })

-- ───────────────────────────────────────────────────────────────────────────────
-- ENV
-- ───────────────────────────────────────────────────────────────────────────────

hl.env("XDG_CURRENT_DESKTOP", "Hyprland")
hl.env("XDG_SESSION_DESKTOP", "Hyprland")
hl.env("XDG_SESSION_TYPE", "wayland")
hl.env("GDK_BACKEND", "wayland,x11,*")
hl.env("QT_QPA_PLATFORM", "wayland;xcb")
hl.env("CLUTTER_BACKEND", "wayland")
hl.env("QT_AUTO_SCREEN_SCALE_FACTOR", "1")
hl.env("QT_WAYLAND_DISABLE_WINDOWDECORATION", "1")
hl.env("QT_QPA_PLATFORMTHEME", "qt5ct")
hl.env("QT6CT_PLATFORM_PLUGIN", "qt6ct")
hl.env("MOZ_ENABLE_WAYLAND", "1")
hl.env("GDK_SCALE", "1")
hl.env("QT_SCALE_FACTOR", "1")
hl.env("XCURSOR_SIZE", "24")
hl.env("HYPRCURSOR_SIZE", "24")
hl.env("GTK_THEME", "Materia-dark")
hl.env("XCURSOR_THEME", "Bibata-Modern-Classic")
hl.env("HYPRCURSOR_THEME", "Bibata-Modern-Classic")
hl.env("GAMESCOPE_WSI", "vk_wayland")

-- Optional/problem-specific environment toggles.
-- hl.env("WLR_RENDERER_ALLOW_SOFTWARE", "0")
-- hl.env("WLR_DRM_NO_ATOMIC", "1") -- Old wlroots-era workaround; do not use on current Hyprland unless you know you need it.
-- hl.env("HYPRLAND_NO_RT", "1") -- Disable realtime scheduling if having issues
-- hl.env("__GL_GSYNC_ALLOWED", "1") -- Optional NVIDIA VRR/G-Sync toggle
-- hl.env("__GL_VRR_ALLOWED", "0") -- Optional NVIDIA Adaptive Sync toggle; 0 is safer for some games

-- NVIDIA/proprietary-driver-specific toggles.
-- hl.env("GBM_BACKEND", "nvidia-drm") -- NVIDIA GBM backend
-- hl.env("__GLX_VENDOR_LIBRARY_NAME", "nvidia") -- NVIDIA GLX vendor
-- hl.env("LIBVA_DRIVER_NAME", "nvidia") -- NVIDIA VA-API driver
-- hl.env("NVD_BACKEND", "direct") -- Optional: enable only with libva-nvidia-driver / libva-nvidia-driver installed

-- ───────────────────────────────────────────────────────────────────────────────
-- PERMISSIONS (requires Hyprland restart after edits)
-- ───────────────────────────────────────────────────────────────────────────────

-- Add future apps (getting the correct path/regex):
-- 1) Best: when Hyprland prompts, copy the binary path it shows and paste it into:
--
-- 2) If you know the command name (replace `grim` with your app):
--    readlink -f "$(command -v grim)"
--
-- 3) If the app has a window open: focus it, then run:
--
-- Keyboard device names (for `keyboard` rules):
--   hyprctl devices

hl.config({
    ecosystem = {
        no_update_news = true,
        enforce_permissions = true,
    },
})

-- screencopy (direct capture)
hl.permission("/usr/bin/grim", "screencopy", "allow")
hl.permission("/usr/bin/wf-recorder", "screencopy", "allow")
hl.permission("/usr/bin/hyprpicker", "screencopy", "allow")
hl.permission("/usr/bin/sunshine", "screencopy", "allow")
hl.permission("/usr/(lib|libexec|lib64)/xdg-desktop-portal-hyprland", "screencopy", "allow")

-- plugin (hyprpm)
hl.permission("/usr/(bin|local/bin)/hyprpm", "plugin", "allow")

-- keyboard allowlist template (default is allow)
-- hl.permission("^(YOUR KEYBOARD NAME REGEX)$", "keyboard", "allow")
-- hl.permission(".*", "keyboard", "deny")

-- ───────────────────────────────────────────────────────────────────────────────
-- AUTOSTART
-- ───────────────────────────────────────────────────────────────────────────────

hl.on("hyprland.start", function()
    hl.exec_cmd("dbus-update-activation-environment --systemd WAYLAND_DISPLAY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE XDG_SESSION_ID XDG_SESSION_TYPE")
    hl.exec_cmd("systemctl --user import-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE XDG_SESSION_ID XDG_SESSION_TYPE")

    hl.exec_cmd("sh -lc '$HOME/.config/hypr/scripts/portal_fixup.sh'")
    hl.exec_cmd("systemctl --user import-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE XDG_SESSION_ID XDG_SESSION_TYPE && /usr/bin/systemctl --user restart awtarchy-polkit-agent.service")

    -- hl.exec_cmd("~/.config/hypr/scripts/last_to_load_recorder.sh &")
    hl.exec_cmd("~/.config/hypr/scripts/quickshell.sh start &")
    hl.exec_cmd("~/.config/hypr/scripts/quickshell_ready_sound.sh &")
    -- One-time resume only when an approved Hyprland upgrade deferred configs.
    hl.exec_cmd("sh -lc 'if [ -f \"$HOME/.local/state/awtarchy/hyprland-update-resume-pending\" ]; then sleep 4; \"$HOME/.local/bin/awtarchy\" resume-update; fi' &")

    hl.exec_cmd("hyprsunset &")
    hl.exec_cmd("nwg-look -a &")
    hl.exec_cmd("hypridle -c ~/.config/hypr/hypridle.conf &")
    hl.exec_cmd("~/.config/hypr/scripts/hyprpm-auto-reload.sh &")
    hl.exec_cmd("~/.config/hypr/scripts/awtwall-awtarchy-init.sh &")
    -- hl.exec_cmd("~/.config/hypr/scripts/wallpaper_engine.sh &")
    hl.exec_cmd("sh -lc 'exec foot --app-id awtarchy-tips-tui --title awtarchy-tips-tui \"$HOME/.config/hypr/scripts/awtarchy-tips-tui.sh\" --autostart'")
    hl.exec_cmd("~/.local/bin/awtarchy launch --autostart")
    -- hl.exec_cmd("~/.config/hypr/scripts/miclock.sh &")
    hl.exec_cmd("wl-paste --type text --watch cliphist store &")
    hl.exec_cmd("wl-paste --type image --watch cliphist store &")

    -- Optional: USB refresh helper
    -- List USB devices:
    -- lsusb
    -- Map a device once:
    -- ~/.config/hypr/scripts/usb_refresh_fixer.sh map 20b1:3008 ifi
    --
    -- Then optionally run at startup:
    --
    -- Non-audio USB device:
    -- hl.exec_cmd("~/.config/hypr/scripts/usb_refresh_fixer.sh refresh myusb &")
    --
    -- USB audio device, just refresh it and wait for the audio sink to exist again:
    -- hl.exec_cmd("~/.config/hypr/scripts/usb_refresh_fixer.sh refresh-audio ifi &")
    --
    -- USB audio device, refresh it and force it as default sink:
    -- hl.exec_cmd("~/.config/hypr/scripts/usb_refresh_fixer.sh refresh-audio-default ifi &")
end)

-- ───────────────────────────────────────────────────────────────────────────────
-- LOOK & FEEL
-- ───────────────────────────────────────────────────────────────────────────────

hl.config({
    general = {
        gaps_in = 6,
        gaps_out = 9,
        border_size = 1,
        resize_on_border = true,
        allow_tearing = false,
        layout = "dwindle",

        col = {
            active_border = "rgba(a0a0a0ff)",
            inactive_border = "rgba(4b4b4bff)",
        },
    },

    decoration = {
        rounding = 0,
        rounding_power = 2,
        active_opacity = 1,
        inactive_opacity = 1,

        shadow = {
            enabled = true,
            range = 4,
            render_power = 3,
            color = "rgba(1a1a1aee)",
        },

        blur = {
            enabled = true,
            size = 3,
            passes = 1,
            vibrancy = 0.1696,
        },
    },

    debug = {
        damage_tracking = 2,
    },

    render = {
        -- Direct scanout: 0 = off, 1 = on, 2 = auto (only when content_type == "game")
        -- Reduces latency when a single fullscreen client (e.g. nested gamescope) owns the monitor.
        direct_scanout = 2,

        -- Non-shader color management:
        -- 2 is the “DS + passthrough only” mode, which pairs cleanly with gamescope.
        non_shader_cm = 2,

        -- Fullscreen HDR color-management auto-switch:
        -- cm_fs_passthrough was removed in Hyprland 0.55.
        cm_auto_hdr = 1,
    },

    binds = {
        hide_special_on_workspace_change = true,
    },

    cursor = {
        sync_gsettings_theme = true,
        no_hardware_cursors = 2,
        use_cpu_buffer = 2,
        zoom_disable_aa = true,
        no_warps = false,
        persistent_warps = false,
        warp_on_change_workspace = 0,
        enable_hyprcursor = true,
    },

    animations = {
        enabled = true,
    },

    dwindle = {
        preserve_split = true,
        force_split = 0,
        -- smart_split = true,
        -- single_window_aspect_ratio = "1 0.6852",
    },

    master = {
        new_status = "master",
        new_on_top = 1,
        mfact = 0.5,
    },

    misc = {
        -- Visuals (startup / defaults)
        force_default_wallpaper = -1,
        disable_hyprland_logo = true,
        disable_splash_rendering = true,

        -- Rendering / display behavior
        vrr = 2,
        mouse_move_enables_dpms = true,

        -- Input convenience
        middle_click_paste = false,

        -- Focus / workspace behavior
        focus_on_activate = false,
        initial_workspace_tracking = 0,

        -- Swallowing (terminal -> spawned app)
        enable_swallow = false,
        swallow_regex = "^([Aa]lacritty)$",

        -- Stability / UX dialogs
        enable_anr_dialog = true,
        allow_session_lock_restore = true,

        -- Suppress helper warnings/checks
        disable_hyprland_guiutils_check = true,
    },

    xwayland = {
        enabled = true,
        force_zero_scaling = true,
    },
})

-- ───────────────────────────────────────────────────────────────────────────────
-- HYPRLAND 0.57+ OPTIONAL EFFECTS AND INPUT
-- ───────────────────────────────────────────────────────────────────────────────
--
-- All examples are comments and change nothing until manually uncommented.
-- Requires Hyprland 0.57 or newer. Enable one feature at a time, then reload.
-- Effects can increase GPU load; keep them off for latency-sensitive gaming.
--
-- Wobbly windows while dragging/resizing (Compiz-style).
-- Tune stiffness/damping/mass/intensity to taste; these are upstream defaults.
-- hl.config({ decoration = { wobble = { enabled = true, mesh = 12, stiffness = 200, damping = 12, mass = 1, intensity = 0.2 } } })
--
-- Motion blur on moving/resizing windows (samples 1-64; more costs more).
-- hl.config({ decoration = { motion_blur = { enabled = true, samples = 7 } } })
--
-- Optional inner glow on windows.
-- hl.config({ decoration = { glow = { enabled = true, range = 10, render_power = 3 } } })
--
-- Alternative background blur algorithms. Pick ONE variant instead of kawase.
-- Options: acrylic, aurora, drops, fluid_jar, frost, haze, heat_shimmer,
-- prism, ripple, water. Some variants are animated and GPU-intensive.
-- hl.config({ decoration = { blur = { variant = "frost" } } })
--
-- Proportional blur, experimental. Requires shader blur blending and may
-- produce rendering artifacts; leave it disabled unless intentionally testing.
-- hl.config({ render = { use_shader_blur_blend = true }, decoration = { blur = { proportional = true } } })
--
-- Move pointer to the last focused window on another monitor when changing
-- monitor focus (0 = off, 1 = on, 2 = force; default -1 follows workspace warp).
-- hl.config({ cursor = { warp_on_monitor_change = 1 } })
--
-- Consume the first click used to focus a window. Only useful when
-- input.follow_mouse = 0 or 2; Awtarchy currently uses follow_mouse = 1.
-- hl.config({ input = { swallow_focus_click = true } })
--
-- Disable tablet input globally, if a tablet is misbehaving or unwanted.
-- hl.config({ input = { tablet = { enabled = false } } })

-- Shaders (uncomment only one)
-- hl.config({ decoration = { screen_shader = "/home/dillacorn/.config/hypr/shaders/vibrance" } })
-- hl.config({ decoration = { screen_shader = "~/.config/hypr/shaders/cathode_ray_tube_optional_vibrance" } })
-- hl.config({ decoration = { screen_shader = "~/.config/hypr/shaders/subtle_crt" } })
-- hl.config({ decoration = { screen_shader = "~/.config/hypr/shaders/gimmicky-crt" } })

-- Shaders that require debug damage_tracking = 0 or you will see config errors.
-- hl.config({ decoration = { screen_shader = "~/.config/hypr/shaders/vhs" } })
-- hl.config({ decoration = { screen_shader = "~/.config/hypr/shaders/acid_trip" } })

-- hl.config({
--     opengl = {
--         nvidia_anti_flicker = true,
--     },
-- })

hl.curve("easeOutQuint", { type = "bezier", points = { { 0.23, 1 }, { 0.32, 1 } } })
hl.curve("easeInOutSlight", { type = "bezier", points = { { 0.4, 0.1 }, { 0.2, 1 } } })
hl.curve("linear", { type = "bezier", points = { { 0, 0 }, { 1, 1 } } })
hl.curve("softFade", { type = "bezier", points = { { 0.2, 0.5 }, { 0.3, 1 } } })
hl.curve("fastOut", { type = "bezier", points = { { 0.2, 0 }, { 0.6, 1 } } })

for _, animation in ipairs({
    { leaf = "global", enabled = 1, speed = 8, bezier = "default" },
    { leaf = "border", enabled = 1, speed = 3, bezier = "easeOutQuint" },
    { leaf = "borderangle", enabled = 1, speed = 40, bezier = "linear", style = "once" },
    { leaf = "windows", enabled = 1, speed = 3, bezier = "easeOutQuint" },
    { leaf = "windowsIn", enabled = 1, speed = 2, bezier = "easeOutQuint", style = "popin 87%" },
    { leaf = "windowsOut", enabled = 1, speed = 1.5, bezier = "linear", style = "popin 87%" },
    { leaf = "fadeIn", enabled = 1, speed = 1.5, bezier = "softFade" },
    { leaf = "fadeOut", enabled = 1, speed = 1.3, bezier = "softFade" },
    { leaf = "fade", enabled = 1, speed = 2, bezier = "softFade" },
    { leaf = "layers", enabled = 1, speed = 2.5, bezier = "easeInOutSlight" },
    { leaf = "layersIn", enabled = 1, speed = 2, bezier = "easeInOutSlight", style = "fade" },
    { leaf = "layersOut", enabled = 1, speed = 1.5, bezier = "fastOut", style = "fade" },
    { leaf = "fadeLayersIn", enabled = 1, speed = 1.4, bezier = "softFade" },
    { leaf = "fadeLayersOut", enabled = 1, speed = 1.3, bezier = "softFade" },
    { leaf = "workspaces", enabled = 0, speed = 1.8, bezier = "easeInOutSlight", style = "fade" },
    { leaf = "workspacesIn", enabled = 0, speed = 1.3, bezier = "softFade", style = "fade" },
    { leaf = "workspacesOut", enabled = 0, speed = 1.4, bezier = "softFade", style = "fade" },
    { leaf = "specialWorkspace", enabled = 1, speed = 1.9, bezier = "easeInOutSlight", style = "fade" },
}) do
    hl.animation(animation)
end

if hl.plugin and hl.plugin.hyprbars then
    hl.config({
        plugin = {
            hyprbars = {
                bar_height = 20,
                bar_color = "rgb(1e1e1e)",
                bar_blur = false,

                -- title text (optional)
                col = {
                    text = "rgb(d0d0d0)",
                },

                -- layout
                bar_title_enabled = true,
                bar_buttons_alignment = "right",
                bar_padding = 5,
                bar_button_padding = 7,
                bar_text_align = "left",
                bar_text_size = 10,
                bar_text_font = "NotoSansM Nerd Font Mono",
                on_double_click = "hyprctl dispatch 'hl.dsp.window.fullscreen({ mode = \"maximized\", action = \"toggle\" })'",
            },
        },
    })
end

-- buttons: same as bar background; icons are light gray
if hl.plugin and hl.plugin.hyprbars and hl.plugin.hyprbars.add_button then
    for _, button in ipairs({
        { bg_color = "rgb(1e1e1e)", fg_color = "rgb(d0d0d0)", size = 20, icon = "", action = "hyprctl dispatch 'hl.dsp.window.close()'" },
        { bg_color = "rgb(1e1e1e)", fg_color = "rgb(d0d0d0)", size = 20, icon = "󰨤", action = "hyprctl dispatch 'hl.dsp.window.fullscreen({ mode = \"maximized\", action = \"toggle\" })'" },
        { bg_color = "rgb(1e1e1e)", fg_color = "rgb(d0d0d0)", size = 20, icon = "", action = "hyprctl dispatch 'hl.dsp.window.float({ action = \"toggle\" })'" },
    }) do
        hl.plugin.hyprbars.add_button(button)
    end
end

-- Quickshell application launcher: bar-aware floating search window.
hl.window_rule({
    name = "awtarchy-quickshell-launcher",
    match = { title = "Awtarchy Application Search" },
    float = true,
    border_size = 0,
    rounding = 0,
    decorate = false,
    no_shadow = true,
    no_follow_mouse = true,
})

-- The theme manager is a normal resizable toplevel, not a layer-shell popup.
hl.window_rule({
    name = "awtarchy-theme-manager",
    match = { title = "^Awtarchy Theme Manager$" },
    float = true,
})

-- Internal PolicyKit terminal: map directly to its private parking workspace.
-- The PolicyKit terminal exists only while an authentication request is active.
hl.window_rule({
    name = "awtarchy-polkit-agent-auth",
    match = { class = "awtarchy-polkit-agent" },
    float = true,
})

-- ───────────────────────────────────────────────────────────────────────────────
-- INPUT
-- ───────────────────────────────────────────────────────────────────────────────
--
-- Mouse notes:
-- - Maccel or the native libinput profile handles pointer movement/accel.
-- - Scroll-wheel behavior is separate from maccel.
-- - `emulate_discrete_scroll` is global, not per-mouse.
-- - Logitech high-resolution wheels may need Solaar's "Scroll Wheel Resolution" enabled.
-- - Get mouse names with:
--     hyprctl devices | sed -n '/^mice:/,/^keyboards:/p'

hl.config({
    input = {
        kb_layout = "us",
        follow_mouse = 1,
        repeat_delay = 250,
        repeat_rate = 35,
        numlock_by_default = true,

        touchpad = {
            natural_scroll = true,
            disable_while_typing = true,
            clickfinger_behavior = true,
            scroll_factor = 0.5,
        },

        -- No acceleration (1:1 raw input)
        accel_profile = "flat",
        sensitivity = 0,
        force_no_accel = 1,

        -- Scroll defaults
        scroll_factor = 1.0,

        -- High-resolution wheel handling:
        -- 1 = emulate normal discrete wheel steps from high-res scroll events
        -- 0 = pass smoother high-res scrolling through without discrete emulation
        emulate_discrete_scroll = 1,
    },
})

-- ───────────────────────────────────────────────────────────────────────────────
-- PER-MOUSE OVERRIDES
-- ───────────────────────────────────────────────────────────────────────────────
--
-- Optional per-mouse settings.
-- `emulate_discrete_scroll` is global and does not work here.

-- hl.device({
--     name = "logitech-g303-1",
--     scroll_factor = 5.0,
-- })

-- ──────────────────────────────────────────────────────────────
-- Example game profiles with Maccel
-- ──────────────────────────────────────────────────────────────

-- CS2 (Tactical - no accel)
-- Sens:                  1.62
-- eDPI:                  648
-- Style:                 Tac shooters where 180-degree flicks / rotations are not a priority.
-- maccel:                No Accel, SENS_MULT 0.40

-- The Finals (Arena - with accel)
-- Hardware DPI:          1600
-- Base sens:             35             -- eDPI: ~636
-- Fast sens:             47             -- eDPI: ~855
-- Accel ratio:           47/35 = 1.34   -- fast/base = OutputCap

-- maccel dillacorns setup:
--   - Mode:              Linear
--   - SENS_MULT:         0.40
--   - Y/X Ratio:         1.18125   -- 1890 / 1600
--   - INPUT_DPI:         1600
--   - Angle Rotation:    -1
--   - Accel:             1000
--   - Offset:            15
--   - OutputCap:         1.34
--
-- Native libinput / mouse hardware equivalent:
--   Open `awtarchy mouse` to convert the scalar acceleration curve.
--   Hardware X DPI:      1600
--   Hardware Y DPI:      1890
--   Sensor rotation:     -1 degree
--   Exact Y/X ratio:     1.18125 = 1890 / 1600
--   The round Y DPI target works with mice supporting 10-DPI steps.
--   Set independent DPI and rotation in your mouse utility, if supported.
--   Keep the converted curve's input DPI at 1600 (X DPI).
--   Hardware scaling precedes acceleration, so the full curve may differ.
--   Do not apply both hardware and Maccel corrections simultaneously.
--   On Maccel kernels, use equal hardware DPI and zero hardware rotation
--   with the above Maccel settings, or set Maccel Y/X to 1 and rotation to 0
--   if retaining hardware corrections.
--
--   Proton games using native libinput (GE-Proton, per-game Steam launch options):
--   PROTON_ENABLE_WAYLAND=1 WAYLANDDRV_RAWINPUT=0 gamemoderun %command%
--   GameMode is optional; omit gamemoderun if unavailable.
--   Heroic: game Settings > Advanced > Environment Variables:
--   PROTON_ENABLE_WAYLAND = 1
--   WAYLANDDRV_RAWINPUT = 0
--   Other launchers: set the same two variables in the game's environment.
--   Outside Steam, do not use %command% or gamemoderun as an environment variable.
--   Optional GameMode: use the launcher setting OR the gamemoderun wrapper (no arguments).
--   Select GE-Proton and restart the game.
--   Requires native Wine Wayland and a Proton build supporting the variable.
--   Native Linux games and other raw-input paths may bypass libinput.

-- Stretched resolution Y/X ratio:
--   Use this when playing a non-16:9 resolution stretched to a 16:9 display.
--
--   maccel uses Y/X Ratio.
--   This multiplies vertical sensitivity relative to horizontal sensitivity.
--
--   Simple formula:
--     Y/X Ratio = base Y/X ratio * display width / stretched resolution width
--
--   Common default guide values:
--   - 16:9 native:       1.00     -- 1920x1080
--   - 16:10 stretched:   1.11     -- 1728x1080 stretched to 1920x1080
--   - 4:3 stretched:     1.33     -- 1440x1080 stretched to 1920x1080
--
--   dillacorn's preferred 1.18125 baseline (X DPI 1600):
--   - 16:9 native:       1.18125  -- Y DPI 1890; 1920x1080
--   - 16:10 stretched:   1.3125   -- Y DPI 2100; 1728x1080 stretched to 1920x1080
--   - 4:3 stretched:     1.575    -- Y DPI 2520; 1440x1080 stretched to 1920x1080
--
--   4:3 stretched example:
--     1920 / 1440 = 4/3; 1.18125 * 4/3 = 1.575
--
--   16:10 stretched example:
--     1920 / 1728 = 10/9; 1.18125 * 10/9 = 1.3125
--
--   This compensates for horizontal stretching so mouse movement feels closer
--   to native 16:9.

-- Angle Rotation:
--   Sensor rotation matters. Even a small tilted sensor or natural grip angle
--   can add unwanted Y movement during horizontal flicks.
--
--   Test:
--   - Open paint, Krita, GIMP, Xournal++, or any drawing app.
--   - Use the pencil/brush tool.
--   - Flick the mouse left/right in straight horizontal lines.
--   - Adjust Angle Rotation until the drawn flick lines are close to horizontal.
--   - Goal: near-zero Y lift/drop at both ends of the flick.

-- ──────────────────────────────────────────────────────────────
-- maccel setup guide
-- https://github.com/Gnarus-G/maccel
--
-- How to calculate your OutputCap: (value varies between all games)
-- 1. Play without accel - find your comfortable "fast" sens (e.g., 47)
-- 2. Find the "slow" sens you want for precision (e.g., 35)
-- 3. Calculate: OutputCap = fast_sens / slow_sens
--
-- Example:
--   47 / 35 = 1.34
--
-- Result:
--   Fast flicks    = 47 sens
--   Slow movements = 35 sens
--
-- Game example:
--   The Finals
--
-- ──────────────────────────────────────────────────────────────

-- ───────────────────────────────────────────────────────────────────────────────
-- GESTURES
-- ───────────────────────────────────────────────────────────────────────────────

-- See https://wiki.hypr.land/Configuring/Gestures
hl.gesture({ fingers = 3, direction = "horizontal", action = "workspace" })

-- ───────────────────────────────────────────────────────────────────────────────
-- MODIFIERS
-- ───────────────────────────────────────────────────────────────────────────────

local mod = "ALT"
local super = "SUPER"
local tempalt = "ALT"
local submap_file = '${HYPR_SUBMAP_STATE_FILE:-${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}/awtarchy-hypr-submap}'

-- ───────────────────────────────────────────────────────────────────────────────
-- LAUNCHERS / COMMANDS
-- ───────────────────────────────────────────────────────────────────────────────

-- Base paths (using variables instead of repeating ~/.config/hypr/scripts everywhere)
local hypr_dir = "~/.config/hypr"
local hypr_scripts = "~/.config/hypr/scripts"
local launch = "~/.config/hypr/scripts/launch_handler.sh"

-- Core apps (define before anything that uses them)
local terminal = "python3 ~/.config/awtarchy/scripts/default_applications.py launch terminal"
local web_browser = "python3 ~/.config/awtarchy/scripts/default_applications.py launch browser"
local file_manager = "python3 ~/.config/awtarchy/scripts/default_applications.py launch file-manager"
local default_apps = "bash ~/.config/hypr/scripts/default_applications.sh"
local awtarchy_management = "~/.local/bin/awtarchy launch"
local calculator = "foot --app-id awtarchy-qalc --title Qalc bash ~/.config/hypr/scripts/qalc-terminal.sh"
local yazi = "foot -f 'JetBrainsMono Nerd Font Mono:size=12' yazi"

-- App/menu launchers
local app_launcher = "~/.config/hypr/scripts/quickshell_launcher.sh"
local power_menu = "~/.config/hypr/scripts/quickshell_power_menu.sh reset"
local power_menu_noalt = "~/.config/hypr/scripts/quickshell_power_menu.sh noalt"
local power_menu_key = "~/.config/hypr/scripts/quickshell_power_menu_key.sh"
local hypr_quicksettings = "~/.config/hypr/scripts/quickshell_quick_settings_toggle.sh"
local lockscreen_editor = "~/.config/hypr/scripts/quickshell_lockscreen_editor.sh"
local awtarchy_tips_tui = "~/.config/hypr/scripts/launch_handler.sh awtarchy-tips-tui \"foot --app-id awtarchy-tips-tui ~/.config/hypr/scripts/awtarchy-tips-tui.sh\""

-- Audio
local wiremix = "~/.config/hypr/scripts/launch_handler.sh wiremix \"foot --app-id Wiremix wiremix\""
local pavucontrol = "~/.config/hypr/scripts/launch_handler.sh pavucontrol \"pavucontrol\""
local pulsemixer = "~/.config/hypr/scripts/launch_handler.sh pulsemixer \"foot --app-id Pulsemixer pulsemixer\""
local mute_unmute = "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle"
local play_pause = "~/.config/hypr/scripts/play_pause.sh"

-- Bars / UI toggles
local hyprbars_toggle = "~/.config/hypr/scripts/hyprbars_toggle.sh"
local bar_toggle = "~/.config/hypr/scripts/quickshell_bar_toggle.sh"
local bar_flip = "~/.config/hypr/scripts/quickshell_bar_flip.sh"
local bar_rotate = "~/.config/hypr/scripts/quickshell_bar_rotate.sh"
local toggle_animations = "~/.config/hypr/scripts/toggle_animations.sh"
local notification_dismiss = "~/.config/hypr/scripts/quickshell_notification_dismiss.sh"
local notifications_toggle = "~/.config/hypr/scripts/quickshell_notifications_toggle.sh"

-- Themes / wallpaper
local wallpicker = "~/.config/hypr/scripts/launch_handler.sh wallpicker \"foot --app-id wallpicker bash ~/.config/awtarchy/scripts/awtwall.sh --resume\""
local theme_select = "~/.config/hypr/scripts/theme_select.sh"

-- Capture / clipboard / QR
local screenshot_select = "env XDG_ACTIVATION_TOKEN=$XDG_ACTIVATION_TOKEN ~/.config/hypr/scripts/screenshot_area.sh"
local screenshot_window = "env XDG_ACTIVATION_TOKEN=$XDG_ACTIVATION_TOKEN ~/.config/hypr/scripts/screenshot_area.sh window"
local screenshot_full = "~/.config/hypr/scripts/screenshot_fullscreen.sh"
local screenshot_display = "~/.config/hypr/scripts/screenshot_display.sh"
local gif_capture = "~/.config/hypr/scripts/gif_capture.sh"
local clipboard_history = "~/.config/hypr/scripts/quickshell_clipboard_toggle.sh"
local qr_scan = "~/.config/hypr/scripts/qr_scan.sh"

-- Utilities
local zoom = "~/.config/hypr/scripts/zoom.sh"
local hyprpicker = "hyprpicker -a -f hex"
local hypr_ddc_brightness = "~/.config/hypr/scripts/hypr-ddc-brightness.sh"
local vibrance_shader = "~/.config/hypr/scripts/vibrance_shader.sh"
local hyprsunset_ctl = "~/.config/hypr/scripts/hyprsunset_ctl.sh"

-- Terminal tools
local maccel = "~/.config/hypr/scripts/launch_handler.sh maccel \"foot --app-id maccel awtarchy mouse shortcut\""
local hyprmoncfg = "APP_NO_LAUNCH_IF_TILED=1 ~/.config/hypr/scripts/launch_handler.sh hyprmoncfg \"~/.config/hypr/scripts/default_terminal.sh --class hyprmoncfg -- hyprmoncfg\""
local smtty = "~/.config/hypr/scripts/launch_handler.sh smtty \"~/.config/hypr/scripts/default_terminal.sh --class smtty -- smtty\""
local btop = "~/.config/hypr/scripts/launch_handler.sh btop \"foot --app-id btop btop\""
local opencode_float = "~/.config/hypr/scripts/launch_handler.sh awtarchy-opencode-float \"foot --app-id awtarchy-opencode-float --title awtarchy-opencode-float awtarchy ai launch --return-menu --continue\""

-- Complex one-off
local smtty_O = "~/.config/hypr/scripts/launch_handler.sh smtty-O \"~/.config/hypr/scripts/default_terminal.sh --class smtty-O --hold --no-profile -- smtty -O\""

-- Submap references (Toggle on)  [write name to file on entry]
local function _submap_on_cmd(name)
    return "sh -c 'state_file=\"" .. submap_file .. "\"; mkdir -p -- \"$(dirname -- \"$state_file\")\"; printf \"%s\\n\" \"" .. name .. "\" > \"$state_file\"; notify-send -a Hyprland -t 1000 \"" .. name .. " mode: ON\"; hyprctl dispatch \"hl.dsp.submap(\\\"" .. name .. "\\\")\"'"
end

local function _submap_off_cmd(name)
    return "sh -c 'state_file=\"" .. submap_file .. "\"; mkdir -p -- \"$(dirname -- \"$state_file\")\"; : > \"$state_file\"; notify-send -a Hyprland -t 1000 \"" .. name .. " mode: OFF\"; hyprctl dispatch \"hl.dsp.submap(\\\"reset\\\")\"'"
end

local noalt_on = _submap_on_cmd("noalt")
local mouse_on = _submap_on_cmd("mouse")
local vm_on = _submap_on_cmd("vm")

-- Shared bind tables. Native Lua only, no helpers, no translator.
local workspace_keys = {
    { "1", 1 },
    { "2", 2 },
    { "3", 3 },
    { "4", 4 },
    { "5", 5 },
    { "6", 6 },
    { "7", 7 },
    { "8", 8 },
    { "9", 9 },
    { "0", 10 },
}

-- Scratchpad state lives in Hyprland's Lua runtime so scratchpad keybinds do
-- not depend on an external process. The state is intentionally per-window and
-- lasts until the config is reloaded.
local scratchpad_origins = {}

local function scratchpad_window_key(window)
    if window.stable_id ~= nil then
        return tostring(window.stable_id)
    end
    return tostring(window.address)
end

local function scratchpad_is_magic(workspace)
    if workspace == nil or not workspace.special then
        return false
    end
    return workspace.name == "magic" or workspace.name == "special:magic"
end

local function scratchpad_hide_if_empty()
    local special = hl.get_active_special_workspace()
    if not scratchpad_is_magic(special) then
        return
    end

    local windows = hl.get_workspace_windows(special)
    if #windows == 0 then
        hl.dispatch(hl.dsp.workspace.toggle_special("magic"))
    end
end

local function scratchpad_restore_geometry(window, origin)
    if origin == nil then
        return
    end

    if origin.floating then
        -- Hyprland Lua uses enable/disable for togglable dispatchers.
        -- "set"/"unset" are not valid here and fall back to toggle, which
        -- inverted the saved floating/tiled state on every restore.
        hl.dispatch(hl.dsp.window.float({ action = "enable", window = window }))
        hl.dispatch(hl.dsp.window.resize({
            x = origin.width,
            y = origin.height,
            relative = false,
            window = window,
        }))
        hl.dispatch(hl.dsp.window.move({
            x = origin.x,
            y = origin.y,
            relative = false,
            window = window,
        }))
    else
        -- Returning a tiled window to its old workspace lets the active layout
        -- recalculate the correct tile size/position instead of forcing the
        -- scratchpad geometry back onto it.
        hl.dispatch(hl.dsp.window.float({ action = "disable", window = window }))
    end
end

local function scratchpad_toggle_active_window()
    local window = hl.get_active_window()
    if window == nil then
        return
    end

    local key = scratchpad_window_key(window)

    if scratchpad_is_magic(window.workspace) then
        local origin = scratchpad_origins[key]
        local target_workspace = origin and origin.workspace or nil

        if target_workspace == nil then
            local active = hl.get_active_workspace()
            target_workspace = active and active.id or nil
        end

        if target_workspace == nil then
            return
        end

        hl.dispatch(hl.dsp.window.move({
            window = window,
            workspace = target_workspace,
            follow = true,
        }))
        scratchpad_restore_geometry(window, origin)
        scratchpad_origins[key] = nil
        return
    end

    scratchpad_origins[key] = {
        workspace = window.workspace.id,
        floating = window.floating,
        x = window.at.x,
        y = window.at.y,
        width = window.size.x,
        height = window.size.y,
    }

    hl.dispatch(hl.dsp.window.move({
        window = window,
        workspace = "special:magic",
        follow = true,
    }))
end

local function scratchpad_move_active_to_workspace(workspace)
    local window = hl.get_active_window()
    if window == nil then
        return
    end

    local from_scratchpad = scratchpad_is_magic(window.workspace)
    local key = scratchpad_window_key(window)

    hl.dispatch(hl.dsp.window.move({
        window = window,
        workspace = workspace,
        follow = false,
    }))

    if from_scratchpad then
        scratchpad_origins[key] = nil
        hl.timer(function()
            scratchpad_hide_if_empty()
        end, { timeout = 25, type = "oneshot" })
    end
end

local movement_keys = {
    { "left", "l" },
    { "right", "r" },
    { "up", "u" },
    { "down", "d" },
    { "h", "l" },
    { "j", "d" },
    { "k", "u" },
    { "l", "r" },
}

local resize_keys = {
    { "right", 30, 0 },
    { "left", -30, 0 },
    { "up", 0, -30 },
    { "down", 0, 30 },
    { "h", -30, 0 },
    { "j", 0, 30 },
    { "k", 0, -30 },
    { "l", 30, 0 },
}

local media_binds = {
    { "XF86AudioRaiseVolume", "wpctl set-volume -l 1 @DEFAULT_AUDIO_SINK@ 5%+", { repeating = true, locked = true } },
    { "XF86AudioLowerVolume", "wpctl set-volume      @DEFAULT_AUDIO_SINK@ 5%-", { repeating = true, locked = true } },
    { "XF86AudioMute", "wpctl set-mute        @DEFAULT_AUDIO_SINK@ toggle", { repeating = true, locked = true } },
    { "XF86AudioMicMute", "wpctl set-mute        @DEFAULT_AUDIO_SOURCE@ toggle", { repeating = true, locked = true } },
    { "XF86MonBrightnessUp", "brightnessctl -e4 -n2 set 5%+", { repeating = true, locked = true } },
    { "XF86MonBrightnessDown", "brightnessctl -e4 -n2 set 5%-", { repeating = true, locked = true } },
    { "XF86AudioPlay", play_pause, { locked = true } },
    { "XF86AudioNext", "playerctl next", { locked = true } },
    { "XF86AudioPrev", "playerctl previous", { locked = true } },
}

local function power_menu_fast_dispatch(action, return_submap)
    return function()
        hl.dispatch(hl.dsp.submap(return_submap))
        hl.dispatch(hl.dsp.exec_cmd(power_menu_key .. " " .. action))
    end
end

local function bind_power_menu_fast_actions(return_submap)
    for _, action in ipairs({ "l", "h", "r", "s", "o", "z" }) do
        hl.bind(action, power_menu_fast_dispatch(action, return_submap), { ignore_mods = true })
    end
    hl.bind("escape", power_menu_fast_dispatch("escape", return_submap), { ignore_mods = true })
    hl.bind("p", power_menu_fast_dispatch("escape", return_submap), { ignore_mods = true })
end

hl.define_submap("power-menu-fast", function()
    bind_power_menu_fast_actions("reset")
end)

hl.define_submap("power-menu-fast-noalt", function()
    bind_power_menu_fast_actions("noalt")
end)

-- ───────────────────────────────────────────────────────────────────────────────
-- DEFAULT MODE (ALT is modifier; SUPER is app/meta)
-- ───────────────────────────────────────────────────────────────────────────────

-- App launchers / terminals
for _, bind in ipairs({
    { "ALT + P", app_launcher },
    { "SUPER + D", app_launcher },
    { "ALT + SHIFT + RETURN", terminal },
    { "SUPER + SHIFT + RETURN", terminal },
    { "SUPER + RETURN", terminal },
    { "ALT + SHIFT + B", btop },
    { "SUPER + SHIFT + B", btop },
    { "SUPER + O", opencode_float },
    { "SUPER + B", web_browser },
    { "SUPER + SHIFT + A", awtarchy_management },
    { "SUPER + ALT + A", default_apps },
    { "ALT + SHIFT + C", calculator },
    { "SUPER + SHIFT + C", calculator },
    { "ALT + SHIFT + M", maccel },
    { "SUPER + SHIFT + M", maccel },
}) do
    hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
end
hl.bind("SUPER + CTRL + M", hl.dsp.exec_cmd(hyprmoncfg), {})

-- Audio mixer
hl.bind("ALT + V", hl.dsp.exec_cmd(wiremix), {})
hl.bind("SUPER + V", hl.dsp.exec_cmd(wiremix), {})

-- Notification center
hl.bind("SUPER + N", hl.dsp.exec_cmd(notifications_toggle), {})

-- Notification dismiss
for _, key in ipairs({
    "ALT + SPACE",
    "ALT + CTRL + SPACE",
    "ALT + SHIFT + SPACE",
    "ALT + CTRL + SHIFT + SPACE",
    "SUPER + SPACE",
}) do
    hl.bind(key, hl.dsp.exec_cmd(notification_dismiss), {})
end

-- Terminal utilities (smtty)
hl.bind("SUPER + ALT + G", hl.dsp.exec_cmd(smtty), {})
hl.bind("SUPER + ALT + L", hl.dsp.exec_cmd("smtty -S -l"), {})
hl.bind("SUPER + ALT + O", hl.dsp.exec_cmd(smtty_O), {})
hl.bind("SUPER + ALT + K", hl.dsp.exec_cmd("smtty -k"), {})

-- UI / compositor toggles
for _, bind in ipairs({
    { "SUPER + ALT + T", hyprbars_toggle },
    { "SUPER + ALT + B", bar_rotate },
    { "SUPER + ALT + CTRL + B", bar_toggle },
    { "SUPER + CTRL + B", bar_flip },
    { "SUPER + A", toggle_animations },
}) do
    hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
end

-- Brightness / color temperature
hl.bind("SUPER + ALT + backspace", hl.dsp.exec_cmd(hypr_quicksettings), {})
hl.bind("SUPER + ALT + e", hl.dsp.exec_cmd(lockscreen_editor), {})
hl.bind("SUPER + ALT + equal", hl.dsp.exec_cmd(hypr_ddc_brightness .. " up 5"), {})
hl.bind("SUPER + ALT + minus", hl.dsp.exec_cmd(hypr_ddc_brightness .. " down 5"), {})
hl.bind("SUPER + ALT + CTRL + bracketright", hl.dsp.exec_cmd(hyprsunset_ctl .. " up"), {})
hl.bind("SUPER + ALT + CTRL + bracketleft", hl.dsp.exec_cmd(hyprsunset_ctl .. " down"), {})
hl.bind("SUPER + ALT + CTRL + N", hl.dsp.exec_cmd(hyprsunset_ctl .. " toggle"), {})

-- File managers / system
hl.bind("SUPER + E", hl.dsp.exec_cmd(file_manager), {})
hl.bind("SUPER + SHIFT + E", hl.dsp.exec_cmd(yazi), {})
hl.bind("SUPER + I", hl.dsp.exec_cmd(hyprpicker), {})
hl.bind("SUPER + P", function()
    hl.dispatch(hl.dsp.submap("power-menu-fast"))
    hl.dispatch(hl.dsp.exec_cmd(power_menu))
end, {})

-- Themes / wallpaper
for _, bind in ipairs({
    { "SUPER + W", wallpicker },
    { "SUPER + SHIFT + W", "bash ~/.config/awtarchy/scripts/awtwall.sh --random-current" },
    { "SUPER + CTRL + W", "bash ~/.config/awtarchy/scripts/awtwall.sh --random-all" },
    { "SUPER + ALT + W", "bash ~/.config/awtarchy/scripts/awtwall.sh --random-all-different" },
    { "SUPER + T", theme_select },
}) do
    hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
end

-- Capture / clipboard / misc
for _, bind in ipairs({
    { "SUPER + C", clipboard_history },
    { "SUPER + S", qr_scan },
    { "SUPER + SHIFT + X", screenshot_select },
    { "SUPER + SHIFT + S", screenshot_window },
    { "SUPER + SHIFT + F", screenshot_full },
    { "SUPER + SHIFT + D", screenshot_display },
    { "SUPER + SHIFT + G", gif_capture },
}) do
    hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
end

-- Window management
for _, bind in ipairs({
    { "SUPER + Q", hl.dsp.window.close() },
    { "SUPER + SHIFT + Q", hl.dsp.window.close() },
    { "ALT + SHIFT + Q", hl.dsp.window.close() },
    { "ALT + F4", hl.dsp.window.close() },
    { "SUPER + ALT + Q", hl.dsp.exec_cmd("hyprctl kill") },
    { "SUPER + Y", hl.dsp.window.pin() },
    { "ALT + R", hl.dsp.layout("swapsplit") },
    { "ALT + SHIFT + R", hl.dsp.layout("togglesplit") },
    { "SUPER + R", hl.dsp.layout("swapsplit") },
    { "SUPER + SHIFT + R", hl.dsp.layout("togglesplit") },
    { "ALT + F", hl.dsp.window.float({ action = "toggle" }) },
    { "ALT + CTRL + F", hl.dsp.window.fullscreen({ mode = "fullscreen", action = "toggle" }) },
    { "SUPER + F", hl.dsp.window.float({ action = "toggle" }) },
    { "SUPER + CTRL + F", hl.dsp.window.fullscreen({ mode = "fullscreen", action = "toggle" }) },
    { "ALT + TAB", hl.dsp.window.cycle_next({ next = true }) },
    { "ALT + TAB", (hl.dsp.window.bring_to_top and hl.dsp.window.bring_to_top() or hl.dsp.window.alter_zorder({ mode = "top" })) },
    { "ALT + SHIFT + TAB", hl.dsp.window.cycle_next({ next = false }) },
}) do
    hl.bind(bind[1], bind[2], {})
end

-- Focus move (ALT/SUPER arrows + hjkl)
for _, bind in ipairs(movement_keys) do
    local key = bind[1]
    local direction = bind[2]

    hl.bind("ALT + " .. key, hl.dsp.focus({ direction = direction }), {})
    hl.bind("SUPER + " .. key, hl.dsp.focus({ direction = direction }), {})
end

-- Window move (ALT/SUPER+SHIFT arrows + hjkl)
for _, bind in ipairs(movement_keys) do
    local key = bind[1]
    local direction = bind[2]

    hl.bind("ALT + SHIFT + " .. key, hl.dsp.window.move({ direction = direction }), {})
    hl.bind("SUPER + SHIFT + " .. key, hl.dsp.window.move({ direction = direction }), {})
end

-- Send current workspace to monitor (ALT/SUPER+CTRL+SHIFT arrows + brackets)
for _, bind in ipairs({
    { "left", "-1" },
    { "right", "+1" },
    { "up", "-1" },
    { "down", "+1" },
    { "bracketleft", "-1" },
    { "bracketright", "+1" },
}) do
    local key = bind[1]
    local monitor = bind[2]

    hl.bind("ALT + CTRL + SHIFT + " .. key, hl.dsp.workspace.move({ monitor = monitor }), {})
    hl.bind("SUPER + CTRL + SHIFT + " .. key, hl.dsp.workspace.move({ monitor = monitor }), {})
end

-- Workspaces (ALT/SUPER numbers)
for _, bind in ipairs(workspace_keys) do
    local key = bind[1]
    local workspace = bind[2]

    hl.bind("ALT + " .. key, hl.dsp.focus({ workspace = workspace }), {})
    hl.bind("SUPER + " .. key, hl.dsp.focus({ workspace = workspace }), {})
end

-- Prev/next workspace with (ALT/SUPER "[" or "]")
for _, modifier in ipairs({ "ALT", "SUPER" }) do
    hl.bind(modifier .. " + bracketleft", hl.dsp.focus({ workspace = "-1" }), {})
    hl.bind(modifier .. " + bracketright", hl.dsp.focus({ workspace = "+1" }), {})
end

-- Move window to workspace (ALT/SUPER+SHIFT numbers)
for _, bind in ipairs(workspace_keys) do
    local key = bind[1]
    local workspace = bind[2]

    hl.bind("ALT + SHIFT + " .. key, function()
        scratchpad_move_active_to_workspace(workspace)
    end, {})
    hl.bind("SUPER + SHIFT + " .. key, function()
        scratchpad_move_active_to_workspace(workspace)
    end, {})
end

-- Quick resize (ALT+Y/O/I/U / hold)
for _, bind in ipairs({
    { "Y", -30, 0 },
    { "O", 30, 0 },
    { "I", 0, 30 },
    { "U", 0, -30 },
}) do
    hl.bind("ALT + " .. bind[1], hl.dsp.window.resize({ x = bind[2], y = bind[3], relative = true }), { repeating = true })
end

-- Resize (ALT/SUPER+CTRL arrows + hjkl / hold)
for _, bind in ipairs(resize_keys) do
    local key = bind[1]
    local x = bind[2]
    local y = bind[3]
    local action = hl.dsp.window.resize({ x = x, y = y, relative = true })

    hl.bind("ALT + CTRL + " .. key, action, { repeating = true })
    hl.bind("SUPER + CTRL + " .. key, action, { repeating = true })
end

-- Mouse (ALT/SUPER mouse-left/right / hold)
hl.bind("ALT + mouse:272", hl.dsp.window.drag(), { mouse = true })
hl.bind("ALT + mouse:273", hl.dsp.window.resize(), { mouse = true })
hl.bind("SUPER + mouse:272", hl.dsp.window.drag(), { mouse = true })
hl.bind("SUPER + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- Digital vibrance quick adjust (SUPER+ALT+[] & SUPER+ALT+\; SUPER+ALT+CTRL+V toggle)
hl.bind("SUPER + ALT + bracketright", hl.dsp.exec_cmd(vibrance_shader .. " up"), {})
hl.bind("SUPER + ALT + bracketleft", hl.dsp.exec_cmd(vibrance_shader .. " down"), {})
hl.bind("SUPER + ALT + backslash", hl.dsp.exec_cmd(vibrance_shader .. " toggle"), {})
hl.bind("SUPER + ALT + CTRL + V", hl.dsp.exec_cmd(vibrance_shader .. " toggle"), {})

-- Zoom script (SUPER +/-)
for _, bind in ipairs({
    { "SUPER + equal", "+", true },
    { "SUPER + minus", "-", true },
    { "SUPER + SHIFT + equal", "++", true },
    { "SUPER + SHIFT + minus", "--", true },
    { "SUPER + backspace", "reset", false },
    { "SUPER + backslash", "rigid", false },
    { "SUPER + CTRL + equal", "+ step:5%", true },
    { "SUPER + CTRL + minus", "- step:5%", true },
}) do
    hl.bind(bind[1], hl.dsp.exec_cmd(zoom .. " " .. bind[2]), bind[3] and { repeating = true } or {})
end

-- Scratchpad (SUPER+x toggles visibility; SUPER+CTRL+x sends/restores the active window)
hl.bind("SUPER + X", hl.dsp.workspace.toggle_special("magic"), {})
hl.bind("SUPER + CTRL + X", scratchpad_toggle_active_window, {})

-- Misc (SUPER+F12)
hl.bind("SUPER + F12", hl.dsp.exec_cmd("sh -c 'ver=$(hyprctl version | awk \"/^Hyprland /{print \\$2; exit}\"); [ -z \\\"$ver\\\" ] && ver=\\\"unknown\\\"; notify-send \"Hyprland Version\" \"$ver\"'"), {})
hl.bind("SUPER + CTRL + F12", hl.dsp.exec_cmd("notify-send \"Debug\" \"$(hyprctl activewindow -j | jq -r '.class, .title')\""), {})

-- Media & Brightness
for _, bind in ipairs(media_binds) do
    hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), bind[3])
end
hl.bind("SUPER + M", hl.dsp.exec_cmd(mute_unmute), {})

-- Keep the shared Quickshell Caps Lock state synchronized without polling.
-- The key remains available to applications and the event fires after the
-- lock state has changed, regardless of active Awtarchy submap.
hl.bind("Caps_Lock", hl.dsp.event("awtarchy-capslock"), {
    ignore_mods = true,
    locked = true,
    non_consuming = true,
    release = true,
    submap_universal = true,
})

-- Submap binds                        (Toggle on/off)
hl.bind("SUPER + ALT + N", hl.dsp.exec_cmd(noalt_on), {})
hl.bind("SUPER + ALT + M", hl.dsp.exec_cmd(mouse_on), {})
hl.bind("SUPER + ALT + V", hl.dsp.exec_cmd(vm_on), {})

-- ───────────────────────────────────────────────────────────────────────────────
-- noalt SUBMAP; Alt-only chords pass through to applications
-- ───────────────────────────────────────────────────────────────────────────────

hl.define_submap("noalt", function()
    -- Submap references in "noalt" (toggle off/on)  [empty file on exit]
    local noalt_off = _submap_off_cmd("noalt")
    local mouse_on = _submap_on_cmd("mouse")
    local vm_on = _submap_on_cmd("vm")

    -- App launchers / terminals in "noalt"
    for _, bind in ipairs({
        { "SUPER + D", app_launcher },
        { "SUPER + SHIFT + RETURN", terminal },
        { "SUPER + RETURN", terminal },
        { "SUPER + SHIFT + B", btop },
        { "SUPER + O", opencode_float },
        { "SUPER + B", web_browser },
        { "SUPER + SHIFT + A", awtarchy_management },
        { "SUPER + ALT + A", default_apps },
        { "SUPER + SHIFT + C", calculator },
        { "SUPER + SHIFT + M", maccel },
    }) do
        hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
    end
    hl.bind("SUPER + CTRL + M", hl.dsp.exec_cmd(hyprmoncfg), {})

    -- Audio mixer in "noalt"
    hl.bind("SUPER + V", hl.dsp.exec_cmd(wiremix), {})

    -- Notification center in "noalt"
    hl.bind("SUPER + N", hl.dsp.exec_cmd(notifications_toggle), {})

    -- Notification dismiss in "noalt"
    for _, key in ipairs({
        "SUPER + SPACE",
    }) do
        hl.bind(key, hl.dsp.exec_cmd(notification_dismiss), {})
    end

    -- Terminal utilities (smtty) in "noalt"
    hl.bind("SUPER + ALT + G", hl.dsp.exec_cmd(smtty), {})
    hl.bind("SUPER + ALT + L", hl.dsp.exec_cmd("smtty -S -l"), {})
    hl.bind("SUPER + ALT + O", hl.dsp.exec_cmd(smtty_O), {})
    hl.bind("SUPER + ALT + K", hl.dsp.exec_cmd("smtty -k"), {})

    -- UI / compositor toggles in "noalt"
    for _, bind in ipairs({
        { "SUPER + ALT + T", hyprbars_toggle },
        { "SUPER + ALT + B", bar_rotate },
        { "SUPER + ALT + CTRL + B", bar_toggle },
        { "SUPER + CTRL + B", bar_flip },
        { "SUPER + A", toggle_animations },
        }) do
        hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
    end

    -- Brightness / color temperature in "noalt"
    hl.bind("SUPER + ALT + backspace", hl.dsp.exec_cmd(hypr_quicksettings), {})
    hl.bind("SUPER + ALT + e", hl.dsp.exec_cmd(lockscreen_editor), {})
    hl.bind("SUPER + ALT + equal", hl.dsp.exec_cmd(hypr_ddc_brightness .. " up 5"), {})
    hl.bind("SUPER + ALT + minus", hl.dsp.exec_cmd(hypr_ddc_brightness .. " down 5"), {})
    hl.bind("SUPER + ALT + CTRL + bracketright", hl.dsp.exec_cmd(hyprsunset_ctl .. " up"), {})
    hl.bind("SUPER + ALT + CTRL + bracketleft", hl.dsp.exec_cmd(hyprsunset_ctl .. " down"), {})
    hl.bind("SUPER + ALT + CTRL + N", hl.dsp.exec_cmd(hyprsunset_ctl .. " toggle"), {})

    -- File managers / system in "noalt"
    hl.bind("SUPER + E", hl.dsp.exec_cmd(file_manager), {})
    hl.bind("SUPER + SHIFT + E", hl.dsp.exec_cmd(yazi), {})
        hl.bind("SUPER + I", hl.dsp.exec_cmd(hyprpicker), {})
    hl.bind("SUPER + P", function()
        hl.dispatch(hl.dsp.submap("power-menu-fast-noalt"))
        hl.dispatch(hl.dsp.exec_cmd(power_menu_noalt))
    end, {})

    -- Themes / wallpaper
    for _, bind in ipairs({
        { "SUPER + W", wallpicker },
        { "SUPER + SHIFT + W", "bash ~/.config/awtarchy/scripts/awtwall.sh --random-current" },
        { "SUPER + CTRL + W", "bash ~/.config/awtarchy/scripts/awtwall.sh --random-all" },
        { "SUPER + ALT + W", "bash ~/.config/awtarchy/scripts/awtwall.sh --random-all-different" },
        { "SUPER + T", theme_select },
    }) do
        hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
    end

    -- Capture / clipboard / misc in "noalt"
    for _, bind in ipairs({
        { "SUPER + C", clipboard_history },
        { "SUPER + S", qr_scan },
        { "SUPER + SHIFT + X", screenshot_select },
        { "SUPER + SHIFT + S", screenshot_window },
        { "SUPER + SHIFT + F", screenshot_full },
        { "SUPER + SHIFT + D", screenshot_display },
        { "SUPER + SHIFT + G", gif_capture },
    }) do
        hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), {})
    end

    -- Window management in "noalt"
    for _, bind in ipairs({
        { "SUPER + Q", hl.dsp.window.close() },
        { "SUPER + SHIFT + Q", hl.dsp.window.close() },
        { "SUPER + ALT + Q", hl.dsp.exec_cmd("hyprctl kill") },
        { "SUPER + Y", hl.dsp.window.pin() },
        { "SUPER + SHIFT + R", hl.dsp.layout("togglesplit") },
        { "SUPER + R", hl.dsp.layout("swapsplit") },
        { "SUPER + F", hl.dsp.window.float({ action = "toggle" }) },
        { "SUPER + CTRL + F", hl.dsp.window.fullscreen({ mode = "fullscreen", action = "toggle" }) },
        { "SUPER + TAB", hl.dsp.window.cycle_next({ next = true }) },
        { "SUPER + TAB", (hl.dsp.window.bring_to_top and hl.dsp.window.bring_to_top() or hl.dsp.window.alter_zorder({ mode = "top" })) },
        { "SUPER + SHIFT + TAB", hl.dsp.window.cycle_next({ next = false }) },
    }) do
        hl.bind(bind[1], bind[2], {})
    end

    -- Focus move in "noalt" (SUPER arrows + hjkl)
    for _, bind in ipairs(movement_keys) do
        hl.bind("SUPER + " .. bind[1], hl.dsp.focus({ direction = bind[2] }), {})
    end

    -- Window move in "noalt" (SUPER+SHIFT arrows + hjkl)
    for _, bind in ipairs(movement_keys) do
        hl.bind("SUPER + SHIFT + " .. bind[1], hl.dsp.window.move({ direction = bind[2] }), {})
    end

    -- Send current workspace to monitor in "noalt" (SUPER+CTRL+SHIFT arrows + brackets)
    for _, bind in ipairs({
        { "left", "-1" },
        { "right", "+1" },
        { "up", "-1" },
        { "down", "+1" },
        { "bracketleft", "-1" },
        { "bracketright", "+1" },
    }) do
        hl.bind("SUPER + CTRL + SHIFT + " .. bind[1], hl.dsp.workspace.move({ monitor = bind[2] }), {})
    end

    -- Workspaces in "noalt" (SUPER numbers)
    for _, bind in ipairs(workspace_keys) do
        hl.bind("SUPER + " .. bind[1], hl.dsp.focus({ workspace = bind[2] }), {})
    end

    -- Prev/next workspace with (SUPER "[" or "]")
    hl.bind("SUPER + bracketleft", hl.dsp.focus({ workspace = "-1" }), {})
    hl.bind("SUPER + bracketright", hl.dsp.focus({ workspace = "+1" }), {})

    -- Move window to workspace in "noalt" (SUPER+SHIFT numbers)
    for _, bind in ipairs(workspace_keys) do
        local workspace = bind[2]
        hl.bind("SUPER + SHIFT + " .. bind[1], function()
            scratchpad_move_active_to_workspace(workspace)
        end, {})
    end

    -- Resize in "noalt" (SUPER+CTRL arrows + hjkl / hold)
    for _, bind in ipairs(resize_keys) do
        hl.bind("SUPER + CTRL + " .. bind[1], hl.dsp.window.resize({ x = bind[2], y = bind[3], relative = true }), { repeating = true })
    end

    -- Mouse in "noalt" (SUPER mouse-left/right / hold)
    hl.bind("SUPER + mouse:272", hl.dsp.window.drag(), { mouse = true })
    hl.bind("SUPER + mouse:273", hl.dsp.window.resize(), { mouse = true })

    -- Digital vibrance quick adjust (SUPER+ALT+[] & SUPER+ALT+\; SUPER+ALT+CTRL+V toggle)
    hl.bind("SUPER + ALT + bracketright", hl.dsp.exec_cmd(vibrance_shader .. " up"), {})
    hl.bind("SUPER + ALT + bracketleft", hl.dsp.exec_cmd(vibrance_shader .. " down"), {})
    hl.bind("SUPER + ALT + backslash", hl.dsp.exec_cmd(vibrance_shader .. " toggle"), {})
    hl.bind("SUPER + ALT + CTRL + V", hl.dsp.exec_cmd(vibrance_shader .. " toggle"), {})

    -- Zoom script in "noalt" (SUPER +/-)
    for _, bind in ipairs({
        { "SUPER + equal", "+", true },
        { "SUPER + minus", "-", true },
        { "SUPER + SHIFT + equal", "++", true },
        { "SUPER + SHIFT + minus", "--", true },
        { "SUPER + backspace", "reset", false },
        { "SUPER + backslash", "rigid", false },
        { "SUPER + CTRL + equal", "+ step:5%", true },
        { "SUPER + CTRL + minus", "- step:5%", true },
    }) do
        hl.bind(bind[1], hl.dsp.exec_cmd(zoom .. " " .. bind[2]), bind[3] and { repeating = true } or {})
    end

    -- Scratchpad in "noalt" (SUPER+x toggles visibility; SUPER+CTRL+x sends/restores the active window)
    hl.bind("SUPER + X", hl.dsp.workspace.toggle_special("magic"), {})
    hl.bind("SUPER + CTRL + X", scratchpad_toggle_active_window, {})

    -- Misc in "noalt" (SUPER+F12)
    hl.bind("SUPER + F12", hl.dsp.exec_cmd("sh -c 'ver=$(hyprctl version | awk \"/^Hyprland /{print \\$2; exit}\"); [ -z \\\"$ver\\\" ] && ver=\\\"unknown\\\"; notify-send \"Hyprland Version\" \"$ver\"'"), {})
    hl.bind("SUPER + CTRL + F12", hl.dsp.exec_cmd("notify-send \"Debug\" \"$(hyprctl activewindow -j | jq -r '.class, .title')\""), {})

    -- Media & Brightness
    for _, bind in ipairs(media_binds) do
        hl.bind(bind[1], hl.dsp.exec_cmd(bind[2]), bind[3])
    end
    hl.bind("SUPER + M", hl.dsp.exec_cmd(mute_unmute), {})

    -- Submap binds in "noalt"             (Toggle off/on)
    hl.bind("SUPER + ALT + N", hl.dsp.exec_cmd(noalt_off), {})
    hl.bind("SUPER + ALT + M", hl.dsp.exec_cmd(mouse_on), {})
    hl.bind("SUPER + ALT + V", hl.dsp.exec_cmd(vm_on), {})
end)

-- ───────────────────────────────────────────────────────────────────────────────
-- MOUSE SUBMAP
-- ───────────────────────────────────────────────────────────────────────────────

hl.define_submap("mouse", function()
    -- Submap references in "mouse" (Toggle off)  [empty file on exit]
    local mouse_off = _submap_off_cmd("mouse")

    -- Pointer-only window controls. Keep normal keyboard input available to
    -- focused applications while mouse mode is active.
    hl.bind("mouse:272", hl.dsp.window.drag(), { mouse = true })
    hl.bind("mouse:273", hl.dsp.window.resize(), { mouse = true })
    hl.bind("mouse:274", hl.dsp.window.float({ action = "toggle" }), {})

    -- Submap binds in "mouse"  (Toggle off/on)
    hl.bind("SUPER + ALT + M", hl.dsp.exec_cmd(mouse_off), {})
    hl.bind("SUPER + ALT + N", hl.dsp.exec_cmd(noalt_on), {})
    hl.bind("SUPER + ALT + V", hl.dsp.exec_cmd(vm_on), {})
end)

-- ───────────────────────────────────────────────────────────────────────────────
-- VIRTUAL MACHINE SUBMAP
-- ───────────────────────────────────────────────────────────────────────────────

hl.define_submap("vm", function()
    -- Submap references in "vm" (Toggle off)  [empty file on exit]
    local vm_off = _submap_off_cmd("vm")
    
    -- Binds
    for _, bind in ipairs({
        { "SUPER + ALT + Q", hl.dsp.window.close(), {} },
        { "SUPER + ALT + F", hl.dsp.window.float({ action = "toggle" }), {} },
        { "SUPER + ALT + P", hl.dsp.exec_cmd(app_launcher), {} },
        { "SUPER + ALT + SHIFT + A", hl.dsp.exec_cmd(awtarchy_management), {} },
        { "SUPER + ALT + A", hl.dsp.exec_cmd(default_apps), {} },
        { "SUPER + ALT + C", hl.dsp.exec_cmd(calculator), {} },
        { "SUPER + ALT + CTRL + V", hl.dsp.exec_cmd(wiremix), {} },
        { "SUPER + ALT + CTRL + S", hl.dsp.exec_cmd(qr_scan), {} },
        { "SUPER + ALT + X", hl.dsp.exec_cmd(screenshot_select), {} },
        { "SUPER + ALT + S", hl.dsp.exec_cmd(screenshot_window), {} },
        { "SUPER + ALT + D", hl.dsp.exec_cmd(screenshot_display), {} },
        { "SUPER + ALT + G", hl.dsp.exec_cmd(gif_capture), {} },
        { "SUPER + ALT + RETURN", hl.dsp.exec_cmd(terminal), {} },
        { "SUPER + ALT + SPACE", hl.dsp.exec_cmd(notification_dismiss), { repeating = true } },
        { "SUPER + ALT + mouse:272", hl.dsp.window.drag(), { mouse = true } },
        { "SUPER + ALT + mouse:273", hl.dsp.window.resize(), { mouse = true } },
        { "SUPER + ALT + mouse:274", hl.dsp.window.float({ action = "toggle" }), {} },
    }) do
        hl.bind(bind[1], bind[2], bind[3])
    end

    -- Workspaces (SUPER+ALT numbers)
    for _, bind in ipairs(workspace_keys) do
        hl.bind("SUPER + ALT + " .. bind[1], hl.dsp.focus({ workspace = bind[2] }), {})
    end

    -- Move window to workspace (SUPER+ALT+SHIFT numbers)
    for _, bind in ipairs(workspace_keys) do
        local workspace = bind[2]
        hl.bind("SUPER + ALT + SHIFT + " .. bind[1], function()
            scratchpad_move_active_to_workspace(workspace)
        end, {})
    end

    -- Submap binds in "vm"            (Toggle off/on)
    hl.bind("SUPER + ALT + V", hl.dsp.exec_cmd(vm_off), {})
    hl.bind("SUPER + ALT + M", hl.dsp.exec_cmd(mouse_on), {})
    hl.bind("SUPER + ALT + N", hl.dsp.exec_cmd(noalt_on), {})
end)

-- ───────────────────────────────────────────────────────────────────────────────
-- RULES
-- ───────────────────────────────────────────────────────────────────────────────

-- Hyprland 0.57: workspace gaps replace deprecated dwindle.special_scale_factor.
-- 54px vertical / 96px horizontal approximates the old 0.9 scale at 1920x1080.
-- Unlike proportional scaling, these gaps are fixed pixels on other monitor sizes.
hl.workspace_rule({ workspace = "special:magic", gaps_out = { top = 54, right = 96, bottom = 54, left = 96 } })

local awtarchy_floating_windows = false -- AWTARCHY_FLOATING_WINDOWS

-- Games: send to workspace 1, strip effects, fullscreen, allow tearing, keep awake
-- Note: Proton/Wine windows often have class like "game.exe" (not "Wine"), so we also match *.exe.
local games = "^(steam_app_.*|lutris_game_class|minigalaxy|playnite_game_class|gamescope|chiaki|moonlight|com\\.moonlight_stream\\.Moonlight|.*\\.exe)$"

if awtarchy_floating_windows then
    hl.window_rule({ match = { class = ".*" }, float = true })
    hl.window_rule({ match = { class = games }, tile = true })
end
-- Mark these windows as "game" content type so render:direct_scanout=2 can auto-engage
hl.window_rule({ match = { class = games }, content = "game" })
-- other $games window rules
hl.window_rule({ match = { class = games }, workspace = "1 silent" })
hl.window_rule({ match = { class = games }, no_anim = true })
hl.window_rule({ match = { class = games }, no_blur = true })
hl.window_rule({ match = { class = games }, no_shadow = true })
hl.window_rule({ match = { class = games }, decorate = false })
hl.window_rule({ match = { class = games }, border_size = 0 })
hl.window_rule({ match = { class = games }, rounding = 0 })
hl.window_rule({ match = { class = games }, fullscreen = true })
hl.window_rule({ match = { class = games }, immediate = true })
hl.window_rule({ match = { class = games }, idle_inhibit = "always" })

-- Workspace auto-assignments
hl.window_rule({ match = { class = "^(firefox|librewolf|Mullvad Browser|Cromite|brave-browser|io\\.github\\.ungoogled_software\\.ungoogled_chromium)$" }, workspace = "2 silent" })
hl.window_rule({ match = { class = "^(discord|com\\.discordapp\\.Discord|vesktop|dev\\.vencord\\.Vesktop|brave-app\\.revolt\\.chat__-.*|chat\\.revolt\\.RevoltDesktop|info\\.mumble\\.Mumble|fluxer|Fluxer)$" }, workspace = "3 silent" })
hl.window_rule({ match = { class = "^(steam|com\\.valvesoftware\\.Steam|SteamChat|net\\.lutris\\.Lutris|itch|io\\.itch\\.itch|heroic|com\\.heroicgameslauncher\\.hgl|r2modman)$" }, workspace = "4 silent" })
hl.window_rule({ match = { class = "^(Spotify|com\\.spotify\\.Client|brave-music\\.youtube\\.com__-.*)$" }, workspace = "5 silent" })
hl.window_rule({ match = { title = "^(.*YouTube Music.*)$" }, workspace = "5 silent" })
hl.window_rule({ match = { class = "^(org\\.telegram\\.desktop|brave-web\\.telegram\\.org__a_-.*|brave-messages\\.google\\.com__-.*)$" }, workspace = "6 silent" })
hl.window_rule({ match = { title = "^(Telegram Web)$" }, workspace = "6 silent" })
hl.window_rule({ match = { class = "^(Messages)$" }, workspace = "6 silent" })
hl.window_rule({ match = { class = "^(Telegram)$" }, workspace = "6 silent" })
hl.window_rule({ match = { class = "^(Vncviewer|rustdesk)$" }, workspace = "7 silent" })
hl.window_rule({ match = { class = "^(com\\.github\\.IsmaelMartinez\\.teams_for_linux)$" }, workspace = "8 silent" })
hl.window_rule({ match = { class = "^(kdenlive|org\\.kde\\.kdenlive|org\\.shotcut\\.Shotcut|krita|org\\.kde\\.krita)$" }, workspace = "9 silent" })
hl.window_rule({ match = { class = "^(obs|com\\.obsproject\\.Studio|gpu-screen-recorder|gpu-screen-recorder-gtk|gpu-screen-recorder-ui|gsr-ui|com\\.dec05eba\\.gpu_screen_recorder)$" }, workspace = "10 silent" })

-- Global behavior / XWayland quirks
hl.window_rule({ match = { class = ".*" }, suppress_event = "maximize" })
hl.window_rule({ match = { class = "^$", title = "^$", xwayland = true, float = true, fullscreen = false, pin = false }, no_focus = true })
hl.window_rule({ match = { xwayland = true }, no_blur = true })
hl.window_rule({ match = { class = "^(steam)$", title = "^$" }, stay_focused = true })
hl.window_rule({ match = { class = "^(steam)$", title = "^$" }, min_size = { 1, 1 } })

-- Picture-in-Picture
local pip = "^([Pp]icture[-\\s]?[Ii]n[-\\s]?[Pp]icture)(.*)$"
hl.window_rule({ match = { title = pip }, float = true })
hl.window_rule({ match = { title = pip }, keep_aspect_ratio = true })
hl.window_rule({ match = { title = pip }, move = { "(monitor_w*0.73)", "(monitor_h*0.70)" } })
hl.window_rule({ match = { title = pip }, size = { "(monitor_w*0.25)", "(monitor_h*0.25)" } })
hl.window_rule({ match = { title = pip }, pin = true })

-- Dialogs float+center
local dialogs = "^(Open File|Select a File|Choose wallpaper|Open Folder|Save As|Library|File Upload)(.*)$"
hl.window_rule({ match = { title = dialogs }, float = true })
hl.window_rule({ match = { title = dialogs }, center = true })
-- Dedicated sound file chooser, not every Zenity window.
local session_sound_dialog = "^Choose (login|lock|unlock) sound$"
hl.window_rule({ match = { title = session_sound_dialog }, float = true })
hl.window_rule({ match = { title = session_sound_dialog }, center = true })

-- Transparency
-- Foot uses [colors] alpha=0.85 in foot.ini, matching the retained optional
-- Alacritty [window] opacity=0.85. Global Hyprland blur remains enabled.
-- Do not add an extra 0.85 opacity rule for either terminal: compositor opacity
-- would multiply with the terminal's own alpha and make it too transparent.
hl.window_rule({ match = { class = "^(wofi)$" }, opacity = "0.85 0.85" })
hl.window_rule({ match = { class = "^(Spotify)$" }, opacity = "0.85 0.85" })
hl.window_rule({ match = { title = "^(YouTube Music|YouTube Music - .+ - YouTube Music|YouTube Music - 1\\. YouTube Music)$" }, opacity = "0.85 0.85" })
hl.window_rule({ match = { class = "^(com\\.github\\.th_ch\\.youtube_music|brave-music\\.youtube\\.com__-.*)$" }, opacity = "0.85 0.85" })
hl.window_rule({ match = { class = "^(pcmanfm-qt|localsend|org\\.pulseaudio\\.pavucontrol|net\\.davidotek\\.pupgui2|wallpicker)$" }, opacity = "0.95 0.95" })

-- Float + size + center
hl.window_rule({ match = { class = "^awtarchy-qalc$" }, float = true })
hl.window_rule({ match = { class = "^awtarchy-qalc$" }, size = { 347, 510 } })
hl.window_rule({ match = { class = "^awtarchy-qalc$" }, center = true })

hl.window_rule({ match = { class = "^org\\.pulseaudio\\.pavucontrol$" }, float = true })
hl.window_rule({ match = { class = "^org\\.pulseaudio\\.pavucontrol$" }, size = { "(monitor_w*0.55)", "(monitor_h*0.70)" } })
hl.window_rule({ match = { class = "^org\\.pulseaudio\\.pavucontrol$" }, center = true })

hl.window_rule({ match = { class = "^(Pulsemixer)$" }, float = true })
hl.window_rule({ match = { class = "^(Pulsemixer)$" }, size = { "(monitor_w*0.55)", "(monitor_h*0.70)" } })
hl.window_rule({ match = { class = "^(Pulsemixer)$" }, center = true })

hl.window_rule({ match = { class = "^(Wiremix)$" }, float = true })
hl.window_rule({ match = { class = "^(Wiremix)$" }, size = { "(monitor_w*0.65)", "(monitor_h*0.70)" } })
hl.window_rule({ match = { class = "^(Wiremix)$" }, center = true })

hl.window_rule({ match = { class = "^(hypr_quicksettings)$" }, float = true })
hl.window_rule({ match = { class = "^(hypr_quicksettings)$" }, size = { "(monitor_w*0.70)", "(monitor_h*0.50)" } })
hl.window_rule({ match = { class = "^(hypr_quicksettings)$" }, center = true })

hl.window_rule({ match = { class = "^(awtarchy-tips-tui)$" }, float = true })
hl.window_rule({ match = { class = "^(awtarchy-tips-tui)$" }, size = { "(monitor_w*0.50)", "(monitor_h*0.50)" } })
hl.window_rule({ match = { class = "^(awtarchy-tips-tui)$" }, center = true })

hl.window_rule({ match = { class = "^awtarchy-default-apps$" }, float = true })
hl.window_rule({ match = { class = "^awtarchy-default-apps$" }, size = { 540, 460 } })
hl.window_rule({ match = { class = "^awtarchy-default-apps$" }, center = true })

hl.window_rule({ match = { class = "^(maccel)$" }, float = true })
hl.window_rule({ match = { class = "^(maccel)$" }, size = { "(monitor_w*0.90)", "(monitor_h*0.96)" } })
hl.window_rule({ match = { class = "^(maccel)$" }, center = true })

hl.window_rule({ match = { class = "^(hyprmoncfg)$" }, float = true })
hl.window_rule({ match = { class = "^(hyprmoncfg)$" }, size = { "(monitor_w*0.85)", "(monitor_h*0.90)" } })
hl.window_rule({ match = { class = "^(hyprmoncfg)$" }, center = true })

hl.window_rule({ match = { class = "^(hyprbars)$" }, float = true })
hl.window_rule({ match = { class = "^(hyprbars)$" }, size = { "(monitor_w*0.30)", "(monitor_h*0.10)" } })
hl.window_rule({ match = { class = "^(hyprbars)$" }, center = true })

hl.window_rule({ match = { class = "^(smtty)$" }, float = true })
hl.window_rule({ match = { class = "^(smtty)$" }, size = { "(monitor_w*0.50)", "(monitor_h*0.65)" } })
hl.window_rule({ match = { class = "^(smtty)$" }, center = true })

hl.window_rule({ match = { class = "^(smtty-O)$" }, float = true })
hl.window_rule({ match = { class = "^(smtty-O)$" }, size = { "(monitor_w*0.50)", "(monitor_h*0.65)" } })
hl.window_rule({ match = { class = "^(smtty-O)$" }, center = true })

hl.window_rule({ match = { class = "^(wallpicker)$" }, float = true })
hl.window_rule({ match = { class = "^(wallpicker)$" }, size = { "(monitor_w*0.85)", "(monitor_h*0.90)" } })
hl.window_rule({ match = { class = "^(wallpicker)$" }, center = true })


hl.window_rule({ match = { class = "^(net\\.davidotek\\.pupgui2)$" }, float = true })
hl.window_rule({ match = { class = "^(net\\.davidotek\\.pupgui2)$" }, size = { "(monitor_w*0.45)", "(monitor_h*0.45)" } })
hl.window_rule({ match = { class = "^(net\\.davidotek\\.pupgui2)$" }, center = true })

hl.window_rule({ match = { class = "^(btop)$" }, float = true })
hl.window_rule({ match = { class = "^(btop)$" }, size = { "(monitor_w*0.80)", "(monitor_h*0.85)" } })
hl.window_rule({ match = { class = "^(btop)$" }, center = true })
hl.window_rule({ match = { class = "^(awtarchy-management)$" }, float = true })
hl.window_rule({ match = { class = "^(awtarchy-management)$" }, size = { "(monitor_w*0.80)", "(monitor_h*0.85)" } })
hl.window_rule({ match = { class = "^(awtarchy-management)$" }, center = true })

hl.window_rule({ match = { class = "^(awtarchy-opencode-float)$" }, float = true })
hl.window_rule({ match = { class = "^(awtarchy-opencode-float)$" }, size = { "(monitor_w*0.80)", "(monitor_h*0.85)" } })
hl.window_rule({ match = { class = "^(awtarchy-opencode-float)$" }, center = true })

-- Force Tile
hl.window_rule({ match = { class = "^(steam|com\\.valvesoftware\\.Steam)$", title = "^(Steam)$" }, tile = true })
hl.window_rule({ match = { class = "^(steam|com\\.valvesoftware\\.Steam)$", title = "^(Friends List)$" }, tile = true })

-- ───────────────────────────────────────────────────────────────────────────────
-- SCREENSHARE GUARD
-- ───────────────────────────────────────────────────────────────────────────────

local awtarchy_config_home = os.getenv("XDG_CONFIG_HOME")
if not awtarchy_config_home or awtarchy_config_home == "" then
    awtarchy_config_home = assert(os.getenv("HOME")) .. "/.config"
end

local awtarchy_screenshare_guard_v1 = dofile(awtarchy_config_home .. "/hypr/screenshare_guard.lua")

function awtarchy_screenshare_guard_set_group_v1(target, enabled)
    return awtarchy_screenshare_guard_v1.set_group(target, enabled)
end

function awtarchy_screenshare_guard_status_v1()
    return awtarchy_screenshare_guard_v1.status()
end

-- ───────────────────────────────────────────────────────────────────────────────
-- MANUAL SETUP
-- ───────────────────────────────────────────────────────────────────────────────

-- Sunshine / Moonlight Fix
-- Awtarchy configures the connect hook automatically when Sunshine is installed.
-- Sunshine service/autostart state is not changed.
-- READ SCRIPT:        cat ~/.config/hypr/scripts/sunshine-moonlight-fix.sh

-- ───────────────────────────────────────────────────────────────────────────────
-- .DESKTOP NOTES
-- ───────────────────────────────────────────────────────────────────────────────

-- ~/.local/share/applications/*

-- Steam Splitratio Script
-- Set split ratio between Steam and Friends List (runs once at startup with a timeout of 300s)
-- READ SCRIPT:        cat ~/.config/hypr/scripts/splitratio_steam.sh
-- .desktop override:  Exec=sh -lc 'pgrep -x steam >/dev/null && exit 0; /usr/bin/steam --disable-gpu "$@" & ALLOW_WAIT=1 "$HOME/.config/hypr/scripts/splitratio_steam.sh" &' _ %U
-- Check file:         cat ~/.local/share/applications/steam.desktop
