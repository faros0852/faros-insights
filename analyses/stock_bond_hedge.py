"""「주가가 1% 빠진 날 채권이 받쳐준 비율 70%에서 28%로 – 셋 중 하루는 60/40이 함께 잃었다」 재현 코드.

글: https://faros.co/insights/stock-bond-hedge-breakdown/

한국은행 ECOS의 KOSPI지수(802Y001)·국고채 10년 최종호가수익률(817Y002)과
St. Louis Fed FRED의 S&P 500(SP500)·미 국채 10년(DGS10)만 쓴다.

무엇을 재는가 - '채권은 주식의 헤지'라는 60/40의 전제를 한국·미국에서 전수로 센다.
주가가 내리는 날 금리도 내리면(채권 가격 상승) 채권이 손실을 받쳐 준 것이고, 금리가
오르면 둘이 같이 잃는다. 그래서 corr(주가수익률, 금리변화)의 부호가 그대로 헤지 작동
여부가 된다. 연간 상관, 급락일의 조건부 비율, 60일 롤링 상관, 주식 60%+채권 40%
근사 포트폴리오의 변동성·동시 손실일·최악일을 세 구간(2015~2021, 2022~2025, 2026)으로
나눠 본다.

부호 규약 - corr(주가수익률, 금리변화) > 0 이면 주가가 내릴 때 금리도 내려(채권 이익)
헤지가 작동한 것이고, < 0 이면 주가와 채권이 같이 손실이다. 금리와 채권 가격의 방향이
반대라 직관과 거꾸로 읽히기 쉬워 출력에도 한 절로 박아 둔다.

함정 - 여섯 가지.
1. 부호. 위의 규약이 첫 번째 함정이다. '주가와 채권의 상관'과 '주가와 금리의 상관'은
   부호가 반대다. 이 스크립트는 전부 후자(금리 변화)로만 말한다.
2. 계열 정의. FRED에 계열 제목을 물어 SP500이 S&P 500이고 DGS10이 10년 만기의
   물가연동이 아닌 명목 계열인지 실행 시 확인한다(어긋나면 RuntimeError).
3. 마감일이 나라마다 다르다. ECOS(한국)는 AS_OF 전 영업일까지 실리는데 FRED DGS10은
   하루 더 늦다. 쌍마다 따로 마지막 관측일을 찍고 따로 신선도를 검사한다.
4. FRED SP500은 최근 10년만 보관한다. 조회 시작을 2015-01-01로 줘도 미국 쌍의 첫날은
   그보다 한참 뒤다. 그래서 '표본 시작'은 나라마다 다르고, 출력이 그것을 그대로 보인다.
5. 연휴. 공통 영업일이라도 앞 관측과 MAX_GAP_DAYS(5일)를 넘겨 벌어진 구간은 일간 변화로
   세지 않는다. 설·추석·연말 연휴를 하루치 변화로 취급하면 꼬리가 부풀기 때문이다.
6. 한쪽만 쉬는 날. 주식시장과 채권시장의 휴장일이 다르다(미 콜럼버스데이·재향군인의날에는
   채권시장만 닫는다). 공통 영업일만 교집합으로 잡으면 그런 날이 두 공통일 사이에 끼어
   주가는 2세션, 금리는 1세션 변화인 관측이 생긴다. 사이 관측이 있는 쌍은 제외한다.

듀레이션 8은 이 글의 가정이다. 실제 채권 포트폴리오·지수와 다르므로 6·10으로 바꾼
민감도를 같이 찍는다. 동시 손실일 비율은 부호만 보기 때문에 듀레이션과 무관하고,
세 듀레이션에서 같은 값이 반복되는 것으로 그 사실이 드러난다.

AS_OF를 오늘로 바꿔 재실행하면 갱신된다. 그때 PERIODS 마지막 구간의 라벨(연도)도 같이 올려야
한다 - 라벨과 실제 마지막 관측 연도가 어긋나면 ensure_last_period_label이 중단시킨다. 연간 표는
관측이 MIN_YEAR_OBS일에 못 미치는 해를 '표본 부족'으로 적고 상관을 계산하지 않으며, 표본 경계에
잘린 해는 n 뒤에 *를 달아 온전한 해와 구분한다.

실행:
    ECOS_API_KEY=... FRED_API_KEY=... python3 -m analyses.stock_bond_hedge
"""

