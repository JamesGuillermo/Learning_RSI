import unittest
from worker import format_slot

class TestOracle(unittest.TestCase):
    def test_short_name_padded(self):
        self.assertEqual(format_slot("io"), "TRWH_PAD_DOT:io....")

    def test_long_name_preserved(self):
        self.assertEqual(format_slot("gateway"), "TRWH_PAD_DOT:gateway")

if __name__ == "__main__":
    unittest.main()
