"""yen_intervention_half_life의 순수 함수 회귀 테스트. 인증키·네트워크 없이 돈다.

재무성 CSV 파서는 실제 파일에서 발췌한 픽스처 문자열(연·월 물려받기, 따옴표 천단위,
전각 숫자·띄어쓰기가 들쭉날쭉한 분기 라벨, 주석 행)로 검사한다.

실행:
    python3 -m unittest discover -s tests -v
"""

import unittest
import urllib.request
from datetime import date, timedelta

from tests._expected_output import check_no_em_dash, check_readme_numbers, check_sections, read_expected
from tests._fixture_clients import first_difference, replaying, run_main_captured
import analyses.yen_intervention_half_life as script
from analyses.yen_intervention_half_life import (
    MONTHLY_ONLY_WINDOW,
    DataUnavailable,
    Intervention,
    QuarterTotal,
    build_episodes,
    ensure_definition,
    ensure_fresh,
    ensure_monthly_window_absent,
    ensure_observations,
    ensure_quarter_totals,
    ensure_yen_buy,
    group_episodes,
    measure_retrace,
    monthly_episode,
    obs_between,
    on_or_before,
    parse_mof_csv,
    rate_change,
    rate_change_to,
    retrace_pct,
    yearly_totals,
)

D = date  # 짧게

YEN_BUY = "米ドル売り・日本円買い"
YEN_SELL = "米ドル買い・日本円売り"

# 실제 CSV의 머리글·주석·서식 변형을 그대로 흉내 낸 발췌.
FIXTURE = """財務省,,,,,,,,
(単位:億円),,,,,,,,
実施年月日,,,Intervention Date,,,,,
年,月,日,Year,Month,Day,金額(amount),売買通貨,Currency pairs
,,,,,,,,
平成4年,4月,1日,1992,Apr,1,367,米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)
,,27日,,,27,738,米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)
,5月,22日,,May,22,520,米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)
平成4年4～6月期計,,,April -June 1992,,,"1,625",,
平成13年,9月,17日,2001,Sep,17,"1,000",米ドル買い・日本円売り,the US dollar (bought) the Japanese yen (sold)
平成13年7～9月期計,,,July - September 200１,,,"1,000",,
令和4年,9月,22日,2022,Sep,22,"28,382",米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)
令和4年7月～9月期計,,,July - September 2022,,,"28,382",,
令和4年,10月,21日,2022,Oct,21,"56,202",米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)
,,24日,,,24,"7,296",米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)
令和4年10月～12月期計,,,October- December 2022,,,"63,499",,
令和5年1月～3月期計,,,January - March 2023,,,0,,
,,,,,,,,
(注2)各日の数値については、四捨五入しているため、合計が総額の値と一致しないことがある。,,,,,,,,
"""


def _iv(*rows):
    return [Intervention(d, a, YEN_BUY) for d, a in rows]


