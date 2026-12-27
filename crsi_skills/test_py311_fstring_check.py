from pathlib import Path
import tempfile, unittest
import py311_fstring_check as mod
class TestPy311FstringCheck(unittest.TestCase):
    def test_scan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            c, b = Path(td) / "c.py", Path(td) / "b.py"
            c.write_text("x = f\"{a!r}\"\n", encoding="utf-8"); b.write_text("x = f\"{a!" + "r }\"\n", encoding="utf-8")
            self.assertTrue(mod.scan_paths([str(c)])["ok"]); r = mod.scan_paths([str(b)]); self.assertEqual((r["ok"], r["hit_count"]), (False, 1))
if __name__ == "__main__":
    unittest.main()
