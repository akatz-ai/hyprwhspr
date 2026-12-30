# Hyprwhspr for Wayland and macOS

Press a shortcut, speak, then press it again to paste your words without pressing Enter. This fork of [goodroot/hyprwhspr](https://github.com/goodroot/hyprwhspr) adds rolling Groq previews, recoverable drafts and searchable history on the Mac. Both versions send audio to Groq for transcription.

| Platform | Dictate | History and settings |
| --- | --- | --- |
| [macOS on Apple Silicon](#install-on-macos) | ⌘D | Menu bar list icon and microphone |
| [Fedora with Niri](#install-on-fedora) | Mod+D after setup | Mod+Shift+D or Waybar |

## Install on macOS

Use an Apple Silicon Mac running macOS 15 or later, Xcode 16 or newer or its Command Line Tools, and a [Groq API key](https://console.groq.com/keys). If you need the tools, run `xcode-select --install` and finish the installer first.

From the repository root, build the native menu bar app and open it.

```sh
cd macOS
./build.sh
open "$HOME/Applications/hyprwhspr.app"
```

The build looks for an Apple Development signing identity. If you don’t have one, use `SIGN_IDENTITY=- ./build.sh` in place of `./build.sh` for a local ad hoc build. macOS may ask you to grant permissions again after rebuilding.

1. In **Settings → Transcription**, enter your Groq key and click **Save to Keychain**.
2. Click **Allow Microphone** and approve the prompt. For automatic paste, click **Open Accessibility** and enable **hyprwhspr** in System Settings.
3. Click a blank text field, press **⌘D**, speak, then press **⌘D** again. If focus changes or automatic paste is unavailable, use **⌘V**.

Click the menu bar microphone to start or stop, right-click it for Settings, or click the list icon for History. The app opens at login and takes over ⌘D while running. Live previews run every 10 seconds by default and can increase Groq usage. Audio and transcripts are saved locally by default. See [macOS settings, storage and troubleshooting](macOS/README.md).

## Wayland on Linux

The following sections cover the Linux version. The supported setup targets Fedora with Niri, PipeWire, systemd user services and GTK 4. Hyprland bindings are included but untested, and Niri-specific focus restoration is unavailable there.

### How it works on Wayland

- By default, while you speak, the overlay revises the most recent 20 seconds roughly every 2 seconds. Slow requests skip stale windows. Groq bills overlapping audio, so previews can use substantially more audio time than the recording length.
- On stop, the app requests a final transcription using Whisper Large V3 Turbo. It can retry rate-limited final requests with Whisper Large V3.
- The history viewer shows final transcripts and the latest saved drafts after an interrupted recording. A draft can be missing the last few words.
- The app uses the default microphone and pastes without pressing Enter. It recognizes common terminals and the optional claude-waybar VTE dropdown. Neither Waybar nor Codex is required.

## Install on Fedora

Use a terminal in your graphical session. You need a [Groq API key](https://console.groq.com/keys). If you already have Hyprwhspr installed, back it up first. This installer refuses to overwrite another installation and shares upstream settings and history locations.

From the extracted folder or the root of a Git clone, run

```sh
sudo bash dictation-admin.sh
python3 install.py
~/.local/bin/hyprwhspr-groq-setup
systemctl --user enable --now hyprwhspr.service
```

The first command uses DNF and installs a udev rule granting the active local seat access to /dev/uinput. This allows programs under your account to simulate input. Review the script before running it. If your account cannot write to /dev/uinput after installation, log out and back in. All other commands run as your desktop user. The service starts its own ydotoold with a private socket. No local Whisper model, CUDA or dotfiles checkout is required.

Check that ~/.local/bin is on your compositor's PATH. After binding the shortcuts below, open a blank editor, press Mod+D, say a few words, then press Mod+D again. Wait for the transcript before changing windows.

## Bind the shortcuts

Add these lines inside the existing `binds { ... }` block of ~/.config/niri/config.kdl. Choose unused keys and replace any conflicting bindings.

```kdl
Mod+D repeat=false { spawn "hyprwhspr-toggle"; }
Mod+Shift+D repeat=false { spawn "hyprwhspr-history-menu"; }
```

For Hyprland, use

```ini
bind = SUPER, D, exec, hyprwhspr-toggle
bind = SUPER SHIFT, D, exec, hyprwhspr-history-menu
```

History is also available as **Hyprwhspr History** in your application launcher. Optional Waybar module for a bar that includes `custom/dictation` in its module list

```json
{
  "custom/dictation": {
    "exec": "hyprwhspr-history-menu status",
    "return-type": "json",
    "interval": 5,
    "on-click": "hyprwhspr-toggle",
    "on-click-right": "hyprwhspr-history-menu"
  }
}
```

## Control Groq preview usage

Open **Hyprwhspr History** even if the history is empty. Expand **Groq previews**, adjust the slider or disable **Live previews**, and press **Save**. Changes apply to the next recording without restarting the service.

| Interval | Approximate maximum preview calls per minute |
| --- | ---: |
| 2 seconds (default) | 30 |
| 10 seconds | 6 |
| 15 seconds | 4 |
| 30 seconds | 2 |
| 60 seconds | 1 |
| Off | 0 |

The first preview waits for a full interval. Longer intervals reduce requests. At intervals over 15 seconds, the default audio window grows to preserve five seconds of overlap. Turning previews off also turns off rolling draft recovery.

**Daily preview cap** limits attempts on this device across recordings and restarts. Zero means unlimited. For a small request allowance, try 30 seconds and a cap of 40, or disable previews entirely. The counter starts with this version, includes failed requests and resets at local midnight. It does not track Groq account usage, other apps, final requests, retries of final requests or audio duration limits. Leave room for final transcriptions. When the cap is reached, recording continues and stopping still requests the final transcript. A Groq HTTP 429 pauses previews for the rest of that recording.

The UI writes `groq-previews.json` in the Hyprwhspr config directory. This takes precedence over `live_preview_enabled` and `live_preview_refresh_seconds` in config.json for Groq. The local `preview-usage.sqlite` counter in the data directory stores only a date and count.

## Data and settings

Audio is sent to Groq during previews and on completion. Text passes through the clipboard. The API key is stored in a local file with mode 0600, without encryption. Keep the data directory, clipboard history and service logs private. Recordings and transcripts remain on disk until you remove them.

Edit `~/.config/hyprwhspr/config.json` between recordings and restart the service. See [the starter settings](packaging/groq.json). Set `history_save_audio` to false to skip retaining audio, or `history_enabled` to false to turn off new history. Existing files remain in `~/.local/share/hyprwhspr/`, which also holds the credentials. Standard XDG config and data locations take precedence.

## Troubleshooting and maintenance

- Check `systemctl --user status hyprwhspr.service hyprwhspr-input.service` and `journalctl --user -u hyprwhspr.service -n 40`. Check the source with `pactl get-default-source`.
- If the overlay is missing, verify gtk4-layer-shell and that the user service sees WAYLAND_DISPLAY. Run `systemctl --user import-environment WAYLAND_DISPLAY` from your Wayland session before restarting.
- To update, run `python3 install.py` from the new source and then `systemctl --user restart hyprwhspr.service` after recording ends.
- To uninstall, run `systemctl --user disable --now hyprwhspr.service`, then `python3 install.py --uninstall` from the source. Remove the bindings you added. This preserves your data, system packages and input rule. If no longer needed, remove /etc/udev/rules.d/70-hyprwhspr-uinput.rules and reboot.
- Run `tests/run.sh` for offline checks. The legacy [upstream guide](UPSTREAM.md) and requirements.txt describe optional backends and the original Arch installation. Use the Fedora steps above for this fork.

## License

[MIT](LICENSE), originally by goodroot. This repository contains a standalone snapshot of the modified app and its desktop helpers.
