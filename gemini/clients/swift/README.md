# Gemini Local API client for Swift

`GeminiLocalAPI` is a repository-owned Swift Package Manager library. Its public
models are `Codable`, `Sendable`, and independent of Google SDK types. Networking
uses `URLSession`, supports cancellation through Swift tasks, and never retries
generation or stateful turns.

```swift
import GeminiLocalAPI

let client = GeminiAPIClient(apiKey: "local")
let response = try await client.createChatCompletion(
    .init(messages: [.init(role: .user, content: "Explain rainbows simply")])
)
print(response.choices[0].message.content)
```

Run `swift test` in this directory for the offline contract suite.
