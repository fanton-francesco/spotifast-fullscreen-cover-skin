# Spotify Fullscreen Skin for Spotifast

A **cover-only fullscreen skin** (`.wmz`) for [Spotifast](https://github.com/crmne/spotifast) styled after Spotify Desktop's fullscreen mode — **no lyrics**, just your album artwork, track info, full playback controls, and a **built-in background color picker** to match any theme.

| Centered + Color Picker | Classic Spotify Desktop (Midnight Blue) | Auto Light Mode (Pastel Pink) |
| :---: | :---: | :---: |
| ![Centered Layout](docs/preview-centered.png) | ![Spotify Desktop Layout](docs/preview-desktop.png) | ![Light Pink Theme](docs/preview-light-pink.png) |

Click the two subtle icons in the **bottom-left corner** to switch layouts or pick any background color — your choices are saved automatically.

---

## Install in 3 Easy Steps (No Coding Required)

Works on **Windows, macOS, and Linux** (Spotifast `0.17.0` or newer).

1. **Download your resolution** from the **[Latest Release](../../releases/latest)**:
   | Your screen | Download this file |
   | --- | --- |
   | **1080p** (Full HD, `1920×1080`) — *or 4K at 200% scaling* | `Spotify-Fullscreen-1920x1080.wmz` |
   | **16:10 Laptop** (`1920×1200`) | `Spotify-Fullscreen-1920x1200.wmz` |
   | **1440p** (QHD, `2560×1440`) | `Spotify-Fullscreen-2560x1440.wmz` |
   | **Ultrawide** (21:9, `3440×1440`) | `Spotify-Fullscreen-3440x1440.wmz` |
   | **4K** (UHD, `3840×2160` at 100% scaling) | `Spotify-Fullscreen-3840x2160.wmz` |

   > **Tip for 4K / Retina / HiDPI screens:** If your OS uses 200% display scaling (common on macOS Retina and 4K displays), pick your **scaled** resolution — for example, `1920x1080` on a 4K monitor at 200% scaling.

2. **Install the skin:** Simply **drag and drop** the downloaded `.wmz` file onto the Spotifast window!  
   *(Alternatively: open **Settings → Mini player → Open folder**, copy the `.wmz` file there, and pick it under **Windows Media Player skins**.)*

3. **Use it:**
   * Press **`Ctrl+M`** (`Cmd+Shift+M` on macOS) to enter the cover-only fullscreen view.
   * Click the **palette icon** in the bottom-left corner to choose a background preset or type any hex color (like `#000000`, `#ff85b3`, `#1e1e2e`, `#ffffff`) or color name (`black`, `pink`, `blue`, `white`).
   * Press **`Esc`**, **`Ctrl+M`**, or click the **bottom-right exit icon** to return to the main Spotifast window.

---

## Features & Controls

* **Cover-only display** — No lyrics, no error messages when lyrics are missing.
* **Built-in background color picker (v1.1+):**
  * **10 one-click presets:** Charcoal (default), Pure Black (`#000000` OLED), Midnight Blue, Deep Purple, Forest, Nord, Crimson, Pastel Pink, Sky Blue, and Pure White (`#ffffff`).
  * **Any custom color:** Type any hex code (`#RRGGBB`, `#RGB`) or CSS color name (`pink`, `blue`, `lavender`, `navy`, `white`…) and press `Enter` (or click **Apply**).
  * **Gradient vs Flat toggle:** Switch between a soft ambient vignette and a pure flat solid color.
  * **Automatic Dark / Light contrast:** On light backgrounds (white, pastel pink, sky blue, etc.), text, sliders, and icons automatically switch to dark ink for crisp readability.
* **Two switchable layouts** — Centered large artwork or Classic Spotify Desktop (cover on the left, bold typography on the right).
* **Spotify-style bottom bar** — Full-width clickable/draggable seek bar (turns Spotify green `#1DB954` on hover), elapsed & total time, Shuffle, Previous, Play/Pause, Next, Repeat, Mute, and Volume slider.
* **Keyboard shortcuts** — `Esc` closes the color picker (or exits fullscreen), `Ctrl+M` exits fullscreen, `Space` plays/pauses, `Ctrl+←` / `Ctrl+→` skips tracks, `M` mutes, `S` toggles shuffle, `R` toggles repeat.
* **100% sandboxed** — Uses Spotifast's built-in Windows Media Player skin engine (no forks, no patches, no external apps).

---

## Notes & Limitations

* **Mini player slot:** Because this is a WMP skin, it opens via Spotifast's mini player (`Ctrl+M`) and replaces your active mini player skin while selected.
* **Window size & OS top bar:** Spotifast's skin engine creates a borderless window at the skin's declared resolution rather than a native OS fullscreen surface. On some Linux desktops (like GNOME/Wayland), the top panel may stay visible unless you toggle fullscreen with your window manager (on Ubuntu/GNOME you can bind `Alt+F11` with `gsettings set org.gnome.desktop.wm.keybindings toggle-fullscreen "['<Alt>F11']"`).
* **No live blurred album-art backdrop:** Spotifast's WMP skin engine does not expose a blur filter or extracted album-art palette colors to skins, which is why the skin provides a built-in color picker instead.

---

## Build a Custom Resolution (Optional)

If your monitor has a different resolution (e.g. `1366×768`, `1512×982`, `2560×1080`), you can generate a matching `.wmz` with Python 3 and Pillow:

```bash
pip install pillow
python3 build_skin.py --width 2560 --height 1080
```

You can also set a default startup color (`--bg "#000000" --flat`) or pass `--install` to copy directly into Spotifast's skins folder:

```bash
python3 build_skin.py --width 1920 --height 1080 --install
```

*(Spotifast supports WMP skin views up to `4096×4096`.)*

---

## License

[MIT](LICENSE)
