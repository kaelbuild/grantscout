import json
import unittest
from pathlib import Path

from grantscout import http_util, verifier

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _program(end="2026-12-31"):
    return {
        "id": "PBLN_TEST",
        "title": "2026년 테스트 창업 지원사업 공고",
        "agency": "테스트기관",
        "ministry": "중소벤처기업부",
        "applicationEnd": end,
        "url": "https://www.bizinfo.go.kr/sii/siia/selectSIIA200Detail.do?pblancId=PBLN_TEST",
    }


class VerifierTests(unittest.TestCase):
    def setUp(self):
        self.search = json.loads((FIXTURES / "tavily_search.json").read_text(encoding="utf-8"))
        self.extract = json.loads((FIXTURES / "tavily_extract.json").read_text(encoding="utf-8"))

    def test_skipped_without_key(self):
        result = verifier.verify_program(_program(), None)
        self.assertEqual(result["status"], "skipped_no_api_key")
        self.assertEqual(result["citations"], [])
        self.assertIsNone(result["official_source_url"])
        self.assertEqual(result["deadline_check"]["dataset_end"], "2026-12-31")

    def test_verify_program_with_mocked_tavily(self):
        calls = []

        def fake_post(url, payload, headers=None, timeout=30.0):
            calls.append((url, payload, headers))
            if url.endswith("/search"):
                return self.search, 120
            if url.endswith("/extract"):
                return self.extract, 80
            raise AssertionError(url)

        result = verifier.verify_program(_program(), "tvly-test-key", post_json=fake_post)
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["query"].startswith("2026년 테스트"))
        self.assertTrue(result["official_source_url"].startswith("https://www.bizinfo.go.kr/"))
        # official citation sorted first even though it scored lower than the blog entry in fixture order
        self.assertTrue(result["citations"][0]["is_official"])
        self.assertEqual(result["citations"][0]["domain"], "www.bizinfo.go.kr")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][2]["Authorization"], "Bearer tvly-test-key")
        self.assertEqual(calls[1][0], verifier.TAVILY_EXTRACT_URL)
        self.assertTrue(result["deadline_check"]["match"])
        self.assertIn("2026-12-31", result["deadline_check"]["found_dates"])
        self.assertEqual(result["latency_ms"], 200)

    def test_deadline_not_found_sets_match_none(self):
        self.extract["results"][0]["raw_content"] = "공고문만 있고 날짜 서식이 다른 문서입니다."
        self.extract["results"][0]["content"] = "공고문만 있고 날짜 서식이 다른 문서입니다."

        def fake_post(url, payload, headers=None, timeout=30.0):
            return (self.search if url.endswith("/search") else self.extract), 10

        result = verifier.verify_program(_program(), "key", post_json=fake_post)
        self.assertEqual(result["status"], "verified")
        self.assertIsNone(result["deadline_check"]["match"])
        self.assertIn("not found verbatim", result["deadline_check"]["note"])

    def test_search_error(self):
        def failing_post(*args, **kwargs):
            raise http_util.HttpError("HTTP 401 invalid api key", status=401)

        result = verifier.verify_program(_program(), "bad-key", post_json=failing_post)
        self.assertEqual(result["status"], "error")
        self.assertIn("401", result["error"])

    def test_no_results(self):
        def fake_post(url, payload, headers=None, timeout=30.0):
            return {"results": []}, 5

        result = verifier.verify_program(_program(), "key", post_json=fake_post)
        self.assertEqual(result["status"], "no_results")

    def test_extract_dates(self):
        dates = verifier.extract_dates("신청기간 2026.12.01 ~ 2026.12.31 / 마감 2027년 1월 4일 / bad 2026-13-40")
        self.assertEqual(dates, ["2026-12-01", "2026-12-31", "2027-01-04"])

    def test_is_official_url(self):
        self.assertTrue(verifier.is_official_url("https://www.bizinfo.go.kr/x"))
        self.assertTrue(verifier.is_official_url("https://k-startup.go.kr/y"))
        self.assertTrue(verifier.is_official_url("https://some.or.kr/z"))
        self.assertFalse(verifier.is_official_url("https://blog.example.com/review"))


if __name__ == "__main__":
    unittest.main()
