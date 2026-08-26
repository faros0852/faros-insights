"""merger_ratio_census의 순수 함수 회귀 테스트. 인증키 없이 돈다.

테스트 문자열은 2026년 실제 공시 원문(합병비율 셀 OTH_MGR_RATE)에서 그대로
가져왔다. 서식이 자유 서술이라 표기가 회사마다 다르고, 여기서 갈리면 1:0
분류·딜 중복 제거가 조용히 틀어진다.
"""

import unittest
from unittest import mock

from analyses.merger_ratio_census import (
    base_name,
    check_no_discount,
    classify_discount,
    classify_ratio,
    is_correction,
    norm_name,
    parse_ratio_segments,
    parse_ratio_value,
    ratio_values,
    round_won,
)


class PrefixTest(unittest.TestCase):
    def test_original_without_prefix(self):
        self.assertFalse(is_correction("주요사항보고서(회사합병결정)"))

    def test_attachment_added_is_original(self):
        # [첨부추가]는 첨부서류 재제출이지 기재 정정이 아니다. 이 분류 하나로
        # 상장사 원본이 91건이 되느냐 96건이 되느냐가 갈린다.
        self.assertFalse(is_correction("[첨부추가]주요사항보고서(회사합병결정)"))

    def test_corrections(self):
        for nm in (
            "[기재정정]주요사항보고서(회사합병결정)",
            "[첨부정정]주요사항보고서(회사합병결정)",
            "[정정명령부과][기재정정]주요사항보고서(회사합병결정)",
            "[기재정정]회사합병결정",
        ):
            self.assertTrue(is_correction(nm), nm)

    def test_base_name_strips_all_prefixes(self):
        self.assertEqual(
            base_name("[정정명령부과][기재정정]주요사항보고서(회사합병결정)"),
            "주요사항보고서(회사합병결정)",
        )


class RatioValueTest(unittest.TestCase):
    def test_plain_decimal(self):
        self.assertEqual(parse_ratio_value("0.1174540"), 0.1174540)

    def test_thousands_comma(self):
        # 세기상사:우양수산 = 1 : 1,306.4048276
        self.assertEqual(parse_ratio_value("1,306.4048276"), 1306.4048276)

    def test_missing_decimal_point_typo(self):
        # 파라택시스이더리움 원문 '1:02806763' — 상대측 공시는 0.2806763.
        self.assertEqual(parse_ratio_value("02806763"), 0.2806763)

    def test_zero(self):
        self.assertEqual(parse_ratio_value("0.0000000"), 0.0)


class RatioValuesTest(unittest.TestCase):
    def test_wholly_owned_variants_are_zero(self):
        # 1:0 공시의 실제 표기들 — '=' 없는 문안, 괄호 주석, 자릿수 차이.
        for text in (
            "주식회사 하림 : 주식회사 에이치비씨 = 1.0000000:0.0000000",
            "㈜케이프: 케이프인베스트먼트㈜1.0000000 : 0.0000000",
            "㈜손오공 : ㈜손오공아이비 = 1.00000000 : 0.00000000(무증자 합병)",
            "엔에이치엔㈜ : 엔에이치엔인베스트먼트㈜= 1 : 0.0000000",
        ):
            vals = ratio_values(text)
            self.assertTrue(vals, text)
            self.assertFalse(any(v > 0 for v in vals), text)

    def test_nonzero_survives(self):
        vals = ratio_values("(주)온코크로스 : (주)온코마스터 = 1 : 5.2100960")
        self.assertEqual(vals, [5.2100960])


class SegmentsTest(unittest.TestCase):
    def test_single_pair(self):
        segs = parse_ratio_segments(
            "SK이노베이션(주) : SK아이이테크놀로지(주) = 1 : 0.1174540"
            "합병 비율 기준주가는 …"
        )
        self.assertEqual(len(segs), 1)
        a, b, v = segs[0]
        self.assertEqual(norm_name(a), "SK이노베이션")
        self.assertEqual(norm_name(b), "SK아이이테크놀로지")
        self.assertEqual(v, 0.1174540)

    def test_two_absorptions_in_one_filing(self):
        # 진에어 공시 하나에 에어부산·에어서울 두 건의 비율이 담긴다.
        segs = parse_ratio_segments(
            "(주)진에어 : 에어부산(주) = 1 : 0.2862684"
            "(주)진에어 : 에어서울(주) = 1 : 0.7501939"
        )
        self.assertEqual([(norm_name(a), norm_name(b), v) for a, b, v in segs],
                         [("진에어", "에어부산", 0.2862684),
                          ("진에어", "에어서울", 0.7501939)])

    def test_both_sides_normalize_to_same_pair(self):
        # 같은 딜을 양쪽이 다른 표기로 공시해도 회사쌍 키가 같아야 접힌다.
        s1 = parse_ratio_segments("㈜대한항공 : 아시아나항공㈜ = 1 : 0.2736432")
        s2 = parse_ratio_segments("(주)대한항공 : 아시아나항공(주) = 1 : 0.2736432 ")
        key1 = frozenset(norm_name(n) for a, b, _ in s1 for n in (a, b))
        key2 = frozenset(norm_name(n) for a, b, _ in s2 for n in (a, b))
        self.assertEqual(key1, key2)

    def test_norm_name_strips_annotations(self):
        self.assertEqual(norm_name("로젠 주식회사(보통주)"), "로젠")
        self.assertEqual(norm_name("파라택시스 이더리움(주)"), "파라택시스이더리움")


