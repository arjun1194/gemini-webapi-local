import Foundation
import Testing
@testable import GeminiLocalAPI

private final class FakeTransport: GeminiHTTPTransport, @unchecked Sendable {
    var response = GeminiHTTPResponse(statusCode: 200, body: Data("{}".utf8))
    var streamResponse = GeminiStreamResponse(
        statusCode: 200,
        events: AsyncThrowingStream { $0.finish() }
    )
    var requests: [GeminiHTTPRequest] = []

    func send(_ request: GeminiHTTPRequest) async throws -> GeminiHTTPResponse {
        requests.append(request)
        return response
    }

    func stream(_ request: GeminiHTTPRequest) async throws -> GeminiStreamResponse {
        requests.append(request)
        return streamResponse
    }
}

@Test("Model discovery decodes into repository-owned models")
func modelsDecode() async throws {
    let transport = FakeTransport()
    transport.response = GeminiHTTPResponse(
        statusCode: 200,
        body: try JSONSerialization.data(withJSONObject: [
            "object": "list",
            "data": [[
                "id": "gemini-3.5-flash",
                "object": "model",
                "created": 0,
                "owned_by": "gemini-web-unofficial",
                "capabilities": [
                    "streaming": true,
                    "stateful_conversation": true,
                    "system_instruction": true,
                    "image_input": true,
                    "document_input": true,
                    "audio_input": true,
                    "extended_thinking": true,
                    "thinking_tiers": ["low", "high"],
                    "deep_research": false,
                    "deep_research_account_dependent": true,
                    "thinking_levels": [0, 1, 2, 3, 4],
                ] as [String: Any],
            ]],
        ])
    )
    let client = GeminiAPIClient(apiKey: "secret", transport: transport)

    let models = try await client.listModels()

    #expect(models.data[0].id == "gemini-3.5-flash")
    #expect(models.data[0].capabilities.audioInput)
    #expect(models.data[0].capabilities.thinkingLevels == [0, 1, 2, 3, 4])
    #expect(transport.requests[0].headers["Authorization"] == "Bearer secret")
}

@Test("SSE chunks project into owned stream events")
func streamProjectsOwnedEvents() async throws {
    let transport = FakeTransport()
    let chunks = [
        """
        {"id":"chatcmpl-1","object":"chat.completion.chunk","created":1,"model":"gemini-3.5-flash","choices":[{"index":0,"delta":{"content":"Hi"},"finish_reason":null}]}
        """,
        """
        {"id":"chatcmpl-1","object":"chat.completion.chunk","created":1,"model":"gemini-3.5-flash","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}
        """,
        "[DONE]",
    ]
    transport.streamResponse = GeminiStreamResponse(
        statusCode: 200,
        events: AsyncThrowingStream { continuation in
            chunks.forEach { continuation.yield($0) }
            continuation.finish()
        }
    )
    let client = GeminiAPIClient(transport: transport)

    let stream = try await client.streamChatCompletion(
        .init(messages: [.init(role: .user, content: "Hello")])
    )
    var received: [StreamEvent] = []
    for try await event in stream {
        received.append(event)
    }

    #expect(received[0].delta == "Hi")
    #expect(received[1].done)
}

@Test("Stable HTTP errors become GeminiAPIError")
func errorEnvelopeDecodes() async throws {
    let transport = FakeTransport()
    transport.response = GeminiHTTPResponse(
        statusCode: 404,
        body: Data(
            """
            {"error":{"message":"Unknown conversation","type":"conversation_not_found","code":"conversation_not_found"}}
            """.utf8
        )
    )
    let client = GeminiAPIClient(transport: transport)

    await #expect(throws: GeminiAPIError.self) {
        _ = try await client.getConversation("missing")
    }
}
