# Hyprwhspr for macOS

The native Swift menu bar app captures audio from the default input and sends it directly to Groq. It runs independently of the Wayland app. The two versions have separate settings, history and preview counters.

## Install from source

Use an Apple Silicon Mac running macOS 15 or later. Install Xcode 16 or later or the corresponding Command Line Tools. If needed, run `xcode-select --install` and finish the installer before continuing.

```sh
git clone https://github.com/akatz-ai/hyprwhspr.git
cd hyprwhspr/macOS
./build.sh
open "$HOME/Applications/hyprwhspr.app"
```

The script builds an arm64 app, generates the icon, signs the bundle and runs offline tests. It uses the first available Apple Development identity. Set `SIGN_IDENTITY` to choose a different code signing identity. To build locally without a developer certificate, use the two commands below from the `macOS` directory.

```sh
SIGN_IDENTITY=- ./build.sh
open "$HOME/Applications/hyprwhspr.app"
```

Quit the app before updating. Rebuild from the updated source with the same signing identity. If you change identities or rebuild with ad hoc signing, check macOS permissions and Keychain access again.

## First dictation

1. Right-click the microphone for **Settings**. Under **Transcription**, enter your [Groq API key](https://console.groq.com/keys) and click **Save to Keychain**. You can reuse your Linux key. The app stores it in your login Keychain as **hyprwhspr · Groq**.
2. Under **Mac access**, allow the microphone. For automatic paste, click **Open Accessibility** and turn on **hyprwhspr** in **System Settings → Privacy & Security → Accessibility**.
3. Click in a text field, press **⌘D** once, speak and press **⌘D** again. The microphone icon also toggles recording. The app copies the final text and tries to paste into the original field without sending Return.

Use the list icon to browse, search and copy transcripts. To release ⌘D for other apps, quit hyprwhspr from the bottom of its window. **Open at login** is enabled by default and can be switched off in Settings.

## Privacy, costs and recovery

- Whisper Large V3 Turbo and automatic language detection are the defaults. A rate-limited Turbo final gets one attempt with Large V3.
- Live previews send overlapping audio to Groq, which can increase charges. The first preview follows 10 seconds of audio by default. The rolling window covers 20 seconds or the interval plus five seconds, whichever is longer.
- Set a daily preview limit or disable previews in Settings. Zero means unlimited. The count resets at local midnight and excludes final requests. A rate-limited preview pauses previews for that recording.
- History saves transcripts, drafts and WAV recordings under `~/Library/Application Support/hyprwhspr/History/`. Disable history or audio retention to limit future saves. Use the trash button in History to delete an entry and its audio. Text also stays on the clipboard.
- The app keeps audio in memory until you stop. An interrupted recording may leave a partial draft. If a final transcription fails and the audio was saved, select **Retry** in History. Retry copies the result to the clipboard.

## Troubleshooting

- **No icons** — Reopen `~/Applications/hyprwhspr.app` in Finder to show Settings. Check **Open at login** if the app was missing after signing in.
- **No recording** — Check the default input under **System Settings → Sound → Input** and verify microphone access under **Privacy & Security**. If another app has reserved ⌘D, click the microphone to record.
- **No automatic paste** — Press **⌘V**. Verify Accessibility access and keep the same field focused until the final result arrives.
- **Groq rejects the key** — Use **Settings → Transcription → Replace** to save a valid key.

## Tests

The build runs offline checks for draft merging, truncation, chunking, WAV output, usage limits and history. To test the audio callback with synthetic samples without using the microphone or network, run these commands from `macOS/`.

```sh
swiftc Sources/Core.swift Sources/Microphone.swift Tests/AudioCheck.swift -o "$TMPDIR/hyprwhspr-audio-test"
"$TMPDIR/hyprwhspr-audio-test"
```

The optional `--speech-test FILE` argument on the installed executable sends a raw 16 kHz signed 16-bit little-endian mono PCM fixture containing the word “bicycle” to Groq twice, for preview and final verification. It uses the saved key and does not log the transcript.

The rolling draft algorithm and notification sounds are adapted from the [Wayland version](../README.md). See [LICENSE](LICENSE).
