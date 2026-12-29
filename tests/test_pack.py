"""Round-trip test for the embedded-zip exe packing logic (no real exe needed)."""
import io
import sys
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from apply import find_zip_base, patch_ui, rebuild_exe  # noqa: E402


def make_bundle() -> bytes:
    prefix = b"MZ" + b"\x00" * 1000 + b"fake-nw-runtime-padding"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("package.json", '{"main": "src/index.html"}')
        z.writestr("src/index.html", '<html lang="en"><a class="bb-nav-prev">Previous</a>'
                                    '<a class="bb-nav-next">Next</a>'
                                    '<a class="bb-nav-close">Close</a>'
                                    '<a>music</a><a>exit</a></html>')
        z.writestr("src/issues/b01-p01.png", b"\x89PNG\r\n\x1a\n" + b"old-page")
        z.writestr("src/other.txt", "keep me")
    return prefix + buf.getvalue()


class PackTest(unittest.TestCase):
    def test_locate_zip_base(self):
        bundle = make_bundle()
        data = bundle[bundle.index(b"PK\x03\x04"):]
        self.assertEqual(find_zip_base(bundle), len(bundle) - len(data))

    def test_rebuild_replaces_entries_only(self):
        bundle = make_bundle()
        replacement = b"\x89PNG\r\n\x1a\n" + b"new-page"
        out = rebuild_exe(bundle, {"src/issues/b01-p01.png": replacement})
        self.assertTrue(out.startswith(b"MZ"))
        self.assertEqual(out[:find_zip_base(bundle)], bundle[:find_zip_base(bundle)])
        with zipfile.ZipFile(io.BytesIO(out)) as z:
            self.assertEqual(z.read("src/issues/b01-p01.png"), replacement)
            self.assertEqual(z.read("src/other.txt"), b"keep me")
            self.assertEqual(z.read("package.json"), b'{"main": "src/index.html"}')

    def test_rebuild_missing_entry_raises(self):
        bundle = make_bundle()
        with self.assertRaises(RuntimeError):
            rebuild_exe(bundle, {"src/issues/nope.png": b"x"})

    def test_ui_patch(self):
        html = '<html lang="en"><a>Previous</a><a>Next</a><a>Close</a><a>music</a><a>exit</a></html>'
        out = patch_ui(html)
        self.assertIn("上一页", out)
        self.assertIn("下一页", out)
        self.assertIn("关闭", out)
        self.assertIn("音乐", out)
        self.assertIn("退出", out)
        self.assertIn('lang="zh-CN"', out)


if __name__ == "__main__":
    unittest.main()
