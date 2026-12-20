import unittest
from worker import active_route_names

class TestOracle(unittest.TestCase):
    def test_fallback_when_all_disabled(self):
        self.assertEqual(active_route_names([{"name": "a", "enabled": False}]), ["DVRTE_FALLBK"])

if __name__ == "__main__":
    unittest.main()
