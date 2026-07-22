package io.github.googleunofficial.gemini.kotlin

import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader
import java.net.URI
import java.net.http.HttpClient
import java.net.http.HttpRequest as JdkHttpRequest
import java.net.http.HttpResponse as JdkHttpResponse
import java.nio.charset.StandardCharsets
import java.time.Duration

public class HttpRequest(
    public val method: String,
    public val uri: URI,
    headers: Map<String, String>,
    body: ByteArray?,
) {
    public val headers: Map<String, String> = headers.toMap()
    private val ownedBody: ByteArray? = body?.copyOf()

    public fun body(): ByteArray? = ownedBody?.copyOf()
}

public class HttpResponse(public val statusCode: Int, body: ByteArray) {
    private val ownedBody: ByteArray = body.copyOf()

    public fun body(): ByteArray = ownedBody.copyOf()
}

public class StreamResponse(public val statusCode: Int, errorBody: ByteArray = byteArrayOf()) {
    private val ownedErrorBody: ByteArray = errorBody.copyOf()

    public fun errorBody(): ByteArray = ownedErrorBody.copyOf()
}

public fun interface StreamEventConsumer {
    public fun accept(data: String)
}

public interface GeminiHttpTransport {
    @Throws(IOException::class, InterruptedException::class)
    public fun send(request: HttpRequest): HttpResponse

    @Throws(IOException::class, InterruptedException::class)
    public fun stream(request: HttpRequest, onEvent: StreamEventConsumer): StreamResponse
}

public class JdkGeminiHttpTransport(
    private val timeout: Duration = Duration.ofSeconds(200),
) : GeminiHttpTransport {
    private val client: HttpClient

    init {
        require(!timeout.isZero && !timeout.isNegative) { "timeout must be positive" }
        client = HttpClient.newBuilder().connectTimeout(timeout).build()
    }

    override fun send(request: HttpRequest): HttpResponse {
        val response = client.send(
            jdkRequest(request),
            JdkHttpResponse.BodyHandlers.ofByteArray(),
        )
        return HttpResponse(response.statusCode(), response.body())
    }

    override fun stream(request: HttpRequest, onEvent: StreamEventConsumer): StreamResponse {
        val response = client.send(
            jdkRequest(request),
            JdkHttpResponse.BodyHandlers.ofInputStream(),
        )
        response.body().use { body ->
            if (response.statusCode() !in 200..299) {
                return StreamResponse(response.statusCode(), body.readAllBytes())
            }
            BufferedReader(InputStreamReader(body, StandardCharsets.UTF_8)).use { reader ->
                val dataLines = mutableListOf<String>()
                reader.forEachLine { line ->
                    when {
                        line.isEmpty() -> emit(dataLines, onEvent)
                        line.startsWith("data:") -> dataLines += line.removePrefix("data:").trimStart()
                    }
                }
                emit(dataLines, onEvent)
            }
            return StreamResponse(response.statusCode())
        }
    }

    private fun jdkRequest(request: HttpRequest): JdkHttpRequest {
        val builder = JdkHttpRequest.newBuilder(request.uri).timeout(timeout)
        request.headers.forEach(builder::header)
        val body = request.body()
        val publisher = body?.let(JdkHttpRequest.BodyPublishers::ofByteArray)
            ?: JdkHttpRequest.BodyPublishers.noBody()
        return builder.method(request.method, publisher).build()
    }

    private fun emit(dataLines: MutableList<String>, onEvent: StreamEventConsumer) {
        if (dataLines.isNotEmpty()) {
            onEvent.accept(dataLines.joinToString("\n"))
            dataLines.clear()
        }
    }
}
