# Unified Postman collection

Import these two files into Postman:

1. `Google Unofficial APIs.postman_collection.json`
2. `Google Unofficial APIs Local.postman_environment.json`

Select **Google Unofficial APIs Local**, then start the services in separate
terminals:

```bash
cd gemini
.venv/bin/gemini-webapi serve
```

```bash
cd news
.venv/bin/news-webapi serve
```

```bash
cd scholar
.venv/bin/scholar-webapi serve
```

The environment defaults to:

- Gemini: `http://127.0.0.1:8787`
- News: `http://127.0.0.1:8797`
- Scholar: `http://127.0.0.1:8807`

Set `local_api_key` to `GEMINI_WEB_LOCAL_API_KEY` and `apiKey` to
`NEWS_WEB_LOCAL_API_KEY` when those protections are enabled. Set
`scholarApiKey` to `SCHOLAR_WEB_LOCAL_API_KEY`. All three values are
marked secret in Postman.

Run **Gemini API > Files > Upload File** before the stateful file workflow, and
run **News API > Feeds > Top stories** before article-resolution requests, and
run **Scholar API > Papers > Search** before Scholar relationship or citation
requests. Their test scripts save returned resource IDs into the selected
environment.

The combined artifacts are generated from the independently tested collections:

```bash
.venv/bin/python postman/build_combined_collection.py
.venv/bin/python postman/build_combined_collection.py --check
```

No Google cookie, XSRF token, Chrome pairing token, or upstream private resource
identifier is stored in these files.
