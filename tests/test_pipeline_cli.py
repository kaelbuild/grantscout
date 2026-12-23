import json
import os
import tempfile
import threading
import unittest
import urllib.request
from datetime import date
from pathlib import Path
from unittest import mock

from grantscout import app, cli, http_util, ingestion, pipeline, report

FIXTURES = Path(__file__).resolve().parent / "fixtures"
RUN_DATE = date(2026, 12, 23)


def _fake_router(calls):
    nebius = json.loads((FIXTURES / "nebius_response.json").read_text(encoding="utf-8"))
    search = json.loads((FIXTURES / "tavily_search.json").read_text(encoding="utf-8"))
    extract = json.loads((FIXTURES / "tavily_extract.json").read_text(encoding="utf-8"))

    def router(url, payload, headers=None, timeout=30.0):
        calls.append({"url": url, "payload": payload, "headers": headers})
        if url.endswith("/chat/completions"):
            return nebius, 400
        if url.endswith("/search"):
            return search, 90
        if url.endswith("/extract"):
            return extract, 40
        raise AssertionError(f"unexpected url: {url}")

    return router


class PipelineAndCliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.programs, cls.apify_meta = ingestion.load_local()
        cls.profile = json.loads(
            (Path(__file__).resolve().parent.parent / "data" / "profiles" / "demo_founder.json").read_text(encoding="utf-8")
        )

    def test_demo_scan_marks_mode_and_skips_verification(self):
        payload = pipeline.run_scan(self.profile, self.programs, mode="demo", run_date=RUN_DATE, apify_meta=self.apify_meta)
        meta = payload["meta"]
        self.assertEqual(meta["mode"], "demo-rule-based")
        self.assertFalse(meta["llm_used"])
        self.assertEqual(meta["counts"]["scanned"], 30)
        self.assertEqual(meta["counts"]["eligible"], 12)
        self.assertEqual(meta["counts"]["disqualified"], 18)
        self.assertEqual(meta["counts"]["verification_verified"], 0)
        self.assertEqual(meta["providers"]["nebius_token_factory"]["calls"], 0)
        self.assertEqual(meta["providers"]["tavily"]["requests"], 0)
        self.assertEqual(payload["results"][0]["rank"], 1)
        top = payload["results"][0]
        self.assertEqual(top["verification"]["status"], "skipped_no_api_key")
        self.assertTrue(all(c["is_official"] is False for c in top["verification"]["citations"]) is True)
        verified_slots = [r for r in payload["results"] if r["verification"]["status"] == "skipped_no_api_key"]
        self.assertEqual(len(verified_slots), 5)
        self.assertTrue(all(r["verification"]["status"] == "not_run" for r in payload["results"][5:]))

    def test_live_scan_with_mocked_providers(self):
        calls = []
        payload = pipeline.run_scan(
            self.profile,
            self.programs,
            mode="live",
            run_date=RUN_DATE,
            apify_meta=self.apify_meta,
            nebius_api_key="nebius-test-key",
            tavily_api_key="tavily-test-key",
            verify_top=2,
            max_live_candidates=2,
            post_json=_fake_router(calls),
        )
        meta = payload["meta"]
        self.assertEqual(meta["mode"], "live-nebius-tokenfactory")
        self.assertTrue(meta["llm_used"])
        self.assertEqual(meta["providers"]["nebius_token_factory"]["calls"], 2)
        self.assertEqual(meta["providers"]["nebius_token_factory"]["total_tokens"], 2888)
        self.assertEqual(meta["providers"]["tavily"]["requests"], 2)
        self.assertEqual(meta["providers"]["tavily"]["verified"], 2)
        self.assertEqual(meta["counts"]["verification_verified"], 2)
        top = payload["results"][0]
        self.assertEqual(top["match"]["score"], 88)
        self.assertIn("nebius-tokenfactory", top["match"]["method"])
        self.assertEqual(top["match"]["rule_baseline"]["score"], 79)
        self.assertEqual(top["verification"]["status"], "verified")
        chat_calls = [c for c in calls if c["url"].endswith("/chat/completions")]
        self.assertEqual(len(chat_calls), 2)
        self.assertEqual(chat_calls[0]["headers"]["Authorization"], "Bearer nebius-test-key")
        tavily_calls = [c for c in calls if "tavily.com" in c["url"]]
        self.assertTrue(all(c["headers"]["Authorization"] == "Bearer tavily-test-key" for c in tavily_calls))

    def test_live_scan_requires_key(self):
        with self.assertRaises(ValueError):
            pipeline.run_scan(self.profile, self.programs, mode="live", run_date=RUN_DATE, nebius_api_key=None)

    def test_live_scan_reports_provider_errors_honestly(self):
        def failing_router(url, payload, headers=None, timeout=30.0):
            if url.endswith("/chat/completions"):
                raise http_util.HttpError("HTTP 503 upstream", status=503)
            return {"results": []}, 10

        payload = pipeline.run_scan(
            self.profile,
            self.programs,
            mode="live",
            run_date=RUN_DATE,
            apify_meta=self.apify_meta,
            nebius_api_key="k",
            tavily_api_key="t",
            verify_top=1,
            max_live_candidates=1,
            post_json=failing_router,
        )
        meta = payload["meta"]
        self.assertEqual(meta["providers"]["nebius_token_factory"]["calls"], 0)
        self.assertEqual(meta["providers"]["nebius_token_factory"]["errors"], 1)
        self.assertFalse(meta["llm_used"])
        top = payload["results"][0]
        self.assertIn("fallback after Nebius Token Factory error", top["match"]["method"])
        self.assertTrue(any("failed" in w.lower() for w in top["match"]["warnings"]))

    def test_cli_demo_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = cli.main(["--demo", "--today", "2026-12-23", "--out-dir", tmp, "--quiet"])
            self.assertEqual(code, 0)
            html_path = Path(tmp) / "report.html"
            json_path = Path(tmp) / "results.json"
            self.assertTrue(html_path.exists())
            self.assertTrue(json_path.exists())
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(payload["meta"]["mode"], "demo-rule-based")
            self.assertEqual(len(payload["results"]), 30)
            html_text = html_path.read_text(encoding="utf-8")
            for needle in ("GrantScout", "Offline demo mode", "Ranked shortlist", "Disqualified programs", "Tavily: skipped"):
                self.assertIn(needle, html_text)
            self.assertIn(payload["results"][0]["program"]["title"].split(" ")[0], html_text)

    def test_cli_default_without_keys_falls_back_to_labelled_demo(self):
        env = {k: v for k, v in os.environ.items() if k not in ("NEBIUS_API_KEY", "TAVILY_API_KEY")}
        with mock.patch.dict(os.environ, env, clear=True), tempfile.TemporaryDirectory() as tmp:
            code = cli.main(["--today", "2026-12-23", "--out-dir", tmp, "--quiet"])
            self.assertEqual(code, 0)
            payload = json.loads((Path(tmp) / "results.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["meta"]["mode"], "demo-rule-based")

    def test_cli_live_without_key_errors(self):
        env = {k: v for k, v in os.environ.items() if k != "NEBIUS_API_KEY"}
        with mock.patch.dict(os.environ, env, clear=True), tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["--live", "--out-dir", tmp])
            self.assertEqual(ctx.exception.code, 2)

    def test_html_escapes_untrusted_text(self):
        payload = pipeline.run_scan(self.profile, self.programs[:1], mode="demo", run_date=RUN_DATE)
        payload["results"][0]["program"]["title"] = "<script>alert(1)</script>"
        doc = report.render_html(payload)
        self.assertNotIn("<script>alert(1)</script>", doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", doc)

    def test_local_app_serves_report_and_json(self):
        server = app.create_server(host="127.0.0.1", port=0, today="2026-12-23")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            with urllib.request.urlopen(base + "/health", timeout=10) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.loads(response.read())["status"], "ok")
            with urllib.request.urlopen(base + "/", timeout=20) as response:
                self.assertEqual(response.status, 200)
                body = response.read().decode("utf-8")
                self.assertIn("GrantScout local UI", body)
                self.assertIn("Offline demo mode", body)
            with urllib.request.urlopen(base + "/api/results.json", timeout=20) as response:
                data = json.loads(response.read())
                self.assertEqual(data["meta"]["mode"], "demo-rule-based")
                self.assertEqual(len(data["results"]), 30)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(base + "/run?mode=live", timeout=20)
            self.assertEqual(ctx.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
