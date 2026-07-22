import Foundation

public final class GeminiAPIClient: Sendable {
    private let baseURL: URL
    private let apiKey: String?
    private let transport: any GeminiHTTPTransport

    public init(
        baseURL: URL = URL(string: "http://127.0.0.1:8787")!,
        apiKey: String? = nil,
        transport: any GeminiHTTPTransport = URLSessionGeminiTransport()
    ) {
        self.baseURL = baseURL
        self.apiKey = apiKey
        self.transport = transport
    }

    public func health() async throws -> Health {
        try await get("/health", as: Health.self)
    }

    public func listModels() async throws -> ModelList {
        try await get("/v1/models", as: ModelList.self)
    }

    public func listGeminiModels() async throws -> GeminiModelList {
        try await get("/v1beta/models", as: GeminiModelList.self)
    }

    public func uploadFile(_ upload: UploadFile) async throws -> FileResource {
        guard !upload.filename.isEmpty, !upload.mimeType.isEmpty else {
            throw GeminiClientError.invalidConfiguration("filename and mimeType must not be empty")
        }
        let boundary = "gemini-local-\(UUID().uuidString)"
        let body = multipart(upload, boundary: boundary)
        return try await request(
            method: "POST",
            path: "/v1/files",
            body: body,
            headers: ["Content-Type": "multipart/form-data; boundary=\(boundary)"],
            as: FileResource.self
        )
    }

    public func getFile(_ fileId: String) async throws -> FileResource {
        try await get("/v1/files/\(resourceId(fileId))", as: FileResource.self)
    }

    public func deleteFile(_ fileId: String) async throws -> FileResource {
        try await request(
            method: "DELETE",
            path: "/v1/files/\(resourceId(fileId))",
            as: FileResource.self
        )
    }

    public func createConversation(
        _ value: CreateConversationRequest
    ) async throws -> Conversation {
        let body = ConversationWireRequest(
            model: value.model,
            extendedThinking: value.extendedThinking,
            systemInstruction: value.systemInstruction,
            attachmentIds: value.attachmentIds
        )
        return try await post("/v1/conversations", body, as: Conversation.self)
    }

    public func getConversation(_ conversationId: String) async throws -> Conversation {
        try await get(
            "/v1/conversations/\(resourceId(conversationId))",
            as: Conversation.self
        )
    }

    public func deleteConversation(_ conversationId: String) async throws -> Conversation {
        try await request(
            method: "DELETE",
            path: "/v1/conversations/\(resourceId(conversationId))",
            as: Conversation.self
        )
    }

    public func sendMessage(
        conversationId: String,
        request value: SendMessageRequest
    ) async throws -> ConversationMessage {
        try await post(
            "/v1/conversations/\(resourceId(conversationId))/messages",
            messageWire(value, stream: false),
            as: ConversationMessage.self
        )
    }

    public func streamMessage(
        conversationId: String,
        request value: SendMessageRequest
    ) async throws -> AsyncThrowingStream<StreamEvent, Error> {
        try await openAIStream(
            path: "/v1/conversations/\(resourceId(conversationId))/messages",
            body: messageWire(value, stream: true)
        )
    }

    public func createResearch(
        _ value: CreateResearchRequest,
        idempotencyKey: String
    ) async throws -> Research {
        guard !idempotencyKey.isEmpty else {
            throw GeminiClientError.invalidConfiguration("idempotencyKey must not be empty")
        }
        let body = ResearchWireRequest(
            prompt: value.prompt,
            model: value.model,
            extendedThinking: value.extendedThinking,
            sources: value.sources
        )
        return try await post(
            "/v1/research",
            body,
            headers: ["Idempotency-Key": idempotencyKey],
            as: Research.self
        )
    }

    public func getResearch(_ researchId: String) async throws -> Research {
        try await get("/v1/research/\(resourceId(researchId))", as: Research.self)
    }

    public func getResearchResponse(_ researchId: String) async throws -> ResearchResponse {
        let wire = try await get(
            "/v1/research/\(resourceId(researchId))/response",
            as: ResearchResponseWire.self
        )
        return ResearchResponse(
            id: wire.id,
            status: wire.status,
            model: wire.model,
            text: wire.response.text
        )
    }

