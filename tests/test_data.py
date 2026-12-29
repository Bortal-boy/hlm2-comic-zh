"""Validate the translation data under data/pages."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))


class PageDataTest(unittest.TestCase):
    def test_pages(self):
        data_dir = ROOT / "data" / "pages"
        files = sorted(data_dir.glob("*.json"))
        self.assertEqual(len(files), 55, "expected 55 localized pages (5 covers untouched)")
        seen = set()
        for f in files:
            page = json.loads(f.read_text(encoding="utf-8"))
            pid = page["page"]
            self.assertEqual(f.stem, pid)
            self.assertRegex(pid, r"^b0[1-5]-(p(0[1-9]|1[01]))$")
            self.assertNotIn(pid, seen)
            seen.add(pid)
            self.assertEqual(page["image"], f"{pid}.png")
            self.assertEqual(page["size"], [973, 1440])
            self.assertTrue(page["blocks"], f"{pid}: no blocks")
            ids = set()
            for b in page["blocks"]:
                self.assertNotIn(b["id"], ids)
                ids.add(b["id"])
                self.assertTrue(b["zh"].strip())
                x0, y0, x1, y1 = b["rect"]
                self.assertTrue(0 <= x0 < x1 <= 973, f"{pid}/{b['id']} rect x")
                self.assertTrue(0 <= y0 < y1 <= 1440, f"{pid}/{b['id']} rect y")
                self.assertIsInstance(b["wipe"], list)
                for poly in b["wipe"]:
                    self.assertGreaterEqual(len(poly), 3)
                    for pt in poly:
                        self.assertEqual(len(pt), 2)
                        self.assertTrue(0 <= pt[0] <= 973 and 0 <= pt[1] <= 1440)
                if "ink" in b:
                    self.assertRegex(b["ink"], r"^#[0-9a-fA-F]{6}$")
                if "bg" in b:
                    self.assertRegex(b["bg"], r"^#[0-9a-fA-F]{6}$")

    def test_all_issues_covered(self):
        pids = [f.stem for f in (ROOT / "data" / "pages").glob("*.json")]
        for issue in range(1, 6):
            for p in range(1, 12):
                pid = f"b0{issue}-p{p:02d}"
                self.assertIn(pid, pids, f"missing {pid}")


if __name__ == "__main__":
    unittest.main()
