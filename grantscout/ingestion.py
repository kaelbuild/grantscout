"""Program ingestion: local Apify dataset export or live Apify Actor run.

Source dataset: Apify Actor ``kaelbuilds/korea-support-programs`` which scrapes
기업마당 (BizInfo), the official Korean support-program announcement portal.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable

from . import http_util

APIFY_ACTOR = "kaelbuilds/korea-support-programs"
APIFY_ACTOR_ID = "kaelbuilds~korea-support-programs"
APIFY_RUN_SYNC_URL = f"https://api.apify.com/v2/acts/{APIFY_ACTOR_ID}/run-sync-get-dataset-items"

DEFAULT_APIFY_INPUT: dict[str, Any] = {
    "keywords": [],
    "category": "09",
    "region": "ALL",
    "jurisdiction": "ALL",
    "onlyOpen": True,
    "sortBy": "deadline",
    "registeredAfter": "",
    "onlyNew": False,
    "includeDetails": True,
    "maxItems": 30,
}

# Repository root = parent of this package directory.
_REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = _REPO_ROOT / "data" / "sample_programs.json"

_STRING_FIELDS = (
    "url",
    "title",
    "category",
    "categoryEn",
    "ministry",
    "agency",
    "applicationPeriod",
    "applicationStart",
    "applicationEnd",
    "status",
    "registeredAt",
    "summary",
    "howToApply",
    "contact",
)


class IngestionError(RuntimeError):
    """Raised when program data cannot be loaded or fails validation."""


def normalize_program(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate one dataset item and fill missing optional fields."""
    if not isinstance(raw, dict):
        raise IngestionError(f"Program item must be an object, got {type(raw).__name__}")
    program_id = str(raw.get("id") or "").strip()
    title = str(raw.get("title") or "").strip()
    if not program_id or not title:
        raise IngestionError("Program item is missing required 'id' or 'title'")
    out: dict[str, Any] = {"id": program_id}
    for field in _STRING_FIELDS:
        value = raw.get(field)
        if field == "title":
            out[field] = title
        elif value is None:
            out[field] = ""
        else:
            out[field] = str(value).strip()
    status = (out.get("status") or "unknown").lower()
    if status not in {"open", "upcoming", "closed", "rolling", "unknown"}:
        status = "unknown"
    out["status"] = status
    out["daysLeft"] = raw.get("daysLeft") if isinstance(raw.get("daysLeft"), int) else None
    out["views"] = raw.get("views") if isinstance(raw.get("views"), int) else None
    regions = raw.get("regions")
    out["regions"] = [str(r) for r in regions] if isinstance(regions, list) else []
    out["nationwide"] = bool(raw.get("nationwide")) if raw.get("nationwide") is not None else not out["regions"]
    hashtags = raw.get("hashtags")
    out["hashtags"] = [str(h) for h in hashtags] if isinstance(hashtags, list) else []
    attachments = raw.get("attachments")
    clean_attachments: list[dict[str, str]] = []
    if isinstance(attachments, list):
        for item in attachments:
            if isinstance(item, dict) and item.get("name"):
                entry = {"name": str(item.get("name"))}
                if item.get("url"):
                    entry["url"] = str(item.get("url"))
                clean_attachments.append(entry)
            elif isinstance(item, str) and item.strip():
                clean_attachments.append({"name": item.strip()})
    out["attachments"] = clean_attachments
    return out


def resolve_path(path: str | Path) -> Path:
    """Resolve ``path`` against the cwd, then against the repository root."""
    candidate = Path(path).expanduser()
    if candidate.exists():
        return candidate
    if not candidate.is_absolute():
        rooted = _REPO_ROOT / candidate
        if rooted.exists():
            return rooted
    return candidate


def load_local(path: str | Path | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load a saved Apify dataset JSON export (a JSON array of program items)."""
    target = resolve_path(path) if path else DEFAULT_DATASET
    if not target.exists():
        raise IngestionError(f"Dataset file not found: {target}")
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise IngestionError(f"Dataset is not valid JSON: {target}: {exc}") from exc
    if not isinstance(payload, list):
        raise IngestionError(f"Dataset must be a JSON array, got {type(payload).__name__}: {target}")
    programs = [normalize_program(item) for item in payload]
    meta = {
        "source": "local_dataset",
        "path": str(target),
        "count": len(programs),
        "actor": APIFY_ACTOR,
    }
    return programs, meta


def fetch_live(
    token: str | None = None,
    run_input: dict[str, Any] | None = None,
    timeout: float = 180.0,
    post_json: Callable[..., tuple[Any, int]] = http_util.post_json,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run the Apify Actor synchronously and return its dataset items."""
    token = token or os.environ.get("APIFY_TOKEN")
    if not token:
        raise IngestionError("APIFY_TOKEN is not set; cannot fetch live data from Apify")
    payload = dict(DEFAULT_APIFY_INPUT)
    if run_input:
        payload.update(run_input)
    headers = {"Authorization": f"Bearer {token}"}
    try:
        data, latency_ms = post_json(APIFY_RUN_SYNC_URL, payload, headers=headers, timeout=timeout)
    except http_util.HttpError as exc:
        raise IngestionError(f"Apify live fetch failed: {exc}") from exc
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and isinstance(data.get("items"), list):
        items = data["items"]
    else:
        raise IngestionError("Apify response was not a dataset item array")
    programs = [normalize_program(item) for item in items]
    meta = {
        "source": "apify_live",
        "actor": APIFY_ACTOR,
        "run_input": payload,
        "count": len(programs),
        "latency_ms": latency_ms,
    }
    return programs, meta


def ingest(
    dataset_path: str | Path | None = None,
    apify_live: bool = False,
    apify_input: dict[str, Any] | None = None,
    token: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Load programs from a local export (default) or straight from Apify."""
    if apify_live:
        return fetch_live(token=token, run_input=apify_input)
    return load_local(dataset_path)
