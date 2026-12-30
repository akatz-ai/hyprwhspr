import Foundation

struct Settings: Codable {
    var model = "whisper-large-v3-turbo"
    var language = ""
    var prompt = "Transcribe with proper capitalization, including sentence beginnings, proper nouns, titles, and standard English capitalization rules."
    var previews = true
    var seconds = 10
    var cap = 0
    var sounds = true
    var volume = 0.5
    var history = true
    var audio = true
    var overlay = true
    var paste = true
    static let defaultsKey = "settings.v1"
    static func load() -> Self {
        guard let data = UserDefaults.standard.data(forKey: defaultsKey),
              let value = try? JSONDecoder().decode(Self.self, from: data) else { return Self() }
        return value
    }
    func save() {
        UserDefaults.standard.set(try? JSONEncoder().encode(self), forKey: Self.defaultsKey)
    }
}

struct Entry: Codable, Identifiable {
    var id = UUID()
    var date = Date()
    var text = ""
    var state = "Draft"
    var detail = ""
    var file: URL { Archive.root.appendingPathComponent(id.uuidString + ".json") }
    var audio: URL { Archive.root.appendingPathComponent(id.uuidString + ".wav") }
    func save() throws { try JSONEncoder().encode(self).write(to: file, options: .atomic) }
}
enum Archive {
    static let root = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("hyprwhspr/History", isDirectory: true)
    static func prepare() throws {
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
    }
    static func read() -> [Entry] {
        let list = (try? FileManager.default.contentsOfDirectory(at: root, includingPropertiesForKeys: nil)) ?? []
        return list.filter { $0.pathExtension == "json" }.compactMap { url -> Entry? in
            try? JSONDecoder().decode(Entry.self, from: Data(contentsOf: url))
        }.sorted { $0.date > $1.date }
    }
}

struct Problem: LocalizedError {
    let message: String
    var errorDescription: String? { message }
    init(_ message: String) { self.message = message }
}
struct Word: Decodable { let word: String; let start: Double; let end: Double }
struct Stamp: Equatable { let time: Double; let word: String }

// Port of lib/src/rolling_preview.py. Keep revised punctuation at the shared anchor.
func merge(_ old: [Stamp], offset: Double, duration: Double, words: [Word]) -> [Stamp] {
    var fresh: [Stamp] = []
    for item in words {
        let text = item.word.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, item.start >= 0, item.end >= item.start, item.end <= duration + 1 else { return old }
        fresh.append(Stamp(time: offset + (item.start + item.end)/2, word: text))
    }
    guard let last = fresh.last else { return old }
    guard let prev = old.last else { return fresh }
    if last.time < prev.time - 1 { return old }
    let cut = old.lastIndex(where: { $0.time < offset }).map { $0 + 1 } ?? 0
    if old.count - cut >= 8 && fresh.count * 2 < old.count - cut { return old }
    if offset == 0 { return fresh }
    if cut == old.count { return old + fresh }
    func key(_ s: String) -> String { s.lowercased().filter { $0.isLetter || $0.isNumber || $0 == "_" } }
    for (j, new) in fresh.prefix(10).enumerated() {
        let k = key(new.word)
        if k.isEmpty { continue }
        var best = 0.65, index: Int?
        for i in max(0, cut - 5)..<old.count {
            let delta = abs(old[i].time - new.time)
            if delta < best && key(old[i].word) == k { best = delta; index = i }
        }
        if let i = index { return Array(old.prefix(i)) + fresh[j...] }
    }
    return Array(old.prefix(cut)) + fresh
}

enum PCM {
    static let bytes = 32_000  // 16 kHz mono signed 16-bit LE
    static func wav(_ audio: Data) -> Data {
        var data = Data()
        func tag(_ s: String) { data.append(contentsOf: s.utf8) }
        func number(_ n: Int, _ count: Int = 4) {
            withUnsafeBytes(of: UInt32(n).littleEndian) { data.append(contentsOf: $0.prefix(count)) }
        }
        tag("RIFF"); number(audio.count + 36); tag("WAVEfmt "); number(16)
        number(1,2); number(1,2); number(16000); number(bytes); number(2,2); number(16,2)
        tag("data"); number(audio.count); data.append(audio)
        return data
    }
    // Split near a quiet boundary within the last five seconds of a long request.
    static func chunks(_ pcm: Data, maxSeconds: Int = 480) -> [Range<Int>] {
        var ranges: [Range<Int>] = [], start = 0
        while start < pcm.count {
            var end = min(start + maxSeconds * bytes, pcm.count)
            if end < pcm.count {
                var minimum = Double.infinity
                pcm.withUnsafeBytes { buffer in
                    let samples = buffer.bindMemory(to: Int16.self)
                    for i in stride(from: end/2, through: max((start+bytes)/2, (end-5*bytes)/2), by: -320) {
                        var sum = 0.0
                        for j in i-320..<i { let v = Double(samples[j]); sum += v * v }
                        if sum < minimum { minimum = sum; end = i * 2 }
                    }
                }
            }
            ranges.append(start..<end); start = end
        }
        return ranges
    }
}

struct Usage {
    var defaults = UserDefaults.standard
    var key: String {
        let c = Calendar.current.dateComponents([.year, .month, .day], from: Date())
        return "preview.\(c.year!).\(c.month!).\(c.day!)"
    }
    var count: Int { defaults.integer(forKey: key) }
    func reserve(_ cap: Int) -> Bool {
        let day = key, used = defaults.integer(forKey: day)
        guard cap == 0 || used < cap else { return false }
        defaults.set(used + 1, forKey: day)
        return true
    }
}
