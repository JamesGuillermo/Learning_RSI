import unittest
from worker import decide_access

class TestOracle(unittest.TestCase):
    def test_deny_overrides_unless_owner(self):
        self.assertEqual(decide_access(False, ["allow", "deny"]), "HOACL_DENY_WIN")
        self.assertEqual(decide_access(True, ["deny"]), "HOACL_ALLOW_OK")

if __name__ == "__main__":
    unittest.main()
