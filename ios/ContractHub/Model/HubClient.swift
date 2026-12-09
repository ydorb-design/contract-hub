import Foundation

enum HubError: LocalizedError {
    case notPaired
    case badAddress
    case unauthorised(String)
    case switchedOff(String)
    case unreachable
    case server(String)

    var errorDescription: String? {
        switch self {
        case .notPaired: return "Pair the app with your hub first."
        case .badAddress: return "That hub address doesn't look right. It should start with http:// and include the port, like http://100.64.0.5:7091."
        case .unauthorised(let msg), .switchedOff(let msg), .server(let msg): return msg
        case .unreachable: return "Can't reach the hub. At home, check you're on wifi. Away from home, check Tailscale is connected."
        }
    }
}

/// Talks to the hub's /api/v1 endpoints with the pairing token.
struct HubClient {
    let baseURL: URL
    let token: String

    init(address: String, token: String) throws {
        var trimmed = address.trimmingCharacters(in: .whitespacesAndNewlines)
        while trimmed.hasSuffix("/") { trimmed.removeLast() }
        guard let url = URL(string: trimmed), let scheme = url.scheme, ["http", "https"].contains(scheme), url.host != nil else {
            throw HubError.badAddress
        }
        self.baseURL = url
        self.token = token
    }

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .iso8601
        return d
    }()

    private static let session: URLSession = {
        let c = URLSessionConfiguration.default
        c.timeoutIntervalForRequest = 12
        c.waitsForConnectivity = false
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        return URLSession(configuration: c)
    }()

    func get<T: Decodable>(_ path: String, query: [String: String] = [:]) async throws -> T {
        try await send(path, method: "GET", query: query, body: nil)
    }

    func post<T: Decodable>(_ path: String, body: [String: String] = [:]) async throws -> T {
        try await send(path, method: "POST", query: [:], body: body)
    }

    private func send<T: Decodable>(_ path: String, method: String, query: [String: String], body: [String: String]?) async throws -> T {
        var comps = URLComponents(url: baseURL.appendingPathComponent("api/v1" + path), resolvingAgainstBaseURL: false)!
        if !query.isEmpty {
            comps.queryItems = query.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) }
        }
        var req = URLRequest(url: comps.url!)
        req.httpMethod = method
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await Self.session.data(for: req)
        } catch {
            throw HubError.unreachable
        }
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if (200..<300).contains(status) {
            return try Self.decoder.decode(T.self, from: data)
        }
        let message = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["error"] as? String
        switch status {
        case 401: throw HubError.unauthorised(message ?? "The hub didn't accept this app's key. Pair again from Settings > iPhone app.")
        case 403: throw HubError.switchedOff(message ?? "The iPhone app is switched off in the hub's Settings.")
        case 404 where message == nil:
            throw HubError.server("The hub doesn't know about the iPhone app yet. Update it on Unraid (Compose Up), then try again.")
        default: throw HubError.server(message ?? "The hub had a problem (error \(status)).")
        }
    }
}
