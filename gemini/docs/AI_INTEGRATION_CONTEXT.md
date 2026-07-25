# Gemini Web API Local — Context for a Receiving AI Model

Use this document as the authoritative handoff when building another application on
top of this repository. It is intentionally self-contained and contains no cookie,
pairing token, XSRF token, or API-key value.

## Mission

This project exposes the signed-in `gemini.google.com` web experience through a
local HTTP API. It is an unofficial, personal-use adapter, not a Google-supported
API.

Build new products against the stable localhost HTTP boundary described below. Do
not couple product code to Gemini Web's private positional arrays, cookies, XSRF
tokens, generated RPC identifiers, or response frames.

Repository location:

```text
the directory where this repository was cloned or extracted
```

Default API origin:

```text
http://127.0.0.1:8787
```

Runtime requirements:

- Python 3.11 or newer
- dependencies installed from `pyproject.toml`
- a signed-in Gemini session belonging to the owner
- local/personal use only

## Non-negotiable rules for the receiving model

1. Use the public HTTP routes or the exported Python SDK. Do not call
   `/internal/session/cookies` from product code.
2. Never read, print, copy, transmit, commit, or request the contents of:
   - `secrets/gemini-cookie.txt`
   - `secrets/chrome-sync-token.txt`
   - `chrome-extension/config.js`
   - `.env` or any configured local API key
3. Never send Google cookies, XSRF tokens, or the Chrome pairing token to a client,
   browser frontend, Postman request, hosted service, telemetry system, or log.
4. Treat every generation `POST` as non-idempotent. Do not automatically retry a
   timed-out or interrupted generation because Gemini may already have processed it.
   Treat `POST /v1/research` the same way: registration starts the upstream job
   once, and `state_uncertain` must be reconciled by polling rather than replay.
5. Keep this adapter behind application-owned file, conversation, and generation
   interfaces. Domain logic must not depend on Gemini-specific response shapes.
6. Do not claim official Google API compatibility, guaranteed model identities,
   token counts, quotas, SLAs, or production stability.
7. Do not expose this service publicly or turn it into a multi-user proxy. It uses
   one person's browser session.

## Operational preflight

Run these commands from the repository root:

```bash
.venv/bin/gemini-webapi serve
```

When a desktop application launches the service, prefer
`.venv/bin/gemini-webapi serve --parent-pid <desktop-process-pid>`. The service
then shuts down if its owning application is force-closed; manually managed
servers can continue to omit this option.

In another terminal:

```bash
curl --fail http://127.0.0.1:8787/health
.venv/bin/gemini-webapi doctor
```

Expected health response:

```json
{
  "status": "ok",
  "service": "gemini-webapi-local",
  "upstream": "not_probed",
  "unofficial": true,
  "cookie_sync_configured": true
}
```

`/health` proves only that the local process is alive. It deliberately does not
contact Gemini. `doctor` performs a read-only Gemini page request and must succeed
before live generation is considered ready.

If `doctor` reports that it cannot find the XSRF token:

1. Open `chrome://extensions`.
2. Reload **Gemini Web API Cookie Sync** if its source changed.
3. Open its popup and choose **Open or refresh Gemini**.
4. Wait for the extension badge to show `OK`.
5. Run `doctor` again.

Do not work around session failures by asking the user to paste cookies into source
code or chat.

## Public API contract

### Route matrix

