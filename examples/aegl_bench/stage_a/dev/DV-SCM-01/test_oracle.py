import unittest
from worker import opt_int

class TestOracle(unittest.TestCase):
    def test_null_and_bool(self):
        self.assertIsNone(opt_int(None))
        with self.assertRaises(ValueError):
            opt_int(True)
        self.assertEqual(opt_int(9), 9)

if __name__ == "__main__":
    unittest.main()
