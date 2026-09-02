"""bank_npl_coverage의 순수 함수·상수 정합성 회귀 테스트. 인증키·네트워크 없이 돈다.

실행:
    python3 -m unittest discover -s tests -v
"""

import unittest

from analyses.bank_npl_coverage import (
    BANK_GROUPS,
    BANKS,
    COVERAGE_DIFF_TOL,
    coverage_bounds,
    DELINQ_END,
    FSS_QUARTERLY,
    RATIO_TOL,
    coverage_decomposition,
    ensure_banks_consistent,
    ensure_series_consistent,
    html_to_text,
    hypothetical_ratio,
    last_quarter_at_or_above,
    median,
    parse_fss_summary,
    percentile_rank,
    provisions_needed,
    quarters_between,
)


class SeriesConsistencyTest(unittest.TestCase):
    """옮겨 적은 금감원 표가 스스로 맞는지 — 정합성 검사는 assert가 아니라 RuntimeError."""

    def test_hardcoded_series_passes(self):
        max_ratio_err, max_cov_err, n_cov = ensure_series_consistent()
        self.assertLessEqual(max_ratio_err, RATIO_TOL)
        # 적립률은 고정 허용치가 없다 — 행마다 coverage_bounds 구간 안에 있어야 한다.
        for q, loans, npl, ratio, prov, cov, _ntt in FSS_QUARTERLY:
            if prov is not None:
                lo, hi = coverage_bounds(prov, npl)
                self.assertTrue(lo <= cov <= hi, q)
        self.assertLess(max_cov_err, 2.0)   # 참고 지표: 반올림만으로 이 정도는 흔들린다
        # 충당금 잔액은 2022.06부터 공표된다 — 그 이전 행은 None이어야 한다.
        self.assertEqual(n_cov, sum(1 for r in FSS_QUARTERLY if r[0] >= "2022.06"))
        self.assertTrue(all(r[4] is None for r in FSS_QUARTERLY if r[0] < "2022.06"))

    def test_quarters_are_consecutive(self):
        qs = [r[0] for r in FSS_QUARTERLY]
        for a, b in zip(qs, qs[1:]):
            self.assertEqual(quarters_between(a, b), 1, f"{a} → {b}")

    def test_ratio_mismatch_raises(self):
        bad = (("2026.06", 3011.9, 18.9, 0.70, 26.9, 142.9, 226296),)   # 실제 0.63
        with self.assertRaisesRegex(RuntimeError, "부실채권/총여신"):
            ensure_series_consistent(bad)

    def test_coverage_mismatch_raises(self):
        bad = (("2026.06", 3011.9, 18.9, 0.63, 30.0, 142.9, 226296),)   # 30.0/18.9 = 158.7%
        with self.assertRaisesRegex(RuntimeError, "적립률"):
            ensure_series_consistent(bad)

    def test_unsorted_raises(self):
        bad = (("2026.06", 3011.9, 18.9, 0.63, 26.9, 142.9, 226296),
               ("2026.03", 2958.9, 17.7, 0.60, 26.7, 150.4, 226296))
        with self.assertRaisesRegex(RuntimeError, "정렬"):
            ensure_series_consistent(bad)


    def test_ecos_end_follows_latest_fss_quarter(self):
        # ECOS 조회 종료월은 AS_OF가 아니라 금감원 최신 분기말에 묶인다 — 새 달이 ECOS에 실려도
        # expected가 저절로 흔들리지 않게.
        self.assertEqual(DELINQ_END, FSS_QUARTERLY[-1][0].replace(".", ""))
        self.assertRegex(DELINQ_END, r"^\d{6}$")


