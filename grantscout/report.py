"""HTML + JSON report rendering (self-contained, no external assets)."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

_CSS = """
:root{--bg:#f3f5fa;--card:#ffffff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--brand:#1d4ed8;--brand2:#0f172a;--ok:#059669;--warn:#b45309;--bad:#b91c1c;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans KR","Apple SD Gothic Neo",sans-serif;line-height:1.55;font-size:15px}
a{color:var(--brand);text-decoration:none} a:hover{text-decoration:underline}
.wrap{max-width:1180px;margin:0 auto;padding:0 22px 60px}
.hero{background:linear-gradient(135deg,#0b1220 0%,#1e3a8a 60%,#2563eb 100%);color:#fff;padding:34px 0 30px;margin-bottom:22px}
.hero .wrap{padding-bottom:0}
.brandline{display:flex;align-items:center;gap:12px}
.logo{width:40px;height:40px;border-radius:10px;background:#fff;color:#1d4ed8;font-weight:800;display:flex;align-items:center;justify-content:center;font-size:16px;letter-spacing:.5px}
h1{margin:0;font-size:30px;letter-spacing:-.02em}
.tag{margin:4px 0 0;color:#cbd5f5;font-size:14px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}
.chip{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.22);color:#fff;border-radius:999px;padding:3px 11px;font-size:12.5px}
.chip.demo{background:#f59e0b;border-color:#f59e0b;color:#1c1300;font-weight:700}
.chip.live{background:#10b981;border-color:#10b981;color:#022c1b;font-weight:700}
.banner{border-radius:12px;padding:13px 16px;margin:0 0 18px;font-size:13.5px;border:1px solid}
.banner.demo{background:#fff8e6;border-color:#f5c26b;color:#5b3a00}
.banner.live{background:#e8f8f1;border-color:#7bd3ae;color:#064e33}
.banner b{font-weight:700}
.grid{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:18px}
@media(max-width:900px){.grid{grid-template-columns:repeat(2,1fr)}}
.stat{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:13px 15px}
.stat .k{font-size:11.5px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);font-weight:700}
.stat .v{font-size:25px;font-weight:800;letter-spacing:-.02em;margin-top:2px}
.stat .s{font-size:12px;color:var(--muted)}
.providers{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:20px}
@media(max-width:900px){.providers{grid-template-columns:1fr}}
.prov{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;font-size:12.5px}
.prov .n{font-weight:700;font-size:13px;display:flex;align-items:center;gap:7px}
.dot{width:8px;height:8px;border-radius:50%;display:inline-block;background:#94a3b8}
.dot.on{background:#10b981}.dot.off{background:#f59e0b}
.prov .d{color:var(--muted);margin-top:4px}
.section{margin-top:26px}
.section h2{font-size:20px;margin:0 0 4px;letter-spacing:-.01em}
.section .sub{color:var(--muted);font-size:13px;margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-bottom:14px;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.card.ranked{border-left:4px solid #cbd5e1}
.card.ranked.top{border-left-color:#10b981}
.cardhead{display:flex;gap:14px;align-items:flex-start}
.rank{flex:0 0 auto;width:36px;height:36px;border-radius:10px;background:#eef2ff;color:#1e3a8a;font-weight:800;display:flex;align-items:center;justify-content:center;font-size:15px}
.titleblock{flex:1 1 auto;min-width:0}
.ptitle{font-size:17.5px;font-weight:750;margin:0 0 3px;letter-spacing:-.01em;word-break:keep-all}
.pmeta{color:var(--muted);font-size:12.8px}
.scorebox{flex:0 0 auto;text-align:right;min-width:112px}
.score{font-size:32px;font-weight:800;letter-spacing:-.03em;line-height:1}
.score small{font-size:12px;color:var(--muted);font-weight:600}
.score.good{color:var(--ok)} .score.mid{color:var(--brand)} .score.low{color:#64748b}
.bd{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:12px 0 4px}
.bd .item{background:#f8fafc;border:1px solid var(--line);border-radius:9px;padding:7px 9px;font-size:11.5px;color:var(--muted)}
.bd .item b{display:block;color:var(--ink);font-size:14px;font-weight:700}
.badges{display:flex;flex-wrap:wrap;gap:6px;margin:9px 0 0}
.badge{font-size:11.5px;border-radius:999px;padding:2px 9px;border:1px solid var(--line);background:#f8fafc;color:#334155;font-weight:650}
.badge.dday{background:#eff6ff;border-color:#bfdbfe;color:#1e40af}
.badge.ok{background:#ecfdf5;border-color:#a7f3d0;color:#065f46}
.badge.warn{background:#fffbeb;border-color:#fcd34d;color:#78350f}
.badge.bad{background:#fef2f2;border-color:#fecaca;color:#991b1b}
.badge.muted{color:#64748b}
.summary{margin:12px 0 0;font-size:13.5px;color:#334155;background:#f8fafc;border:1px solid var(--line);border-radius:10px;padding:10px 12px;white-space:pre-wrap;word-break:keep-all}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:14px}
@media(max-width:900px){.cols{grid-template-columns:1fr}}
h4{margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
ul.clean{margin:0;padding-left:18px;font-size:13.3px}
ul.clean li{margin:3px 0}
ol.check{margin:0;padding-left:20px;font-size:13.2px}
ol.check li{margin:3px 0}
.basis{font-size:10.5px;color:#64748b;border:1px solid var(--line);border-radius:5px;padding:0 4px;margin-left:4px;white-space:nowrap}
.warnlist{margin:0;padding-left:18px;font-size:13.2px;color:#78350f}
.notelist{margin:6px 0 0;padding-left:18px;font-size:13px;color:#475569}
.docs{margin-top:12px;font-size:12.8px}
.docs span.doc{display:inline-block;background:#f1f5f9;border:1px solid var(--line);border-radius:7px;padding:2px 8px;margin:2px 4px 2px 0}
.verify{margin-top:13px;border-top:1px dashed var(--line);padding-top:11px;font-size:12.8px}
.verify .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.verify a{word-break:break-all}
.cite{margin:4px 0 0;padding-left:18px;font-size:12.5px}
.actions{margin-top:12px;display:flex;flex-wrap:wrap;gap:8px}
.btn{display:inline-block;border-radius:9px;padding:6px 13px;font-size:12.8px;font-weight:650;border:1px solid #cbd5e1;background:#fff;color:#0f172a}
.btn.primary{background:var(--brand);border-color:var(--brand);color:#fff}
table.dq{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;font-size:12.8px}
table.dq th{background:#f8fafc;text-align:left;padding:9px 11px;font-size:11.5px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);border-bottom:1px solid var(--line)}
table.dq td{padding:9px 11px;border-bottom:1px solid var(--line);vertical-align:top}
table.dq tr:last-child td{border-bottom:0}
table.dq td.t{font-weight:650;min-width:280px}
table.dq td.reason{color:#7f1d1d}
.profile{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
@media(max-width:900px){.profile{grid-template-columns:repeat(2,1fr)}}
.pf{background:#f8fafc;border:1px solid var(--line);border-radius:9px;padding:8px 10px;font-size:12px;color:var(--muted)}
.pf b{display:block;color:var(--ink);font-size:13.5px;font-weight:650}
footer{margin-top:30px;color:var(--muted);font-size:12px;border-top:1px solid var(--line);padding-top:14px}
details summary{cursor:pointer;color:var(--brand);font-size:12.8px}
"""


def esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _score_class(score: Any) -> str:
    try:
        value = int(score)
    except (TypeError, ValueError):
        return "low"
    if value >= 70:
        return "good"
    if value >= 45:
        return "mid"
    return "low"


def _deadline_badge(match: dict[str, Any], program: dict[str, Any]) -> str:
    days = match.get("days_left")
    status = program.get("status")
    if isinstance(days, int):
        if days < 0:
            return f'<span class="badge bad">D+{abs(days)} closed</span>'
        if days == 0:
            return '<span class="badge bad">D-0 closes today</span>'
        cls = "warn" if days <= 7 else "dday"
        return f'<span class="badge {cls}">D-{days}</span>'
    if status == "rolling":
        return '<span class="badge muted">Rolling intake</span>'
    return '<span class="badge muted">Deadline unknown</span>'


def _verification_block(verification: dict[str, Any]) -> str:
    status = verification.get("status")
    if status == "skipped_no_api_key":
        pill = '<span class="badge muted">Tavily: skipped — no API key</span>'
        note = esc(verification.get("note") or "")
        return f'<div class="verify"><div class="row">{pill}<span>{note}</span></div></div>'
    if status == "not_run":
        return f'<div class="verify"><div class="row"><span class="badge muted">Tavily: not run</span><span>{esc(verification.get("note") or "")}</span></div></div>'
    if status == "error":
        return f'<div class="verify"><div class="row"><span class="badge bad">Tavily: error</span><span>{esc(verification.get("error") or "")}</span></div></div>'
    if status == "verified":
        pill = '<span class="badge ok">Tavily: official source verified</span>'
    elif status == "needs_review":
        pill = '<span class="badge warn">Tavily: needs review</span>'
    else:
        pill = '<span class="badge muted">Tavily: no results</span>'
    deadline_check = verification.get("deadline_check") or {}
    parts = [f'<div class="row">{pill}']
    if deadline_check.get("match") is True:
        parts.append('<span class="badge ok">Deadline matched in page text</span>')
    elif deadline_check.get("match") is False:
        parts.append('<span class="badge bad">Deadline mismatch</span>')
    parts.append("</div>")
    parts.append(f'<div style="margin-top:5px;color:#475569">{esc(deadline_check.get("note") or "")}</div>')
    citations = verification.get("citations") or []
    if citations:
        items = []
        for citation in citations[:4]:
            flag = "official" if citation.get("is_official") else "web"
            items.append(
                f'<li>[{esc(flag)}] <a href="{esc(citation.get("url"))}" target="_blank" rel="noopener noreferrer">'
                f'{esc(citation.get("title") or citation.get("url"))}</a> '
                f'<span style="color:#64748b">({esc(citation.get("domain"))})</span></li>'
            )
        parts.append('<ul class="cite">' + "".join(items) + "</ul>")
    return '<div class="verify">' + "".join(parts) + "</div>"


def _render_checklist(checklist: list[dict[str, Any]]) -> str:
    if not checklist:
        return ""
    rows = []
    for entry in checklist:
        label = entry.get("label") if isinstance(entry, dict) else str(entry)
        basis = entry.get("basis") if isinstance(entry, dict) else ""
        basis_html = f'<span class="basis">{esc(basis)}</span>' if basis else ""
        rows.append(f"<li>{esc(label)}{basis_html}</li>")
    return '<h4>Application checklist</h4><ol class="check">' + "".join(rows) + "</ol>"


def _render_program_card(item: dict[str, Any], meta: dict[str, Any]) -> str:
    program = item["program"]
    match = item["match"]
    verification = item.get("verification") or {}
    rank = item.get("rank") or "-"
    score = match.get("score", 0)
    top_class = " top" if isinstance(rank, int) and rank <= 3 else ""
    is_live = "nebius-tokenfactory" in (match.get("method") or "")

    breakdown = match.get("breakdown") or {}
    breakdown_html = ""
    if is_live:
        baseline = match.get("rule_baseline") or {}
        llm = match.get("llm") or {}
        summary_en = llm.get("summary_en")
        usage = llm.get("usage") or {}
        breakdown_html = (
            '<div class="bd">'
            f'<div class="item">LLM score<b>{esc(score)} / 100</b></div>'
            f'<div class="item">Rule baseline<b>{esc(baseline.get("score", "-"))} / 100</b></div>'
            f'<div class="item">Tokens<b>{esc(usage.get("total_tokens", "-"))}</b></div>'
            f'<div class="item">Latency<b>{esc(llm.get("latency_ms", "-"))} ms</b></div>'
            '</div>'
        )
        if summary_en:
            breakdown_html += f'<div class="summary"><b>LLM summary:</b> {esc(summary_en)}</div>'
    elif breakdown:
        breakdown_html = (
            '<div class="bd">'
            f'<div class="item">Topic fit<b>{esc(breakdown.get("topic_fit", 0))} / 45</b></div>'
            f'<div class="item">Stage fit<b>{esc(breakdown.get("stage_fit", 0))} / 25</b></div>'
            f'<div class="item">Goal fit<b>{esc(breakdown.get("goal_fit", 0))} / 20</b></div>'
            f'<div class="item">Urgency<b>{esc(breakdown.get("urgency", 0))} / 10</b></div>'
            '</div>'
        )

    reasons = match.get("reasons") or []
    reasons_html = ""
    if reasons:
        lis = []
        for reason in reasons:
            text = reason.get("text") if isinstance(reason, dict) else str(reason)
            lis.append(f"<li>{esc(text)}</li>")
        reasons_html = '<div><h4>Why it fits</h4><ul class="clean">' + "".join(lis) + "</ul></div>"

    warnings = match.get("warnings") or []
    warnings_html = ""
    if warnings:
        lis = "".join(f"<li>{esc(w)}</li>" for w in warnings)
        warnings_html = '<div><h4 style="color:#b45309">Check before applying</h4><ul class="warnlist">' + lis + "</ul></div>"

    notes = match.get("notes") or []
    notes_html = ""
    if notes:
        notes_html = '<ul class="notelist">' + "".join(f"<li>{esc(n)}</li>" for n in notes) + "</ul>"

    checklist_html = _render_checklist(match.get("checklist") or [])
    docs = match.get("missing_docs") or []
    docs_html = ""
    if docs:
        docs_html = '<div class="docs"><h4>Documents to prepare</h4>' + "".join(
            f'<span class="doc">{esc(d)}</span>' for d in docs
        ) + "</div>"

    cite_link = verification.get("official_source_url")
    links = []
    if program.get("url"):
        links.append(f'<a class="btn primary" href="{esc(program["url"])}" target="_blank" rel="noopener noreferrer">Open announcement (BizInfo)</a>')
    if cite_link:
        links.append(f'<a class="btn" href="{esc(cite_link)}" target="_blank" rel="noopener noreferrer">Official source (Tavily)</a>')

    summary = (program.get("summary") or "").strip()
    if len(summary) > 520:
        summary = summary[:520].rstrip() + " …"

    method = match.get("method") or ""
    method_badge = '<span class="badge ok">Nebius Token Factory</span>' if is_live else '<span class="badge muted">Rule engine (demo)</span>'

    return f"""
<div class="card ranked{top_class}">
  <div class="cardhead">
    <div class="rank">#{esc(rank)}</div>
    <div class="titleblock">
      <div class="ptitle">{esc(program.get("title"))}</div>
      <div class="pmeta">{esc(program.get("ministry"))} · {esc(program.get("agency"))} · {esc(program.get("category"))}</div>
      <div class="badges">
        {_deadline_badge(match, program)}
        <span class="badge">Period: {esc(program.get("applicationPeriod") or "n/a")}</span>
        <span class="badge">{esc("Nationwide" if program.get("nationwide") else " / ".join(program.get("regions") or []))}</span>
        {method_badge}
      </div>
    </div>
    <div class="scorebox">
      <div class="score {_score_class(score)}">{esc(score)}<small>/100</small></div>
      <div class="pmeta">fit score</div>
    </div>
  </div>
  {breakdown_html}
  <div class="summary">{esc(summary)}</div>
  <div class="cols">
    {reasons_html}
    {warnings_html}
  </div>
  {notes_html}
  <div class="cols">
    <div>{checklist_html}</div>
    <div>{docs_html}</div>
  </div>
  {_verification_block(verification)}
  <div class="actions">{''.join(links)}</div>
</div>"""


def _render_disqualified_table(items: list[dict[str, Any]]) -> str:
    if not items:
        return ""
    rows = []
    for item in items:
        program = item["program"]
        match = item["match"]
        reasons = "<br>".join(esc(r) for r in (match.get("disqualifiers") or []))
        rows.append(
            "<tr>"
            f'<td class="t"><a href="{esc(program.get("url"))}" target="_blank" rel="noopener noreferrer">{esc(program.get("title"))}</a>'
            f'<div style="color:#64748b;font-weight:400;margin-top:3px">{esc(program.get("agency"))}</div></td>'
            f'<td>{esc(program.get("applicationPeriod") or "n/a")}</td>'
            f'<td style="text-align:right">{esc(match.get("fit_score", 0))}</td>'
            f'<td class="reason">{reasons}</td>'
            "</tr>"
        )
    return (
        '<div class="section"><h2>Disqualified programs</h2>'
        f'<div class="sub">{len(items)} program(s) excluded by a hard eligibility rule. "Fit" is the raw rule score before disqualification.</div>'
        '<table class="dq"><thead><tr><th>Program</th><th>Application period</th><th style="text-align:right">Fit</th><th>Disqualifier(s)</th></tr></thead>'
        "<tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def render_html(payload: dict[str, Any]) -> str:
    meta = payload["meta"]
    profile = payload["profile"]
    results = payload["results"]
    eligible = [r for r in results if r["match"]["eligible"]]
    disqualified = [r for r in results if not r["match"]["eligible"]]
    counts = meta.get("counts", {})
    providers = meta.get("providers", {})
    is_demo = meta.get("mode") == "demo-rule-based"

    mode_chip = '<span class="chip demo">DEMO · rule engine · no LLM</span>' if is_demo else '<span class="chip live">LIVE · Nebius Token Factory</span>'
    if is_demo:
        banner = (
            '<div class="banner demo"><b>Offline demo mode.</b> No LLM calls and no web verification were made. '
            'Every score, reason and disqualifier below was computed by GrantScout\'s deterministic rule engine '
            '(grantscout/matcher.py). Tavily verification is skipped because <code>TAVILY_API_KEY</code> is not set. '
            'Set <code>NEBIUS_API_KEY</code> and <code>TAVILY_API_KEY</code> to run the live pipeline.</div>'
        )
    else:
        banner = (
            '<div class="banner live"><b>Live mode.</b> Eligibility analysis was produced by Nebius Token Factory '
            '(OpenAI-compatible inference API). Rule-engine baselines are preserved per card. Official-source checks '
            'use Tavily Search/Extract when a key is configured.</div>'
        )

    nebius = providers.get("nebius_token_factory", {})
    tavily = providers.get("tavily", {})
    apify = providers.get("apify", {})

    apify_dot = "on" if apify.get("used") else "off"
    nebius_dot = "on" if nebius.get("used") else "off"
    tavily_dot = "on" if tavily.get("used") else "off"

    verified_count = counts.get("verification_verified", 0)
    tavily_sub = (
        f"Tavily verified: {verified_count}" if tavily.get("used")
        else "0 — skipped (no TAVILY_API_KEY)"
    )

    profile_html = f"""
<div class="card">
  <div class="cardhead" style="margin-bottom:10px">
    <div class="titleblock">
      <div class="ptitle" style="font-size:16px">Founder profile</div>
      <div class="pmeta">Supplied as JSON to the matcher; the offline demo profile is fictional.</div>
    </div>
  </div>
  <div class="profile">
    <div class="pf">Name<b>{esc(profile.get("display_name") or profile.get("name") or "n/a")}</b></div>
    <div class="pf">Company<b>{esc(profile.get("company_name") or "n/a")}</b></div>
    <div class="pf">Region<b>{esc(profile.get("region") or "n/a")}</b></div>
    <div class="pf">Founded<b>{esc(profile.get("founded") or "n/a")}</b></div>
    <div class="pf">Industry<b>{esc(", ".join(profile.get("industry") or []) or "n/a")}</b></div>
    <div class="pf">Entity<b>{esc(profile.get("entity_type") or "n/a")}</b></div>
    <div class="pf">Founder age<b>{esc(profile.get("age") or "n/a")}</b></div>
    <div class="pf">Goals<b>{esc(", ".join(profile.get("goals") or []) or "n/a")}</b></div>
  </div>
</div>"""

    cards_html = "".join(_render_program_card(item, meta) for item in eligible)
    if not eligible:
        cards_html = '<div class="card">No eligible programs were found for this profile in the current dataset.</div>'

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GrantScout report — {esc(meta.get("run_date"))} ({esc(meta.get("mode"))})</title>
<style>{_CSS}</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="brandline">
      <div class="logo">GS</div>
      <div>
        <h1>GrantScout</h1>
        <p class="tag">Korean government support programs, matched to your startup — with receipts.</p>
      </div>
    </div>
    <div class="chips">
      {mode_chip}
      <span class="chip">Run date: {esc(meta.get("run_date"))}</span>
      <span class="chip">Programs scanned: {esc(counts.get("scanned", 0))}</span>
      <span class="chip">Generated: {esc(meta.get("generated_at"))}</span>
      <span class="chip">v{esc(meta.get("version"))}</span>
    </div>
  </div>
</header>

<div class="wrap">
  {banner}

  <div class="grid">
    <div class="stat"><div class="k">Scanned</div><div class="v">{esc(counts.get("scanned", 0))}</div><div class="s">open startup programs</div></div>
    <div class="stat"><div class="k">Eligible</div><div class="v" style="color:var(--ok)">{esc(counts.get("eligible", 0))}</div><div class="s">passed every hard rule</div></div>
    <div class="stat"><div class="k">Disqualified</div><div class="v" style="color:var(--bad)">{esc(counts.get("disqualified", 0))}</div><div class="s">with explicit reasons</div></div>
    <div class="stat"><div class="k">Top score</div><div class="v" style="color:var(--brand)">{esc(counts.get("top_score", 0))}</div><div class="s">best fit / 100</div></div>
    <div class="stat"><div class="k">Sources verified</div><div class="v">{esc(verified_count)}</div><div class="s">{esc(tavily_sub)}</div></div>
  </div>

  <div class="providers">
    <div class="prov"><div class="n"><span class="dot {apify_dot}"></span>Apify · korea-support-programs</div>
      <div class="d">{esc(apify.get("source"))} · {esc(apify.get("count"))} records · actor {esc(apify.get("actor"))}</div></div>
    <div class="prov"><div class="n"><span class="dot {nebius_dot}"></span>Nebius Token Factory</div>
      <div class="d">{"model " + esc(nebius.get("model")) + " · " + esc(nebius.get("calls")) + " call(s) · " + esc(nebius.get("total_tokens")) + " tokens" if nebius.get("used") else "not used in this run (demo rule engine)"}</div></div>
    <div class="prov"><div class="n"><span class="dot {tavily_dot}"></span>Tavily Search / Extract</div>
      <div class="d">{esc(tavily.get("requests", 0))} request(s) · verified {esc(tavily.get("verified", 0))} · skipped {esc(tavily.get("skipped_no_api_key", 0))}</div></div>
  </div>

  {profile_html}

  <div class="section">
    <h2>Ranked shortlist — eligible programs</h2>
    <div class="sub">{len(eligible)} of {counts.get("scanned", 0)} programs passed the hard eligibility rules, ordered by fit score. Read the official announcement before applying.</div>
    {cards_html}
  </div>

  {_render_disqualified_table(disqualified)}

  <footer>
    Generated by GrantScout v{esc(meta.get("version"))} · Data source: Apify Actor <a href="https://apify.com/kaelbuilds/korea-support-programs" target="_blank" rel="noopener noreferrer">kaelbuilds/korea-support-programs</a> (기업마당 BizInfo) · MIT License · Informational only, not legal or financial advice.
  </footer>
</div>
</body>
</html>"""
    return html_doc


def write_outputs(payload: dict[str, Any], out_dir: str | Path) -> dict[str, str]:
    """Write ``report.html`` and ``results.json`` into ``out_dir``."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    html_path = target / "report.html"
    json_path = target / "results.json"
    html_path.write_text(render_html(payload), encoding="utf-8")
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"html": str(html_path), "json": str(json_path)}