class ParseMofCsvTest(unittest.TestCase):
    def test_daily_rows_inherit_year_and_month(self):
        """이어지는 행은 연·월(서양력 열도)이 빈칸이다 - 앞 행에서 물려받아야 한다."""
        daily, _ = parse_mof_csv(FIXTURE)
        self.assertEqual([r.day for r in daily],
                         [D(1992, 4, 1), D(1992, 4, 27), D(1992, 5, 22), D(2001, 9, 17),
                          D(2022, 9, 22), D(2022, 10, 21), D(2022, 10, 24)])

    def test_quoted_thousands_and_currency(self):
        daily, _ = parse_mof_csv(FIXTURE)
        by_day = {r.day: r for r in daily}
        self.assertEqual(by_day[D(2022, 10, 21)].amount_oku, 56202)   # "56,202"
        self.assertEqual(by_day[D(2022, 10, 24)].amount_oku, 7296)
        self.assertEqual(by_day[D(2022, 10, 21)].pair, YEN_BUY)
        self.assertEqual(by_day[D(2001, 9, 17)].pair, YEN_SELL)

    def test_quarter_totals_survive_label_variants(self):
        """'April -June', 'October- December', 전각 숫자 '200１' 전부 같은 분기 행이다."""
        _, quarters = parse_mof_csv(FIXTURE)
        self.assertEqual(quarters[0], QuarterTotal(D(1992, 4, 1), D(1992, 6, 30), 1625))
        self.assertEqual(quarters[1], QuarterTotal(D(2001, 7, 1), D(2001, 9, 30), 1000))
        self.assertEqual(quarters[3], QuarterTotal(D(2022, 10, 1), D(2022, 12, 31), 63499))
        self.assertEqual(quarters[4].amount_oku, 0)                    # 개입 없는 분기도 행이 있다
        self.assertEqual(len(quarters), 5)

    def test_unreadable_quarter_label_raises(self):
        bad = FIXTURE.replace("April -June 1992", "4-6 1992")
        with self.assertRaisesRegex(RuntimeError, "분기 합계"):
            parse_mof_csv(bad)

    def test_first_row_without_year_raises(self):
        bad = FIXTURE.replace("平成4年,4月,1日,1992,Apr,1", ",,1日,,,1")
        with self.assertRaisesRegex(RuntimeError, "물려받을"):
            parse_mof_csv(bad)

    def test_empty_document_raises(self):
        with self.assertRaises(RuntimeError):
            parse_mof_csv("財務省,,,,,,,,\n年,月,日,Year,Month,Day,金額,売買通貨,pairs\n")

    def test_crlf_input_parses_the_same(self):
        """재무성 파일은 Windows 줄바꿈일 수 있다 - LF와 같은 결과여야 한다."""
        self.assertEqual(parse_mof_csv(FIXTURE.replace("\n", "\r\n")), parse_mof_csv(FIXTURE))

    def test_same_day_rows_stay_separate(self):
        """실제 CSV에는 같은 날 행이 둘인 날이 17일 있다(달러와 마르크·유로를 같은 날 산 경우, 일 열은 되풀이).
        합치지 않고 별개 행으로 두는 것이 의도다 - 분기 검산은 둘을 더해 보고, 에피소드 합계도 둘을 더한다."""
        two = FIXTURE.replace(
            ",,27日,,,27,738,米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)\n",
            ",,27日,,,27,700,米ドル売り・日本円買い,the US dollar (sold) the Japanese yen (bought)\n"
            ",,27日,,,27,38,独マルク売り・日本円買い,the German mark (sold) the Japanese yen (bought)\n")
        daily, _ = parse_mof_csv(two)
        same = [r for r in daily if r.day == D(1992, 4, 27)]
        self.assertEqual([(r.amount_oku, r.pair[:5]) for r in same], [(700, "米ドル売り"), (38, "独マルク売")])
        self.assertEqual(len(daily), 8)
        ensure_quarter_totals(daily, parse_mof_csv(two)[1])            # 700 + 38 = 738, 분기 합 1,625 그대로
        self.assertEqual(group_episodes(daily)[1].amount_oku, 700 + 38)         # 4/27 하루짜리 에피소드가 두 행을 더한다

    def test_bad_amount_or_month_raises_runtime_error(self):
        """KeyError·ValueError가 새지 않고 RuntimeError로 감싸진다(서식 변경 감지)."""
        with self.assertRaisesRegex(RuntimeError, "금액 열"):
            parse_mof_csv(FIXTURE.replace('"56,202"', '"56,2O2"'))        # 영문자 O
        with self.assertRaisesRegex(RuntimeError, "월 열"):
            parse_mof_csv(FIXTURE.replace("令和4年,10月,21日,2022,Oct,21", "令和4年,10月,21日,2022,Okt,21"))
        with self.assertRaisesRegex(RuntimeError, "월 열"):
            parse_mof_csv(FIXTURE.replace("April -June 1992", "Avril - June 1992"))
        with self.assertRaisesRegex(RuntimeError, "일자 열"):
            parse_mof_csv(FIXTURE.replace("平成4年,4月,1日,1992,Apr,1,367", "平成4年,4月,1日,1992,Apr,31,367"))


