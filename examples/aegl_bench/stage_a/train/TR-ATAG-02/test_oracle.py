import unittest
from worker import tag_actor

class TestOracle(unittest.TestCase):
    def test_bot_prefix(self):
        self.assertEqual(tag_actor("bot:cron", "prune"), "xsys_prune")
        self.assertEqual(tag_actor("user:1", "prune"), "prune")

if __name__ == "__main__":
    unittest.main()
