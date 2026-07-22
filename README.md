# Google Unofficial APIs

Personal-use, localhost-only adapters for Google web products that do not expose
the required functionality through a supported public API.

| Adapter | Package | Upstream | Status |
| --- | --- | --- | --- |
| [Gemini Web API](gemini/README.md) | `gemini-webapi-local` | `gemini.google.com` | Stateful chat, files, thinking, and Deep Research |
| [Google News API](news/README.md) | `google-news-webapi-local` | `news.google.com` | Public feeds, search, topics, publications, full coverage, and URL resolution |
| [Google Scholar API](scholar/README.md) | `google-scholar-webapi-local` | `scholar.google.com` | Papers, citation graph traversal, public profiles, metrics, and citation exports |

Each adapter folder has its own README, tests, CLI, and localhost HTTP server.
Install and run commands from the adapter folder so its local configuration and
ignored secrets remain isolated. Gemini additionally maintains
[repository-owned Java, Kotlin, Swift, JavaScript/TypeScript, and Python API
clients](gemini/clients/README.md) for its complete public HTTP surface.

## Postman

To test all adapters from one Postman workspace, import:

- [`postman/Google Unofficial APIs.postman_collection.json`](postman/Google%20Unofficial%20APIs.postman_collection.json)
- [`postman/Google Unofficial APIs Local.postman_environment.json`](postman/Google%20Unofficial%20APIs%20Local.postman_environment.json)

Setup and workflow notes are in [`postman/README.md`](postman/README.md).

These are unofficial integrations. Private web protocols and feeds can change
without notice. Use them only with your own devices and accounts, follow the
upstream product terms, and do not resell or bulk-harvest the results.
