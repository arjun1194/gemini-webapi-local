# Gemini Web API Local

An unofficial, personal-use adapter for `gemini.google.com`. It turns the signed-in
Gemini Web experience into:

- a typed Python client;
- server-owned stateful conversations for an entire meeting;
- original image and document uploads with opaque local file IDs;
- the current Gemini model names with independent low/high thinking tiers;
- a queued Deep Research API with registration, status polling, and report retrieval;
- an OpenAI-compatible `POST /v1/chat/completions` endpoint;
- Gemini-shaped `generateContent` and `streamGenerateContent` endpoints;
- append-only SSE streaming; and
- a read-only session doctor that validates cookies without sending a prompt; and
- an optional Chrome companion that keeps the local session refreshed automatically.

> **Important:** This is not a Google product or a supported Google API. Gemini's
> private web protocol can change without notice, and automated access may be
> restricted by Google's terms or account policies. Use only your own account,
> keep it local, do not resell access, and never share or commit cookies.

## What was reverse-engineered

The July 2026 Gemini Web client registers its primary chat operation as this
generated streaming RPC:

```text
/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate
RPC id: RxAFq
```

The browser does not send a named JSON object. It sends a 102-position array inside
the Google `f.req` envelope. Important current positions include the prompt at `0`,
conversation state at `2`, thinking level at `17`, and model-mode enum at `79`.
Responses arrive as anti-XSSI-protected `wrb.fr` frames whose inner payload is
another positional array. All of those offsets are isolated in
`src/gemini_webapi/protocol.py`.

```mermaid
flowchart LR
    A["Your app"] -->|"Named files and conversations"| B["Local HTTP server"]
    B --> C["Resource and lifecycle layer"]
    C --> D["Typed client"]
    D --> E["Private upload and positional codecs"]
    E -->|"Original bytes plus stateful f.req"| F["Gemini Web"]
    F -->|"wrb.fr response snapshots"| E
    E -->|"typed deltas and committed state"| D
```

## Setup

Requires Python 3.11 or newer. Installation pins `curl-cffi` for the isolated
Gemini upload transport so multipart uploads use browser-compatible TLS and HTTP
behavior; the rest of the adapter continues to use the standard-library HTTP
stack.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
mkdir -p secrets
chmod 700 secrets
```

### Recommended: automatic Chrome session sync

Create a private pairing between the local server and the included Chrome
companion:

```bash
.venv/bin/gemini-webapi setup-chrome-sync
.venv/bin/gemini-webapi serve
```

Desktop hosts that own the service process may add `--parent-pid <pid>` so the
local server exits automatically if that host is force-closed.

Chrome requires one explicit approval for any extension that can read cookies:

1. Open `chrome://extensions` and enable **Developer mode**.
2. Choose **Load unpacked**.
3. Select this project's `chrome-extension` folder.
4. Open the extension and choose **Open or refresh Gemini** once.

After that one-time installation, the companion observes the `Cookie` header only
on outgoing requests to `https://gemini.google.com/*`. This captures the exact
parent-domain Google authentication cookies that Chrome sends to Gemini without
granting the extension access to Gmail, Maps, or arbitrary websites. It forwards
only the parsed names and values to the authenticated `127.0.0.1` sync route. The
popup shows status and a count, never cookie values. If a refresh is ever needed,
the popup opens or reloads Gemini and the next Gemini request synchronizes
automatically.

`setup-chrome-sync` creates two owner-only, git-ignored pairing files:
`secrets/chrome-sync-token.txt` for the server and `chrome-extension/config.js` for
the extension. Re-running the command is safe and reuses the pairing. Use
`--replace` only when you intentionally want to rotate it, then reload the
extension and restart the server.

### Manual fallback

If you do not want to install the companion, open Gemini while signed in, then open
Developer Tools:

1. Open **Network** and reload Gemini.
2. Select a request to `gemini.google.com`.
3. Under **Request Headers**, copy only the value of the `Cookie` header.
4. Copy that value to the clipboard.
5. Run `.venv/bin/gemini-webapi setup-cookie --clipboard`.

