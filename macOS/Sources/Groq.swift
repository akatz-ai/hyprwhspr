import Foundation
import Security

enum Keychain {
    private static var item: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "local.hyprwhspr.mac.groq", kSecAttrAccount as String: "groq"]
    }
    static func save(_ data: Data) throws {
        guard data.starts(with: Data("gsk_".utf8)), data.count > 20, data.allSatisfy({ $0 > 32 && $0 < 127 }) else {
            throw Problem("Expected a Groq API key.")
        }
        var add = item
        add[kSecValueData as String] = data
        add[kSecAttrLabel as String] = "hyprwhspr · Groq"
        var status = SecItemAdd(add as CFDictionary, nil)
        if status == errSecDuplicateItem {
            status = SecItemUpdate(item as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        }
        guard status == errSecSuccess else { throw Problem("Keychain could not save the key (\(status)).") }
    }
    static var configured: Bool { SecItemCopyMatching(item as CFDictionary, nil) == errSecSuccess }
    static func authorize(_ request: inout URLRequest) throws {
        var query = item
        query[kSecReturnData as String] = true
        var result: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess, let data = result as? Data else {
            throw Problem("Unlock your login Keychain or add the Groq key in Settings.")
        }
        request.setValue("Bearer " + String(decoding: data, as: UTF8.self), forHTTPHeaderField: "Authorization")
    }
}
struct Response: Decodable {
    let text: String
    let words: [Word]?
}
struct HTTPError: LocalizedError {
    let code: Int
    var errorDescription: String? {
        switch code {
        case 429: return "Groq rate limit reached. Try again later."
        case 401,403: return "Groq declined the key (\(code)). Check Settings."
        default: return "Groq returned HTTP \(code)."
        }
    }
}
final class DirectSession: NSObject, URLSessionTaskDelegate {
    static let session = URLSession(configuration: .ephemeral, delegate: DirectSession(), delegateQueue: nil)
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
}
struct Groq {
    let settings: Settings
    static let endpoint = "https://api.groq.com/openai/v1/audio/transcriptions"
    func direct(_ wav: Data, fields: [String:String]) async throws -> (Int, Data) {
        let boundary = "mac-" + UUID().uuidString
        var req = URLRequest(url: URL(string: Self.endpoint)!, timeoutInterval: 30)
        req.httpMethod = "POST"
        req.setValue("multipart/form-data; boundary=" + boundary, forHTTPHeaderField: "Content-Type")
        try Keychain.authorize(&req)
        var body = Data()
        func line(_ s: String) { body.append(contentsOf: (s + "\r\n").utf8) }
        for (name, value) in fields {
            line("--" + boundary); line("Content-Disposition: form-data; name=\"\(name)\""); line(""); line(value)
        }
        line("--" + boundary); line("Content-Disposition: form-data; name=\"file\"; filename=\"speech.wav\"")
        line("Content-Type: audio/wav"); line(""); body.append(wav); line(""); line("--" + boundary + "--")
        let (data, response) = try await DirectSession.session.upload(for: req, from: body)
        return ((response as? HTTPURLResponse)?.statusCode ?? 0, data)
    }

    func request(_ pcm: Data, timed: Bool, model: String) async throws -> Response {
        try Task.checkCancellation()
        var fields = ["model": model,"response_format": timed ? "verbose_json" : "json"]
        if timed { fields["timestamp_granularities[]"] = "word" }
        if !settings.language.isEmpty { fields["language"] = settings.language }
        if !settings.prompt.isEmpty { fields["prompt"] = settings.prompt }
        let wav = PCM.wav(pcm)
        let (code,data) = try await direct(wav,fields: fields)
        guard code == 200 else { throw HTTPError(code: code) }
        return try JSONDecoder().decode(Response.self, from: data)
    }
    func final(_ pcm: Data) async throws -> String {
        guard pcm.count >= PCM.bytes/4 else { throw Problem("Recording too short.") }
        var parts: [String] = []
        for range in PCM.chunks(pcm) {
            let part = pcm.subdata(in: range)
            do {
                parts.append(try await request(part,timed:false,model:settings.model).text)
            } catch let e as HTTPError where e.code == 429 && settings.model.hasSuffix("turbo") {
                parts.append(try await request(part,timed:false,model:"whisper-large-v3").text)
            }
        }
        let text = parts.joined(separator:" ").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { throw Problem("No speech recognized.") }
        return text
    }
}
