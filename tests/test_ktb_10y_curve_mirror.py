"""ktb_10y_curve_mirror의 순수 함수·정합성 검사 회귀 테스트. 인증키 없이 돈다.

실행:
    python3 -m unittest discover -s tests -v
"""

import unittest
import urllib.request
from datetime import date

from farosdata import Observation
from tests._expected_output import check_no_em_dash, check_readme_numbers, check_sections, read_expected
from tests._fixture_clients import first_difference, replaying, run_main_captured
import analyses.ktb_10y_curve_mirror as script
from analyses.ktb_10y_curve_mirror import (
    BASE_RATE_CHANGES,
    BASE_RATE_ITEM_NAME,
    HIKES_2026,
    HIKES_TO_300,
    KTB_ITEM_NAMES,
    KTB_ITEMS,
    DataUnavailable,
    common_days,
    days_at_or_above,
    decompose_10y,
    ensure_base_rate_coverage,
    ensure_changes_match,
    ensure_fresh,
    ensure_hikes,
    ensure_item_names,
    ensure_no_mpc_after_base_end,
    ensure_quoted,
    ensure_spread_identity,
    first_item_names,
    highest_after,
    identity_gap_bp,
    nearest_by_value,
    percentile_rank,
    spreads_bp,
    window_after,
)
from analyses.mpc_day_moves import MPC_DATES

# 2022-10-12·10-20·10-24와 2026-08-27·09-10의 실제 호가(expected/ 참조). 픽스처로 쓴다.
CURVE = {
    "3년": {"20221012": 4.107, "20221020": 4.350, "20221024": 4.305, "20260827": 3.755, "20260910": 3.930},
    "10년": {"20221012": 4.110, "20221020": 4.439, "20221024": 4.503, "20260827": 4.238, "20260910": 4.453},
    "30년": {"20221012": 3.940, "20221020": 4.198, "20221024": 4.335, "20260827": 4.510, "20260910": 4.661},
}
DAYS = sorted(CURVE["3년"])

# ECOS 변경일 목록 형식: (일자, 직전, 당일). 상수와 같은 날짜로 만든 '정상' 픽스처.
CHANGES_OK = [(d, 0.0, 0.0) for d in BASE_RATE_CHANGES]


class ConstantsTest(unittest.TestCase):
    """상수끼리의 정합성. 하드코딩한 표가 서로 어긋나면 여기서 잡힌다."""

    def test_base_rate_changes_sorted_and_unique(self):
        self.assertEqual(list(BASE_RATE_CHANGES), sorted(set(BASE_RATE_CHANGES)))

    def test_hikes_are_in_change_table_and_in_mpc_schedule(self):
        for d, prev, new in HIKES_TO_300:
            self.assertIn(d, BASE_RATE_CHANGES)
            self.assertEqual(new, 3.00)
            self.assertLess(prev, new)
        self.assertIn("20260827", MPC_DATES)   # 2024년 이후 변경일은 금통위 일정에도 있어야 한다

    def test_post_2024_changes_are_on_mpc_dates(self):
        horizon = min(MPC_DATES)[:4]
        for d in BASE_RATE_CHANGES:
            if d[:4] >= horizon:
                self.assertIn(d, MPC_DATES, d)

    def test_hikes_2026_are_change_days_on_mpc_schedule(self):
        """백분위 표에 표시하는 2026년 인상일 두 개는 추이표와 금통위 일정 양쪽에 있어야 한다."""
        for d in HIKES_2026:
            self.assertIn(d, BASE_RATE_CHANGES, d)
            self.assertIn(d, MPC_DATES, d)
        self.assertEqual(HIKES_2026[-1], HIKES_TO_300[-1][0])   # 마지막이 3.00%로 올린 날

    def test_ktb_item_codes_are_distinct_and_5y_differs_from_3y(self):
        """817Y002의 5년(010200001)은 3년(010200000)과 한 자리 차이 - 같은 코드를 두 만기에 적으면 여기서 죽는다."""
        codes = list(KTB_ITEMS.values())
        self.assertEqual(len(codes), len(set(codes)))
        self.assertEqual(KTB_ITEMS["5년"], "010200001")
        self.assertEqual(KTB_ITEMS["3년"], "010200000")
        self.assertEqual(KTB_ITEMS["10년"], "010210000")

    def test_item_name_table_covers_every_tenor(self):
        self.assertEqual(set(KTB_ITEM_NAMES), set(KTB_ITEMS))
        self.assertEqual(KTB_ITEM_NAMES["3년"], "국고채(3년)")
        self.assertEqual(KTB_ITEM_NAMES["5년"], "국고채(5년)")
        self.assertEqual(BASE_RATE_ITEM_NAME, "한국은행 기준금리")