class ConsistencyChecksTest(unittest.TestCase):
    """정합성 검사는 assert가 아니라 명시적 RuntimeError - python -O에서도 살아야 한다."""

    def test_quarter_totals_allow_rounding_only(self):
        daily, quarters = parse_mof_csv(FIXTURE)
        n, worst = ensure_quarter_totals(daily, quarters)
        self.assertEqual(n, 5)
        self.assertEqual(worst, 1)          # 2022-10~12월기: 56,202 + 7,296 = 63,498 vs 63,499 (반올림)

    def test_quarter_total_mismatch_raises(self):
        daily, quarters = parse_mof_csv(FIXTURE)
        # 연·월 물려받기가 깨져 10/24 행이 다른 분기로 새는 상황을 흉내 낸다.
        broken = [r._replace(day=D(2023, 1, 24)) if r.day == D(2022, 10, 24) else r for r in daily]
        with self.assertRaisesRegex(RuntimeError, "어긋난다"):
            ensure_quarter_totals(broken, quarters)

    def test_daily_row_outside_every_quarter_raises(self):
        daily, quarters = parse_mof_csv(FIXTURE)
        stray = daily + [Intervention(D(2030, 1, 1), 5, YEN_BUY)]
        with self.assertRaisesRegex(RuntimeError, "속하지 않는다"):
            ensure_quarter_totals(stray, quarters)

    def test_yen_buy_check(self):
        ensure_yen_buy(_iv((D(2022, 9, 22), 28382)))
        with self.assertRaisesRegex(RuntimeError, "2001-09-17"):
            ensure_yen_buy([Intervention(D(2001, 9, 17), 1000, YEN_SELL)])

    def test_monthly_window_must_not_be_in_csv(self):
        ensure_monthly_window_absent(_iv((D(2026, 5, 6), 46759)))   # 창 밖은 통과
        with self.assertRaisesRegex(RuntimeError, "MONTHLY_ONLY_WINDOW"):
            ensure_monthly_window_absent(_iv((MONTHLY_ONLY_WINDOW["start"], 1)))
        ensure_monthly_window_absent(_iv((MONTHLY_ONLY_WINDOW["start"], 1)), window=None)   # 상수를 None으로 바꾼 뒤

    def test_definition_and_fresh_checks(self):
        ensure_definition("DEXJPUS", "Japanese Yen to U.S. Dollar Spot Exchange Rate")
        with self.assertRaisesRegex(RuntimeError, "DEXJPUS"):
            ensure_definition("DEXJPUS", "Chinese Yuan Renminbi to U.S. Dollar Spot Exchange Rate")
        ensure_fresh(D(2026, 9, 4), D(2026, 9, 10))     # FRED가 1주 늦는 건 정상
        with self.assertRaisesRegex(RuntimeError, "뒤처진다"):
            ensure_fresh(D(2026, 8, 1), D(2026, 9, 10))
        with self.assertRaisesRegex(RuntimeError, "절단"):
            ensure_fresh(D(2026, 9, 11), D(2026, 9, 10))

    def test_empty_fred_series_is_reported_not_index_error(self):
        """FRED가 성공 응답에 빈 계열을 주면(계열 ID 오타·구간 밖) days[-1]의 IndexError가 아니라
        계열 ID·조회 시작일·AS_OF를 담은 DataUnavailable로 멈춰야 한다."""
        ensure_observations([D(2026, 9, 4)], "DEXJPUS", D(2021, 12, 1), D(2026, 9, 10))   # 정상
        with self.assertRaisesRegex(DataUnavailable, "DEXJPUS.*2021-12-01.*2026-09-10") as cm:
            ensure_observations([], "DEXJPUS", D(2021, 12, 1), D(2026, 9, 10))
        self.assertIsInstance(cm.exception, RuntimeError)
        # AS_OF까지 절단한 뒤 비는 경우도 같은 경로(빈 픽스처 = AS_OF 이후 관측만 있는 계열)
        raw = {D(2026, 9, 11): 155.0, D(2026, 9, 12): 156.0}
        days = sorted(d for d in raw if d <= D(2026, 9, 10))
        with self.assertRaisesRegex(DataUnavailable, "DGS2"):
            ensure_observations(days, "DGS2", D(2021, 12, 1), D(2026, 9, 10))


