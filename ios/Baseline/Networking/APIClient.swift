import Foundation

/// A problem talking to the API, phrased so it can be shown to the person directly.
enum APIError: Error, Equatable, LocalizedError {
    case unreachable
    case unauthorized
    case rateLimited
    case server
    /// The server understood the request and refused it, e.g. a validation error.
    case rejected(message: String, fields: [String: [String]])

    var errorDescription: String? {
        switch self {
        case .unreachable: "Baseline can't be reached right now. Check your connection and try again."
        case .unauthorized: "Please log in to continue."
        case .rateLimited: "Too many attempts. Wait a minute and try again."
        case .server: "Something went wrong on our side. Try again shortly."
        case .rejected(let message, _): message
        }
    }

    /// Errors for one form field, keyed by the server's field name (e.g. "display_name").
    func errors(for field: String) -> [String] {
        if case .rejected(_, let fields) = self { return fields[field] ?? [] }
        return []
    }

    /// Turns a Django REST Framework error response into an APIError.
    static func from(status: Int, body: Data) -> APIError {
        switch status {
        case 401: return .unauthorized
        case 429: return .rateLimited
        case 500...: return .server
        default: break
        }
        guard let json = try? JSONSerialization.jsonObject(with: body) as? [String: Any] else {
            return .rejected(message: "That didn't work. Try again.", fields: [:])
        }
        var fields: [String: [String]] = [:]
        for (key, value) in json where key != "detail" && key != "non_field_errors" {
            fields[key] = (value as? [Any])?.map { "\($0)" } ?? ["\(value)"]
        }
        let message: String
        if let detail = json["detail"] as? String {
            message = detail
        } else if let general = json["non_field_errors"] as? [String] {
            message = general.joined(separator: " ")
        } else if !fields.isEmpty {
            message = "Please check the highlighted fields."
        } else {
            message = "That didn't work. Try again."
        }
        return .rejected(message: message, fields: fields)
    }
}

/// Sends JSON requests to the Django API, attaching the device token when signed in.
struct APIClient: Sendable {
    let baseURL: URL
    var token: String?
    var urlSession: URLSession = .shared

    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .custom { decoder in
            let text = try decoder.singleValueContainer().decode(String.self)
            guard let date = parseTimestamp(text) else {
                throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "Unrecognised timestamp \(text)"))
            }
            return date
        }
        return decoder
    }()

    static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        encoder.dateEncodingStrategy = .iso8601  // instants are sent in UTC
        return encoder
    }()

    /// Parses the server's ISO 8601 UTC timestamps, with or without fractional seconds.
    static func parseTimestamp(_ text: String) -> Date? {
        let withFraction = Date.ISO8601FormatStyle(includingFractionalSeconds: true)
        return (try? withFraction.parse(text)) ?? (try? Date.ISO8601FormatStyle().parse(text))
    }

    func get<Response: Decodable>(_ path: String, query: [String: String] = [:]) async throws -> Response {
        try Self.decode(await perform("GET", path, query: query, body: nil))
    }

    func send<Response: Decodable>(_ method: String, _ path: String, body: some Encodable, timeout: TimeInterval = 20,
                                   headers: [String: String] = [:]) async throws -> Response {
        try Self.decode(await perform(method, path, body: Self.encoder.encode(body), timeout: timeout, headers: headers))
    }

    /// For endpoints that answer 204 No Content.
    func sendWithoutResponse(_ method: String, _ path: String, body: (some Encodable)? = nil as [String: String]?) async throws {
        _ = try await perform(method, path, body: body.map { try Self.encoder.encode($0) })
    }

    /// The raw response body, for downloads such as the data export.
    func data(_ path: String) async throws -> Data {
        try await perform("GET", path, body: nil)
    }

    /// Sends one file as multipart/form-data under the field name "file".
    func upload<Response: Decodable>(_ path: String, fileName: String, data: Data) async throws -> Response {
        let boundary = "Baseline-\(UUID().uuidString)"
        var body = Data()
        let safeName = fileName.replacingOccurrences(of: "\"", with: "")
        body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"\(safeName)\"\r\n".utf8))
        body.append(Data("Content-Type: application/octet-stream\r\n\r\n".utf8))
        body.append(data)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        return try Self.decode(await perform("POST", path, body: body, contentType: "multipart/form-data; boundary=\(boundary)", timeout: 60))
    }

    private func perform(
        _ method: String, _ path: String, query: [String: String] = [:], body: Data?,
        contentType: String = "application/json", timeout: TimeInterval = 20, headers: [String: String] = [:]
    ) async throws -> Data {
        var url = baseURL.appending(path: path)
        if !query.isEmpty {
            url.append(queryItems: query.sorted { $0.key < $1.key }.map { URLQueryItem(name: $0.key, value: $0.value) })
        }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.timeoutInterval = timeout
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            request.httpBody = body
            request.setValue(contentType, forHTTPHeaderField: "Content-Type")
        }
        if let token {
            request.setValue("Token \(token)", forHTTPHeaderField: "Authorization")
        }
        for (name, value) in headers { request.setValue(value, forHTTPHeaderField: name) }

        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await urlSession.data(for: request)
        } catch {
            throw APIError.unreachable
        }
        guard let status = (response as? HTTPURLResponse)?.statusCode else { throw APIError.unreachable }
        guard (200..<300).contains(status) else { throw APIError.from(status: status, body: data) }
        return data
    }

    private static func decode<Response: Decodable>(_ data: Data) throws -> Response {
        do {
            return try decoder.decode(Response.self, from: data)
        } catch {
            // The app and server disagree about a response's shape: a bug, not the person's fault.
            throw APIError.server
        }
    }
}
