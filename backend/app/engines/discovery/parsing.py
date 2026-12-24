"""HTML, SERP and JSON-feed parsing that produces DiscoveredCandidate objects."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from app.engines.contracts import DiscoveredCandidate
from app.engines.discovery.normalization import (
    clean_text,
    community_type_from_url,
    extract_catalog_handle_from_url,
    extract_participants_from_text,
    extract_username_from_url,
    extract_usernames_from_text,
    infer_topic,
    normalize_community_type,
    normalize_username,
    parse_participants,
    unwrap_redirect_url,
)

_MAX_CONTEXT_TEXT = 1200
_URL_LIKE_PREFIXES = (
    "http://",
    "https://",
    "t.me/",
    "www.t.me/",
    "telegram.me/",
    "www.telegram.me/",
    "telegram.dog/",
    "@",
)


@dataclass(frozen=True)
class SerpSelectors:
    """CSS selectors describing one search engine's public HTML layout."""

    containers: tuple[str, ...]
    titles: tuple[str, ...]
    links: tuple[str, ...]
    snippets: tuple[str, ...]


def _looks_like_url(text: str) -> bool:
    lowered = text.strip().lower()
    return lowered.startswith(_URL_LIKE_PREFIXES) or "://" in lowered


def _description_without_title(block_text: str | None, title: str | None) -> str | None:
    if not block_text:
        return None
    if not title:
        return block_text
    cleaned = block_text.strip()
    if cleaned.lower().startswith(title.lower()):
        remainder = cleaned[len(title):].lstrip(" -—–:|•·.,;\n\t")
        if remainder and remainder.lower() != title.lower():
            return remainder
        return None
    if cleaned.lower() == title.lower():
        return None
    return block_text


def build_candidate(
    *,
    username: object,
    origin: str,
    origin_url: str | None,
    query: str,
    title: object = None,
    description: object = None,
    community_type: object = None,
    type_hint: str | None = None,
    url_hint: str | None = None,
    participants_count: object = None,
    extra: Mapping[str, Any] | None = None,
    reject_generic: bool = True,
) -> DiscoveredCandidate | None:
    """Normalize raw fields into a DiscoveredCandidate, or None for junk usernames."""
    normalized = normalize_username(username, reject_generic=reject_generic)
    if normalized is None:
        return None
    clean_title = clean_text(title, 255)
    clean_description = clean_text(description, 700)
    resolved_type = normalize_community_type(community_type)
    if resolved_type == "unknown" and type_hint:
        resolved_type = normalize_community_type(type_hint)
    if resolved_type == "unknown" and url_hint:
        resolved_type = community_type_from_url(url_hint)
    if resolved_type == "unknown":
        resolved_type = normalize_community_type(" ".join(filter(None, (clean_title, clean_description))))
    return DiscoveredCandidate(
        username=normalized,
        title=clean_title,
        link=f"https://t.me/{normalized}",
        community_type=resolved_type,
        description=clean_description,
        inferred_topic=infer_topic(query, clean_title, clean_description),
        participants_count=parse_participants(participants_count),
        origin=origin,
        origin_url=origin_url,
        extra=dict(extra or {}),
    )


def sanitize_candidate(
    candidate: DiscoveredCandidate,
    *,
    query: str,
    default_origin: str,
) -> DiscoveredCandidate | None:
    """Re-validate a candidate returned by any source before it reaches the caller."""
    if not isinstance(candidate, DiscoveredCandidate):
        return None
    normalized = normalize_username(candidate.username)
    if normalized is None:
        return None
    title = clean_text(candidate.title, 255)
    description = clean_text(candidate.description, 700)
    resolved_type = normalize_community_type(candidate.community_type)
    if resolved_type == "unknown":
        resolved_type = normalize_community_type(" ".join(filter(None, (title, description))))
    topic = clean_text(candidate.inferred_topic, 160) if candidate.inferred_topic else None
    extra = dict(candidate.extra) if isinstance(candidate.extra, Mapping) else {}
    return DiscoveredCandidate(
        username=normalized,
        title=title,
        link=f"https://t.me/{normalized}",
        community_type=resolved_type,
        description=description,
        inferred_topic=topic,
        participants_count=parse_participants(candidate.participants_count),
        origin=candidate.origin or default_origin,
        origin_url=candidate.origin_url,
        extra=extra,
    )


