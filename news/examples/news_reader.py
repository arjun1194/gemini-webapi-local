"""End-to-end public Google News workflow with no account session."""

from news_webapi import NewsClient, Topic


def main() -> None:
    client = NewsClient()

    print("Technology")
    technology = client.topic(Topic.TECHNOLOGY, limit=5)
    for item in technology.items:
        source = item.publisher.name if item.publisher else "Unknown publisher"
        print(f"- {item.title} ({source})")

    print("\nAI in the last day")
    results = client.search(
        "artificial intelligence",
        when="1d",
        limit=5,
        sort="published_at",
    )
    for item in results.items:
        print(f"- {item.title}")
        print(f"  Google News: {item.google_url}")
        if item.story_id:
            print(f"  Full coverage ID: {item.story_id}")

    if results.items:
        resolved = client.resolve_article(results.items[0].google_url)
        print(f"\nFirst publisher URL: {resolved.publisher_url}")


if __name__ == "__main__":
    main()
