Notes From Repo: https://github.com/dillacorn/awtarchy

## Important: Use your native libinput mouse curve in Proton games

Games requesting raw mouse input can bypass the desktop's libinput acceleration curve. Unlike Maccel, native libinput does not transform raw kernel input. If you configured or converted a native curve in Awtarchy's Libinput / Maccel Manager and want to use it in a Proton game, select [GE-Proton](https://github.com/GloriousEggroll/proton-ge-custom) and open Steam > game Properties > General > Launch Options:

```bash
PROTON_ENABLE_WAYLAND=1 WAYLANDDRV_RAWINPUT=0 gamemoderun %command%
```

`PROTON_ENABLE_WAYLAND=1` requests Wine's Wayland backend; `WAYLANDDRV_RAWINPUT=0` selects accelerated mouse input on supported builds. GameMode is optional: remove `gamemoderun` if it is not installed. Merge these variables with existing launch options, keeping a single `%command%` and any game arguments. Restart the game after changing its options.

This is a per-game setting, not a global requirement. It applies when Maccel is inactive and you want the compositor's native libinput curve. GE-Proton documents the option; other Proton builds and Gamescope paths may behave differently. Native Linux games requesting raw input may still bypass acceleration. Test without Gamescope first if the curve does not apply.

### Heroic Games Launcher and other non-Steam launchers

Select GE-Proton for the game. In Heroic, open game Settings > Advanced > Environment Variables and add:

| Name | Value |
| --- | --- |
| `PROTON_ENABLE_WAYLAND` | `1` |
| `WAYLANDDRV_RAWINPUT` | `0` |

For optional GameMode, enable the built-in GameMode setting **or** add `gamemoderun` as the wrapper command with empty wrapper arguments. Do not use both methods. Do not enter `gamemoderun = 1` as an environment variable or use Steam's `%command%` placeholder.

Other launchers, such as Lutris and Bottles, can use the same two variables in the game's environment with a compatible Proton runner. Preserve other existing variables, select a build supporting Wine Wayland and accelerated input, then restart the game. See [Heroic's environment variable guide](https://github.com/Heroic-Games-Launcher/HeroicGamesLauncher/wiki/Environment-Variables).

For matching Maccel's Y/X and sensor rotation with mouse firmware, see [Matching Maccel with mouse hardware](../UPDATING.md#matching-maccel-with-mouse-hardware). The reference is X 1600 DPI, Y 1890 DPI (Y/X 1.18125), and -1° rotation.

### Tip: Use Glorious Egg Roll if you're having trouble with proton experimental (bleeding edge)

### These are unique launch options depending on the game and use case for [hyprland](https://github.com/hyprwm/Hyprland)

```hyprctl eval 'hl.monitor({ output = "<name>", mode = "<resolution>@<refresh_rate>", position = "<position>", scale = <scale> })'```

## Counter-Strike 2 ~ 1352x1080 4:3 stretched 240hz
```hyprctl eval 'hl.monitor({ output = "DP-2", mode = "1352x1080@240", position = "0x0", scale = 1 })'; gamemoderun %command% -novid +fps_max 0; hyprctl eval 'hl.monitor({ output = "DP-2", mode = "1920x1080@240", position = "0x0", scale = 1 })'```

## The Finals ~ 1352x1080 4:3 stretched 240hz
```hyprctl eval 'hl.monitor({ output = "DP-2", mode = "1352x1080@240", position = "0x0", scale = 1 })'; gamemoderun %command% -novid +fps_max 0 -high -dx12; hyprctl eval 'hl.monitor({ output = "DP-2", mode = "1920x1080@240", position = "0x0", scale = 1 })'```

## The Finals ~ 1680x1050 16:10 stretched 240hz
```hyprctl eval 'hl.monitor({ output = "DP-2", mode = "1680x1050@240", position = "0x0", scale = 1 })'; gamemoderun %command% -novid +fps_max 0 -high -dx12; hyprctl eval 'hl.monitor({ output = "DP-2", mode = "1920x1080@240", position = "0x0", scale = 1 })'```

### personal settings example (Zowie 400hz) + added OBS_VKCAPTURE=1 for better video capture performance OBS plugin.
```hyprctl eval 'hl.monitor({ output = "DP-1", mode = "1352x1080@400", position = "0x0", scale = 1 })'; PROTON_ENABLE_WAYLAND=1 OBS_VKCAPTURE=1 gamemoderun %command% -novid +fps_max 0 -high -dx12; hyprctl eval 'hl.monitor({ output = "DP-1", mode = "1920x1080@400", position = "0x0", scale = 1 })'```

### Using gamescope? - checkout [smtty!](https://github.com/dillacorn/smtty)


# [Lossless Scaling](https://store.steampowered.com/app/993090/Lossless_Scaling/)
# [lsfg-vk for Linux](https://github.com/PancakeTAS/lsfg-vk)

## The Finals
Launch Options:
```LSFG_PROCESS=TheFinals gamemoderun %command% -novid +fps_max 0 -high -dx12```

lsfg-vk conf.toml
```
[[game]] # override The Finals
exe = "TheFinals"

multiplier = 2
performance_mode = true
experimental_present_mode = "mailbox"
```
cap frame rate to a consistantly achieved value.. for me that's 120fps unfortunantly and I hate how this game preforms but it's a good example.

Ideally I won't be using lossless scaling for this title.

## Elden Ring
(60fps lock multiplied by 4 = 240 fps)

lsfg-vk conf.toml
```
[[game]] # override Elden Ring Nightreign
exe = "nightreign"

multiplier = 4
performance_mode = false
```
