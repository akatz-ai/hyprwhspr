# Hyprwhspr for Wayland

Press a shortcut, speak, and press again to paste. This fork of [goodroot/hyprwhspr](https://github.com/goodroot/hyprwhspr) adds rolling Groq previews, recoverable drafts and a history viewer. It runs on Linux with a Wayland desktop. The supported setup here targets Fedora with Niri, PipeWire, systemd user services and GTK 4. Hyprland bindings are included but untested, where the Niri-specific focus restoration is unavailable.

## How it works

- While you speak, the overlay revises the most recent 20 seconds roughly every 2 seconds. Slow requests skip stale windows. Groq bills overlapping audio, so previews can use substantially more audio time than the recording length.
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

## Data and settings

Audio is sent to Groq during previews and on completion. Text passes through the clipboard. The API key is stored in a local file with mode 0600, without encryption. Keep the data directory, clipboard history and service logs private. Recordings and transcripts remain on disk until you remove them.

Edit `~/.config/hyprwhspr/config.json` between recordings and restart the service. See [the starter settings](packaging/groq.json). Set `live_preview_enabled` to false for final-only requests, `history_save_audio` to false to skip retaining audio, or `history_enabled` to false to turn off new history. Existing files remain in `~/.local/share/hyprwhspr/`, which also holds the credentials. Standard XDG config and data locations take precedence.

## Troubleshooting and maintenance

- Check `systemctl --user status hyprwhspr.service hyprwhspr-input.service` and `journalctl --user -u hyprwhspr.service -n 40`. Check the source with `pactl get-default-source`.
- If the overlay is missing, verify gtk4-layer-shell and that the user service sees WAYLAND_DISPLAY. Run `systemctl --user import-environment WAYLAND_DISPLAY` from your Wayland session before restarting.
- To update, run `python3 install.py` from the new source and then `systemctl --user restart hyprwhspr.service` after recording ends.
- To uninstall, run `systemctl --user disable --now hyprwhspr.service`, then `python3 install.py --uninstall` from the source. Remove the bindings you added. This preserves your data, system packages and input rule. If no longer needed, remove /etc/udev/rules.d/70-hyprwhspr-uinput.rules and reboot.
- Run `tests/run.sh` for offline checks. The legacy [upstream guide](UPSTREAM.md) and requirements.txt describe optional backends and the original Arch installation. Use the Fedora steps above for this fork.

## License

[MIT](LICENSE), originally by goodroot. This repository contains a standalone snapshot of the modified app and its desktop helpers.
