import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

public struct GeminiHTTPRequest: Sendable {
    public let method: String
    public let url: URL
    public let headers: [String: String]
    public let body: Data?

    public init(method: String, url: URL, headers: [String: String], body: Data? = nil) {
        self.method = method
        self.url = url
        self.headers = headers
        self.body = body
    }
}

public struct GeminiHTTPResponse: Sendable {
    public let statusCode: Int
    public let body: Data

    public init(statusCode: Int, body: Data) {
        self.statusCode = statusCode
        self.body = body
    }
}

public struct GeminiStreamResponse: Sendable {
    public let statusCode: Int
    public let events: AsyncThrowingStream<String, Error>
    public let errorBody: Data

    public init(
        statusCode: Int,
        events: AsyncThrowingStream<String, Error>,
        errorBody: Data = Data()
    ) {
        self.statusCode = statusCode
        self.events = events
        self.errorBody = errorBody
    }
}

public protocol GeminiHTTPTransport: Sendable {
    func send(_ request: GeminiHTTPRequest) async throws -> GeminiHTTPResponse
    func stream(_ request: GeminiHTTPRequest) async throws -> GeminiStreamResponse
}

public final class URLSessionGeminiTransport: GeminiHTTPTransport, @unchecked Sendable {
    private let session: URLSession

    public init(timeout: TimeInterval = 200) {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = timeout
        configuration.timeoutIntervalForResource = timeout
        self.session = URLSession(configuration: configuration)
    }

    public func send(_ request: GeminiHTTPRequest) async throws -> GeminiHTTPResponse {
        do {
            let (data, response) = try await session.data(for: urlRequest(request))
            return GeminiHTTPResponse(statusCode: try statusCode(response), body: data)
        } catch let error as GeminiClientError {
            throw error
        } catch {
            throw GeminiClientError.transport("Local Gemini API request failed: \(error)")
        }
    }

    public func stream(_ request: GeminiHTTPRequest) async throws -> GeminiStreamResponse {
        do {
            let (bytes, response) = try await session.bytes(for: urlRequest(request))
            let status = try statusCode(response)
            if !(200..<300).contains(status) {
                var errorData = Data()
                for try await byte in bytes {
                    errorData.append(byte)
                }
                return GeminiStreamResponse(
                    statusCode: status,
                    events: AsyncThrowingStream { $0.finish() },
                    errorBody: errorData
                )
            }
            let events = AsyncThrowingStream<String, Error> { continuation in
                let task = Task {
                    var dataLines: [String] = []
                    do {
                        for try await line in bytes.lines {
                            if line.isEmpty {
                                if !dataLines.isEmpty {
                                    continuation.yield(dataLines.joined(separator: "\n"))
                                    dataLines.removeAll(keepingCapacity: true)
                                }
                            } else if line.hasPrefix("data:") {
                                dataLines.append(
                                    String(line.dropFirst(5)).trimmingCharacters(in: .whitespaces)
                                )
                            }
                        }
                        if !dataLines.isEmpty {
                            continuation.yield(dataLines.joined(separator: "\n"))
                        }
                        continuation.finish()
                    } catch {
                        continuation.finish(throwing: error)
                    }
                }
                continuation.onTermination = { _ in task.cancel() }
            }
            return GeminiStreamResponse(statusCode: status, events: events)
        } catch let error as GeminiClientError {
            throw error
        } catch {
            throw GeminiClientError.transport("Local Gemini API stream failed: \(error)")
        }
    }

    private func urlRequest(_ request: GeminiHTTPRequest) -> URLRequest {
        var result = URLRequest(url: request.url)
        result.httpMethod = request.method
        result.httpBody = request.body
        for (name, value) in request.headers {
            result.setValue(value, forHTTPHeaderField: name)
        }
        return result
    }

    private func statusCode(_ response: URLResponse) throws -> Int {
        guard let http = response as? HTTPURLResponse else {
            throw GeminiClientError.transport("Local Gemini API returned a non-HTTP response")
        }
        return http.statusCode
    }
}
