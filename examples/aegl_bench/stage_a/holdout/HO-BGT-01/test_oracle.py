import unittest
from worker import budget_state

class TestOracle(unittest.TestCase):
    def test_bands(self):
        self.assertEqual(budget_state(79, 100), "HOBGT_CLEAR")
        self.assertEqual(budget_state(80, 100), "HOBGT_SOFT_WRN")
        self.assertEqual(budget_state(95, 100), "HOBGT_HARD_STP")

if __name__ == "__main__":
    unittest.main()
