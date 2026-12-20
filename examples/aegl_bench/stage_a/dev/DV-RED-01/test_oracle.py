import unittest
from worker import mask_id

class TestOracle(unittest.TestCase):
    def test_keep_ends_and_short(self):
        self.assertEqual(mask_id("ABCDEF12"), "AB[DVRED_MASK4]12")
        self.assertEqual(mask_id("ABCD"), "[DVRED_MASK4]")

if __name__ == "__main__":
    unittest.main()
