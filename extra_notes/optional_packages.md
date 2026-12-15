## 🌐 Optional Browser recommendations
You will need Firefox to use some websites and/or self-hosted web services.
```bash
sudo pacman -S firefox
```

Or install Brave via Flatpak:
```bash
flatpak install com.brave.Browser
```

## 🧰 Optional Utilities Collection

### Mouse Acceleration (raw accel alternative)
https://www.maccel.org/

Awtarchy's reference Maccel setup uses 1600 input DPI, Y/X 1.18125 (1890 / 1600), and -1° rotation. For native libinput, use independent X 1600 / Y 1890 DPI and -1° rotation in compatible mouse hardware. See [Libinput / Maccel Manager](../UPDATING.md#libinput--maccel-manager) for conversion, hardware limitations, and Proton launch options.

---

## 📁 File Management

### Yazi file manager

Awtarchy installs **yazi** from the official Arch repository by default and maintains its Yazi configuration and vendored plugins. You do not need to install Yazi separately.

Awtarchy's default **Foot** terminal supports native Sixel image previews in Yazi. This works without `ueberzugpp` or `chafa`, so neither is made a required package. These renderers remain optional for other terminal setups.

```bash
sudo pacman -S --needed foot yazi
```

### YouTube Music Desktop Client
```bash
aur-scan install pear-desktop-bin
```

Unofficial YouTube Music client.

---

## 🔊 Focus Background Noise?

### Blanket Client
```bash
flatpak install com.rafaelmardojai.Blanket
```

---

## 🎥 Recording & Streaming

### OBS Studio
```bash
sudo pacman -S obs-studio
```

### GPU Screen Recorder
```bash
aur-scan install gpu-screen-recorder
```

### Optional AUR Recording Tools
Choose one:

**Option A** – DroidCam (Android phone as webcam):
```bash
aur-scan install droidcam v4l2loopback-dc-dkms obs-vkcapture
```

**Option B** – DistroAV (alternative virtual capture):
```bash
aur-scan install distroav obs-vkcapture
```

Usage example:
```bash
OBS_VKCAPTURE=1 gamemoderun %command%
```

---

## 🎮 Game Streaming

### Sunshine (server)

Use LizardByte's official Arch repository rather than the unsupported AUR package:

```conf
[lizardbyte]
SigLevel = Optional
Server = https://github.com/LizardByte/pacman-repo/releases/latest/download
```

Then install Sunshine:

```bash
sudo pacman -Syu
sudo pacman -S lizardbyte/sunshine
```

When Sunshine is installed, Awtarchy automatically adds its Moonlight/Steam connect helper to Sunshine's global preparation commands during Awtarchy install/update. Awtarchy does not enable or start Sunshine automatically.

### Moonlight (client)
```bash
sudo pacman -S moonlight-qt
```

---

## 🔐 Authentication & VPN

### OTP client
```bash
aur-scan install otpclient
```

### Tailscale
```bash
sudo pacman -S tailscale
```

---

## 🎮 Gaming

### Steam
```bash
sudo pacman -S steam
```

### Flatpak gaming utilities
```bash
flatpak install flathub com.heroicgameslauncher.hgl
```

- **Heroic Games Launcher** – Epic, GOG, Amazon

### Custom Proton Installer (easy Proton-GE install)
```bash
sudo pacman -S protonup-qt
```

---

## 🗨️ VoIP & Messaging

### Discord (Vencord)
```bash
aur-scan install vesktop-bin
```

---

## 📦 Torrenting

### qBittorrent
```bash
sudo pacman -S qbittorrent
```

---

## 💾 System Backup

### Timeshift
```bash
sudo pacman -S timeshift
```

---

## 🖼️ GIF / Screen Capture

### Kooha
```bash
sudo pacman -S kooha
```

---

## 🧩 Remote & Local Tools
```bash
flatpak install flathub com.rustdesk.RustDesk
flatpak install flathub org.localsend.localsend_app
```

- **RustDesk** – remote desktop
- **LocalSend** – local file sharing

---

## 🎨 Multimedia Tools (Optional Bundle)
```bash
sudo pacman -S qpwgraph krita shotcut filezilla gthumb handbrake audacity
```

- **qpwgraph** – PipeWire patchbay
- **krita** – digital painting
- **shotcut** – video editor
- **filezilla** – FTP client
- **gthumb** – image viewer/manager
- **handbrake** – video transcoder
- **audacity** – audio editor
