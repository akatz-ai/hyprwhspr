import AppKit
import Carbon
import SwiftUI
import ServiceManagement

final class Shortcut {
    var hotKey: EventHotKeyRef?
    var handler: EventHandlerRef?
    var pressed = false
    var action: () -> Void = {}
    func register() -> OSStatus {
        var specs = [EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
                     EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased))]
        let result = InstallEventHandler(GetApplicationEventTarget(), { _, event, context in
            guard let context, let event else { return OSStatus(eventNotHandledErr) }
            let object = Unmanaged<Shortcut>.fromOpaque(context).takeUnretainedValue()
            let down = GetEventKind(event) == kEventHotKeyPressed
            if down && !object.pressed { object.action() }
            object.pressed = down
            return noErr
        }, 2, &specs, Unmanaged.passUnretained(self).toOpaque(), &handler)
        if result != noErr { return result }
        return RegisterEventHotKey(UInt32(kVK_ANSI_D), UInt32(cmdKey), EventHotKeyID(signature:0x48575350,id:1),
                                   GetApplicationEventTarget(), 0, &hotKey)
    }
    deinit {
        if let hotKey { UnregisterEventHotKey(hotKey) }
        if let handler { RemoveEventHandler(handler) }
    }
}
func axValue(_ element: AXUIElement, _ attribute: String) -> CFTypeRef? {
    var result: CFTypeRef?
    guard AXUIElementCopyAttributeValue(element,attribute as CFString,&result) == .success else { return nil }
    return result
}
struct Destination {
    let pid: pid_t
    let window: CFTypeRef?
    let field: CFTypeRef?
    init?() {
        guard AXIsProcessTrusted(), let pid = NSWorkspace.shared.frontmostApplication?.processIdentifier,
              pid != ProcessInfo.processInfo.processIdentifier else { return nil }
        self.pid = pid
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app,0.25)
        window = axValue(app,kAXFocusedWindowAttribute)
        field = axValue(app,kAXFocusedUIElementAttribute)
        guard window != nil || field != nil else { return nil }
    }
    func paste() -> Bool {
        guard let now = Destination(), now.pid == pid else { return false }
        if let window, !window.isEqual(now.window) { return false }
        if let field {
            guard field.isEqual(now.field) else { return false }
            if CFGetTypeID(field) == AXUIElementGetTypeID(),
               axValue(field as! AXUIElement,kAXSubroleAttribute) as? String == kAXSecureTextFieldSubrole { return false }
        }
        guard let src = CGEventSource(stateID:.combinedSessionState),
              let down = CGEvent(keyboardEventSource:src,virtualKey:CGKeyCode(kVK_ANSI_V),keyDown:true),
              let up = CGEvent(keyboardEventSource:src,virtualKey:CGKeyCode(kVK_ANSI_V),keyDown:false) else { return false }
        down.flags = .maskCommand; up.flags = .maskCommand
        down.postToPid(pid); up.postToPid(pid)
        return true
    }
}
@discardableResult func copyText(_ s: String) -> Bool {
    NSPasteboard.general.clearContents()
    return NSPasteboard.general.setString(s,forType:.string)
}
final class FloatingPanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
    init(_ model: Controller) {
        super.init(contentRect:NSRect(x:0,y:0,width:450,height:128),styleMask:[.borderless,.nonactivatingPanel],backing:.buffered,defer:false)
        isOpaque = false; backgroundColor = .clear; hasShadow = false
        level = .statusBar; hidesOnDeactivate = false; ignoresMouseEvents = true
        collectionBehavior = [.canJoinAllSpaces,.fullScreenAuxiliary,.ignoresCycle,.transient]
        contentView = NSHostingView(rootView:Indicator(app:model))
    }
    func present() {
        let frame = (NSScreen.screens.first { $0.frame.contains(NSEvent.mouseLocation) } ?? NSScreen.main)?.visibleFrame ?? .zero
        setFrameOrigin(NSPoint(x:frame.midX-225,y:frame.minY+36))
        orderFrontRegardless()
    }
}

struct Indicator: View {
    @ObservedObject var app: Controller
    var body: some View {
        VStack(spacing:8) {
            HStack(spacing:10) {
                if app.phase == .recording {
                    Circle().fill(.red).frame(width:9,height:9)
                    Text(app.elapsed).monospacedDigit()
                    HStack(spacing:3) {
                        ForEach(0..<14,id:\.self) { i in
                            Capsule().fill(Double(i)<app.level*14 ? Color.mint : .white.opacity(0.22))
                                .frame(width:3,height:CGFloat([6,11,17,10,15,20,13][i%7]))
                        }
                    }
                } else if app.phase == .working {
                    ProgressView().controlSize(.small).colorScheme(.dark)
                }
                Text(app.message).lineLimit(2)
                if app.phase == .recording { Text("⌘D  Stop").foregroundStyle(.white.opacity(0.65)) }
            }.font(.system(size:13,weight:.medium))
            if !app.draft.isEmpty && app.phase == .recording {
                Text(String(app.draft.suffix(155))).font(.system(size:14)).lineLimit(3).truncationMode(.head)
            }
        }
        .padding(.vertical,12).padding(.horizontal,18)
        .foregroundStyle(.white)
        .background(.black.opacity(0.86),in:RoundedRectangle(cornerRadius:19))
        .frame(maxWidth:432).frame(width:450,height:128,alignment:.bottom)
    }
}
