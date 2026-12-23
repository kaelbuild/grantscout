# GrantScout

**Korean government support programs, matched to your startup — with receipts.**

GrantScout is an AI agent that takes open Korean startup support announcements from **기업마당 (BizInfo)** and turns them into a ranked, explainable shortlist for one founder profile: fit score (0–100), hard disqualifiers, an application checklist, the documents to prepare, and an official-source check of the announcement and its deadline.

Built for the **Nebius AI Builder Hackathon** — it calls **Nebius Token Factory** directly for structured analysis and **Tavily Search + Extract** at runtime to verify official sources. Submitted for the **Best Use of Tavily** sponsor prize.

- ✅ MIT License (root `LICENSE`)
- ✅ Runs offline with **zero API keys** (`--demo`, deterministic rule engine, clearly labelled — no fake LLM output, no fabricated citations)
- ✅ Live mode uses **Nebius Token Factory** (OpenAI-compatible inference API) and **Tavily** (Search/Extract)
- ✅ Real data: 30 open startup programs from an actual Apify run on 2026-12-23
- ✅ Python 3.12 standard library only — no third-party runtime dependencies

---

## The problem

Every month, Korean ministries, local governments and public agencies publish hundreds of support programs — grants, vouchers, R&D, export, hiring, investment and startup funding — on 기업마당 (BizInfo, https://www.bizinfo.go.kr). The site has no public API and no English version. Announcements are long Korean documents with PDF/HWP attachments, eligibility is buried in sentences (`창업 7년 이내`, `19~39세 청년`, `경기도내 ICT/SW 창업기업`), and deadlines are often only days away.

A one-person AI startup founder does not have hours to read them all and cross-check their own profile (region, age, entity type, founding date, industry, goals) against every notice. By the time something relevant is found, the deadline is often already gone.

## The solution

GrantScout turns the raw announcement feed into a **shortlist you can act on today**:

1. **Ingest** — the public Apify Actor [`kaelbuilds/korea-support-programs`](https://apify.com/kaelbuilds/korea-support-programs) returns clean JSON for open startup programs (title, agency, period, D-day, region, hashtags, summary, how to apply, contact, attachment names).
2. **Match** — **Nebius Token Factory** (OpenAI-compatible `chat/completions`, models `Qwen/Qwen3-235B-A22B-Instruct-2507` / `deepseek-ai/DeepSeek-V3.2`) reads each announcement and the founder profile and returns strict JSON: eligibility, score, disqualifiers, warnings, reasons, checklist, missing documents. In offline **demo mode** a deterministic, transparent rule engine does the same job and the output says so.
3. **Verify** — **Tavily Search** looks for the official announcement page (preferring `*.go.kr` / `*.or.kr` domains) and **Tavily Extract** pulls the page text to check whether the dataset deadline appears verbatim. Every citation is attached as a footnote link. Without a Tavily key the status is `skipped_no_api_key` — citations are never invented.
4. **Report** — a self-contained, English HTML report (`report.html`), machine-readable JSON (`results.json`), and a tiny local web UI for demo recording.

---

## Architecture

```
┌──────────────────────────────────────┐
│  기업마당 BizInfo (official portal)   │
└──────────────────┬───────────────────┘
                   │ scraped by
┌──────────────────▼──────────────────────────────┐
│  Apify Actor: kaelbuilds/korea-support-programs  │
│  30 open startup programs → clean JSON           │
│  (local export: data/sample_programs.json)       │
└──────────────────┬──────────────────────────────┘
                   │ grantscout/ingestion.py
┌──────────────────▼───────────────────┐
│  Normalise + validate program records │
└──────────────────┬───────────────────┘
                   │
┌──────────────────▼───────────────────────────────────────┐
│  grantscout/matcher.py                                    │
│   LIVE mode : Nebius Token Factory (OpenAI-compatible API) │
│               Qwen/Qwen3-235B-A22B-Instruct-2507           │
│               fallback deepseek-ai/DeepSeek-V3.2            │
│               → JSON eligibility + score + checklist        │
│   DEMO mode : deterministic rule engine (no LLM calls)      │
│               → same output schema, labelled rule-based     │
└──────────────────┬───────────────────────────────────────┘
                   │
┌──────────────────▼───────────────────────────────────────┐
│  grantscout/verifier.py — Tavily Search + Tavily Extract   │
│   official *.go.kr source, deadline date check → citations │
│   no key → status "skipped_no_api_key" (never fabricated)  │
└──────────────────┬───────────────────────────────────────┘
                   │
┌──────────────────▼───────────────────┐
│  report.py  →  report.html + results.json
│  app.py     →  local web UI (http.server)
│  cli.py     →  one-command CLI
└──────────────────────────────────────┘
```

### Repository layout

```
grantscout/
├── grantscout/
│   ├── ingestion.py   # Apify local dataset or live run-sync-get-dataset-items
│   ├── matcher.py     # Nebius Token Factory live analysis + deterministic rule engine
│   ├── verifier.py    # Tavily Search/Extract official-source + deadline verification
│   ├── pipeline.py    # orchestration and provider accounting
│   ├── report.py      # self-contained HTML report + results.json
│   ├── cli.py         # command line interface
│   ├── app.py         # tiny local web UI (stdlib http.server)
│   └── http_util.py   # JSON over HTTP (stdlib urllib)
├── data/
│   ├── sample_programs.json          # 30 real BizInfo records (Apify run 2026-12-23)
│   └── profiles/demo_founder.json    # fictional one-person AI startup profile
├── examples/
│   ├── input_apify_startup_grants.json
│   └── demo_output/                  # real output of the offline demo run
│       ├── report.html
│       └── results.json
├── tests/                            # unittest suite (pytest-compatible)
│   └── fixtures/                     # captured-shape API fixtures for mocked tests
├── LICENSE (MIT) · README.md · .env.example · requirements.txt · pyproject.toml
```

---

## Quickstart

Requirements: **Python 3.12+** (no third-party packages needed).

### 1. Offline demo mode (no keys, no network)

```bash
python -m grantscout.cli --demo --today 2026-12-23 --out-dir out
```

Outputs `out/report.html` and `out/results.json`. To preview the bundled real run without running anything, open [`examples/demo_output/report.html`](./examples/demo_output/report.html).

### 2. Local web UI (good for screenshots / demo video)

```bash
python -m grantscout.app --port 8000
# open http://127.0.0.1:8000/  → rendered report with a toolbar:
#   ▶ Run offline demo scan   ·   ▶ Run LIVE scan (when NEBIUS_API_KEY is set)
```

### 3. Live mode (Nebius Token Factory + Tavily)

```bash
cp .env.example .env
# edit .env → NEBIUS_API_KEY, TAVILY_API_KEY (optional: APIFY_TOKEN)

export NEBIUS_API_KEY=...       # Nebius Token Factory API key
export TAVILY_API_KEY=...       # Tavily API key
# optional: fetch fresh programs directly from Apify instead of the local file
export APIFY_TOKEN=...

python -m grantscout.cli --live --verify-top 5 --out-dir out_live
# or with live Apify ingestion:
python -m grantscout.cli --live --apify-live --out-dir out_live
```

If `NEBIUS_API_KEY` is not set and you do not pass `--demo`/`--live`, GrantScout falls back to demo mode and **labels it prominently** in the console, `results.json` (`meta.mode = "demo-rule-based"`, `meta.llm_used = false`) and the HTML report.

### 4. Run the tests

```bash
python -m unittest discover -s tests -v
# or, if you install the optional dev dependency:  pytest -q
```

All tests are offline: live HTTP calls to Nebius/Tavily/Apify are mocked with captured-shape fixtures.

---

## Demo mode vs live mode — what is actually happening

Honesty is part of the product. Every run records its own provenance in `meta` and in the HTML banner.

| Component | Offline demo (`--demo`) | Live (`--live` / `NEBIUS_API_KEY` present) |
|---|---|---|
| Program data | Real Apify dataset export (30 BizInfo records, 2026-12-23) | Same, or fresh Apify run with `--apify-live` + `APIFY_TOKEN` |
| Founder profile | Fictional demo profile (`data/profiles/demo_founder.json`) | Your profile JSON (`--profile path.json`) |
| Eligibility & scoring | Deterministic rule engine in `grantscout/matcher.py` — no LLM call | **Nebius Token Factory** `POST https://api.tokenfactory.nebius.com/v1/chat/completions` (JSON mode, per-program) with rule baseline preserved under `match.rule_baseline` |
| Official source & deadline | `skipped_no_api_key` — no citations | **Tavily** `POST /search` + `POST /extract`, citations listed per program |
| Report wording | Amber "Offline demo mode" banner | Green "Live mode" banner + model/token/latency accounting |

`meta.disclaimer`, `meta.mode`, `meta.llm_used`, `meta.providers.*` and `match.method` make the differences machine-checkable:

```json
{
  "meta": {
    "mode": "demo-rule-based",
    "llm_used": false,
    "providers": {
      "apify": { "used": true, "actor": "kaelbuilds/korea-support-programs", "count": 30 },
      "nebius_token_factory": { "used": false, "calls": 0, "model": null },
      "tavily": { "used": false, "requests": 0, "skipped_no_api_key": 5 }
    }
  }
}
```

---

## Demo output (real run, 2026-12-23)

Command: `python -m grantscout.cli --demo --today 2026-12-23 --out-dir out`

```
GrantScout 0.1.0 — run date 2026-12-23 — mode: demo-rule-based
Programs scanned: 30 | eligible: 12 | disqualified: 18 | top score: 79
DEMO: deterministic rule engine — no LLM calls, no Tavily citations.

Top 8 eligible programs:
  # 1   79/100  rolling    [skipped_no_api_key]  2026년 제주창조경제혁신센터 창업-BuS 프로그램(W-JOIN) 참여기업 모집 공고
  # 2   79/100  rolling    [skipped_no_api_key]  2026년 강원창조경제혁신센터 창업-BuS 프로그램 강원브릿지 화요IR 참여기업 모집 공고
  # 3   77/100  unknown    [skipped_no_api_key]  2026년 팁스(TIPS) 창업기업 지원계획 수정 공고
  # 4   76/100  rolling    [skipped_no_api_key]  2026년 경남 수도권 투자유치 거점센터 데모데이ㆍ멘토링 데이 참기기업 모집 공고
  # 5   76/100  rolling    [skipped_no_api_key]  2026년 Startup:D 창업 BuS 참가자 사전 모집 공고(대전창조경제혁신센터)
  # 6   76/100  rolling    [not_run]  2026년 창업BuS in 세종 수요투자 라운드 참여기업 상시 모집 공고
  # 7   76/100  rolling    [not_run]  2026년 울산창조경제혁신센터 U-OASIS 프로그램 참가기업 모집 공고
  # 8   74/100  unknown    [not_run]  2026년 전남 창업BuS 프로그램 창업기업 모집 공고
```

**What the demo run shows** (all from the real 30-record dataset, synthetic founder profile):

- **12 eligible / 18 disqualified** — every exclusion has an explicit reason, e.g.:
  - `[경기] 안산시 ICT·SW 창업 컨설팅` → topic fit 45/45 but **disqualified**: `Region restricted to 경기 (profile region: 서울)`
  - `2026년 장애인 창업 컨설팅지원` → **disqualified**: targets founders with disabilities only
  - `[서울] 노원구 청년가게 … 카페 청년창업자` → matches region and age, **disqualified**: offline cafe storefront program
  - `2027년 충북 청년농업인 스마트팜` → **disqualified**: agriculture program
  - `[경기] … 중장년 최초 창업 지원` → **disqualified**: region + age (만 40세 이상 / 중장년)
  - `2027년 희망리턴패키지 … 소상공인` → **disqualified**: targets 소상공인; also flagged **"Closes today (2026-12-23)"**
- **Explainable scores** — each eligible program shows a component breakdown (Topic 45 · Stage 25 · Goal 20 · Urgency 10), keyword evidence, warnings, application checklist, document list and verification status.
- **Warnings instead of silent guesses** — e.g. `2026년 경남 수도권 투자유치 거점센터…` is marked nationwide in the source but its title references 경남, so the report adds: *"confirm residency/registration requirements"*.
- **Tavily honestly skipped** — top 5 cards show `Tavily: skipped — no API key`, with zero citations.

Snippet from `examples/demo_output/results.json` (rank #1):

```json
{
  "rank": 1,
  "program": {
    "id": "PBLN_000000000117984",
    "title": "2026년 제주창조경제혁신센터 창업-BuS 프로그램(W-JOIN) 참여기업 모집 공고",
    "agency": "제주창조경제혁신센터",
    "applicationPeriod": "예산 소진시까지",
    "status": "rolling",
    "url": "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId=PBLN_000000000117984"
  },
  "match": {
    "eligible": true,
    "score": 79,
    "breakdown": { "topic_fit": 35, "stage_fit": 20, "goal_fit": 18, "urgency": 6 },
    "reasons": [
      { "category": "topic", "text": "Topic match (빅데이터, AI)" },
      { "category": "stage", "text": "Open to startups (matched: 스타트업, 예비창업, 창업자, 벤처)" },
      { "category": "stage", "text": "Founding-age window 7 year(s) — profile is 0.81 year(s) since founding" },
      { "category": "goal", "text": "Investment/IR support (matched: 후속투자, 직접투자, TIPS)" }
    ],
    "method": "rule-based-demo (deterministic; no LLM call)"
  },
  "verification": {
    "status": "skipped_no_api_key",
    "note": "TAVILY_API_KEY not set — official-source verification skipped (no citations fabricated).",
    "citations": []
  }
}
```

### HTML report (`examples/demo_output/report.html`)

A single self-contained file (inline CSS, no JS, no external fonts):

- dark gradient header with mode chip (`DEMO · rule engine · no LLM`), run date and generated timestamp
- amber **Offline demo mode** disclosure banner (or green live banner)
- five stat cards: Scanned 30 · Eligible 12 · Disqualified 18 · Top score 79 · Sources verified 0 (skipped — no `TAVILY_API_KEY`)
- provider strip: Apify · Nebius Token Factory · Tavily (on/off dots with call/token/latency accounting)
- founder profile card
- ranked eligible program cards: rank, score, component bars, D-day badge, Korean summary, "Why it fits", "Check before applying", checklist with basis tags (`announcement`, `attachment`, `goal_alignment`), documents-to-prepare chips, Tavily verification block, and buttons to the BizInfo announcement
- disqualified table: program, application period, raw fit score, explicit disqualifier(s)
- footer with data source and "informational only" note

---

## How Nebius Token Factory is used

- **Direct, runtime calls** to the OpenAI-compatible endpoint: `POST https://api.tokenfactory.nebius.com/v1/chat/completions` (no router or third-party proxy in between).
- Default model `Qwen/Qwen3-235B-A22B-Instruct-2507` (Korean long-document structuring), automatic fallback to `deepseek-ai/DeepSeek-V3.2` if the first model errors.
- Structured output: system prompt fixes a strict JSON schema (`eligible`, `score`, `disqualifiers`, `warnings`, `reasons`, `checklist`, `missing_docs`, `deadline`, `summary_en`); the request uses `response_format: {"type": "json_object"}` (with a one-time retry without it if an endpoint rejects the parameter).
- **Fact containment**: the prompt requires using only the supplied announcement record and profile, and never inventing deadlines or documents. The deterministic rule-engine result is included as `rule_baseline` and preserved in the output for comparison.
- **Cost & latency accounting**: token usage and latency from every response are aggregated in `meta.providers.nebius_token_factory` and per program in `match.llm`.
- **Honest failure**: if the LLM call fails, the rule-based baseline is shown with an explicit warning (`fallback after Nebius Token Factory error`) and `meta.providers.nebius_token_factory.errors` is incremented — never disguised as a successful LLM result.

Only the top rule-eligible candidates (`--max-live-candidates`, default 10) are sent to the LLM to keep token usage small; every program still gets a rule baseline.

## How Tavily is used (Best Use of Tavily)

- **Tavily Search** (`POST https://api.tavily.com/search`, `search_depth="basic"`) with the announcement title + agency to locate the official page. Results are sorted official-first (`*.go.kr`, `*.or.kr`, `*.gov.kr`, or BizInfo/K-Startup hosts).
- **Tavily Extract** (`POST https://api.tavily.com/extract`) on the best official URL to pull the page text; GrantScout then extracts dates (`2026-12-31`, `2026.12.31`, `2026년 12월 31일`, …) and checks whether the dataset deadline appears verbatim (`deadline_check.match: true/false/null`).
- **Citations as footnotes**: every program card lists the retrieved URLs with an `official` / `web` label; `verification.official_source_url` is surfaced as an "Official source (Tavily)" button.
- **Graceful skip**: without `TAVILY_API_KEY` the status is `skipped_no_api_key` and no citation list is produced. Errors are reported as `status: "error"` with the message.
- Verification runs at runtime for the top `--verify-top N` eligible programs (default 5).

## Rule engine (demo mode) — how scores work

Weights sum to 100:

| Component | Max | What it measures |
|---|---|---|
| `topic_fit` | 45 | AI/data keywords (AI, 인공지능, 빅데이터, 딥테크, …) +35, software/ICT keywords (SW, ICT, 클라우드, 모바일, 플랫폼, SaaS, …) +10; broad tech terms (초격차, 기술, 로봇, …) +10 when no direct match |
| `stage_fit` | 25 | open to startups (창업기업, 스타트업, …) +15, founding-age window passed (창업 N년 이내) +5, age window passed +5 |
| `goal_fit` | 20 | investment/IR terms +8, commercialisation/consulting terms +7, global/export +3, legal/regulatory +2 |
| `urgency` | 10 | D-0–3: 10 · D-4–7: 9 · D-8–14: 8 · D-15–30: 6 · D-31+: 4 · rolling: 6 · unknown: 4 |

Hard gates (any hit → `eligible: false`, `score: 0`, raw `fit_score` kept):
closed/expired deadline · region restriction (province/`[지역]` prefix) outside the profile region · women-only · disability-only · agriculture/fishery · 소상공인 · 중장년 (40+) · offline cafe storefront · age limits (parsed from `19~39세`, `만 18세 이상 ~ 만 40세 미만`, …) · founding-age limits (`창업 7년 이내`, `업력 3년 이하`, …).

Warnings (not disqualifying) flag things a human must confirm: closes today, unknown deadline, title-province vs nationwide mismatch, storefront/lease support, pre-founder hints, umbrella notices (`통합 공고`).

## Limitations

- Built for Korean announcements; report labels are English but titles/summaries stay Korean on purpose.
- The rule engine is keyword- and regex-based: it is transparent and deterministic, not semantically complete. Use live mode for nuanced reading.
- Attachment contents (PDF/HWP) are not parsed — only names are listed in the checklist.
- Tavily deadline checking is verbatim date matching on extracted text; `match: null` means "review manually", not "mismatch".
- Always read the official announcement before applying; GrantScout is informational and not legal or financial advice.

## Testing

```bash
python -m unittest discover -s tests -v
```

Coverage highlights: ingestion validation + mocked Apify calls, rule-engine gates/scoring on the real 30-record dataset, live Nebius call shape/parsing/fallback/retry, Tavily verification with mocked responses, end-to-end CLI (demo + live mocked + error paths), HTML escaping, local web UI routes, and repository hygiene guards (no personal data, no secrets, no unredacted download tokens).

## Hackathon alignment — Nebius AI Builder Hackathon

- **Technological Implementation**: real end-to-end pipeline on real Korean public data; direct Token Factory API call with structured JSON output, fallback model, token/latency accounting; Tavily Search + Extract for source verification; deterministic baseline for comparison.
- **Presentation & Documentation**: this README, architecture diagram, one-command demo, self-contained HTML report, local web UI for a full live demonstration.
- **Potential Impact**: every Korean solo founder / small team faces the same flood of announcements; GrantScout outputs an actionable shortlist with deadlines, checklists and receipts.
- **Quality of the Idea**: not a generic chatbot — it combines a public Apify data asset, open-model structured extraction, and runtime web verification into a verification-first agent.

Built with: Python 3.12 · Apify · Nebius Token Factory (Qwen3-235B-A22B-Instruct-2507, DeepSeek-V3.2) · Tavily Search/Extract · HTML/CSS.

## License

MIT — see [LICENSE](./LICENSE).

Data source: 기업마당 (BizInfo, https://www.bizinfo.go.kr) via Apify Actor [`kaelbuilds/korea-support-programs`](https://apify.com/kaelbuilds/korea-support-programs). Attachment download tokens in the bundled sample were redacted (`downloadToken=REDACTED`). The demo founder profile is fictional.
