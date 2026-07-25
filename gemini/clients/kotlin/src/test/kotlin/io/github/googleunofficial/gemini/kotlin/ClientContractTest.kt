package io.github.googleunofficial.gemini.kotlin

import java.nio.charset.StandardCharsets

private class FakeTransport : GeminiHttpTransport {
    var response = HttpResponse(200, "{}".toByteArray())
    var streamResponse = StreamResponse(200)
    var events: List<String> = emptyList()
    val requests = mutableListOf<HttpRequest>()

    override fun send(request: HttpRequest): HttpResponse {
        requests += request
        return response
    }

    override fun stream(request: HttpRequest, onEvent: StreamEventConsumer): StreamResponse {
        requests += request
        events.forEach(onEvent::accept)
        return streamResponse
    }
}

private val capabilities = """
    {"streaming":true,"stateful_conversation":true,"system_instruction":true,
    "image_input":true,"document_input":true,"audio_input":true,"extended_thinking":true,
    "thinking_tiers":["low","high"],"deep_research":false,
    "deep_research_account_dependent":true,"thinking_levels":[0,1,2,3,4]}
""".replace("\n", "")

internal fun main() {
    modelDiscoveryUsesOwnedTypes()
    streamingProjectsOwnedEvents()
    errorsAreTyped()
}

private fun modelDiscoveryUsesOwnedTypes() {
    val transport = FakeTransport()
    transport.response = response(
        200,
        """
        {"object":"list","data":[{"id":"gemini-3.5-flash","object":"model",
        "created":0,"owned_by":"gemini-web-unofficial","capabilities":$capabilities}]}
        """.replace("\n", ""),
    )
    val client = GeminiApiClient(apiKey = "secret", transport = transport)

    val models = client.listModels()

    check(models.data.first().id == "gemini-3.5-flash")
    check(models.data.first().capabilities.audioInput)
    check(models.data.first().capabilities.thinkingLevels == listOf(0, 1, 2, 3, 4))
    check(transport.requests.first().headers["Authorization"] == "Bearer secret")
}

private fun streamingProjectsOwnedEvents() {
    val transport = FakeTransport()
    transport.events = listOf(
        """
        {"id":"chatcmpl-1","object":"chat.completion.chunk","created":1,
        "model":"gemini-3.5-flash","choices":[{"index":0,
        "delta":{"content":"Hi"},"finish_reason":null}]}
        """.replace("\n", ""),
        """
        {"id":"chatcmpl-1","object":"chat.completion.chunk","created":1,
        "model":"gemini-3.5-flash","choices":[{"index":0,
        "delta":{},"finish_reason":"stop"}]}
        """.replace("\n", ""),
        "[DONE]",
    )
    val client = GeminiApiClient(transport = transport)
    val received = mutableListOf<StreamEvent>()

    client.streamChatCompletion(
        CreateChatCompletionRequest(
            messages = listOf(ChatMessage(MessageRole.USER, "Hello")),
        ),
        received::add,
    )

    check(received.first().delta == "Hi")
    check(received[1].done)
}

private fun errorsAreTyped() {
    val transport = FakeTransport()
    transport.response = response(
        404,
        """
        {"error":{"message":"Unknown conversation","type":"conversation_not_found",
        "code":"conversation_not_found"}}
        """.replace("\n", ""),
    )
    val client = GeminiApiClient(transport = transport)
    val error = runCatching { client.getConversation("missing") }.exceptionOrNull()
    check(error is GeminiApiException)
    check(error.statusCode == 404)
    check(error.code == "conversation_not_found")
}

private fun response(status: Int, body: String): HttpResponse =
    HttpResponse(status, body.toByteArray(StandardCharsets.UTF_8))
