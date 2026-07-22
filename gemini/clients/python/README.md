# Gemini Local API client for Python

This package is the repository-owned HTTP client for Gemini Web API Local. It
uses only the Python standard library and defines every public request, response,
status, stream event, and error type in this repository.

```python
from gemini_local_api import (
    ChatMessage,
    CreateChatCompletionRequest,
    GeminiApiClient,
    MessageRole,
)

client = GeminiApiClient(api_key="local")
response = client.create_chat_completion(
    CreateChatCompletionRequest(
        messages=(ChatMessage(MessageRole.USER, "Explain rainbows simply"),)
    )
)
print(response.choices[0].message.content)
```

Install in editable mode with `python -m pip install -e gemini/clients/python`.
The transport is injectable for deterministic tests and is never retried by the
client, because generation and stateful turns are non-idempotent.
