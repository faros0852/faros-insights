"""ktb_ust_beta의 순수 함수·정합성 검사 회귀 테스트. 인증키 없이 돈다.

실행:
    python3 -m unittest discover -s tests -t . -v
"""

import unittest
import urllib.request
from datetime import date

from farosdata import Observation
from tests._expected_output import (
    check_labeled_numbers,
    check_no_em_dash,
    check_readme_numbers,
    check_sections,
    read_expected,
)
from tests._fixture_clients import first_difference, replaying, run_main_captured
import analyses.ktb_ust_beta as script
from analyses.ktb_ust_beta import (
    AS_OF,
    BASE_MAX_LAG_DAYS,
    BASE_RATE_ITEM_NAME,
    FIVE_PCT,
    HIKES_BY_YEAR,
    HIKES_THIS_YEAR,
    KTB_ITEM_NAMES,
    KTB_ITEMS,
    UST,
    UST_TITLE_MUST,
    YEAR_START_REF,
    YEARS,
    DataUnavailable,
    Pair,
    block_scan,
    block_sums,
    changes_bp,
    common_days,
    cumulate,
    days_at_or_above,
    dedup_by_us_day,
    duplicate_count,
    ensure_changes_in_schedule,
    ensure_definition,
    ensure_fresh,
    ensure_hikes,
    ensure_item_names,
    ensure_no_mpc_after_base_end,
    ensure_nonzero,
    ensure_same_days,
    ensure_sample_size,
    ensure_year_constants,
    first_item_names,
    fit_pairs,
    median_of,
    in_quarter,
    in_year,
    level_on_or_before,
    ols,
    pair_changes,
    pair_sds,
    percentile_rank,
    to_date,
    year_of,
    ymd,
)
from analyses.mpc_day_moves import MPC_DATES

# 2026년 9월 초의 실제 호가·종가(expected/ 참조). 국고채는 9/15까지, 미국은 9/14까지다
# - 계열별 마지막 관측일이 다르고, 9월 7일은 미국 노동절 휴장이라 짝짓기 함정이 다 들어 있다.
KTB10 = {"20260907": 4.385, "20260908": 4.401, "20260909": 4.401,
         "20260910": 4.453, "20260911": 4.540, "20260914": 4.536, "20260915": 4.600}
US10 = {"20260902": 4.79, "20260903": 4.77, "20260904": 4.78, "20260908": 4.80,
        "20260909": 4.83, "20260910": 4.95, "20260911": 4.96, "20260914": 4.97}
K_DAYS = sorted(KTB10)
U_DAYS = sorted(US10)


class ConstantsTest(unittest.TestCase):
    """상수끼리의 정합성."""

    def test_ktb_item_codes_are_distinct_and_not_the_5y_code(self):
        """817Y002의 5년은 010200001로 3년(010200000)과 한 자리 차이다."""
        codes = list(KTB_ITEMS.values())
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(KTB_ITEMS["3년"], "010200000")
        self.assertEqual(KTB_ITEMS["10년"], "010210000")
        self.assertNotIn("010200001", codes)

    def test_item_name_table_covers_every_tenor(self):
        self.assertEqual(set(KTB_ITEM_NAMES), set(KTB_ITEMS))
        self.assertEqual(KTB_ITEM_NAMES["10년"], "국고채(10년)")
        self.assertEqual(BASE_RATE_ITEM_NAME, "한국은행 기준금리")

    def test_hikes_are_keyed_by_year_and_match_as_of(self):
        """인상 목록은 연도에 고정된 이름이 아니라 대상 연도로 찾는다 - AS_OF만 올리면 비어서 걸린다."""
        self.assertEqual(HIKES_THIS_YEAR, HIKES_BY_YEAR[str(AS_OF.year)])
        self.assertEqual(HIKES_BY_YEAR.get("2099", ()), ())
        self.assertEqual(len(HIKES_THIS_YEAR), 2)
        for d, prev, new in HIKES_THIS_YEAR:
            self.assertEqual(d[:4], str(AS_OF.year), d)
            self.assertIn(d, MPC_DATES, d)
            self.assertAlmostEqual(new - prev, 0.25, places=9)
        self.assertEqual(HIKES_THIS_YEAR[0][2], HIKES_THIS_YEAR[1][1])   # 앞 인상의 결과가 뒤 인상의 출발점

    def test_fred_title_requirements_cover_every_series(self):
        self.assertEqual(set(UST_TITLE_MUST), set(UST))
        self.assertIn("10-Year", UST_TITLE_MUST["미10년"])
        self.assertIn("2-Year", UST_TITLE_MUST["미2년"])


