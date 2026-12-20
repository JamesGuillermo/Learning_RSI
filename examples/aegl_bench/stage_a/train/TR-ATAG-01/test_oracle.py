import unittest
from worker import build_tag

class TestOracle(unittest.TestCase):
    def test_suffix_appended_once(self):
        self.assertEqual(build_tag("  User Login "), "user_login_atag")
        self.assertEqual(build_tag("sync_atag"), "sync_atag")

if __name__ == "__main__":
    unittest.main()