class EpisodeTest(unittest.TestCase):
    ROWS = _iv((D(2022, 9, 22), 28382), (D(2022, 10, 21), 56202), (D(2022, 10, 24), 7296),
               (D(2024, 4, 29), 59185), (D(2024, 5, 1), 38700),
               (D(2026, 4, 30), 62787), (D(2026, 5, 4), 7802), (D(2026, 5, 6), 46759))

    def test_grouping_within_14_days(self):
        eps = group_episodes(self.ROWS)
        self.assertEqual([(e.first, e.last, e.n_days, e.amount_oku) for e in eps], [
            (D(2022, 9, 22), D(2022, 9, 22), 1, 28382),      # 10/21까지 29일 - 따로
            (D(2022, 10, 21), D(2022, 10, 24), 2, 63498),
            (D(2024, 4, 29), D(2024, 5, 1), 2, 97885),
            (D(2026, 4, 30), D(2026, 5, 6), 3, 117348),
        ])
        self.assertTrue(all(e.period_end is None for e in eps))

    def test_gap_boundary_is_inclusive_and_chains(self):
        rows = _iv((D(2026, 1, 1), 1), (D(2026, 1, 15), 1), (D(2026, 1, 29), 1), (D(2026, 2, 13), 1))
        eps = group_episodes(rows, gap_days=14)
        self.assertEqual([(e.first, e.last) for e in eps],
                         [(D(2026, 1, 1), D(2026, 1, 29)), (D(2026, 2, 13), D(2026, 2, 13))])  # 14일은 묶고 15일은 끊는다
        self.assertEqual(len(group_episodes(rows, gap_days=15)), 1)
        self.assertEqual(group_episodes(sorted(rows, reverse=True))[0].first, D(2026, 1, 1))   # 입력 순서 무관

    def test_monthly_episode_and_yearly_totals(self):
        m = monthly_episode({"start": D(2026, 7, 30), "period_end": D(2026, 8, 26),
                             "amount_oku": 153993, "published": D(2026, 8, 28)})
        self.assertIsNone(m.last)
        self.assertIsNone(m.n_days)
        self.assertEqual(m.period_end, D(2026, 8, 26))
        totals = yearly_totals(group_episodes(self.ROWS) + [m])
        self.assertEqual(totals, {2022: 91880, 2024: 97885, 2026: 117348 + 153993})

    def test_build_episodes_with_and_without_monthly_window(self):
        """일별 내역이 공표돼 MONTHLY_ONLY_WINDOW = None이 되면 월차 에피소드 없이 정상 동작해야 한다."""
        window = {"start": D(2026, 7, 30), "period_end": D(2026, 8, 26), "amount_oku": 153993, "published": D(2026, 8, 28)}
        with_m = build_episodes(self.ROWS, window)
        self.assertEqual(len(with_m), 5)
        self.assertEqual((with_m[-1].first, with_m[-1].last, with_m[-1].amount_oku), (D(2026, 7, 30), None, 153993))
        without = build_episodes(self.ROWS, None)
        self.assertEqual(without, group_episodes(self.ROWS))
        self.assertTrue(all(e.last is not None for e in without))
        self.assertIsNone(monthly_episode(None))
        self.assertEqual(yearly_totals(without), {2022: 91880, 2024: 97885, 2026: 117348})
        # 일별 행이 창 안까지 실렸는데 상수를 안 지운 경우: 창 시작이 마지막 에피소드보다 앞이면 중단
        rows = self.ROWS + _iv((D(2026, 7, 30), 50000), (D(2026, 8, 1), 40000))
        with self.assertRaisesRegex(RuntimeError, "창 상수"):
            build_episodes(rows, window)


def _path(start: date, values: list[float]) -> tuple[dict, list]:
    """평일만 하루씩 진행하는 가짜 FRED 계열. start는 평일이어야 한다."""
    fx, days, d = {}, [], start
    for v in values:
        while d.weekday() >= 5:
            d += timedelta(days=1)
        fx[d] = v
        days.append(d)
        d += timedelta(days=1)
    return fx, days


