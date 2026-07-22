# Google Scholar adapter integration context

Use ScholarClient as the authoritative application boundary. The CLI,
localhost HTTP server, and MCP server are delivery adapters over that same
client; do not parse Scholar HTML in consumers.

## Supported public use cases

- advanced paper search by all words, exact phrase, any/excluded words, author,
  publication, year range, title-only scope, patent/citation inclusion, and
  relevance/date sort;
- bounded pagination and small batch search;
- exact result lookup;
- cited-by, related-paper, and all-version traversal;
- public author profiles with identity, homepage, interests, metrics,
  citations per year, coauthors, and paginated publications;
- public profile-publication detail with bibliographic fields, abstract text,
  merged cluster IDs, and yearly citation counts;
- formatted MLA, APA, Chicago, Harvard, and Vancouver citations;
- signed BibTeX, EndNote, RefMan, and RefWorks exports.

## Identity rules

Scholar exposes two paper identifiers with different jobs:

- paper.id is the short, URL-safe result ID from data-cid. Use it for paper
  lookup, related papers, and citation formatting/export.
- paper.cluster_id is a numeric work cluster. Use it for cited-by and version
  traversal.

Profile publication IDs look like AUTHOR_ID:ARTICLE_KEY. Call
profile_article(author_id, article_key) with either the full value or only the
article key.

Do not derive one identifier from the other. Preserve both exactly as returned.

## Upstream boundary

protocol.py owns direct-HTTP HTML parsing. The optional Chrome extension owns
DOM normalization inside the browser; chrome_payload.py validates that bounded
metadata before it enters system-owned models. transport.py and
chrome_transport.py are replaceable transport implementations selected only at
composition. All other modules use system-owned models.

Only these upstream requests are permitted:

- https://scholar.google.com/scholar
- https://scholar.google.com/citations
- signed citation-export URLs at
  https://scholar.googleusercontent.com/scholar.{bib,enw,ris,rfw}

The adapter returns publisher and repository access links but never follows
them. It does not download PDFs, scrape publisher pages, bypass paywalls, or
export browser cookies. In Chrome mode, cookies and verification state remain
inside a dedicated Scholar tab and are never included in loopback messages.

## Expected exceptional states

- HumanVerificationRequiredError: Scholar served a CAPTCHA or
  unusual-traffic page. Stop. In Chrome mode the dedicated tab is focused so
  the user can complete it manually, then the caller must explicitly retry.
  The adapter never automates or replays the challenge.
- AuthenticationRequiredError: a surface, currently possible for author
  search, redirected to Google sign-in. Public profile reads by known ID remain
  separate.
- RateLimitError: respect retry_after_seconds if provided and reduce call
  volume.
- ProtocolError: Scholar HTML changed. Update protocol.py for direct HTTP and
  chrome-extension/content.js for Chrome, plus their contract fixtures, unless
  the domain contract itself changed.

Never turn these states into an empty result list.

## Pagination and request budgets

Paper pages support start=0..990 and page_size=1..20. Scholar itself limits one
query to at most 1,000 visible results. Profiles support page_size up to 100.
Batch search is deliberately capped at three requests by default and five at
the hard configuration ceiling.

Default outbound pacing is six requests per minute with a 15-minute metadata
cache. Citation exports are cached for one day. Keep application-level
concurrency low; the transport serializes request slots within one process.

## Delivery choices

- Python: import ScholarClient.
- Local HTTP: start scholar-webapi serve and use /openapi.json.
- MCP: register google-scholar-mcp; all tools are declared read-only.

Set SCHOLAR_WEB_TRANSPORT=chrome only for the MCP/desktop composition that has
the paired Scholar-only Chrome extension. The loopback bridge requires a random
SCHOLAR_CHROME_BRIDGE_TOKEN, chrome-extension origin validation, and one active
request. Never add cookie extraction or broaden extension host permissions.

The localhost server accepts an optional SCHOLAR_WEB_LOCAL_API_KEY as either a
Bearer token or x-api-key. It rejects non-loopback binds.

## Validation

Run the deterministic suite from scholar/:

~~~bash
PYTHONPATH=src python -m unittest discover -s tests -v
~~~

Opt-in live validation:

~~~bash
SCHOLAR_WEB_RUN_LIVE=1 PYTHONPATH=src \
  python live_tests/test_live_public_api.py
~~~

The live test performs only a bounded paper search and one citation-dialog
request. It does not print paper titles, citation text, or response HTML.
