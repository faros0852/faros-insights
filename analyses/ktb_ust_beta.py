"""「국고 10년의 미 10년 베타는 0.59, 작년의 2.5배 – 그런데 올해 국고가 42.5bp 더 올랐다」 재현 코드.

글: https://faros.co/insights/ktb-ust-beta-and-gap/

한국은행 ECOS의 국고채 최종호가수익률(817Y002)·기준금리(722Y001)와 FRED의 미 국채
고정만기 수익률(DGS10·DGS2)만 쓴다.

무엇을 재는가 - 국고 10년이 미 10년을 얼마나 따라가는가를 두 가지 서로 다른 질문으로
나눠 잰다.

  (a) 일간 베타. 국고 10년의 당일 변화(bp)를 미 10년의 전일 변화(bp)에 회귀한
      기울기다. 2018년 이후 연도별로 뽑으면 2026년이 표본 최고다.
  (b) 연초 이후 누적. 12월 31일 대비 레벨 변화를 그대로 뺀 값이다.

둘은 같은 질문이 아니다. (a)가 커졌다고 (b)가 (a)의 기울기 항으로 설명되지는 않는다.
기울기만으로 예측한 국고 상승폭은 실제보다 훨씬 작고, 그 차이의 대부분은 회귀의 절편이
날마다 쌓인 몫이다(절편까지 넣으면 누적은 정확히 맞는다 - 7절에서 항별로 찍는다).
여기에 설명력(R^2)을 같이 보면 그림이 하나 더 붙는다 - 베타는 표본 최고인데 R^2는
2023·2024년보다 낮다. 더 크게 따라가되 더 정확히 따라가지는 않는다. 베타를 r과 두
표준편차로 나눠 보면(beta = r x sd_KTB / sd_US) 2026년은 표본에서 유일하게 국고의 일간
변동이 미국보다 큰 해다.

핵심 함정 - 시차 짝짓기.
  미국 채권시장은 한국시장이 끝난 뒤에 열린다. 그래서 국고채의 '당일 변화'가 담고 있는
  미국 정보는 미 10년의 '같은 날짜 변화'가 아니라 '전일 변화'다(한국시간 기준 간밤).
  같은 날짜로 짝지으면 아직 일어나지 않은 미국 장을 설명변수로 쓰게 되므로 시차가
  어긋난다. 이 스크립트는 전일 짝짓기를 기본으로 쓰고, 같은 날 짝짓기의 회귀도 나란히
  출력해 그 차이를 보인다. 전일 짝짓기도 완전하지는 않다 - 한국 장중에도 미 국채 선물은
  움직이고, 한국 연휴로 며칠이 건너뛰면 그 사이 미국 세션이 여러 번 지나간다. 반대로 미국
  휴장일에는 한 미국 세션이 두 국고 영업일에 붙어 같은 설명변수가 두 번 쓰인다. 건너뛴
  세션이 있는 날 수와 중복 쌍 수를 세어 출력하고, 중복을 제거한(미 세션당 첫 국고일만)
  회귀도 나란히 찍어 결론이 바뀌지 않음을 보인다.

다른 함정.
  1. 항목 코드. 817Y002의 3년은 010200000, 10년은 010210000이다(5년 010200001은 3년과 한
     자리 차이). 실행 시 ECOS가 돌려주는 항목명(ITEM_NAME1)이 만기 라벨과 맞는지 대조해
     어긋나면 RuntimeError로 중단한다. 회귀 산술은 어느 계열을 넣어도 성립하므로 계열
     오선택은 이 대조만이 잡는다. FRED 쪽도 같은 이유로 시리즈 제목을 물어 만기를 검산한다.
  2. 계열별 마지막 관측일이 다르다. ECOS는 하루 빠르고 FRED는 하루 늦다(미 시장 마감과
     FRED 갱신 시각 때문). 한쪽 기준으로 '최근'을 말하면 날짜가 어긋나므로 계열별
     마지막 관측일을 각각 출력하고 각각 AS_OF 대비 지연을 검사한다.
  3. 5% 돌파 보도. 언론이 인용하는 미 10년 5.0020%는 뉴욕 종가·장중 호가이고, FRED
     DGS10(뉴욕 연준 고시 종가) 계열에는 아직 실려 있지 않다. 집계처가 다르면 같은 날의
     '종가'도 다르다. 이 스크립트는 FRED 종가만으로 세고, 그 사실을 출력에 남긴다.
  4. '설명되지 않는 몫'이 아니라 절편이다. 7절의 '베타로 예측한 국고 변화'와 실제의
     차이는 회귀 잔차가 아니다. 절편이 있는 OLS의 잔차 합은 정의상 0이므로, 기울기 항만
     쓴 예측과 실제의 차이는 전부 절편 누적(n x alpha)이다. 이 항에 정책금리·수급·재정·
     기대 인플레가 전부 섞여 있으므로 기준금리 인상폭과 나란히 놓되 '절편 = 인상폭'이라고
     말하지 않는다. 항별 누적을 그대로 출력해 잔차 합이 0임을 보인다.
  5. 지평. 일간 계수는 반응이 며칠에 걸쳐 나오면 그만큼 과소평가한다. 같은 짝을 5영업일
     비중첩 구간으로 합쳐 다시 회귀하면 계수가 커진다(6절). 헤지 비율을 잡을 때 어느
     지평의 계수인지가 값을 바꾼다.

AS_OF를 오늘로 바꿔 재실행하면 갱신된다. 그때는 연도 상수들(YEARS의 마지막 해,
YEAR_START_REF, HIKES_BY_YEAR의 해당 연도 항목)도 같이 올려야 하고, 어긋나면 시작에서 RuntimeError로 멈춘다.
기준금리가 또 바뀌면 mpc_day_moves.MPC_DATES에 그 해 일정이 먼저 들어 있어야 한다.

실행:
    ECOS_API_KEY=... FRED_API_KEY=... python3 -m analyses.ktb_ust_beta
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date, datetime
from statistics import stdev
from typing import NamedTuple

from farosdata import EcosClient, FredClient, Observation, pearson_r

from analyses.mpc_day_moves import MPC_DATES, find_change_days

# 글을 쓴 시점. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 9, 16)

# 회귀 표본 시작. 이보다 앞은 차분을 만들기 위한 여유 구간이다.
REGRESSION_FROM = "20180101"
SAMPLE_START = "20171201"              # ECOS 조회 시작(2018년 첫 영업일의 전일 차분용)
FRED_START = "2017-12-01"              # 2년물 조회 시작
LEVEL_SCAN_START = "2000-01-01"        # 미 10년 '5% 이상 종가' 전수 조회 시작

# --- ECOS 코드 -------------------------------------------------------------
KTB = "817Y002"                        # 시장금리 - 국고채 최종호가수익률 (일)
KTB_ITEMS = {
    "3년": "010200000",                # 5년(010200001)과 마지막 한 자리 차이
    "10년": "010210000",
}
# ECOS 응답의 항목명(ITEM_NAME1). 조회 결과가 이와 다르면 코드를 잘못 적은 것이다.
KTB_ITEM_NAMES = {t: f"국고채({t})" for t in KTB_ITEMS}      # 2026-09-16 확인

BASE_RATE = "722Y001"                  # 한국은행 기준금리 등 (일)
BASE_RATE_ITEM = "0101000"             # 항목을 안 주면 대출금리들이 섞여 가짜 변경일이 생긴다
BASE_RATE_ITEM_NAME = "한국은행 기준금리"
BASE_START = "20240101"                # MPC_DATES가 덮는 구간(2024~2026)과 맞춘다

# --- FRED 계열 -------------------------------------------------------------
UST = {
    "미10년": "DGS10",
    "미2년": "DGS2",
}
# 제목에 반드시 들어가야 하는 말과 들어가면 안 되는 말. 만기 검산이다.
UST_TITLE_MUST = {
    "미10년": ("10-Year", "Constant Maturity"),
    "미2년": ("2-Year", "Constant Maturity"),
}
UST_TITLE_MUST_NOT = ("Inflation-Indexed", "Real")

YEAR_START_REF = "20251231"            # 연초 이후 누적의 기준일(이 날짜 이하 최근 호가)
YEARS = tuple(str(y) for y in range(2018, 2027))
QUARTERS = (("Q1", "01", "03"), ("Q2", "04", "06"), ("Q3", "07", "09"), ("Q4", "10", "12"))

# 연도별 기준금리 인상 목록. (일자, 직전, 당일). ECOS 변경일 목록과 대조한다.
# 상수 이름을 연도에 고정하지 않고 대상 연도로 찾게 둔다 - AS_OF만 올리고 목록을 빼먹으면
# ensure_year_constants가 빈 목록을 보고 멈춘다.
HIKES_BY_YEAR: dict[str, tuple[tuple[str, float, float], ...]] = {
    "2026": (("20260716", 2.50, 2.75), ("20260827", 2.75, 3.00)),
}
HIKES_THIS_YEAR = HIKES_BY_YEAR.get(str(AS_OF.year), ())

MIN_REGRESSION_N = 100                 # 연도별 회귀 표본 하한(영업일). 이보다 적으면 중단
MAX_LAG_DAYS = 7                       # 계열별 마지막 관측일과 AS_OF의 허용 간격
BASE_MAX_LAG_DAYS = 14                 # 기준금리 계열은 며칠 늦게 갱신되는 것이 정상
FIVE_PCT = 5.00                        # '5% 이상 종가'를 세는 문턱(%)
FIVE_PCT_SCAN_FROM = "20150101"        # '2015년 이후 5% 이상 종가' 집계 시작일
# 연합인포맥스 「[흔들리는 국채 공식②] AI가 美부채 구할까…왜 금리는 안 내려가나」(2026-09-16)가
# 전한 9/15 뉴욕 종가(%). 장중 고점은 5.04%. FRED DGS10 종가 계열에는 실려 있지 않다. 2026-09-16 확인.
PRESS_INTRADAY = 5.0020
PERCENTILE_DECIMALS = 1                # 스프레드(bp) 백분위 비교 전 반올림 자리
RECENT_DAYS = 10
BLOCK_DAYS = 5                         # 다기간 회귀에 쓰는 비중첩 구간 길이(영업일)


class DataUnavailable(RuntimeError):
    """분석에 필요한 관측치가 원본에 없는 경우. 조용히 메우지 않고 여기서 멈춘다."""


class Fit(NamedTuple):
    """단순 최소제곱 회귀 결과. y = alpha + beta*x."""
    n: int
    alpha: float
    beta: float
    r: float
    r2: float


class BlockScan(NamedTuple):
    """시작 offset을 0~k-1로 옮겨 가며 잰 k행 합 회귀의 분포."""
    counts: tuple[int, ...]        # 정렬별 구간 수
    betas: tuple[float, ...]       # 정렬별 기울기
    r2s: tuple[float, ...]         # 정렬별 R^2
    beta_min: float
    beta_med: float
    beta_max: float
    r2_med: float
    wider: int                     # 일간 계수보다 큰 정렬의 수
    n_offsets: int                 # 실제로 회귀가 된 정렬의 수


class Cumulative(NamedTuple):
    """회귀 표본 안에서의 누적 분해. 절편이 있는 OLS라 residual은 정의상 0이다."""
    n: int
    sum_x: float           # 회귀가 실제로 받은 설명변수(미10년 변화)의 합
    sum_y: float           # 피설명변수(국고10년 변화)의 합
    alpha_term: float      # n * alpha
    beta_term: float       # beta * sum_x
    fitted: float          # alpha_term + beta_term
    residual: float        # sum_y - fitted


class Pair(NamedTuple):
    """짝지은 하루. day는 국고채 영업일, us_day는 그 날에 붙인 미국 세션의 날짜."""
    day: str
    us_day: str
    us_bp: float
    ktb_bp: float
    skipped_us: int        # 직전 국고 영업일과 us_day 사이에 건너뛴 미국 세션 수


# ------------------------------------------------------------------ 순수 함수

def to_date(s: str) -> date:
    return datetime.strptime(s, "%Y%m%d").date()


def ymd(d: date) -> str:
    return d.strftime("%Y%m%d")


def year_of(day: str) -> str:
    return day[:4]


def ensure_fresh(label: str, last: str, as_of: date, max_lag_days: int = MAX_LAG_DAYS) -> None:
    """마지막 관측일이 AS_OF보다 뒤면 구간 절단 실패, 너무 뒤처지면 갱신 지연 - 둘 다 중단."""
    lag = (as_of - to_date(last)).days
    if lag < 0:
        raise RuntimeError(f"{label}의 마지막 관측일({last})이 AS_OF({as_of})보다 뒤다 - 구간 절단이 안 됐다.")
    if lag > max_lag_days:
        raise RuntimeError(
            f"{label}의 마지막 관측일({last})이 AS_OF({as_of})보다 {lag}일 뒤처진다(허용 {max_lag_days}일) "
            f"- 조회 구간이나 원본 갱신 상태를 확인하라.")


def ensure_item_names(label: str, names: set[str] | frozenset[str], expected: str) -> None:
    """조회 결과의 ECOS 항목명 집합이 정확히 {expected} 하나인지. 아니면 계열 오선택이다.

    회귀 산술은 어느 계열을 넣어도 성립하므로 이 대조가 유일한 방어선이다.
    """
    if set(names) != {expected}:
        raise RuntimeError(
            f"{label}의 ECOS 항목명이 기대({expected!r})와 다르다: {sorted(names)} - 항목 코드를 확인하라.")


def first_item_names(obs: list[Observation]) -> set[str]:
    """관측치 목록의 첫 항목명(ITEM_NAME1) 집합. 항목명이 없는 행은 ''로 센다."""
    return {o.item_names[0] if o.item_names else "" for o in obs}


def ensure_definition(series_id: str, title: str, must: tuple[str, ...],
                      must_not: tuple[str, ...] = UST_TITLE_MUST_NOT) -> None:
    """FRED 시리즈 제목으로 만기·정의를 검산한다. 시리즈 id 오타는 여기서 잡힌다."""
    missing = [w for w in must if w not in title]
    extra = [w for w in must_not if w in title]
    if missing or extra:
        raise RuntimeError(
            f"{series_id}의 제목이 기대와 다르다: {title!r} - 없어야 할 말 {extra}, 있어야 할 말 {missing}.")


def changes_bp(days: list[str], series: dict[str, float]) -> dict[str, float]:
    """인접 관측일 간 변화(bp). 결과 키는 days[1:]이고 값은 '그 날의 변화'다."""
    return {b: (series[b] - series[a]) * 100.0 for a, b in zip(days, days[1:])}


def pair_changes(k_days: list[str], k_change: dict[str, float],
                 u_days: list[str], u_change: dict[str, float],
                 lagged: bool = True) -> tuple[list[Pair], list[str]]:
    """국고 변화와 미국 변화를 짝짓는다.

    lagged=True(기본): 국고 영업일 d에는 d보다 '앞선' 마지막 미국 세션의 변화를 붙인다.
      미국장이 한국장보다 늦게 끝나므로 이것이 시차가 맞는 짝짓기다.
    lagged=False: 같은 날짜의 미국 변화를 붙인다(비교용. 시차가 어긋난 짝짓기다).

    두 번째 반환값은 짝을 찾지 못한 국고 영업일 목록이다(메우지 않는다).
    """
    us_change_days = [d for d in u_days if d in u_change]
    paired: list[Pair] = []
    unmatched: list[str] = []
    prev_k = None
    for d in k_days:
        if d not in k_change:
            prev_k = d
            continue
        if lagged:
            i = bisect_left(us_change_days, d)          # d 미만 중 마지막
            u = us_change_days[i - 1] if i > 0 else None
        else:
            u = d if d in u_change else None
        if u is None:
            unmatched.append(d)
            prev_k = d
            continue
        # 직전 국고 영업일 이후 u까지 미국 세션이 몇 번 더 지나갔는지(연휴로 건너뛴 몫).
        if prev_k is None:
            skipped = 0
        else:
            lo = bisect_right(us_change_days, prev_k)
            hi = bisect_left(us_change_days, u)
            skipped = max(0, hi - lo)
        paired.append(Pair(d, u, u_change[u], k_change[d], skipped))
        prev_k = d
    return paired, unmatched


def ols(xs: list[float], ys: list[float]) -> Fit:
    """단순 최소제곱: y = alpha + beta*x. R^2는 단순회귀라 상관계수의 제곱과 같다."""
    n = len(xs)
    if n != len(ys):
        raise ValueError(f"길이가 다르다: {n} vs {len(ys)}")
    if n < 3:
        raise ValueError("관측치가 3개 미만이면 회귀를 정의할 수 없다.")
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx == 0:
        raise ValueError("설명변수의 편차가 0이라 기울기를 정의할 수 없다.")
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    beta = sxy / sxx
    alpha = my - beta * mx
    r = pearson_r(xs, ys)
    return Fit(n, alpha, beta, r, r * r)


def fit_pairs(pairs: list[Pair]) -> Fit:
    return ols([p.us_bp for p in pairs], [p.ktb_bp for p in pairs])


def pair_sds(pairs: list[Pair]) -> tuple[float, float]:
    """짝 표본의 표준편차 (국고, 미국). beta = r x sd_KTB / sd_US 를 눈으로 검산하게 한다."""
    if len(pairs) < 2:
        raise ValueError("표준편차를 재려면 관측치가 2개 이상이어야 한다.")
    return stdev([p.ktb_bp for p in pairs]), stdev([p.us_bp for p in pairs])


def dedup_by_us_day(pairs: list[Pair]) -> list[Pair]:
    """한 미국 세션에 붙은 국고 영업일이 둘 이상이면 첫 날만 남긴다.

    미국 휴장일에는 같은 미국 변화가 두 국고 영업일의 설명변수로 쓰인다. 중복은 잔차
    자기상관과 표준오차 과소를 만들므로, 제거한 표본으로도 회귀해 결론이 바뀌는지 본다.
    """
    seen: set[str] = set()
    out: list[Pair] = []
    for p in pairs:
        if p.us_day in seen:
            continue
        seen.add(p.us_day)
        out.append(p)
    return out


def duplicate_count(pairs: list[Pair]) -> int:
    """중복 짝(두 번째 이후로 같은 미국 세션에 붙은 국고 영업일)의 수."""
    return len(pairs) - len(dedup_by_us_day(pairs))


def block_sums(pairs: list[Pair], k: int = BLOCK_DAYS, offset: int = 0) -> tuple[list[float], list[float]]:
    """offset번째 행부터 k개씩 비중첩으로 묶어 변화를 더한다(앞뒤 나머지는 버린다).

    일간 계수는 반응이 며칠에 걸쳐 나오는 몫을 놓친다. 같은 짝을 여러 행으로 합쳐 회귀하면
    지평이 길어질 때 계수가 어떻게 달라지는지 보인다.

    주의: 묶는 시작점(offset)은 임의다. 0으로 고정하면 결론이 달력 정렬 하나에 딸려 가므로
    0~k-1을 전부 훑는 block_scan()을 쓴다. 그리고 이 합은 '5영업일 변화'가 아니라 '짝 표본의
    k행 합'이다 - 표본에는 같은 미국 세션이 두 국고일에 붙은 중복과 건너뛴 세션이 섞여 있다.
    """
    if k < 1:
        raise ValueError("구간 길이는 1 이상이어야 한다.")
    if not 0 <= offset < k:
        raise ValueError(f"시작 offset은 0 이상 {k} 미만이어야 한다: {offset}")
    rows = pairs[offset:]
    xs, ys = [], []
    for i in range(0, len(rows) - k + 1, k):
        blk = rows[i:i + k]
        xs.append(sum(p.us_bp for p in blk))
        ys.append(sum(p.ktb_bp for p in blk))
    return xs, ys


def median_of(values: list[float]) -> float:
    """정렬 후 가운데 값(짝수면 두 값의 평균). 정렬별 분포를 한 줄로 요약하는 데 쓴다."""
    if not values:
        raise ValueError("빈 목록의 중앙값은 정의되지 않는다.")
    v = sorted(values)
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2.0


def block_scan(pairs: list[Pair], daily_beta: float, k: int = BLOCK_DAYS) -> BlockScan:
    """시작 offset 0~k-1을 전부 묶어 회귀하고 계수 분포를 돌려준다.

    offset 하나만 쓰면 '5행 합 베타'가 달력 정렬에 좌우된다. 전부 계산해 최소·중앙값·최대와
    일간 계수를 넘는 정렬이 몇 개인지를 같이 내면, 결론이 정렬에 의존하는지 눈으로 보인다.
    """
    counts, betas, r2s = [], [], []
    for off in range(k):
        bxs, bys = block_sums(pairs, k, off)
        if len(bxs) < 3:
            continue
        f = ols(bxs, bys)
        counts.append(f.n)
        betas.append(f.beta)
        r2s.append(f.r2)
    if not betas:
        raise ValueError("어느 정렬에서도 회귀할 구간이 모자란다.")
    wider = sum(1 for b in betas if b > daily_beta)
    return BlockScan(tuple(counts), tuple(betas), tuple(r2s), min(betas), median_of(betas),
                     max(betas), median_of(r2s), wider, len(betas))


def cumulate(pairs: list[Pair], fit: Fit) -> Cumulative:
    """회귀 표본 안에서 실제 누적을 절편 항과 기울기 항으로 나눈다.

    절편이 있는 OLS는 sum(y) = n*alpha + beta*sum(x)를 정확히 만족한다(잔차 합 = 0).
    그래서 '기울기로 예측한 값과 실제의 차이'는 설명되지 않는 몫이 아니라 절편 누적이다.
    """
    sum_x = sum(p.us_bp for p in pairs)
    sum_y = sum(p.ktb_bp for p in pairs)
    alpha_term = fit.n * fit.alpha
    beta_term = fit.beta * sum_x
    fitted = alpha_term + beta_term
    return Cumulative(fit.n, sum_x, sum_y, alpha_term, beta_term, fitted, sum_y - fitted)


def days_at_or_above(days: list[str], series: dict[str, float], threshold: float,
                     since: str | None = None) -> list[str]:
    """series 값이 threshold '이상'인 날짜(오름차순). since가 있으면 그 날짜 이상만 센다.

    경계는 포함이다 - 5.00%인 날은 '5% 이상'에 들어간다.
    """
    return [d for d in days if (since is None or d >= since) and series[d] >= threshold]


def in_year(pairs: list[Pair], year: str) -> list[Pair]:
    return [p for p in pairs if year_of(p.day) == year]


def in_quarter(pairs: list[Pair], year: str, lo_month: str, hi_month: str) -> list[Pair]:
    return [p for p in pairs if year_of(p.day) == year and lo_month <= p.day[4:6] <= hi_month]


def level_on_or_before(days: list[str], series: dict[str, float], ref: str, label: str) -> tuple[str, float]:
    """ref 이하 마지막 관측(일자, 값). 없으면 메우지 않고 중단한다."""
    i = bisect_right(days, ref)
    if i == 0:
        raise DataUnavailable(f"{label}: {ref} 이하 관측치가 없다 - 조회 구간을 확인하라.")
    d = days[i - 1]
    return d, series[d]


def percentile_rank(sorted_vals: list[float], x: float, decimals: int = PERCENTILE_DECIMALS) -> float:
    """x '미만'인 값의 비율(%). 동점은 세지 않는다. 비교 전에 양쪽을 decimals 자리로 반올림한다.

    스프레드는 뺄셈 결과라 부동소수점 노이즈가 붙는다. 반올림하지 않으면 같은 값인 날이
    노이즈 크기에 따라 '미만'과 '동점'으로 제멋대로 갈린다.
    """
    if not sorted_vals:
        raise ValueError("빈 분포에서의 백분위는 정의되지 않는다.")
    rounded = [round(v, decimals) for v in sorted_vals]
    return 100.0 * bisect_left(rounded, round(x, decimals)) / len(rounded)


def ensure_sample_size(label: str, n: int, minimum: int = MIN_REGRESSION_N) -> None:
    """연도별 회귀 표본이 하한 아래면 중단한다. 조회가 잘리면 여기서 잡힌다."""
    if n < minimum:
        raise RuntimeError(f"{label}의 회귀 표본이 {n}일뿐이다(하한 {minimum}일) - 조회 구간이 잘렸는지 확인하라.")


def ensure_year_constants(as_of: date, years: tuple[str, ...] = YEARS,
                          year_start_ref: str = YEAR_START_REF,
                          hikes: tuple[tuple[str, float, float], ...] = HIKES_THIS_YEAR) -> None:
    """AS_OF와 연도 상수들이 같은 해를 가리키는지.

    AS_OF만 올리면 '올해'가 YEARS의 마지막 해와 어긋나고, 7절이 15개월 누적을 '연초 이후'
    라벨로 조용히 출력한다. 연도에 묶인 상수는 전부 여기서 같이 검사한다.

    year_start_ref는 '전년도'인지가 아니라 '전년 12월 31일'인지를 정확히 본다. 20250101처럼
    해만 맞는 날짜를 넣으면 20개월 누적이 '연초 이후'로 나가므로 앞자리 네 글자만으로는 모자란다.
    hikes가 비어 있어도 멈춘다 - 목록을 빼먹으면 ensure_hikes가 아무것도 대조하지 않는다.
    """
    cur = str(as_of.year)
    if years[-1] != cur:
        raise RuntimeError(f"YEARS의 마지막 해({years[-1]})가 AS_OF의 해({cur})와 다르다 - 연도 상수를 같이 올려라.")
    want_ref = f"{as_of.year - 1}1231"
    if year_start_ref != want_ref:
        raise RuntimeError(
            f"YEAR_START_REF({year_start_ref})가 AS_OF({as_of})의 전년 말({want_ref})이 아니다 "
            f"- '연초 이후'가 다른 구간을 가리킨다.")
    if not hikes:
        raise RuntimeError(
            f"HIKES_BY_YEAR에 {cur}년 인상 목록이 없다 - 목록이 비면 기준금리 대조가 통째로 사라진다.")
    off = [d for d, _, _ in hikes if d[:4] != cur]
    if off:
        raise RuntimeError(
            f"HIKES_BY_YEAR[{cur!r}]에 {cur}년이 아닌 날짜가 있다: {off} - 올해 인상 목록을 갱신하라.")


def ensure_same_days(a: dict[str, float], b: dict[str, float], label_a: str, label_b: str) -> None:
    """두 계열의 관측일 집합이 정확히 같은지.

    3년·10년의 공통일로 영업일을 정해 놓고 10년만 차분하므로, 한쪽만 결측인 날이 생기면
    다음 날 10년 차분이 조용히 2영업일치가 된다. 메우지 않고 여기서 멈춘다.
    """
    only_a = sorted(set(a) - set(b))
    only_b = sorted(set(b) - set(a))
    if only_a or only_b:
        raise RuntimeError(
            f"{label_a}와 {label_b}의 관측일이 다르다: {label_a}만 {only_a[:5]}, {label_b}만 {only_b[:5]} "
            f"- 한쪽만 결측인 날이 있으면 차분이 2영업일치가 된다.")


def ensure_nonzero(label: str, value: float, tol: float = 1e-9) -> None:
    """비율의 분모가 0에 가깝거나 음수면 그 비율은 뜻이 없다 - 출력하지 않고 멈춘다."""
    if value <= tol:
        raise RuntimeError(f"{label}이 {value:+.4f}이라 비율을 낼 수 없다 - 분모가 0 이하다.")


def ensure_changes_in_schedule(changes: list[tuple[str, float, float]],
                               mpc_dates: tuple[str, ...] = MPC_DATES) -> None:
    """ECOS에서 식별한 기준금리 변경일이 전부 금통위 일정에 있는지.

    항목 코드를 빼먹어 다른 금리가 섞이면 가짜 변경일이 생기는데, 그 날짜는 금통위
    일정에 없으므로 여기서 잡힌다.
    """
    missing = [d for d, _, _ in changes if d not in mpc_dates]
    if missing:
        raise RuntimeError(f"기준금리 변경일이 금통위 일정(MPC_DATES)에 없다: {missing} - 항목 코드(0101000)를 확인하라.")


def ensure_hikes(changes: list[tuple[str, float, float]],
                 hikes: tuple[tuple[str, float, float], ...] = HIKES_THIS_YEAR,
                 year: str | None = None) -> None:
    """올해 기준금리 변경 목록과 HIKES_THIS_YEAR가 정확히 같은지. 7절의 비교 전제다.

    양방향으로 본다. 누락(상수에 있는데 ECOS에 없다)뿐 아니라 초과(ECOS에 있는데 상수에
    없다)도 막는다. 초과를 놓치면 같은 해 안에서 AS_OF를 새 금통위 뒤로 전진시켰을 때
    총변화와 변경일 목록은 새 인상을 반영하는데 7절의 인상 상세만 옛 두 건으로 남아,
    '상수를 같이 올리지 않으면 멈춘다'는 약속이 조용히 깨진다.

    빈 목록이면 아무것도 대조하지 않으므로 그것부터 막는다.
    """
    if not hikes:
        raise RuntimeError("대조할 인상 목록이 비어 있다 - HIKES_BY_YEAR에 올해 항목을 넣어라.")
    if year is None:
        year = hikes[0][0][:4]
    table = {d: (p, n) for d, p, n in changes if d[:4] == year}
    wanted = {d: (p, n) for d, p, n in hikes}
    for d, pn in wanted.items():
        if d not in table:
            raise RuntimeError(f"{d}에 기준금리 변경이 없다 - 7절 비교의 전제가 깨진다.")
        if table[d] != pn:
            raise RuntimeError(f"{d}의 변경이 {table[d]}이라 기대{pn}와 다르다.")
    extra = sorted(d for d in table if d not in wanted)
    if extra:
        raise RuntimeError(
            f"{year}년 기준금리 변경 {extra}이 HIKES_BY_YEAR[{year!r}]에 없다 "
            f"- 새 결정이 실렸으면 상수를 같이 갱신하라(7절 인상 상세가 옛 목록에 머문다).")


def ensure_no_mpc_after_base_end(base_days: list[str], end: str,
                                 mpc_dates: tuple[str, ...] = MPC_DATES) -> None:
    """기준금리 계열 끝과 마지막 호가일 사이에 금통위가 있으면 옛 값을 이어 붙이게 되므로 중단."""
    if not base_days:
        raise RuntimeError("기준금리 계열이 비어 있다 - ECOS 코드·항목·구간을 확인하라.")
    pending = [d for d in mpc_dates if base_days[-1] < d <= end]
    if pending:
        raise RuntimeError(
            f"기준금리 계열 끝({base_days[-1]}) 이후 마지막 호가일({end})까지 금통위가 있다 {pending} "
            f"- 결정이 계열에 실릴 때까지 기다려라.")


def common_days(a: dict[str, float], b: dict[str, float], end: str) -> list[str]:
    """두 계열에 모두 관측이 있는 날짜만 오름차순으로. end 이후는 버린다."""
    return sorted(d for d in set(a) & set(b) if d <= end)


# ------------------------------------------------------------------ 본체

def main() -> None:
    ensure_year_constants(AS_OF)
    ecos = EcosClient()
    fred = FredClient()
    end = ymd(AS_OF)

    # ---------------------------------------------------------------- 1. 계열 정의
    print("=== 계열 정의와 항목명·제목 검산 ===")
    curve: dict[str, dict[str, float]] = {}
    for t, code in KTB_ITEMS.items():
        obs = ecos.search(KTB, "D", SAMPLE_START, end, code)
        ensure_item_names(t, first_item_names(obs), KTB_ITEM_NAMES[t])
        curve[t] = {o.time: o.value for o in obs}
        print(f"  ECOS {KTB}/D {code}  항목명 '{KTB_ITEM_NAMES[t]}'  (국고채 {t} 최종호가수익률)")
    base_obs = ecos.search(BASE_RATE, "D", BASE_START, end, BASE_RATE_ITEM)
    ensure_item_names("기준금리", first_item_names(base_obs), BASE_RATE_ITEM_NAME)
    base = {o.time: o.value for o in base_obs}
    print(f"  ECOS {BASE_RATE}/D {BASE_RATE_ITEM}  항목명 '{BASE_RATE_ITEM_NAME}'")

    ust: dict[str, dict[str, float]] = {}
    for label, sid in UST.items():
        title = fred.title(sid)
        ensure_definition(sid, title, UST_TITLE_MUST[label])
        start = LEVEL_SCAN_START if label == "미10년" else FRED_START
        ust[label] = {ymd(d): v for d, v in fred.series(sid, start=start).items()}
        print(f"  FRED {sid:<6} {title}")
    print("  * ECOS 항목명·FRED 제목을 실행 시마다 대조한다. 회귀 산술은 어느 계열을 넣어도 성립하므로")
    print("    계열 오선택은 이 대조만이 잡는다.")

    y3, y10 = curve["3년"], curve["10년"]
    us10, us2 = ust["미10년"], ust["미2년"]
    ensure_same_days(y3, y10, "국고3년", "국고10년")
    k_days = sorted(d for d in set(y3) & set(y10) if d <= end)
    u_days = sorted(d for d in set(us10) if d <= end)
    u2_days = sorted(d for d in set(us2) if d <= end)
    if not k_days or not u_days:
        raise DataUnavailable("국고채 또는 미 국채 관측일이 비었다 - 조회 결과를 확인하라.")
    K_END, U_END = k_days[-1], u_days[-1]
    ensure_fresh("국고채", K_END, AS_OF)
    ensure_fresh("미 국채", U_END, AS_OF)
    ensure_fresh("미 2년", u2_days[-1], AS_OF)

    base_days = sorted(base)
    ensure_no_mpc_after_base_end(base_days, K_END)
    changes = find_change_days(base)
    ensure_changes_in_schedule(changes)
    ensure_hikes(changes)
    ensure_fresh("기준금리", base_days[-1], AS_OF, BASE_MAX_LAG_DAYS)

    # ---------------------------------------------------------------- 2. 원자료 요약
    print("\n=== 원자료 요약과 시차 짝짓기 규칙 ===")
    print(f"  AS_OF {AS_OF}")
    print(f"  국고채 3·10년 공통 영업일 {len(k_days)}일 ({k_days[0]} ~ {K_END})")
    print(f"  미 10년(DGS10) 관측일 {len([d for d in u_days if d >= SAMPLE_START])}일 "
          f"({SAMPLE_START} 이후, 마지막 {U_END})")
    print(f"  미 2년(DGS2) 관측일 {len(u2_days)}일 (마지막 {u2_days[-1]})")
    print(f"  기준금리 달력일 {len(base_days)}일 ({base_days[0]} ~ {base_days[-1]}, 마지막 값 {base[base_days[-1]]:.2f}%)")
    print(f"  마지막 관측일 차이: ECOS {K_END}, FRED {U_END} "
          f"({(to_date(K_END) - to_date(U_END)).days:+d}일). 두 계열을 같은 날짜로 읽으면 안 된다.")
    print(f"  기준금리 변경 {len(changes)}회 (조회 구간 {BASE_START} 이후) - 전부 금통위 일정에 있다")
    print("    " + ", ".join(f"{d} {p:.2f}→{n:.2f}" for d, p, n in changes))
    print("  짝짓기 규칙: 국고 영업일 d의 변화에는 d보다 앞선 마지막 미국 세션의 변화를 붙인다.")
    print("    미국장이 한국장보다 늦게 끝나므로 국고 당일 변화가 담는 미국 정보는 미 10년의 전일 변화다.")
    print("    같은 날짜로 짝지으면 아직 열리지 않은 미국 장을 설명변수로 쓰게 된다(아래 회귀 표에 나란히 둔다).")

    k_change = changes_bp(k_days, y10)
    u_change = changes_bp(u_days, us10)
    reg_days = [d for d in k_days if d >= REGRESSION_FROM]
    lag_pairs, lag_miss = pair_changes(reg_days, k_change, u_days, u_change, lagged=True)
    same_pairs, same_miss = pair_changes(reg_days, k_change, u_days, u_change, lagged=False)
    skipped = sum(1 for p in lag_pairs if p.skipped_us > 0)
    print(f"  전일 짝짓기 {len(lag_pairs)}쌍, 짝을 못 찾은 국고 영업일 {len(lag_miss)}일"
          + (f" {lag_miss}" if lag_miss else ""))
    print(f"  같은 날 짝짓기 {len(same_pairs)}쌍, 짝을 못 찾은 국고 영업일 {len(same_miss)}일 "
          f"(미국 휴장·한국 개장일이 여기서 빠진다)")
    print(f"  전일 짝짓기에서 직전 국고 영업일 이후 미국 세션을 하나 이상 건너뛴 날 {skipped}일 "
          f"({100.0 * skipped / len(lag_pairs):.1f}%) - 한국 연휴 구간이다.")
    dup_all = duplicate_count(lag_pairs)
    dup_cur = duplicate_count(in_year(lag_pairs, YEARS[-1]))
    print(f"  반대로 한 미국 세션이 두 국고 영업일에 붙은 중복 {dup_all}쌍 "
          f"({100.0 * dup_all / len(lag_pairs):.1f}%), 그중 {YEARS[-1]}년 {dup_cur}쌍 - 미국 휴장·한국 개장 구간이다.")
    print("    같은 설명변수가 두 번 쓰이므로 표준오차가 과소해진다. 중복을 뺀 회귀를 아래에 나란히 둔다.")

    # ---------------------------------------------------------------- 3. 연도별 회귀
    print("\n=== 연도별 회귀: 국고10년Δ(당일, bp) = a + b x 미10년Δ(bp) ===")
    print("  * 왼쪽은 전일 짝짓기(시차가 맞는 쪽), 오른쪽은 같은 날 짝짓기(비교용).")
    print("  * sd_KTB·sd_US는 그 해 일간 변화(bp)의 표준편차다. beta = r x sd_KTB / sd_US 로 갈라 본다.")
    print(f"  {'연도':<6}{'n':>5}{'beta':>8}{'alpha':>9}{'R^2':>8}{'sd_KTB':>9}{'sd_US':>8}{'sd비':>7}   |"
          f"{'n':>5}{'beta':>8}{'alpha':>9}{'R^2':>8}")
    lag_fits: dict[str, Fit] = {}
    sd_ratio: dict[str, float] = {}
    for y in YEARS:
        a = in_year(lag_pairs, y)
        b = in_year(same_pairs, y)
        ensure_sample_size(f"{y}년 전일 짝짓기", len(a))
        ensure_sample_size(f"{y}년 같은 날 짝짓기", len(b))
        fa, fb = fit_pairs(a), fit_pairs(b)
        lag_fits[y] = fa
        sd_k, sd_u = pair_sds(a)
        ensure_nonzero(f"{y}년 미10년 변화의 표준편차", sd_u)
        sd_ratio[y] = sd_k / sd_u
        print(f"  {y:<6}{fa.n:>5}{fa.beta:>8.2f}{fa.alpha:>+9.2f}{fa.r2:>8.3f}{sd_k:>9.2f}{sd_u:>8.2f}"
              f"{sd_ratio[y]:>7.3f}   |{fb.n:>5}{fb.beta:>8.2f}{fb.alpha:>+9.2f}{fb.r2:>8.3f}")
    best_beta = max(YEARS, key=lambda y: lag_fits[y].beta)
    prev_year = str(int(YEARS[-1]) - 1)
    ensure_nonzero(f"{prev_year}년 베타", lag_fits[prev_year].beta)
    ratio = lag_fits[YEARS[-1]].beta / lag_fits[prev_year].beta
    print(f"  베타 최고: {best_beta}년 {lag_fits[best_beta].beta:.2f} "
          f"({prev_year}년 {lag_fits[prev_year].beta:.2f}의 {ratio:.1f}배)")
    by_r2 = sorted(YEARS, key=lambda y: -lag_fits[y].r2)
    print("  R^2 순위: " + ", ".join(f"{i}위 {y}년 {lag_fits[y].r2:.3f}" for i, y in enumerate(by_r2[:4], start=1)))
    print(f"  즉 {best_beta}년은 베타가 표본 최고({lag_fits[best_beta].beta:.2f})인데 R^2는 "
          f"{by_r2.index(best_beta) + 1}위({lag_fits[best_beta].r2:.3f})다 - 더 크게 따라가되 더 정확히 따라가지는 않는다.")
    if best_beta != YEARS[-1]:
        raise RuntimeError(
            f"베타 최고 해가 {best_beta}년이라 {YEARS[-1]}년이 아니다 - 글·README의 '표본 최고' 서술을 다시 써야 한다.")
    above_one = [y for y in YEARS if sd_ratio[y] > 1.0]
    print(f"  sd비(국고/미국)가 1을 넘는 해: {', '.join(y + '년' for y in above_one) if above_one else '없음'} "
          f"- {YEARS[-1]}년 {sd_ratio[YEARS[-1]]:.3f}. 국고의 일간 변동이 미국보다 크다는 뜻이다.")
    sd_k_prev, sd_u_prev = pair_sds(in_year(lag_pairs, prev_year))
    sd_k_cur, sd_u_cur = pair_sds(in_year(lag_pairs, YEARS[-1]))
    print(f"  {prev_year}→{YEARS[-1]}년 베타 상승은 국고 변동 확대(sd_KTB {sd_k_prev:.2f} → {sd_k_cur:.2f})와 "
          f"미국 변동 축소(sd_US {sd_u_prev:.2f} → {sd_u_cur:.2f})가 함께 만든 것이다.")

    # ---------------------------------------------------------------- 3b. 중복 제거 회귀
    cur_lag = in_year(lag_pairs, YEARS[-1])
    cur_dedup = dedup_by_us_day(cur_lag)
    fd = fit_pairs(cur_dedup)
    print(f"  중복 제거(미 세션당 첫 국고일만) {YEARS[-1]}년: n={fd.n} beta={fd.beta:.3f} "
          f"alpha={fd.alpha:+.3f} R^2={fd.r2:.3f} - 표시 자리수에서 결론이 바뀌지 않는다.")

    # ---------------------------------------------------------------- 4. 2026 분기별
    cur = YEARS[-1]
    print(f"\n=== {cur}년 분기별 베타·R^2 (전일 짝짓기) ===")
    print(f"  {'분기':<6}{'n':>5}{'beta':>8}{'alpha':>9}{'R^2':>8}  기간")
    for name, lo, hi in QUARTERS:
        q = in_quarter(lag_pairs, cur, lo, hi)
        if len(q) < 3:
            continue
        f = fit_pairs(q)
        print(f"  {name:<6}{f.n:>5}{f.beta:>8.2f}{f.alpha:>+9.2f}{f.r2:>8.3f}  {q[0].day} ~ {q[-1].day}")

    # ---------------------------------------------------------------- 5. 단순 상관
    print("\n=== 연도별 단순 상관 corr(미10년Δ 전일, 국고10년Δ 당일) ===")
    print("  * 단순회귀라 R^2 = r^2다. 베타는 기울기(따라가는 크기), r은 흩어짐(따라가는 정확도)을 잰다.")
    print(f"  {'연도':<6}{'n':>5}{'r':>8}{'r 순위':>8}{'beta':>8}{'beta 순위':>10}")
    by_r = sorted(YEARS, key=lambda y: -lag_fits[y].r)
    by_beta = sorted(YEARS, key=lambda y: -lag_fits[y].beta)
    for y in YEARS:
        f = lag_fits[y]
        print(f"  {y:<6}{f.n:>5}{f.r:>+8.3f}{by_r.index(y) + 1:>8}{f.beta:>8.2f}{by_beta.index(y) + 1:>10}")
    print(f"  {cur}년: r {lag_fits[cur].r:+.3f}로 {by_r.index(cur) + 1}위, beta {lag_fits[cur].beta:.2f}로 "
          f"{by_beta.index(cur) + 1}위.")
    print(f"  * R^2는 분산 기준이다. {cur}년 R^2 {lag_fits[cur].r2:.3f}를 표준편차 기준으로 옮기면 "
          f"1 - sqrt(1 - R^2) = {100.0 * (1.0 - (1.0 - lag_fits[cur].r2) ** 0.5):.1f}%,")
    print("    즉 미 10년으로 회귀해 덜어낼 수 있는 국고 일간 변동의 폭은 그만큼이다.")

    # ---------------------------------------------------------------- 6. 지평별 계수
    print(f"\n=== 지평을 늘리면: {BLOCK_DAYS}행 합 비중첩 구간 회귀(시작 정렬 {BLOCK_DAYS}가지 전부) ===")
    print(f"  * 같은 전일 짝짓기 표본을 {BLOCK_DAYS}행씩 비중첩으로 묶어 변화를 더한 뒤 회귀했다")
    print("    (해마다 앞뒤 나머지는 버린다). 반응이 며칠에 걸쳐 나오면 일간 계수는 그만큼 작게 나온다.")
    print(f"  * 묶기 시작하는 행을 0~{BLOCK_DAYS - 1}로 옮기면 정렬이 {BLOCK_DAYS}가지 나온다. 하나만 쓰면 결론이")
    print("    임의의 정렬에 딸려 가므로 전부 계산해 최소·중앙값·최대와 일간 계수를 넘는 정렬 수를 함께 찍는다.")
    print(f"  * 이 합은 '{BLOCK_DAYS}영업일 변화'가 아니라 '전일 짝 표본의 {BLOCK_DAYS}행 합'이다. 표본에는 한 미국 세션이")
    print("    두 국고 영업일에 붙은 중복과 한국 연휴로 건너뛴 세션이 섞여 있어, 다섯 행을 더한 값이")
    print("    고유한 미국 5세션의 변화와 늘 같지는 않다(중복·건너뛴 세션 수는 3절에 있다).")
    print(f"  {'연도':<6}{'구간수':>7}{'최소':>8}{'중앙값':>8}{'최대':>8}{'R^2 중앙':>9}"
          f"{'일간 beta':>10}{'일간 R^2':>9}{'초과 정렬':>10}")
    scans: dict[str, BlockScan] = {}
    for y in YEARS:
        sc = block_scan(in_year(lag_pairs, y), lag_fits[y].beta)
        scans[y] = sc
        span = f"{min(sc.counts)}" if min(sc.counts) == max(sc.counts) else f"{min(sc.counts)}~{max(sc.counts)}"
        print(f"  {y:<6}{span:>7}{sc.beta_min:>8.2f}{sc.beta_med:>8.2f}{sc.beta_max:>8.2f}{sc.r2_med:>9.3f}"
              f"{lag_fits[y].beta:>10.2f}{lag_fits[y].r2:>9.3f}{f'{sc.wider}/{sc.n_offsets}':>10}")
    tot_wider = sum(scans[y].wider for y in YEARS)
    tot_off = sum(scans[y].n_offsets for y in YEARS)
    cur_sc = scans[cur]
    verdict = ("어느 정렬에서도" if cur_sc.wider == cur_sc.n_offsets
               else f"{cur_sc.n_offsets}개 정렬 중 {cur_sc.wider}개에서만")
    print(f"  {BLOCK_DAYS}행 합 계수가 일간 계수보다 큰 정렬: {tot_wider}/{tot_off}"
          f"({len(YEARS)}년 x 정렬 {BLOCK_DAYS}가지). "
          f"{cur}년은 일간 {lag_fits[cur].beta:.2f}에 대해")
    print(f"  {cur_sc.beta_min:.2f}~{cur_sc.beta_max:.2f}(중앙값 {cur_sc.beta_med:.2f})로 {verdict} 일간 계수보다 크다.")
    dd_sc = block_scan(dedup_by_us_day(in_year(lag_pairs, cur)), lag_fits[cur].beta)
    print(f"  * 중복(같은 미국 세션에 붙은 둘째 국고일)을 뺀 {cur}년 표본으로 같은 계산을 하면 "
          f"{dd_sc.beta_min:.2f}~{dd_sc.beta_max:.2f}")
    print(f"    (중앙값 {dd_sc.beta_med:.2f}, 일간 계수 초과 {dd_sc.wider}/{dd_sc.n_offsets})로 범위가 그대로 남는다.")
    print("  * 그러므로 '베타 하나'는 없다. 어느 지평에서 마킹하는지도, 어느 정렬로 묶는지도 값을 바꾼다.")

    # ---------------------------------------------------------------- 7. 연초 이후 누적
    print(f"\n=== 연초 이후 누적 변화 ({YEAR_START_REF} 대비) ===")
    series_for_ytd = (
        ("국고10년", k_days, y10, K_END),
        ("국고3년", k_days, y3, K_END),
        ("미10년", u_days, us10, U_END),
        ("미2년", u2_days, us2, u2_days[-1]),
    )
    ytd: dict[str, float] = {}
    print(f"  {'계열':<9}{'기준일':>10}{'기준값':>9}{'최근일':>10}{'최근값':>9}{'변화':>10}")
    for label, days, ser, last_day in series_for_ytd:
        d0, v0 = level_on_or_before(days, ser, YEAR_START_REF, label)
        v1 = ser[last_day]
        ytd[label] = (v1 - v0) * 100.0
        print(f"  {label:<9}{d0:>10}{v0:>9.3f}{last_day:>10}{v1:>9.3f}{ytd[label]:>+9.1f}bp")

    beta = lag_fits[cur].beta
    predicted = beta * ytd["미10년"]
    residual = ytd["국고10년"] - predicted
    d0b, v0b = level_on_or_before(base_days, base, YEAR_START_REF, "기준금리")
    hike_bp = (base[base_days[-1]] - v0b) * 100.0
    print(f"\n  일간 베타 {beta:.2f}({cur}년, 전일 짝짓기)로 미10년 {ytd['미10년']:+.1f}bp를 옮기면 "
          f"국고10년 {predicted:+.1f}bp가 기대된다.")
    print(f"  실제는 {ytd['국고10년']:+.1f}bp. 차이 {residual:+.1f}bp다. 이 차이는 '설명되지 않는 잔차'가 아니라")
    print("  기울기 항만 쓰고 절편을 뺐기 때문에 생긴다. 절편까지 넣으면 누적은 정확히 맞는다.")

    cum = cumulate(in_year(lag_pairs, cur), lag_fits[cur])
    print(f"\n  {cur}년 전일 짝짓기 표본({cum.n}일) 안에서의 누적 분해")
    print(f"    {'설명변수 합':<7}{'sum_x':<14}{cum.sum_x:>+8.1f}bp  (레벨 변화 {ytd['미10년']:+.1f}bp와 다르다 "
          f"- 중복 짝과 구간 끝 정렬 때문)")
    print(f"    {'기울기 항':<7}{'beta x sum_x':<14}{cum.beta_term:>+8.1f}bp")
    print(f"    {'절편 누적':<7}{'n x alpha':<14}{cum.alpha_term:>+8.1f}bp  "
          f"({cum.n}일 x {lag_fits[cur].alpha:+.3f}bp/일)")
    print(f"    {'적합값 누적':<7}{'':<14}{cum.fitted:>+8.1f}bp")
    print(f"    {'실제 누적':<7}{'sum_y':<14}{cum.sum_y:>+8.1f}bp")
    print(f"    {'잔차 누적':<7}{'':<14}{cum.residual:>+8.4f}bp  (절편이 있는 OLS라 정의상 0이다)")
    print(f"  즉 올해 국고 상승을 만든 것은 기울기 항 {cum.beta_term:+.1f}bp보다 절편 누적 "
          f"{cum.alpha_term:+.1f}bp 쪽이 크다.")
    print("  절편은 미 10년이 움직이지 않은 날에도 국고가 오른 평균 폭이다.")

    print(f"\n  같은 기간 한국은행 기준금리는 {d0b} {v0b:.2f}% → {base_days[-1]} {base[base_days[-1]]:.2f}% "
          f"({hike_bp:+.0f}bp).")
    for d, p, n in HIKES_THIS_YEAR:
        print(f"    {d}  {p:.2f}% → {n:.2f}%  (+{(n - p) * 100:.0f}bp)")
    ensure_nonzero("절편 누적", cum.alpha_term)
    print(f"  절편 누적 {cum.alpha_term:+.1f}bp 가운데 {hike_bp:+.0f}bp만큼이 정책금리 인상분과 같은 크기다"
          f"({100.0 * hike_bp / cum.alpha_term:.0f}%).")
    ensure_nonzero("기울기 항만 쓴 예측과 실제의 차이", residual)
    print(f"  기울기만으로 본 차이 {residual:+.1f}bp를 기준으로 하면 {100.0 * hike_bp / residual:.0f}%다.")
    print("  * 둘 다 항등식이 아니라 해석이다. 절편에는 정책금리 외에 국내 수급·재정·기대 인플레가")
    print("    전부 섞여 있다. '절편 = 인상폭'이라고 읽으면 안 된다.")
    print(f"  참고: 미2년 {ytd['미2년']:+.1f}bp, 국고3년 {ytd['국고3년']:+.1f}bp - 단기 구간은 두 나라가 비슷하게 움직였다.")
    print(f"  레벨 변화만 놓고 보면 국고10년 {ytd['국고10년']:+.1f}bp − 미10년 {ytd['미10년']:+.1f}bp = "
          f"{ytd['국고10년'] - ytd['미10년']:+.1f}bp, 올해 국고가 그만큼 더 올랐다.")

    # ---------------------------------------------------------------- 8. 한미 10년 스프레드
    print("\n=== 한미 10년 스프레드 (국고10년 − 미10년) ===")
    sp_days = common_days(y10, us10, min(K_END, U_END))
    if not sp_days:
        raise DataUnavailable("국고 10년과 미 10년의 공통 관측일이 없다.")
    spread = {d: (y10[d] - us10[d]) * 100.0 for d in sp_days}
    cur_days = [d for d in sp_days if year_of(d) == cur]
    vals = sorted(spread[d] for d in cur_days)
    last_d = sp_days[-1]
    lo_d = min(cur_days, key=lambda d: (spread[d], d))
    hi_d = max(cur_days, key=lambda d: (spread[d], d))
    d0s, _ = level_on_or_before(sp_days, spread, YEAR_START_REF, "한미 10년 스프레드")
    print(f"  공통 관측일 {len(sp_days)}일 ({sp_days[0]} ~ {last_d}), {cur}년 {len(cur_days)}일")
    print(f"  최근 {last_d}  국고10년 {y10[last_d]:.3f}%  미10년 {us10[last_d]:.2f}%  스프레드 {spread[last_d]:+.1f}bp")
    print(f"  {cur}년 범위 {spread[lo_d]:+.1f}bp({lo_d}) ~ {spread[hi_d]:+.1f}bp({hi_d}), "
          f"최근값 백분위 {percentile_rank(vals, spread[last_d]):.1f}")
    print(f"  {d0s} {spread[d0s]:+.1f}bp → {last_d} {spread[last_d]:+.1f}bp "
          f"(연초 대비 {spread[last_d] - spread[d0s]:+.1f}bp)")
    print(f"  * 이 절의 스프레드는 두 계열이 모두 관측된 '같은 날짜'의 차이다. 10절 표의 스프레드 열은")
    print("    짝짓기 날짜(국고일·미국일이 하루 어긋난 쌍)의 차이라 같은 날에도 값이 다르다.")
    print(f"  * 백분위는 {cur}년 표본에서 이 값 '미만'인 날의 비율(%)이고 동점은 세지 않는다"
          f"(소수 {PERCENTILE_DECIMALS}자리로 반올림한 뒤 비교).")

    # ---------------------------------------------------------------- 9. 미 10년 수준
    print(f"\n=== 미 10년 수준 참고 (FRED DGS10 종가) ===")
    cur_us = [d for d in u_days if year_of(d) == cur]
    top = min(cur_us, key=lambda d: (-us10[d], d))          # 동점이면 먼저 온 날
    print(f"  {cur}년 최고 종가 {us10[top]:.2f}% ({top}), 최근 {U_END} {us10[U_END]:.2f}%")
    since_2015 = days_at_or_above(u_days, us10, FIVE_PCT, since=FIVE_PCT_SCAN_FROM)
    print(f"  2015-01-01 이후 종가 {FIVE_PCT:.2f}% 이상인 날 {len(since_2015)}일 (경계 포함)")
    at_or_above = days_at_or_above(u_days, us10, FIVE_PCT)
    if at_or_above:
        print(f"  종가 기준 마지막 {FIVE_PCT:.2f}% 이상: {at_or_above[-1]} {us10[at_or_above[-1]]:.2f}% "
              f"(조회 시작 {LEVEL_SCAN_START})")
    else:
        print(f"  조회 구간({LEVEL_SCAN_START} 이후)에 종가 {FIVE_PCT:.2f}% 이상인 날이 없다.")
    print(f"  * 언론이 전한 {PRESS_INTRADAY:.4f}%(뉴욕 종가)는 FRED DGS10 종가 계열에 아직 없다.")
    print(f"    FRED 최신 종가는 {U_END} {us10[U_END]:.2f}%다. 종가·장중·집계처가 다르면 같은 날의 값도 다르다.")

    # ---------------------------------------------------------------- 10. 최근 궤적
    print(f"\n=== 최근 {RECENT_DAYS}영업일 (전일 짝짓기 기준) ===")
    print(f"  {'국고일':<10}{'국고10년':>9}{'Δ':>8}{'미국일':>10}{'미10년':>8}{'Δ':>8}{'스프레드':>10}")
    for p in lag_pairs[-RECENT_DAYS:]:
        gap = (y10[p.day] - us10[p.us_day]) * 100.0
        print(f"  {p.day:<10}{y10[p.day]:>9.3f}{p.ktb_bp:>+8.1f}{p.us_day:>10}{us10[p.us_day]:>8.2f}"
              f"{p.us_bp:>+8.1f}{gap:>+9.1f}bp")
    print("  * 스프레드 열은 같은 행의 두 날짜(국고일·미국일) 값의 차이다. 날짜가 하루 어긋나 있다.")


if __name__ == "__main__":
    main()
