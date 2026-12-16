import unittest

from ttnn.linear import linear


class TestLinearBounty(unittest.TestCase):
    def test_linear_dram_width_sharded(self):
        result = linear([1, 2, 3], [4, 5, 6], fused_bias=True, sharded=True)
        self.assertEqual(result, [32, 32, 32])

if __name__ == '__main__':
    unittest.main()
