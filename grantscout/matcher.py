"""Eligibility matching against a founder profile.

Two modes, always labelled explicitly in the output:

* ``rule-based`` (demo / offline): a deterministic, transparent rule engine
  implemented in this module. No network calls, no LLM.
* ``nebius-tokenfactory`` (live): calls Nebius Token Factory's
  OpenAI-compatible inference API directly for structured eligibility analysis.

The rule engine is also the pre-filter and fallback in live mode so that the
system degrades honestly (errors are reported, never silently disguised).
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from typing import Any, Callable

from . import http_util

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PROVINCE_ALIASES: dict[str, str] = {
    "서울": "서울", "서울특별시": "서울",
    "부산": "부산", "부산광역시": "부산",
    "대구": "대구", "대구광역시": "대구",
    "인천": "인천", "인천광역시": "인천",
    "광주": "광주", "광주광역시": "광주",
    "대전": "대전", "대전광역시": "대전",
    "울산": "울산", "울산광역시": "울산",
    "세종": "세종", "세종특별자치시": "세종",
    "경기": "경기", "경기도": "경기",
    "강원": "강원", "강원특별자치도": "강원", "강원도": "강원",
    "충북": "충북", "충청북도": "충북",
    "충남": "충남", "충청남도": "충남",
    "전북": "전북", "전라북도": "전북", "전북특별자치도": "전북",
    "전남": "전남", "전라남도": "전남",
    "전남광주": "전남광주", "전남광주통합특별시": "전남광주",
    "경북": "경북", "경상북도": "경북",
    "경남": "경남", "경상남도": "경남",
    "제주": "제주", "제주도": "제주", "제주특별자치도": "제주",
}
_SHORT_PROVINCES = [
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
    "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
]
_PROVINCE_SUPPRESS_SUFFIXES = (
    "창조경제혁신센터", "창조경제", "테크노파크", "경제진흥원", "브릿지", "창업보육",
)

# Topic / goal keyword groups used by the transparent rule engine.
TOPIC_AI_TERMS = ["인공지능", "빅데이터", "데이터", "딥테크", "AI"]
TOPIC_SW_TERMS = ["소프트웨어", "ICT", "클라우드", "모바일", "플랫폼", "SaaS", "디지털", "SW"]
TOPIC_BROAD_TERMS = ["초격차", "기술", "로봇", "바이오", "반도체", "에너지", "신산업"]

STARTUP_TERMS = ["창업기업", "스타트업", "초기창업", "예비창업", "창업자", "벤처"]
INVESTMENT_TERMS = ["투자유치", "후속투자", "직접투자", "투자", "TIPS", "팁스", "IR", "피칭", "데모데이"]
COMMERCIAL_TERMS = ["사업화", "R&D", "기술개발", "바우처", "시제품", "크레딧", "액셀러레이팅", "컨설팅", "멘토링", "기술지원"]
GLOBAL_TERMS = ["글로벌", "해외", "수출"]
LEGAL_TERMS = ["법률", "규제", "지식재산", "특허"]

AGRI_TITLE_TERMS = ["농식품", "농업인", "스마트팜", "영농", "어촌", "해양수산", "수산업", "양식업", "어업", "귀농"]
CAFE_TITLE_TERMS = ["카페"]
STOREFRONT_TERMS = ["점포", "임차료", "매장"]

AGE_RANGE_PATTERNS = [
    # "만 18세 이상 ~ 만 40세 미만", "19세 이상 ~ 39세 이하", "만18세 이상 49세 이하"
    re.compile(r"(?:만\s*)?(\d{2})\s*세\s*이상\s*(?:[~～\-–]\s*)?(?:만\s*)?(\d{2})\s*세\s*(이하|미만)"),
    # "19 ~ 39세", "18세~45세"
    re.compile(r"(?<!\d)(\d{2})\s*(?:세)?\s*[~～]\s*(\d{2})\s*세"),
    # "만 40세 이상" (no upper bound)
    re.compile(r"(?:만\s*)?(\d{2})\s*세\s*이상"),
]
FOUNDING_LIMIT_PATTERNS = [
    re.compile(r"(?:창업|업력)\s*후?\s*(\d+)\s*년\s*(이내|미만)"),
    re.compile(r"(\d+)\s*년\s*(이내|미만)\s*(?:창업기업|스타트업|창업자|초기창업)"),
    re.compile(r"(\d+)\s*년\s*이내\s*창업"),
    re.compile(r"(\d+)\s*년이\s*지나지\s*아니한"),
]

# ---------------------------------------------------------------------------
# Nebius Token Factory (live mode)
# ---------------------------------------------------------------------------

NEBIUS_DEFAULT_BASE_URL = "https://api.tokenfactory.nebius.com/v1"
NEBIUS_DEFAULT_MODEL = "Qwen/Qwen3-235B-A22B-Instruct-2507"
NEBIUS_FALLBACK_MODEL = "deepseek-ai/DeepSeek-V3.2"

SYSTEM_PROMPT = """You are GrantScout, an eligibility analyst for Korean government startup support programs.

