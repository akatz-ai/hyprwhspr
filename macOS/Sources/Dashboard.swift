import SwiftUI
import AVFoundation

struct Dashboard: View {
    @ObservedObject var app: Controller
    @State var filter = ""
    @State var token = ""
    @State var updating = false
    @State var copied: UUID?
    @State var deleting: Entry?
    var body: some View {
        VStack(spacing:0) {
            HStack {
                Label(app.phase == .recording ? app.elapsed : (app.phase == .working ? "Transcribing…" : "Dictation"),
                      systemImage:app.phase == .recording ? "record.circle.fill" : "waveform")
                    .foregroundStyle(app.phase == .recording ? Color.red : Color.primary).font(.headline)
                Spacer()
                Picker("Page",selection:$app.tab) {
                    Text("History").tag(0); Text("Settings").tag(1)
                }.labelsHidden().pickerStyle(.segmented).frame(width:230)
                Spacer()
                Text(app.shortcutReady ? "⌘D  Start / stop" : "⌘D  Unavailable")
                    .foregroundStyle(app.shortcutReady ? Color.secondary : Color.orange)
            }.padding(.horizontal,20).padding(.vertical,13)
            Divider()
            if app.tab == 0 { history } else { preferences }
            Divider()
            HStack {
                if !app.info.isEmpty {
                    Text(app.info).lineLimit(2)
                    Button("Dismiss") { app.info = "" }
                } else {
                    Label(app.key ? "Groq · Keychain" : "Groq key required",systemImage:app.key ? "lock.fill" : "exclamationmark.triangle")
                    Text("·   \(app.calls) previews today")
                }
                Spacer()
                Button("Quit hyprwhspr") { NSApp.terminate(nil) }.keyboardShortcut("q")
            }.font(.callout).foregroundStyle(.secondary).padding(.horizontal,18).frame(height:46)
        }.frame(minWidth:710,minHeight:490)
            .onChange(of:app.tab) { _,_ in token = ""; updating = false }
            .onDisappear { token = ""; updating = false }
    }
    var filtered: [Entry] {
        filter.isEmpty ? app.records : app.records.filter { $0.text.localizedCaseInsensitiveContains(filter) }
    }
    var history: some View {
        HSplitView {
            VStack(spacing:0) {
                TextField("Search transcripts",text:$filter).textFieldStyle(.roundedBorder).padding(10)
                List(filtered,selection:$app.selected) { item in
                    VStack(alignment:.leading,spacing:4) {
                        HStack {
                            Text(item.date.formatted(date:.abbreviated,time:.shortened)).font(.caption)
                            Spacer()
                            Text(item.state).font(.caption.bold()).foregroundStyle(item.state == "Failed" ? Color.orange : Color.secondary)
                        }
                        Text(item.text.isEmpty ? "No transcript" : item.text).lineLimit(2).truncationMode(.tail)
                    }.padding(.vertical,5).tag(item.id)
                    .contextMenu { Button("Copy") { copyText(item.text) }.disabled(item.text.isEmpty) }
                }.listStyle(.sidebar)
            }.frame(minWidth:235,idealWidth:280,maxWidth:370)
            if let item = filtered.first(where:{ $0.id == app.selected }) {
                VStack(alignment:.leading,spacing:14) {
                    Text(item.date.formatted(date:.complete,time:.shortened)).font(.headline)
                    if !item.detail.isEmpty { Text(item.detail).foregroundStyle(.orange) }
                    ScrollView {
                        Text(item.text.isEmpty ? "No speech saved." : item.text)
                            .textSelection(.enabled).font(.body).lineSpacing(4)
                            .frame(maxWidth:.infinity,alignment:.leading)
                    }
                    Divider()
                    HStack {
                        Button(copied == item.id ? "Copied" : "Copy") {
                            copyText(item.text); copied = item.id
                            DispatchQueue.main.asyncAfter(deadline:.now()+1.5) { copied = nil }
                        }.disabled(item.text.isEmpty).buttonStyle(.borderedProminent)
                        if FileManager.default.fileExists(atPath:item.audio.path) {
                            Button("Show Audio") { NSWorkspace.shared.activateFileViewerSelecting([item.audio]) }
                            if item.state != "Final" {
                                Button("Retry") { app.retry(item) }.disabled(app.phase != .idle)
                            }
                        }
                        Spacer()
                        Button(role:.destructive) { deleting = item } label: { Image(systemName:"trash") }
                            .disabled(app.phase != .idle).help("Delete transcript and audio")
                    }
                }.padding(20).frame(minWidth:375,maxWidth:.infinity,maxHeight:.infinity)
            } else {
                ContentUnavailableView(app.records.isEmpty ? "Ready to dictate" : "Select a transcript",systemImage:"waveform",
                    description:Text("Click in a text field and press ⌘D. Speak, then press ⌘D again."))
                    .frame(minWidth:375,maxWidth:.infinity,maxHeight:.infinity)
            }
        }
        .alert("Delete this transcript and its audio?",isPresented:Binding(get:{deleting != nil},set:{ if !$0 { deleting = nil } }),presenting:deleting) { item in
            Button("Cancel",role:.cancel) {}
            Button("Delete",role:.destructive) {
                do {
                    for url in [item.audio,item.file] where FileManager.default.fileExists(atPath:url.path) {
                        try FileManager.default.removeItem(at:url)
                    }
                    app.records.removeAll { $0.id == item.id }; app.selected = app.records.first?.id
                } catch { app.info = error.localizedDescription }
            }
        }
    }
    var preferences: some View {
        Form {
            Section("Mac access") {
                HStack {
                    Label("Microphone",systemImage:"mic")
                    Spacer()
                    if app.mic { Label("Allowed",systemImage:"checkmark.circle.fill").foregroundStyle(.green) }
                    else { Button("Allow Microphone…") { app.askMic() }.buttonStyle(.borderedProminent) }
                }
                HStack {
                    Label("Accessibility for automatic paste",systemImage:"keyboard")
                    Spacer()
                    if app.trusted { Label("Allowed",systemImage:"checkmark.circle.fill").foregroundStyle(.green) }
                    else { Button("Open Accessibility…") { app.askPaste() } }
                }
                Toggle("Open at login",isOn:Binding(get:{app.login},set:app.setLogin))
            }
            Section {
                Toggle("Paste into the original field",isOn:$app.settings.paste)
                Toggle("Show the recording overlay",isOn:$app.settings.overlay)
                Toggle("Play start and stop sounds",isOn:$app.settings.sounds)
                if app.settings.sounds {
                    Slider(value:$app.settings.volume,in:0...1) { Text("Volume") }
                }
            } header: { Text("Dictation") } footer: {
                Text("Press ⌘D or click the menu bar microphone to start and stop. Text stays on the clipboard. If focus changes, use ⌘V.")
            }
            Section {
                Toggle("Live previews",isOn:$app.settings.previews)
                if app.settings.previews {
                    HStack {
                        Text("Every \(app.settings.seconds) seconds").frame(width:128,alignment:.leading)
                        Slider(value:Binding(get:{Double(app.settings.seconds)},set:{app.settings.seconds=Int($0)}),in:2...60,step:1)
                    }
                    HStack {
                        Text("Daily preview limit")
                        Spacer()
                        TextField("Unlimited",value:$app.settings.cap,format:.number.grouping(.never))
                            .multilineTextAlignment(.trailing).frame(width:80)
                            .onChange(of:app.settings.cap) { _,n in app.settings.cap = min(100000,max(0,n)) }
                        Stepper("Requests",value:$app.settings.cap,in:0...100000,step:1).labelsHidden()
                    }
                }
            } header: { Text("Groq previews") } footer: {
                Text("Overlapping previews send extra audio to Groq and can increase cost. Zero means unlimited. The cap resets at local midnight and excludes final requests.")
            }
            Section("Transcription") {
                Picker("Whisper model",selection:$app.settings.model) {
                    Text("Large V3 Turbo").tag("whisper-large-v3-turbo")
                    Text("Large V3").tag("whisper-large-v3")
                }
                TextField("Language",text:$app.settings.language,prompt:Text("Auto · or a code like en or ja"))
                TextField("Prompt",text:$app.settings.prompt,axis:.vertical).lineLimit(1...5)
                if !app.key || updating {
                    HStack {
                        SecureField("Groq API key",text:$token)
                        if app.key { Button("Cancel") { token = ""; updating = false } }
                        Button("Save to Keychain") {
                            do {
                                try Keychain.save(Data(token.trimmingCharacters(in:.whitespacesAndNewlines).utf8))
                                app.permissions(); updating = false; app.info = ""
                            } catch { app.info = error.localizedDescription }
                            token = ""
                        }.disabled(token.isEmpty)
                    }
                } else {
                    HStack { Text("Groq key saved in Keychain"); Spacer(); Button("Replace…") { updating = true } }
                }
            }
            Section {
                Toggle("Save transcripts and recovery drafts",isOn:$app.settings.history)
                Toggle("Keep audio for playback and retries",isOn:$app.settings.audio).disabled(!app.settings.history)
                Button("Show History Folder") { NSWorkspace.shared.open(Archive.root) }
            } header: { Text("History on this Mac") } footer: {
                Text("Changes apply to the next recording. Existing files stay on this Mac until deleted.")
            }
        }.formStyle(.grouped)
    }
}
