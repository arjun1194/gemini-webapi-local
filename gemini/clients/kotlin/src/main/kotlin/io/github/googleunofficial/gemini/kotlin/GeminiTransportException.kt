package io.github.googleunofficial.gemini.kotlin

public class GeminiTransportException(
    message: String,
    cause: Throwable,
) : RuntimeException(message, cause)
