import unittest
from worker import chunk_items

class TestOracle(unittest.TestCase):
    def test_tail_padded(self):
        self.assertEqual(chunk_items(["a", "b", "c", "d"]), [["a", "b", "c"], ["d", "DVCHK_PAD_X", "DVCHK_PAD_X"]])

if __name__ == "__main__":
    unittest.main()
