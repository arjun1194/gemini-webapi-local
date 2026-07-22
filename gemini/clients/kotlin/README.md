# Gemini Local API client for Kotlin

This Kotlin/JVM library owns idiomatic data classes, sealed content parts, enums,
stream events, and errors. It uses only the JDK HTTP stack at runtime, accepts an
injectable transport, and never retries generation calls.

```kotlin
val client = GeminiApiClient(apiKey = "local")
val response = client.createChatCompletion(
    CreateChatCompletionRequest(
        messages = listOf(ChatMessage(MessageRole.USER, "Explain rainbows")),
    ),
)
println(response.choices.first().message.content)
```

The Gradle build uses the current stable Kotlin JVM plugin. The repository also
compiles the no-dependency sources directly with the Kotlin compiler bundled in
Android Studio for offline verification.