from __future__ import annotations

import math
from bisect import bisect_right
from datetime import date, datetime

from farosdata import EcosClient, FredClient, pearson_r

# 글을 쓴 시점. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 9, 16)

# 조회 시작. 한국 쌍은 이 날부터 실제로 있고, 미국 쌍은 FRED SP500의 10년 보관 때문에 더 늦게 시작한다.
SAMPLE_START = date(2015, 1, 1)

# --- ECOS 코드 -------------------------------------------------------------
KOSPI = "802Y001"                     # 주식시장 (일)
KOSPI_ITEM = "0001000"                # KOSPI지수 종가
KTB = "817Y002"                       # 시장금리 - 국고채 최종호가수익률 (일)
KTB_10Y_ITEM = "010210000"            # 국고채(10년). 3년은 010200000, 5년은 010200001로 한 자리 차이다.

# --- FRED 계열 -------------------------------------------------------------
SP500 = "SP500"                       # S&P 500 종가 (최근 10년만 보관)
DGS10 = "DGS10"                       # 미 국채 10년 고정만기 명목 수익률

# 계열 제목이 반드시 담아야 할 문구 / 담으면 안 되는 문구 (정의 검산)
TITLE_RULES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    SP500: (("S&P 500",), ("Inflation",)),
    DGS10: (("10-Year", "Treasury"), ("Inflation-Indexed",)),
}

MAX_LAG_DAYS = 7                      # 쌍의 마지막 관측일과 AS_OF의 허용 간격(주말·휴일·갱신 지연)
MAX_GAP_DAYS = 5                      # 앞 관측과 이만큼(달력일)을 넘겨 벌어지면 일간 변화로 세지 않는다
MIN_YEAR_OBS = 30                     # 연간 상관을 계산할 최소 관측 수. 미달이면 '표본 부족'
ROLL_WINDOW = 60                      # 롤링 상관 창 (영업일)
DROP_THRESHOLDS = (-0.01, -0.02, -0.03)   # 급락일 문턱. 본문이 쓰는 기준은 첫 번째(−1%)
EQUITY_WEIGHT = 0.60                  # 60/40의 주식 비중
BOND_WEIGHT = 0.40                    # 60/40의 채권 비중
DURATION_BASE = 8.0                   # 채권 다리의 기본 듀레이션 가정(년)
DURATIONS = (6.0, 8.0, 10.0)          # 민감도로 같이 돌리는 듀레이션
RECENT_DAYS = 10                      # 최근 궤적 표의 길이
YEAR_EDGE_SLACK_DAYS = 7              # 연초·연말이 이보다 더 비면 그 해는 '표본 경계에 잘린 부분 연도'

# 세 구간. (이름, 시작 포함, 끝 제외) - 날짜는 YYYYMMDD 문자열 비교로 자른다.
PERIODS = (
    ("2015-2021", "20150101", "20220101"),
    ("2022-2025", "20220101", "20260101"),
    ("2026", "20260101", "99999999"),
)

KR = "한국 (KOSPI / 국고 10년)"
US = "미국 (S&P 500 / 미 10년)"


class DataUnavailable(RuntimeError):
    """분석에 필요한 관측치가 원본에 없는 경우. 조용히 메우지 않고 여기서 멈춘다."""


class Pair:
    """한 나라의 주가·금리 쌍과 거기서 나온 일간 변화. 전부 생성자에서 만들어 둔다."""

    def __init__(self, label: str, equity: dict[str, float], yields: dict[str, float],
                 max_gap_days: int = MAX_GAP_DAYS) -> None:
        self.label = label
        self.days = sorted(set(equity) & set(yields))
        if not self.days:
            raise DataUnavailable(f"{label}: 주가와 금리의 공통 영업일이 없다 - 조회 구간·계열을 확인하라.")
        self.px = [equity[d] for d in self.days]
        self.yld = [yields[d] for d in self.days]
        self.ret_days, self.eq, self.dy_bp, self.skipped, self.misaligned = daily_changes(
            self.days, self.px, self.yld, max_gap_days,
            sorted(equity), sorted(yields))
        if not self.ret_days:
            raise DataUnavailable(f"{label}: 일간 변화를 만들 수 있는 인접 영업일이 없다.")


