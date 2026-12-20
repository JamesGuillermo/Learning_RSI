import unittest
from worker import next_delay

class TestOracle(unittest.TestCase):
    def test_lookup_table_and_terminal(self):
        self.assertEqual([next_delay(i) for i in range(4)], [0, 1, 3, 7])
        self.assertEqual(next_delay(4), -1)

if __name__ == "__main__":
    unittest.main()
