import unittest
from worker import wrap_payload

class TestOracle(unittest.TestCase):
    def test_sorted_keys_and_tag(self):
        res = wrap_payload({"b": 2, "a": 1})
        self.assertEqual(res["schema"], "DVSCM_VER_TAG")
        self.assertEqual(res["keys"], ["a", "b"])

if __name__ == "__main__":
    unittest.main()