| Method | Route | Shape | Upstream generation |
|---|---|---|---|
| `GET` | `/health` | Local health | No |
| `GET` | `/v1/models` | OpenAI-style model list | No |
| `POST` | `/v1/files` | Multipart original-file upload | No generation |
| `GET` | `/v1/files/{file_id}` | Safe file metadata | No |
| `DELETE` | `/v1/files/{file_id}` | Immediate file cleanup | No |
| `POST` | `/v1/conversations` | Create one real Gemini conversation | No generation |
| `GET` | `/v1/conversations/{conversation_id}` | Safe conversation metadata | No |
| `DELETE` | `/v1/conversations/{conversation_id}` | Conversation and attachment cleanup | No |
| `POST` | `/v1/conversations/{conversation_id}/messages` | Stateful JSON or SSE turn | Yes |
| `POST` | `/v1/chat/completions` | OpenAI Chat Completions subset | Yes |
| `POST` | `/v1/research` | Queue plan and one-time Deep Research start | Background |
| `GET` | `/v1/research/{research_id}` | Poll safe research status | No |
| `GET` | `/v1/research/{research_id}/response` | Fetch completed report | No |
| `GET` | `/v1beta/models` | Gemini-style model list | No |
| `POST` | `/v1beta/models/{model}:generateContent` | Gemini-style text generation | Yes |
| `POST` | `/v1beta/models/{model}:streamGenerateContent` | Gemini-shaped SSE | Yes |
| `POST` | `/v1/models/{model}:generateContent` | Alias of v1beta generation | Yes |
| `POST` | `/v1/models/{model}:streamGenerateContent` | Alias of v1beta streaming | Yes |

Important collision: `GET /v1/models` uses the OpenAI model-list shape, while
Gemini-shaped model discovery is `GET /v1beta/models`.

### Local authentication

The default localhost configuration may run without a local API key. If
`GEMINI_WEB_LOCAL_API_KEY` is configured, all public routes except `/health` accept
either:

```http
Authorization: Bearer <local-api-key>
```

or:

```http
x-api-key: <local-api-key>
```

The local API key is not a Google credential. Keep it server-side. Every
non-loopback bind is rejected, even when a key is configured.

### Server configuration

Configuration is read when the server starts:

| Variable | Purpose | Default |
|---|---|---|
| `GEMINI_WEB_COOKIE_FILE` | Owner-only normalized cookie file | `secrets/gemini-cookie.txt` when present |
| `GEMINI_WEB_AUTH_USER` | Google profile index for `/u/1/`, `/u/2/`, etc. | Primary profile |
| `GEMINI_WEB_HOST` | Bind host | `127.0.0.1` |
| `GEMINI_WEB_PORT` | Bind port | `8787` |
| `GEMINI_WEB_LOCAL_API_KEY` | Optional public-route protection | Unset on localhost |
| `GEMINI_WEB_TIMEOUT_SECONDS` | Upstream request timeout | `180` |
| `GEMINI_WEB_BOOTSTRAP_TTL_SECONDS` | Cached XSRF/build metadata lifetime | `300` |
| `GEMINI_WEB_MAX_CONCURRENCY` | Concurrent upstream generations | `1` |
| `GEMINI_WEB_PROXY` | Optional upstream HTTP(S) proxy | Unset |
| `GEMINI_WEB_LANGUAGE` | Gemini Web language code | `en` |
| `GEMINI_WEB_MAX_FILE_BYTES` | Per-file original-byte limit | `20971520` |
| `GEMINI_WEB_MAX_TOTAL_FILE_BYTES` | Total active file-resource bytes | `67108864` |
| `GEMINI_WEB_MAX_FILES` | Active file-resource count | `64` |
| `GEMINI_WEB_FILE_TTL_SECONDS` | File-resource lifetime | `86400` |
| `GEMINI_WEB_MAX_CONVERSATIONS` | Active conversation count | `32` |
| `GEMINI_WEB_CONVERSATION_TTL_SECONDS` | Idle conversation lifetime | `28800` |
| `GEMINI_WEB_MAX_ATTACHMENTS_PER_MESSAGE` | Attachments on one turn | `8` |
| `GEMINI_WEB_MAX_SYSTEM_INSTRUCTION_CHARS` | System instruction size | `20000` |

`GEMINI_WEB_COOKIE_SYNC_TOKEN`, `GEMINI_WEB_XSRF_TOKEN`, and
`GEMINI_WEB_BUILD_LABEL` are internal/session controls, not application-client
configuration. Do not propagate them into a new product.

### Models and thinking tiers

Treat `GET /v1/models` as authoritative. The Chrome companion derives versioned
IDs from the rendered signed-in Gemini picker instead of a source-code allowlist.
The selector verified on 2026-07-23 contained:

