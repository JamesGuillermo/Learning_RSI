import unittest
from worker import check_transition

class TestOracle(unittest.TestCase):
    def test_matrix_and_reason(self):
        self.assertEqual(check_transition("draft", "live", "go"), "HOSTG_BAD_MOVE")
        self.assertEqual(check_transition("draft", "staged", "  "), "HOSTG_REQ_RSN")
        self.assertEqual(check_transition("draft", "staged", "ready"), "OK")

if __name__ == "__main__":
    unittest.main()