class RetraceTest(unittest.TestCase):
    # 2026-04-27(월)부터 평일 관측. 직전 150, 첫날 147, 저점 145(3번째), 50% 복귀는 147.5 이상, 100%는 150 이상.
    FX, DAYS = _path(D(2026, 4, 27), [149.0, 149.5, 150.0, 147.0, 146.0, 145.0, 146.5, 147.6, 148.0, 149.9, 150.2, 151.0])

    def test_half_and_full_recovery_days(self):
        r = measure_retrace(self.FX, self.DAYS, D(2026, 4, 30))
        self.assertEqual((r.pre_day, r.pre), (D(2026, 4, 29), 150.0))
        self.assertEqual((r.day0, r.day0_lag, r.fx0), (D(2026, 4, 30), 0, 147.0))
        self.assertEqual((r.trough_day, r.trough), (D(2026, 5, 4), 145.0))
        self.assertEqual(r.half_day, D(2026, 5, 6))      # 147.6 ≥ 147.5
        self.assertEqual(r.full_day, D(2026, 5, 11))     # 150.2 ≥ 150.0, 149.9는 아니다
        self.assertEqual(obs_between(self.DAYS, r.day0, r.full_day), 7)
        self.assertEqual((r.full_day - D(2026, 4, 30)).days, 11)
        self.assertEqual((r.low_before_full_day, r.low_before_full), (D(2026, 5, 4), 145.0))
        self.assertAlmostEqual(retrace_pct(r), 100.0 * (150.2 - 145.0) / 5.0)

    def test_not_recovered_reports_high_after_trough(self):
        # 7/28부터 평일: 7/29 163.86(직전) → 7/30 159.47 → 8/3 156.96(저점, 창 5관측일) → 8/5 160.03 → 8/7 155.39
        fx, days = _path(D(2026, 7, 28), [163.0, 163.86, 159.47, 159.16, 156.96, 158.0, 160.03, 158.79, 155.39])
        r = measure_retrace(fx, days, D(2026, 7, 30), trough_window=5)
        self.assertEqual((r.pre, r.trough_day, r.trough), (163.86, D(2026, 8, 3), 156.96))
        self.assertIsNone(r.full_day)
        self.assertIsNone(r.half_day)                    # 50% 수준 160.41 미도달
        self.assertEqual((r.high_after_trough_day, r.high_after_trough), (D(2026, 8, 5), 160.03))
        self.assertAlmostEqual(retrace_pct(r), 100.0 * (160.03 - 156.96) / (163.86 - 156.96), places=9)
        self.assertEqual(r.low_before_full, 155.39)      # 복귀 전(=AS_OF까지) 최저는 창 밖의 새 저점

    def test_half_level_tie_is_hit_with_cent_comparison(self):
        """직전 157.62, 저점 152.84(센트 합 짝수) → 반값 155.23. 부동소수점으로는 155.23000000000002라 '>='가 놓친다."""
        self.assertNotEqual(152.84 + 0.5 * (157.62 - 152.84), 155.23)     # 이 테스트가 지키는 함정
        fx, days = _path(D(2024, 4, 22), [157.0, 157.62, 156.71, 155.0, 152.84, 154.0, 155.23, 156.0])
        r = measure_retrace(fx, days, D(2024, 4, 24), trough_window=5)
        self.assertEqual((r.pre, r.trough), (157.62, 152.84))
        self.assertEqual(r.half_day, D(2024, 4, 30))                    # 155.23 당일이 50% 복귀일
        self.assertIsNone(r.full_day)
        # 100% 복귀도 센트 비교: 157.62 그대로면 복귀, 157.61이면 아니다
        fx2, days2 = _path(D(2024, 4, 22), [157.0, 157.62, 156.71, 152.84, 157.61, 157.62])
        self.assertEqual(measure_retrace(fx2, days2, D(2024, 4, 24), trough_window=3).full_day, D(2024, 4, 29))

    def test_half_level_with_odd_cent_sum_is_exact(self):
        """직전·저점의 센트 합이 홀수면 정확한 반값은 x.xx5다. 처음부터 센트 정수로 비교해야 한다.

        직전 157.63, 저점 152.84 → 반값 155.235: 155.23은 미도달, 155.24는 도달.
        검산: 2 x (15523 − 15284) = 478 < 479, 2 x (15524 − 15284) = 480 >= 479.
        """
        self.assertEqual(2 * (15523 - 15284) >= 15763 - 15284, False)
        self.assertEqual(2 * (15524 - 15284) >= 15763 - 15284, True)
        fx, days = _path(D(2024, 4, 22), [157.0, 157.63, 156.71, 155.0, 152.84, 154.0, 155.23, 155.24, 156.0])
        r = measure_retrace(fx, days, D(2024, 4, 24), trough_window=5)
        self.assertEqual((r.pre, r.trough), (157.63, 152.84))
        self.assertEqual(r.half_day, D(2024, 5, 1))                     # 155.24 (155.23인 4/30은 아니다)
        self.assertIsNone(r.full_day)

    def test_odd_cent_sum_where_float_half_rounds_down(self):
        """옛 방식(부동소수점 반값 + round)이 1센트 낮게 판정하는 조합: 직전 157.00, 저점 152.01.

        정확한 반값 154.505 → 문턱은 154.51인데 round(154.505 x 100)은 표현 오차·bankers rounding으로
        15450이 되어 154.50을 복귀로 잘못 판정한다. 센트 정수 비교는 154.50 미도달, 154.51 도달.
        """
        self.assertEqual(round((152.01 + 0.5 * (157.0 - 152.01)) * 100), 15450)   # 옛 방식의 함정(문턱 1센트 낮음)
        self.assertEqual(2 * (15450 - 15201) >= 15700 - 15201, False)
        self.assertEqual(2 * (15451 - 15201) >= 15700 - 15201, True)
        fx, days = _path(D(2024, 4, 22), [156.0, 157.00, 155.0, 152.01, 153.0, 154.50, 154.51, 155.0])
        r = measure_retrace(fx, days, D(2024, 4, 24), trough_window=3)
        self.assertEqual((r.pre, r.trough), (157.0, 152.01))
        self.assertEqual(r.half_day, D(2024, 4, 30))                    # 154.51 (154.50인 4/29는 아니다)
        # 100% 복귀도 같은 센트 정수 비교: 156.99는 아니고 157.00은 복귀
        fx2, days2 = _path(D(2024, 4, 22), [156.0, 157.00, 152.01, 156.99, 157.00])
        self.assertEqual(measure_retrace(fx2, days2, D(2024, 4, 24), trough_window=2).full_day, D(2024, 4, 26))

    def test_recovered_retrace_pct_is_at_least_100(self):
        r = measure_retrace(self.FX, self.DAYS, D(2026, 4, 30))
        self.assertIsNotNone(r.full_day)
        self.assertGreaterEqual(retrace_pct(r), 100.0)
        self.assertEqual(r.high_after_trough_day, r.full_day)           # 복귀했으면 '저점 이후 최고'는 복귀일로 둔다
        exact_fx, exact_days = _path(D(2026, 4, 27), [150.0, 147.0, 145.0, 150.0])
        self.assertEqual(retrace_pct(measure_retrace(exact_fx, exact_days, D(2026, 4, 28), trough_window=2)), 100.0)

    def test_short_trough_window_is_flagged(self):
        """표본 끝에 걸려 저점 창이 다 차지 않으면 trough_obs가 창 길이보다 작다(출력에 '미완'으로 찍힌다)."""
        fx, days = _path(D(2026, 4, 27), [150.0, 147.0, 146.0])
        r = measure_retrace(fx, days, D(2026, 4, 28), trough_window=15)
        self.assertEqual(r.trough_obs, 2)
        full = measure_retrace(self.FX, self.DAYS, D(2026, 4, 30), trough_window=5)
        self.assertEqual(full.trough_obs, 5)

    def test_trough_window_limits_search(self):
        """저점은 첫날부터 N관측일 안에서만 찾는다 - 창 밖의 더 낮은 값은 '복귀 전 최저'에만 잡힌다."""
        fx, days = _path(D(2026, 4, 27), [150.0, 148.0, 147.0, 146.0, 140.0, 151.0])
        r = measure_retrace(fx, days, D(2026, 4, 28), trough_window=3)
        self.assertEqual(r.trough, 146.0)
        self.assertEqual(r.full_day, D(2026, 5, 4))
        self.assertEqual(r.low_before_full, 140.0)

    def test_holiday_first_day_uses_next_observation_within_lag(self):
        """개입일이 FRED 관측일이 아니면 다음 관측일을 첫날로 쓰되 간격을 기록한다. 너무 멀면 중단."""
        fx, days = _path(D(2026, 4, 27), [150.0, 149.0, 148.0, 149.0, 149.5, 145.0, 146.0, 150.5])
        r = measure_retrace(fx, days, D(2026, 5, 2), first_day_max_lag=4)   # 토요일 개입 → 월요일 관측
        self.assertEqual((r.pre_day, r.pre, r.day0, r.day0_lag), (D(2026, 5, 1), 149.5, D(2026, 5, 4), 2))
        self.assertEqual(r.full_day, D(2026, 5, 6))
        with self.assertRaisesRegex(RuntimeError, "뒤다"):
            measure_retrace(fx, days, D(2026, 5, 2), first_day_max_lag=1)

    def test_missing_pre_or_post_observation_raises(self):
        fx, days = _path(D(2026, 4, 27), [150.0, 147.0])
        with self.assertRaises(DataUnavailable):
            measure_retrace(fx, days, D(2026, 4, 27))    # 직전 관측 없음
        with self.assertRaises(DataUnavailable):
            measure_retrace(fx, days, D(2026, 5, 4))     # 이후 관측 없음
        flat_fx, flat_days = _path(D(2026, 4, 27), [150.0, 151.0, 152.0])
        with self.assertRaisesRegex(RuntimeError, "정의할 수 없다"):
            measure_retrace(flat_fx, flat_days, D(2026, 4, 28))   # 직전 아래로 내려간 날이 없다