def to_date(s: str) -> date:
    return datetime.strptime(s, "%Y%m%d").date()


def ensure_definition(series_id: str, title: str,
                      rules: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = TITLE_RULES) -> None:
    """FRED 계열 제목으로 정의를 검산한다. 어긋나면 계열 코드를 잘못 적은 것이다."""
    must, must_not = rules[series_id]
    missing = [w for w in must if w not in title]
    extra = [w for w in must_not if w in title]
    if missing or extra:
        raise RuntimeError(
            f"{series_id}의 제목이 기대와 다르다: {title!r} "
            f"(있어야 할 문구 {missing}, 없어야 할 문구 {extra}) - 계열 코드를 확인하라.")


def ensure_fresh(label: str, last: str, as_of: date, max_lag_days: int = MAX_LAG_DAYS) -> None:
    """마지막 관측일이 AS_OF보다 뒤면 구간 절단 실패, 너무 뒤처지면 갱신 지연 - 둘 다 중단."""
    lag = (as_of - to_date(last)).days
    if lag < 0:
        raise RuntimeError(f"{label}: 마지막 관측일({last})이 AS_OF({as_of})보다 뒤다 - 구간 절단이 안 됐다.")
    if lag > max_lag_days:
        raise RuntimeError(
            f"{label}: 마지막 관측일({last})이 AS_OF({as_of})보다 {lag}일 뒤처진다(허용 {max_lag_days}일) "
            f"- 조회 구간이나 원본 갱신 상태를 확인하라.")


def ensure_last_period_label(label: str, last_day: str) -> None:
    """마지막 구간의 라벨(연도)과 실제 마지막 관측의 연도를 대조한다.

    PERIODS 마지막이 ("2026", "20260101", "99999999")처럼 열린 구간이라, AS_OF만 올리고 라벨을
    그대로 두면 2027년 관측이 조용히 '2026' 행에 섞인다. 라벨이 거짓이 되기 전에 여기서 멈춘다.
    """
    if label != last_day[:4]:
        raise RuntimeError(
            f"마지막 구간 라벨({label})과 실제 마지막 관측 연도({last_day[:4]})가 다르다 "
            f"- PERIODS의 마지막 구간을 갱신하라(AS_OF만 올리면 라벨이 거짓이 된다).")


def year_is_partial(ret_days: list[str], year: int,
                    slack_days: int = YEAR_EDGE_SLACK_DAYS) -> bool:
    """그 해가 표본 경계에 잘렸는지. 잘린 해는 온전한 해와 같은 열에 놓고 비교할 수 없다.

    표본의 첫날이 그 해 1월 1일보다, 또는 마지막 날이 12월 31일보다 slack_days를 넘겨 떨어져
    있으면 부분 연도다(연말연시 휴장 며칠은 봐준다).
    """
    if not ret_days:
        return False
    head = (to_date(ret_days[0]) - date(year, 1, 1)).days
    tail = (date(year, 12, 31) - to_date(ret_days[-1])).days
    return head > slack_days or tail > slack_days


def has_interior(sorted_days: list[str], lo: str, hi: str) -> bool:
    """sorted_days에 lo < d < hi인 관측이 있는가. 두 계열의 세션 수가 어긋났는지 보는 데 쓴다."""
    i = bisect_right(sorted_days, lo)
    return i < len(sorted_days) and sorted_days[i] < hi