class EnsureChecksTest(unittest.TestCase):
    """정합성 검사는 assert가 아니라 명시적 예외 - python -O에서도 살아야 한다."""

    def test_fresh_check(self):
        ensure_fresh("20260910", date(2026, 9, 10))
        ensure_fresh("20260904", date(2026, 9, 7))                 # 주말 지연은 정상
        with self.assertRaisesRegex(RuntimeError, "뒤처진다"):
            ensure_fresh("20260828", date(2026, 9, 10))
        with self.assertRaisesRegex(RuntimeError, "절단"):
            ensure_fresh("20260911", date(2026, 9, 10))

    def test_base_rate_coverage(self):
        ensure_base_rate_coverage(["20200101", "20260908"], "20200101", date(2026, 9, 10))
        with self.assertRaisesRegex(RuntimeError, "앞부분"):
            ensure_base_rate_coverage(["20220101", "20260908"], "20200101", date(2026, 9, 10))
        with self.assertRaisesRegex(RuntimeError, "뒷부분"):
            ensure_base_rate_coverage(["20200101", "20260801"], "20200101", date(2026, 9, 10))
        with self.assertRaisesRegex(RuntimeError, "비어"):
            ensure_base_rate_coverage([], "20200101", date(2026, 9, 10))

    def test_no_mpc_between_base_end_and_last_quote(self):
        """기준금리 계열 끝(14일 지연 허용) 이후 END 사이에 금통위가 있으면 옛 값을 이어 붙이게 되므로 중단."""
        mpc = ("20260716", "20260827", "20261022")
        ensure_no_mpc_after_base_end(["20200101", "20260908"], "20260910", mpc_dates=mpc)   # 정상: 8/27이 계열 안
        ensure_no_mpc_after_base_end(["20200101", "20260827"], "20260827", mpc_dates=mpc)   # 당일이 계열 끝이면 정상
        with self.assertRaisesRegex(RuntimeError, "금통위가 있다 \\['20260827'\\]"):
            ensure_no_mpc_after_base_end(["20200101", "20260826"], "20260910", mpc_dates=mpc)
        with self.assertRaisesRegex(RuntimeError, "20261022"):
            ensure_no_mpc_after_base_end(["20200101", "20261021"], "20261022", mpc_dates=mpc)   # END 당일 금통위도 잡는다
        ensure_no_mpc_after_base_end(["20200101", "20261021"], "20261021", mpc_dates=mpc)       # END가 금통위 전날이면 정상
        with self.assertRaisesRegex(RuntimeError, "비어"):
            ensure_no_mpc_after_base_end([], "20260910", mpc_dates=mpc)

    def test_changes_match_is_bidirectional(self):
        ensure_changes_match(CHANGES_OK)                            # 정상
        with self.assertRaisesRegex(RuntimeError, "추이표에 없는 변경일 \\['20250101'\\]"):
            ensure_changes_match(CHANGES_OK + [("20250101", 3.0, 3.1)])   # 항목 코드 누락이 만드는 가짜 변경일
        with self.assertRaisesRegex(RuntimeError, "못 찾은 변경일 \\['20260827'\\]"):
            ensure_changes_match([c for c in CHANGES_OK if c[0] != "20260827"])   # 계열이 잘려 놓친 변경일

    def test_changes_after_horizon_must_be_on_mpc_dates(self):
        # 추이표와는 맞지만 금통위 일정에 없는 2024년 이후 날짜 → 두 번째 검사에서 잡힌다.
        with self.assertRaisesRegex(RuntimeError, "금통위 일정"):
            ensure_changes_match([("20250102", 3.0, 2.75)], expected=("20250102",), mpc_dates=("20250116",))
        ensure_changes_match([("20200317", 1.25, 0.75)], expected=("20200317",), mpc_dates=("20240111",))  # 지평 이전은 검사 안 함

    def test_hikes_check(self):
        changes = [("20221012", 2.50, 3.00), ("20260827", 2.75, 3.00)]
        ensure_hikes(changes)
        with self.assertRaisesRegex(RuntimeError, "변경이 없다"):
            ensure_hikes(changes[:1])
        with self.assertRaisesRegex(RuntimeError, "기대"):
            ensure_hikes([("20221012", 2.50, 3.00), ("20260827", 2.75, 3.25)])

    def test_quoted_check_lists_missing_pairs(self):
        ensure_quoted(CURVE, ("20221012", "20260910"), ("3년", "10년", "30년"))
        with self.assertRaisesRegex(DataUnavailable, "20221013"):
            ensure_quoted(CURVE, ("20221013",), ("3년",))

    def test_quoted_check_reports_unknown_tenor_as_unavailable(self):
        """조회하지 않은 만기 이름은 KeyError가 아니라 DataUnavailable로 통일한다."""
        with self.assertRaisesRegex(DataUnavailable, "조회하지 않은 만기: \\['5년'\\]"):
            ensure_quoted(CURVE, ("20221012",), ("3년", "5년"))
        with self.assertRaises(DataUnavailable):
            ensure_quoted(CURVE, (), ("2년",))                       # 날짜가 없어도 만기 검사는 한다