class EnsureChecksTest(unittest.TestCase):
    """정합성 검사는 assert가 아니라 명시적 예외 - python -O에서도 살아야 한다."""

    def test_fresh_check_per_series(self):
        ensure_fresh("국고채", "20260915", date(2026, 9, 16))
        ensure_fresh("미 국채", "20260914", date(2026, 9, 16))     # FRED가 하루 늦는 것은 정상
        with self.assertRaisesRegex(RuntimeError, "뒤처진다"):
            ensure_fresh("미 국채", "20260901", date(2026, 9, 16))
        with self.assertRaisesRegex(RuntimeError, "절단"):
            ensure_fresh("국고채", "20260917", date(2026, 9, 16))

    def test_base_rate_freshness_uses_the_same_guard(self):
        """기준금리는 허용 lag만 14일로 넓고, 미래 관측일은 다른 계열과 똑같이 거부해야 한다."""
        ensure_fresh("기준금리", "20260915", AS_OF, BASE_MAX_LAG_DAYS)
        ensure_fresh("기준금리", "20260902", AS_OF, BASE_MAX_LAG_DAYS)   # 14일 안이면 정상
        with self.assertRaisesRegex(RuntimeError, "뒤처진다"):
            ensure_fresh("기준금리", "20260901", AS_OF, BASE_MAX_LAG_DAYS)
        with self.assertRaisesRegex(RuntimeError, "절단"):               # 미래 관측일
            ensure_fresh("기준금리", "20260917", AS_OF, BASE_MAX_LAG_DAYS)
        with self.assertRaisesRegex(RuntimeError, "절단"):
            ensure_fresh("기준금리", "20261231", AS_OF, BASE_MAX_LAG_DAYS)

    def test_item_name_mismatch_is_the_only_guard_against_wrong_series(self):
        ensure_item_names("10년", {"국고채(10년)"}, KTB_ITEM_NAMES["10년"])
        with self.assertRaisesRegex(RuntimeError, "국고채\\(5년\\)"):
            ensure_item_names("3년", {"국고채(5년)"}, KTB_ITEM_NAMES["3년"])
        with self.assertRaises(RuntimeError):                       # 항목 미지정으로 여러 금리가 섞인 경우
            ensure_item_names("기준금리", {"한국은행 기준금리", "CD(91일)"}, BASE_RATE_ITEM_NAME)
        with self.assertRaises(RuntimeError):
            ensure_item_names("10년", set(), KTB_ITEM_NAMES["10년"])

    def test_first_item_names_from_observations(self):
        obs = [Observation("20260915", 4.600, "연%", ("국고채(10년)",))]
        self.assertEqual(first_item_names(obs), {"국고채(10년)"})
        self.assertEqual(first_item_names([Observation("20260915", 4.6, "연%")]), {""})
        self.assertEqual(first_item_names([]), set())

    def test_fred_title_check_catches_wrong_maturity_and_real_yields(self):
        ensure_definition("DGS10", "Market Yield on U.S. Treasury Securities at 10-Year Constant Maturity, "
                          "Quoted on an Investment Basis", UST_TITLE_MUST["미10년"])
        with self.assertRaisesRegex(RuntimeError, "있어야 할 말"):
            ensure_definition("DGS2", "Market Yield ... at 10-Year Constant Maturity", UST_TITLE_MUST["미2년"])
        with self.assertRaisesRegex(RuntimeError, "없어야 할 말"):
            ensure_definition("DFII10", "Market Yield ... at 10-Year Constant Maturity, Inflation-Indexed",
                              UST_TITLE_MUST["미10년"])

    def test_changes_must_be_on_mpc_schedule(self):
        ensure_changes_in_schedule([("20260716", 2.50, 2.75), ("20260827", 2.75, 3.00)])
        with self.assertRaisesRegex(RuntimeError, "20260715"):      # 항목 코드 누락이 만드는 가짜 변경일
            ensure_changes_in_schedule([("20260715", 2.50, 2.75)])

    def test_hikes_check(self):
        changes = [("20260716", 2.50, 2.75), ("20260827", 2.75, 3.00)]
        ensure_hikes(changes)
        with self.assertRaisesRegex(RuntimeError, "변경이 없다"):
            ensure_hikes(changes[:1])
        with self.assertRaisesRegex(RuntimeError, "기대"):
            ensure_hikes([("20260716", 2.50, 2.75), ("20260827", 2.75, 3.25)])
        with self.assertRaisesRegex(RuntimeError, "인상 목록이 비어 있다"):
            ensure_hikes(changes, hikes=())                       # 빈 목록이면 아무것도 대조하지 않는다

    def test_hike_added_later_in_the_same_year_is_rejected(self):
        """같은 해 안에서 AS_OF를 새 금통위 뒤로 밀면 상수도 같이 올려야 한다.

        누락만 보던 시절에는 ECOS에 세 번째 인상이 실려도 통과해, 총변화는 새 인상을
        반영하는데 7절 인상 상세만 옛 두 건으로 남는 어긋남이 조용히 생겼다.
        """
        with self.assertRaisesRegex(RuntimeError, "20261126.*HIKES_BY_YEAR"):
            ensure_hikes([("20260716", 2.50, 2.75), ("20260827", 2.75, 3.00),
                          ("20261126", 3.00, 3.25)])

    def test_other_years_changes_do_not_trigger_the_extra_check(self):
        """대조 범위는 올해뿐이다 - 표본 앞쪽의 과거 인하·인상까지 상수에 적으라고 요구하지 않는다."""
        ensure_hikes([("20200528", 0.75, 0.50), ("20260716", 2.50, 2.75),
                      ("20260827", 2.75, 3.00)])

    def test_no_mpc_between_base_end_and_last_quote(self):
        mpc = ("20260716", "20260827", "20261022")
        ensure_no_mpc_after_base_end(["20240101", "20260915"], "20260915", mpc_dates=mpc)
        with self.assertRaisesRegex(RuntimeError, "금통위가 있다 \\['20260827'\\]"):
            ensure_no_mpc_after_base_end(["20240101", "20260826"], "20260915", mpc_dates=mpc)
        with self.assertRaisesRegex(RuntimeError, "비어"):
            ensure_no_mpc_after_base_end([], "20260915", mpc_dates=mpc)

    def test_sample_size_floor(self):
        ensure_sample_size("2026년", 173)
        with self.assertRaisesRegex(RuntimeError, "회귀 표본이 12일뿐"):
            ensure_sample_size("2026년", 12)

    def test_year_constants_are_tied_to_as_of(self):
        """AS_OF만 올리면 '연초 이후'가 15개월 누적이 된다 - 연도 상수를 같이 검사한다."""
        ensure_year_constants(AS_OF)                                # 저장소의 현재 상수 조합
        ensure_year_constants(date(2026, 1, 2))                     # 같은 해면 날짜는 상관없다
        with self.assertRaisesRegex(RuntimeError, "YEARS의 마지막 해"):
            ensure_year_constants(date(2027, 3, 1))
        with self.assertRaisesRegex(RuntimeError, "전년 말"):
            ensure_year_constants(date(2026, 9, 16), YEARS, "20241231", HIKES_THIS_YEAR)
        with self.assertRaisesRegex(RuntimeError, "전년 말"):       # 해만 맞고 12월 31일이 아닌 기준일
            ensure_year_constants(date(2026, 9, 16), YEARS, "20250101", HIKES_THIS_YEAR)
        with self.assertRaisesRegex(RuntimeError, "전년 말"):       # 같은 해 기준일 - 연초 이후가 아니다
            ensure_year_constants(date(2026, 9, 16), YEARS, "20261231", HIKES_THIS_YEAR)
        with self.assertRaisesRegex(RuntimeError, "인상 목록이 없다"):
            ensure_year_constants(date(2026, 9, 16), YEARS, YEAR_START_REF, ())
        with self.assertRaisesRegex(RuntimeError, "아닌 날짜가 있다"):
            ensure_year_constants(date(2026, 9, 16), YEARS, YEAR_START_REF, (("20250529", 2.75, 2.50),))

    def test_same_day_sets_between_tenors(self):
        """3년·10년 중 한쪽만 결측인 날이 생기면 다음 날 10년 차분이 2영업일치가 된다."""
        ensure_same_days({"20260914": 4.0, "20260915": 4.1}, {"20260914": 3.0, "20260915": 3.1},
                         "국고3년", "국고10년")
        with self.assertRaisesRegex(RuntimeError, "관측일이 다르다"):
            ensure_same_days({"20260914": 4.0}, {"20260914": 3.0, "20260915": 3.1}, "국고3년", "국고10년")

    def test_nonzero_denominator_guard(self):
        ensure_nonzero("2025년 베타", 0.2331)
        with self.assertRaisesRegex(RuntimeError, "분모가 0 이하"):
            ensure_nonzero("잔차", 0.0)
        with self.assertRaisesRegex(RuntimeError, "분모가 0 이하"):
            ensure_nonzero("잔차", -12.5)               # 음수면 부호가 뒤집힌 %가 나온다


