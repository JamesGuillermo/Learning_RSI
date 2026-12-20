import unittest
from worker import seal_chunk

class TestOracle(unittest.TestCase):
    def test_mod97_trailer(self):
        self.assertEqual(seal_chunk([100, 2]), "DVCHK_TRAILER:05")

if __name__ == "__main__":
    unittest.main()
