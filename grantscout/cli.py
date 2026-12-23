"""Command-line interface for GrantScout.

Examples:
    # Offline demo (no keys, no network): 30 real BizInfo programs + fictional profile
    python -m grantscout.cli --demo --out-dir out

    # Live mode: Apify + Nebius Token Factory + Tavily
    APIFY_TOKEN=... NEBIUS_API_KEY=... TAVILY_API_KEY=... \
        python -m grantscout.cli --live --apify-live --out-dir out_live
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any, Sequence

from . import __version__, ingestion, matcher, pipeline, report

DEFAULT_PROFILE = "data/profiles/demo_founder.json"


def _load_profile(path: str | Path) -> dict[str, Any]:
    resolved = ingestion.resolve_path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"Profile file not found: {resolved}")
    data = json.loads(resolved.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Profile JSON must be an object")
    return data


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grantscout",
        description="GrantScout — match Korean government startup support programs to a founder profile.",
    )
    parser.add_argument("--profile", default=DEFAULT_PROFILE, help="Founder profile JSON path")
    parser.add_argument("--dataset", default=None, help="Local Apify dataset export JSON (default: data/sample_programs.json)")
    parser.add_argument("--apify-live", action="store_true", help="Fetch programs live from the Apify Actor (needs APIFY_TOKEN)")
    parser.add_argument("--demo", action="store_true", help="Force offline demo mode (rule engine; no network calls)")
    parser.add_argument("--live", action="store_true", help="Force live mode (Nebius Token Factory; needs NEBIUS_API_KEY)")
    parser.add_argument("--out-dir", default="out", help="Directory for report.html and results.json")
    parser.add_argument("--today", default=None, help="Override run date (YYYY-MM-DD); default: today in Asia/Seoul")
    parser.add_argument("--verify-top", type=int, default=5, help="Verify the top N eligible programs with Tavily (live only)")
    parser.add_argument("--max-live-candidates", type=int, default=10, help="Max eligible programs analysed by Nebius in live mode")
    parser.add_argument("--nebius-model", default=None, help="Override the Token Factory model id")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress lines")
    parser.add_argument("--version", action="version", version=f"GrantScout {__version__}")
    return parser


def _parse_today(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def print_summary(payload: dict[str, Any], outputs: dict[str, str]) -> None:
    meta = payload["meta"]
    counts = meta["counts"]
    results = payload["results"]
    eligible = [r for r in results if r["match"]["eligible"]]

    print(f"GrantScout {meta['version']} — run date {meta['run_date']} — mode: {meta['mode']}")
    print(f"Programs scanned: {counts['scanned']} | eligible: {counts['eligible']} | disqualified: {counts['disqualified']} | top score: {counts['top_score']}")
    if meta["mode"] == "demo-rule-based":
        print("DEMO: deterministic rule engine — no LLM calls, no Tavily citations.")
    else:
        nebius = meta["providers"]["nebius_token_factory"]
        tavily = meta["providers"]["tavily"]
        print(f"LIVE: Nebius Token Factory calls={nebius['calls']} tokens={nebius['total_tokens']} model={nebius['model']} | Tavily requests={tavily['requests']} verified={tavily['verified']}")
    print()
    print(f"Top {min(8, len(eligible))} eligible programs:")
    for item in eligible[:8]:
        program = item["program"]
        match = item["match"]
        days = match.get("days_left")
        dday = f"D-{days}" if isinstance(days, int) and days >= 0 else ("D-0" if isinstance(days, int) else program.get("status", "?"))
        verify = item["verification"].get("status", "not_run")
        print(f"  #{item['rank']:>2}  {match['score']:>3}/100  {dday:<10} [{verify}]  {program['title'][:78]}")
    print()
    print(f"Report: {outputs['html']}")
    print(f"JSON:   {outputs['json']}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.demo and args.live:
        parser.error("--demo and --live are mutually exclusive")

    try:
        profile = _load_profile(args.profile)
        programs, apify_meta = ingestion.ingest(
            dataset_path=args.dataset,
            apify_live=args.apify_live,
        )
        has_nebius = bool(os.environ.get("NEBIUS_API_KEY"))
        if args.demo:
            mode = "demo"
        elif args.live:
            mode = "live"
            if not has_nebius:
                parser.error("--live requires the NEBIUS_API_KEY environment variable (use --demo for offline mode)")
        else:
            mode = "live" if has_nebius else "demo"
            if mode == "demo" and not args.quiet:
                print("NEBIUS_API_KEY not set — running in offline DEMO mode (rule engine, labelled in the report).", file=sys.stderr)

        nebius_key = os.environ.get("NEBIUS_API_KEY") if mode == "live" else None
        tavily_key = os.environ.get("TAVILY_API_KEY") if mode == "live" else None
        if mode == "live" and not args.quiet and not tavily_key:
            print("TAVILY_API_KEY not set — Tavily verification will be marked as skipped (no citations fabricated).", file=sys.stderr)

        payload = pipeline.run_scan(
            profile=profile,
            programs=programs,
            mode=mode,
            run_date=_parse_today(args.today),
            apify_meta=apify_meta,
            nebius_api_key=nebius_key,
            nebius_model=args.nebius_model,
            tavily_api_key=tavily_key,
            verify_top=args.verify_top,
            max_live_candidates=args.max_live_candidates,
            progress=(None if args.quiet else lambda msg: print(msg, file=sys.stderr)),
        )
        outputs = report.write_outputs(payload, args.out_dir)
        if not args.quiet:
            print_summary(payload, outputs)
        return 0
    except (FileNotFoundError, ValueError, ingestion.IngestionError, matcher.LiveMatchError) as exc:
        print(f"GrantScout error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