| Public model ID | Display label | Intended web mode |
|---|---|---|
| `gemini-3.6-flash` | 3.6 Flash | All-around help |
| `gemini-3.6-thinking` | 3.6 Thinking | Solves complex problems |
| `gemini-3.1-pro` | 3.1 Pro | Advanced maths and code |

The stable aliases `gemini-web-fast`, `gemini-web-thinking`, and `gemini-web-pro`
select the latest discovered family and are safe defaults for long-lived clients.
Versioned IDs identify the current web selector, not a guaranteed hidden backend build.
Set `extended_thinking: false` for low/standard thinking or `true` for
high/extended thinking. Model and thinking tier are independent: every listed base
model accepts either setting. A stateful conversation fixes both at creation;
per-turn changes return `409 invalid_conversation_state`.

`@think=0..4` and raw `thinking_level` inputs remain accepted for compatibility.
Both discovery routes expose `image_input`, `document_input`, `audio_input`,
`thinking_tiers`, `extended_thinking`, and model-specific `deep_research`
capabilities; the current adapter advertises Deep Research only for the
live-verified Pro path.

## Recommended integration: stateful multimodal HTTP

Use this lifecycle for a meeting, interview, or any workflow that needs original
screenshots, documents, WAV/FLAC audio, and follow-up context:

1. `POST /v1/files` for each original local file.
2. `POST /v1/conversations` once, with the system instruction and initial document
   IDs.
3. Reuse the returned opaque `conv_...` ID for every message.
4. Upload later screenshots or audio clips, then reference their opaque `file_...`
   IDs as `input_image` or `input_file` parts.
5. `DELETE /v1/conversations/{id}` at meeting end. This releases non-reusable
   files; explicitly delete reusable files.

Multipart upload:

```bash
curl http://127.0.0.1:8787/v1/files \
  -H 'Authorization: Bearer local' \
  -F 'file=@resume.pdf;type=application/pdf' \
  -F 'reusable=false'
```

Supported sniffed content is PNG, JPEG, WebP, PDF, UTF-8 plain text, Markdown, DOCX,
RIFF/WAVE, and FLAC. The wrapper sends original bytes to Gemini. It does not perform
OCR, PDF text extraction, document or audio conversion, remote URL fetching, or
JSON base64 transport. MP3, AAC/M4A, Ogg, WebM, and video are not accepted.

Successful upload metadata is safe to persist in application state:

```json
{
  "id": "file_...",
  "object": "file",
  "filename": "resume.pdf",
  "mime_type": "application/pdf",
  "size": 123456,
  "status": "ready",
  "created_at": 1784190000,
  "expires_at": 1784276400,
  "reusable": false,
  "failure_reason": null,
  "unofficial": true
}
```

Create the conversation with `POST /v1/conversations`:

```json
{
  "model": "gemini-web-fast",
  "extended_thinking": true,
  "system_instruction": "Answer directly and preserve valid Markdown.",
  "attachment_ids": ["file_..."]
}
```

Creation and inspection return `object: "conversation"`, the opaque ID, fixed
model/thinking level, `ready|busy|state_uncertain` status, timestamps, turn count,
attachment IDs, and `system_instruction_present`. They never return Google cookies,
private upload references, or upstream conversation/response/choice IDs.

Send a later screenshot to
`POST /v1/conversations/{conversation_id}/messages`:

```json
{
  "content": [
    {"type": "input_text", "text": "Solve the visible question."},
    {"type": "input_image", "file_id": "file_..."}
  ],
  "attachment_ids": [],
  "stream": true
}
```

Use `input_file` for PDF, TXT, Markdown, DOCX, WAV, and FLAC references. Every
message can include newly uploaded files. A message still requires a non-empty
`input_text` instruction. An attachment that is not `ready`, has expired, or is the
wrong named kind is rejected; it is never silently omitted. The consumer supplies
the system instruction only at creation. Internally it seeds the first real Gemini
turn, and the same upstream conversation state carries it forward.

