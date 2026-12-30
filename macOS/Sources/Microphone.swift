import AVFoundation
import CoreMedia

// All sample delivery is serialized. No microphone session stays active between recordings.
final class Microphone: NSObject, AVCaptureAudioDataOutputSampleBufferDelegate {
    let session = AVCaptureSession()
    private let queue = DispatchQueue(label: "hyprwhspr.audio")
    private var audio = Data()
    private var peak: Double = 0
    private var fault = false
    private var observer: NSObjectProtocol?
    private let output = AVCaptureAudioDataOutput()
    func begin() throws {
        guard let device = AVCaptureDevice.default(for: .audio) else { throw Problem("No input device. Check Sound settings.") }
        let source = try AVCaptureDeviceInput(device: device)
        guard session.canAddInput(source) else { throw Problem("Microphone unavailable.") }
        session.addInput(source)
        output.audioSettings = [
            AVFormatIDKey: kAudioFormatLinearPCM, AVSampleRateKey: 16000.0,
            AVNumberOfChannelsKey: 1, AVLinearPCMBitDepthKey: 16,
            AVLinearPCMIsFloatKey: false, AVLinearPCMIsBigEndianKey: false,
            AVLinearPCMIsNonInterleaved: false
        ]
        output.setSampleBufferDelegate(self, queue: queue)
        guard session.canAddOutput(output) else { throw Problem("Cannot configure microphone audio.") }
        session.addOutput(output)
        observer = NotificationCenter.default.addObserver(forName: AVCaptureSession.runtimeErrorNotification, object: session, queue: nil) { [weak self] _ in
            self?.queue.async { [weak self] in self?.fault = true }
        }
        session.startRunning()
        guard session.isRunning else { throw Problem("Couldn’t start the microphone.") }
    }
    deinit { if let observer { NotificationCenter.default.removeObserver(observer) } }
    func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer, from connection: AVCaptureConnection) {
        guard let fmt = sample.formatDescription?.audioStreamBasicDescription,
              fmt.mSampleRate == 16000, fmt.mChannelsPerFrame == 1, fmt.mBytesPerFrame == 2,
              let buffer = sample.dataBuffer else { fault = true; return }
        let count = CMBlockBufferGetDataLength(buffer)
        guard count > 0 else { return }
        var part = Data(count: count)
        let result = part.withUnsafeMutableBytes { raw in
            CMBlockBufferCopyDataBytes(buffer, atOffset: 0, dataLength: count, destination: raw.baseAddress!)
        }
        guard result == noErr else { fault = true; return }
        part.withUnsafeBytes { ptr in
            for v in ptr.bindMemory(to: Int16.self) { peak = max(peak, abs(Double(v))/32768) }
        }
        audio.append(part)
    }
    func meter() -> (Int, Double, Bool) {
        queue.sync { defer { peak = 0 }; return (audio.count, peak, fault) }
    }
    func window(seconds: Int) -> (Data, Double) {
        queue.sync {
            let start = max(0, audio.count - seconds * PCM.bytes)
            return (audio.subdata(in: start..<audio.count), Double(start)/Double(PCM.bytes))
        }
    }
    func end() -> Data {
        session.stopRunning()
        output.setSampleBufferDelegate(nil, queue: nil)
        return queue.sync { audio }
    }
}
