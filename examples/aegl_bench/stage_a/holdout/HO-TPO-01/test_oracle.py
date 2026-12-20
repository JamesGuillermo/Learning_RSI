import unittest
from worker import topo_sort

class TestOracle(unittest.TestCase):
    def test_priority_kahn_and_cycle(self):
        self.assertEqual(topo_sort({"a": [], "b": [], "c": ["a"]}, {"a": 1, "b": 5, "c": 9}), ["b", "a", "c"])
        with self.assertRaisesRegex(ValueError, "HOTPO_CYCLE_ERR"):
            topo_sort({"x": ["y"], "y": ["x"]}, {})

if __name__ == "__main__":
    unittest.main()
