import unittest
from worker import check_epoch

class TestOracle(unittest.TestCase):
    def test_equal_epoch_rejected(self):
        self.assertEqual(check_epoch(5, 5), "DVLSE_STALE_EP")
        self.assertEqual(check_epoch(5, 6), "ACCEPTED")

if __name__ == "__main__":
    unittest.main()
