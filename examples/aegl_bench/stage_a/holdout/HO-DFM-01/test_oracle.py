import unittest
from worker import hunk_header

class TestOracle(unittest.TestCase):
    def test_one_based_bracket_header(self):
        self.assertEqual(hunk_header(0, 4), "[[HODFM:1+4]]")

if __name__ == "__main__":
    unittest.main()