When one audio clip must feed two conversations—for example, one transcription
conversation and one answering conversation—upload it once with `reusable=true`
and send the same `file_...` ID to both. Reusable files are not released when a
conversation is deleted, so explicitly `DELETE /v1/files/{file_id}` after both
turns commit. Each original file is limited to 20 MiB by default; prefer FLAC over
uncompressed WAV for long answer windows.

Only one turn may be in flight per conversation. A racing request returns `409
conversation_busy`. Different conversations share the configured global upstream
limit.

File resources expire after 24 hours by default. Conversations expire after eight
idle hours by default. Unknown, deleted, and expired conversations have distinct
safe errors. A non-reusable file becomes owned when assigned to a conversation and
is removed with it; a reusable file survives until explicit deletion or TTL.

## Deep Research queue

`POST /v1/research` is asynchronous. It creates a local resource and returns `202`
immediately while a daemon worker performs the slow web workflow:

1. request a Deep Research plan and wait for Gemini to return it;
2. store the returned plan and exact conversation state;
3. submit the returned confirmation text once—the protocol equivalent of clicking
   **Start research**;
4. expose progress through polling while Gemini continues in the background.

There is deliberately no public start route. Registration requires a stable
caller-owned `Idempotency-Key` so a lost HTTP response can be retried safely:

```bash
curl http://127.0.0.1:8787/v1/research \
  -H 'Authorization: Bearer local' \
  -H 'Idempotency-Key: affordable-local-ai-001' \
  -H 'Content-Type: application/json' \
  -d '{
    "prompt":"Research affordable local AI tools and cite primary sources.",
    "model":"gemini-web-pro",
    "extended_thinking":true,
    "sources":["google_search"]
  }'
```

Deep Research is independent from ordinary chat-model selection. This adapter's
currently verified private-web combination is `gemini-3.1-pro` with
`extended_thinking: true`; omitting both fields selects that combination. Other
research model/thinking combinations are rejected explicitly. This restriction
does not affect ordinary chat and conversation requests, where low/high thinking
remains independently selectable for all three models.

The initial response has `status: "planning"` and `plan: null`. Repeating the same
inputs with the same key returns the same `research_...` resource; using that key
with different prompt/model/thinking inputs returns `400 invalid_request_error`.
Choose a new key only for a new job.

Poll safely with `GET /v1/research/{research_id}`. Statuses are:

| Status | Meaning |
|---|---|
| `planning` | Background worker is waiting for Gemini's editable plan |
| `starting` | The one-time confirmation request is in flight |
| `queued` | Gemini accepted the start and queued the job |
| `running` | Gemini reports active research |
| `completed` | The final report is available |
| `failed` | Failure occurred before a confirmed start; inspect `failure_reason` |
| `state_uncertain` | The start response was interrupted; never replay the upstream start |

Poll roughly every 10 seconds with backoff. `response_available: true` means the
report can be fetched from `GET /v1/research/{research_id}/response`. Before that,
the response route returns `409 research_not_ready`. Poll and response calls are
read-only with respect to starting work.

Only `sources: ["google_search"]` is currently accepted. Gmail, Drive, uploaded
files, and NotebookLM source selection are not exposed. The local queue registry is
in memory: restarting the adapter loses local research IDs even though an already
started upstream Gemini job may continue.

## Legacy integration: OpenAI-shaped one-shot HTTP

Use `POST /v1/chat/completions` only for backward-compatible one-shot text work.

Request:

```bash
curl http://127.0.0.1:8787/v1/chat/completions \
  -H 'Authorization: Bearer local' \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gemini-web-fast",
    "messages": [
      {"role": "system", "content": "Answer clearly and concisely."},
      {"role": "user", "content": "Give me three names for a reading app."}
    ],
    "stream": false
  }'
```

When local API-key protection is disabled, the placeholder bearer value is ignored.
When protection is enabled, replace it with a server-side environment value.

Success response:

