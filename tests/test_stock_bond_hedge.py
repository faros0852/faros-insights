"""stock_bond_hedge의 순수 함수·정합성 검사 회귀 테스트. 인증키 없이 돈다.

실행:
    python3 -m unittest discover -s tests -v
"""

import unittest
import urllib.request
from datetime import date

from tests._expected_output import (
    check_labeled_numbers,
    check_no_em_dash,
    check_readme_numbers,
    check_sections,
    read_expected,
)
from tests._fixture_clients import first_difference, replaying, run_main_captured
import analyses.stock_bond_hedge as script
from analyses.stock_bond_hedge import (
    BOND_WEIGHT,
    DGS10,
    DROP_THRESHOLDS,
    DURATION_BASE,
    DURATIONS,
    EQUITY_WEIGHT,
    MAX_GAP_DAYS,
    MIN_YEAR_OBS,
    PERIODS,
    ROLL_WINDOW,
    SP500,
    TITLE_RULES,
    YEAR_EDGE_SLACK_DAYS,
    DataUnavailable,
    Pair,
    bond_leg,
    co_loss_share,
    corr_or_none,
    daily_changes,
    has_interior,
    ensure_definition,
    ensure_fresh,
    ensure_last_period_label,
    extreme,
    fmt_corr,
    fmt_pct,
    hedge_share,
    in_period,
    portfolio_returns,
    rolling_corr,
    stdev,
    to_date,
    worst_day,
    year_is_partial,
)

# FRED가 실제로 돌려주는 제목(expected/ 참조).
SP500_TITLE = "S&P 500"
DGS10_TITLE = ("Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity, "
               "Quoted on an Investment Basis")

# 작은 손계산 픽스처. 주가는 100에서 1%씩 움직이고 금리는 bp 단위로 뗀다.
EQUITY = {"20260105": 100.0, "20260106": 99.0, "20260107": 98.01, "20260108": 98.99, "20260119": 100.0}
YIELDS = {"20260105": 4.00, "20260106": 3.90, "20260107": 4.05, "20260108": 4.05, "20260119": 4.10}


class ConstantsTest(unittest.TestCase):
    """상수끼리의 정합성. 글의 전제가 되는 값이 조용히 바뀌면 여기서 잡힌다."""

    def test_weights_sum_to_one(self):
        self.assertAlmostEqual(EQUITY_WEIGHT + BOND_WEIGHT, 1.0, places=9)

    def test_base_duration_is_in_sensitivity_set_and_bracketed(self):
        """민감도는 기본 가정을 가운데 두고 양쪽으로 벌려야 '결론이 안 바뀐다'를 보일 수 있다."""
        self.assertIn(DURATION_BASE, DURATIONS)
        self.assertLess(min(DURATIONS), DURATION_BASE)
        self.assertGreater(max(DURATIONS), DURATION_BASE)

    def test_drop_thresholds_are_negative_and_decreasing(self):
        self.assertTrue(all(t < 0 for t in DROP_THRESHOLDS))
        self.assertEqual(list(DROP_THRESHOLDS), sorted(DROP_THRESHOLDS, reverse=True))
        self.assertAlmostEqual(DROP_THRESHOLDS[0], -0.01, places=9)   # 본문 기준

    def test_periods_are_contiguous_and_cover_the_sample(self):
        for (_, _, hi), (_, lo, _) in zip(PERIODS, PERIODS[1:]):
            self.assertEqual(hi, lo)                                   # 구간 사이에 빈 곳이 없다
        self.assertEqual(PERIODS[0][1], "20150101")
        self.assertEqual(PERIODS[-1][2], "99999999")

    def test_title_rules_cover_both_fred_series(self):
        self.assertEqual(set(TITLE_RULES), {SP500, DGS10})


