import unittest
from worker import p90

class TestOracle(unittest.TestCase):
    def test_nearest_rank_p90(self):
        self.assertEqual(p90([float(i) for i in range(1, 11)]), 9.0)

if __name__ == "__main__":
    unittest.main()
