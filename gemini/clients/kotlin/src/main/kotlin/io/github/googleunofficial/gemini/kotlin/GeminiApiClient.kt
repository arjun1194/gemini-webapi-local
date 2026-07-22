package io.github.googleunofficial.gemini.kotlin

import java.io.ByteArrayOutputStream
import java.io.IOException
import java.net.URI
import java.net.URLEncoder
import java.nio.charset.StandardCharsets
import java.util.UUID

public class GeminiApiClient(
    baseUrl: String = "http://127.0.0.1:8787",
    private val apiKey: String? = null,
    private val transport: GeminiHttpTransport = JdkGeminiHttpTransport(),
) {
    private val baseUri: URI

    init {
        val normalized = baseUrl.trimEnd('/')
        require(normalized.isNotEmpty()) { "baseUrl must not be empty" }
        baseUri = URI.create(normalized)
    }

    @Throws(IOException::class, InterruptedException::class)
    public fun health(): Health = Wire.health(getJson("/health"))

    @Throws(IOException::class, InterruptedException::class)
    public fun listModels(): ModelList = Wire.models(getJson("/v1/models"))

    @Throws(IOException::class, InterruptedException::class)
    public fun listGeminiModels(): GeminiModelList =
        Wire.geminiModels(getJson("/v1beta/models"))

    @Throws(IOException::class, InterruptedException::class)
    public fun uploadFile(upload: UploadFile): FileResource {
        require(upload.filename.isNotEmpty() && upload.mimeType.isNotEmpty()) {
            "filename and mimeType must not be empty"
        }
        val boundary = "gemini-local-${UUID.randomUUID()}"
        return Wire.file(
            requestJson(
                method = "POST",
                path = "/v1/files",
                body = multipart(upload, boundary),
                extraHeaders = mapOf(
                    "Content-Type" to "multipart/form-data; boundary=$boundary",
                ),
            ),
        )
    }

    @Throws(IOException::class, InterruptedException::class)
    public fun getFile(fileId: String): FileResource =
        Wire.file(getJson("/v1/files/${id(fileId)}"))

    @Throws(IOException::class, InterruptedException::class)
    public fun deleteFile(fileId: String): FileResource = Wire.file(
        requestJson("DELETE", "/v1/files/${id(fileId)}"),
    )

    @Throws(IOException::class, InterruptedException::class)
    public fun createConversation(request: CreateConversationRequest): Conversation {
        val body = linkedMapOf<String, Any?>(
            "model" to request.model,
            "attachment_ids" to request.attachmentIds,
        )
        put(body, "extended_thinking", request.extendedThinking)
        put(body, "system_instruction", request.systemInstruction)
        return Wire.conversation(postJson("/v1/conversations", body))
    }

    @Throws(IOException::class, InterruptedException::class)
    public fun getConversation(conversationId: String): Conversation =
        Wire.conversation(getJson("/v1/conversations/${id(conversationId)}"))

    @Throws(IOException::class, InterruptedException::class)
    public fun deleteConversation(conversationId: String): Conversation = Wire.conversation(
        requestJson("DELETE", "/v1/conversations/${id(conversationId)}"),
    )

    @Throws(IOException::class, InterruptedException::class)
    public fun sendMessage(
        conversationId: String,
        request: SendMessageRequest,
    ): ConversationMessage = Wire.conversationMessage(
        postJson(
            "/v1/conversations/${id(conversationId)}/messages",
            messageBody(request, stream = false),
        ),
    )

    @Throws(IOException::class, InterruptedException::class)
    public fun streamMessage(
        conversationId: String,
        request: SendMessageRequest,
        onEvent: (StreamEvent) -> Unit,
    ): Unit = openAiStream(
        "/v1/conversations/${id(conversationId)}/messages",
        messageBody(request, stream = true),
        onEvent,
    )

    @Throws(IOException::class, InterruptedException::class)
    public fun createResearch(
        request: CreateResearchRequest,
        idempotencyKey: String,
    ): Research {
        require(idempotencyKey.isNotEmpty()) { "idempotencyKey must not be empty" }
        return Wire.research(
            postJson(
                "/v1/research",
                linkedMapOf(
                    "prompt" to request.prompt,
                    "model" to request.model,
                    "extended_thinking" to request.extendedThinking,
                    "sources" to request.sources,
                ),
                mapOf("Idempotency-Key" to idempotencyKey),
            ),
        )
    }

    @Throws(IOException::class, InterruptedException::class)
    public fun getResearch(researchId: String): Research =
        Wire.research(getJson("/v1/research/${id(researchId)}"))

    @Throws(IOException::class, InterruptedException::class)
    public fun getResearchResponse(researchId: String): ResearchResponse =
        Wire.researchResponse(getJson("/v1/research/${id(researchId)}/response"))

    @Throws(IOException::class, InterruptedException::class)
    public fun createChatCompletion(request: CreateChatCompletionRequest): ChatCompletion =
        Wire.chatCompletion(
            postJson("/v1/chat/completions", chatBody(request, stream = false)),
        )

    @Throws(IOException::class, InterruptedException::class)
    public fun streamChatCompletion(
        request: CreateChatCompletionRequest,
        onEvent: (StreamEvent) -> Unit,
    ): Unit = openAiStream(
        "/v1/chat/completions",
        chatBody(request, stream = true),
        onEvent,
    )

    @Throws(IOException::class, InterruptedException::class)
    public fun generateContent(
        model: String,
        request: GenerateContentRequest,
    ): GenerateContentResponse = Wire.generateContent(
        postJson(
            "/v1beta/models/${id(model)}:generateContent",
            generateBody(request),
        ),
    )

    @Throws(IOException::class, InterruptedException::class)
    public fun streamGenerateContent(
        model: String,
        request: GenerateContentRequest,
        onEvent: (StreamEvent) -> Unit,
    ) {
        val response = transportStream(
            httpRequest(
                method = "POST",
                path = "/v1beta/models/${id(model)}:streamGenerateContent",
                body = jsonBytes(generateBody(request)),
                extraHeaders = mapOf("Content-Type" to "application/json"),
            ),
        ) { data ->
            val decoded = Wire.generateContent(Wire.obj(Json.parse(data), "stream event"))
            val delta = decoded.candidates
                .flatMap { it.content.parts }
                .joinToString("") { it.text }
            onEvent(StreamEvent(delta, decoded.modelVersion, done = false))
        }
        requireSuccess(response.statusCode, response.errorBody())
    }

    private fun openAiStream(
        path: String,
        body: Map<String, Any?>,
        onEvent: (StreamEvent) -> Unit,
    ) {
        val response = transportStream(
            httpRequest(
                method = "POST",
                path = path,
                body = jsonBytes(body),
                extraHeaders = mapOf("Content-Type" to "application/json"),
            ),
        ) { data ->
            if (data != "[DONE]") {
                val root = Wire.obj(Json.parse(data), "stream event")
                if ("error" in root) {
                    throw Wire.apiException(200, data.toByteArray(StandardCharsets.UTF_8))
                }
                onEvent(Wire.openAiStreamEvent(root))
            }
        }
        requireSuccess(response.statusCode, response.errorBody())
    }

    private fun getJson(path: String): Map<String, Any?> = requestJson("GET", path)

    private fun postJson(
        path: String,
        body: Map<String, Any?>,
        extraHeaders: Map<String, String> = emptyMap(),
    ): Map<String, Any?> = requestJson(
        method = "POST",
        path = path,
        body = jsonBytes(body),
        extraHeaders = mapOf("Content-Type" to "application/json") + extraHeaders,
    )

    private fun requestJson(
        method: String,
        path: String,
        body: ByteArray? = null,
        extraHeaders: Map<String, String> = emptyMap(),
    ): Map<String, Any?> {
        val response = transportSend(httpRequest(method, path, body, extraHeaders))
        requireSuccess(response.statusCode, response.body())
        return Wire.root(response.body())
    }

    private fun httpRequest(
        method: String,
        path: String,
        body: ByteArray?,
        extraHeaders: Map<String, String>,
    ): HttpRequest {
        val headers = linkedMapOf("Accept" to "application/json, text/event-stream")
        apiKey?.let { headers["Authorization"] = "Bearer $it" }
        headers.putAll(extraHeaders)
        return HttpRequest(method, baseUri.resolve(path), headers, body)
    }

    private fun requireSuccess(statusCode: Int, body: ByteArray) {
        if (statusCode !in 200..299) throw Wire.apiException(statusCode, body)
    }

    private fun jsonBytes(body: Map<String, Any?>): ByteArray =
        Json.stringify(body).toByteArray(StandardCharsets.UTF_8)

    private fun id(value: String): String {
        require(value.isNotEmpty()) { "resource identifier must not be empty" }
        return URLEncoder.encode(value, StandardCharsets.UTF_8).replace("+", "%20")
    }

    private fun put(body: MutableMap<String, Any?>, key: String, value: Any?) {
        if (value != null) body[key] = value
    }

    private fun messageBody(
        request: SendMessageRequest,
        stream: Boolean,
    ): Map<String, Any?> = linkedMapOf(
        "content" to request.content.map { part ->
            when (part) {
                is ContentPart.Text -> mapOf("type" to "input_text", "text" to part.text)
                is ContentPart.Image -> mapOf("type" to "input_image", "file_id" to part.fileId)
                is ContentPart.File -> mapOf("type" to "input_file", "file_id" to part.fileId)
            }
        },
        "attachment_ids" to request.attachmentIds,
        "stream" to stream,
    )

    private fun chatBody(
        request: CreateChatCompletionRequest,
        stream: Boolean,
    ): Map<String, Any?> {
        val body = linkedMapOf<String, Any?>(
            "model" to request.model,
            "messages" to request.messages.map {
                mapOf("role" to it.role.wireValue, "content" to it.content)
            },
            "stream" to stream,
        )
        put(body, "extended_thinking", request.extendedThinking)
        return body
    }

    private fun generateBody(request: GenerateContentRequest): Map<String, Any?> {
        val body = linkedMapOf<String, Any?>(
            "contents" to request.contents.map(::nativeContent),
        )
        if (request.systemInstruction.isNotEmpty()) {
            body["systemInstruction"] = mapOf(
                "parts" to request.systemInstruction.map { mapOf("text" to it.text) },
            )
        }
        request.extendedThinking?.let {
            body["generationConfig"] = mapOf("extendedThinking" to it)
        }
        return body
    }

    private fun nativeContent(content: NativeContent): Map<String, Any?> = mapOf(
        "role" to content.role.wireValue,
        "parts" to content.parts.map { mapOf("text" to it.text) },
    )

    private fun multipart(upload: UploadFile, boundary: String): ByteArray {
        val output = ByteArrayOutputStream()
        fun write(value: String) = output.write(value.toByteArray(StandardCharsets.UTF_8))
        write("--$boundary\r\n")
        write("Content-Disposition: form-data; name=\"reusable\"\r\n\r\n")
        write(if (upload.reusable) "true\r\n" else "false\r\n")
        write("--$boundary\r\n")
        val filename = upload.filename.replace("\"", "")
        write("Content-Disposition: form-data; name=\"file\"; filename=\"$filename\"\r\n")
        write("Content-Type: ${upload.mimeType}\r\n\r\n")
        output.write(upload.data())
        write("\r\n--$boundary--\r\n")
        return output.toByteArray()
    }

    private fun transportSend(request: HttpRequest): HttpResponse = try {
        transport.send(request)
    } catch (error: IOException) {
        throw GeminiTransportException("Local Gemini API request failed", error)
    }

    private fun transportStream(
        request: HttpRequest,
        onEvent: StreamEventConsumer,
    ): StreamResponse = try {
        transport.stream(request, onEvent)
    } catch (error: IOException) {
        throw GeminiTransportException("Local Gemini API stream failed", error)
    }
}
