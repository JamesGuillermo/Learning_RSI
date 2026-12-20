import unittest
from worker import release_lease

class TestOracle(unittest.TestCase):
    def test_owner_required(self):
        self.assertEqual(release_lease("w1", "w2"), "DVLSE_REL_DENY")
        self.assertEqual(release_lease("w1", "w1"), "DVLSE_OWN_LOCK")

if __name__ == "__main__":
    unittest.main()
