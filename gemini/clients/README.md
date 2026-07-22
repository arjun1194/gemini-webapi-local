# Repository-owned Gemini Local API clients

These libraries are maintained in this repository and target the stable localhost
HTTP boundary implemented by `gemini_webapi.server`. They do **not** import Google,
OpenAI, or third-party generated SDK request/response types. Every public request,
resource, enum, stream event, and error is declared here, so a server contract
change can be implemented and released by this repository alone.

| Language | Package | Runtime transport | Streaming API |
| --- | --- | --- | --- |
| [Java](java/README.md) | `gemini-local-api-client` | Java 17 `HttpClient` | blocking callback |
| [Kotlin](kotlin/README.md) | `gemini-local-api-client-kotlin` | Java 17 `HttpClient` | blocking lambda |
| [Swift](swift/README.md) | `GeminiLocalAPI` | `URLSession` | `AsyncThrowingStream` |
| [JavaScript / TypeScript](typescript/README.md) | `@google-unofficial-apis/gemini-local-client` | platform `fetch` | `AsyncIterable` |
| [Python](python/README.md) | `gemini-local-api-client` | `urllib.request` | iterator |

All clients cover:

- health and both model-discovery shapes;
- multipart original-file upload, inspection, and deletion;
- stateful conversation creation, inspection, turns, streams, and cleanup;
- idempotent Deep Research registration, polling, and response retrieval;
- OpenAI-shaped one-shot chat and SSE compatibility; and
- Gemini-shaped one-shot and streaming text generation.

## Ownership and change process

The machine-readable wire contract is
[`contract/api-contract.json`](contract/api-contract.json). It owns route names,
request/response field names, resource enums, authentication, and retry semantics.
It is intentionally smaller than an imported vendor OpenAPI description: the
localhost server is the API authority, and the libraries expose idiomatic
repository-owned types rather than a generator vendor's runtime model hierarchy.

When changing a server type or route:

1. Change the server serializer/parser and its server tests.
2. Update `contract/api-contract.json` in the same change.
3. Update all five owned public type declarations and wire mappers.
4. Add or update each language's offline fixture/fake-transport test.
5. Run `python3 clients/contract/verify_clients.py` plus each package's test command.

Generation requests, conversation turns, and research start confirmation are not
automatically retried by any client. Read-only polling may be scheduled by an
application, but retry policy remains explicit and outside these libraries.
