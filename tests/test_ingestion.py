import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from grantscout import http_util, ingestion


class IngestionTests(unittest.TestCase):
    def test_load_default_dataset_has_30_real_programs(self):
        programs, meta = ingestion.load_local()
        self.assertEqual(len(programs), 30)
        self.assertEqual(meta["count"], 30)
        self.assertEqual(meta["actor"], "kaelbuilds/korea-support-programs")
        for program in programs:
            self.assertTrue(program["id"])
            self.assertTrue(program["title"])
            self.assertTrue(program["url"].startswith("https://www.bizinfo.go.kr/"))

    def test_normalize_fills_defaults(self):
        item = ingestion.normalize_program({"id": "X-1", "title": "제목"})
        self.assertEqual(item["status"], "unknown")
        self.assertEqual(item["regions"], [])
        self.assertTrue(item["nationwide"])
        self.assertEqual(item["attachments"], [])
        self.assertEqual(item["hashtags"], [])

    def test_invalid_item_raises(self):
        with self.assertRaises(ingestion.IngestionError):
            ingestion.normalize_program({"title": "no id"})
        with self.assertRaises(ingestion.IngestionError):
            ingestion.normalize_program("not a dict")

    def test_load_invalid_json_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not json", encoding="utf-8")
            with self.assertRaises(ingestion.IngestionError):
                ingestion.load_local(bad)

    def test_resolve_path_falls_back_to_repo_root(self):
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                resolved = ingestion.resolve_path("data/sample_programs.json")
                self.assertTrue(resolved.exists())
            finally:
                os.chdir(old)

    def test_fetch_live_mocked(self):
        captured = {}

        def fake_post(url, payload, headers=None, timeout=30.0):
            captured.update(url=url, payload=payload, headers=headers)
            return ([{"id": "P1", "title": "테스트 공고"}], 42)

        programs, meta = ingestion.fetch_live(token="tok-123", post_json=fake_post)
        self.assertEqual(len(programs), 1)
        self.assertEqual(meta["source"], "apify_live")
        self.assertIn("run-sync-get-dataset-items", captured["url"])
        self.assertEqual(captured["headers"]["Authorization"], "Bearer tok-123")
        self.assertEqual(captured["payload"]["category"], "09")
        self.assertEqual(meta["latency_ms"], 42)

    def test_fetch_live_requires_token(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("APIFY_TOKEN", None)
            with self.assertRaises(ingestion.IngestionError):
                ingestion.fetch_live(token=None)

    def test_fetch_live_http_error_becomes_ingestion_error(self):
        def failing_post(*args, **kwargs):
            raise http_util.HttpError("HTTP 401", status=401, body="unauthorized")

        with self.assertRaises(ingestion.IngestionError):
            ingestion.fetch_live(token="bad", post_json=failing_post)

    def test_dataset_has_no_download_tokens(self):
        raw = Path(ingestion.DEFAULT_DATASET).read_text(encoding="utf-8")
        self.assertNotIn("eyJhbGciOi", raw)
        self.assertIn("downloadToken=REDACTED", raw)


if __name__ == "__main__":
    unittest.main()