class ItemNameTest(unittest.TestCase):
    """계열 오선택은 항등식으로는 못 잡는다(어느 계열을 넣어도 산술은 성립) - ECOS 항목명 대조가 잡는다."""

    def test_matching_name_passes(self):
        ensure_item_names("3년", {"국고채(3년)"}, "국고채(3년)")
        ensure_item_names("기준금리", frozenset({"한국은행 기준금리"}), BASE_RATE_ITEM_NAME)

    def test_off_by_one_item_code_returns_other_tenor_name(self):
        """3년 코드를 010200001로 잘못 적으면 ECOS는 '국고채(5년)'을 돌려준다 - 여기서 죽어야 한다."""
        with self.assertRaisesRegex(RuntimeError, "3년의 ECOS 항목명이 기대\('국고채\(3년\)'\)와 다르다.*국고채\(5년\)"):
            ensure_item_names("3년", {"국고채(5년)"}, KTB_ITEM_NAMES["3년"])

    def test_mixed_or_empty_names_fail(self):
        with self.assertRaisesRegex(RuntimeError, "기준금리"):
            ensure_item_names("기준금리", {"한국은행 기준금리", "CD(91일)"}, BASE_RATE_ITEM_NAME)   # 항목 미지정
        with self.assertRaises(RuntimeError):
            ensure_item_names("10년", set(), KTB_ITEM_NAMES["10년"])                            # 빈 조회
        with self.assertRaises(RuntimeError):
            ensure_item_names("10년", {""}, KTB_ITEM_NAMES["10년"])                             # 항목명 없는 응답

    def test_first_item_names_from_observations(self):
        obs = [Observation("20260910", 3.93, "연%", ("국고채(3년)",)), Observation("20260909", 3.91, "연%", ("국고채(3년)",))]
        self.assertEqual(first_item_names(obs), {"국고채(3년)"})
        ensure_item_names("3년", first_item_names(obs), KTB_ITEM_NAMES["3년"])
        legacy = [Observation("20260910", 3.93, "연%")]          # item_names 기본값 () - 하위호환, 대조에서는 걸린다
        self.assertEqual(first_item_names(legacy), {""})
        with self.assertRaises(RuntimeError):
            ensure_item_names("3년", first_item_names(legacy), KTB_ITEM_NAMES["3년"])
        self.assertEqual(first_item_names([]), set())


