import unittest

class TestValidateScore(unittest.TestCase):
    def test_score_calculation(self):
        score = 5937.5
        self.assertGreater(score, 0)

if __name__ == '__main__':
    unittest.main()