class RateChangeTest(unittest.TestCase):
    R, DAYS = _path(D(2026, 4, 27), [3.80, 3.85, 3.88, 3.90, 3.95, 4.00, 4.05, 4.09])

    def test_horizon_is_counted_in_observations(self):
        # 4/27=0, 4/28, 4/29, 4/30=3 → +3관측일 = 5/5(6번째: 5/1, 5/4, 5/5)
        self.assertEqual(rate_change(self.R, self.DAYS, D(2026, 4, 30), 3),
                         (D(2026, 4, 30), 3.90, D(2026, 5, 5), 4.05))
        self.assertIsNone(rate_change(self.R, self.DAYS, D(2026, 4, 30), 30))     # 표본 밖
        self.assertEqual(rate_change(self.R, self.DAYS, D(2026, 5, 2), 1)[0], D(2026, 5, 1))  # 주말 개입 → 직전 금요일

    def test_change_to_target_date(self):
        self.assertEqual(rate_change_to(self.R, self.DAYS, D(2026, 4, 30), D(2026, 5, 6)),
                         (D(2026, 4, 30), 3.90, D(2026, 5, 6), 4.09))
        self.assertEqual(on_or_before(self.DAYS, D(2026, 5, 3)), D(2026, 5, 1))
        with self.assertRaises(DataUnavailable):
            on_or_before(self.DAYS, D(2026, 4, 26))