class EnsureChecksTest(unittest.TestCase):
    """정합성 검사는 assert가 아니라 명시적 예외 - python -O에서도 살아야 한다."""

    def test_definition_check_accepts_real_titles(self):
        ensure_definition(SP500, SP500_TITLE)
        ensure_definition(DGS10, DGS10_TITLE)

    def test_definition_check_rejects_wrong_maturity_and_tips(self):
        with self.assertRaisesRegex(RuntimeError, "10-Year"):
            ensure_definition(DGS10, "Market Yield on U.S. Treasury Securities at 2-Year Constant Maturity")
        with self.assertRaisesRegex(RuntimeError, "Inflation-Indexed"):
            ensure_definition(DGS10, "Market Yield on U.S. Treasury Securities at 10-Year Constant "
                                     "Maturity, Quoted on an Investment Basis, Inflation-Indexed")
        with self.assertRaisesRegex(RuntimeError, "S&P 500"):
            ensure_definition(SP500, "Dow Jones Industrial Average")

    def test_fresh_check(self):
        ensure_fresh("한국", "20260915", date(2026, 9, 16))
        ensure_fresh("미국", "20260914", date(2026, 9, 16))             # FRED가 하루 늦은 것은 정상
        ensure_fresh("미국", "20260909", date(2026, 9, 16))             # 경계: 7일
        with self.assertRaisesRegex(RuntimeError, "뒤처진다"):
            ensure_fresh("미국", "20260908", date(2026, 9, 16))
        with self.assertRaisesRegex(RuntimeError, "절단"):
            ensure_fresh("한국", "20260917", date(2026, 9, 16))

    def test_last_period_label_must_match_the_last_observation_year(self):
        """AS_OF만 올리고 PERIODS를 두면 이듬해 관측이 조용히 '2026' 행에 섞인다."""
        ensure_last_period_label("2026", "20260915")
        ensure_last_period_label("2026", "20260101")
        with self.assertRaisesRegex(RuntimeError, "PERIODS"):
            ensure_last_period_label("2026", "20270104")
        with self.assertRaisesRegex(RuntimeError, "2025"):
            ensure_last_period_label("2026", "20251231")
        self.assertEqual(PERIODS[-1][0], "2026")

    def test_rolling_window_longer_than_sample_stops(self):
        with self.assertRaisesRegex(RuntimeError, "표본"):
            rolling_corr([1.0, 2.0, 3.0], [1.0, 3.0, 2.0], 5)
        with self.assertRaises(ValueError):
            rolling_corr([1.0, 2.0], [1.0, 3.0], 1)

    def test_empty_pair_stops(self):
        with self.assertRaisesRegex(DataUnavailable, "공통 영업일이 없다"):
            Pair("빈 쌍", {"20260105": 1.0}, {"20260106": 1.0})

    def test_pair_with_only_far_apart_days_stops(self):
        """공통일이 있어도 전부 연휴 간격이면 일간 변화가 하나도 안 남는다 - 조용히 빈 표를 찍지 않는다."""
        with self.assertRaisesRegex(DataUnavailable, "인접 영업일이 없다"):
            Pair("띄엄띄엄", {"20260105": 1.0, "20260120": 1.1}, {"20260105": 4.0, "20260120": 4.1})


