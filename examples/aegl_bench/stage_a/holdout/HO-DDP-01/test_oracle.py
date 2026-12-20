import unittest
from worker import dedup_events

class TestOracle(unittest.TestCase):
    def test_keeps_highest_rev_by_pair(self):
        evts = [
            {"id": "1", "source": "s", "kind": "k", "rev": 1},
            {"id": "2", "source": "s", "kind": "k", "rev": 3},
            {"id": "3", "source": "s", "kind": "k", "rev": 2},
        ]
        res = dedup_events(evts)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["rev"], 3)

if __name__ == "__main__":
    unittest.main()