The manual importer validates the clipboard as a Cookie header, writes only the normalized
cookie to `secrets/gemini-cookie.txt`, applies owner-only permissions, and never
prints the value. The default cookie file is detected automatically, so no export
command is required.

Do not paste the cookie into an issue, chat, log, screenshot, or source file. The
cookie is effectively account authentication. The adapter never prints it and the
default `.gitignore` excludes the `secrets/` directory.

Validate the session after either setup method:

```bash
# Only if your Gemini URL begins with /u/1/, /u/2/, etc.
# export GEMINI_WEB_AUTH_USER=1

.venv/bin/gemini-webapi doctor
```

`doctor` performs only a Gemini page GET. It reports whether the build label and
XSRF token were found, but never prints the token or cookie.

## Run the local API

```bash
.venv/bin/gemini-webapi serve
```

The default address is `http://127.0.0.1:8787`. The server refuses every
non-loopback bind. Configure `GEMINI_WEB_LOCAL_API_KEY` to protect public routes
from other local processes.

OpenAI-compatible request:

```bash
curl http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gemini-3.5-flash",
    "extended_thinking": false,
    "messages": [{"role": "user", "content": "Explain rainbows simply"}]
  }'
```

Streaming request:

```bash
curl -N http://127.0.0.1:8787/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "gemini-3.5-flash",
    "extended_thinking": true,
    "stream": true,
    "messages": [{"role": "user", "content": "Solve 27 * 43"}]
  }'
```

Gemini-shaped request:

```bash
curl http://127.0.0.1:8787/v1beta/models/gemini-3.5-flash:generateContent \
  -H 'Content-Type: application/json' \
  -d '{"contents":[{"role":"user","parts":[{"text":"Hello"}]}]}'
```

### Stateful original-file workflow

Upload an original screenshot or document; the wrapper performs no OCR, text
extraction, remote URL fetch, or base64 logging:

```bash
curl http://127.0.0.1:8787/v1/files \
  -H 'Authorization: Bearer local' \
  -F 'file=@resume.pdf;type=application/pdf' \
  -F 'reusable=false'
```

Create one real Gemini conversation using the returned `file_...` ID:

```bash
curl http://127.0.0.1:8787/v1/conversations \
  -H 'Authorization: Bearer local' \
  -H 'Content-Type: application/json' \
  -d '{
    "model":"gemini-3.5-flash",
    "extended_thinking":true,
    "system_instruction":"Answer directly and preserve valid Markdown.",
    "attachment_ids":["file_..."]
  }'
```

Reuse the returned `conv_...` ID for every meeting turn. To send a later
screenshot, upload it first and add
`{"type":"input_image","file_id":"file_..."}` beside `input_text`:

```bash
curl -N http://127.0.0.1:8787/v1/conversations/conv_.../messages \
  -H 'Authorization: Bearer local' \
  -H 'Content-Type: application/json' \
  -d '{
    "content":[{"type":"input_text","text":"Use the resume context."}],
    "stream":true
  }'
```

Delete the conversation at meeting end. Its non-reusable attachments are released
automatically:

```bash
curl -X DELETE http://127.0.0.1:8787/v1/conversations/conv_... \
  -H 'Authorization: Bearer local'
```

If `GEMINI_WEB_LOCAL_API_KEY` is configured, send it as either
`Authorization: Bearer ...` or `x-api-key: ...`.

## Repository-owned client libraries

The localhost HTTP contract has type-safe, repository-owned libraries for
**Java, Kotlin, Swift, JavaScript/TypeScript, and Python** under
[`clients/`](clients/README.md). Each library defines its own public request,
response, resource, enum, stream-event, and error types. None relies on Google or
OpenAI SDK model declarations, so API type changes can be made and released from
this repository.

The machine-readable source of truth is
[`clients/contract/api-contract.json`](clients/contract/api-contract.json), with an
offline completeness check that requires all five clients to expose every public
workflow. The TypeScript package compiles to ordinary JavaScript and ships its
declarations, so it serves both JavaScript and TypeScript consumers.

