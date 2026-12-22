# `awtarchy-shell`

#### [INSTALL.md](INSTALL.md) · [UPDATING.md](UPDATING.md) · [Releases](https://github.com/dillacorn/awtarchy/releases)

pronounced: **aw-tar-chee**

**awtarchy** is a lightweight desktop overlay for **Arch Linux and CachyOS**, not a distribution. Install a supported base system first, then apply Awtarchy. It maintains **Umbriel, Sway, and Hyprland** with Quickshell and has no project-preferred compositor.

Awtarchy is intended for users comfortable with TTY login, shell commands, and Arch Linux maintenance. It uses the base system's repositories and tools, without a separate ISO or custom repositories.

> **Development note:** Awtarchy is a personal passion project maintained in spare time. Large language models have been used as development tools to assist with writing, reviewing, refactoring, documentation, and troubleshooting parts of the project. I use that assistance to spend more of my limited project time testing changes on real systems, diagnosing failures, and validating releases. LLM-assisted changes are not assumed correct simply because they were generated; they are reviewed and tested as part of the normal development process.

**Click the image to see more previews.**

[![overview](previews/overview.png)](previews.md)

## System overview

| Component | Details |
| --- | --- |
| Base | [Arch Linux](https://archlinux.org/) (recommended) or [CachyOS](https://cachyos.org/) |
| Installation | [archinstall](https://github.com/archlinux/archinstall) (Minimal), manual Arch installation, or CachyOS installation |
| Filesystems | [ext4](https://man.archlinux.org/man/ext4.5.en), [Btrfs](https://wiki.archlinux.org/title/Btrfs) |
| Repositories | core, extra, multilib, [AUR](https://aur.archlinux.org/), [Flathub](https://flathub.org/) |
| Compositors | [Umbriel](https://github.com/noctalia-dev/umbriel), [Sway](https://github.com/swaywm/sway), [Hyprland](https://github.com/hyprwm/Hyprland) |
| Shell / terminal | [Quickshell](https://github.com/quickshell-mirror/quickshell) ([config](config/quickshell/awtarchy)), [Foot](https://codeberg.org/dnkl/foot) |
| Bootloader | [systemd-boot](https://man.archlinux.org/man/systemd-boot.7), [Limine](https://github.com/limine-bootloader/limine) |
| Kernel | [Linux](https://archlinux.org/packages/core/x86_64/linux/), [Linux LTS](https://archlinux.org/packages/core/x86_64/linux-lts/), [CachyOS kernel](https://github.com/CachyOS/linux-cachyos) |

## Documentation

- [INSTALL.md](INSTALL.md) — fresh installation and supported bases.
- [UPDATING.md](UPDATING.md) — stable updates, review/reset, Git-testing and optional private update sources.
- [YAZI_CUSTOMIZATION.md](YAZI_CUSTOMIZATION.md) — personal Yazi configuration.
- [AI_MANAGEMENT.md](docs/AI_MANAGEMENT.md) — optional local inference, coding clients and scoped MCP.
- [AI_AGENT_ASSISTANCE.md](docs/AI_AGENT_ASSISTANCE.md) — safely customize, troubleshoot and maintain your desktop with local AI assistance (any model or tool).
- [cachyos-compatibility.md](docs/cachyos-compatibility.md) — compatibility and limitations.
- [optional_packages.md](extra_notes/optional_packages.md) — optional applications and packages.
- [Steam_Launch_Options_Wayland_Hyprland.md](extra_notes/Steam_Launch_Options_Wayland_Hyprland.md) — Steam, Heroic and other Proton launcher options for native libinput mouse curves, plus Hyprland gaming examples.

Run `awtarchy` with no arguments for the maintenance menu.

## AUR packages

Use upstream [aur-scanner](https://github.com/KiefStudioMA/ks-aur-scanner) for AUR installation:

```bash
aur-scan install package
```

Run `aur-scan -h` for command help. `yay` remains available for read-only queries and searches (`yay -Ss package`, `yay -Si package`, `yay -Qm`); the interactive shell blocks package-changing `yay` and `paru` transactions.

## Optional private update source

GitHub is the default. A trusted private Forgejo repository is optional. See [UPDATING.md](UPDATING.md) for configuration, read-only tokens, provider selection, compatibility and recovery. Private-source failures never fall back to GitHub; stable updates require published releases.

## Wallpapers and browser notes

- [Wallhaven](https://wallhaven.cc/) · [Awtarchy Geology](awtarchy_geology.png) · [Awtarchy Space](awtarchy_space.png)
- [firefox.md](browser_notes/firefox.md) — Firefox + Betterfox
- [brave.md](browser_notes/brave.md) — Brave
- [mullvad.md](browser_notes/mullvad.md) — Mullvad

## License and privacy

Awtarchy-authored code and configuration is [MIT licensed](LICENSE) unless otherwise noted. Third-party material retains its original licensing; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Awtarchy is a general-purpose open-source utility that runs locally. See [PRIVACY.md](PRIVACY.md) for local diagnostics and network access. Users are responsible for complying with applicable laws.

## Donate

Built and maintained out of passion. Always FOSS. Donations appreciated.
[Donate via PayPal](https://www.paypal.com/donate/?business=XSNV4QP8JFY9Y&no_recurring=0&item_name=Built+and+maintained+out+of+passion.+Always+FOSS.+Donations+appreciated.+%28smtty%2C+MicLockTray%2C+awtarchy%29&currency_code=USD)
