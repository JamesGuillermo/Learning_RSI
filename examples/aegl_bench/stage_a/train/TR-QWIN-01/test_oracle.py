import unittest
from worker import in_window

class TestOracle(unittest.TestCase):
    def test_grace_ticks_included_half_open(self):
        self.assertTrue(in_window(10, 5, 10))
        self.assertTrue(in_window(11, 5, 10))
        self.assertFalse(in_window(12, 5, 10))

    def test_before_start(self):
        self.assertFalse(in_window(4, 5, 10))

if __name__ == "__main__":
    unittest.main()