class BankTableTest(unittest.TestCase):
    def test_hardcoded_banks_pass(self):
        # 붙임2 공표 증감이 반올림 적립률의 차이와 0.1%p 다른 곳은 다섯이다(100% 미만 6곳 중에는 셋).
        self.assertEqual(ensure_banks_consistent(), 5)
        off = {b[0] for b in BANKS if abs((b[9] - b[7]) - b[10]) > 0.05}
        self.assertEqual(off, {"제주", "아이엠", "광주", "케이", "카카오"})

    def test_published_change_mismatch_raises(self):
        # 광주 공표 증감 −47.5를 −48.0으로 잘못 옮기면 재계산(−47.4)과 0.6%p 어긋나 죽어야 한다.
        banks = tuple((*b[:10], -48.0) if b[0] == "광주" else b for b in BANKS)
        with self.assertRaisesRegex(RuntimeError, "광주"):
            ensure_banks_consistent(banks, BANK_GROUPS)
        self.assertLess(COVERAGE_DIFF_TOL, 0.5)

    def test_group_subtotal_mismatch_raises(self):
        groups = tuple((g[0], g[1] + (5.0 if g[0] == "지방" else 0.0), *g[2:]) for g in BANK_GROUPS)
        with self.assertRaisesRegex(RuntimeError, "지방"):
            ensure_banks_consistent(BANKS, groups)

    def test_bank_ratio_mismatch_raises(self):
        banks = tuple((b[0], b[1], b[2], b[3], b[4], b[5], b[6] + 0.5, *b[7:]) if b[0] == "국민" else b
                      for b in BANKS)
        with self.assertRaisesRegex(RuntimeError, "국민"):
            ensure_banks_consistent(banks, BANK_GROUPS)


class ArithmeticTest(unittest.TestCase):
    def test_hypothetical_ratio_is_denominator_swap(self):
        # 18.9조원을 2018.06 총여신 1,821.7조원으로 나누면 1.04%
        self.assertAlmostEqual(hypothetical_ratio(18.9, 1821.7), 1.0375, places=3)

    def test_quarters_between(self):
        self.assertEqual(quarters_between("2018.06", "2026.06"), 32)
        self.assertEqual(quarters_between("2020.12", "2026.06"), 22)
        self.assertEqual(quarters_between("2025.12", "2026.03"), 1)

    def test_last_quarter_at_or_above(self):
        rows = (("2018.06", 0, 19.4), ("2018.09", 0, 17.8), ("2026.03", 0, 17.7), ("2026.06", 0, 18.9))
        self.assertEqual(last_quarter_at_or_above(rows, 2, 18.9, "2026.06"), ("2018.06", 19.4))
        self.assertIsNone(last_quarter_at_or_above(rows, 2, 30.0, "2026.06"))

    def test_coverage_decomposition_sums(self):
        total, denom, numer = coverage_decomposition(27.1, 14.4, 26.9, 18.9)
        self.assertAlmostEqual(total, denom + numer, places=9)
        self.assertAlmostEqual(total, 100.0 * 26.9 / 18.9 - 100.0 * 27.1 / 14.4, places=9)
        self.assertLess(denom, 0)      # 부실채권이 늘면 적립률은 내려간다
        self.assertLess(abs(numer), 2) # 충당금 −0.2조원의 몫은 작다

    def test_provisions_needed(self):
        self.assertAlmostEqual(provisions_needed(18.9, 188.0), 35.532, places=3)
        self.assertAlmostEqual(provisions_needed(18.9, 100.0), 18.9, places=9)

    def test_percentile_and_median(self):
        vals = [0.4, 0.5, 0.6, 0.6, 0.7]
        self.assertAlmostEqual(percentile_rank(vals, 0.6), 40.0)                  # 미만: 동점은 세지 않는다
        self.assertAlmostEqual(percentile_rank(vals, 0.6, inclusive=True), 80.0)  # 이하: 동점까지 센다
        self.assertAlmostEqual(percentile_rank(vals, 0.45), percentile_rank(vals, 0.45, inclusive=True))
        self.assertAlmostEqual(median(vals), 0.6)
        self.assertAlmostEqual(median([1.0, 2.0]), 1.5)
        with self.assertRaises(ValueError):
            percentile_rank([], 1.0)


