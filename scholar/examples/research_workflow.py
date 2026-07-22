"""Small research-discovery workflow over the typed Scholar client."""

from scholar_webapi import ScholarClient


client = ScholarClient()

results = client.search(
    "retrieval augmented generation",
    exact_phrase="large language model",
    any_words=("evaluation", "benchmark"),
    exclude_words=("patent",),
    authors=("Ada Example",),
    year_from=2022,
    scope="anywhere",
    sort="relevance",
    include_patents=False,
    page_size=10,
)

for paper in results.items:
    print(paper.title, paper.year, paper.cited_by_count)
    for access in paper.access_links:
        print("  access:", access.label, access.url)

if results.items:
    paper = results.items[0]
    citations = client.citation(paper.id, position=paper.position)
    print(dict(citations.formatted).get("APA"))

    bibtex = client.export_citation(
        paper.id,
        "bibtex",
        position=paper.position,
    )
    print(bibtex.content)

    if paper.cluster_id:
        newer_work = client.cited_by(paper.cluster_id, page_size=10)
        print("citing papers:", len(newer_work.items))

    related = client.related(paper.id, page_size=10)
    print("related papers:", len(related.items))

for author in results.items[0].authors if results.items else ():
    if not author.profile_id:
        continue
    profile = client.author_profile(author.profile_id, page_size=20)
    print(profile.name, {metric.name: metric.all for metric in profile.metrics})
    break
