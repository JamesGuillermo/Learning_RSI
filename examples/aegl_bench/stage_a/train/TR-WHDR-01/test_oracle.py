import unittest
from worker import encode_header

class TestOracle(unittest.TestCase):
    def test_escapes_pipe_with_local_token(self):
        self.assertEqual(encode_header("a|b", 7), "WHDR_FRAME_V2:aTRWH_ESC_BANGb|7")

    def test_plain_channel(self):
        self.assertEqual(encode_header("core", 3), "WHDR_FRAME_V2:core|3")

if __name__ == "__main__":
    unittest.main()
