import Foundation

enum Checks {
    static func offline() throws {
        let old = [Stamp(time:0.3,word:"Can"),Stamp(time:1.9,word:"we"),Stamp(time:2.6,word:"go.")]
        let fresh = [Word(word:"e",start:0,end:0.1),Word(word:"go",start:0.4,end:0.8),Word(word:"now?",start:1,end:1.4)]
        let draft = merge(old,offset:2,duration:20,words:fresh)
        precondition(draft.map(\.word) == ["Can","we","go","now?"])
        precondition(merge(draft,offset:2,duration:20,words:[fresh[0]]) == draft)
        precondition(merge(draft,offset:2,duration:20,words:[]) == draft)
        let pcm = Data(repeating:0,count:PCM.bytes*481)
        precondition(PCM.chunks(pcm) == [0..<(480*PCM.bytes),(480*PCM.bytes)..<pcm.count])
        precondition(PCM.wav(pcm).count == pcm.count + 44)
        let suite = "test.hyprwhspr." + UUID().uuidString
        let d = UserDefaults(suiteName:suite)!
        defer { d.removePersistentDomain(forName:suite) }
        let u = Usage(defaults:d)
        precondition(u.reserve(1) && !u.reserve(1) && u.reserve(0) && u.count == 2)
        let entry = Entry(text:"First draft")
        let decoded = try JSONDecoder().decode(Entry.self,from:JSONEncoder().encode(entry))
        precondition(entry.text == decoded.text)
        print("PASS overlap, truncation, long audio, WAV, preview limits, history")
    }
    static func live(_ path: String) async throws {
        let pcm = try Data(contentsOf:URL(fileURLWithPath:path))
        let client = Groq(settings:Settings())
        let preview = try await client.request(pcm,timed:true,model:Settings().model)
        let final = try await client.final(pcm)
        guard let words = preview.words, !words.isEmpty, final.lowercased().contains("bicycle") else {
            throw Problem("Unexpected speech test result.")
        }
        print("PASS Groq timed preview (\(words.count) words) and final transcription of synthetic speech")
    }
}