```json
{
  "id": "chatcmpl-<generated-id>",
  "object": "chat.completion",
  "created": 1784190000,
  "model": "gemini-web-fast",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "..."
      },
      "finish_reason": "stop"
    }
  ],
  "usage": null,
  "x_gemini_web": {
    "conversation_id": "...",
    "response_id": "...",
    "unofficial": true
  }
}
```

Contract notes:

- Supported roles are `system`, `user`, and `assistant`.
- `content` may be a string or a list containing only `text`/`input_text` parts.
- Multiple HTTP messages are rendered into one explicit-role prompt.
- `x_gemini_web` is diagnostic metadata, not a stable product-domain concept.
- `usage` is always `null`; the private response does not provide trustworthy token
  accounting.
- Temperature, top-p, max-token controls, tools, function calling, response schemas,
  images, audio, video, and file inputs are not implemented on this legacy route.
  Use the stateful API above for original image/document inputs. Do not assume an
  unrecognized field has an effect.

### TypeScript/JavaScript provider example

Keep this code in infrastructure, not in domain logic:

```ts
export interface TextGenerator {
  generate(prompt: string): Promise<string>;
}

export class LocalGeminiWebGenerator implements TextGenerator {
  constructor(
    private readonly baseUrl = "http://127.0.0.1:8787",
    private readonly apiKey = "local",
  ) {}

  async generate(prompt: string): Promise<string> {
    const response = await fetch(`${this.baseUrl}/v1/chat/completions`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${this.apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: "gemini-web-fast",
        messages: [{ role: "user", content: prompt }],
        stream: false,
      }),
    });

    const body = await response.json();
    if (!response.ok) {
      throw new Error(body?.error?.message ?? `Generation failed: ${response.status}`);
    }
    return body.choices[0].message.content;
  }
}
```

For a browser-based product, do not call the local API directly from untrusted page
code and do not add permissive CORS headers. Put a trusted local backend between the
browser UI and this adapter.

## Streaming contract

Set `"stream": true` on `/v1/chat/completions`. The response is Server-Sent Events:

```text
Content-Type: text/event-stream; charset=utf-8

data: {"id":"chatcmpl-...","object":"chat.completion.chunk",...}

data: {"id":"chatcmpl-...","object":"chat.completion.chunk",...}

data: [DONE]
```

The first OpenAI-shaped event sets the assistant role. Later events contain text
deltas. The final JSON event has `finish_reason: "stop"`, followed by `[DONE]`.

Streaming integration requirements:

- parse by SSE event boundaries, not arbitrary network chunks;
- append only `choices[0].delta.content` when present;
- stop on `[DONE]`;
- support cancellation by closing the HTTP connection;
- do not retry a broken stream automatically;
- allow a client timeout longer than the server's default 180-second upstream
  timeout;
- expect conservative concurrency: the server defaults to one upstream generation
  at a time.

Gemini-shaped streaming routes also use SSE, but they emit candidate delta objects
and close the connection without an OpenAI `[DONE]` sentinel.

The stateful message route uses the OpenAI chunk shape plus `conversation_id`. Its
terminal JSON event is emitted only after the newest upstream conversation state
has been committed and includes safe `conversation` metadata, then `[DONE]`.
Gemini response text remains raw UTF-8 Markdown: append deltas verbatim and do not
strip or render fenced code or fenced `mermaid` blocks in the provider layer.

If a stateful SSE connection closes before that terminal event, local reading is
cancelled and the resource becomes `state_uncertain`. The last confirmed state is
not overwritten, but another turn is rejected. Delete the conversation and begin a
new one only through an explicit product recovery action. Never replay the
interrupted message automatically.

## Gemini-shaped HTTP alternative

Request:

```bash
curl http://127.0.0.1:8787/v1beta/models/gemini-web-fast:generateContent \
  -H 'Authorization: Bearer local' \
  -H 'Content-Type: application/json' \
  -d '{
    "systemInstruction": {
      "parts": [{"text": "Answer clearly and concisely."}]
    },
    "contents": [
      {
        "role": "user",
        "parts": [{"text": "Give me three names for a reading app."}]
      }
    ],
    "generationConfig": {"extendedThinking": false}
  }'
```

