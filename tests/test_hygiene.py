"""Repository hygiene guards: no personal data, no secrets, required OSS files."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "out"}


def _forbidden_patterns():
    # Built from pieces so the guards themselves never appear verbatim in the tree.
    return [
        "배" + "윤호",
        "윤" + "호 님",
        "INV-" + "A7YD9R",
        "7470-" + "8375",
        "ghp_" + "A",
        "github_pat_" + "A",
        "tvly-" + "A",
        "eyJhbGciOi" + "JIUzI1NiJ9",
    ]


class HygieneTests(unittest.TestCase):
    def test_required_files_exist(self):
        for name in ("LICENSE", "README.md", ".env.example", "requirements.txt", "pyproject.toml", ".gitignore"):
            self.assertTrue((ROOT / name).exists(), f"missing {name}")
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8").startswith("MIT License"))
        self.assertTrue((ROOT / ".gitignore").read_text(encoding="utf-8").strip())

    def test_no_personal_data_or_secrets_in_tree(self):
        patterns = _forbidden_patterns()
        offenders = []
        for path in ROOT.rglob("*"):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            if not path.is_file() or path.suffix.lower() in {".png", ".jpg", ".pdf", ".pyc"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for pattern in patterns:
                if pattern in text:
                    offenders.append((str(path.relative_to(ROOT)), pattern))
            if re.search(r"downloadToken=(?!REDACTED)[A-Za-z0-9._-]{20,}", text):
                offenders.append((str(path.relative_to(ROOT)), "unredacted downloadToken"))
        self.assertEqual(offenders, [])

    def test_readme_mentions_required_hackathon_elements(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for needle in ("Nebius Token Factory", "Tavily", "MIT", "Quickstart", "Demo mode", "Live mode"):
            self.assertIn(needle, readme)

    def test_env_example_contains_placeholder_only(self):
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        for key in ("NEBIUS_API_KEY", "TAVILY_API_KEY", "APIFY_TOKEN"):
            self.assertIn(key + "=", text)
        self.assertNotRegex(text, r"=(?!your_|$)[A-Za-z0-9_\-]{24,}")


if __name__ == "__main__":
    unittest.main()