class PairingTest(unittest.TestCase):
    """시차 짝짓기 - 이 스크립트의 핵심 함정."""

    def test_changes_bp_is_on_adjacent_observations(self):
        ch = changes_bp(K_DAYS, KTB10)
        self.assertNotIn("20260907", ch)                            # 첫날은 차분이 없다
        self.assertAlmostEqual(ch["20260911"], 8.7, places=9)
        self.assertAlmostEqual(ch["20260915"], 6.4, places=9)

    def test_lagged_pairing_uses_the_previous_us_session(self):
        """국고 9/15의 변화에는 미 9/14 세션의 변화가 붙는다. 같은 날짜가 아니다."""
        kc, uc = changes_bp(K_DAYS, KTB10), changes_bp(U_DAYS, US10)
        pairs, miss = pair_changes(K_DAYS, kc, U_DAYS, uc, lagged=True)
        self.assertEqual(miss, [])
        self.assertEqual([(p.day, p.us_day) for p in pairs],
                         [("20260908", "20260904"), ("20260909", "20260908"), ("20260910", "20260909"),
                          ("20260911", "20260910"), ("20260914", "20260911"), ("20260915", "20260914")])
        # 국고 9/11(+8.7bp)에 붙는 미국 변화는 9/10 세션(4.83 → 4.95, +12.0bp)의 것이다
        self.assertAlmostEqual(pairs[3].us_bp, 12.0, places=9)
        self.assertAlmostEqual(pairs[3].ktb_bp, 8.7, places=9)
        self.assertAlmostEqual(pairs[-1].us_bp, 1.0, places=9)      # 9/14 미국 세션 4.96 → 4.97
        self.assertAlmostEqual(pairs[-1].ktb_bp, 6.4, places=9)
        # 9/7은 미국 노동절 휴장이라 국고 9/8에 붙는 것은 9/4 세션이다
        self.assertAlmostEqual(pairs[0].us_bp, 1.0, places=9)

    def test_same_day_pairing_differs_and_drops_us_holidays(self):
        kc, uc = changes_bp(K_DAYS, KTB10), changes_bp(U_DAYS, US10)
        pairs, miss = pair_changes(K_DAYS, kc, U_DAYS, uc, lagged=False)
        self.assertEqual([p.day for p in pairs],
                         ["20260908", "20260909", "20260910", "20260911", "20260914"])
        self.assertEqual([p.day for p in pairs], [p.us_day for p in pairs])
        self.assertEqual(miss, ["20260915"])                        # 미국에 9/15 관측이 아직 없다
        # 같은 국고일에 붙는 미국 변화가 짝짓기 방식에 따라 다르다 - 이것이 함정이다
        lagged, _ = pair_changes(K_DAYS, kc, U_DAYS, uc, lagged=True)
        lag_by_day = {p.day: p.us_bp for p in lagged}
        same_by_day = {p.day: p.us_bp for p in pairs}
        self.assertAlmostEqual(lag_by_day["20260911"], 12.0, places=9)    # 전일(9/10) 세션
        self.assertAlmostEqual(same_by_day["20260911"], 1.0, places=9)    # 같은 날(9/11) 세션
        self.assertNotAlmostEqual(lag_by_day["20260910"], same_by_day["20260910"], places=6)  # +3.0 vs +12.0

    def test_lagged_pairing_counts_skipped_us_sessions_on_korean_holidays(self):
        """한국 연휴로 미국 세션이 여러 번 지나가면 마지막 하나만 붙는다 - 건너뛴 수를 센다."""
        k = {"20260101": 4.0, "20260108": 4.1}                      # 한국은 1/2~1/7 휴장이라 가정
        u = {"20251231": 4.00, "20260102": 4.05, "20260105": 4.06, "20260107": 4.10}
        pairs, miss = pair_changes(sorted(k), changes_bp(sorted(k), k),
                                   sorted(u), changes_bp(sorted(u), u), lagged=True)
        self.assertEqual(miss, [])
        self.assertEqual(pairs[0].us_day, "20260107")               # 마지막 세션 하나만 붙는다
        self.assertEqual(pairs[0].skipped_us, 2)                    # 1/2·1/5 세션은 짝에서 빠졌다
        self.assertAlmostEqual(pairs[0].us_bp, 4.0, places=9)       # 4.06 → 4.10, 누적(+10bp)이 아니다

    def test_pairing_reports_unmatched_days_instead_of_filling(self):
        k = {"20260105": 4.0, "20260106": 4.1}
        u = {"20260106": 4.0, "20260107": 4.1}
        pairs, miss = pair_changes(sorted(k), changes_bp(sorted(k), k),
                                   sorted(u), changes_bp(sorted(u), u), lagged=True)
        self.assertEqual(pairs, [])
        self.assertEqual(miss, ["20260106"])                        # 1/6 앞에 미국 변화가 없다

    def test_year_and_quarter_filters(self):
        kc, uc = changes_bp(K_DAYS, KTB10), changes_bp(U_DAYS, US10)
        pairs, _ = pair_changes(K_DAYS, kc, U_DAYS, uc, lagged=True)
        self.assertEqual(len(in_year(pairs, "2026")), 6)
        self.assertEqual(in_year(pairs, "2025"), [])
        self.assertEqual(len(in_quarter(pairs, "2026", "07", "09")), 6)
        self.assertEqual(in_quarter(pairs, "2026", "01", "03"), [])
        self.assertEqual(year_of("20260915"), "2026")