class DailyChangesTest(unittest.TestCase):
    def test_returns_and_yield_changes(self):
        days = sorted(EQUITY)
        ret_days, eq, dy, skipped, _ = daily_changes(days, [EQUITY[d] for d in days], [YIELDS[d] for d in days])
        self.assertEqual(ret_days, ["20260106", "20260107", "20260108"])
        self.assertAlmostEqual(eq[0], -0.01, places=9)
        self.assertAlmostEqual(eq[1], -0.01, places=9)
        self.assertAlmostEqual(dy[0], -10.0, places=6)                 # 4.00 → 3.90 = −10bp
        self.assertAlmostEqual(dy[1], 15.0, places=6)
        self.assertAlmostEqual(dy[2], 0.0, places=9)

    def test_long_holiday_gap_is_dropped_not_counted_as_one_day(self):
        """20260108 → 20260119는 11일. 이 구간을 하루치 변화로 세면 꼬리가 부풀어 급락일 집계가 왜곡된다."""
        days = sorted(EQUITY)
        ret_days, _, _, skipped, _ = daily_changes(days, [EQUITY[d] for d in days], [YIELDS[d] for d in days])
        self.assertNotIn("20260119", ret_days)
        self.assertEqual(skipped, [("20260108", "20260119", 11)])

    def test_gap_boundary_is_inclusive(self):
        """정확히 MAX_GAP_DAYS(5일)면 남기고 6일이면 버린다 - 금·월 연휴(3일)와 설 연휴를 가른다."""
        eq5 = {"20260105": 100.0, "20260110": 101.0}
        y5 = {"20260105": 4.0, "20260110": 4.1}
        d5 = sorted(eq5)
        self.assertEqual(daily_changes(d5, [eq5[d] for d in d5], [y5[d] for d in d5])[0], ["20260110"])
        eq6 = {"20260105": 100.0, "20260111": 101.0}
        y6 = {"20260105": 4.0, "20260111": 4.1}
        d6 = sorted(eq6)
        self.assertEqual(daily_changes(d6, [eq6[d] for d in d6], [y6[d] for d in d6])[0], [])
        self.assertEqual(MAX_GAP_DAYS, 5)

    def test_one_sided_market_holiday_is_dropped(self):
        """주식시장만 열린 날이 두 공통일 사이에 끼면 주가는 2세션·금리는 1세션 변화라 '일간'이 아니다.

        실제 사례가 미 콜럼버스데이(채권시장만 휴장)다. 공통 영업일만 교집합으로 잡던 시절에는
        이런 쌍 22건이 미국 표본에 섞여 상관·급락일·60/40 수치를 흔들었다.
        """
        equity = {"20261009": 100.0, "20261012": 99.0, "20261013": 98.0}
        yields = {"20261009": 4.00, "20261013": 4.20}      # 10-12은 채권시장 휴장
        days = sorted(set(equity) & set(yields))           # ['20261009', '20261013']
        ret_days, eq, dy, skipped, misaligned = daily_changes(
            days, [equity[d] for d in days], [yields[d] for d in days],
            MAX_GAP_DAYS, sorted(equity), sorted(yields))
        self.assertEqual(ret_days, [])                     # 유일한 쌍이 버려진다
        self.assertEqual(skipped, [])                      # 4일 간격이라 연휴 규칙에는 안 걸린다
        self.assertEqual(misaligned, [("20261009", "20261013", "주가")])
        self.assertEqual(eq, [])
        self.assertEqual(dy, [])

    def test_symmetric_pair_survives_the_alignment_check(self):
        """두 계열 모두 사이 관측이 없으면 그대로 남는다 - 규칙이 과잉 제외를 하지 않는지 본다."""
        equity = {"20261009": 100.0, "20261013": 99.0}
        yields = {"20261009": 4.00, "20261013": 4.20}
        days = sorted(set(equity) & set(yields))
        ret_days, _, dy, _, misaligned = daily_changes(
            days, [equity[d] for d in days], [yields[d] for d in days],
            MAX_GAP_DAYS, sorted(equity), sorted(yields))
        self.assertEqual(ret_days, ["20261013"])
        self.assertEqual(misaligned, [])
        self.assertAlmostEqual(dy[0], 20.0, places=6)

    def test_bond_only_session_is_attributed_to_the_yield_side(self):
        """반대 방향(채권시장만 열린 날)도 같은 규칙으로 걸리고, 어느 쪽인지 기록된다."""
        equity = {"20261009": 100.0, "20261013": 99.0}
        yields = {"20261009": 4.00, "20261012": 4.10, "20261013": 4.20}
        days = sorted(set(equity) & set(yields))
        ret_days, _, _, _, misaligned = daily_changes(
            days, [equity[d] for d in days], [yields[d] for d in days],
            MAX_GAP_DAYS, sorted(equity), sorted(yields))
        self.assertEqual(ret_days, [])
        self.assertEqual(misaligned, [("20261009", "20261013", "금리")])

    def test_alignment_check_is_skipped_when_raw_days_are_not_given(self):
        """원계열을 넘기지 않으면 예전 동작 그대로다 - 기존 호출부가 조용히 달라지지 않는지 본다."""
        equity = {"20261009": 100.0, "20261012": 99.0, "20261013": 98.0}
        yields = {"20261009": 4.00, "20261013": 4.20}
        days = sorted(set(equity) & set(yields))
        ret_days, _, _, _, misaligned = daily_changes(
            days, [equity[d] for d in days], [yields[d] for d in days])
        self.assertEqual(ret_days, ["20261013"])
        self.assertEqual(misaligned, [])

    def test_has_interior_is_strict_on_both_ends(self):
        """경계값은 사이 관측이 아니다 - 양 끝은 공통일 자신이므로 항상 존재한다."""
        self.assertFalse(has_interior(["20261009", "20261013"], "20261009", "20261013"))
        self.assertTrue(has_interior(["20261009", "20261012", "20261013"], "20261009", "20261013"))
        self.assertFalse(has_interior([], "20261009", "20261013"))

    def test_in_period_is_half_open(self):
        days = ["20211231", "20220103", "20251231", "20260102"]
        self.assertEqual(in_period(days, "20220101", "20260101"), [1, 2])
        self.assertEqual(in_period(days, "20260101", "99999999"), [3])


