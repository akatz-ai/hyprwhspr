import AppKit
import AVFoundation
import SwiftUI
import ServiceManagement

@main
enum Main {
    @MainActor static func main() {
        let args = CommandLine.arguments
        if args.count > 1 {
            do {
                switch args[1] {
                case "--test":
                    try Checks.offline(); return
                case "--speech-test" where args.count == 3:
                    Task {
                        do { try await Checks.live(args[2]); exit(0) }
                        catch { print(error.localizedDescription); exit(1) }
                    }
                    dispatchMain()
                default: break
                }
            } catch { print(error.localizedDescription); exit(1) }
        }
        _ = NSApplication.shared
        let delegate = Controller()
        NSApp.delegate = delegate
        withExtendedLifetime(delegate) { NSApp.run() }
    }
}

enum Phase { case idle, permission, recording, working }
final class Controller: NSObject, NSApplicationDelegate, ObservableObject {
    @Published var phase = Phase.idle { didSet { refreshStatus() } }
    @Published var message = "Ready"
    @Published var draft = ""
    @Published var elapsed = "0:00"
    @Published var level: Double = 0
    @Published var settings = Settings() { didSet { settings.save() } }
    @Published var records: [Entry] = []
    @Published var selected: UUID?
    @Published var tab = 0
    @Published var trusted = false
    @Published var mic = false
    @Published var key = false
    @Published var login = false
    @Published var calls = 0
    @Published var shortcutReady = false
    @Published var info = ""
    private let shortcut = Shortcut()
    private var micItem: NSStatusItem!
    private var historyItem: NSStatusItem!
    private var dashboard: NSWindow?
    private lazy var hud = FloatingPanel(self)
    private var hideWork: DispatchWorkItem?
    private var input: Microphone?
    private var timer: Timer?
    private var sound: NSSound?
    private var destination: Destination?
    private var active = Settings()
    private var record = Entry()
    private var previewTask: Task<Void,Never>?
    private var words: [Stamp] = []
    private var nextPreview = 0
    private var pause = ""
    private var startTime = Date()
    private var lastSound = Date()
    private var archiveError = false
    private var retrying = false

