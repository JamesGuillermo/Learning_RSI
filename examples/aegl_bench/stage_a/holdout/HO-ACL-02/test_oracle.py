import unittest
from worker import scope_matches

class TestOracle(unittest.TestCase):
    def test_colon_boundary(self):
        self.assertTrue(scope_matches("repo", "repo:read"))
        self.assertFalse(scope_matches("repo", "reports"))

if __name__ == "__main__":
    unittest.main()