def daily_changes(days: list[str], px: list[float], yld: list[float],
                  max_gap_days: int = MAX_GAP_DAYS,
                  equity_days: list[str] | None = None,
                  yield_days: list[str] | None = None,
                  ) -> tuple[list[str], list[float], list[float],
                             list[tuple[str, str, int]], list[tuple[str, str, str]]]:
    """인접 공통 영업일의 (주가 단순수익률, 금리 변화 bp).

    두 가지를 버린다.
    1. 달력일로 max_gap_days를 넘겨 벌어진 쌍. 연휴를 하루치 변화로 취급하면 꼬리가 부풀고
       '−1% 이하 급락일' 집계가 왜곡된다.
    2. 두 계열의 세션 수가 어긋난 쌍. 공통 영업일만 교집합으로 잡으면 한쪽 시장만 쉰 날
       (예: 미 채권시장만 닫는 콜럼버스데이)이 두 공통일 사이에 끼어, 주가 다리는 2세션
       변화인데 금리 다리는 1세션 변화인 관측이 생긴다. 원계열에 사이 관측이 하나라도 있으면
       '일간'이 아니므로 제외한다.

    버린 구간은 (앞날, 뒷날, 간격) / (앞날, 뒷날, 어느 쪽에 사이 관측이 있었는지)로 돌려줘
    출력에 몇 건인지 밝힌다.
    """
    ret_days: list[str] = []
    eq: list[float] = []
    dy_bp: list[float] = []
    skipped: list[tuple[str, str, int]] = []
    misaligned: list[tuple[str, str, str]] = []
    for i in range(1, len(days)):
        prev, cur = days[i - 1], days[i]
        gap = (to_date(cur) - to_date(prev)).days
        if gap > max_gap_days:
            skipped.append((prev, cur, gap))
            continue
        side = ""
        if equity_days is not None and has_interior(equity_days, prev, cur):
            side = "주가"
        if yield_days is not None and has_interior(yield_days, prev, cur):
            side = "금리" if not side else "주가·금리"
        if side:
            misaligned.append((prev, cur, side))
            continue
        ret_days.append(cur)
        eq.append(px[i] / px[i - 1] - 1.0)
        dy_bp.append((yld[i] - yld[i - 1]) * 100.0)
    return ret_days, eq, dy_bp, skipped, misaligned


def in_period(ret_days: list[str], lo: str, hi: str) -> list[int]:
    """[lo, hi) 구간에 드는 관측의 색인."""
    return [i for i, d in enumerate(ret_days) if lo <= d < hi]


def corr_or_none(eq: list[float], dy_bp: list[float], idx: list[int],
                 min_obs: int = MIN_YEAR_OBS) -> float | None:
    """색인 구간의 corr(주가수익률, 금리변화). 관측이 min_obs 미만이면 None('표본 부족')."""
    if len(idx) < min_obs:
        return None
    return pearson_r([eq[i] for i in idx], [dy_bp[i] for i in idx])


def hedge_share(eq: list[float], dy_bp: list[float], idx: list[int],
                threshold: float) -> tuple[int, int, float | None]:
    """주가가 threshold 이하로 빠진 날 중 금리가 '내린'(채권이 받쳐 준) 날의 수와 비율.

    금리가 그대로인 날(dy == 0)은 받쳐 주지 않은 쪽으로 센다 - 채권 다리의 손익이 0이다.
    """
    drops = [i for i in idx if eq[i] <= threshold]
    helped = sum(1 for i in drops if dy_bp[i] < 0.0)
    return len(drops), helped, (helped / len(drops) if drops else None)


def co_loss_share(eq: list[float], dy_bp: list[float], idx: list[int]) -> tuple[int, float | None]:
    """주가가 내리고 금리가 오른('둘 다 손실') 날의 수와 전체 대비 비율.

    부호만 보므로 듀레이션 가정과 무관하다 - 60/40 절에서 세 듀레이션에 같은 값이 나오는 이유다.
    """
    n = sum(1 for i in idx if eq[i] < 0.0 and dy_bp[i] > 0.0)
    return n, (n / len(idx) if idx else None)


def rolling_corr(xs: list[float], ys: list[float], window: int) -> list[float]:
    """창 크기 window의 롤링 피어슨 상관. 결과 i는 [i-window+1, i] 구간."""
    if window < 2:
        raise ValueError("롤링 창은 2 이상이어야 한다.")
    if window > len(xs):
        raise RuntimeError(f"롤링 창({window})이 표본({len(xs)}일)보다 길다 - 조회 구간을 늘려라.")
    return [pearson_r(xs[i - window + 1: i + 1], ys[i - window + 1: i + 1])
            for i in range(window - 1, len(xs))]


