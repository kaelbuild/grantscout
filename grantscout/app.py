"""Tiny local web UI for GrantScout, built on http.server (no extra dependencies).

    python -m grantscout.app --port 8000

Routes:
    GET /                    -> demo report (rule engine) with a small toolbar
    GET /run?mode=demo|live  -> run the scan and render the report
    GET /api/results.json    -> latest payload as JSON
    GET /health              -> {"status": "ok"}
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import ingestion, pipeline, report

_TOOLBAR = """
<div style="position:sticky;top:0;z-index:50;background:#0b1220;color:#e2e8f0;padding:8px 16px;font:13px -apple-system,Segoe UI,Roboto,sans-serif;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
  <b style="color:#fff">GrantScout local UI</b>
  <a href="/run?mode=demo" style="color:#93c5fd">▶ Run offline demo scan</a>
  {live_link}
  <a href="/api/results.json" style="color:#93c5fd">⤓ results.json</a>
  <span style="color:#94a3b8">run date {run_date} · mode {mode}</span>
</div>
"""


class GrantScoutServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], handler: type[BaseHTTPRequestHandler], config: dict[str, Any]):
        super().__init__(address, handler)
        self.config = config
        self.last_payload: dict[str, Any] | None = None


class GrantScoutHandler(BaseHTTPRequestHandler):
    server: GrantScoutServer

    def log_message(self, fmt: str, *args: Any) -> None:  # keep console quiet
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: Any) -> None:
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _html(self, code: int, body: str) -> None:
        self._send(code, body.encode("utf-8"), "text/html; charset=utf-8")

    def _run(self, mode: str) -> dict[str, Any]:
        config = self.server.config
        with open(config["profile"], encoding="utf-8") as handle:
            profile = json.load(handle)
        programs, apify_meta = ingestion.ingest(dataset_path=config["dataset"], apify_live=False)
        run_date = date.fromisoformat(config["today"]) if config.get("today") else None
        nebius_key = os.environ.get("NEBIUS_API_KEY") if mode == "live" else None
        tavily_key = os.environ.get("TAVILY_API_KEY") if mode == "live" else None
        payload = pipeline.run_scan(
            profile=profile,
            programs=programs,
            mode=mode,
            run_date=run_date,
            apify_meta=apify_meta,
            nebius_api_key=nebius_key,
            tavily_api_key=tavily_key,
            verify_top=config.get("verify_top", 5),
            max_live_candidates=config.get("max_live_candidates", 10),
        )
        self.server.last_payload = payload
        return payload

    def _report_page(self, mode: str) -> None:
        try:
            payload = self._run(mode)
        except Exception as exc:  # surface the error honestly in the browser
            self._html(500, f"<h1>GrantScout error</h1><pre>{report.esc(exc)}</pre>")
            return
        doc = report.render_html(payload)
        live_available = bool(os.environ.get("NEBIUS_API_KEY"))
        if live_available:
            live_link = '<a href="/run?mode=live" style="color:#6ee7b7">▶ Run LIVE scan (Nebius + Tavily)</a>'
        else:
            live_link = '<span style="color:#64748b">LIVE scan disabled (NEBIUS_API_KEY not set)</span>'
        toolbar = _TOOLBAR.format(
            live_link=live_link,
            run_date=report.esc(payload["meta"]["run_date"]),
            mode=report.esc(payload["meta"]["mode"]),
        )
        doc = doc.replace("<body>", "<body>" + toolbar, 1)
        self._html(200, doc)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/run"):
            query = parse_qs(parsed.query)
            mode = (query.get("mode") or ["demo"])[0]
            if mode not in ("demo", "live"):
                self._html(400, "<h1>Unknown mode</h1>")
                return
            if mode == "live" and not os.environ.get("NEBIUS_API_KEY"):
                self._html(400, "<h1>Live mode needs NEBIUS_API_KEY</h1><p>Use the offline demo: <a href='/run?mode=demo'>/run?mode=demo</a></p>")
                return
            self._report_page(mode)
            return
        if parsed.path == "/api/results.json":
            payload = self.server.last_payload or self._run("demo")
            self._json(200, payload)
            return
        if parsed.path == "/health":
            self._json(200, {"status": "ok", "mode": "grantscout", "live_available": bool(os.environ.get("NEBIUS_API_KEY"))})
            return
        self._html(404, "<h1>Not found</h1>")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="GrantScout local web UI")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--profile", default="data/profiles/demo_founder.json")
    parser.add_argument("--dataset", default=None)
    parser.add_argument("--today", default=None, help="Optional run date override (YYYY-MM-DD)")
    parser.add_argument("--verify-top", type=int, default=5)
    parser.add_argument("--max-live-candidates", type=int, default=10)
    return parser


def create_server(
    host: str = "127.0.0.1",
    port: int = 8000,
    profile: str = "data/profiles/demo_founder.json",
    dataset: str | None = None,
    today: str | None = None,
    verify_top: int = 5,
    max_live_candidates: int = 10,
) -> GrantScoutServer:
    dataset_resolved = ingestion.resolve_path(dataset) if dataset else ingestion.DEFAULT_DATASET
    config = {
        "profile": str(ingestion.resolve_path(profile)),
        "dataset": str(dataset_resolved),
        "today": today,
        "verify_top": verify_top,
        "max_live_candidates": max_live_candidates,
    }
    return GrantScoutServer((host, port), GrantScoutHandler, config)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    server = create_server(
        host=args.host,
        port=args.port,
        profile=args.profile,
        dataset=args.dataset,
        today=args.today,
        verify_top=args.verify_top,
        max_live_candidates=args.max_live_candidates,
    )
    host, port = server.server_address[0], server.server_address[1]
    print(f"GrantScout UI: http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