class FssParserTest(unittest.TestCase):
    SAMPLE = ("ㅁ '26.6월말 국내은행의 부실채권비율은 0.63%로 전분기말(0.60%) 대비 0.03%p 상승 "
              "ㅇ 부실채권은 18.9조원으로 전분기말(17.7조원) 대비 1.2조원 증가하였으며, "
              "ㅁ ’26.6월말 대손충당금 잔액(26.9조원)은 전분기말(26.7조원) 대비 0.2조원 증가 "
              "ㅇ '26.6월말 대손충당금적립률(142.9%)은 전분기말(150.4%) 대비 7.5%p 하락")

    def test_parses_all_four(self):
        got = parse_fss_summary(self.SAMPLE)
        self.assertEqual(got, {"npl_ratio": 0.63, "npl": 18.9, "provisions": 26.9, "coverage": 142.9})

    def test_picks_current_not_previous_quarter(self):
        # '전분기말(0.60%)'이 아니라 '부실채권비율은 0.63%'의 값을 잡아야 한다.
        self.assertEqual(parse_fss_summary(self.SAMPLE)["npl_ratio"], 0.63)

    def test_missing_item_is_none_not_exception(self):
        # 문구가 바뀐 분기에서 정규식이 못 잡아도 §1~§5 계산은 남아야 하므로 예외가 아니라 None.
        got = parse_fss_summary(self.SAMPLE.split("ㅇ '26.6월말 대손충당금적립률")[0])
        self.assertIsNone(got["coverage"])
        self.assertEqual(got["npl_ratio"], 0.63)
        self.assertEqual(set(got), {"npl_ratio", "npl", "provisions", "coverage"})

    def test_summary_style_body_finds_nothing_for_ratio(self):
        # '26.3월말 자료(218085)처럼 '부실채권비율은 X%' 문장이 없는 요약형 본문.
        got = parse_fss_summary("’26.3월말 국내은행의 부실채권비율 0.60% (전분기말 대비 0.03%p 상승)")
        self.assertIsNone(got["npl_ratio"])

    def test_coverage_bounds_widen_with_small_npl(self):
        """NPL 10조·적립률 200%대에서는 반올림만으로 1%p 넘게 흔들린다 — 고정 1%p 허용치는 거짓 양성."""
        lo, hi = coverage_bounds(21.2, 10.3)      # 205.8%
        self.assertLess(hi - lo, 5.0)
        self.assertGreater(hi - lo, 2.0)          # 1%p 고정 허용치보다 넓다
        self.assertTrue(lo <= 205.8 <= hi)
        big_lo, big_hi = coverage_bounds(26.9, 18.9)
        self.assertLess(big_hi - big_lo, hi - lo)  # NPL이 크면 구간이 좁다

    def test_coverage_bounds_reject_transcription_error(self):
        lo, hi = coverage_bounds(26.9, 18.9)      # 142.3%
        self.assertFalse(lo <= 152.9 <= hi)       # 한 자리 잘못 옮긴 값은 구간 밖

    def test_html_to_text_ignores_script_and_prefers_body_container(self):
        """스크립트 문자열·본문 앞 영역에 같은 문구가 먼저 나와도 본문 값을 잡아야 한다."""
        page = ('<html><head><script>var t="부실채권비율은 9.99%";</script></head><body>'
                '<div class="search">부실채권비율은 8.88%</div><!-- 부실채권비율은 7.77% -->'
                '<div class="n-dbdata">ㅁ 국내은행의 부실채권비율은 0.63%로 상승 '
                '<script>x="부실채권은 1.1조원"</script>ㅇ 부실채권은 18.9조원으로</div></body></html>')
        text = html_to_text(page)
        got = parse_fss_summary(text)
        self.assertEqual(got["npl_ratio"], 0.63)
        self.assertEqual(got["npl"], 18.9)
        self.assertNotIn("9.99", text)

    def test_html_to_text_strips_tags_and_entities(self):
        page = ("<p>부실채권비율은&nbsp;0.63%로</p><br/><span>부실채권은 18.9조원으로</span>"
                "<li>대손충당금 잔액(26.9조원)은</li><li>대손충당금적립률(142.9%)은</li>")
        text = html_to_text(page)
        self.assertNotIn("<", text)
        self.assertEqual(parse_fss_summary(text)["npl"], 18.9)
        self.assertEqual(parse_fss_summary(text)["npl_ratio"], 0.63)  # &nbsp;를 공백으로 풀어야 잡힌다


if __name__ == "__main__":
    unittest.main()
