# Integration context: Google News Web API Local

Use this document when integrating another local application with the News
adapter. It is intentionally secret-free.

## Runtime contract

- Base URL: `http://127.0.0.1:8797` by default.
- Authentication: optional local key via `Authorization: Bearer <key>` or
  `x-api-key: <key>`.
- Discovery: `GET /openapi.json`, `GET /v1/capabilities`, and `GET /v1/topics`.
- Content type: JSON for the local API; RSS/XML and private RPC frames do not
  cross this boundary.
- Pagination: `limit` is 1–100 and `offset` is 0–99. Google News RSS exposes a
  bounded current result window, not an upstream cursor.
- Cache: each response reports `cached`; `fetched_at` records the original fetch.
- Timestamps: UTC RFC 3339 strings or `null` if Google omitted/malformed a date.

## Recommended workflow

1. Read `/v1/capabilities` once at startup.
2. Use top stories, a named topic, publication, local, or search endpoints.
3. Render `title`, `publisher.name`, and `published_at`; retain `google_url` as
   the canonical aggregator link.
4. Show `related` as alternative headlines/perspectives for the same cluster.
5. Fetch `/v1/stories/{story_id}` only when the user asks for full coverage.
6. Resolve a publisher URL only when the user is about to open it. Prefer the
   batch route for multiple visible results and keep batches small.
7. Open publisher URLs in the user's browser. Do not ask this service for article
   text; it intentionally never downloads publisher pages.

## Feed response shape

```json
{
  "object": "news.feed",
  "kind": "search",
  "title": "\"AI\" - Google News",
  "google_url": "https://news.google.com/rss/search?...",
  "language": "en-US",
  "last_built_at": "2026-07-17T17:05:57Z",
  "fetched_at": "2026-07-17T17:06:02Z",
  "cached": false,
  "data": [
    {
      "id": "opaque-google-id",
      "object": "news.article",
      "title": "Headline",
      "google_url": "https://news.google.com/rss/articles/...",
      "resolved_url": null,
      "published_at": "2026-07-17T15:23:58Z",
      "publisher": {"name": "Publisher", "url": "https://publisher.example"},
      "summary": null,
      "image_url": null,
      "story_id": "opaque-story-id",
      "story_url": "https://news.google.com/stories/...",
      "related": []
    }
  ],
  "pagination": {
    "total": 100,
    "limit": 10,
    "offset": 0,
    "has_more": true
  }
}
```

`summary` is conservative. Google News descriptions often encode a cluster list,
not article prose, so the adapter does not mislabel that list as a summary.

## Search fields

- Required: `q`.
- Date: one of `when` or the `after`/`before` pair.
- Exact phrase: `exact_phrase`.
- Repeated values: `any`, `exclude`, `source`, `site`, `exclude_site`.
- Geographic refinement: `location`.
- Ordering: `feed` preserves Google's order; `published_at` sorts the fetched
  window locally, newest first.

The server validates and escapes structured operators. `q` remains an advanced
Google News query, so a caller may intentionally provide native operators in it.

## Errors

Errors use a stable envelope:

```json
{
  "error": {
    "message": "human-readable safe message",
    "type": "invalid_request_error",
    "code": "invalid_request_error"
  }
}
```

- `400`: invalid local input.
- `401`: missing/incorrect local API key.
- `404`: route/resource missing or upstream 404.
- `429`: Google News rate limited the adapter; `Retry-After` may be present.
- `502`: network, upstream protocol, XML, or URL-resolution failure.
- `500`: unexpected local bug; response details are intentionally generic.

Do not blindly retry `400`, `401`, or protocol errors. Respect `Retry-After` for
`429`; otherwise use bounded backoff for transient `502` responses.

## Unsupported operations

The service does not expose For you, following, saved stories/searches, alerts,
notifications, account preferences, News Showcase entitlements, publisher
article extraction, paywall bypass, or write operations. Do not simulate these by
adding browser cookies to requests. Any future signed-in integration requires a
separate, explicit consent and security design.
