"""Minimal JSON-over-HTTP helpers built on the Python standard library."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any


class HttpError(RuntimeError):
    """Raised when an HTTP call fails or returns a non-JSON body."""

    def __init__(self, message: str, status: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status = status
        self.body = body


def post_json(
    url: str,
    payload: dict[str, Any],
    headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> tuple[Any, int]:
    """POST ``payload`` as JSON and return ``(parsed_response, latency_ms)``."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request_headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "GrantScout/0.1 (+https://github.com/kaelbuild/grantscout)",
    }
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=data, headers=request_headers, method="POST")
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:1000]
        except Exception:  # pragma: no cover - defensive
            pass
        raise HttpError(f"HTTP {exc.code} from {url}: {body}", status=exc.code, body=body) from exc
    except urllib.error.URLError as exc:
        raise HttpError(f"Network error calling {url}: {exc.reason}") from exc
    except TimeoutError as exc:  # pragma: no cover - socket timeout
        raise HttpError(f"Timeout calling {url}") from exc
    latency_ms = int((time.monotonic() - started) * 1000)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HttpError(f"Invalid JSON from {url}: {raw[:200]}", body=raw[:1000]) from exc
    return parsed, latency_ms