def bond_leg(dy_bp: float, duration: float) -> float:
    """듀레이션 근사의 채권 일간 수익률(%). 금리 1bp 상승 = −duration × 0.01%."""
    v = -duration * dy_bp / 100.0
    return v if v else 0.0        # 금리가 그대로인 날의 −0.0을 0.0으로. 출력에 '-0.00%'가 찍히는 것을 막는다.


def portfolio_returns(eq: list[float], dy_bp: list[float], idx: list[int],
                      duration: float) -> list[float]:
    """주식 60% + 채권 40%(듀레이션 근사)의 일간 수익률(소수). 리밸런싱은 매일 한다고 본다."""
    return [EQUITY_WEIGHT * eq[i] + BOND_WEIGHT * bond_leg(dy_bp[i], duration) / 100.0 for i in idx]


def stdev(values: list[float]) -> float:
    """표본 표준편차."""
    if len(values) < 2:
        raise ValueError("관측이 2개 미만이면 표준편차를 정의할 수 없다.")
    mean = sum(values) / len(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))


def worst_day(eq: list[float], dy_bp: list[float], idx: list[int],
              duration: float) -> tuple[int, float, float, float]:
    """구간에서 60/40 근사 수익률이 가장 낮은 날. (색인, 포트 %, 주식 %, 채권 %)."""
    if not idx:
        raise ValueError("빈 구간에는 최악일이 없다.")
    port = portfolio_returns(eq, dy_bp, idx, duration)
    j = min(range(len(idx)), key=lambda k: (port[k], idx[k]))
    i = idx[j]
    return i, port[j] * 100.0, eq[i] * 100.0, bond_leg(dy_bp[i], duration)


def extreme(days: list[str], values: list[float], want_max: bool) -> tuple[str, float]:
    """최대(또는 최소)와 그 날짜. 동점이면 먼저 온 날."""
    if not days:
        raise ValueError("빈 구간에는 최대·최소가 없다.")
    sign = -1.0 if want_max else 1.0
    i = min(range(len(days)), key=lambda k: (sign * values[k], days[k]))
    return days[i], values[i]


def fmt_corr(r: float | None) -> str:
    return "표본 부족" if r is None else f"{r:+.3f}"


def fmt_pct(x: float | None) -> str:
    return "-" if x is None else f"{x:.1%}"


