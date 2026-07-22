"""Isolated HTML codecs for public Google Scholar surfaces."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from html.parser import HTMLParser
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from .errors import (
    AuthenticationRequiredError,
    HumanVerificationRequiredError,
    ProtocolError,
)
from .models import (
    AccessLink,
    AuthorProfile,
    AuthorReference,
    AuthorSearchPage,
    AuthorSearchResult,
    CitationBundle,
    CitationFormat,
    CitationMetric,
    ProfileArticle,
    ProfilePublication,
    ResultKind,
    ScholarPaper,
    ScholarSearchPage,
    YearCount,
)


ORIGIN = "https://scholar.google.com"
_YEAR = re.compile(r"(?<!\d)(1[5-9]\d{2}|20\d{2})(?!\d)")
_COUNT = re.compile(r"([0-9][0-9,]*)")
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


def raise_for_access_page(document: bytes) -> None:
    """Normalize sign-in and CAPTCHA pages before surface-specific parsing."""

    source = document.decode("utf-8", errors="replace")
    lowered = source.lower()
    if (
        "unusual traffic" in lowered
        or "not a robot" in lowered
        or "/sorry/" in lowered
        or ("captcha" in lowered and "gs_captcha" in lowered)
    ):
        raise HumanVerificationRequiredError(
            "Google Scholar requires human verification; complete it manually in a browser"
        )
    sign_in_redirect = (
        "accounts.google.com/login" in lowered
        and (
            "<title>302 moved</title>" in lowered
            or (len(document) < 5_000 and "the document has moved" in lowered)
        )
    )
    if sign_in_redirect:
        raise AuthenticationRequiredError(
            "Google Scholar redirected this surface to Google sign-in"
        )


def parse_search_page(
    document: bytes,
    *,
    query: str,
    google_url: str,
    start: int,
    fetched_at: datetime | None = None,
) -> ScholarSearchPage:
    root, source = _document(document)
    result_nodes = [
        node
        for node in _all(root, tag="div", class_name="gs_r")
        if node.has_class("gs_or")
    ]
    items = tuple(_parse_search_result(node, index) for index, node in enumerate(result_nodes))
    if not items and "gs_res_ccl" not in source and "did not match" not in source.lower():
        raise ProtocolError("Google Scholar search page omitted its result container")
    estimated_total = _estimated_total(root)
    next_start = _next_start(root)
    return ScholarSearchPage(
        query=query,
        google_url=google_url,
        fetched_at=fetched_at or datetime.now(UTC),
        items=items,
        start=start,
        page_size=len(items),
        estimated_total=estimated_total,
        next_start=next_start,
    )


def parse_author_search_page(
    document: bytes,
    *,
    query: str,
    google_url: str,
    fetched_at: datetime | None = None,
) -> AuthorSearchPage:
    root, source = _document(document)
    cards = _all(root, tag="div", class_name="gs_ai_chpr")
    items = tuple(filter(None, (_parse_author_card(card) for card in cards)))
    if not items and "gsc_sa_ccl" not in source and "gs_ai_chpr" not in source:
        raise ProtocolError("Google Scholar author search omitted its result container")
    next_token = None
    for link in _all(root, tag="a"):
        query_values = _query(link.attrs.get("href"))
        if query_values.get("after_author"):
            next_token = query_values["after_author"][0]
    return AuthorSearchPage(
        query=query,
        google_url=google_url,
        fetched_at=fetched_at or datetime.now(UTC),
        items=items,
        next_token=next_token,
    )


def parse_author_profile(
    document: bytes,
    *,
    author_id: str,
    google_url: str,
    start: int,
    page_size: int,
    fetched_at: datetime | None = None,
) -> AuthorProfile:
    root, _ = _document(document)
    name_node = _first(root, element_id="gsc_prf_in")
    if name_node is None or not name_node.text():
        raise ProtocolError("Google Scholar profile omitted the author's name")
    lines = _all(root, tag="div", class_name="gsc_prf_il")
    affiliation = lines[0].text() if lines else None
    verification = _first(root, element_id="gsc_prf_ivh")
    verified_domain = _verified_domain(verification.text() if verification else "")
    homepage_url = None
    if verification:
        homepage = next(
            (
                link
                for link in _all(verification, tag="a")
                if urlsplit(link.attrs.get("href", "")).scheme in {"http", "https"}
            ),
            None,
        )
        if homepage:
            homepage_url = homepage.attrs.get("href")
    interests_node = _first(root, element_id="gsc_prf_int")
    interests = tuple(
        link.text()
        for link in _all(interests_node, tag="a") if link.text()
    ) if interests_node else ()
    image = _first(root, element_id="gsc_prf_pup-img")
    image_url = _absolute(image.attrs.get("src")) if image else None
    metrics = _profile_metrics(root)
    yearly = _year_counts(root, "gsc_g_t", "gsc_g_al")
    publications = tuple(
        filter(
            None,
            (
                _parse_profile_publication(row)
                for row in _all(
                    root,
                    tag="tr",
                    class_name="gsc_a_tr",
                )
            ),
        )
    )
    coauthors = _profile_coauthors(root)
    more = _first(root, element_id="gsc_bpf_more")
    has_more = bool(more and "disabled" not in more.attrs)
    return AuthorProfile(
        id=author_id,
        name=name_node.text(),
        profile_url=google_url,
        affiliation=affiliation,
        verified_email_domain=verified_domain,
        homepage_url=homepage_url,
        image_url=image_url,
        interests=interests,
        metrics=metrics,
        citations_per_year=yearly,
        publications=publications,
        coauthors=coauthors,
        start=start,
        page_size=page_size,
        has_more=has_more,
        fetched_at=fetched_at or datetime.now(UTC),
    )


def parse_profile_article(
    document: bytes,
    *,
    author_id: str,
    citation_id: str,
    google_url: str,
    fetched_at: datetime | None = None,
) -> ProfileArticle:
    root, _ = _document(document)
    title_node = _first(root, element_id="gsc_oci_title")
    if title_node is None or not title_node.text():
        raise ProtocolError("Google Scholar publication detail omitted its title")
    title_link = _first(title_node, tag="a")
    result_url = _absolute(title_link.attrs.get("href")) if title_link else None
    field_values: list[tuple[str, str]] = []
    description = None
    cited_by_count = None
    cited_by_url = None
    cluster_ids: tuple[str, ...] = ()
    for row in _all(root, tag="div", class_name="gs_scl"):
        field_node = _direct_child(row, "gsc_oci_field")
        value_node = _direct_child(row, "gsc_oci_value")
        if field_node is None or value_node is None:
            continue
        name = field_node.text()
        value = value_node.text()
        if name == "Description":
            description = value or None
            continue
        if name == "Total citations":
            cited_link = next(
                (
                    link
                    for link in _all(value_node, tag="a")
                    if _query(link.attrs.get("href")).get("cites")
                ),
                None,
            )
            if cited_link:
                cited_by_count = _first_int(cited_link.text())
                cited_by_url = _absolute(cited_link.attrs.get("href"))
                raw_clusters = _query(cited_link.attrs.get("href"))["cites"][0]
                cluster_ids = tuple(
                    item for item in raw_clusters.split(",") if item.isdigit()
                )
            continue
        if name != "Scholar articles" and value:
            field_values.append((name, value))
    access_links: list[AccessLink] = []
    access_box = _first(root, element_id="gsc_oci_title_gg")
    if access_box:
        for link in _all(access_box, tag="a"):
            url = _absolute(link.attrs.get("href"))
            if url:
                access_links.append(_access_link(link.text(), url))
    return ProfileArticle(
        id=citation_id,
        author_id=author_id,
        title=title_node.text(),
        detail_url=google_url,
        result_url=result_url,
        fields=tuple(field_values),
        description=description,
        cited_by_count=cited_by_count,
        cited_by_url=cited_by_url,
        cluster_ids=cluster_ids,
        citations_per_year=_year_counts(root, "gsc_oci_g_t", "gsc_oci_g_al"),
        access_links=tuple(access_links),
        fetched_at=fetched_at or datetime.now(UTC),
    )


def parse_citation_bundle(
    document: bytes,
    *,
    paper_id: str,
    fetched_at: datetime | None = None,
) -> CitationBundle:
    root, _ = _document(document)
    formatted: list[tuple[str, str]] = []
    for row in _all(root, tag="tr"):
        label = _first(row, tag="th", class_name="gs_cith")
        value = _first(row, tag="div", class_name="gs_citr")
        if label and value and label.text() and value.text():
            formatted.append((label.text(), value.text()))
    exports: list[tuple[CitationFormat, str]] = []
    labels = {
        "bibtex": CitationFormat.BIBTEX,
        "endnote": CitationFormat.ENDNOTE,
        "refman": CitationFormat.REFMAN,
        "refworks": CitationFormat.REFWORKS,
    }
    for link in _all(root, tag="a", class_name="gs_citi"):
        kind = labels.get(link.text().lower())
        url = _absolute(link.attrs.get("href"))
        if kind and url and urlsplit(url).hostname == "scholar.googleusercontent.com":
            exports.append((kind, url))
    if not formatted or not exports:
        raise ProtocolError("Google Scholar citation dialog omitted citation formats")
    return CitationBundle(
        paper_id=paper_id,
        formatted=tuple(formatted),
        export_links=tuple(exports),
        fetched_at=fetched_at or datetime.now(UTC),
    )


def _parse_search_result(node: "_Node", fallback_position: int) -> ScholarPaper:
    result_id = node.attrs.get("data-cid") or node.attrs.get("data-did")
    if not result_id:
        raise ProtocolError("Google Scholar result omitted its result identifier")
    title_node = _first(node, tag="h3", class_name="gs_rt")
    if title_node is None:
        raise ProtocolError("Google Scholar result omitted its title")
    title_link = _first(title_node, tag="a")
    title = title_link.text() if title_link else title_node.text()
    title = re.sub(r"^\[(?:CITATION|BOOK|PDF|HTML)\]\s*", "", title, flags=re.I)
    kind = ResultKind.ARTICLE if title_link else ResultKind.CITATION
    result_url = _absolute(title_link.attrs.get("href")) if title_link else None
    metadata = _first(node, tag="div", class_name="gs_a")
    metadata_text = metadata.text() if metadata else ""
    authors = _authors(metadata, metadata_text)
    publication_info = _publication_info(metadata_text)
    year_match = _YEAR.search(metadata_text)
    snippet_node = _first(node, tag="div", class_name="gs_rs")
    footer = next(
        (item for item in _all(node, tag="div", class_name="gs_fl") if item.has_class("gs_flb")),
        None,
    )
    cluster_id = None
    cited_by_count = None
    cited_by_url = None
    related_url = None
    versions_count = None
    versions_url = None
    cached_url = None
    if footer:
        for link in _all(footer, tag="a"):
            href = link.attrs.get("href")
            text = link.text()
            values = _query(href)
            if values.get("cites"):
                raw = values["cites"][0].split(",", 1)[0]
                if raw.isdigit():
                    cluster_id = cluster_id or raw
                cited_by_count = _first_int(text)
                cited_by_url = _absolute(href)
            elif values.get("cluster"):
                raw = values["cluster"][0]
                if raw.isdigit():
                    cluster_id = raw
                versions_count = _first_int(text)
                versions_url = _absolute(href)
            elif values.get("q", [""])[0].startswith("related:"):
                related_url = _absolute(href)
            elif urlsplit(_absolute(href) or "").hostname == "scholar.googleusercontent.com":
                cached_url = _absolute(href)
    access_box = _first(node, tag="div", class_name="gs_ggs")
    access_links = tuple(
        _access_link(link.text(), url)
        for link in _all(access_box, tag="a") if (url := _absolute(link.attrs.get("href")))
    ) if access_box else ()
    try:
        position = int(node.attrs.get("data-rp", fallback_position))
    except ValueError:
        position = fallback_position
    return ScholarPaper(
        id=result_id,
        kind=kind,
        title=title,
        result_url=result_url,
        google_url=f"{ORIGIN}/scholar?q=info:{result_id}:scholar.google.com/",
        authors=authors,
        publication_info=publication_info,
        year=int(year_match.group(1)) if year_match else None,
        snippet=snippet_node.text() if snippet_node and snippet_node.text() else None,
        cluster_id=cluster_id,
        cited_by_count=cited_by_count,
        cited_by_url=cited_by_url,
        related_url=related_url,
        versions_count=versions_count,
        versions_url=versions_url,
        access_links=access_links,
        cached_url=cached_url,
        position=position,
    )


def _parse_author_card(node: "_Node") -> AuthorSearchResult | None:
    name_node = _first(node, tag="h3", class_name="gs_ai_name")
    link = _first(name_node, tag="a") if name_node else None
    if link is None:
        return None
    values = _query(link.attrs.get("href"))
    if not values.get("user"):
        return None
    author_id = values["user"][0]
    affiliation = _first(node, tag="div", class_name="gs_ai_aff")
    email = _first(node, tag="div", class_name="gs_ai_eml")
    interests = _first(node, tag="div", class_name="gs_ai_int")
    cited = _first(node, tag="div", class_name="gs_ai_cby")
    image = _first(node, tag="img")
    return AuthorSearchResult(
        id=author_id,
        name=link.text(),
        profile_url=_absolute(link.attrs.get("href")) or "",
        affiliation=affiliation.text() if affiliation and affiliation.text() else None,
        verified_email_domain=_verified_domain(email.text() if email else ""),
        interests=(
            tuple(
                item.text()
                for item in _all(interests, tag="a")
                if item.text()
            )
            if interests
            else ()
        ),
        cited_by_count=_first_int(cited.text()) if cited else None,
        image_url=_absolute(image.attrs.get("src")) if image else None,
    )


def _profile_metrics(root: "_Node") -> tuple[CitationMetric, ...]:
    table = _first(root, element_id="gsc_rsb_st")
    if table is None:
        return ()
    metrics: list[CitationMetric] = []
    for row in _all(table, tag="tr"):
        label = _first(row, tag="td", class_name="gsc_rsb_sc1")
        values = _all(row, tag="td", class_name="gsc_rsb_std")
        if label and len(values) >= 2:
            all_count = _first_int(values[0].text())
            recent_count = _first_int(values[1].text())
            if all_count is not None and recent_count is not None:
                metrics.append(CitationMetric(label.text(), all_count, recent_count))
    return tuple(metrics)


def _parse_profile_publication(row: "_Node") -> ProfilePublication | None:
    title_link = _first(row, tag="a", class_name="gsc_a_at")
    if title_link is None:
        return None
    values = _query(title_link.attrs.get("href"))
    identifiers = values.get("citation_for_view")
    if not identifiers:
        return None
    gray = _all(row, tag="div", class_name="gs_gray")
    cited_link = _first(row, tag="a", class_name="gsc_a_ac")
    year_node = _first(row, tag="td", class_name="gsc_a_y")
    year = _first_int(year_node.text()) if year_node else None
    return ProfilePublication(
        id=identifiers[0],
        title=title_link.text(),
        detail_url=_absolute(title_link.attrs.get("href")) or "",
        authors=gray[0].text() if gray else None,
        publication=gray[1].text() if len(gray) > 1 else None,
        year=year,
        cited_by_count=_first_int(cited_link.text()) if cited_link else None,
        cited_by_url=_absolute(cited_link.attrs.get("href")) if cited_link else None,
    )


def _profile_coauthors(root: "_Node") -> tuple[AuthorReference, ...]:
    values: list[AuthorReference] = []
    for card in _all(root, class_name="gsc_rsb_aa"):
        link = next(
            (
                item
                for item in _all(card, tag="a")
                if _query(item.attrs.get("href")).get("user")
            ),
            None,
        )
        if link is None:
            continue
        query = _query(link.attrs.get("href"))
        name = link.text()
        if name:
            values.append(
                AuthorReference(
                    name=name,
                    profile_id=query["user"][0],
                    profile_url=_absolute(link.attrs.get("href")),
                )
            )
    return tuple(values)


def _authors(node: "_Node | None", metadata: str) -> tuple[AuthorReference, ...]:
    profile_links: dict[str, AuthorReference] = {}
    if node:
        for link in _all(node, tag="a"):
            values = _query(link.attrs.get("href"))
            name = link.text()
            if name and values.get("user"):
                profile_links[name] = AuthorReference(
                    name=name,
                    profile_id=values["user"][0],
                    profile_url=_absolute(link.attrs.get("href")),
                )
    author_text = metadata.split(" - ", 1)[0].replace("…", "")
    names = [item.strip(" ,") for item in author_text.split(",") if item.strip(" ,")]
    if not names:
        return tuple(profile_links.values())
    return tuple(profile_links.get(name, AuthorReference(name=name)) for name in names)


def _publication_info(metadata: str) -> str | None:
    if " - " in metadata:
        value = metadata.split(" - ", 1)[1].strip()
        return value or None
    return metadata or None


def _access_link(text: str, url: str) -> AccessLink:
    match = re.match(r"\[([^]]+)\]\s*(.*)", text)
    if match:
        return AccessLink(
            label=text,
            url=url,
            source=match.group(2) or urlsplit(url).hostname,
            format=match.group(1).lower(),
        )
    return AccessLink(label=text, url=url, source=urlsplit(url).hostname)


def _estimated_total(root: "_Node") -> int | None:
    status = _first(root, element_id="gs_ab_md") or _first(root, element_id="gs_ab_mdw")
    if status is None:
        return None
    match = re.search(r"(?:About\s+)?([0-9][0-9,]*)\s+results", status.text(), re.I)
    return int(match.group(1).replace(",", "")) if match else None


def _next_start(root: "_Node") -> int | None:
    for link in _all(root, tag="a"):
        if _first(link, class_name="gs_ico_nav_next") is None:
            continue
        value = _query(link.attrs.get("href")).get("start")
        if value and value[0].isdigit():
            return int(value[0])
    return None


def _year_counts(root: "_Node", year_class: str, count_class: str) -> tuple[YearCount, ...]:
    years = [_first_int(node.text()) for node in _all(root, class_name=year_class)]
    counts = [_first_int(node.text()) for node in _all(root, class_name=count_class)]
    return tuple(
        YearCount(year, count)
        for year, count in zip(years, counts)
        if year is not None and count is not None
    )


def _verified_domain(text: str) -> str | None:
    match = re.search(r"Verified email at\s+([^\s-]+)", text, re.I)
    return match.group(1).lower() if match else None


def _first_int(text: str) -> int | None:
    match = _COUNT.search(text)
    return int(match.group(1).replace(",", "")) if match else None


def _absolute(value: str | None) -> str | None:
    if not value or value.startswith("javascript:"):
        return None
    if value.startswith("//"):
        return "https:" + value
    return urljoin(ORIGIN + "/", value)


def _query(value: str | None) -> dict[str, list[str]]:
    return parse_qs(urlsplit(_absolute(value) or "").query)


def _document(document: bytes) -> tuple["_Node", str]:
    source = document.decode("utf-8", errors="replace")
    raise_for_access_page(document)
    parser = _TreeParser()
    try:
        parser.feed(source)
        parser.close()
    except (AssertionError, ValueError) as exc:
        raise ProtocolError("Google Scholar returned malformed HTML") from exc
    return parser.root, source


@dataclass(slots=True)
class _Node:
    tag: str
    attrs: dict[str, str]
    children: list["_Node | str"] = field(default_factory=list)

    def has_class(self, name: str) -> bool:
        return name in self.attrs.get("class", "").split()

    def text(self) -> str:
        if self.tag in {"script", "style"}:
            return ""
        pieces = [child.text() if isinstance(child, _Node) else child for child in self.children]
        return " ".join("".join(pieces).replace("\xa0", " ").split())


class _TreeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("document", {})
        self._stack = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag.lower(), {name: value or "" for name, value in attrs})
        self._stack[-1].children.append(node)
        if tag.lower() not in _VOID_TAGS:
            self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() not in _VOID_TAGS:
            self._stack.pop()

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.lower()
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == normalized:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        self._stack[-1].children.append(data)


def _all(
    node: "_Node | None",
    *,
    tag: str | None = None,
    class_name: str | None = None,
    element_id: str | None = None,
) -> list["_Node"]:
    if node is None:
        return []
    found: list[_Node] = []
    for child in node.children:
        if not isinstance(child, _Node):
            continue
        if (
            (tag is None or child.tag == tag)
            and (class_name is None or child.has_class(class_name))
            and (element_id is None or child.attrs.get("id") == element_id)
        ):
            found.append(child)
        found.extend(
            _all(child, tag=tag, class_name=class_name, element_id=element_id)
        )
    return found


def _first(
    node: "_Node | None",
    *,
    tag: str | None = None,
    class_name: str | None = None,
    element_id: str | None = None,
) -> "_Node | None":
    values = _all(node, tag=tag, class_name=class_name, element_id=element_id)
    return values[0] if values else None


def _direct_child(node: "_Node", class_name: str) -> "_Node | None":
    return next(
        (
            child
            for child in node.children
            if isinstance(child, _Node) and child.has_class(class_name)
        ),
        None,
    )
