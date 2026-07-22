"""Unofficial, local-only Google News adapter."""

from .client import NewsClient
from .config import Settings
from .models import (
    ArticleReference,
    ArticleResolution,
    Edition,
    FeedKind,
    NewsFeed,
    NewsFeedPage,
    NewsItem,
    Publisher,
    SearchRequest,
    Topic,
)

__all__ = [
    "ArticleReference",
    "ArticleResolution",
    "Edition",
    "FeedKind",
    "NewsClient",
    "NewsFeed",
    "NewsFeedPage",
    "NewsItem",
    "Publisher",
    "SearchRequest",
    "Settings",
    "Topic",
]

__version__ = "0.1.0"
