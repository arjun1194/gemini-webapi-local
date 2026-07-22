# Google Scholar Web API Local

An unofficial, personal-use adapter for the public research surfaces of
[scholar.google.com](https://scholar.google.com/). It provides:

- a typed Python client;
- a localhost JSON API with an OpenAPI 3.1 document;
- a read-only stdio MCP server for ChatGPT/Codex;
- advanced paper search by words, exact phrase, exclusions, author,
  publication, year range, title scope, patents/citations, and sort order;
- normalized paper metadata, snippets, author-profile references, access links,
  citation counts, result IDs, and work-cluster IDs;
- cited-by, related-paper, version, and exact-paper traversal;
- public author profiles with metrics, citation histories, interests,
  coauthors, and paginated publications;
- full public profile-publication details and citation histories;
- MLA, APA, Chicago, Harvard, and Vancouver citation text;
- BibTeX, EndNote, RefMan, and RefWorks exports;
- bounded batch search, TTL caching, strict request spacing, bounded retries,
  response-size limits, and explicit challenge/sign-in errors; and
- a CLI, Postman collection, examples, fixtures, and opt-in live contract test.

> **Important:** This is not a Google product or a supported Google Scholar
> API. Google Scholar explicitly does not provide bulk record access and asks
> automated software to respect its robots policy. Use this adapter only for
> your own low-volume research, follow Google's terms, and do not resell,
> republish, or bulk-harvest results.

## Deliberate account and content boundary

The direct transport reads public paper results and profiles without browser
cookies. The optional Chrome transport reuses a dedicated Scholar tab but never
exports its cookies or account state. Neither mode implements My Library,
labels, alerts, following, private profiles, or profile mutations. Author search
is exposed because it is a public Scholar surface, but current Scholar behavior
may redirect it to Google sign-in; that becomes an explicit
upstream_authentication_required error.

The adapter returns publisher, repository, PDF, HTML, library, and cached-access
links shown by Scholar. It never follows those links, downloads a paper, reads a
publisher page, bypasses a paywall, or extracts full text.

CAPTCHA and unusual-traffic pages become human_verification_required. The
adapter never solves or bypasses them and does not retry a challenge
automatically. An optional Chrome transport can open the challenge in a
dedicated tab for the user to solve manually, with an explicit tool retry
afterward.

## Architecture

~~~mermaid
flowchart LR
    A["Python SDK / CLI / local HTTP / MCP"] --> B["Scholar use cases"]
    B --> C["Owned paper, author, citation models"]
    B --> D["Owned transport contract"]
    D --> E["Direct HTTP adapter"]
    D --> J["Authenticated Chrome bridge"]
    E --> F["Scholar HTML codec"]
    J --> K["Scholar-only DOM normalizer"]
    E --> G["Public paper and profile pages"]
    K --> G
    F --> H["Signed citation export links"]
    K --> H
    H --> I["BibTeX / EndNote / RefMan / RefWorks text"]
~~~

Google CSS classes, positional result attributes, query parameters, challenge
detection, and citation-export URLs are isolated in protocol.py for direct HTTP
and chrome-extension/content.js for Chrome. chrome_payload.py validates the
normalized browser message before it becomes an owned model. Stable models and
delivery layers do not depend on Scholar HTML or the browser.

## Setup

Requires Python 3.11 or newer and has no third-party runtime dependencies:

~~~bash
cd scholar
python3 -m venv .venv
.venv/bin/python -m pip install -e .
~~~

Optionally copy .env.example values into your environment. Validate one
low-volume live search without printing paper metadata:

~~~bash
.venv/bin/scholar-webapi doctor
~~~

## Python SDK

~~~python
from scholar_webapi import ScholarClient

client = ScholarClient()

page = client.search(
    "retrieval augmented generation",
    exact_phrase="large language model",
    any_words=("evaluation", "benchmark"),
    exclude_words=("marketing",),
    authors=("A Researcher",),
    publication="Transactions on Machine Learning Research",
    year_from=2022,
    scope="title",
    sort="relevance",
    include_patents=False,
    include_citations=True,
    page_size=10,
)

paper = page.items[0]
print(paper.title, paper.year, paper.cited_by_count)

related = client.related(paper.id)
citation = client.citation(paper.id, position=paper.position)
bibtex = client.export_citation(
    paper.id,
    "bibtex",
    position=paper.position,
)

if paper.cluster_id:
    citing = client.cited_by(paper.cluster_id)
    versions = client.versions(paper.cluster_id)

for author in paper.authors:
    if author.profile_id:
        profile = client.author_profile(author.profile_id)
        break
~~~

The complete workflow is in examples/research_workflow.py.

## Paper identifiers

Scholar exposes two identifiers and they are not interchangeable:

| Field | Shape | Use |
| --- | --- | --- |
| paper.id | URL-safe short string | exact lookup, related papers, formatted citations, exports |
| paper.cluster_id | decimal string | cited-by results and all versions |

Preserve both exactly. paper.position is the zero-based position on its source
result page; pass it when requesting the citation dialog.

## Local HTTP API

Start the server:

~~~bash
export SCHOLAR_WEB_LOCAL_API_KEY='choose-a-long-random-local-secret'
.venv/bin/scholar-webapi serve
~~~

It listens on http://127.0.0.1:8807 and rejects non-loopback binds. Send the
local key as Authorization: Bearer or x-api-key. /health and /openapi.json
intentionally remain available to local processes without the key.

~~~bash
curl 'http://127.0.0.1:8807/v1/search?q=large%20language%20models&year_from=2023&page_size=10' \
  -H "Authorization: Bearer $SCHOLAR_WEB_LOCAL_API_KEY"
~~~

### Endpoints

| Method | Route | Purpose |
| --- | --- | --- |
| GET | /health | Local health; no Scholar request |
| GET | /openapi.json | OpenAPI 3.1 document |
| GET | /v1/capabilities | Supported and deliberately unsupported features |
| GET | /v1/search | Advanced paper search |
| POST | /v1/search:batch | Small bounded list of independent searches |
| GET | /v1/papers/{paper_id} | Exact result-ID lookup |
| GET | /v1/papers/{cluster_id}/citations | Papers citing a cluster |
| GET | /v1/papers/{paper_id}/related | Related papers |
| GET | /v1/papers/{cluster_id}/versions | All versions in a cluster |
| GET | /v1/papers/{paper_id}/citation | Formatted citations and signed export links |
| GET | /v1/papers/{paper_id}/citation/export?format=bibtex | Citation export text |
| GET | /v1/authors:search?q=... | Public profile search; sign-in may be required upstream |
| GET | /v1/authors/{author_id} | Public profile, metrics, and publications |
| GET | /v1/authors/{author_id}/articles/{article_id} | Full profile-publication detail |

Repeated any, exclude, and author query parameters are supported. Paper pages
accept start=0..990 and page_size=1..20. Profile pages accept page_size=1..100
and sort=citations|year|title.

Batch body:

~~~json
{
  "requests": [
    {"query": "retrieval augmented generation", "year_from": 2024},
    {"query": "vision language model", "scope": "title", "sort": "date"}
  ]
}
~~~

## ChatGPT / Codex MCP

Install the project and register the stdio server:

~~~bash
codex mcp add google-scholar -- /absolute/path/to/scholar/.venv/bin/google-scholar-mcp
codex mcp get google-scholar --json
~~~

Restart ChatGPT after registration if its tool list is not refreshed
automatically. The MCP exposes 11 read-only tools covering paper search,
relationships, profiles, publication detail, formatted citations, and exports.

### Chrome-backed human verification

For personal Claude/ChatGPT desktop use, set SCHOLAR_WEB_TRANSPORT=chrome and
load chrome-extension as an unpacked Chrome extension. Pair the MCP and
extension with the same random SCHOLAR_CHROME_BRIDGE_TOKEN of at least 32
characters. The local bridge listens only on 127.0.0.1, validates the
chrome-extension origin and bearer token, permits one active job, and caps
result payloads at 1 MiB.

Chrome owns top-level Scholar navigation and the existing browser session. The
content script runs only on https://scholar.google.com/* and normalizes the
visible page into public paper/profile/citation metadata before sending it over
loopback. Cookies, raw HTML, account UI, local storage, and CAPTCHA tokens never
leave Chrome. Signed citation exports are fetched only from
https://scholar.googleusercontent.com/scholar.{bib,enw,ris,rfw}.

If Scholar presents a CAPTCHA, the extension focuses its dedicated tab. The
user completes it manually, returns to the AI client, and explicitly retries
the failed tool call. There is no automatic challenge replay, solver, proxy
rotation, or cookie export.

## Caching, limits, and privacy

- Metadata and citation dialogs are cached for 15 minutes by default.
- Signed citation export content is cached for 24 hours.
- Outbound requests are serialized at six per minute by default and cannot be
  configured above ten per minute.
- Batch search defaults to at most three requests and has a hard ceiling of
  five.
- Search follows Scholar's visible 1,000-result ceiling.
- Network responses are capped at 5 MiB.
- Only transient 5xx responses receive one bounded retry. 429, sign-in, and
  CAPTCHA states are not blindly retried.
- Redirects are limited to Scholar and signed Scholar citation-export hosts.
- No cookies, response HTML, search terms, paper titles, citation text, or API
  keys enter server logs. Chrome mode transmits only normalized metadata and
  citation-export text to the local MCP process.

See .env.example for every runtime setting.

## CLI

~~~bash
.venv/bin/scholar-webapi search 'large language models' --year-from 2023
.venv/bin/scholar-webapi paper 'PaperResultId'
.venv/bin/scholar-webapi cited-by '1234567890123456789'
.venv/bin/scholar-webapi related 'PaperResultId'
.venv/bin/scholar-webapi versions '1234567890123456789'
.venv/bin/scholar-webapi citation 'PaperResultId'
.venv/bin/scholar-webapi export 'PaperResultId' bibtex
.venv/bin/scholar-webapi authors 'researcher name'
.venv/bin/scholar-webapi author 'AuthorProfileId'
.venv/bin/scholar-webapi profile-article 'AuthorProfileId' 'ArticleKey'
~~~

Data commands emit JSON to stdout. Errors go to stderr with a non-zero exit
code.

## Validation

Deterministic offline contract suite:

~~~bash
PYTHONPATH=src python -m unittest discover -s tests -v
~~~

Opt-in live contract suite:

~~~bash
SCHOLAR_WEB_RUN_LIVE=1 PYTHONPATH=src \
  python live_tests/test_live_public_api.py
~~~

The normal suite performs no network access. The live suite performs one
bounded search plus one citation-dialog request and does not print result
content.

Postman artifacts are under postman/; integration details for another developer
or AI agent are in docs/AI_INTEGRATION_CONTEXT.md.
