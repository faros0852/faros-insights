"""us30y_real_yield_decomposition의 순수 함수 회귀 테스트. 인증키 없이 돈다.

실행:
    python3 -m unittest discover -s tests -v
"""

import unittest
from datetime import date

from analyses.us30y_real_yield_decomposition import (
    DataUnavailable,
    common_days,
    decompose,
    ensure_definition,
    ensure_fresh,
    max_abs_gap,
    months_back,
    on_or_before,
    peak,
    percentile_rank,
    quantile,
    share_text,
    spread,
)

D = date  # 짧게


class DecomposeTest(unittest.TestCase):
    def test_real_plus_bei_equals_nominal(self):
        """항등식: 실질 변화 + BEI 변화 = 명목 변화. 비중은 실질/명목."""
        nominal = {D(2025, 12, 31): 4.84, D(2026, 8, 31): 5.25}
        real = {D(2025, 12, 31): 2.62, D(2026, 8, 31): 2.99}
        r = decompose(nominal, real, D(2025, 12, 31), D(2026, 8, 31))
        self.assertAlmostEqual(r.nominal_bp, 41.0, places=9)
        self.assertAlmostEqual(r.real_bp, 37.0, places=9)
        self.assertAlmostEqual(r.bei_bp, 4.0, places=9)
        self.assertAlmostEqual(r.real_bp + r.bei_bp, r.nominal_bp, places=9)
        self.assertAlmostEqual(r.real_share_pct, 100.0 * 37 / 41, places=9)

    def test_zero_nominal_change_has_no_share(self):
        """명목이 안 움직였으면 비중은 0으로 나누는 대신 None이어야 한다."""
        nominal = {D(2026, 7, 31): 4.75, D(2026, 8, 31): 4.75}
        real = {D(2026, 7, 31): 2.47, D(2026, 8, 31): 2.44}
        r = decompose(nominal, real, D(2026, 7, 31), D(2026, 8, 31))
        self.assertEqual(r.nominal_bp, 0.0)
        self.assertIsNone(r.real_share_pct)
        self.assertAlmostEqual(r.bei_bp, 3.0, places=9)   # BEI가 실질 하락을 정확히 상쇄

    def test_bei_moving_against_gives_share_over_100(self):
        """실질이 명목보다 더 오르면(BEI 하락) 비중이 100%를 넘는다 - 오류가 아니라 정보다."""
        nominal = {D(2026, 5, 29): 4.99, D(2026, 8, 31): 5.25}
        real = {D(2026, 5, 29): 2.71, D(2026, 8, 31): 2.99}
        r = decompose(nominal, real, D(2026, 5, 29), D(2026, 8, 31))
        self.assertGreater(r.real_share_pct, 100.0)
        self.assertLess(r.bei_bp, 0.0)

    def test_missing_observation_raises(self):
        # 공통 영업일로 잡지 않은 날짜를 넣으면 조용히 메우지 않고 멈춘다.
        with self.assertRaises(DataUnavailable):
            decompose({D(2026, 1, 2): 4.8}, {D(2026, 1, 5): 2.6}, D(2026, 1, 2), D(2026, 1, 5))


class ShareTextTest(unittest.TestCase):
    """비중 표기: 명목 0 → 정의 안 됨, |Δ명목| < 5bp → 의미 없음, 그 외 정수 %."""

    @staticmethod
    def _dec(n0, n1, r0, r1):
        return decompose({D(2026, 7, 31): n0, D(2026, 8, 31): n1},
                         {D(2026, 7, 31): r0, D(2026, 8, 31): r1},
                         D(2026, 7, 31), D(2026, 8, 31))

    def test_labels(self):
        self.assertEqual(share_text(self._dec(4.84, 5.25, 2.62, 2.99)), "90%")
        self.assertEqual(share_text(self._dec(4.99, 5.25, 2.71, 2.99)), "108%")   # BEI 반대로
        self.assertEqual(share_text(self._dec(5.27, 5.25, 3.03, 2.99)), "의미 없음")  # −2bp 위의 200%
        self.assertEqual(share_text(self._dec(4.75, 4.75, 2.47, 2.44)), "정의 안 됨")

    def test_threshold_is_strict_and_symmetric(self):
        exactly_5 = self._dec(5.00, 5.05, 2.00, 2.03)
        self.assertEqual(share_text(exactly_5), "60%")
        self.assertEqual(share_text(self._dec(5.05, 5.00, 2.03, 2.00)), "60%")   # −5bp도 같다
        self.assertEqual(share_text(exactly_5, min_nominal_bp=10.0), "의미 없음")


