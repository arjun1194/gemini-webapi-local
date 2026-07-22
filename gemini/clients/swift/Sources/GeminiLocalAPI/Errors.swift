import Foundation

public struct GeminiAPIError: Error, Equatable, Sendable {
    public let statusCode: Int
    public let code: String
    public let message: String

    public init(statusCode: Int, code: String, message: String) {
        self.statusCode = statusCode
        self.code = code
        self.message = message
    }
}

public enum GeminiClientError: Error, Equatable, Sendable {
    case invalidConfiguration(String)
    case transport(String)
    case decoding(String)
}

struct ErrorEnvelope: Decodable {
    struct Body: Decodable {
        let message: String
        let code: String
    }

    let error: Body
}