class RegressionTest(unittest.TestCase):
    def test_ols_recovers_a_known_line(self):
        xs = [1.0, 2.0, 3.0, 4.0]
        fit = ols(xs, [2.0 * x + 1.0 for x in xs])
        self.assertAlmostEqual(fit.beta, 2.0, places=9)
        self.assertAlmostEqual(fit.alpha, 1.0, places=9)
        self.assertAlmostEqual(fit.r2, 1.0, places=9)
        self.assertEqual(fit.n, 4)

    def test_ols_r2_is_r_squared_and_beta_is_not_r(self):
        """단순회귀라 R^2 = r^2다. 베타(기울기)와 r(흩어짐)은 다른 것을 잰다 - 글의 축이다."""
        xs = [-2.0, -1.0, 0.0, 1.0, 2.0]
        ys = [-4.0, -1.0, 0.0, 1.0, 4.0]
        fit = ols(xs, ys)
        self.assertAlmostEqual(fit.r2, fit.r ** 2, places=12)
        self.assertGreater(fit.beta, fit.r)                          # 기울기가 상관계수보다 클 수 있다
        # y의 흩어짐만 키우면 beta는 커지고 r은 그대로다
        big = ols(xs, [3.0 * y for y in ys])
        self.assertAlmostEqual(big.r, fit.r, places=12)
        self.assertAlmostEqual(big.beta, 3.0 * fit.beta, places=9)

    def test_ols_rejects_degenerate_input(self):
        with self.assertRaisesRegex(ValueError, "길이가 다르다"):
            ols([1.0, 2.0, 3.0], [1.0, 2.0])
        with self.assertRaisesRegex(ValueError, "3개 미만"):
            ols([1.0, 2.0], [1.0, 2.0])
        with self.assertRaisesRegex(ValueError, "편차가 0"):
            ols([1.0, 1.0, 1.0], [1.0, 2.0, 3.0])

    def test_fit_pairs_regresses_ktb_on_us(self):
        """설명변수가 미국, 피설명변수가 국고다. 뒤집으면 기울기가 달라진다."""
        kc, uc = changes_bp(K_DAYS, KTB10), changes_bp(U_DAYS, US10)
        pairs, _ = pair_changes(K_DAYS, kc, U_DAYS, uc, lagged=True)
        fit = fit_pairs(pairs)
        flipped = ols([p.ktb_bp for p in pairs], [p.us_bp for p in pairs])
        self.assertEqual(fit.n, 6)
        self.assertNotAlmostEqual(fit.beta, flipped.beta, places=6)
        self.assertAlmostEqual(fit.r, flipped.r, places=12)          # 상관계수는 방향과 무관