class ClassifyRatioTest(unittest.TestCase):
    """파싱 실패는 1:0이 아니라 미분류다. 여기서 갈리면 72건/75%가 부푼다."""

    def test_missing_field_is_unparsed(self):
        # ACODE 셀 자체가 없으면(acode_field가 None) 미분류.
        self.assertEqual(classify_ratio(None), "unparsed")

    def test_unrecognized_wording_is_unparsed_not_zero(self):
        # 정규식이 값을 못 뽑는 문안 — 실제 1:0과 구별해야 한다.
        self.assertEqual(classify_ratio("합병비율은 해당 없음"), "unparsed")
        self.assertEqual(classify_ratio(""), "unparsed")

    def test_zero_requires_parsed_all_zero(self):
        self.assertEqual(
            classify_ratio("㈜하림 : ㈜에이치비씨 = 1.0000000:0.0000000"), "zero")

    def test_nonzero(self):
        self.assertEqual(
            classify_ratio("(주)온코크로스 : (주)온코마스터 = 1 : 5.2100960"), "nonzero")


class ClassifyDiscountTest(unittest.TestCase):
    """할인 문구 정규식(_DISC_RATE 등)이 적용 여부 분류에 실제로 쓰여야 한다."""

    def test_explicit_discount_phrase_is_applied(self):
        # '적용하지 않았다' 명기가 없는데 할인 문구가 있으면 '적용'.
        # 비스팩에서 나오면 글의 '적용 0건' 결론이 뒤집히는 사안이다.
        self.assertEqual(
            classify_discount("기준시가에서 10% 할인한 가액을 합병가액으로 정함", False),
            "applied")

    def test_table_style_discount_rate_is_applied(self):
        self.assertEqual(
            classify_discount("할증(할인)률 : (6.67%) 를 반영하였습니다", False),
            "applied")

    def test_stated_no_wins_over_narrative(self):
        # 실제 공시 문안 — 할인·할증을 언급하되 '적용하지 않았다'고 명기.
        self.assertEqual(
            classify_discount("합병가액 산정 시, 산술평균가액에 할증 또는 할인을 "
                              "적용하지 않았습니다.", False),
            "stated_no")

    def test_spac_discount_phrase(self):
        self.assertEqual(
            classify_discount("기준주가에 할인율을 반영한 평가가액을 합병가액으로 "
                              "산정하였습니다", True),
            "applied")

    def test_silent(self):
        self.assertEqual(classify_discount("기준시가를 합병가액으로 산정", False),
                         "silent")


