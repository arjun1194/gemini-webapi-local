# Gemini Local API client for TypeScript

This package owns its full public type surface; it has no Google or OpenAI SDK
dependency. It uses the platform `fetch`, `FormData`, `Blob`, and async-iterator
APIs and never retries non-idempotent generation calls.

```ts
import { GeminiApiClient } from "@google-unofficial-apis/gemini-local-client";

const client = new GeminiApiClient({ apiKey: "local" });
const response = await client.createChatCompletion({
  model: "gemini-3.5-flash",
  messages: [{ role: "user", content: "Explain rainbows simply" }],
});
console.log(response.choices[0]?.message.content);
```

Run `npm install && npm test` in this directory to compile declarations and run
the offline transport-contract tests.