    func applicationShouldHandleReopen(_ sender:NSApplication,hasVisibleWindows flag:Bool) -> Bool {
        openTab(1)
        return true
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)
        let menu = NSMenu()
        let edit = NSMenu(title:"Edit")
        menu.addItem(withTitle:"Edit",action:nil,keyEquivalent:"").submenu = edit
        edit.addItem(withTitle:"Cut",action:#selector(NSText.cut(_:)),keyEquivalent:"x")
        edit.addItem(withTitle:"Copy",action:#selector(NSText.copy(_:)),keyEquivalent:"c")
        edit.addItem(withTitle:"Paste",action:#selector(NSText.paste(_:)),keyEquivalent:"v")
        edit.addItem(withTitle:"Select All",action:#selector(NSText.selectAll(_:)),keyEquivalent:"a")
        edit.addItem(withTitle:"Close",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        NSApp.mainMenu = menu
        settings = Settings.load()
        do { try Archive.prepare() } catch { info = "History directory unavailable." }
        records = Archive.read()
        selected = records.first?.id
        historyItem = NSStatusBar.system.statusItem(withLength:NSStatusItem.squareLength)
        historyItem.button?.image = NSImage(systemSymbolName:"list.bullet.rectangle",accessibilityDescription:"hyprwhspr history and settings")
        historyItem.button?.toolTip = "hyprwhspr · History and Settings"
        historyItem.button?.target = self; historyItem.button?.action = #selector(showHistory)
        micItem = NSStatusBar.system.statusItem(withLength:NSStatusItem.squareLength)
        micItem.button?.target = self; micItem.button?.action = #selector(click)
        micItem.button?.sendAction(on:[.leftMouseUp,.rightMouseUp])
        shortcut.action = { [weak self] in self?.toggle() }
        let status = shortcut.register()
        shortcutReady = status == noErr
        UserDefaults.standard.set(Int(status),forKey:"shortcutOSStatus")
        refreshStatus()
        if !UserDefaults.standard.bool(forKey:"didSetUpLogin") {
            setLogin(true)
            UserDefaults.standard.set(true,forKey:"didSetUpLogin")
        }
        permissions()
        Timer.scheduledTimer(withTimeInterval:2,repeats:true) { [weak self] _ in
            if self?.dashboard?.isVisible == true { self?.permissions() }
        }
        if !shortcutReady || !key || !mic || (settings.paste && !trusted) { openTab(1) }
    }
    func permissions() {
        trusted = AXIsProcessTrusted()
        mic = AVCaptureDevice.authorizationStatus(for:.audio) == .authorized
        key = Keychain.configured
        login = SMAppService.mainApp.status == .enabled
        calls = Usage().count
        UserDefaults.standard.set(["mic":mic,"paste":trusted,"key":key,"login":login,"menu":micItem.button?.window != nil],forKey:"lastChecks")
    }
    func setLogin(_ on: Bool) {
        do {
            if on { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() }
            if SMAppService.mainApp.status == .requiresApproval { SMAppService.openSystemSettingsLoginItems() }
        } catch { info = "Login item: " + error.localizedDescription }
        login = SMAppService.mainApp.status == .enabled
    }
    func askMic() {
        if AVCaptureDevice.authorizationStatus(for:.audio) == .notDetermined {
            AVCaptureDevice.requestAccess(for:.audio) { _ in DispatchQueue.main.async { self.permissions() } }
        } else { privacy("Microphone") }
    }
    func privacy(_ section: String) {
        NSWorkspace.shared.open(URL(string:"x-apple.systempreferences:com.apple.preference.security?Privacy_" + section)!)
    }
    func askPaste() {
        let prompt = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
        _ = AXIsProcessTrustedWithOptions([prompt:true] as CFDictionary)
        privacy("Accessibility")
    }
    @objc func showHistory() { openTab(0) }
    @objc func click() {
        if NSApp.currentEvent?.type == .rightMouseUp || NSApp.currentEvent?.modifierFlags.contains(.control) == true {
            openTab(1)
        } else { toggle() }
    }
    func openTab(_ page: Int) {
        permissions()
        tab = page
        if dashboard == nil {
            let window = NSWindow(contentRect:NSRect(x:0,y:0,width:790,height:565),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
            window.title = "hyprwhspr"
            window.contentView = NSHostingView(rootView:Dashboard(app:self))
            window.isReleasedWhenClosed = false
            window.center()
            dashboard = window
        }
        NSApp.activate(ignoringOtherApps:true)
        dashboard?.makeKeyAndOrderFront(nil)
    }
    func refreshStatus() {
        let icon = phase == .recording ? "stop.circle.fill" : phase == .working ? "waveform" : "mic.fill"
        micItem.button?.image = NSImage(systemSymbolName:icon,accessibilityDescription:"hyprwhspr microphone")
        micItem.button?.contentTintColor = phase == .recording ? .systemRed : nil
        micItem.button?.toolTip = "hyprwhspr · \(phase == .recording ? "Stop" : "Dictate") ⌘D\nRight-click for Settings"
    }
    func tell(_ text: String, error: Bool = false) {
        message = text; hideWork?.cancel()
        if error { play("error") }
        hud.present()
        let work = DispatchWorkItem { [weak self] in self?.hud.orderOut(nil) }
        hideWork = work
        DispatchQueue.main.asyncAfter(deadline:.now() + (error ? 5 : 2),execute:work)
    }
    func play(_ name: String) {
        if active.sounds,let url = Bundle.main.url(forResource:"ping-"+name,withExtension:"wav") {
            sound = NSSound(contentsOf:url,byReference:false)
            sound?.volume = Float(active.volume); sound?.play()
        }
    }
    func toggle() {
        switch phase {
        case .working,.permission: return
        case .recording: stop()
        case .idle:
            active = settings
            guard Keychain.configured else { openTab(1); info = "Connect Groq before recording."; return }
            destination = active.paste ? Destination() : nil
            switch AVCaptureDevice.authorizationStatus(for:.audio) {
            case .authorized: start()
            case .notDetermined:
                phase = .permission
                AVCaptureDevice.requestAccess(for:.audio) { allowed in
                    DispatchQueue.main.async {
                        self.phase = .idle; self.permissions()
                        if allowed { self.start() } else { self.openTab(1) }
                    }
                }
            default: openTab(1); info = "Allow microphone access in System Settings."
            }
        }
    }
    func start() {
        let device = Microphone()
        do { try device.begin() } catch { tell(error.localizedDescription,error:true); return }
        input = device; hideWork?.cancel()
        record = Entry(); words = []; draft = ""; pause = ""; level = 0; elapsed = "0:00"
        retrying = false; archiveError = false
        nextPreview = active.seconds * PCM.bytes
        startTime = Date(); lastSound = startTime
        message = "Listening"; phase = .recording
        play("up")
        if active.overlay { hud.present() } else { hud.orderOut(nil) }
        timer = Timer.scheduledTimer(withTimeInterval:0.1,repeats:true) { [weak self] _ in self?.tick() }
    }
    func tick() {
        guard let input else { return }
        let (bytes,peak,fault) = input.meter()
        if fault || (bytes == 0 && Date().timeIntervalSince(startTime) > 4) {
            stop(interrupted:true); return
        }
        let sec = bytes / PCM.bytes
        elapsed = String(format:"%d:%02d",sec/60,sec%60)
        level = min(1,max(level*0.65,sqrt(peak)*2))
        if peak > 0.002 { lastSound = Date() }
        message = Date().timeIntervalSince(lastSound) > 4 ? "Check microphone" : (pause.isEmpty ? "Listening" : pause)
        if active.previews && pause.isEmpty && previewTask == nil && bytes >= nextPreview {
            nextPreview = bytes + active.seconds * PCM.bytes
            guard Usage().reserve(active.cap) else { pause = "Preview cap reached"; return }
            calls = Usage().count
            let (audio,start) = input.window(seconds:max(20,active.seconds+5))
            let config = active, id = record.id
            previewTask = Task { @MainActor in
                defer { if self.record.id == id { self.previewTask = nil } }
                do {
                    let reply = try await Groq(settings:config).request(audio,timed:true,model:config.model)
                    guard !Task.isCancelled, self.phase == .recording, self.record.id == id else { return }
                    self.words = merge(self.words,offset:start,duration:Double(audio.count)/Double(PCM.bytes),words:reply.words ?? [])
                    self.draft = self.words.map(\.word).joined(separator:" ")
                    if !self.draft.isEmpty {
                        self.record.text = self.draft; self.persist()
                    }
                } catch let e as HTTPError where e.code == 429 && !Task.isCancelled {
                    self.pause = "Previews rate limited"
                } catch { /* The next window retries. Preserve the draft. */ }
            }
        }
    }
    func persist() {
        guard active.history else { return }
        do { try record.save() } catch { archiveError = true; info = "Couldn’t save history." }
        records.removeAll { $0.id == record.id }
        records.insert(record,at:0); selected = record.id
    }
    func stop(interrupted: Bool = false) {
        timer?.invalidate(); timer = nil
        previewTask?.cancel(); previewTask = nil
        guard let audio = input?.end() else { return }
        input = nil; play("down")
        if active.history && active.audio && !audio.isEmpty {
            do { try PCM.wav(audio).write(to:record.audio,options:.atomic) }
            catch { archiveError = true; info = "Couldn’t save the recording." }
        }
        persist()
        if interrupted { fail("Microphone disconnected or unavailable."); return }
        if audio.allSatisfy({ $0 == 0 }) { fail("No audio received. Check the microphone."); return }
        finish(audio)
    }
    func retry(_ entry: Entry) {
        guard phase == .idle, let wav = try? Data(contentsOf:entry.audio),wav.count > 44 else { return }
        active = settings; active.history = true; retrying = true; archiveError = false
        destination = nil; record = entry
        finish(Data(wav.dropFirst(44)))
    }
    func finish(_ audio: Data) {
        phase = .working; message = "Transcribing…"
        if active.overlay { hud.present() }
        Task { @MainActor in
            do {
                let text = try await Groq(settings:active).final(audio)
                self.record.text = text; self.record.state = "Final"; self.record.detail = ""
                self.persist()
                let copied = copyText(text)
                let pasted = copied && self.active.paste && self.destination?.paste() == true
                self.phase = .idle
                if !copied { self.tell("Clipboard unavailable.",error:true) }
                else if self.archiveError { self.tell("Copied · History could not be saved",error:true) }
                else if !pasted { self.tell("Copied · Paste with ⌘V") }
                else { self.hud.orderOut(nil); self.message = "Ready" }
            } catch { self.fail(error.localizedDescription) }
        }
    }
    func fail(_ reason: String) {
        if !retrying || record.state != "Final" {
            record.state = "Failed"; record.detail = reason; persist()
        }
        phase = .idle
        if !active.history && !record.text.isEmpty { copyText(record.text); tell("Draft copied · " + reason,error:true) }
        else { tell(reason,error:true) }
    }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if phase != .idle {
            let alert = NSAlert()
            alert.messageText = "Dictation is still active"
            alert.informativeText = "Quitting now will discard unfinished audio."
            alert.addButton(withTitle:"Keep Running"); alert.addButton(withTitle:"Quit")
            if alert.runModal() != .alertSecondButtonReturn { return .terminateCancel }
        }
        return .terminateNow
    }
}