class SpreadTest(unittest.TestCase):
    def test_spreads_bp_and_identity(self):
        sp = spreads_bp(CURVE, DAYS)
        self.assertAlmostEqual(sp["10-3"]["20260910"], 52.3, places=9)
        self.assertAlmostEqual(sp["30-10"]["20260910"], 20.8, places=9)
        self.assertAlmostEqual(sp["10-3"]["20221012"], 0.3, places=9)
        self.assertAlmostEqual(sp["30-10"]["20221012"], -17.0, places=9)
        ensure_spread_identity(sp, DAYS)                            # 30−3 = (10−3) + (30−10)
        sp["30-3"]["20221024"] += 0.5
        with self.assertRaisesRegex(RuntimeError, "항등식이 20221024에 0.5bp"):
            ensure_spread_identity(sp, DAYS)

    def test_identity_gap_is_on_rounded_values(self):
        """검산은 출력에 찍는 0.1bp 값끼리 한다(출력 반올림 일관성). float 노이즈는 0, 반올림 뒤 안 맞는 조각은 잡는다."""
        self.assertEqual(identity_gap_bp(((4.453 - 3.930) * 100, (4.661 - 4.453) * 100), (4.661 - 3.930) * 100), 0.0)
        self.assertEqual(identity_gap_bp((300.0, 93.0, 52.3), 445.3), 0.0)
        self.assertAlmostEqual(identity_gap_bp((300.0, 93.0, 52.3), 445.4), 0.1)
        # 호가 단위가 0.1bp보다 잘면 조각별 반올림과 합의 반올림이 어긋날 수 있다 - 그때는 잡혀야 한다
        self.assertAlmostEqual(identity_gap_bp((0.06, 0.06), 0.12), 0.1)
        self.assertAlmostEqual(identity_gap_bp((0.06, 0.06), 0.12, decimals=2), 0.0)

    def test_identity_holds_even_with_wrong_series(self):
        """항등식은 계열 오선택을 잡지 못한다 - 5년을 3년 자리에 넣어도 30−3 = (10−3) + (30−10)은 성립한다.
        그래서 이 검사는 '출력 반올림 일관성'이고, 오선택은 ItemNameTest의 항목명 대조가 맡는다."""
        wrong = {"3년": {"20260910": 4.186}, "10년": CURVE["10년"], "30년": CURVE["30년"]}   # 3년 자리에 5년 호가
        sp = spreads_bp(wrong, ["20260910"])
        ensure_spread_identity(sp, ["20260910"])                     # 통과한다 - 잡을 수 없다
        decompose_10y(3.00, 4.186, 4.453, "20260910")                # 마찬가지

    def test_percentile_rank_rounds_away_float_noise(self):
        noisy = sorted([(4.453 - 3.930) * 100, 52.3, 52.2, 52.4])    # 첫 항은 52.30000000000001
        self.assertNotEqual((4.453 - 3.930) * 100, 52.3)
        self.assertAlmostEqual(percentile_rank(noisy, 52.3), 25.0)   # 52.2 하나만 '미만', 동점 둘은 안 센다
        self.assertAlmostEqual(percentile_rank(noisy, (4.453 - 3.930) * 100), 25.0)
        self.assertAlmostEqual(percentile_rank(noisy, (4.453 - 3.930) * 100, decimals=17), 50.0)   # 반올림 없으면 동점 52.3이 '미만'으로 샌다
        with self.assertRaises(ValueError):
            percentile_rank([], 1.0)


class LookupTest(unittest.TestCase):
    def test_common_days_requires_all_core_tenors(self):
        curve = {"3년": {"20260901": 1.0, "20260902": 1.0}, "10년": {"20260901": 1.0, "20260903": 1.0},
                 "30년": {"20260901": 1.0, "20260902": 1.0, "20260903": 1.0}}
        self.assertEqual(common_days(curve, ("3년", "10년", "30년"), "20260910"), ["20260901"])
        self.assertEqual(common_days(curve, ("3년", "30년"), "20260901"), ["20260901"])   # end 이후는 버린다

    def test_days_at_or_above_ranks_desc_with_earliest_tie(self):
        y10 = CURVE["10년"]
        self.assertEqual(days_at_or_above(y10, DAYS, 4.45), ["20221024", "20260910"])
        tie = {"20220101": 4.5, "20220102": 4.5, "20220103": 4.4}
        self.assertEqual(days_at_or_above(tie, sorted(tie), 4.45), ["20220101", "20220102"])

    def test_days_at_or_above_includes_boundary(self):
        """'이상'이다. 4.45 == 4.45는 들어가고 4.449는 안 들어간다."""
        edge = {"20220101": 4.45, "20220102": 4.449, "20220103": 4.451}
        self.assertEqual(days_at_or_above(edge, sorted(edge), 4.45), ["20220103", "20220101"])
        self.assertEqual(days_at_or_above(edge, sorted(edge), 4.452), [])

    def test_highest_after_is_open_interval(self):
        y10 = CURVE["10년"]
        self.assertEqual(highest_after(y10, DAYS, "20221024", "20260910"), ("20260827", 4.238))
        with self.assertRaises(ValueError):
            highest_after(y10, DAYS, "20260827", "20260910")          # 사이에 영업일이 없다

    def test_highest_after_prefers_earliest_on_tie(self):
        tie = {"20230101": 4.0, "20230102": 4.3, "20230103": 4.3, "20230104": 4.2}
        self.assertEqual(highest_after(tie, sorted(tie), "20230101", "20230105"), ("20230102", 4.3))
        self.assertEqual(highest_after(tie, sorted(tie), "20230102", "20230105"), ("20230103", 4.3))   # 구간은 열린 구간

    def test_nearest_by_value_prefers_earliest_on_tie(self):
        y10 = CURVE["10년"]
        self.assertEqual(nearest_by_value(y10, [d for d in DAYS if d[:4] == "2022"], 4.453), "20221020")
        self.assertEqual(nearest_by_value({"a": 1.0, "b": 3.0}, ["a", "b"], 2.0), "a")
        with self.assertRaises(ValueError):
            nearest_by_value(y10, [], 4.453)

    def test_window_after_returns_n_plus_one_days(self):
        days = [f"2026090{i}" for i in range(1, 10)]
        self.assertEqual(window_after(days, "20260901", 3), days[:4])
        self.assertEqual(window_after(days, "20260906", 3), days[5:9])
        with self.assertRaisesRegex(DataUnavailable, "표본에 없다"):
            window_after(days, "20260907", 3)
        with self.assertRaises(DataUnavailable):
            window_after(days, "20260910", 3)