def merge_candidates(primary: DiscoveredCandidate, secondary: DiscoveredCandidate) -> DiscoveredCandidate:
    """Keep primary fields and fill its missing values from a duplicate candidate."""
    extra = dict(secondary.extra or {})
    extra.update(primary.extra or {})
    community_type = primary.community_type
    if community_type == "unknown" and secondary.community_type != "unknown":
        community_type = secondary.community_type
    participants = (
        primary.participants_count
        if primary.participants_count is not None
        else secondary.participants_count
    )
    return DiscoveredCandidate(
        username=primary.username,
        title=primary.title or secondary.title,
        link=primary.link or secondary.link,
        community_type=community_type,
        description=primary.description or secondary.description,
        inferred_topic=primary.inferred_topic or secondary.inferred_topic,
        participants_count=participants,
        origin=primary.origin or secondary.origin,
        origin_url=primary.origin_url or secondary.origin_url,
        extra=extra,
    )


def dedupe_candidates(
    candidates: Iterable[DiscoveredCandidate],
    limit: int | None = None,
) -> list[DiscoveredCandidate]:
    """Deduplicate candidates by username (first wins, missing fields merged)."""
    merged: list[DiscoveredCandidate] = []
    positions: dict[str, int] = {}
    for candidate in candidates:
        if not isinstance(candidate, DiscoveredCandidate):
            continue
        username = normalize_username(candidate.username)
        if username is None:
            continue
        if username != candidate.username or candidate.link != f"https://t.me/{username}":
            candidate = replace(candidate, username=username, link=f"https://t.me/{username}")
        existing = positions.get(username)
        if existing is not None:
            merged[existing] = merge_candidates(merged[existing], candidate)
            continue
        if limit is not None and len(merged) >= limit:
            continue
        positions[username] = len(merged)
        merged.append(candidate)
    return merged if limit is None else merged[:limit]


def _username_from_href(
    href: str,
    *,
    page_url: str,
    allow_catalog_handles: bool,
    page_host: str | None,
) -> str | None:
    if not href:
        return None
    raw = href.strip()
    if not raw or raw.lower().startswith(("javascript:", "mailto:", "data:")):
        return None
    absolute = urljoin(page_url, raw) if page_url else raw
    username = extract_username_from_url(absolute)
    if username is not None:
        return username
    if allow_catalog_handles:
        return extract_catalog_handle_from_url(absolute, page_host=page_host)
    return None


def _count_usernames_in_tag(
    tag: Tag,
    *,
    page_url: str,
    allow_catalog_handles: bool,
    page_host: str | None,
) -> int:
    usernames: set[str] = set()
    for link in tag.find_all("a", href=True):
        username = _username_from_href(
            str(link.get("href", "")),
            page_url=page_url,
            allow_catalog_handles=allow_catalog_handles,
            page_host=page_host,
        )
        if username:
            usernames.add(username)
            if len(usernames) > 1:
                break
    return len(usernames)


def _context_block(
    node: Tag,
    *,
    page_url: str,
    allow_catalog_handles: bool,
    page_host: str | None,
) -> Tag:
    """Find the nearest card-like ancestor that describes one candidate only."""
    best: Tag = node
    current: Tag = node
    for _ in range(6):
        parent = current.parent
        if not isinstance(parent, Tag) or parent.name in {"html", "[document]"}:
            break
        parent_text = parent.get_text(" ", strip=True)
        if len(parent_text) > _MAX_CONTEXT_TEXT:
            break
        single_candidate = (
            _count_usernames_in_tag(
                parent,
                page_url=page_url,
                allow_catalog_handles=allow_catalog_handles,
                page_host=page_host,
            )
            <= 1
        )
        if parent.name == "body":
            if single_candidate:
                best = parent
            break
        if not single_candidate:
            break
        best = parent
        current = parent
    return best


