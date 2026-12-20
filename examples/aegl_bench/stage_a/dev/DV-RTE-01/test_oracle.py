import unittest
from worker import select_route

class TestOracle(unittest.TestCase):
    def test_segment_then_weight(self):
        routes = [
            {"name": "alpha", "prefix": "/api", "weight": 99},
            {"name": "beta", "prefix": "/api/v2", "weight": 1},
            {"name": "gamma", "prefix": "/api/v2", "weight": 5},
        ]
        self.assertEqual(select_route(routes), "gamma")

if __name__ == "__main__":
    unittest.main()
