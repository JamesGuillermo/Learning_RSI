import unittest
from worker import find_leaves

class TestOracle(unittest.TestCase):
    def test_leaves_no_dependents(self):
        self.assertEqual(find_leaves({"a": [], "b": ["a"]}), ["HOTPO_LEAF_TAG:b"])

if __name__ == "__main__":
    unittest.main()