### In-process Python SDK

```python
from gemini_webapi import GeminiClient, InputImage, InputText

client = GeminiClient()
answer = client.generate("Give me three names for a reading app")
print(answer.text)

resume = client.upload_file("resume.pdf")
chat = client.conversation(
    model="gemini-3.5-flash",
    extended_thinking=True,
    system_instruction="Answer directly and preserve valid Markdown.",
    attachment_ids=[resume.id],
)
print(chat.send([InputText("Summarize my strongest experience")]).text)

screenshot = client.upload_file("question.png")
for event in chat.stream([
    InputText("Solve the question visible in this screenshot"),
    InputImage(screenshot.id),
]):
    if event.delta:
        print(event.delta, end="", flush=True)

chat.delete()
```

## Deep Research queue

Registration returns an opaque local ID immediately with `status: planning`. A
background worker waits for Gemini's plan (the web UI can take 30–40 seconds), then
submits **Start research** once. Product code never needs a separate start call:

```bash
curl http://127.0.0.1:8787/v1/research \
  -H 'Authorization: Bearer local' \
  -H 'Idempotency-Key: affordable-local-ai-001' \
  -H 'Content-Type: application/json' \
  -d '{
    "prompt":"Research affordable local AI tools and cite primary sources.",
    "model":"gemini-3.1-pro",
    "extended_thinking":true,
    "sources":["google_search"]
  }'
```

Deep Research is a separate workflow, not a fourth chat model. The current private
web path has been live-verified with `gemini-3.1-pro` plus extended thinking, so the
adapter uses that combination by default and rejects other research combinations
instead of waiting indefinitely. Ordinary generation still supports low/high
thinking independently on all three exposed models.

The response is `202 Accepted` with `status: planning`. Repeating the exact request
with the same `Idempotency-Key` returns the same resource without starting twice;
reusing the key for different inputs is rejected. Use a new key for a genuinely new
job. Poll with backoff (roughly every 10 seconds), then fetch the report after
`response_available` is true:

```bash
curl http://127.0.0.1:8787/v1/research/research_... \
  -H 'Authorization: Bearer local'

curl http://127.0.0.1:8787/v1/research/research_.../response \
  -H 'Authorization: Bearer local'
```

Statuses progress through `planning`, `starting`, `queued`, `running`, and
`completed`; terminal alternatives are `failed` and `state_uncertain`. If the
one-time start response is interrupted, continue polling the same ID: the wrapper
never replays Start research. The response route returns `409 research_not_ready`
until the final report is available. Google Search is currently the only exposed
source; Gmail, Drive, uploaded files, and NotebookLM sources are not yet implemented.

## Postman

Import both files into Postman and select the **Gemini Web API Local** environment:

- `postman/Gemini Web API Local.postman_collection.json`
- `postman/Gemini Web API Local.postman_environment.json`

The collection documents every public HTTP route, including multipart upload,
conversation lifecycle, low/high thinking, Deep Research registration/polling,
and stateful SSE. Its scripts save returned `file_id`, `conversation_id`, and
`research_id` values. Generation requests call Gemini, so send requests individually.

A complete trusted Electron-main/Node lifecycle is in
[`examples/electron-meeting-assistant.mjs`](examples/electron-meeting-assistant.mjs).
It uploads a resume, holds one conversation across multiple questions, sends a
later screenshot, streams raw Markdown, and cleans up every resource.

## Building another product on top

Share [`docs/AI_INTEGRATION_CONTEXT.md`](docs/AI_INTEGRATION_CONTEXT.md) with the
receiving developer or AI model. It is a secret-free handoff containing the public
HTTP contract, SDK examples, streaming and error semantics, session preflight,
architecture boundaries, testing strategy, and implementation checklist.

## Models and thinking tiers

The public IDs mirror the current labels shown by the signed-in Gemini Web model
picker. They identify the web selector, not a contractual hidden backend build:

