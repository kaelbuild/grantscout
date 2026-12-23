"""Official-source and deadline verification with the Tavily API.

Live mode calls Tavily Search and Tavily Extract at runtime to:

1. find an official page for each program (``*.go.kr`` / ``*.or.kr`` domains), and
2. extract the page text to look for the dataset's deadline date verbatim.

When ``TAVILY_API_KEY`` is not configured the verifier returns an explicit
``skipped_no_api_key`` status. It never fabricates citations.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Callable
from urllib.parse import urlparse

from . import http_util
from .matcher import parse_date

TAVILY_SEARCH_URL = "https://api.tavily.com/search"
TAVILY_EXTRACT_URL = "https://api.tavily.com/extract"

OFFICIAL_SUFFIXES = (".go.kr", ".or.kr", ".gov.kr")
OFFICIAL_HOSTS = {"bizinfo.go.kr", "www.bizinfo.go.kr", "k-startup.go.kr", "www.k-startup.go.kr"}

_DATE_PATTERN = re.compile(r"(20\d{2})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})\s*일?")


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def is_official_url(url: str) -> bool:
    host = _host(url)
    if not host:
        return False
    if host in OFFICIAL_HOSTS:
        return True
    return host.endswith(OFFICIAL_SUFFIXES)


def skipped(reason: str = "TAVILY_API_KEY not set — official-source verification skipped (no citations fabricated).") -> dict[str, Any]:
    return {
        "status": "skipped_no_api_key",
        "provider": "tavily",
        "note": reason,
        "query": None,
        "official_source_url": None,
        "citations": [],
        "deadline_check": {
            "dataset_end": None,
            "found_dates": [],
            "match": None,
            "note": "Not checked",
        },
        "extracted_chars": 0,
        "latency_ms": 0,
    }


def not_run(reason: str = "Verification is limited to the top eligible programs (--verify-top).") -> dict[str, Any]:
    return {
        "status": "not_run",
        "provider": "tavily",
        "note": reason,
        "query": None,
        "official_source_url": None,
        "citations": [],
        "deadline_check": {
            "dataset_end": None,
            "found_dates": [],
            "match": None,
            "note": "Not checked",
        },
        "extracted_chars": 0,
        "latency_ms": 0,
    }


def extract_dates(text: str) -> list[str]:
    """Return unique ISO dates mentioned in ``text``, in appearance order."""
    seen: list[str] = []
    for match in _DATE_PATTERN.finditer(text or ""):
        try:
            value = date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
        except ValueError:
            continue
        if value not in seen:
            seen.append(value)
    return seen


def _citation_from_result(item: dict[str, Any]) -> dict[str, Any] | None:
    url = str(item.get("url") or "").strip()
    if not url:
        return None
    content = str(item.get("content") or item.get("raw_content") or "").strip()
    return {
        "title": str(item.get("title") or "").strip(),
        "url": url,
        "domain": _host(url),
        "is_official": is_official_url(url),
        "score": item.get("score"),
        "published_date": item.get("published_date"),
        "snippet": content[:280],
    }


def verify_program(
    program: dict[str, Any],
    api_key: str | None,
    post_json: Callable[..., tuple[Any, int]] = http_util.post_json,
    timeout: float = 40.0,
    max_results: int = 5,
) -> dict[str, Any]:
    """Verify one program's official page and deadline using Tavily."""
    dataset_end = program.get("applicationEnd") or None
    if not api_key:
        result = skipped()
        result["deadline_check"]["dataset_end"] = dataset_end
        return result

    title = program.get("title") or ""
    agency = program.get("agency") or program.get("ministry") or ""
    query = f"{title} {agency} 지원사업 공고"
    headers = {"Authorization": f"Bearer {api_key}"}
    latency_total = 0

    search_payload = {
        "query": query,
        "search_depth": "basic",
        "max_results": max_results,
        "topic": "general",
    }
    try:
        search_data, latency_ms = post_json(TAVILY_SEARCH_URL, search_payload, headers=headers, timeout=timeout)
    except http_util.HttpError as exc:
        return {
            "status": "error",
            "provider": "tavily",
            "error": str(exc),
            "query": query,
            "official_source_url": None,
            "citations": [],
            "deadline_check": {
                "dataset_end": dataset_end,
                "found_dates": [],
                "match": None,
                "note": "Search call failed",
            },
            "extracted_chars": 0,
            "latency_ms": 0,
        }
    latency_total += latency_ms

    raw_results = search_data.get("results") if isinstance(search_data, dict) else None
    citations: list[dict[str, Any]] = []
    if isinstance(raw_results, list):
        for item in raw_results:
            if isinstance(item, dict):
                citation = _citation_from_result(item)
                if citation:
                    citations.append(citation)
    # Official sources first, then higher relevance.
    citations.sort(key=lambda c: (not c["is_official"], -(c["score"] if isinstance(c["score"], (int, float)) else 0)))
    citations = citations[:max_results]
    official = [c for c in citations if c["is_official"]]
    official_url = official[0]["url"] if official else None
    if not official_url:
        # Fall back to the program's dataset URL only for extraction, but do not
        # pretend it came from Tavily search.
        pass

    extract_target = official_url or (program.get("url") if is_official_url(program.get("url") or "") else None)
    found_dates: list[str] = []
    extracted_chars = 0
    deadline_match: bool | None = None
    deadline_note = "No date found in the extracted text."
    extract_error: str | None = None
    if extract_target:
        try:
            extract_data, extract_latency = post_json(
                TAVILY_EXTRACT_URL,
                {"urls": [extract_target], "extract_depth": "basic"},
                headers=headers,
                timeout=timeout,
            )
            latency_total += extract_latency
            results = extract_data.get("results") if isinstance(extract_data, dict) else None
            content = ""
            if isinstance(results, list) and results:
                first = results[0]
                if isinstance(first, dict):
                    content = str(first.get("raw_content") or first.get("content") or "")
            extracted_chars = len(content)
            found_dates = extract_dates(content)
            if dataset_end and dataset_end in found_dates:
                deadline_match = True
                deadline_note = f"Dataset deadline {dataset_end} appears verbatim in the extracted official page."
            elif dataset_end:
                deadline_match = None
                deadline_note = (
                    f"Dataset deadline {dataset_end} was not found verbatim in the extracted text "
                    f"({len(found_dates)} other date(s) found) — review manually."
                )
            else:
                deadline_match = None
                deadline_note = "Dataset has no fixed end date."
        except http_util.HttpError as exc:
            extract_error = str(exc)
            deadline_note = "Extract call failed; deadline not checked against page text."

    if official_url:
        status = "verified"
    elif citations:
        status = "needs_review"
    else:
        status = "no_results"

    return {
        "status": status,
        "provider": "tavily",
        "query": query,
        "official_source_url": official_url,
        "citations": citations,
        "deadline_check": {
            "dataset_end": dataset_end,
            "found_dates": found_dates[:20],
            "match": deadline_match,
            "note": deadline_note,
        },
        "extracted_chars": extracted_chars,
        "extract_error": extract_error,
        "latency_ms": latency_total,
    }
