"""stats.pearson_r 회귀 테스트.

표준 라이브러리 unittest만 쓴다(런타임 의존성 없음 원칙과 같은 이유).

실행:
    python3 -m unittest discover -s tests -v
"""

import math
import unittest

from farosdata.stats import diff, pearson_r


class PearsonRTest(unittest.TestCase):
    def test_perfect_positive(self):
        self.assertAlmostEqual(pearson_r([1, 2, 3], [2, 4, 6]), 1.0)

    def test_perfect_negative(self):
        self.assertAlmostEqual(pearson_r([1, 2, 3], [3, 2, 1]), -1.0)

    def test_known_value(self):
        # 손으로 계산해 둔 값. 구현을 바꿔도 이 숫자는 유지돼야 한다.
        self.assertAlmostEqual(pearson_r([1, 2, 3, 4], [1, 3, 2, 4]), 0.8, places=10)

    def test_result_within_bounds(self):
        for xs, ys in ([[1, 2, 3], [2, 4, 6]], [[5, 1, 9, 3], [2, 8, 1, 7]]):
            r = pearson_r(xs, ys)
            self.assertGreaterEqual(r, -1.0)
            self.assertLessEqual(r, 1.0)

    # --- 큰 값에서의 붕괴 (교과서 공식이 조용히 0을 내놓던 자리) ---------------

    def test_large_magnitude_does_not_collapse(self):
        """cov / sqrt(vx * vy)를 그대로 쓰면 제곱 단계가 inf가 되어 0.0이 나왔다."""
        self.assertAlmostEqual(pearson_r([1e154, 2e154], [1e154, 2e154]), 1.0)

    def test_extreme_magnitude_does_not_overflow(self):
        """이 구간에서는 OverflowError로 죽었다."""
        self.assertAlmostEqual(pearson_r([1e200, 2e200], [1e200, 2e200]), 1.0)

    def test_sum_overflow_does_not_fake_perfect_correlation(self):
        """합이 inf가 되어 평균이 무너지면 nan이 clamp를 타고 1.0으로 나오던 자리.

        편차만 정규화하면 못 막는다. 평균을 구하기 전에 스케일을 낮춰야 한다.
        """
        r = pearson_r([1e308, 1.2e308, 1.4e308], [1.0, 3.0, 2.0])
        self.assertAlmostEqual(r, 0.5, places=10)

    def test_scale_invariance(self):
        """상관계수는 양의 스케일 변환에 불변이어야 한다."""
        base = pearson_r([1, 2, 3, 4], [1, 3, 2, 4])
        scaled = pearson_r([1e300, 2e300, 3e300, 4e300], [1, 3, 2, 4])
        self.assertAlmostEqual(base, scaled, places=10)

    def test_ulp_level_differences_survive_scaling(self):
        """나누기를 빼기보다 먼저 하면 ULP 차이가 반올림으로 사라지던 자리.

        넘치지도 예외도 나지 않고 틀린 값이 조용히 나오므로 셋 중 가장 나쁘다.
        기대값은 Decimal 80자리로 따로 계산해 둔 것이다.
        """
        r = pearson_r(
            [1e308, 1e308, 1e308, 1.0000000000000002e308],
            [1.0, 2.0, 3.0, 4.0],
        )
        self.assertAlmostEqual(r, 0.7745966692414834, places=12)

    def test_shift_invariance(self):
        """상관계수는 평행이동에도 불변이어야 한다."""
        base = pearson_r([1, 2, 3, 4], [1, 3, 2, 4])
        shifted = pearson_r([1_000_001, 1_000_002, 1_000_003, 1_000_004], [1, 3, 2, 4])
        self.assertAlmostEqual(base, shifted, places=12)

    def test_opposite_extremes_do_not_crash(self):
        """부호가 크게 엇갈려 뺄셈 자체가 넘치는 경우의 대체 경로."""
        r = pearson_r([1e308, -1e308, 5e307], [1.0, 2.0, 3.0])
        self.assertGreaterEqual(r, -1.0)
        self.assertLessEqual(r, 1.0)

    # --- 정의되지 않는 입력은 조용한 nan이 아니라 예외로 --------------------

    def test_nan_raises(self):
        with self.assertRaises(ValueError):
            pearson_r([1.0, math.nan, 3.0], [1.0, 2.0, 3.0])

    def test_infinity_raises(self):
        with self.assertRaises(ValueError):
            pearson_r([1.0, math.inf], [1.0, 2.0])

    def test_zero_deviation_raises(self):
        with self.assertRaises(ValueError):
            pearson_r([1, 1, 1], [1, 2, 3])

    def test_length_mismatch_raises(self):
        with self.assertRaises(ValueError):
            pearson_r([1, 2, 3], [1, 2])

    def test_too_few_observations_raises(self):
        with self.assertRaises(ValueError):
            pearson_r([1], [2])


class DiffTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(diff([1, 3, 6, 10]), [2, 3, 4])

    def test_single_element_yields_empty(self):
        self.assertEqual(diff([5]), [])

    def test_empty_yields_empty(self):
        self.assertEqual(diff([]), [])


if __name__ == "__main__":
    unittest.main()
