"""Typed public API for the local Google Scholar adapter."""

from .client import ScholarClient
from .config import Settings
from .errors import (
    AuthenticationRequiredError,
    ConfigurationError,
    HumanVerificationRequiredError,
    ProtocolError,
    RateLimitError,
    ScholarWebError,
    UpstreamError,
    ValidationError,
)
from .models import (
    AuthorProfile,
    AuthorSearchPage,
    CitationBundle,
    CitationExport,
    CitationFormat,
    ProfileArticle,
    ScholarPaper,
    ScholarSearchPage,
    SearchRequest,
    SearchScope,
    SearchSort,
)

__all__ = [
    "AuthenticationRequiredError",
    "AuthorProfile",
    "AuthorSearchPage",
    "CitationBundle",
    "CitationExport",
    "CitationFormat",
    "ConfigurationError",
    "HumanVerificationRequiredError",
    "ProfileArticle",
    "ProtocolError",
    "RateLimitError",
    "ScholarClient",
    "ScholarPaper",
    "ScholarSearchPage",
    "ScholarWebError",
    "SearchRequest",
    "SearchScope",
    "SearchSort",
    "Settings",
    "UpstreamError",
    "ValidationError",
]