class CheckNoDiscountTest(unittest.TestCase):
    """산술 검산 — 문구가 아니라 숫자로 무할인을 확인한다."""

    def test_sk_style_matches(self):
        calc = ("- 1개월 가중평균종가(2026년 07월 27일~ 2026년 08월 24일) : 118,611원"
                "- 1주일 가중평균종가(2026년 08월 18일~ 2026년 08월 24일) : 128,874원"
                "- 최근일종가(2026년 08월 24일) : 130,100원"
                "- SK이노베이션(주) 합병가액: 125,862원")
        self.assertEqual(check_no_discount(calc), "ok")

    def test_one_won_rounding_tolerance(self):
        # 파라택시스: 반올림된 구성값 재계산은 1,764원, 공시 합병가액은 1,763원.
        calc = ("- 최근 1개월 가중산술평균종가(기간) : 1,785원"
                " - 최근 1주일 가중산술평균종가(기간) : 1,767원"
                " - 최근일 종가(2026년 04월 06일) : 1,740원"
                " - 파라택시스 이더리움(주) 합병가액 : 1,763원")
        self.assertEqual(check_no_discount(calc), "ok")

    def test_explicit_base_price_without_components(self):
        # 젠큐릭스 꼴 — 3요소 없이 기준시가만 명기.
        calc = "가. 기준시가 : 2,389원나. 자산가치 : 708원다. 합병가액 : 2,389원"
        self.assertEqual(check_no_discount(calc), "ok")

    def test_asset_value_exception(self):
        # APS 꼴 — 기준시가가 자산가치에 미달해 자산가치를 합병가액으로 쓴 단서 분기.
        calc = ("- 기준시가: 4,789원 - 1주당 자산가치(A÷B) : 12,459원 "
                "가. ㈜APS의 합병가액 : 12,459원")
        self.assertEqual(check_no_discount(calc), "asset")

    def test_hidden_discount_is_mismatch(self):
        # 기준시가 10,000원인데 합병가액 9,000원 — 문구 없이 깎았다면 여기서 걸린다.
        calc = ("- 1개월 가중평균종가(기간) : 10,000원- 1주일 가중평균종가(기간) : 10,000원"
                "- 최근일종가(일자) : 10,000원- 합병가액: 9,000원")
        self.assertEqual(check_no_discount(calc), "mismatch")

    def test_unextractable_format_is_no_data(self):
        # 수치를 못 뽑는 서식은 조용히 통과가 아니라 '검산 불가'.
        self.assertEqual(check_no_discount("본질가치로 평가하였습니다"), "no_data")


class RoundWonTest(unittest.TestCase):
    def test_sk_merger_values(self):
        # SK이노 125,861.67 → 125,862 (올림), SKIET 14,783.33 → 14,783 (내림).
        self.assertEqual(round_won((118611 + 128874 + 130100) / 3), 125862)
        self.assertEqual(round_won((14364 + 14676 + 15310) / 3), 14783)

    def test_half_rounds_up(self):
        # round()의 은행가 반올림(2.5→2)과 다르게 0.5는 올린다.
        self.assertEqual(round_won(2.5), 3)




class FetchRetryTest(unittest.TestCase):
    """다운로드 재시도 경로 — 일시 장애는 재시도로 넘기고, 소진되면 None."""

    def test_transient_failure_then_success(self):
        import analyses.merger_ratio_census as mrc
        calls = []

        def flaky(api_key, rcept_no):
            calls.append(rcept_no)
            if len(calls) < 3:
                raise TimeoutError("일시 장애")
            return "본문"

        with mock.patch.object(mrc, "_fetch_document", side_effect=flaky), \
                mock.patch.object(mrc.time, "sleep") as slept:
            self.assertEqual(mrc._fetch_with_retry("k", "r1"), "본문")
        self.assertEqual(len(calls), 3)          # 실패 2회 후 3번째에 성공
        self.assertEqual(slept.call_count, 2)    # 시도 사이에만 백오프

    def test_exhausted_returns_none(self):
        import analyses.merger_ratio_census as mrc
        with mock.patch.object(mrc, "_fetch_document",
                               side_effect=TimeoutError("계속 실패")) as fetch, \
                mock.patch.object(mrc.time, "sleep"):
            self.assertIsNone(mrc._fetch_with_retry("k", "r1"))
        self.assertEqual(fetch.call_count, mrc._FETCH_TRIES)

    def test_error_json_none_is_not_retried_as_success(self):
        import analyses.merger_ratio_census as mrc
        with mock.patch.object(mrc, "_fetch_document", return_value=None) as fetch, \
                mock.patch.object(mrc.time, "sleep"):
            self.assertIsNone(mrc._fetch_with_retry("k", "r1"))
        self.assertEqual(fetch.call_count, mrc._FETCH_TRIES)


class EnsureSkDocumentsTest(unittest.TestCase):
    """SK 두 건이 빠지면 부분 표본으로 계속 가지 않고 즉시 중단해야 한다."""

    def test_missing_raises(self):
        import analyses.merger_ratio_census as mrc
        with self.assertRaises(RuntimeError) as ctx:
            mrc.ensure_sk_documents({})
        self.assertIn(mrc.SK_RCPNOS[0], str(ctx.exception))

    def test_one_missing_raises(self):
        import analyses.merger_ratio_census as mrc
        docs = {mrc.SK_RCPNOS[0]: "본문"}
        with self.assertRaises(RuntimeError):
            mrc.ensure_sk_documents(docs)

    def test_present_passes(self):
        import analyses.merger_ratio_census as mrc
        docs = {no: "본문" for no in mrc.SK_RCPNOS}
        mrc.ensure_sk_documents(docs)  # 예외 없어야 한다


if __name__ == "__main__":
    unittest.main()
