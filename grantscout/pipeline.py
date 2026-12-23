"""Orchestration: rule engine -> optional Nebius Token Factory -> optional Tavily verification."""

from __future__ import annotations

import os
from datetime import date, datetime, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from . import __version__, http_util, matcher, verifier

KST = ZoneInfo("Asia/Seoul")

DEMO_DISCLAIMER = (
    "DEMO MODE: this run made no LLM calls and no web-verification calls. "
    "Eligibility and scores were computed by GrantScout's deterministic rule engine "
    "(grantscout/matcher.py). The output is not an LLM response and no Tavily citations are shown."
)


def today_kst() -> date:
    return datetime.now(KST).date()


def _sort_eligible_key(item: dict[str, Any]) -> tuple[Any, ...]:
    days = item["match"].get("days_left")
    return (-item["match"].get("score", 0), days if isinstance(days, int) else 10**6, item["program"].get("id") or "")


def _sort_disqualified_key(item: dict[str, Any]) -> tuple[Any, ...]:
    return (-item["match"].get("fit_score", 0), item["program"].get("id") or "")


def _public_program(program: dict[str, Any]) -> dict[str, Any]:
    attachments = [{"name": a.get("name")} for a in (program.get("attachments") or [])]
    return {
        "id": program.get("id"),
        "title": program.get("title"),
        "url": program.get("url"),
        "ministry": program.get("ministry"),
        "agency": program.get("agency"),
        "category": program.get("category"),
        "categoryEn": program.get("categoryEn"),
        "applicationStart": program.get("applicationStart"),
        "applicationEnd": program.get("applicationEnd"),
        "applicationPeriod": program.get("applicationPeriod"),
        "status": program.get("status"),
        "daysLeft": program.get("daysLeft"),
        "regions": program.get("regions") or [],
        "nationwide": program.get("nationwide"),
        "hashtags": program.get("hashtags") or [],
        "summary": program.get("summary"),
        "howToApply": program.get("howToApply"),
        "contact": program.get("contact"),
        "attachments": attachments,
    }