class PartialYearTest(unittest.TestCase):
    """표본 경계에 잘린 해에 *를 다는 규칙. 미국 2016년(9월 16일 시작)이 실제 사례다."""

    def test_year_cut_by_sample_start_is_partial(self):
        days = ["20160919", "20211231"]
        self.assertTrue(year_is_partial(days, 2016))
        self.assertFalse(year_is_partial(days, 2017))
        self.assertFalse(year_is_partial(days, 2021))

    def test_current_year_is_partial(self):
        days = ["20150105", "20260915"]
        self.assertTrue(year_is_partial(days, 2026))
        self.assertFalse(year_is_partial(days, 2015))     # 1월 1~4일은 휴장 - 봐주는 범위

    def test_slack_boundary(self):
        self.assertFalse(year_is_partial([f"201501{1 + YEAR_EDGE_SLACK_DAYS:02d}", "20261231"], 2015))
        self.assertTrue(year_is_partial([f"201501{2 + YEAR_EDGE_SLACK_DAYS:02d}", "20261231"], 2015))
        self.assertEqual(YEAR_EDGE_SLACK_DAYS, 7)

    def test_empty_sample_is_not_marked(self):
        self.assertFalse(year_is_partial([], 2015))


class SignConventionTest(unittest.TestCase):
    """부호 규약이 코드에서도 지켜지는지 - 이 글의 핵심 함정."""

    def test_positive_corr_means_hedge_worked(self):
        """주가가 내릴 때 금리도 내리는(= 채권 이익) 표본은 상관이 양수이고 헤지 비율이 100%다."""
        eq = [-0.02, -0.01, 0.01, 0.02]
        dy = [-8.0, -4.0, 4.0, 8.0]
        idx = list(range(4))
        self.assertGreater(corr_or_none(eq, dy, idx, min_obs=2), 0.0)
        self.assertEqual(hedge_share(eq, dy, idx, -0.01), (2, 2, 1.0))
        self.assertEqual(co_loss_share(eq, dy, idx), (0, 0.0))

    def test_negative_corr_means_both_lose(self):
        eq = [-0.02, -0.01, 0.01, 0.02]
        dy = [8.0, 4.0, -4.0, -8.0]
        idx = list(range(4))
        self.assertLess(corr_or_none(eq, dy, idx, min_obs=2), 0.0)
        self.assertEqual(hedge_share(eq, dy, idx, -0.01), (2, 0, 0.0))
        self.assertEqual(co_loss_share(eq, dy, idx), (2, 0.5))

    def test_flat_yield_day_counts_as_not_helped(self):
        """금리가 그대로면 채권 다리 손익이 0이라 '받쳐 줬다'로 세지 않는다. 동시 손실에도 안 들어간다."""
        eq = [-0.03]
        dy = [0.0]
        self.assertEqual(hedge_share(eq, dy, [0], -0.01), (1, 0, 0.0))
        self.assertEqual(co_loss_share(eq, dy, [0]), (0, 0.0))

    def test_threshold_is_inclusive_and_monotone_in_count(self):
        eq = [-0.010, -0.0099, -0.02, -0.03]
        dy = [-1.0, -1.0, 1.0, -1.0]
        idx = list(range(4))
        self.assertEqual(hedge_share(eq, dy, idx, -0.01)[0], 3)        # −1.00%는 '이하'에 든다
        self.assertEqual(hedge_share(eq, dy, idx, -0.02)[0], 2)
        self.assertEqual(hedge_share(eq, dy, idx, -0.03)[0], 1)

    def test_empty_slice_gives_none_not_zero(self):
        """급락일이 하나도 없는 구간의 비율은 0%가 아니라 '정의되지 않음'이다."""
        self.assertEqual(hedge_share([0.01], [1.0], [0], -0.01), (0, 0, None))
        self.assertEqual(co_loss_share([], [], []), (0, None))
        self.assertEqual(fmt_pct(None), "-")