def parse_html_page(
    html_text: str,
    *,
    page_url: str,
    origin: str,
    query: str,
    limit: int,
    allow_catalog_handles: bool = False,
) -> list[DiscoveredCandidate]:
    """Extract t.me community links, titles and descriptions from generic HTML."""
    if limit <= 0 or not isinstance(html_text, str) or not html_text.strip():
        return []
    try:
        soup = BeautifulSoup(html_text, "html.parser")
    except Exception:
        return []
    page_host = ""
    if page_url:
        try:
            page_host = (urlsplit(page_url).hostname or "").lower().removeprefix("www.")
        except ValueError:
            page_host = ""
    candidates: list[DiscoveredCandidate] = []
    for anchor in soup.find_all("a", href=True):
        if not isinstance(anchor, Tag):
            continue
        href = str(anchor.get("href", "")).strip()
        username = _username_from_href(
            href,
            page_url=page_url,
            allow_catalog_handles=allow_catalog_handles,
            page_host=page_host,
        )
        if username is None:
            continue
        absolute_href = urljoin(page_url, href) if page_url else href
        block = _context_block(
            anchor,
            page_url=page_url,
            allow_catalog_handles=allow_catalog_handles,
            page_host=page_host,
        )
        block_text = clean_text(block.get_text(" ", strip=True), 1000)
        anchor_text = clean_text(anchor.get_text(" ", strip=True), 255)
        title = anchor_text if anchor_text and not _looks_like_url(anchor_text) else None
        if title is None:
            for tag_name in ("h1", "h2", "h3", "h4", "h5", "strong", "b"):
                heading = block.find(tag_name)
                if isinstance(heading, Tag):
                    heading_text = clean_text(heading.get_text(" ", strip=True), 255)
                    if heading_text and not _looks_like_url(heading_text):
                        title = heading_text
                        break
        description = _description_without_title(block_text, title)
        extra: dict[str, Any] = {}
        if absolute_href and absolute_href != page_url:
            extra["found_url"] = absolute_href
        candidate = build_candidate(
            username=username,
            origin=origin,
            origin_url=page_url,
            query=query,
            title=title,
            description=description,
            type_hint=block_text,
            url_hint=absolute_href,
            participants_count=extract_participants_from_text(block_text),
            extra=extra or None,
        )
        if candidate is not None:
            candidates.append(candidate)

    # Plain-text t.me links that are not anchor hrefs (feeds, cards, descriptions).
    found = {candidate.username for candidate in candidates}
    for text_node in soup.find_all(string=True):
        parent = text_node.parent
        if not isinstance(parent, Tag) or parent.name in {"script", "style", "noscript", "template"}:
            continue
        raw_text = str(text_node)
        lowered = raw_text.lower()
        if "t.me" not in lowered and "telegram.me" not in lowered and "telegram.dog" not in lowered:
            continue
        for username in extract_usernames_from_text(raw_text):
            if username in found:
                continue
            found.add(username)
            block = _context_block(
                parent,
                page_url=page_url,
                allow_catalog_handles=allow_catalog_handles,
                page_host=page_host,
            )
            block_text = clean_text(block.get_text(" ", strip=True), 1000) or clean_text(raw_text, 1000)
            candidate = build_candidate(
                username=username,
                origin=origin,
                origin_url=page_url,
                query=query,
                description=block_text,
                type_hint=block_text,
                participants_count=extract_participants_from_text(block_text),
            )
            if candidate is not None:
                candidates.append(candidate)
    return dedupe_candidates(candidates, limit)


def _select_first(root: Tag, selectors: Sequence[str]) -> Tag | None:
    for selector in selectors:
        try:
            node = root.select_one(selector)
        except Exception:
            continue
        if isinstance(node, Tag):
            return node
    return None


