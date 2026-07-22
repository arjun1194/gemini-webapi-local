# Gemini Local API client for Java

This Java 17 library owns all API request, response, enum, stream, and error
types. It has no Google, OpenAI, JSON, or HTTP framework dependency: the default
adapter uses `java.net.http.HttpClient`, while tests can inject
`GeminiHttpTransport`.

```java
var client = new GeminiApiClient("http://127.0.0.1:8787", "local");
var response = client.createChatCompletion(
    new GenerationModels.CreateChatCompletionRequest(
        List.of(new GenerationModels.ChatMessage(MessageRole.USER, "Explain rainbows")),
        "gemini-3.5-flash",
        null));
System.out.println(response.choices().get(0).message().content());
```

Maven consumers can install from this directory with `mvn install`. The source
also compiles directly with Java 17; the repository test script uses `javac`
without downloading dependencies.