| Public model ID | Display label | Current web enum |
|---|---|---:|
| `gemini-3.1-flash-lite` | 3.1 Flash-Lite | 6 |
| `gemini-3.5-flash` | 3.5 Flash | 1 |
| `gemini-3.1-pro` | 3.1 Pro | 3 |

Set `extended_thinking: false` for low/standard thinking or `true` for
high/extended thinking. This is independent of the selected base model. The old
`gemini-web-*` aliases and raw `thinking_level` 0–4 selector remain accepted for
compatibility but are hidden from model discovery and should not be used by new
integrations. Account entitlements still control what Google actually routes.

Both model discovery routes include explicit capabilities for streaming, stateful
conversation, persistent system instructions, image/document input, low/high
thinking tiers, and account-dependent Deep Research on the currently verified Pro
path. In a stateful conversation
the model and thinking tier are fixed at creation; per-turn changes return
`409 invalid_conversation_state`.

## Design and safety decisions

- Cookies are loaded only from an explicit file or environment variable. The tool
  does not scrape Chrome's cookie database. The optional companion observes only
  the cookie header on outgoing Gemini Web requests after a one-time user-approved
  installation.
- The companion has host access only to Gemini Web and the loopback server. Cookie
  updates require a separate random pairing token; the public API key cannot update
  browser authentication.
- JSON and Netscape cookie exports are filtered to Google domains.
- Cookies, prompts, request bodies, XSRF tokens, and authorization headers are not
  logged.
- Generation POSTs are never automatically replayed after a timeout.
- Deep Research registration submits the upstream start confirmation once. If its
  response is interrupted, the returned resource becomes `state_uncertain` and
  polling reconciles it without replaying the start.
- Only one turn may be in flight per conversation. A concurrent turn returns
  `409 conversation_busy`.
- A partial or cancelled stateful stream keeps the last confirmed state but marks
  the conversation `state_uncertain`; delete it before continuing. The wrapper
  never guesses or replays the message.
- Uploads accept only multipart bytes supplied by the local caller. Content is
  sniffed and bounded; the server performs no remote URL fetch.
- Upstream concurrency defaults to one to reduce accidental throttling.
- The server binds to localhost and exposes no CORS wildcard.
- Exact token usage is not available from this private response, so `usage` is
  returned as `null` rather than fabricated.
- Mutable response snapshots use a short holdback before being emitted as SSE,
  reducing corruption when Gemini rewrites the end of a partial answer.

## Current limitations

- The dedicated `/v1/conversations` API supports PNG, JPEG, WebP, PDF, UTF-8 text,
  Markdown, and DOCX original uploads. Audio, video, remote URLs, function calling,
  and structured-output guarantees are not supported.
- Legacy `/v1/chat/completions` and Gemini-shaped compatibility routes remain
  text-only and one-shot. Use `/v1/files` plus `/v1/conversations` for multimodal,
  stateful product work.
- Account challenges, quotas, safety decisions, and Chrome sign-in state are
  controlled by Google. The companion can follow normal cookie rotations, but it
  cannot bypass a sign-out or account challenge.
- Deep Research currently exposes Google Search only. Its availability, runtime,
  source citations, and quota are controlled by the signed-in Gemini account.
- A Gemini Web rollout can change array positions or the stream frame. When that
  happens, the adapter raises a protocol error and the mapping in `protocol.py`
  needs to be re-verified against the latest frontend bundle.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The unit suite is offline: it uses redacted synthetic `wrb.fr` frames and never
contacts Gemini or reads your cookie file.

The opt-in live suite lives outside `tests/` and is never run by that command:

```bash
GEMINI_WEB_RUN_LIVE=1 .venv/bin/python -m unittest discover -s live_tests -v
```

## Research references

- [NotebookLM MCP CLI](https://github.com/jacob-bd/notebooklm-mcp-cli), the
  architectural starting point for wrapping a private Google web transport.
- [gemini-web2api](https://github.com/Sophomoresty/gemini-web2api), used as an
  independent cross-check of the current StreamGenerate request positions.
