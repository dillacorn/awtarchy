# Yazi customizations (Linux)

Awtarchy and win-glaze-dots share the same **optional user-owned Lua extension** design. Your extension is loaded after the managed `init.lua` has registered its plugins, UI callbacks, and functions.

## Optional user Lua file

Create **`~/.config/yazi/custom.lua`** yourself. It is deliberately not shipped as a managed file. The installed Linux `init.lua` loads it automatically, without modifying any existing Yazi source.

Example `custom.lua`:

```lua
-- My Yazi customizations. This file belongs to me.
-- To configure an installed personal plugin, for example:
-- require("my-plugin"):setup()
```

This file can add functions used by your own keybindings, configure plugins, or intentionally override managed Lua definitions. Because it loads last, the current managed definitions are already in place. An absent `custom.lua` does nothing; a syntax/runtime error in your own file is reported by Yazi, not silently ignored.

Yazi's `YAZI_CONFIG_HOME` environment variable takes priority. Without it, the loader uses `XDG_CONFIG_HOME` (or `HOME/.config`) and the platform's usual Yazi config directory. The loader lives in `config/yazi/init.lua`.

## TOML settings and keybindings

**Do not create `custom.toml` expecting Yazi to load it.** Yazi's supported configuration is its `yazi.toml`, `keymap.toml`, and `theme.toml`; there is no supported generic TOML include file in these configurations.

Edit the relevant managed TOML in place if you need a custom option. For keyboard bindings, the `prepend_keymap` and `append_keymap` arrays in `keymap.toml` control precedence. Awtarchy/WGDot-managed bindings may already occupy higher-priority positions, so check for duplicate chords instead of appending an ineffective binding.

**Awtarchy:** `awtarchy update` in preserve mode keeps the live version of any modified managed Yazi file and reports a manual-merge warning. A fresh/unchanged file still updates normally. An explicit clean reset can replace managed TOML/Lua after backups; it does not manage `custom.lua`.

User-owned plugins under `plugins/` are never adopted merely because they are in the same directory. Avoid editing a managed plugin directly where a distinct personal plugin can provide the desired behavior.

## Upgrade and verification

1. Save your personal Lua code in `custom.lua`, outside of any managed file or plugin.
2. Restart Yazi; already-running Yazi sessions do not automatically reload Lua.
3. Update managed configs normally. Check warnings and merge upstream changes into any preserved customized TOML yourself, rather than resetting personal changes.

The extension does not replace Yazi's TOML parser or the existing update-preservation safeguards.

References: [Yazi configuration](https://yazi-rs.github.io/docs/configuration/overview/) and [Yazi plugins](https://yazi-rs.github.io/docs/plugins/overview/).