class CorrelationTest(unittest.TestCase):
    def test_min_obs_guard_reports_insufficient_sample(self):
        eq = [0.01 * i for i in range(10)]
        dy = [1.0 * i for i in range(10)]
        self.assertIsNone(corr_or_none(eq, dy, list(range(10))))        # 10 < MIN_YEAR_OBS
        self.assertEqual(fmt_corr(None), "표본 부족")
        r = corr_or_none(eq, dy, list(range(10)), min_obs=5)
        self.assertAlmostEqual(r, 1.0, places=9)
        self.assertEqual(fmt_corr(r), "+1.000")
        self.assertEqual(MIN_YEAR_OBS, 30)

    def test_rolling_corr_length_and_window_alignment(self):
        eq = [0.01, -0.01, 0.02, -0.02, 0.03, -0.03]
        dy = [1.0, -1.0, 2.0, -2.0, 3.0, -3.0]
        rc = rolling_corr(eq, dy, 3)
        self.assertEqual(len(rc), len(eq) - 3 + 1)
        self.assertTrue(all(abs(v - 1.0) < 1e-12 for v in rc))
        self.assertEqual(ROLL_WINDOW, 60)

    def test_extreme_prefers_earliest_on_tie(self):
        days = ["20260101", "20260102", "20260103"]
        vals = [-0.5, 0.3, 0.3]
        self.assertEqual(extreme(days, vals, want_max=True), ("20260102", 0.3))
        self.assertEqual(extreme(days, vals, want_max=False), ("20260101", -0.5))
        with self.assertRaises(ValueError):
            extreme([], [], want_max=True)