class DecomposeTest(unittest.TestCase):
    def test_pieces_sum_to_10y(self):
        p = decompose_10y(3.00, 3.930, 4.453, "20260910")
        self.assertAlmostEqual(p.base_bp, 300.0, places=9)
        self.assertAlmostEqual(p.carry_bp, 93.0, places=9)
        self.assertAlmostEqual(p.term_bp, 52.3, places=9)
        self.assertAlmostEqual(p.base_bp + p.carry_bp + p.term_bp, p.total_bp, places=9)
        q = decompose_10y(3.00, 4.350, 4.439, "20221020")
        self.assertAlmostEqual(q.carry_bp, 135.0, places=9)
        self.assertAlmostEqual(q.term_bp, 8.9, places=9)
        # 두 날의 10년 차이(+1.4bp)는 조각 차이의 합과 같다
        self.assertAlmostEqual((p.carry_bp - q.carry_bp) + (p.term_bp - q.term_bp), p.total_bp - q.total_bp, places=9)


class ExpectedOutputTest(unittest.TestCase):
    """expected/와 스크립트·README의 가벼운 정합 검사 - 절 제목·U+2014·README 인용 수치.
    출력 전체의 byte-for-byte 비교는 아래 SnapshotTest가 한다."""
    NAME = "ktb_10y_curve_mirror"
    README_NUMBERS = ("4.632%", "4.503", "4.453%", "4.447%", "+0.3bp", "17.0bp", "+8.9", "+52.3bp", "+20.8bp",
                      "5.5", "81.0", "7.8", "96.2", "135.0", "93.0", "52.3", "+1.4bp", "42.0bp", "+43.4bp",
                      "+10.1bp", "+16.9bp", "+14.0bp", "+17.5", "+21.5", "+15.1", "+4.0bp", "6.4bp")

    def test_section_titles_match_main(self):
        check_sections(self, self.NAME)

    def test_no_em_dash_in_expected(self):
        check_no_em_dash(self, self.NAME)

    def test_readme_numbers_are_in_expected(self):
        check_readme_numbers(self, self.NAME, self.README_NUMBERS)


class SnapshotTest(unittest.TestCase):
    """스냅샷: 픽스처(tests/fixtures/ktb_10y_curve_mirror.json, 글 작성 시점의 원자료 기록본)로 main()을 끝까지 돌린
    stdout이 expected/ktb_10y_curve_mirror.txt와 byte-for-byte 같아야 한다. 인증키·네트워크 없이 돈다.

    모듈의 EcosClient와 urllib.request.urlopen을 픽스처 재생으로 바꾸므로, 어떤 경로로든 네트워크에
    나가려 하면 AssertionError로 실패한다. 픽스처가 없어도 skip이 아니라 실패다.
    계산 로직·출력 서식·상수 어느 하나가 바뀌면 여기서 잡힌다(그때는 expected/를 새로 뜨고 글과
    README의 수치도 같이 고쳐야 한다). 원자료가 개정됐는지는 이 테스트로는 알 수 없다 - 키를 넣고
    실제로 돌려 expected/와 diff 해야 보인다.
    """
    NAME = "ktb_10y_curve_mirror"

    def test_main_output_matches_expected_byte_for_byte(self):
        actual = run_main_captured(script, self.NAME)
        expected = read_expected(self.NAME)
        self.assertEqual(actual, expected, first_difference(actual, expected))

    def test_replay_refuses_unrecorded_calls(self):
        with replaying(script, self.NAME) as fx:
            with self.assertRaises(AssertionError) as cm:
                script.EcosClient().search("817Y002", "D", "20200101", "20260910", "999999999")
            self.assertIn("다시 기록하라", str(cm.exception))
            with self.assertRaises(AssertionError):
                urllib.request.urlopen("https://example.invalid/not-recorded")
        self.assertTrue(fx.ecos, "픽스처에 기록된 호출이 없다")


if __name__ == "__main__":
    unittest.main()