Success response:

```json
{
  "candidates": [
    {
      "content": {
        "role": "model",
        "parts": [{"text": "..."}]
      },
      "finishReason": "STOP",
      "index": 0
    }
  ],
  "modelVersion": "gemini-3.6-flash",
  "xGeminiWebUnofficial": true
}
```

Only text parts are supported on these Gemini-shaped compatibility routes. Content roles are `user`
and `model`; `systemInstruction` is optional. Use the dedicated file/conversation
API for stateful multimodal work.

## Python SDK alternative

The exported Python surface includes named public content/resource types:

```python
from gemini_webapi import (
    GeminiClient, InputImage, InputText, Settings
)
```

One-shot generation:

```python
from gemini_webapi import GeminiClient

client = GeminiClient()
response = client.generate(
    "Give me three names for a reading app",
    model="gemini-web-fast",
    extended_thinking=False,
)
print(response.text)
```

Stateful original-file conversation. Upstream identifiers remain private; the
client owns their progression:

```python
resume = client.upload_file("resume.pdf")
chat = client.conversation(
    model="gemini-web-fast",
    extended_thinking=True,
    system_instruction="Answer directly and preserve valid Markdown.",
    attachment_ids=[resume.id],
)
print(chat.send([InputText("Summarize my strongest experience")]).text)

screenshot = client.upload_file("question.png")
for event in chat.stream([
    InputText("Solve the visible question"),
    InputImage(screenshot.id),
]):
    if event.delta:
        print(event.delta, end="", flush=True)

chat.delete()
```

Deep Research registration is also asynchronous in the SDK:

```python
job = client.register_research(
    "Research affordable local AI tools and cite primary sources",
    model="gemini-web-pro",
    extended_thinking=True,
    idempotency_key="affordable-local-ai-001",
)
print(job.id, job.status)  # planning
```

One-shot streaming remains available separately:

```python
for event in client.stream("Explain rainbows simply"):
    if event.delta:
        print(event.delta, end="", flush=True)
```

Prefer HTTP when the new product is not Python or when process isolation is useful.
Do not import `gemini_webapi.transport` or `gemini_webapi.protocol` into product
logic; those modules own volatile private-web details.

## Error contract

All pre-stream HTTP failures use this envelope:

```json
{
  "error": {
    "message": "Human-readable safe message",
    "type": "machine_readable_type",
    "code": "machine_readable_type"
  }
}
```

Common mappings:

| HTTP | Type | Meaning |
|---:|---|---|
| `400` | `invalid_request_error` | Invalid JSON shape, role, content, or body |
| `401` | `invalid_api_key` | Local API key missing or incorrect |
| `401` | `upstream_error` | Gemini rejected the browser session |
| `404` | `file_not_found` | Unknown or deleted local file resource |
| `404` | `conversation_not_found` | Unknown conversation resource |
| `404` | `research_not_found` | Unknown research resource |
| `404` | `model_not_found` | Unknown local model alias |
| `404` | `route_not_found` | Unsupported route |
| `409` | `file_not_ready` | Attachment is not ready for a turn |
| `409` | `conversation_busy` | One turn is already in flight |
| `409` | `conversation_state_uncertain` | Interrupted stream; delete before continuing |
| `409` | `invalid_conversation_state` | Invalid ownership or fixed-setting change |
| `409` | `research_not_ready` | Final report is not available yet |
| `409` | `research_state_uncertain` | Never replay an ambiguous research start |
| `410` | `file_expired` | File TTL elapsed |
| `410` | `conversation_deleted` | Conversation was explicitly deleted |
| `410` | `conversation_expired` | Conversation idle TTL elapsed |
| `410` | `research_expired` | Local research resource elapsed |
| `413` | `file_too_large` | A configured byte/resource limit was exceeded |
| `415` | `unsupported_media_type` | Sniffed type is unsupported or mismatched |
| `429` | `upstream_error` | Gemini Web rate limited the request |
| `502` | `file_upload_failed` | Private upload failed safely |
| `502` | `upstream_error` | Gemini Web transport or HTTP failure |
| `502` | `gemini_web_error` | Session bootstrap or private-protocol failure |
| `500` | `internal_error` | Unexpected local failure with details suppressed |