class CommonDaysAndLookupTest(unittest.TestCase):
    def test_common_days_drops_fred_missing(self):
        """FRED 결측(".")은 FredClient가 빼고 주므로 한쪽에만 있는 날은 공통일에서 빠진다."""
        nominal = {D(2026, 1, 2): 4.8, D(2026, 1, 5): 4.9, D(2026, 1, 6): 4.9}
        real = {D(2026, 1, 2): 2.6, D(2026, 1, 6): 2.7}   # 1/5 실질 결측
        self.assertEqual(common_days(nominal, real), [D(2026, 1, 2), D(2026, 1, 6)])
        self.assertEqual(common_days(nominal, real, start=D(2026, 1, 3)), [D(2026, 1, 6)])
        self.assertEqual(common_days(nominal, real, end=D(2026, 1, 3)), [D(2026, 1, 2)])

    def test_on_or_before_takes_last_business_day(self):
        days = [D(2026, 5, 28), D(2026, 5, 29), D(2026, 6, 1)]
        self.assertEqual(on_or_before(days, D(2026, 5, 31)), D(2026, 5, 29))   # 일요일 → 금요일
        self.assertEqual(on_or_before(days, D(2026, 5, 29)), D(2026, 5, 29))
        with self.assertRaises(DataUnavailable):
            on_or_before(days, D(2026, 5, 27))

    def test_months_back_clamps_to_month_end(self):
        self.assertEqual(months_back(D(2026, 8, 31), 3), D(2026, 5, 31))
        self.assertEqual(months_back(D(2026, 8, 31), 1), D(2026, 7, 31))
        self.assertEqual(months_back(D(2026, 5, 31), 3), D(2026, 2, 28))   # 2월엔 31일이 없다
        self.assertEqual(months_back(D(2026, 1, 15), 1), D(2025, 12, 15))  # 연도 넘김


class PeakPercentileTest(unittest.TestCase):
    def test_peak_prefers_earliest_on_tie(self):
        s = {D(2026, 7, 31): 3.03, D(2026, 8, 17): 3.06, D(2026, 8, 18): 3.03, D(2026, 8, 19): 3.06}
        self.assertEqual(peak(s, sorted(s)), (D(2026, 8, 17), 3.06))
        with self.assertRaises(ValueError):
            peak(s, [])

    def test_percentile_rank_is_strictly_below_share(self):
        vals = [1.0, 2.0, 2.0, 3.0]
        self.assertAlmostEqual(percentile_rank(vals, 2.0), 25.0)   # 동점은 세지 않는다
        self.assertAlmostEqual(percentile_rank(vals, 10.0), 100.0)
        with self.assertRaises(ValueError):
            percentile_rank([], 1.0)

    def test_percentile_rank_rounds_away_float_noise_before_tie_check(self):
        """BEI = 명목 − 실질은 뺄셈 노이즈를 품는다(4.73 − 2.42 = 2.3100000000000005).

        같은 2.31%p인 날이 노이즈 때문에 '미만'과 '동점'으로 갈리면 백분위가 실행마다
        흔들린다. 반올림 후 비교하면 모두 동점으로 묶여 '미만' 비율만 남는다.
        """
        noisy = sorted([4.73 - 2.42, 4.71 - 2.40, 2.31, 2.30, 2.32])  # 8/28·8/21 BEI10, 둘 다 2.31
        self.assertNotEqual(4.73 - 2.42, 2.31)                         # 노이즈가 실제로 있는지
        self.assertAlmostEqual(percentile_rank(noisy, 2.31), 20.0)     # 2.30 하나만 '미만'
        self.assertAlmostEqual(percentile_rank(noisy, 4.73 - 2.42), 20.0)  # 노이즈 붙은 x도 같다
        self.assertAlmostEqual(percentile_rank(noisy, 4.73 - 2.42, decimals=17), 60.0)  # 반올림 없으면 동점 2.31이 '미만'으로 샌다
        real_sp = sorted([0.69, 0.64, 0.56, 2.99 - 2.44])              # 실질 30−10(%p), 마지막은 0.5500000000000003
        self.assertAlmostEqual(percentile_rank(real_sp, 0.55), 0.0)    # 반올림하면 동점, 미만 0


