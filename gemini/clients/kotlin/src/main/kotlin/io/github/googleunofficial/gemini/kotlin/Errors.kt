package io.github.googleunofficial.gemini.kotlin

public class GeminiApiException(
    public val statusCode: Int,
    public val code: String,
    override val message: String,
) : RuntimeException(message)

public class GeminiDecodingException : RuntimeException {
    public constructor(message: String) : super(message)
    public constructor(message: String, cause: Throwable) : super(message, cause)
}