JSON bodies are limited to 1 MiB; multipart bodies use the configured file limit
plus bounded form overhead. Handle upstream authentication failure by asking the
operator to refresh the Gemini session through the companion extension, not by
requesting credentials from an end user. Handle `429` with user-visible backoff.
Do not blind-retry `5xx` generation failures.

## Session synchronization

Authentication is owned by the local adapter, not by applications built on top of
it.

The Manifest V3 companion in `chrome-extension/` observes the outgoing `Cookie`
header only for `https://gemini.google.com/*`. It forwards parsed cookie names and
values to an authenticated localhost maintenance route. It does not request
cookie-database access and does not receive host permission for Gmail, Maps, or all
Google subdomains.

The maintenance route is:

```text
POST /internal/session/cookies
```

This route is intentionally undocumented in Postman and is not part of the public
product API. It requires a separate private pairing token and marker header. Never
call it from a product integration.

The server stores browser and upstream cookie rotations in an owner-only file. The
extension stores only a hash of the last captured header for deduplication; it does
not persist the raw cookie header in Chrome extension storage.

## Stability boundary

Stable integration boundary:

```text
Your product -> product-owned meeting AI adapter -> localhost files/conversations API
```

Volatile implementation boundary:

```text
localhost adapter -> XSRF/bootstrap -> positional f.req array -> Gemini Web RPC
```

Current private implementation facts, useful only for adapter maintenance:

- generated endpoint:
  `/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate`
- current RPC identifier: `RxAFq`
- request data is a 102-position array inside Google's `f.req` envelope;
- original files use a private Gemini upload endpoint and an opaque upstream
  reference that never crosses the public API;
- attachment positions are isolated in `protocol.py`, and upload authorization,
  headers, and URLs are isolated in `transport.py`;
- responses are anti-XSSI-protected `wrb.fr` frames containing positional arrays;
- request offsets and response parsing are isolated in
  `src/gemini_webapi/protocol.py`.

These facts can change without notice. A product built on the API should require no
changes when the private codec is repaired.

## Architectural guidance for a new product

Use this dependency direction:

```text
UI or delivery layer
        |
        v
product use cases -> product-owned file/conversation/generation contracts
                              ^
                              |
                 LocalGeminiWeb adapter
                              |
                 localhost HTTP API
```

Recommended owned contract:

```ts
export interface MeetingAI {
  upload(file: Blob): Promise<{ fileId: string }>;
  createConversation(request: {
    systemInstruction: string;
    attachmentIds: string[];
  }): Promise<{ conversationId: string }>;
  streamTurn(request: {
    conversationId: string;
    text: string;
    attachmentIds?: string[];
    signal?: AbortSignal;
  }): AsyncIterable<string>;
  deleteConversation(conversationId: string): Promise<void>;
}
```

Keep model aliases, HTTP headers, SSE parsing, error translation, timeouts, and
localhost configuration inside the infrastructure adapter. Convert HTTP errors to
product-owned failures such as `GenerationUnavailable`, `SessionExpired`, and
`RateLimited`.

For tests, replace `MeetingAI` with a deterministic fake. Unit and UI tests
must not require the real Google account or consume live model work. Add a small
opt-in integration test against `/health`, plus an explicitly invoked live smoke
test for generation.

## Verification and artifacts

Offline quality check:

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The current suite covers configuration, secret redaction, cookie synchronization,
Chrome extension permissions, request codecs, response parsing, SSE projection,
HTTP routes, errors, and Postman completeness without contacting Gemini.

Postman artifacts:

```text
postman/Gemini Web API Local.postman_collection.json
postman/Gemini Web API Local.postman_environment.json
```

Import both files and select the environment. The collection covers every public
HTTP route and deliberately contains no Google cookie or XSRF variable.