class QuantileSpreadTest(unittest.TestCase):
    def test_quantile_interpolates_and_holds_at_edges(self):
        """선형 보간 분위수. 오프바이원(len−1)과 p=0·1 경계가 흔한 실수 지점이다."""
        vals = [1.0, 2.0, 3.0, 4.0]
        self.assertAlmostEqual(quantile(vals, 0.5), 2.5)
        self.assertAlmostEqual(quantile(vals, 0.0), 1.0)
        self.assertAlmostEqual(quantile(vals, 1.0), 4.0)
        self.assertAlmostEqual(quantile(vals, 0.9), 3.7)
        self.assertAlmostEqual(quantile([5.0], 0.9), 5.0)   # 원소 하나면 어떤 p든 그 값
        with self.assertRaises(ValueError):
            quantile([], 0.5)

    def test_spread_is_a_minus_b_on_given_days(self):
        a = {D(2026, 8, 28): 5.22, D(2026, 8, 31): 5.25}
        b = {D(2026, 8, 28): 2.96, D(2026, 8, 31): 2.99}
        s = spread(a, b, [D(2026, 8, 31)])
        self.assertEqual(list(s), [D(2026, 8, 31)])
        self.assertAlmostEqual(s[D(2026, 8, 31)], 2.26, places=9)


class EnsureChecksTest(unittest.TestCase):
    """정합성 검사는 assert가 아니라 명시적 예외 - python -O에서도 살아야 한다."""

    def test_definition_check_catches_wrong_series(self):
        real_title = ("Market Yield on U.S. Treasury Securities at 30-Year Constant Maturity, "
                      "Quoted on an Investment Basis, Inflation-Indexed")
        nominal_title = real_title.replace(", Inflation-Indexed", "")
        ensure_definition("DFII30", real_title)            # 예외 없어야 한다
        ensure_definition("DGS30", nominal_title)
        with self.assertRaisesRegex(RuntimeError, "DGS30"):
            ensure_definition("DGS30", real_title)         # 명목 자리에 TIPS가 오면 중단
        with self.assertRaisesRegex(RuntimeError, "DFII30"):
            ensure_definition("DFII30", nominal_title.replace("30-Year", "5-Year"))

    def test_fresh_check(self):
        ensure_fresh(D(2026, 8, 28), D(2026, 8, 30))       # 주말: 이틀 지연은 정상
        with self.assertRaisesRegex(RuntimeError, "뒤처진다"):
            ensure_fresh(D(2026, 8, 1), D(2026, 8, 31))
        with self.assertRaisesRegex(RuntimeError, "절단"):
            ensure_fresh(D(2026, 9, 1), D(2026, 8, 31))

    def test_max_abs_gap_finds_worst_day(self):
        a = {D(2026, 1, 2): 2.30, D(2026, 1, 5): 2.31}
        b = {D(2026, 1, 2): 2.30, D(2026, 1, 5): 2.29}
        self.assertEqual(max_abs_gap(a, b, sorted(a))[0], D(2026, 1, 5))
        self.assertAlmostEqual(max_abs_gap(a, b, sorted(a))[1], 0.02, places=9)


if __name__ == "__main__":
    unittest.main()