class PortfolioTest(unittest.TestCase):
    def test_bond_leg_is_duration_times_yield_change(self):
        self.assertAlmostEqual(bond_leg(10.0, 8.0), -0.80, places=9)    # +10bp, D=8 → −0.80%
        self.assertAlmostEqual(bond_leg(-10.0, 8.0), 0.80, places=9)
        self.assertAlmostEqual(bond_leg(10.0, 6.0), -0.60, places=9)

    def test_bond_leg_never_prints_negative_zero(self):
        """금리가 그대로인 날 −0.0이 나오면 표에 '-0.00%'가 찍힌다."""
        self.assertEqual(str(bond_leg(0.0, 8.0)), "0.0")

    def test_portfolio_is_weighted_sum(self):
        eq = [-0.0264]
        dy = [8.0]
        port = portfolio_returns(eq, dy, [0], 8.0)
        self.assertAlmostEqual(port[0] * 100.0, 0.6 * (-2.64) + 0.4 * (-0.64), places=9)

    def test_worst_day_decomposition_adds_back_to_portfolio(self):
        eq = [-0.05, -0.1198, 0.01]
        dy = [10.0, -21.0, 0.0]
        i, port, eqr, bnd = worst_day(eq, dy, [0, 1, 2], 8.0)
        self.assertEqual(i, 1)
        self.assertAlmostEqual(eqr, -11.98, places=9)
        self.assertAlmostEqual(bnd, 1.68, places=9)
        self.assertAlmostEqual(port, 0.6 * eqr + 0.4 * bnd, places=9)

    def test_co_loss_share_is_independent_of_duration(self):
        """동시 손실일 비율은 부호만 보므로 듀레이션과 무관하다 - 출력이 세 번 같은 값을 찍는 근거."""
        eq = [-0.01, -0.02, 0.01, -0.005]
        dy = [5.0, -5.0, 5.0, 5.0]
        base = co_loss_share(eq, dy, list(range(4)))
        sds = []
        for dur in DURATIONS:
            sd = stdev(portfolio_returns(eq, dy, list(range(4)), dur))
            self.assertGreater(sd, 0.0)
            sds.append(sd)
            self.assertEqual(co_loss_share(eq, dy, list(range(4))), base)   # 듀레이션을 바꿔도 그대로
        # 변하는 것과 안 변하는 것의 대비: sd는 세 듀레이션에서 서로 다르다.
        self.assertEqual(len(set(sds)), len(DURATIONS))

    def test_equity_only_sd_is_independent_of_duration(self):
        """'주식 sd' 열의 근거 - 주식 다리만의 표준편차는 채권 가정과 무관해 세 표에서 같다."""
        eq = [-0.01, -0.02, 0.01, -0.005]
        dy = [5.0, -5.0, 5.0, 5.0]
        eq_sd = stdev([eq[i] for i in range(4)])
        port_sds = {stdev(portfolio_returns(eq, dy, list(range(4)), dur)) for dur in DURATIONS}
        self.assertEqual(len(port_sds), len(DURATIONS))
        self.assertNotIn(eq_sd, port_sds)

    def test_worst_day_can_change_with_duration(self):
        """반면 최악일은 듀레이션에 따라 바뀔 수 있다(미국 2022-2025 구간이 실제로 그렇다)."""
        eq = [-0.0597, -0.0388]
        dy = [-5.0, 28.0]
        self.assertEqual(worst_day(eq, dy, [0, 1], 6.0)[0], 0)
        self.assertEqual(worst_day(eq, dy, [0, 1], 10.0)[0], 1)
        with self.assertRaises(ValueError):
            worst_day(eq, dy, [], 8.0)

    def test_stdev_is_sample_standard_deviation(self):
        self.assertAlmostEqual(stdev([1.0, 2.0, 3.0, 4.0]), 1.2909944487358056, places=12)
        with self.assertRaises(ValueError):
            stdev([1.0])


class HelperTest(unittest.TestCase):
    def test_to_date(self):
        self.assertEqual(to_date("20260915"), date(2026, 9, 15))

    def test_fmt_pct(self):
        self.assertEqual(fmt_pct(0.278), "27.8%")
        self.assertEqual(fmt_pct(0.0), "0.0%")