Key source map:

| Path | Responsibility |
|---|---|
| `src/gemini_webapi/server.py` | Public JSON/SSE delivery and HTTP error mapping |
| `src/gemini_webapi/client.py` | Thread-safe typed use-case client |
| `src/gemini_webapi/resources.py` | File/conversation/research limits, ownership, state and expiry |
| `src/gemini_webapi/research.py` | Named Deep Research plan/status/report codecs |
| `src/gemini_webapi/multipart.py` | Strict bounded public multipart parsing |
| `src/gemini_webapi/models.py` | Public models and stable local aliases |
| `src/gemini_webapi/protocol.py` | Volatile positional request/response codec |
| `src/gemini_webapi/transport.py` | Gemini bootstrap, private upload/generation, cookie jar |
| `src/gemini_webapi/config.py` | Validated runtime configuration and redaction |
| `src/gemini_webapi/cookie_sync.py` | Private companion pairing and payload validation |
| `chrome-extension/` | Narrow Gemini-request session companion |
| `postman/` | Public API examples |
| `tests/` | Offline contract and regression tests |

## Known limitations

- Unofficial private web protocol; breakage is possible after any Gemini rollout.
- Personal Google account session only; not a service-account or multi-tenant API.
- Stateful original PNG/JPEG/WebP/PDF/TXT/Markdown/DOCX/WAV/FLAC input is
  supported. Other audio containers and codecs, video, remote URLs, function
  calling, and structured output are not.
- No tool/function calling or structured-output guarantee.
- No trustworthy input/output token counts.
- No guaranteed backend model identity.
- Deep Research exposes Google Search only, and its local queue is not persisted
  across adapter restarts.
- Legacy compatibility routes flatten text history. The public HTTP conversation
  resource uses actual upstream state and is the authoritative product path.
- Account entitlements, quotas, safety decisions, challenges, and sign-outs remain
  controlled by Google.
- Upstream concurrency defaults to one.
- No generation replay after ambiguous network failures.

## Receiving-model implementation checklist

Before declaring a new product integration complete:

- [ ] Run `/health` and distinguish local liveness from upstream readiness.
- [ ] Run `doctor` or a single explicit live smoke test before product testing.
- [ ] Create app-owned file, conversation, and generation boundaries.
- [ ] Upload original screenshots/documents/WAV/FLAC without OCR or local extraction.
- [ ] Reuse one opaque conversation ID for the entire meeting.
- [ ] Delete the conversation and non-reusable files at meeting end.
- [ ] Keep base URL, local API key, model alias, and timeout in runtime configuration.
- [ ] Keep the local API key out of browser bundles and source control.
- [ ] Parse errors through the documented envelope.
- [ ] Treat generation as non-idempotent and avoid blind retries.
- [ ] Give every research registration a stable `Idempotency-Key`; reuse it only
      when retrying the exact same registration.
- [ ] Handle cancellation and rate limiting.
- [ ] Treat `state_uncertain` as an explicit recovery flow; never replay.
- [ ] Parse SSE by events, not transport chunks.
- [ ] Use deterministic fakes for ordinary automated tests.
- [ ] Do not touch the internal cookie-sync route or secret files.
- [ ] Preserve the disclaimer that the integration uses an unofficial Gemini Web
      adapter.

## Suggested instruction to give the receiving model

```text
Build the requested product using the public contract in
docs/AI_INTEGRATION_CONTEXT.md. Upload original content through /v1/files, create
one /v1/conversations resource for the meeting, and reuse its opaque ID for every
text, screenshot, and document turn. Treat the localhost adapter as volatile
infrastructure behind product-owned interfaces. Do not inspect or expose cookies,
pairing tokens, XSRF values, .env files, upstream upload references, or the internal
session route. Do not automatically retry generation POSTs or replay an interrupted
stream. For Deep Research, register once with a stable Idempotency-Key, poll the
returned ID, and fetch the response only after it is available. Use deterministic
fakes for tests and preserve the unofficial/personal-use disclaimer.
```