def main() -> None:
    ecos = EcosClient()
    fred = FredClient()
    end = AS_OF.strftime("%Y%m%d")
    fred_start = SAMPLE_START.isoformat()

    for sid in (SP500, DGS10):
        ensure_definition(sid, fred.title(sid))

    kospi = ecos.series(KOSPI, "D", SAMPLE_START.strftime("%Y%m%d"), end, KOSPI_ITEM)
    ktb10 = ecos.series(KTB, "D", SAMPLE_START.strftime("%Y%m%d"), end, KTB_10Y_ITEM)
    spx = {d.strftime("%Y%m%d"): v for d, v in fred.series(SP500, start=fred_start).items()
           if d <= AS_OF}
    ust10 = {d.strftime("%Y%m%d"): v for d, v in fred.series(DGS10, start=fred_start).items()
             if d <= AS_OF}

    kr = Pair(KR, kospi, ktb10)
    us = Pair(US, spx, ust10)
    pairs = (kr, us)

    for p in pairs:
        ensure_fresh(p.label, p.days[-1], AS_OF)
        ensure_last_period_label(PERIODS[-1][0], p.ret_days[-1])

    # ---------------------------------------------------------------- 1. 원자료 요약
    print("=== 계열 정의와 원자료 요약 ===")
    print(f"  AS_OF {AS_OF}, 조회 시작 {SAMPLE_START}")
    print(f"  한국  ECOS KOSPI지수 802Y001/D 항목 {KOSPI_ITEM}, 국고채 최종호가수익률 817Y002/D 항목 {KTB_10Y_ITEM}(10년)")
    print(f"  미국  FRED {SP500} '{fred.title(SP500)}'")
    print(f"        FRED {DGS10} '{fred.title(DGS10)}'")
    for p in pairs:
        print(f"  [{p.label}] 공통 영업일 {len(p.days)}일 ({p.days[0]} ~ {p.days[-1]}), "
              f"일간 변화 {len(p.ret_days)}건, AS_OF 대비 지연 {(AS_OF - to_date(p.days[-1])).days}일")
    print(f"  * 마감일이 나라마다 다르다. 한국 쌍의 마지막 관측일은 {kr.days[-1]}, 미국 쌍은 {us.days[-1]}다"
          f"(FRED {DGS10}가 하루 늦다). 쌍마다 따로 {MAX_LAG_DAYS}일 이내인지 검사한다.")
    if us.days[0] > SAMPLE_START.strftime("%Y%m%d"):
        print(f"  * 미국 쌍의 시작({us.days[0]})이 조회 시작({SAMPLE_START})보다 늦은 것은 FRED {SP500}이 "
              f"최근 10년만 보관하기 때문이다. 표본 길이가 나라마다 다르다.")
    print(f"  * 앞 관측과 달력일로 {MAX_GAP_DAYS}일을 넘겨 벌어진 구간은 일간 변화에서 제외한다(연휴를 하루치로 세지 않는다).")
    for p in pairs:
        print(f"    [{p.label}] 제외 {len(p.skipped)}건" +
              (f", 최장 {max(g for _, _, g in p.skipped)}일" if p.skipped else ""))
    print("  * 두 계열의 세션 수가 어긋난 구간도 제외한다(한쪽 시장만 쉰 날이 사이에 끼면 '일간 변화'가 아니다).")
    for p in pairs:
        sides = sorted({side for _, _, side in p.misaligned})
        print(f"    [{p.label}] 제외 {len(p.misaligned)}건" +
              (f", 사이 관측이 있던 쪽 {'/'.join(sides)}, 첫 사례 "
               f"{p.misaligned[0][0]}~{p.misaligned[0][1]}" if p.misaligned else ""))
    print("  * 아래 표의 구간 라벨은 달력 구간이고, 쌍별 실제 관측 범위는 표본 시작·마감일 때문에 다르다.")
    for p in pairs:
        parts = []
        for name, lo, hi in PERIODS:
            idx = in_period(p.ret_days, lo, hi)
            parts.append(f"{name} {p.ret_days[idx[0]]}~{p.ret_days[idx[-1]]}({len(idx)}일)"
                         if idx else f"{name} 관측 없음")
        print(f"    [{p.label}] " + " | ".join(parts))

    # ---------------------------------------------------------------- 2. 부호 규약
    print("\n=== 부호 규약: 왜 상관이 양수여야 헤지인가 ===")
    print("  이 스크립트의 모든 상관은 corr(주가 일간수익률, 금리 일간변화)다. 채권 가격이 아니라 금리다.")
    print("  r > 0 : 주가가 내리는 날 금리도 내린다 = 채권 가격이 올라 손실을 받쳐 준다 = 헤지 작동.")
    print("  r < 0 : 주가가 내리는 날 금리가 오른다 = 채권도 같이 잃는다 = 60/40의 분산효과가 사라진다.")
    print("  금리와 채권 가격의 방향이 반대라 '주가-채권 상관'과 부호가 뒤집힌다. 아래 표는 전부 금리 기준이다.")

    # ---------------------------------------------------------------- 3. 연간 상관
    print(f"\n=== 연간 corr(주가수익률, 금리변화) - 관측 {MIN_YEAR_OBS}일 미만은 표본 부족 ===")
    print(f"  {'연도':<8}{'한국 r':>10}{'n':>7}{'미국 r':>12}{'n':>7}")
    years = range(SAMPLE_START.year, AS_OF.year + 1)
    for year in years:
        cells = []
        for p in pairs:
            idx = in_period(p.ret_days, f"{year}0101", f"{year + 1}0101")
            mark = "*" if idx and year_is_partial(p.ret_days, year) else ""
            cells.append((fmt_corr(corr_or_none(p.eq, p.dy_bp, idx)), f"{len(idx)}{mark}"))
        print(f"  {year:<8}{cells[0][0]:>10}{cells[0][1]:>7}{cells[1][0]:>12}{cells[1][1]:>7}")
    print(f"  * n 뒤의 *는 표본 경계에 잘린 부분 연도다(연초·연말이 {YEAR_EDGE_SLACK_DAYS}일 넘게 비는 해). "
          f"온전한 해와 같은 열에 있지만 관측 수가 다르다.")
    print("  [전체 표본]")
    for p in pairs:
        r = pearson_r(p.eq, p.dy_bp)
        print(f"    {p.label:<24} r={r:+.3f}  (n={len(p.eq)}, {p.ret_days[0]} ~ {p.ret_days[-1]})")

    # ---------------------------------------------------------------- 4. 급락일의 조건부 통계
    print("\n=== 주가 급락일에 채권이 받쳐준 비율 (금리가 내린 날의 비율) ===")
    print("  * 금리가 그대로인 날은 받쳐 주지 않은 쪽으로 센다(채권 다리 손익 0).")
    for th in DROP_THRESHOLDS:
        mark = "  <- 본문 기준" if th == DROP_THRESHOLDS[0] else ""
        print(f"\n  [문턱 {th:.0%} 이하]{mark}")
        print(f"  {'구간':<12}{'한국 급락일':>12}{'채권 이익':>10}{'비율':>9}"
              f"{'미국 급락일':>13}{'채권 이익':>10}{'비율':>9}")
        for name, lo, hi in PERIODS:
            cells = []
            for p in pairs:
                n, k, share = hedge_share(p.eq, p.dy_bp, in_period(p.ret_days, lo, hi), th)
                cells.append((n, k, share))
            print(f"  {name:<12}{cells[0][0]:>12}{cells[0][1]:>10}{fmt_pct(cells[0][2]):>9}"
                  f"{cells[1][0]:>13}{cells[1][1]:>10}{fmt_pct(cells[1][2]):>9}")

    print("\n  [전체 일수 중 '주가 하락 + 금리 상승'(동시 손실) 비율]")
    print(f"  {'구간':<12}{'한국 n':>9}{'동시 손실':>10}{'비율':>9}{'미국 n':>11}{'동시 손실':>10}{'비율':>9}")
    for name, lo, hi in PERIODS:
        cells = []
        for p in pairs:
            idx = in_period(p.ret_days, lo, hi)
            n, share = co_loss_share(p.eq, p.dy_bp, idx)
            cells.append((len(idx), n, share))
        print(f"  {name:<12}{cells[0][0]:>9}{cells[0][1]:>10}{fmt_pct(cells[0][2]):>9}"
              f"{cells[1][0]:>11}{cells[1][1]:>10}{fmt_pct(cells[1][2]):>9}")

    # ---------------------------------------------------------------- 5. 롤링 상관
    print(f"\n=== {ROLL_WINDOW}일 롤링 상관 ===")
    cur_name, cur_lo, _ = PERIODS[-1]
    for p in pairs:
        rc = rolling_corr(p.eq, p.dy_bp, ROLL_WINDOW)
        rc_days = p.ret_days[ROLL_WINDOW - 1:]
        cur_days = [d for d in rc_days if d >= cur_lo]
        cur = [v for d, v in zip(rc_days, rc) if d >= cur_lo]
        lo_d, lo_v = extreme(cur_days, cur, want_max=False)
        hi_d, hi_v = extreme(cur_days, cur, want_max=True)
        neg = sum(1 for v in cur if v < 0.0)
        neg_all = sum(1 for v in rc if v < 0.0)
        print(f"  [{p.label}] 창 {len(rc)}개 ({rc_days[0]} ~ {rc_days[-1]})")
        print(f"    {cur_name}년 {len(cur)}개  최저 {lo_v:+.3f}({lo_d})  최고 {hi_v:+.3f}({hi_d})  "
              f"최근 {cur[-1]:+.3f}({cur_days[-1]})")
        print(f"    {cur_name}년 음수인 날 {neg}일({neg / len(cur):.1%})  |  표본 전체 음수인 날 "
              f"{neg_all}일({neg_all / len(rc):.1%})")

    # ---------------------------------------------------------------- 6. 60/40 근사
    print(f"\n=== 60/40 근사: 주식 {EQUITY_WEIGHT:.0%} + 채권 {BOND_WEIGHT:.0%} × (−듀레이션 × Δ수익률) ===")
    print("  * 채권 다리는 듀레이션 근사다(금리 1bp 상승 = −듀레이션 × 0.01%). 볼록성·캐리·크레딧을 빼놓은 가정이고,")
    print("    실제 채권 포트폴리오·지수와 다르다. 그래서 듀레이션을 6·8·10으로 바꿔 같은 표를 세 번 찍는다.")
    print("  * 동시 손실일 비율은 주가와 금리의 부호만 보므로 듀레이션과 무관하다 - 세 표에서 같은 값이 반복된다.")
    print("  * '주식 sd'는 주식 다리(지수 일간수익률)만의 표준편차다. 채권 가정과 무관하므로 세 표에서 같고,")
    print("    60/40 sd가 나라·구간마다 다른 것이 채권 다리 때문인지 주식 다리 때문인지 여기서 갈린다.")
    for p in pairs:
        print(f"\n  [{p.label}]")
        print(f"  {'듀레이션':<8}{'구간':<12}{'n':>7}{'일간 sd':>9}{'주식 sd':>9}{'동시 손실일':>12}"
              f"{'최악일':>11}{'포트':>9}{'주식':>9}{'채권':>9}")
        for dur in DURATIONS:
            for name, lo, hi in PERIODS:
                idx = in_period(p.ret_days, lo, hi)
                sd = stdev(portfolio_returns(p.eq, p.dy_bp, idx, dur)) * 100.0
                eq_sd = stdev([p.eq[i] for i in idx]) * 100.0
                _, share = co_loss_share(p.eq, p.dy_bp, idx)
                i, port, eqr, bnd = worst_day(p.eq, p.dy_bp, idx, dur)
                print(f"  {dur:<8.0f}{name:<12}{len(idx):>7}{sd:>8.2f}%{eq_sd:>8.2f}%{fmt_pct(share):>12}"
                      f"{p.ret_days[i]:>11}{port:>8.2f}%{eqr:>8.2f}%{bnd:>8.2f}%")
        print(f"    * 위 세 블록의 '동시 손실일'·'주식 sd' 열은 듀레이션 6·8·10에서 완전히 같다"
              f"(각각 부호만, 주식 다리만 보기 때문).")

    # ---------------------------------------------------------------- 7. 최근 궤적
    print(f"\n=== 최근 {RECENT_DAYS}영업일 ===")
    for p in pairs:
        if len(p.ret_days) < RECENT_DAYS:
            raise RuntimeError(
                f"{p.label}: 일간 변화가 {len(p.ret_days)}건뿐이라 최근 {RECENT_DAYS}영업일 표를 만들 수 없다 "
                f"- 조회 구간을 늘려라.")
    for p in pairs:
        print(f"\n  [{p.label}]")
        print(f"  {'일자':<10}{'주가':>11}{'수익률':>9}{'금리':>8}{'변화':>9}"
              f"{'채권(D=' + format(DURATION_BASE, '.0f') + ')':>11}{'60/40':>9}")
        for i in range(len(p.ret_days) - RECENT_DAYS, len(p.ret_days)):
            j = p.days.index(p.ret_days[i])
            bnd = bond_leg(p.dy_bp[i], DURATION_BASE)
            port = (EQUITY_WEIGHT * p.eq[i] * 100.0) + (BOND_WEIGHT * bnd)
            print(f"  {p.ret_days[i]:<10}{p.px[j]:>11.2f}{p.eq[i] * 100:>+8.2f}%{p.yld[j]:>8.2f}"
                  f"{p.dy_bp[i]:>+8.1f}bp{bnd:>+10.2f}%{port:>+8.2f}%")


if __name__ == "__main__":
    main()
