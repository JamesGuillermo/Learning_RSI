import unittest
from worker import should_retry

class TestOracle(unittest.TestCase):
    def test_exact_allowlist(self):
        self.assertTrue(should_retry(429))
        self.assertTrue(should_retry(504))
        self.assertFalse(should_retry(500))

if __name__ == "__main__":
    unittest.main()
