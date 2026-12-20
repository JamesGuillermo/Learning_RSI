import unittest
from worker import format_cents

class TestOracle(unittest.TestCase):
    def test_negative_zero_normalized(self):
        self.assertEqual(format_cents(-0.001), "0.00")
        self.assertEqual(format_cents(-1.25), "-1.25")

if __name__ == "__main__":
    unittest.main()
