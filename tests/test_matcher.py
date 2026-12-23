import json
import unittest
from datetime import date
from pathlib import Path

from grantscout import http_util, ingestion, matcher

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RUN_DATE = date(2026, 12, 23)


def _load():
    programs, _ = ingestion.load_local()
    profile_path = Path(__file__).resolve().parent.parent / "data" / "profiles" / "demo_founder.json"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    return {p["id"]: p for p in programs}, profile, programs


class RuleEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.by_id, cls.profile, cls.programs = _load()
        cls.results = {p["id"]: matcher.match_rule_based(p, cls.profile, RUN_DATE) for p in cls.programs}

    def test_all_results_have_required_shape(self):
        for pid, result in self.results.items():
            self.assertIsInstance(result["eligible"], bool)
            self.assertGreaterEqual(result["score"], 0, pid)
            self.assertLessEqual(result["score"], 100, pid)
            for key in ("breakdown", "disqualifiers", "warnings", "reasons", "checklist", "missing_docs", "method"):
                self.assertIn(key, result)
            self.assertIn("rule-based-demo", result["method"])
            if not result["eligible"]:
                self.assertEqual(result["score"], 0)
                self.assertTrue(result["disqualifiers"])
            else:
                self.assertTrue(result["checklist"])
                self.assertTrue(result["missing_docs"])

    def test_deterministic_counts_and_top_score(self):
        eligible = [r for r in self.results.values() if r["eligible"]]
        self.assertEqual(len(eligible), 12)
        self.assertEqual(len(self.results) - len(eligible), 18)
        top = max(r["score"] for r in eligible)
        self.assertEqual(top, 79)

    def test_top_program_is_startup_bus(self):
        ranked = sorted(
            [r for r in self.results.values() if r["eligible"]],
            key=lambda r: (-r["score"], r["days_left"] if isinstance(r["days_left"], int) else 10**6, r["program_id"]),
        )
        self.assertEqual(ranked[0]["program_id"], "PBLN_000000000117984")
        self.assertGreaterEqual(ranked[0]["score"], 75)
        texts = " ".join(reason["text"] for reason in ranked[0]["reasons"])
        self.assertIn("Founding-age window 7", texts)
        self.assertIn("Investment/IR", texts)

    def test_region_gate_disqualifies_gyeonggi_but_keeps_high_fit(self):
        result = self.results["PBLN_000000000123753"]  # 안산 ICT·SW 컨설팅
        self.assertFalse(result["eligible"])
        self.assertEqual(result["breakdown"]["topic_fit"], 45)
        self.assertTrue(any("경기" in d for d in result["disqualifiers"]))

    def test_audience_gates(self):
        cases = {
            "PBLN_000000000118350": "disabilities",
            "PBLN_000000000119567": "Agriculture",
            "PBLN_000000000127669": "Agriculture",
            "PBLN_000000000128406": "Agriculture",
            "PBLN_000000000128336": "소상공인",
            "PBLN_000000000125634": "women",
            "PBLN_000000000124471": "중장년",
            "PBLN_000000000128490": "cafe",
        }
        for pid, needle in cases.items():
            result = self.results[pid]
            self.assertFalse(result["eligible"], pid)
            joined = " ".join(result["disqualifiers"])
            self.assertIn(needle, joined, pid)

    def test_middle_aged_disqualifiers_are_deduplicated(self):
        result = self.results["PBLN_000000000124471"]
        self.assertEqual(len(result["disqualifiers"]), len(set(result["disqualifiers"])))
        age_disq = [d for d in result["disqualifiers"] if d.startswith("Age limit")]
        self.assertEqual(age_disq, [])  # covered by the 중장년 gate

    def test_youth_window_passes_for_age_34(self):
        result = self.results["PBLN_000000000128224"]  # 울산 남구 청년창업점포
        self.assertTrue(result["eligible"])
        joined = " ".join(r["text"] for r in result["reasons"])
        self.assertIn("Age requirement met", joined)
        self.assertTrue(any("울산" in w for w in result["warnings"]))

    def test_closes_today_warning(self):
        result = self.results["PBLN_000000000128336"]
        self.assertTrue(any("Closes today" in w for w in result["warnings"]))

    def test_province_warning_suppressed_for_center_names(self):
        # 강원창조경제혁신센터 is the agency name, not a residency restriction
        self.assertFalse(any("강원" in w for w in self.results["PBLN_000000000119170"]["warnings"]))
        # "경남 수도권 투자유치..." is an actual hint worth flagging
        self.assertTrue(any("경남" in w for w in self.results["PBLN_000000000118858"]["warnings"]))

    def test_rolling_and_unknown_notes(self):
        self.assertTrue(any("Rolling intake" in n for n in self.results["PBLN_000000000117984"]["notes"]))
        self.assertTrue(any("Deadline not published" in w for w in self.results["PBLN_000000000119754"]["warnings"]))

    def test_age_range_parser(self):
        cases = {
            "19 ~ 39세 청년창업가": (19, 39),
            "만 18세 이상 ~ 만 40세 미만": (18, 39),
            "만18세 이상 49세 이하": (18, 49),
            "만 40세 이상 중장년": (40, 99),
        }
        for text, expected in cases.items():
            ranges = matcher._parse_age_ranges(text)
            self.assertTrue(ranges, text)
            self.assertEqual((ranges[0]["min"], ranges[0]["max"]), expected, text)

    def test_founding_limit_parser(self):
        self.assertEqual(matcher._parse_founding_limits("창업 7년 이내 기업")[0]["years"], 7)
        self.assertEqual(matcher._parse_founding_limits("창업 후 1년 이내 기업")[0]["years"], 1)
        self.assertEqual(matcher._parse_founding_limits("업력 7년 이내 초격차 분야 창업기업")[0]["years"], 7)


class LiveMatcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.by_id, cls.profile, cls.programs = _load()
        cls.program = cls.by_id["PBLN_000000000117984"]
        cls.fixture = json.loads((FIXTURES / "nebius_response.json").read_text(encoding="utf-8"))

    def test_live_call_shape_and_parse(self):
        captured = {}

        def fake_post(url, payload, headers=None, timeout=30.0):
            captured.update(url=url, payload=payload, headers=headers)
            return self.fixture, 321

        result, stats = matcher.match_live_program(
            self.program, self.profile, RUN_DATE, api_key="test-key", model="Qwen/Qwen3-235B-A22B-Instruct-2507", post_json=fake_post
        )
        self.assertEqual(captured["url"], "https://api.tokenfactory.nebius.com/v1/chat/completions")
        self.assertEqual(captured["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(captured["payload"]["model"], "Qwen/Qwen3-235B-A22B-Instruct-2507")
        self.assertEqual(captured["payload"]["response_format"], {"type": "json_object"})
        self.assertEqual(len(captured["payload"]["messages"]), 2)
        self.assertEqual(result["score"], 88)
        self.assertTrue(result["eligible"])
        self.assertEqual(result["method"], "nebius-tokenfactory:Qwen/Qwen3-235B-A22B-Instruct-2507")
        self.assertEqual(result["llm"]["usage"]["total_tokens"], 1444)
        self.assertIn("rule_baseline", result)
        self.assertEqual(result["rule_baseline"]["score"], 79)
        self.assertEqual(stats["prompt_tokens"], 1234)
        self.assertEqual(stats["latency_ms"], 321)

    def test_live_falls_back_to_secondary_model(self):
        calls = []

        def fake_post(url, payload, headers=None, timeout=30.0):
            calls.append(payload["model"])
            if len(calls) == 1:
                raise http_util.HttpError("HTTP 503 upstream", status=503)
            return self.fixture, 100

        result, stats = matcher.match_live_program(
            self.program, self.profile, RUN_DATE, api_key="k", model="primary/model", fallback_model="fallback/model", post_json=fake_post
        )
        self.assertEqual(calls, ["primary/model", "fallback/model"])
        self.assertEqual(stats["model"], "fallback/model")
        self.assertIn("fallback/model", result["method"])

    def test_live_retries_without_response_format_on_400(self):
        payloads = []

        def fake_post(url, payload, headers=None, timeout=30.0):
            payloads.append(dict(payload))
            if len(payloads) == 1:
                raise http_util.HttpError("HTTP 400 response_format not supported", status=400)
            return self.fixture, 50

        matcher.match_live_program(self.program, self.profile, RUN_DATE, api_key="k", model="m", post_json=fake_post)
        self.assertIn("response_format", payloads[0])
        self.assertNotIn("response_format", payloads[1])

    def test_live_invalid_json_raises(self):
        def fake_post(url, payload, headers=None, timeout=30.0):
            return {"choices": [{"message": {"content": "sorry, I cannot do that"}}]}, 10

        with self.assertRaises(matcher.LiveMatchError):
            matcher.match_live_program(self.program, self.profile, RUN_DATE, api_key="k", model="m", fallback_model="", post_json=fake_post)


if __name__ == "__main__":
    unittest.main()