def parse_serp_html(
    html_text: str,
    *,
    page_url: str,
    origin: str,
    query: str,
    limit: int,
    selectors: SerpSelectors,
) -> list[DiscoveredCandidate]:
    """Parse public search-engine result pages into candidates."""
    if limit <= 0 or not isinstance(html_text, str) or not html_text.strip():
        return []
    try:
        soup = BeautifulSoup(html_text, "html.parser")
    except Exception:
        return []
    containers: list[Tag] = []
    seen_ids: set[int] = set()
    for selector in selectors.containers:
        try:
            nodes = soup.select(selector)
        except Exception:
            continue
        for node in nodes:
            if isinstance(node, Tag) and id(node) not in seen_ids:
                seen_ids.add(id(node))
                containers.append(node)

    candidates: list[DiscoveredCandidate] = []
    for container in containers:
        title_node = _select_first(container, selectors.titles)
        link_node = _select_first(container, selectors.links)
        if link_node is None and isinstance(title_node, Tag) and title_node.name == "a" and title_node.has_attr("href"):
            link_node = title_node
        if link_node is None:
            first_link = container.find("a", href=True)
            if isinstance(first_link, Tag):
                link_node = first_link
        snippet_node = _select_first(container, selectors.snippets)
        title = clean_text(title_node.get_text(" ", strip=True), 255) if title_node is not None else None
        if title and _looks_like_url(title):
            title = None
        if title is None:
            heading = container.find(["h2", "h3"])
            if isinstance(heading, Tag):
                heading_text = clean_text(heading.get_text(" ", strip=True), 255)
                if heading_text and not _looks_like_url(heading_text):
                    title = heading_text
        container_text = clean_text(container.get_text(" ", strip=True), 1000)
        snippet = clean_text(snippet_node.get_text(" ", strip=True), 700) if snippet_node is not None else None
        description = snippet or _description_without_title(container_text, title)
        href = str(link_node.get("href", "")).strip() if link_node is not None else ""
        absolute_href = urljoin(page_url, href) if href and page_url else href
        destination = unwrap_redirect_url(absolute_href) if absolute_href else ""
        found: list[str] = []
        href_username = extract_username_from_url(absolute_href) if absolute_href else None
        if href_username is None and destination and destination != absolute_href:
            href_username = extract_username_from_url(destination)
        if href_username:
            found.append(href_username)
        scan_text = " ".join(filter(None, (title, snippet, container_text)))
        for username in extract_usernames_from_text(scan_text):
            if username not in found:
                found.append(username)
        if not found:
            continue
        extra: dict[str, Any] = {}
        if destination or absolute_href:
            extra["found_url"] = destination or absolute_href
        type_hint = " ".join(filter(None, (title, snippet, container_text)))
        participants = extract_participants_from_text(snippet or container_text or "")
        for username in found:
            candidate = build_candidate(
                username=username,
                origin=origin,
                origin_url=page_url,
                query=query,
                title=title,
                description=description,
                type_hint=type_hint,
                url_hint=destination or absolute_href,
                participants_count=participants,
                extra=extra or None,
            )
            if candidate is not None:
                candidates.append(candidate)

    if not candidates:
        return parse_html_page(
            html_text,
            page_url=page_url,
            origin=origin,
            query=query,
            limit=limit,
            allow_catalog_handles=False,
        )
    return dedupe_candidates(candidates, limit)


def _first_present(data: Mapping[str, Any], keys: Sequence[str]) -> Any:
    for key in keys:
        if key in data and data[key] is not None:
            return data[key]
    return None


def parse_json_feed(
    data: object,
    *,
    origin: str,
    origin_url: str | None,
    query: str,
    limit: int,
) -> list[DiscoveredCandidate]:
    """Parse a configured JSON feed: a list of items or ``{"items": [...]}``."""
    if limit <= 0 or data is None:
        return []
    if isinstance(data, (bytes, bytearray)):
        try:
            data = json.loads(data.decode("utf-8", errors="replace"))
        except (TypeError, ValueError):
            return []
    elif isinstance(data, str):
        try:
            data = json.loads(data)
        except (TypeError, ValueError):
            return []
    items: object
    if isinstance(data, Mapping):
        items = None
        for key in ("items", "results", "channels", "communities", "data"):
            value = data.get(key)
            if isinstance(value, list):
                items = value
                break
        if items is None:
            if any(key in data for key in ("username", "user_name", "handle", "user")):
                items = [data]
            else:
                items = []
    elif isinstance(data, list):
        items = data
    else:
        return []
    if not isinstance(items, list):
        return []
    candidates: list[DiscoveredCandidate] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        link_value = _first_present(item, ("link", "url", "telegram_link"))
        username_value = _first_present(item, ("username", "user_name", "handle", "user"))
        if username_value is None and isinstance(link_value, str):
            username_value = link_value
        title = _first_present(item, ("title", "name"))
        description = _first_present(item, ("description", "desc", "about", "bio"))
        community_type = _first_present(item, ("community_type", "type", "kind"))
        participants = _first_present(
            item,
            (
                "participants",
                "participants_count",
                "members",
                "members_count",
                "subscribers",
                "subscribers_count",
            ),
        )
        clean_title = clean_text(title, 255)
        clean_description = clean_text(description, 700)
        extra: dict[str, Any] = {}
        normalized_username = normalize_username(username_value) if username_value is not None else None
        extra["found_url"] = (
            link_value.strip()
            if isinstance(link_value, str) and link_value.strip()
            else (f"https://t.me/{normalized_username}" if normalized_username else origin_url)
        )
        candidate = build_candidate(
            username=username_value,
            origin=origin,
            origin_url=origin_url,
            query=query,
            title=clean_title,
            description=clean_description,
            community_type=community_type,
            type_hint=" ".join(part for part in (clean_title, clean_description) if part),
            participants_count=participants,
            extra=extra or None,
        )
        if candidate is not None:
            candidates.append(candidate)
    return dedupe_candidates(candidates, limit)
