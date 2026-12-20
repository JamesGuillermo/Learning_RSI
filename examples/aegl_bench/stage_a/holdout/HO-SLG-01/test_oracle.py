import hashlib
import unittest
from worker import make_slug

class TestOracle(unittest.TestCase):
    def test_tilde_and_hash_suffix(self):
        raw = "Fix Queue Bug"
        expected = f"fix~queue~{hashlib.sha256(raw.encode()).hexdigest()[:6]}"
        self.assertEqual(make_slug(raw), expected)

if __name__ == "__main__":
    unittest.main()
