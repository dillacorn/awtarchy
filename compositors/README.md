# Optional compositor implementations

This directory contains the Awtarchy-managed source files for alternative
Wayland compositors. These are optional components, not part of the default
Hyprland configuration.

- [Sway](sway/README.md): managed Sway configuration, Quickshell integration,
  session helpers, settings migration, and installer/updater support.
- [Umbriel](umbriel/README.md): maintained Umbriel TOML, Awtarchy Quickshell
  rendering, source-to-Umbriel configuration migration, and session tooling.

Awtarchy's default Hyprland source stays under `config/hypr/`, and the
shared Quickshell source remains under `config/quickshell/awtarchy/`.

**Repository paths are not installation paths.** User-owned compositor
configuration stays in its existing `~/.config/sway/`, `~/.config/umbriel/`,
and `~/.config/hypr/` locations. Older Sway `awtarchy-trial` paths remain supported. Umbriel uses
`~/.config/umbriel/awtarchy`, retaining older trial files as a fallback.

All three compositors share the [Libinput / Maccel Manager](../UPDATING.md#libinput--maccel-manager). The embedded mouse guides use X 1600 DPI, Y 1890 DPI, Y/X 1.18125 and -1° rotation; native custom curves are supported by Hyprland and Umbriel, while Sway supports flat/adaptive speed.

Do not install by copying this source tree manually. Use the Awtarchy
compositor manager so dependency, ownership, and preservation checks apply.
