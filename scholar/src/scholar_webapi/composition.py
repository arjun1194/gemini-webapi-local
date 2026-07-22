"""Runtime composition for Scholar delivery adapters."""

from __future__ import annotations

from .chrome_transport import ChromeScholarTransport
from .client import ScholarClient
from .config import Settings
from .transport import GoogleScholarTransport


def build_client(settings: Settings | None = None) -> ScholarClient:
    configured = settings or Settings.from_env()
    if configured.transport == "chrome":
        transport = ChromeScholarTransport(configured)
    else:
        transport = GoogleScholarTransport(configured)
    return ScholarClient(configured, transport=transport)