class DuplicateAndHorizonTest(unittest.TestCase):
    """미국 휴장이 만드는 중복 짝, 그리고 지평을 늘린 회귀."""

    def _pairs(self):
        kc, uc = changes_bp(K_DAYS, KTB10), changes_bp(U_DAYS, US10)
        pairs, _ = pair_changes(K_DAYS, kc, U_DAYS, uc, lagged=True)
        return pairs

    def test_duplicate_us_sessions_are_counted_and_removed(self):
        """미 노동절(9/7) 때문에 국고 9/7·9/8에 같은 9/4 세션이 붙는다."""
        pairs = self._pairs()
        us_days = [p.us_day for p in pairs]
        self.assertEqual(us_days.count("20260904"), 1)          # 이 표본은 9/8부터라 중복이 하나 빠졌다
        made_up = [Pair("20260907", "20260904", 1.0, 2.5, 0), *pairs]
        self.assertEqual(duplicate_count(made_up), 1)
        kept = dedup_by_us_day(made_up)
        self.assertEqual(len(kept), len(made_up) - 1)
        self.assertEqual(kept[0].day, "20260907")               # 첫 국고일만 남긴다
        self.assertNotIn("20260908", [p.day for p in kept])
        self.assertEqual(duplicate_count(kept), 0)
        self.assertEqual(duplicate_count(pairs), 0)

    def test_block_sums_are_non_overlapping_and_drop_the_tail(self):
        pairs = self._pairs()                                    # 6쌍
        xs, ys = block_sums(pairs, 5)
        self.assertEqual(len(xs), 1)                             # 5개 한 묶음, 나머지 1개는 버린다
        self.assertAlmostEqual(xs[0], sum(p.us_bp for p in pairs[:5]), places=9)
        self.assertAlmostEqual(ys[0], sum(p.ktb_bp for p in pairs[:5]), places=9)
        xs2, ys2 = block_sums(pairs, 3)
        self.assertEqual(len(xs2), 2)                            # 비중첩이라 3+3
        self.assertAlmostEqual(xs2[1], sum(p.us_bp for p in pairs[3:6]), places=9)
        self.assertEqual(block_sums(pairs, 10), ([], []))
        with self.assertRaises(ValueError):
            block_sums(pairs, 0)

    def test_block_sums_shift_with_the_start_offset(self):
        """묶기 시작점을 옮기면 다른 정렬이 된다 - offset 0 하나만 쓰면 결론이 그 정렬에 딸려 간다."""
        pairs = self._pairs()                                    # 6쌍
        xs0, _ = block_sums(pairs, 5, 0)
        xs1, ys1 = block_sums(pairs, 5, 1)
        self.assertEqual(len(xs1), 1)
        self.assertAlmostEqual(xs1[0], sum(p.us_bp for p in pairs[1:6]), places=9)
        self.assertAlmostEqual(ys1[0], sum(p.ktb_bp for p in pairs[1:6]), places=9)
        self.assertAlmostEqual(xs1[0] - xs0[0], pairs[5].us_bp - pairs[0].us_bp, places=9)  # 창이 한 칸 밀린다
        self.assertEqual(block_sums(pairs, 5, 2), ([], []))       # 남는 행이 4개뿐이다
        for bad in (-1, 5, 6):
            with self.assertRaises(ValueError):
                block_sums(pairs, 5, bad)

    def test_block_scan_covers_every_offset(self):
        """정렬 5가지를 전부 재고, 최소·중앙값·최대와 일간 계수 초과 정렬 수가 맞아야 한다."""
        pairs = [Pair(f"2026{(i // 28) + 1:02d}{(i % 28) + 1:02d}", "x", float(i % 7) - 3.0,
                      2.0 * (float(i % 7) - 3.0) + (1.0 if i % 3 else -1.0), 0)
                 for i in range(60)]
        sc = block_scan(pairs, 0.0, 5)
        self.assertEqual(sc.n_offsets, 5)
        self.assertEqual(len(sc.betas), 5)
        self.assertEqual(len(sc.counts), 5)
        self.assertEqual(sc.beta_min, min(sc.betas))
        self.assertEqual(sc.beta_max, max(sc.betas))
        self.assertEqual(sc.beta_med, median_of(list(sc.betas)))
        self.assertEqual(sc.wider, sum(1 for b in sc.betas if b > 0.0))
        self.assertEqual(sc.wider, 5)                             # 기울기 2 근방이라 전부 0보다 크다
        self.assertEqual(sc.wider, block_scan(pairs, 0.0, 5).wider)
        high = block_scan(pairs, max(sc.betas) + 1.0, 5)
        self.assertEqual(high.wider, 0)                           # 문턱을 최대보다 올리면 초과가 없다
        with self.assertRaises(ValueError):
            block_scan(pairs[:6], 0.0, 5)                         # 정렬마다 구간이 3개가 안 된다

    def test_median_of(self):
        self.assertEqual(median_of([3.0, 1.0, 2.0]), 2.0)
        self.assertEqual(median_of([4.0, 1.0, 3.0, 2.0]), 2.5)
        self.assertEqual(median_of([7.0]), 7.0)
        with self.assertRaises(ValueError):
            median_of([])

    def test_pair_sds_decompose_beta(self):
        """beta = r x sd_KTB / sd_US 가 성립해야 sd 열을 글에서 쓸 수 있다."""
        pairs = self._pairs()
        fit = fit_pairs(pairs)
        sd_k, sd_u = pair_sds(pairs)
        self.assertAlmostEqual(fit.beta, fit.r * sd_k / sd_u, places=9)
        with self.assertRaises(ValueError):
            pair_sds(pairs[:1])

    def test_cumulate_residual_is_zero_by_construction(self):
        """절편이 있는 OLS는 sum(y) = n*alpha + beta*sum(x)를 정확히 만족한다."""
        pairs = self._pairs()
        fit = fit_pairs(pairs)
        cum = cumulate(pairs, fit)
        self.assertAlmostEqual(cum.residual, 0.0, places=9)
        self.assertAlmostEqual(cum.fitted, cum.sum_y, places=9)
        self.assertAlmostEqual(cum.alpha_term + cum.beta_term, cum.fitted, places=9)
        self.assertAlmostEqual(cum.sum_x, sum(p.us_bp for p in pairs), places=9)
        self.assertEqual(cum.n, fit.n)
        # 기울기 항만 쓴 예측과 실제의 차이는 전부 절편 누적이다 - '설명되지 않는 몫'이 아니다
        self.assertAlmostEqual(cum.sum_y - cum.beta_term, cum.alpha_term, places=9)