class ExpectedOutputTest(unittest.TestCase):
    """expected/와 스크립트·README의 가벼운 정합 검사 - 절 제목·U+2014·README 인용 수치.
    출력 전체의 byte-for-byte 비교는 아래 SnapshotTest가 한다."""
    NAME = "yen_intervention_half_life"
    README_NUMBERS = ("27.13조엔", "24.51조엔", "15.40조엔", "9.19조", "15.32조", "4일", "30일", "36일",
                      "362일", "713일", "44%", "160.03", "163.86", "4.11엔", "46bp", "3,993")

    def test_section_titles_match_main(self):
        check_sections(self, self.NAME)

    def test_no_em_dash_in_expected(self):
        check_no_em_dash(self, self.NAME)

    def test_readme_numbers_are_in_expected(self):
        check_readme_numbers(self, self.NAME, self.README_NUMBERS)


class SnapshotTest(unittest.TestCase):
    """스냅샷: 픽스처(tests/fixtures/yen_intervention_half_life.json, 글 작성 시점의 원자료 기록본)로 main()을 끝까지 돌린
    stdout이 expected/yen_intervention_half_life.txt와 byte-for-byte 같아야 한다. 인증키·네트워크 없이 돈다.

    모듈의 FredClient와 urllib.request.urlopen을 픽스처 재생으로 바꾸므로, 어떤 경로로든 네트워크에
    나가려 하면 AssertionError로 실패한다. 픽스처가 없어도 skip이 아니라 실패다.
    계산 로직·출력 서식·상수 어느 하나가 바뀌면 여기서 잡힌다(그때는 expected/를 새로 뜨고 글과
    README의 수치도 같이 고쳐야 한다). 원자료가 개정됐는지는 이 테스트로는 알 수 없다 - 키를 넣고
    실제로 돌려 expected/와 diff 해야 보인다.
    """
    NAME = "yen_intervention_half_life"

    def test_main_output_matches_expected_byte_for_byte(self):
        actual = run_main_captured(script, self.NAME)
        expected = read_expected(self.NAME)
        self.assertEqual(actual, expected, first_difference(actual, expected))

    def test_replay_refuses_unrecorded_calls(self):
        with replaying(script, self.NAME) as fx:
            with self.assertRaises(AssertionError) as cm:
                script.FredClient().series("DEXJPUS", start="1999-01-01")
            self.assertIn("다시 기록하라", str(cm.exception))
            with self.assertRaises(AssertionError):
                urllib.request.urlopen("https://example.invalid/not-recorded")
        self.assertTrue(fx.fred_series, "픽스처에 기록된 호출이 없다")


if __name__ == "__main__":
    unittest.main()