def run_scan(
    profile: dict[str, Any],
    programs: list[dict[str, Any]],
    mode: str = "demo",
    run_date: date | None = None,
    apify_meta: dict[str, Any] | None = None,
    nebius_api_key: str | None = None,
    nebius_model: str | None = None,
    nebius_fallback_model: str | None = None,
    nebius_base_url: str | None = None,
    tavily_api_key: str | None = None,
    verify_top: int = 5,
    max_live_candidates: int = 10,
    post_json: Callable[..., tuple[Any, int]] = http_util.post_json,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run the full GrantScout scan and return a JSON-serialisable payload."""
    if mode not in ("demo", "live"):
        raise ValueError(f"Unknown mode: {mode!r} (expected 'demo' or 'live')")
    if mode == "live" and not nebius_api_key:
        raise ValueError("Live mode requires NEBIUS_API_KEY (or use --demo for the offline rule engine)")
    run_date = run_date or today_kst()
    apify_meta = apify_meta or {}

    def note(message: str) -> None:
        if progress:
            progress(message)

    # 1) Rule baseline for every program.
    rule_matches: dict[str, dict[str, Any]] = {}
    program_by_id: dict[str, dict[str, Any]] = {}
    for program in programs:
        program_by_id[program["id"]] = program
        rule_matches[program["id"]] = matcher.match_rule_based(program, profile, run_date)

    live_stats = {
        "calls": 0,
        "errors": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "latency_ms": 0,
        "models": [],
        "error_messages": [],
    }
    final_matches = dict(rule_matches)

    # 2) Live mode: analyse top rule-eligible candidates with Nebius Token Factory.
    if mode == "live":
        live_eligible = [pid for pid, m in rule_matches.items() if m["eligible"]]
        live_eligible.sort(
            key=lambda pid: (
                -rule_matches[pid]["score"],
                rule_matches[pid]["days_left"] if isinstance(rule_matches[pid]["days_left"], int) else 10**6,
                pid,
            )
        )
        candidates = live_eligible[:max_live_candidates]
        for index, pid in enumerate(candidates, start=1):
            program = program_by_id[pid]
            note(f"[live] Nebius Token Factory analysis {index}/{len(candidates)}: {program.get('title', '')[:60]}")
            try:
                result, stats = matcher.match_live_program(
                    program,
                    profile,
                    run_date,
                    api_key=nebius_api_key or "",
                    model=nebius_model,
                    fallback_model=nebius_fallback_model,
                    base_url=nebius_base_url,
                    post_json=post_json,
                )
                final_matches[pid] = result
                live_stats["calls"] += 1
                live_stats["prompt_tokens"] += stats["prompt_tokens"]
                live_stats["completion_tokens"] += stats["completion_tokens"]
                live_stats["total_tokens"] += stats["total_tokens"]
                live_stats["latency_ms"] += stats["latency_ms"]
                if stats["model"] not in live_stats["models"]:
                    live_stats["models"].append(stats["model"])
            except (matcher.LiveMatchError, http_util.HttpError) as exc:
                live_stats["errors"] += 1
                live_stats["error_messages"].append(f"{pid}: {exc}")
                fallback = dict(rule_matches[pid])
                fallback["warnings"] = list(fallback["warnings"]) + [
                    f"Live Nebius analysis failed ({exc}); showing the rule-based baseline instead."
                ]
                fallback["method"] = "rule-based-demo (fallback after Nebius Token Factory error)"
                final_matches[pid] = fallback

    # 3) Assemble records and sort.
    eligible_items: list[dict[str, Any]] = []
    disqualified_items: list[dict[str, Any]] = []
    for program in programs:
        pid = program["id"]
        match = final_matches[pid]
        item = {
            "rank": None,
            "program": _public_program(program),
            "match": match,
            "verification": verifier.not_run(),
        }
        if match["eligible"]:
            eligible_items.append(item)
        else:
            disqualified_items.append(item)
    eligible_items.sort(key=_sort_eligible_key)
    disqualified_items.sort(key=_sort_disqualified_key)
    for index, item in enumerate(eligible_items, start=1):
        item["rank"] = index

    # 4) Tavily verification for the top eligible programs (live key only).
    verify_limit = max(0, int(verify_top))
    verification_stats = {
        "requests": 0,
        "verified": 0,
        "needs_review": 0,
        "skipped_no_api_key": 0,
        "not_run": 0,
        "errors": 0,
        "latency_ms": 0,
    }
    if verify_limit:
        for index, item in enumerate(eligible_items[:verify_limit], start=1):
            program = program_by_id[item["program"]["id"]]
            if not tavily_api_key:
                verification = verifier.skipped()
                verification["deadline_check"]["dataset_end"] = program.get("applicationEnd") or None
            else:
                note(f"[tavily] verifying {index}/{min(verify_limit, len(eligible_items))}: {program.get('title', '')[:60]}")
                verification = verifier.verify_program(program, tavily_api_key, post_json=post_json)
                verification_stats["requests"] += 1
                verification_stats["latency_ms"] += int(verification.get("latency_ms") or 0)
            item["verification"] = verification
            status = verification.get("status")
            if status in verification_stats:
                verification_stats[status] += 1
    for item in eligible_items[verify_limit:]:
        verification_stats["not_run"] += 1
    for item in disqualified_items:
        verification_stats["not_run"] += 1

    results = eligible_items + disqualified_items
    top_score = max((item["match"]["score"] for item in eligible_items), default=0)
    counts = {
        "scanned": len(programs),
        "eligible": len(eligible_items),
        "disqualified": len(disqualified_items),
        "top_score": top_score,
        "verification_verified": verification_stats["verified"],
        "verification_skipped_no_api_key": verification_stats["skipped_no_api_key"],
    }

    model_used = live_stats["models"][0] if live_stats["models"] else None
    providers = {
        "apify": {
            "used": bool(apify_meta),
            "actor": apify_meta.get("actor", "kaelbuilds/korea-support-programs"),
            "source": apify_meta.get("source", "unknown"),
            "count": len(programs),
        },
        "nebius_token_factory": {
            "used": live_stats["calls"] > 0,
            "api_base": (nebius_base_url or os.environ.get("NEBIUS_BASE_URL") or matcher.NEBIUS_DEFAULT_BASE_URL),
            "model": model_used,
            "calls": live_stats["calls"],
            "errors": live_stats["errors"],
            "prompt_tokens": live_stats["prompt_tokens"],
            "completion_tokens": live_stats["completion_tokens"],
            "total_tokens": live_stats["total_tokens"],
            "latency_ms": live_stats["latency_ms"],
            "error_messages": live_stats["error_messages"],
        },
        "tavily": {
            "used": verification_stats["requests"] > 0,
            "endpoints": ["/search", "/extract"],
            "requests": verification_stats["requests"],
            "verified": verification_stats["verified"],
            "needs_review": verification_stats["needs_review"],
            "skipped_no_api_key": verification_stats["skipped_no_api_key"],
            "errors": verification_stats["errors"],
            "latency_ms": verification_stats["latency_ms"],
        },
    }

    meta = {
        "tool": "GrantScout",
        "version": __version__,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run_date": run_date.isoformat(),
        "mode": "demo-rule-based" if mode == "demo" else "live-nebius-tokenfactory",
        "llm_used": live_stats["calls"] > 0,
        "disclaimer": DEMO_DISCLAIMER if mode == "demo" else (
            "LIVE MODE: eligibility analysis was produced by Nebius Token Factory via its OpenAI-compatible "
            "inference API (see providers.nebius_token_factory). Rule-engine baseline scores are preserved "
            "under match.rule_baseline. Official-source checks use Tavily Search/Extract where a key was configured."
        ),
        "counts": counts,
        "providers": providers,
        "verification_limit": verify_limit,
    }
    return {
        "meta": meta,
        "profile": profile,
        "results": results,
    }