class LevelTest(unittest.TestCase):
    def test_level_on_or_before_picks_the_last_observation(self):
        self.assertEqual(level_on_or_before(K_DAYS, KTB10, "20260913", "국고10년"), ("20260911", 4.540))
        self.assertEqual(level_on_or_before(K_DAYS, KTB10, "20260911", "국고10년"), ("20260911", 4.540))
        with self.assertRaisesRegex(DataUnavailable, "이하 관측치가 없다"):
            level_on_or_before(K_DAYS, KTB10, "20251231", "국고10년")     # 연초 기준값이 없으면 메우지 않는다

    def test_percentile_rank_rounds_away_float_noise(self):
        noisy = sorted([(4.536 - 4.97) * 100, -43.4, -43.5, -43.3])
        self.assertNotEqual((4.536 - 4.97) * 100, -43.4)
        self.assertAlmostEqual(percentile_rank(noisy, -43.4), 25.0)   # -43.5 하나만 '미만', 동점은 안 센다
        self.assertAlmostEqual(percentile_rank(noisy, (4.536 - 4.97) * 100), 25.0)
        self.assertAlmostEqual(percentile_rank(noisy, -43.4, decimals=17), 50.0)   # 반올림 없으면 노이즈가 동점을 '미만'으로 만든다
        with self.assertRaises(ValueError):
            percentile_rank([], 1.0)

    def test_common_days_intersects_and_truncates(self):
        self.assertEqual(common_days(KTB10, US10, "20260915"),
                         ["20260908", "20260909", "20260910", "20260911", "20260914"])
        self.assertEqual(common_days(KTB10, US10, "20260910"), ["20260908", "20260909", "20260910"])

    def test_days_at_or_above_includes_the_boundary(self):
        """'5% 이상'은 5.00을 포함한다 - 부등호를 >로 바꾸면 여기서 걸린다."""
        days = ["20070718", "20070719", "20070720", "20260914"]
        series = {"20070718": 4.999, "20070719": 5.00, "20070720": 5.04, "20260914": 4.97}
        self.assertEqual(days_at_or_above(days, series, FIVE_PCT), ["20070719", "20070720"])
        self.assertEqual(days_at_or_above(days, series, FIVE_PCT, since="20150101"), [])
        self.assertEqual(days_at_or_above(days, series, FIVE_PCT, since="20070720"), ["20070720"])
        self.assertEqual(days_at_or_above(days, series, 4.97),
                         ["20070718", "20070719", "20070720", "20260914"])
        self.assertEqual(days_at_or_above([], {}, FIVE_PCT), [])

    def test_date_helpers_round_trip(self):
        self.assertEqual(to_date("20260915"), date(2026, 9, 15))
        self.assertEqual(ymd(date(2026, 9, 15)), "20260915")


