import AVFoundation
@main
struct TestMic {
    static func main() throws {
        let data = Data(repeating: 12, count: PCM.bytes*5+320)
        let mic = Microphone()
        let output = AVCaptureAudioDataOutput()
        let connection = AVCaptureConnection(inputPorts:[],output:output)
        let fmt = AVAudioFormat(commonFormat:.pcmFormatInt16,sampleRate:16000,channels:1,interleaved:true)!
        for _ in 0..<5 {
            var block:CMBlockBuffer?
            precondition(CMBlockBufferCreateWithMemoryBlock(allocator:nil,memoryBlock:nil,blockLength:data.count,blockAllocator:nil,customBlockSource:nil,offsetToData:0,dataLength:data.count,flags:0,blockBufferOut:&block)==0)
            data.withUnsafeBytes { raw in
                precondition(CMBlockBufferReplaceDataBytes(with:raw.baseAddress!,blockBuffer:block!,offsetIntoDestination:0,dataLength:data.count)==0)
            }
            var sample:CMSampleBuffer?
            precondition(CMAudioSampleBufferCreateWithPacketDescriptions(allocator:nil,dataBuffer:block!,dataReady:true,makeDataReadyCallback:nil,refcon:nil,formatDescription:fmt.formatDescription,sampleCount:data.count/2,presentationTimeStamp:.zero,packetDescriptions:nil,sampleBufferOut:&sample)==0)
            mic.captureOutput(output,didOutput:sample!,from:connection)
        }
        let (count,peak,error) = mic.meter()
        precondition(count == data.count*5 && peak > 0 && !error)
        let (window,offset) = mic.window(seconds:20)
        precondition(window.count == 20*PCM.bytes && offset > 5 && window.suffix(data.count)==data)
        print("PASS AVCapture callback, 25s of synthetic PCM, input meter and 20s rolling audio window")
    }
}