You receive (1) a founder profile and (2) one Korean support-program announcement record scraped from 기업명당 (BizInfo).
Decide whether the founder is eligible and how well the program fits, using ONLY facts in the supplied records.
Never invent deadlines, requirements, documents or benefits that are not present in the record.

Return ONLY a JSON object with this exact shape (no markdown, no commentary):
{
  "eligible": true or false,
  "score": integer 0-100 (fit score for this founder; 0 if not eligible),
  "disqualifiers": [short English strings, each quoting the Korean evidence],
  "warnings": [short English strings for conditions the founder must verify],
  "reasons": [{"category": "topic|stage|goal|other", "text": "short English reason with Korean keyword evidence"}],
  "checklist": [{"label": "action item", "basis": "announcement|attachment|standard_template|goal_alignment|warning"}],
  "missing_docs": [documents the founder should prepare, English + Korean name when known],
  "deadline": "YYYY-MM-DD" or null,
  "summary_en": one-sentence English summary of the program
}
Scoring guide: topic/industry fit up to 45, stage/eligibility fit (founding age, age limits, entity type) up to 25, alignment with the founder's goals up to 20, deadline urgency up to 10.
If the announcement is an umbrella notice or the deadline is unknown, say so in warnings and set deadline to null.
"""


class LiveMatchError(RuntimeError):
    """Raised when the live Token Factory call fails or returns unusable output."""


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def parse_date(value: Any) -> date | None:
    if not value:
        return None
    text = str(value).strip()
    match = re.match(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})", text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _norm_region(value: str) -> str:
    value = (value or "").strip()
    if value in PROVINCE_ALIASES:
        return PROVINCE_ALIASES[value]
    for alias in sorted(PROVINCE_ALIASES, key=len, reverse=True):
        if alias and alias in value:
            return PROVINCE_ALIASES[alias]
    return value


def _region_set(region: str) -> set[str]:
    if region == "전남광주":
        return {"전남", "광주"}
    return {region} if region else set()


def _contains_term(text: str, term: str) -> bool:
    if not term:
        return False
    if term.isascii():
        pattern = r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])"
        return re.search(pattern, text) is not None
    return term in text


def find_terms(text: str, terms: list[str]) -> list[str]:
    """Return matched terms (longest first, substring duplicates removed)."""
    matched = [t for t in terms if _contains_term(text, t)]
    matched.sort(key=len, reverse=True)
    kept: list[str] = []
    for term in matched:
        if any(term != other and term in other for other in kept):
            continue
        kept.append(term)
    return kept


def _title_region(title: str) -> str | None:
    match = re.match(r"^\s*\[([^\]]+)\]", title)
    if match:
        region = _norm_region(match.group(1))
        if region in _SHORT_PROVINCES or region == "전남광주":
            return region
    return None


def _province_mentions(text: str) -> list[str]:
    """Find province names mentioned as standalone words (not institution names)."""
    found: list[str] = []
    aliases = sorted(PROVINCE_ALIASES, key=len, reverse=True)
    for alias in aliases:
        start = 0
        while True:
            idx = text.find(alias, start)
            if idx == -1:
                break
            start = idx + len(alias)
            before = text[idx - 1] if idx > 0 else " "
            after = text[idx + len(alias):]
            # must be a standalone token (boundaries are non-letters)
            if before.isalpha() and not before.isascii():
                # Korean char directly before means part of a longer word only if
                # it is not a space/punctuation; e.g. "지역여성" -> skip
                continue
            if after and after[0].isalpha() and not after[0].isascii() and not after.startswith(" "):
                # attached Korean suffix; allow only if it's a suppressed institution
                if any(after.startswith(s) for s in _PROVINCE_SUPPRESS_SUFFIXES):
                    continue
                if after[0] in "시군구도":
                    pass
                else:
                    continue
            if any(after.startswith(s) for s in _PROVINCE_SUPPRESS_SUFFIXES):
                continue
            short = PROVINCE_ALIASES[alias]
            if short == "전남광주":
                continue
            if short not in found:
                found.append(short)
    return found


def _parse_age_ranges(text: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    spans: list[tuple[int, int]] = []
    for pattern in AGE_RANGE_PATTERNS:
        for match in pattern.finditer(text):
            if any(not (match.end() <= s or match.start() >= e) for s, e in spans):
                continue
            spans.append((match.start(), match.end()))
            raw = match.group(0).strip()
            lo = int(match.group(1))
            if match.lastindex and match.lastindex >= 2 and match.group(2):
                hi = int(match.group(2))
                exclusive = match.lastindex >= 3 and match.group(3) == "미만"
                if exclusive:
                    hi -= 1
            else:
                lo = int(match.group(1))
                hi = 99
            if lo > hi or not (14 <= lo <= 70) or not (14 <= hi <= 99):
                continue
            results.append({"text": raw, "min": lo, "max": hi})
    return results


def _parse_founding_limits(text: str) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    for pattern in FOUNDING_LIMIT_PATTERNS:
        for match in pattern.finditer(text):
            years = int(match.group(1))
            if 0 < years <= 30:
                results.append({"text": match.group(0).strip(), "years": years})
    return results


def _founding_years(profile: dict[str, Any], run_date: date) -> float | None:
    founded = parse_date(profile.get("founded"))
    if not founded:
        return None
    return round((run_date - founded).days / 365.25, 2)


def _days_left(program: dict[str, Any], run_date: date) -> int | None:
    end = parse_date(program.get("applicationEnd"))
    if end:
        return (end - run_date).days
    stored = program.get("daysLeft")
    return stored if isinstance(stored, int) else None


# ---------------------------------------------------------------------------
# Rule engine
# ---------------------------------------------------------------------------


def _build_text(program: dict[str, Any]) -> str:
    parts = [
        program.get("title") or "",
        program.get("summary") or "",
        " ".join(program.get("hashtags") or []),
        program.get("howToApply") or "",
    ]
    return " ".join(parts)


def evaluate_rules(
    program: dict[str, Any], profile: dict[str, Any], run_date: date
) -> dict[str, Any]:
    """Run the transparent eligibility rules. Returns internal evaluation state."""
    title = program.get("title") or ""
    summary = program.get("summary") or ""
    text = _build_text(program)
    status = program.get("status") or "unknown"
    days_left = _days_left(program, run_date)
    end_date = parse_date(program.get("applicationEnd"))
    profile_region = _norm_region(str(profile.get("region") or ""))
    profile_age = profile.get("age")
    founding_years = _founding_years(profile, run_date)

    disqualifiers: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []

    # --- Deadline gate -----------------------------------------------------
    if status == "closed" or (end_date is not None and end_date < run_date):
        ended = end_date.isoformat() if end_date else "unknown date"
        disqualifiers.append(f"Application closed (period ended {ended})")
    elif days_left == 0:
        warnings.append(f"Closes today ({run_date.isoformat()}) — only same-day submission is possible")
    elif status == "rolling":
        notes.append("Rolling intake (상시 / 예산 소진 시까지): no fixed closing date")
    elif status == "unknown" or end_date is None:
        warnings.append("Deadline not published in the source (status unknown) — check the official announcement")

    # --- Region gate -------------------------------------------------------
    bracket_region = _title_region(title)
    raw_regions = program.get("regions") or []
    allowed_regions: set[str] = set()
    for raw in raw_regions:
        allowed_regions |= _region_set(_norm_region(str(raw)))
    if bracket_region:
        allowed_regions |= _region_set(bracket_region)
    nationwide = bool(program.get("nationwide")) and not raw_regions and not bracket_region

    if not nationwide:
        if allowed_regions and profile_region not in allowed_regions:
            allowed_label = ", ".join(sorted(allowed_regions))
            disqualifiers.append(
                f"Region restricted to {allowed_label} (profile region: {profile_region or 'not set'})"
            )
    else:
        # The source marks it nationwide, but the title may still hint at a local focus.
        for province in _province_mentions(title):
            if province != profile_region:
                warnings.append(
                    f"Title references {province} although the source marks the program nationwide — confirm residency/registration requirements"
                )

    # --- Audience / industry gates -----------------------------------------
    gender = str(profile.get("gender") or "").lower()
    if gender != "female" and re.search(r"여성\s*(?:창업|기업|초기|예비)", text):
        disqualifiers.append("Targets women founders only (여성 창업)")

    if not profile.get("disability") and "장애인" in title:
        disqualifiers.append("Targets founders with disabilities only (장애인 창업)")

    industries = " ".join(str(x) for x in (profile.get("industry") or []))
    if not any(k in industries for k in ["농업", "농식품", "수산", "어업"]):
        agri_hits = [t for t in AGRI_TITLE_TERMS if t in title]
        if agri_hits:
            disqualifiers.append(
                "Agriculture/fishery-focused program (" + ", ".join(agri_hits) + ") — outside the founder's industry"
            )

    entity = str(profile.get("entity_type") or "")
    profile_is_small_business = "소상공인" in industries
    if "소상공인" in title and not profile_is_small_business:
        disqualifiers.append("Targets 소상공인 (small business owners) — profile is a corporation/startup")

    if profile_age is not None and "중장년" in (title + " " + summary) and int(profile_age) < 40:
        disqualifiers.append(f"Targets 중장년 (40+) founders (profile age: {profile_age})")

    if not any(k in industries for k in ["카페", "외식"]):
        cafe_hits = [t for t in CAFE_TITLE_TERMS if t in title]
        if cafe_hits:
            disqualifiers.append(
                "Offline cafe storefront program (카페) — not a fit for an AI/software product"
            )

    if any(t in text for t in STOREFRONT_TERMS) and not any(t in title for t in CAFE_TITLE_TERMS):
        warnings.append("Supports a physical storefront/lease (점포·임차료) — confirm it fits an online/AI product")

    # Age limits (dedupe identical ranges repeated in title/summary)
    age_ranges = _parse_age_ranges(text)
    age_limit_matched: list[str] = []
    if profile_age is not None:
        seen_ranges: set[tuple[int, int]] = set()
        has_middle_aged_gate = any("중장년 (40+)" in d for d in disqualifiers)
        for rng in age_ranges:
            key = (int(rng["min"]), int(rng["max"]))
            if key in seen_ranges:
                continue
            seen_ranges.add(key)
            if not (int(rng["min"]) <= int(profile_age) <= int(rng["max"])):
                if has_middle_aged_gate and key[0] >= 40:
                    continue  # already covered by the 중장년 disqualifier
                disqualifiers.append(
                    f"Age limit {rng['min']}–{rng['max']} ({rng['text']}; profile age: {profile_age})"
                )
            else:
                if rng["text"] not in age_limit_matched:
                    age_limit_matched.append(rng["text"])

    # Founding-age limits
    founding_limits = _parse_founding_limits(text)
    founding_limit_applied: int | None = None
    if founding_limits and founding_years is not None:
        limit = max(item["years"] for item in founding_limits)
        founding_limit_applied = limit
        if founding_years > limit:
            disqualifiers.append(
                f"Founding-age limit: within {limit} year(s) ({founding_limits[0]['text']}; profile is {founding_years} years since founding)"
            )

    # Pre-founder-only hint
    if "예비창업" in title and not any(k in title for k in ["창업기업", "스타트업", "초기창업"]):
        if str(profile.get("founder_status") or "") != "예비창업자":
            warnings.append("Title suggests a pre-founder (예비창업) audience — confirm an operating startup can apply")

    # Umbrella notice hint
    if "통합 공고" in title or "통합공고" in title:
        warnings.append("Umbrella notice: individual programs are announced separately — pick a specific sub-program")

    # --- Scoring -----------------------------------------------------------
    ai_terms = find_terms(text, TOPIC_AI_TERMS)
    sw_terms = find_terms(text, TOPIC_SW_TERMS)
    broad_terms = find_terms(text, TOPIC_BROAD_TERMS)
    topic_fit = 0
    topic_evidence: list[str] = []
    if ai_terms:
        topic_fit += 35
        topic_evidence += ai_terms
    if sw_terms:
        topic_fit += 10
        topic_evidence += sw_terms
    if topic_fit == 0 and broad_terms:
        topic_fit = 10
        topic_evidence += broad_terms
    topic_fit = min(topic_fit, 45)

    startup_terms = find_terms(text, STARTUP_TERMS)
    stage_fit = 0
    if startup_terms:
        stage_fit += 15
    if founding_limits and founding_limit_applied is not None and (founding_years or 0) <= founding_limit_applied:
        stage_fit += 5
    if age_limit_matched:
        stage_fit += 5
    if not age_ranges and not founding_limits and not disqualifiers and not startup_terms:
        stage_fit += 5
    stage_fit = min(stage_fit, 25)

    investment_terms = find_terms(text, INVESTMENT_TERMS)
    commercial_terms = find_terms(text, COMMERCIAL_TERMS)
    global_terms = find_terms(text, GLOBAL_TERMS)
    legal_terms = find_terms(text, LEGAL_TERMS)
    goal_fit = 0
    if investment_terms:
        goal_fit += 8
    if commercial_terms:
        goal_fit += 7
    if global_terms:
        goal_fit += 3
    if legal_terms:
        goal_fit += 2
    goal_fit = min(goal_fit, 20)

    if status == "rolling":
        urgency = 6
    elif days_left is None:
        urgency = 4
    elif days_left <= 3:
        urgency = 10
    elif days_left <= 7:
        urgency = 9
    elif days_left <= 14:
        urgency = 8
    elif days_left <= 30:
        urgency = 6
    else:
        urgency = 4

    breakdown = {
        "topic_fit": topic_fit,
        "stage_fit": stage_fit,
        "goal_fit": goal_fit,
        "urgency": urgency,
    }
    fit_score = sum(breakdown.values())
    eligible = not disqualifiers
    score = fit_score if eligible else 0

    # --- Reasons -----------------------------------------------------------
    reasons: list[dict[str, str]] = []
    if topic_evidence:
        reasons.append({
            "category": "topic",
            "text": "Topic match (" + ", ".join(topic_evidence[:5]) + ")",
        })
    if startup_terms:
        reasons.append({
            "category": "stage",
            "text": "Open to startups (matched: " + ", ".join(startup_terms[:4]) + ")",
        })
    if founding_limit_applied is not None and founding_years is not None and founding_years <= founding_limit_applied:
        reasons.append({
            "category": "stage",
            "text": f"Founding-age window {founding_limit_applied} year(s) — profile is {founding_years} year(s) since founding",
        })
    if age_limit_matched:
        reasons.append({
            "category": "stage",
            "text": f"Age requirement met ({age_limit_matched[0]}; profile age: {profile_age})",
        })
    if investment_terms:
        reasons.append({
            "category": "goal",
            "text": "Investment/IR support (matched: " + ", ".join(investment_terms[:5]) + ")",
        })
    if commercial_terms:
        reasons.append({
            "category": "goal",
            "text": "Commercialisation/consulting support (matched: " + ", ".join(commercial_terms[:5]) + ")",
        })
    if global_terms:
        reasons.append({
            "category": "goal",
            "text": "Global/export angle (matched: " + ", ".join(global_terms[:4]) + ")",
        })
    if legal_terms:
        reasons.append({
            "category": "goal",
            "text": "Legal/regulatory support (matched: " + ", ".join(legal_terms[:4]) + ")",
        })

    # --- Checklist & documents --------------------------------------------
    checklist: list[dict[str, str]] = []
    deadline_label = (
        f"{program.get('applicationEnd')} (D-{days_left})"
        if program.get("applicationEnd") and days_left is not None
        else (program.get("applicationPeriod") or "deadline not published")
    )
    checklist.append({"label": f"Submit before {deadline_label}", "basis": "announcement"})
    if program.get("howToApply"):
        checklist.append({"label": f"Apply via: {program['howToApply']}", "basis": "announcement"})
    for attachment in (program.get("attachments") or [])[:6]:
        checklist.append({"label": f"Download and read: {attachment.get('name', 'attachment')}", "basis": "attachment"})
    if "사업계획서" in text:
        checklist.append({"label": "Prepare a business plan (사업계획서) — mentioned in the announcement", "basis": "announcement"})
    if investment_terms:
        checklist.append({"label": "Prepare an IR deck / one-page company profile for screening", "basis": "goal_alignment"})
    if legal_terms:
        checklist.append({"label": "List your legal/regulatory questions for the consultation", "basis": "goal_alignment"})
    if warnings:
        checklist.append({"label": "Verify the flagged eligibility questions against the official announcement", "basis": "warning"})
    if program.get("contact"):
        checklist.append({"label": f"Questions: {program['contact']}", "basis": "announcement"})

    missing_docs = [
        "사업자등록증명 (Certificate of Business Registration)",
        "대표자 신분증 (Founder ID)",
        "최근 재무제표 또는 부가가치세 과세표준증명 (Recent financials; zero-revenue startups should ask the agency what to submit)",
    ]
    if entity and "법인" in entity:
        missing_docs.insert(1, "법인등기부등본 (Corporate Registry Extract)")
    if founding_limit_applied is not None:
        missing_docs.append("창업일 증빙 (e.g. 법인등기부등본 / 창업기업 확인서)")
    if "사업계획서" in text:
        missing_docs.append("사업계획서 (Business plan)")
    if investment_terms:
        missing_docs.append("IR deck / company introduction (투자유치 programs)")
    if any("신청서" in (a.get("name") or "") for a in (program.get("attachments") or [])):
        missing_docs.append("Application form from the attachment (신청서 양식)")

    return {
        "eligible": eligible,
        "score": int(score),
        "fit_score": int(fit_score),
        "breakdown": breakdown,
        "days_left": days_left,
        "disqualifiers": disqualifiers,
        "warnings": warnings,
        "notes": notes,
        "reasons": reasons,
        "checklist": checklist,
        "missing_docs": missing_docs,
    }


def match_rule_based(
    program: dict[str, Any], profile: dict[str, Any], run_date: date
) -> dict[str, Any]:
    """Produce the public match record for offline/demo mode."""
    internal = evaluate_rules(program, profile, run_date)
    return {
        "program_id": program.get("id"),
        "eligible": internal["eligible"],
        "score": internal["score"],
        "fit_score": internal["fit_score"],
        "bucket": "eligible" if internal["eligible"] else "disqualified",
        "breakdown": internal["breakdown"],
        "days_left": internal["days_left"],
        "disqualifiers": internal["disqualifiers"],
        "warnings": internal["warnings"],
        "notes": internal["notes"],
        "reasons": internal["reasons"],
        "checklist": internal["checklist"],
        "missing_docs": internal["missing_docs"],
        "method": "rule-based-demo (deterministic; no LLM call)",
    }


# ---------------------------------------------------------------------------
# Live mode: Nebius Token Factory (OpenAI-compatible chat completions)
# ---------------------------------------------------------------------------


def _program_for_prompt(program: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": program.get("id"),
        "title": program.get("title"),
        "url": program.get("url"),
        "ministry": program.get("ministry"),
        "agency": program.get("agency"),
        "category": program.get("category"),
        "applicationStart": program.get("applicationStart"),
        "applicationEnd": program.get("applicationEnd"),
        "applicationPeriod": program.get("applicationPeriod"),
        "status": program.get("status"),
        "regions": program.get("regions"),
        "nationwide": program.get("nationwide"),
        "hashtags": (program.get("hashtags") or [])[:20],
        "summary": program.get("summary"),
        "howToApply": program.get("howToApply"),
        "contact": program.get("contact"),
        "attachments": [a.get("name") for a in (program.get("attachments") or [])],
    }


def _extract_json_object(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end <= start:
            raise LiveMatchError("Model response did not contain a JSON object")
        try:
            value = json.loads(cleaned[start:end + 1])
        except json.JSONDecodeError as exc:
            raise LiveMatchError(f"Model response was not valid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise LiveMatchError("Model response JSON was not an object")
    return value


def _as_str_list(value: Any, limit: int = 20) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()][:limit]


def _normalize_llm_payload(obj: dict[str, Any]) -> dict[str, Any]:
    if "eligible" not in obj or "score" not in obj:
        raise LiveMatchError("Model JSON is missing required 'eligible' or 'score' fields")
    try:
        score = int(round(float(obj.get("score", 0))))
    except (TypeError, ValueError) as exc:
        raise LiveMatchError("Model 'score' is not numeric") from exc
    score = max(0, min(100, score))
    eligible = bool(obj.get("eligible"))
    reasons: list[dict[str, str]] = []
    raw_reasons = obj.get("reasons")
    if isinstance(raw_reasons, list):
        for item in raw_reasons[:12]:
            if isinstance(item, dict) and item.get("text"):
                reasons.append({
                    "category": str(item.get("category") or "other"),
                    "text": str(item.get("text")),
                })
            elif isinstance(item, str) and item.strip():
                reasons.append({"category": "other", "text": item.strip()})
    checklist: list[dict[str, str]] = []
    raw_checklist = obj.get("checklist")
    if isinstance(raw_checklist, list):
        for item in raw_checklist[:15]:
            if isinstance(item, dict) and item.get("label"):
                checklist.append({
                    "label": str(item.get("label")),
                    "basis": str(item.get("basis") or "announcement"),
                })
            elif isinstance(item, str) and item.strip():
                checklist.append({"label": item.strip(), "basis": "announcement"})
    deadline = obj.get("deadline")
    if deadline is not None and not isinstance(deadline, str):
        deadline = str(deadline)
    return {
        "eligible": eligible,
        "score": score,
        "disqualifiers": _as_str_list(obj.get("disqualifiers")),
        "warnings": _as_str_list(obj.get("warnings")),
        "reasons": reasons,
        "checklist": checklist,
        "missing_docs": _as_str_list(obj.get("missing_docs")),
        "deadline": deadline,
        "summary_en": str(obj.get("summary_en") or "").strip(),
    }


def _call_nebius(
    model: str,
    user_content: str,
    api_key: str,
    base_url: str,
    post_json: Callable[..., tuple[Any, int]],
    timeout: float,
) -> tuple[dict[str, Any], dict[str, Any]]:
    url = base_url.rstrip("/") + "/chat/completions"
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.1,
        "max_tokens": 1400,
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        data, latency_ms = post_json(url, payload, headers=headers, timeout=timeout)
    except http_util.HttpError as exc:
        # Some deployments reject response_format; retry once without it.
        if exc.status == 400 and "response_format" in str(exc).lower():
            payload.pop("response_format", None)
            data, latency_ms = post_json(url, payload, headers=headers, timeout=timeout)
        else:
            raise
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LiveMatchError("Token Factory response did not contain choices[0].message.content") from exc
    parsed = _extract_json_object(content)
    normalized = _normalize_llm_payload(parsed)
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    stats = {
        "model": model,
        "latency_ms": latency_ms,
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or 0),
    }
    return normalized, stats


def match_live_program(
    program: dict[str, Any],
    profile: dict[str, Any],
    run_date: date,
    api_key: str,
    model: str | None = None,
    fallback_model: str | None = None,
    base_url: str | None = None,
    post_json: Callable[..., tuple[Any, int]] = http_util.post_json,
    timeout: float = 60.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Analyse one program with Nebius Token Factory, keeping the rule baseline."""
    base = match_rule_based(program, profile, run_date)
    model = model or os.environ.get("NEBIUS_MODEL") or NEBIUS_DEFAULT_MODEL
    fallback_model = fallback_model if fallback_model is not None else os.environ.get("NEBIUS_FALLBACK_MODEL", NEBIUS_FALLBACK_MODEL)
    base_url = base_url or os.environ.get("NEBIUS_BASE_URL") or NEBIUS_DEFAULT_BASE_URL

    user_payload = {
        "today": run_date.isoformat(),
        "founder_profile": profile,
        "program": _program_for_prompt(program),
        "rule_baseline": {
            "eligible": base["eligible"],
            "score": base["score"],
            "breakdown": base["breakdown"],
            "disqualifiers": base["disqualifiers"],
            "warnings": base["warnings"],
        },
    }
    user_content = json.dumps(user_payload, ensure_ascii=False)

    models = [model]
    if fallback_model and fallback_model != model:
        models.append(fallback_model)
    errors: list[str] = []
    normalized: dict[str, Any] | None = None
    stats: dict[str, Any] | None = None
    for candidate in models:
        try:
            normalized, stats = _call_nebius(
                candidate, user_content, api_key, base_url, post_json, timeout
            )
            break
        except (http_util.HttpError, LiveMatchError) as exc:
            errors.append(f"{candidate}: {exc}")
    if normalized is None or stats is None:
        raise LiveMatchError("; ".join(errors))

    result = dict(base)
    result.update({
        "eligible": normalized["eligible"],
        "score": normalized["score"],
        "bucket": "eligible" if normalized["eligible"] else "disqualified",
        "disqualifiers": normalized["disqualifiers"],
        "warnings": normalized["warnings"],
        "reasons": normalized["reasons"],
        "checklist": normalized["checklist"],
        "missing_docs": normalized["missing_docs"],
        "method": f"nebius-tokenfactory:{stats['model']}",
        "llm": {
            "model": stats["model"],
            "summary_en": normalized["summary_en"],
            "deadline": normalized["deadline"],
            "latency_ms": stats["latency_ms"],
            "usage": {
                "prompt_tokens": stats["prompt_tokens"],
                "completion_tokens": stats["completion_tokens"],
                "total_tokens": stats["total_tokens"],
            },
        },
        "rule_baseline": {
            "eligible": base["eligible"],
            "score": base["score"],
            "fit_score": base["fit_score"],
            "breakdown": base["breakdown"],
            "disqualifiers": base["disqualifiers"],
        },
    })
    return result, stats