class ExpectedOutputTest(unittest.TestCase):
    """expected/와 스크립트·README의 가벼운 정합 검사 - 절 제목·U+2014·README 인용 수치."""
    NAME = "ktb_ust_beta"
    README_NUMBERS = ("0.59", "0.224", "0.325", "0.309", "+0.474", "+0.570", "+0.556",
                      "0.23", "2.5배", "+121.5bp", "+113.8bp", "+79.0bp", "+118.0bp",
                      "+46.6bp", "+74.9bp", "+50bp", "+42.5bp", "-43.4bp", "-84.9bp", "-15.0bp",
                      "4.97%", "5.0020%", "20070719", "2144", "2066", "173",
                      "5.35", "4.30", "1.245", "3.24", "4.89", "76", "0.585", "0.70",
                      "+88.0bp", "+51.9bp", "+69.6bp", "0.402")

    def test_section_titles_match_main(self):
        check_sections(self, self.NAME)

    def test_no_em_dash_in_expected(self):
        check_no_em_dash(self, self.NAME)

    # (expected 열쇠말, README 불릿 열쇠말, 값들). 값이 '어느 줄·어느 주장'에 붙어 있는지까지 본다.
    # 위 README_NUMBERS는 '문서 어딘가에 있는가'만 보므로 연도·국가·구간을 맞바꾼 오기를 놓친다.
    README_CLAIMS = (
        ("  2026    173", "2018년 이후 표본 최고", ("0.59",)),
        ("  2025    243", "2018년 이후 표본 최고", ("0.23",)),
        ("  Q1       59", "2018년 이후 표본 최고", ("0.60",)),
        ("  Q2       61", "2018년 이후 표본 최고", ("0.54",)),
        ("  Q3       53", "2018년 이후 표본 최고", ("0.63",)),
        ("  2026    173", "설명력은 최고가 아닙니다", ("0.224",)),
        ("  2026    173", "설명력은 최고가 아닙니다", ("+0.474",)),
        ("  2024    245", "설명력은 최고가 아닙니다", ("0.325",)),
        ("  2024    245", "설명력은 최고가 아닙니다", ("+0.570",)),
        ("  2023    246", "설명력은 최고가 아닙니다", ("0.309",)),
        ("  2023    246", "설명력은 최고가 아닙니다", ("+0.556",)),
        ("  2026    173", "sd_KTB / sd_US", ("5.35", "4.30", "1.245")),
        ("  2025    243", "sd_KTB / sd_US", ("3.24", "4.89")),
        ("한 미국 세션이 두 국고 영업일에 붙은 중복", "미국 휴장일에는", ("76", "3.5%")),
        ("중복 제거(미 세션당 첫 국고일만) 2026년", "미국 휴장일에는", ("n=169", "beta=0.585")),
        ("  2026    33~34", "지평을 늘리면 계수가 커지는데", ("0.70", "1.01", "0.85", "0.59")),  # README는 범위 뒤에 중앙값
        ("중복(같은 미국 세션에 붙은 둘째 국고일)을 뺀 2026년", "지평을 늘리면 계수가 커지는데",
         ("0.72", "1.11")),
        ("5행 합 계수가 일간 계수보다 큰 정렬: 44/45", "지평을 늘리면 계수가 커지는데", ("44",)),
        ("전일 짝 표본의 5행 합", "다만 이 합은", ("5행 합",)),
        ("  국고10년      20251231", "연초(2025-12-31) 이후 누적", ("+121.5bp",)),
        ("  국고3년       20251231", "연초(2025-12-31) 이후 누적", ("+113.8bp",)),
        ("  미10년       20251231", "연초(2025-12-31) 이후 누적", ("+79.0bp",)),
        ("  미2년        20251231", "연초(2025-12-31) 이후 누적", ("+118.0bp",)),
        ("국고10년 +46.6bp가 기대된다", "연초(2025-12-31) 이후 누적", ("+46.6bp",)),
        ("실제는 +121.5bp. 차이", "연초(2025-12-31) 이후 누적", ("+74.9bp",)),
        ("같은 기간 한국은행 기준금리는", "연초(2025-12-31) 이후 누적", ("+50bp",)),
        ("레벨 변화만 놓고 보면", "연초(2025-12-31) 이후 누적", ("+42.5bp",)),
        ("    설명변수 합", "이 차이는 잔차가 아니라 절편입니다", ("+88.0bp",)),
        ("    기울기 항", "이 차이는 잔차가 아니라 절편입니다", ("+51.9bp",)),
        ("    절편 누적", "이 차이는 잔차가 아니라 절편입니다", ("+69.6bp", "+0.402")),
        ("절편 누적 +69.6bp 가운데", "절편 = 인상폭이 아닙니다", ("72%",)),
        ("기울기만으로 본 차이 +74.9bp를 기준", "절편 = 인상폭이 아닙니다", ("67%",)),
        ("  최근 20260914", "한미 10년 스프레드", ("-43.4bp",)),
        ("  2026년 범위", "한미 10년 스프레드", ("-84.9bp", "-15.0bp")),
        ("  2026년 최고 종가", "미 10년은 FRED DGS10 종가 기준", ("4.97%",)),
        ("종가 기준 마지막 5.00% 이상", "미 10년은 FRED DGS10 종가 기준", ("20070719",)),
        ("  * 언론이 전한", "미 10년은 FRED DGS10 종가 기준", ("5.0020%",)),
        ("  전일 짝짓기 2144쌍", "핵심 함정은 시차 짝짓기입니다", ("2144",)),
        ("  같은 날 짝짓기 2066쌍", "핵심 함정은 시차 짝짓기입니다", ("2066",)),
    )

    def test_readme_numbers_are_in_expected(self):
        check_readme_numbers(self, self.NAME, self.README_NUMBERS)

    def test_readme_numbers_keep_their_labels(self):
        """숫자가 '있는지'가 아니라 '무엇의 숫자인지'까지 본다 - 연도·국가·구간 맞바꿈을 잡는다."""
        check_labeled_numbers(self, self.NAME, self.README_CLAIMS)