    public func createChatCompletion(
        _ value: CreateChatCompletionRequest
    ) async throws -> ChatCompletion {
        try await post(
            "/v1/chat/completions",
            chatWire(value, stream: false),
            as: ChatCompletion.self
        )
    }

    public func streamChatCompletion(
        _ value: CreateChatCompletionRequest
    ) async throws -> AsyncThrowingStream<StreamEvent, Error> {
        try await openAIStream(
            path: "/v1/chat/completions",
            body: chatWire(value, stream: true)
        )
    }

    public func generateContent(
        model: String,
        request value: GenerateContentRequest
    ) async throws -> GenerateContentResponse {
        try await post(
            "/v1beta/models/\(resourceId(model)):generateContent",
            generateWire(value),
            as: GenerateContentResponse.self
        )
    }

    public func streamGenerateContent(
        model: String,
        request value: GenerateContentRequest
    ) async throws -> AsyncThrowingStream<StreamEvent, Error> {
        let response = try await openStream(
            path: "/v1beta/models/\(resourceId(model)):streamGenerateContent",
            body: generateWire(value)
        )
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    for try await data in response.events {
                        let decoded = try decode(
                            Data(data.utf8),
                            as: GenerateContentResponse.self
                        )
                        let delta = decoded.candidates
                            .flatMap(\.content.parts)
                            .map(\.text)
                            .joined()
                        continuation.yield(
                            StreamEvent(delta: delta, model: decoded.modelVersion, done: false)
                        )
                    }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    private func openAIStream<Body: Encodable & Sendable>(
        path: String,
        body: Body
    ) async throws -> AsyncThrowingStream<StreamEvent, Error> {
        let response = try await openStream(path: path, body: body)
        return AsyncThrowingStream { continuation in
            let task = Task {
                do {
                    for try await data in response.events {
                        if data == "[DONE]" {
                            break
                        }
                        let bytes = Data(data.utf8)
                        if let envelope = try? JSONDecoder().decode(ErrorEnvelope.self, from: bytes) {
                            throw GeminiAPIError(
                                statusCode: 200,
                                code: envelope.error.code,
                                message: envelope.error.message
                            )
                        }
                        let chunk = try decode(bytes, as: StreamChunkWire.self)
                        guard chunk.choices.count == 1, let choice = chunk.choices.first else {
                            throw GeminiClientError.decoding(
                                "stream choices must contain one item"
                            )
                        }
                        continuation.yield(
                            StreamEvent(
                                delta: choice.delta.content ?? "",
                                model: chunk.model,
                                done: choice.finishReason == "stop",
                                conversationId: chunk.conversationId,
                                conversation: chunk.conversation
                            )
                        )
                    }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    private func openStream<Body: Encodable>(
        path: String,
        body: Body
    ) async throws -> GeminiStreamResponse {
        let request = try httpRequest(
            method: "POST",
            path: path,
            body: JSONEncoder().encode(body),
            headers: ["Content-Type": "application/json"]
        )
        let response = try await transport.stream(request)
        guard (200..<300).contains(response.statusCode) else {
            throw apiError(statusCode: response.statusCode, data: response.errorBody)
        }
        return response
    }

    private func get<Value: Decodable>(
        _ path: String,
        as type: Value.Type
    ) async throws -> Value {
        try await request(method: "GET", path: path, as: type)
    }

    private func post<Body: Encodable, Value: Decodable>(
        _ path: String,
        _ body: Body,
        headers: [String: String] = [:],
        as type: Value.Type
    ) async throws -> Value {
        try await request(
            method: "POST",
            path: path,
            body: JSONEncoder().encode(body),
            headers: ["Content-Type": "application/json"].merging(headers) { _, right in right },
            as: type
        )
    }

    private func request<Value: Decodable>(
        method: String,
        path: String,
        body: Data? = nil,
        headers: [String: String] = [:],
        as type: Value.Type
    ) async throws -> Value {
        let response = try await transport.send(
            httpRequest(method: method, path: path, body: body, headers: headers)
        )
        guard (200..<300).contains(response.statusCode) else {
            throw apiError(statusCode: response.statusCode, data: response.body)
        }
        return try decode(response.body, as: type)
    }

    private func httpRequest(
        method: String,
        path: String,
        body: Data?,
        headers extraHeaders: [String: String]
    ) throws -> GeminiHTTPRequest {
        guard let url = URL(string: path, relativeTo: baseURL)?.absoluteURL else {
            throw GeminiClientError.invalidConfiguration("Invalid request path: \(path)")
        }
        var headers = ["Accept": "application/json, text/event-stream"]
        if let apiKey {
            headers["Authorization"] = "Bearer \(apiKey)"
        }
        headers.merge(extraHeaders) { _, right in right }
        return GeminiHTTPRequest(method: method, url: url, headers: headers, body: body)
    }

    private func decode<Value: Decodable>(_ data: Data, as type: Value.Type) throws -> Value {
        do {
            return try JSONDecoder().decode(type, from: data)
        } catch {
            throw GeminiClientError.decoding("Response no longer matches owned types: \(error)")
        }
    }

    private func apiError(statusCode: Int, data: Data) -> GeminiAPIError {
        guard let envelope = try? JSONDecoder().decode(ErrorEnvelope.self, from: data) else {
            return GeminiAPIError(
                statusCode: statusCode,
                code: "http_error",
                message: "Local Gemini API returned HTTP \(statusCode)"
            )
        }
        return GeminiAPIError(
            statusCode: statusCode,
            code: envelope.error.code,
            message: envelope.error.message
        )
    }

    private func resourceId(_ value: String) throws -> String {
        guard !value.isEmpty else {
            throw GeminiClientError.invalidConfiguration("resource identifier must not be empty")
        }
        let unreserved = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))
        return value.addingPercentEncoding(withAllowedCharacters: unreserved) ?? value
    }

    private func messageWire(
        _ value: SendMessageRequest,
        stream: Bool
    ) -> MessageWireRequest {
        let parts = value.content.map { part in
            switch part {
            case .text(let text):
                ContentPartWireRequest(type: "input_text", text: text, fileId: nil)
            case .image(let fileId):
                ContentPartWireRequest(type: "input_image", text: nil, fileId: fileId)
            case .file(let fileId):
                ContentPartWireRequest(type: "input_file", text: nil, fileId: fileId)
            }
        }
        return MessageWireRequest(
            content: parts,
            attachmentIds: value.attachmentIds,
            stream: stream
        )
    }

    private func chatWire(
        _ value: CreateChatCompletionRequest,
        stream: Bool
    ) -> ChatWireRequest {
        ChatWireRequest(
            model: value.model,
            messages: value.messages,
            extendedThinking: value.extendedThinking,
            stream: stream
        )
    }

    private func generateWire(_ value: GenerateContentRequest) -> GenerateWireRequest {
        GenerateWireRequest(
            contents: value.contents,
            systemInstruction: value.systemInstruction.isEmpty
                ? nil
                : .init(parts: value.systemInstruction),
            generationConfig: value.extendedThinking.map {
                .init(extendedThinking: $0)
            }
        )
    }

    private func multipart(_ upload: UploadFile, boundary: String) -> Data {
        var data = Data()
        func append(_ value: String) { data.append(Data(value.utf8)) }
        append("--\(boundary)\r\n")
        append("Content-Disposition: form-data; name=\"reusable\"\r\n\r\n")
        append(upload.reusable ? "true\r\n" : "false\r\n")
        append("--\(boundary)\r\n")
        let safeFilename = upload.filename.replacingOccurrences(of: "\"", with: "")
        append("Content-Disposition: form-data; name=\"file\"; filename=\"\(safeFilename)\"\r\n")
        append("Content-Type: \(upload.mimeType)\r\n\r\n")
        data.append(upload.data)
        append("\r\n--\(boundary)--\r\n")
        return data
    }
}
