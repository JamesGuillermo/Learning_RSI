import unittest
from worker import round_amount

class TestOracle(unittest.TestCase):
    def test_half_up_nickel_quantum(self):
        self.assertEqual(round_amount("1.025"), "1.05")
        self.assertEqual(round_amount("1.074"), "1.05")

if __name__ == "__main__":
    unittest.main()