class ExpectedOutputTest(unittest.TestCase):
    """expected/와 스크립트·README의 가벼운 정합 검사 - 절 제목·U+2014·README 인용 수치.
    출력 전체의 byte-for-byte 비교는 아래 SnapshotTest가 한다."""
    NAME = "stock_bond_hedge"
    README_NUMBERS = ("2847", "2470", "-0.377", "-0.424", "69.8%", "44.2%", "27.8%", "60.4%", "45.6%",
                      "33.3%", "13.9%", "24.9%", "32.8%", "19.7%", "25.1%", "-0.703", "-0.714",
                      "78.9%", "86.2%", "0.68%", "0.72%", "0.58%", "-6.52%", "-11.98%", "-1.84%",
                      "-2.64%", "20160916", "3.95%", "0.84%", "20160919")

    def test_section_titles_match_main(self):
        check_sections(self, self.NAME)

    def test_no_em_dash_in_expected(self):
        check_no_em_dash(self, self.NAME)

    # (expected 열쇠말, README 불릿 열쇠말, 값들). 값이 '어느 줄·어느 주장'에 붙어 있는지까지 본다.
    # 위 README_NUMBERS는 '문서 어딘가에 있는가'만 보므로 한국·미국이나 두 구간을 맞바꾼 오기를 놓친다.
    README_CLAIMS = (
        ("  2026        -0.377", "연간 상관은 2026년", ("-0.377", "-0.424")),
        ("  2019        +0.417", "연간 상관은 2026년", ("+0.514", "+0.417")),  # README 불릿은 미국을 먼저 적는다
        ("  2020        -0.063", "연간 상관은 2026년", ("+0.480",)),
        ("  2015-2021            192", "주가가 **-1% 이하**", ("69.8%", "60.4%")),  # README 불릿은 미국 세 값을 먼저 적는다
        ("  2022-2025            147", "주가가 **-1% 이하**", ("44.2%", "45.6%")),
        ("  2026                  45", "주가가 **-1% 이하**", ("27.8%", "33.3%")),
        ("  2015-2021        1708", "전체 일수 중", ("13.9%", "19.7%")),  # README 불릿은 미국 세 값을 먼저 적는다
        ("  2022-2025         968", "전체 일수 중", ("24.9%", "25.1%")),
        ("  2026              171        43", "전체 일수 중", ("32.8%", "25.1%")),
        ("    2026년 171개", "60일 롤링 상관의 2026년 최저", ("-0.703",)),
        ("    2026년 174개", "60일 롤링 상관의 2026년 최저", ("-0.714",)),
        ("    2026년 음수인 날 135일", "60일 롤링 상관의 2026년 최저", ("78.9%",)),
        ("    2026년 음수인 날 150일", "60일 롤링 상관의 2026년 최저", ("86.2%",)),
        ("  8       2015-2021      1309", "60/40 근사(주식 60%", ("0.68%", "-6.52%", "-11.98%")),
        ("  8       2022-2025       987", "60/40 근사(주식 60%", ("0.72%",)),
        ("  8       2026            174", "60/40 근사(주식 60%", ("0.58%", "-1.84%", "-2.64%")),
        ("  8       2026            171", "주식 다리만의 표준편차", ("2.44%", "3.95%")),
        ("  8       2026            174", "주식 다리만의 표준편차", ("0.58%", "0.84%")),
        ("[미국 (S&P 500 / 미 10년)] 공통 영업일", "최근 10년만 보관", ("20160916",)),
        ("2015-2021 20160919", "구간 라벨은 달력 구간이지", ("20160919", "1309")),
    )

    def test_readme_numbers_are_in_expected(self):
        check_readme_numbers(self, self.NAME, self.README_NUMBERS)

    def test_readme_numbers_keep_their_labels(self):
        """숫자가 '있는지'가 아니라 '무엇의 숫자인지'까지 본다 - 한국·미국, 구간 맞바꿈을 잡는다."""
        check_labeled_numbers(self, self.NAME, self.README_CLAIMS)


class SnapshotTest(unittest.TestCase):
    """스냅샷: 픽스처(tests/fixtures/stock_bond_hedge.json, 글 작성 시점의 원자료 기록본)로 main()을 끝까지
    돌린 stdout이 expected/stock_bond_hedge.txt와 byte-for-byte 같아야 한다. 인증키·네트워크 없이 돈다.

    모듈의 EcosClient·FredClient와 urllib.request.urlopen을 픽스처 재생으로 바꾸므로, 어떤 경로로든
    네트워크에 나가려 하면 AssertionError로 실패한다. 픽스처가 없어도 skip이 아니라 실패다.
    계산 로직·출력 서식·상수 어느 하나가 바뀌면 여기서 잡힌다. 원자료가 개정됐는지는 이 테스트로
    알 수 없다 - 키를 넣고 실제로 돌려 expected/와 diff 해야 보인다.
    """
    NAME = "stock_bond_hedge"

    def test_main_output_matches_expected_byte_for_byte(self):
        actual = run_main_captured(script, self.NAME)
        expected = read_expected(self.NAME)
        self.assertEqual(actual, expected, first_difference(actual, expected))

    def test_replay_refuses_unrecorded_calls(self):
        with replaying(script, self.NAME) as fx:
            with self.assertRaises(AssertionError) as cm:
                script.EcosClient().series("817Y002", "D", "20150101", "20260916", "010200000")
            self.assertIn("다시 기록하라", str(cm.exception))
            with self.assertRaises(AssertionError):
                script.FredClient().title("DGS2")
            with self.assertRaises(AssertionError):
                urllib.request.urlopen("https://example.invalid/not-recorded")
        self.assertTrue(fx.ecos and fx.fred_series, "픽스처에 기록된 호출이 없다")


if __name__ == "__main__":
    unittest.main()
