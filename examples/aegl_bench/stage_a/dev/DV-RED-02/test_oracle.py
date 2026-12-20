import unittest
from worker import sanitize_map

class TestOracle(unittest.TestCase):
    def test_secret_suffix_omitted(self):
        out = sanitize_map({"name": "ok", "auth_pin": "1234"})
        self.assertEqual(out, {"name": "ok", "auth_pin": "DVRED_OMIT_VAL"})

if __name__ == "__main__":
    unittest.main()
