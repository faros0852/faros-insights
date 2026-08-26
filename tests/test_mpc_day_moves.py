"""mpc_day_moves의 순수 함수 회귀 테스트. 인증키 없이 돈다.

실행:
    python3 -m unittest discover -s tests -v
"""

import unittest
from datetime import date

from analyses.mpc_day_moves import (
    MPC_DATES,
    daily_moves_bp,
    decision_label,
    ensure_base_rate_coverage,
    ensure_changes_in_schedule,
    ensure_schedule_horizon,
    find_change_days,
    last_on_or_before,
    percentile_rank,
    quantile,
)


class FindChangeDaysTest(unittest.TestCase):
    def test_weekend_gap_lands_change_on_announcement_day(self):
        """기준금리 계열은 달력일 전체를 담는다. 인접 관측일 비교라 주말을 건너뛴
        관측(금→월)에서도 변경은 실제 발표일에 잡혀야 한다."""
        base = {
            "20241010": 3.5,
            "20241011": 3.25,   # 금요일 인하
            "20241012": 3.25,   # 주말에도 값이 있다
            "20241013": 3.25,
            "20241014": 3.25,
        }
        self.assertEqual(find_change_days(base), [("20241011", 3.5, 3.25)])

    def test_no_change_yields_empty(self):
        self.assertEqual(find_change_days({"20240101": 3.5, "20240102": 3.5}), [])

    def test_hardcoded_schedule_is_sorted_and_unique(self):
        """일정 하드코딩의 최소 방어선: 정렬·중복·연도별 8회."""
        self.assertEqual(list(MPC_DATES), sorted(set(MPC_DATES)))
        for year in ("2024", "2025", "2026"):
            self.assertEqual(sum(1 for d in MPC_DATES if d.startswith(year)), 8)


class EnsureChecksTest(unittest.TestCase):
    """정합성 검사는 assert가 아니라 명시적 예외 — python -O에서도 살아야 한다."""

    def test_as_of_beyond_schedule_raises(self):
        # 일정 상수는 2026년까지다. AS_OF만 2027년으로 올리면 확장 안내와 함께 중단.
        with self.assertRaisesRegex(RuntimeError, "MPC_DATES"):
            ensure_schedule_horizon(date(2027, 1, 15))

    def test_as_of_within_schedule_passes(self):
        ensure_schedule_horizon(date(2026, 12, 31))  # 예외 없어야 한다

    def test_change_outside_schedule_raises(self):
        with self.assertRaisesRegex(RuntimeError, "20240102"):
            ensure_changes_in_schedule([("20240102", 3.5, 3.25)])

    def test_change_on_schedule_passes(self):
        ensure_changes_in_schedule([("20241011", 3.5, 3.25)])

    def test_truncated_head_raises(self):
        # 계열이 중간부터 오면(앞부분 누락) 변경일을 통째로 놓칠 수 있다 — 중단.
        with self.assertRaisesRegex(RuntimeError, "앞부분"):
            ensure_base_rate_coverage(["20250101", "20250102"], "20240101",
                                      date(2025, 1, 3))

    def test_stale_tail_raises(self):
        # 끝이 너무 짧으면(뒷부분 누락) 최근 변경을 놓친다 — 허용 지연을 넘으면 중단.
        with self.assertRaisesRegex(RuntimeError, "뒤처진다"):
            ensure_base_rate_coverage(["20240101", "20240601"], "20240101",
                                      date(2024, 12, 31))

    def test_normal_lag_passes(self):
        # 이 계열은 며칠 늦게 갱신되는 것이 정상이다(expected는 3일 지연).
        ensure_base_rate_coverage(["20240101", "20260823"], "20240101",
                                  date(2026, 8, 26))

    def test_empty_series_raises(self):
        with self.assertRaisesRegex(RuntimeError, "비어"):
            ensure_base_rate_coverage([], "20240101", date(2024, 1, 2))


class DecisionLabelTest(unittest.TestCase):
    def test_directions(self):
        self.assertEqual(decision_label(2.50, 2.75), "인상")
        self.assertEqual(decision_label(3.50, 3.25), "인하")
        self.assertEqual(decision_label(2.75, 2.75), "동결")


class DailyMovesBpTest(unittest.TestCase):
    def test_moves_are_in_bp_and_skip_first_day(self):
        days = ["20260101", "20260102", "20260105"]
        series = {"20260101": 3.000, "20260102": 3.041, "20260105": 2.938}
        moves = daily_moves_bp(days, series)
        self.assertEqual(set(moves), {"20260102", "20260105"})
        self.assertAlmostEqual(moves["20260102"], +4.1, places=9)
        self.assertAlmostEqual(moves["20260105"], -10.3, places=9)


class QuantilePercentileTest(unittest.TestCase):
    def test_quantile_interpolates(self):
        vals = [1.0, 2.0, 3.0, 4.0, 5.0]
        self.assertAlmostEqual(quantile(vals, 0.5), 3.0)
        self.assertAlmostEqual(quantile(vals, 0.9), 4.6)
        self.assertAlmostEqual(quantile(vals, 1.0), 5.0)

    def test_percentile_rank_is_strictly_below_share(self):
        vals = [1.0, 2.0, 2.0, 3.0]
        self.assertAlmostEqual(percentile_rank(vals, 2.0), 25.0)   # 동점은 세지 않는다
        self.assertAlmostEqual(percentile_rank(vals, 10.0), 100.0)
        self.assertAlmostEqual(percentile_rank(vals, 0.5), 0.0)

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            quantile([], 0.5)
        with self.assertRaises(ValueError):
            percentile_rank([], 1.0)


class LastOnOrBeforeTest(unittest.TestCase):
    def test_carries_last_value_forward(self):
        """기준금리 계열이 늦게 갱신돼 끝이 짧아도 최근값으로 잇는다."""
        days = ["20260821", "20260822", "20260823"]
        series = {d: 2.75 for d in days}
        self.assertEqual(last_on_or_before(days, series, "20260823"), 2.75)
        self.assertEqual(last_on_or_before(days, series, "20260825"), 2.75)

    def test_before_first_observation_raises(self):
        with self.assertRaises(ValueError):
            last_on_or_before(["20260821"], {"20260821": 2.75}, "20260820")


if __name__ == "__main__":
    unittest.main()
