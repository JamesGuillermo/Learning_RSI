import unittest
from worker import is_mutable

class TestOracle(unittest.TestCase):
    def test_terminal_states(self):
        self.assertFalse(is_mutable("retired"))
        self.assertFalse(is_mutable("purged"))
        self.assertTrue(is_mutable("live"))

if __name__ == "__main__":
    unittest.main()