class SnapshotTest(unittest.TestCase):
    """스냅샷: 픽스처(tests/fixtures/ktb_ust_beta.json, 글 작성 시점의 ECOS·FRED 응답 기록본)로
    main()을 끝까지 돌린 stdout이 expected/ktb_ust_beta.txt와 byte-for-byte 같아야 한다.
    인증키·네트워크 없이 돈다."""
    NAME = "ktb_ust_beta"

    def test_main_output_matches_expected_byte_for_byte(self):
        actual = run_main_captured(script, self.NAME)
        expected = read_expected(self.NAME)
        self.assertEqual(actual, expected, first_difference(actual, expected))

    def test_replay_refuses_unrecorded_calls(self):
        with replaying(script, self.NAME) as fx:
            with self.assertRaises(AssertionError) as cm:
                script.EcosClient().search("817Y002", "D", "20171201", "20260916", "999999999")
            self.assertIn("다시 기록하라", str(cm.exception))
            with self.assertRaises(AssertionError):
                script.FredClient().series("DGS30", start="2000-01-01")
            with self.assertRaises(AssertionError):
                urllib.request.urlopen("https://example.invalid/not-recorded")
        self.assertTrue(fx.ecos, "픽스처에 기록된 호출이 없다")


if __name__ == "__main__":
    unittest.main()
