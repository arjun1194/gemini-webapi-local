# Google News Web API Local

An unofficial, personal-use adapter for the public surfaces of
[`news.google.com`](https://news.google.com/). It provides:

- a typed Python client;
- a localhost JSON API with an OpenAPI document;
- top stories and all eight named topic feeds;
- keyword, exact-phrase, any-term, exclusion, source, domain, location, and date filters;
- publication feeds by name, domain, or opaque Google News publication ID;
- local news, opaque custom topics, and full-coverage story clusters;
- normalized publishers, related perspectives, timestamps, images, and story IDs;
- bounded batch search and batch article resolution;
- optional Google News wrapper-to-publisher URL resolution;
- in-memory TTL caching, client-side rate limiting, bounded retries, and response-size limits; and
- a CLI, Postman collection, integration handoff, and opt-in live contract test.
- a read-only stdio MCP server for ChatGPT/Codex with the complete public News tool surface.

> **Important:** This is not a Google product or supported Google API. The RSS
> feed identifies itself as personal, non-commercial feed-reader output. Use it
> only for your own low-volume reading and integrations, follow Google's terms,
> and do not resell, republish, or bulk-harvest results. Private protocols can
> change without notice.

## Deliberate account boundary

This adapter is feature-complete for the public Google News feed surface. It does
not read browser cookies, impersonate a signed-in account, or mutate Google News.
Consequently, personalized **For you**, Following, saved stories/searches,
notifications, and account preferences are reported as unsupported by
`GET /v1/capabilities`.

Publisher content is also outside the boundary. URL resolution asks Google News
for the destination URL but never downloads the publisher page, bypasses a
paywall, or extracts article text.

## Architecture

```mermaid
flowchart LR
    A["Python SDK / CLI / local HTTP client"] --> B["News use cases"]
    B --> C["Owned query and feed models"]
    B --> D["Bounded cached transport"]
    D --> E["RSS codec"]
    D --> F["Fbv4je URL-resolution codec"]
    E --> G["Public Google News feeds"]
    F --> H["Google News wrapper page + batchexecute"]
    H --> I["Publisher URL only"]
```

Google XML, HTML attributes, anti-XSSI framing, and positional RPC payloads are
isolated in `src/news_webapi/protocol.py`. Stable models and use cases do not
depend on those wire formats. The transport is the only component allowed to
access the network, and it only targets `https://news.google.com`.

## Setup

Requires Python 3.11 or newer and no third-party runtime dependencies.

```bash
cd news
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

Choose a Google News language/country/edition through environment variables. The
defaults are `en-US`, `US`, and `US:en`:

```bash
export NEWS_WEB_LANGUAGE=en-IN
export NEWS_WEB_COUNTRY=IN
export NEWS_WEB_EDITION=IN:en
```

Validate the live public feed without printing headlines:

```bash
.venv/bin/news-webapi doctor
```

## ChatGPT / Codex MCP

Install the project, then register the stdio server:

```bash
codex mcp add google-news -- /absolute/path/to/news/.venv/bin/google-news-mcp
codex mcp get google-news --json
```

Restart ChatGPT after registration if the tool list is not refreshed automatically. The MCP exposes
read-only tools for top stories, advanced and batch search, named/custom topics, publications,
local news, full coverage, and single/batch publisher URL resolution. Locale settings are inherited
from the `NEWS_WEB_LANGUAGE`, `NEWS_WEB_COUNTRY`, and `NEWS_WEB_EDITION` environment variables.

## Python SDK

```python
from news_webapi import NewsClient, Topic

client = NewsClient()

top = client.top_stories(limit=10)
for item in top.items:
    print(item.title, item.publisher.name if item.publisher else "Unknown")

technology = client.topic(Topic.TECHNOLOGY, limit=10)

results = client.search(
    "artificial intelligence",
    exact_phrase="model safety",
    any_terms=("OpenAI", "Google DeepMind"),
    exclude_terms=("rumor",),
    sources=("BBC News",),
    sites=("reuters.com",),
    exclude_sites=("example.invalid",),
    location="New Delhi",
    when="7d",
    limit=20,
    sort="published_at",
)

publisher = client.publication("BBC News", by="name", limit=10)
domain = client.publication("reuters.com", by="domain", limit=10)
local = client.local("Bengaluru", query="technology", limit=10)

item = results.items[0]
direct = client.resolve_article(item.google_url)
print(direct.publisher_url)

if item.story_id:
    perspectives = client.full_coverage(item.story_id, limit=20)
```

Relative `when` values use a positive integer plus `h`, `d`, `m`, or `y`, such as
`1h`, `24h`, `7d`, `1m`, and `1y`. Absolute `after` and `before` values use
`YYYY-MM-DD`; relative and absolute ranges cannot be mixed.

Opaque topic, publication, and story IDs can be taken from Google News URLs or
the normalized `story_id` field:

```python
custom = client.custom_topic("CAAq...", limit=20)
publication = client.publication_by_id("CAAq...", limit=20)
coverage = client.full_coverage("CAAq...", limit=20)
```

## Local HTTP API

Start the server:

```bash
export NEWS_WEB_LOCAL_API_KEY='choose-a-long-random-local-secret'
.venv/bin/news-webapi serve
```

It listens on `http://127.0.0.1:8797` and rejects non-loopback binds. If an API
key is configured, send it as `Authorization: Bearer ...` or `x-api-key: ...`.
`/health` and `/openapi.json` intentionally remain non-sensitive and public to
local processes.

```bash
curl 'http://127.0.0.1:8797/v1/search?q=artificial%20intelligence&when=24h&limit=10' \
  -H "Authorization: Bearer $NEWS_WEB_LOCAL_API_KEY"
```

### Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Local health; does not call Google |
| `GET` | `/openapi.json` | OpenAPI 3.1 document |
| `GET` | `/v1/capabilities` | Supported and deliberately unsupported features |
| `GET` | `/v1/editions` | Active `hl`, `gl`, and `ceid` configuration |
| `GET` | `/v1/topics` | Named topic discovery |
| `GET` | `/v1/top-stories` | Edition top stories |
| `GET` | `/v1/search` | Advanced Google News search |
| `POST` | `/v1/search:batch` | Bounded independent search list |
| `GET` | `/v1/topics/{topic}` | Named topic feed |
| `GET` | `/v1/custom-topics/{topic_id}` | Opaque custom topic feed |
| `GET` | `/v1/publications?name=...` | Publication by exact source name |
| `GET` | `/v1/publications?domain=...` | Publication by domain |
| `GET` | `/v1/publications/{publication_id}` | Opaque publication feed |
| `GET` | `/v1/local?location=...` | Local news search |
| `GET` | `/v1/stories/{story_id}` | Full coverage and perspectives |
| `GET` | `/v1/articles/{article_id}/resolve` | One publisher URL resolution |
| `POST` | `/v1/articles:resolve` | Bounded publisher URL resolution list |

Feed endpoints accept `limit=1..100`, `offset=0..99`, `sort=feed|published_at`,
and `resolve_urls=true|false`. Resolution is opt-in because modern links require
two extra requests to Google News. Related perspectives remain available as
Google URLs and can be resolved explicitly in a batch.

Repeated search query parameters are supported for `any`, `exclude`, `source`,
`site`, and `exclude_site`:

```text
/v1/search?q=AI&source=BBC%20News&source=Reuters&exclude=rumor&when=7d
```

Batch request:

```json
{
  "requests": [
    {"query": "artificial intelligence", "when": "24h", "limit": 10},
    {"query": "climate policy", "sources": ["Reuters"], "limit": 10}
  ]
}
```

Resolution request:

```json
{
  "articles": [
    "https://news.google.com/rss/articles/CBMi...?oc=5",
    "CBMi..."
  ]
}
```

## Story model

One RSS item can represent a Google News cluster. The API returns its leading
article as the item, preserves the Google wrapper URL, adds the publisher and
timestamp, extracts the full-coverage `story_id`, and places alternative
headlines under `related`. This avoids flattening perspectives into unrelated
results while retaining feed order.

## Caching, retries, and privacy

- Identical feeds are cached in memory for 5 minutes by default.
- Publisher URL resolutions are cached for 24 hours.
- Network responses are capped at 5 MiB before XML or HTML parsing.
- XML declarations that can define entities or doctypes are rejected.
- Public reads use a client-side request budget of 30 requests per minute.
- Transient `429` and `5xx` responses use bounded exponential backoff.
- Search terms are excluded from server logs because only the URL path is logged.
- No cookies, authorization headers, headlines, or response bodies enter logs.
- The resolver only fetches Google News pages; returned publisher URLs are never
  followed by this package.

Important environment variables are documented in `.env.example`. Additional
controls include `NEWS_WEB_TIMEOUT_SECONDS`, `NEWS_WEB_CACHE_TTL_SECONDS`,
`NEWS_WEB_RESOLUTION_CACHE_TTL_SECONDS`, `NEWS_WEB_REQUESTS_PER_MINUTE`,
`NEWS_WEB_RETRY_ATTEMPTS`, `NEWS_WEB_RETRY_BACKOFF_SECONDS`,
`NEWS_WEB_MAX_RESPONSE_BYTES`, `NEWS_WEB_MAX_BATCH_SIZE`, and `NEWS_WEB_PROXY`.

## CLI

```bash
.venv/bin/news-webapi top --limit 10
.venv/bin/news-webapi search 'artificial intelligence' --when 24h --limit 10
.venv/bin/news-webapi topic TECHNOLOGY --limit 10
.venv/bin/news-webapi publication 'BBC News' --by name --limit 10
.venv/bin/news-webapi local Bengaluru --query technology --limit 10
.venv/bin/news-webapi story 'CAAq...' --limit 20
.venv/bin/news-webapi resolve 'https://news.google.com/rss/articles/CBMi...?oc=5'
```

All data commands emit JSON to stdout. Errors go to stderr with a non-zero exit
code.

## Postman and integration handoff

Import both files and choose the **Google News Web API Local** environment:

- `postman/Google News Web API Local.postman_collection.json`
- `postman/Google News Web API Local.postman_environment.json`

For another developer or AI agent, use
[`docs/AI_INTEGRATION_CONTEXT.md`](docs/AI_INTEGRATION_CONTEXT.md). A complete
Python workflow is in [`examples/news_reader.py`](examples/news_reader.py).

## Validation

Offline contract suite:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Opt-in live contract suite:

```bash
NEWS_WEB_RUN_LIVE=1 PYTHONPATH=src python live_tests/test_live_public_api.py
```

The live suite calls current public Google News endpoints. The normal test suite
uses local fixtures and performs no network access.
