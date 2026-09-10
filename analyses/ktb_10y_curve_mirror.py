"""「국고 10년 4.45%·기준금리 3.00%는 2022년 10월과 같다 – 10−3년은 9bp에서 52bp다」 재현 코드.

글: https://faros.co/insights/ktb-10y-445-same-number-different-curve/

한국은행 ECOS의 국고채 최종호가수익률(817Y002)과 기준금리(722Y001)만 쓴다.

무엇을 재는가 - 2026-09-10 국고 10년 4.453%는 2022년 10월 24일 이후 최고이고,
기준금리 3.00%도 그때(2022-10-12 빅스텝)와 같다. 그런데 같은 두 숫자 아래 커브
모양이 반대다. 2022년 10월에는 3년이 10년만큼 높아 10−3이 한 자릿수 bp(인상일 10/12는
0.3bp, 10년이 4.44%였던 10/20은 8.9bp), 30년은 10년 아래(30−10 음수)였고, 지금은 10−3이
+52bp, 30−10이 +21bp다. 10년 금리를 '기준금리 + (3년−기준금리) + (10년−3년)' 세 조각으로
나눠 두 시점에 나란히 놓고, 2022년의 4.45%는 3년−기준금리 조각에, 2026년의 4.45%는
10−3년 조각에 실려 있었음을 항등식으로 보인다. 항등식은 '어느 조각에 있었는지'까지만
말하고 그 조각을 무엇이 만들었는지(정책 기대·기간 프리미엄·신용 스트레스)는 가르지
않는다. 그 위에 스프레드의 표본 내 백분위와 인상 이후 10영업일 변화를 붙인다.

함정 - 세 가지.
1. 항목 코드. 817Y002의 5년은 010200001이다(3년 010200000과 한 자리 차이, 10년은
   010210000). 한 자리 틀리면 3년을 5년이라 부르게 된다. 항목 목록은 ECOS
   StatisticItemList/817Y002로 확인했다(아래 상수 주석). 그 위에 실행 시 ECOS가 행마다
   돌려주는 항목명(ITEM_NAME1)이 만기 라벨과 맞는지(국고채(3년) 등, 기준금리는 '한국은행
   기준금리') 대조해 어긋나면 RuntimeError로 중단한다 - 코드 한 자리 오타는 여기서 잡힌다.
   아래 항등식 검산은 계열 오선택을 잡지 못한다(어느 계열을 넣어도 산술은 성립한다).
2. 기준금리 계열(722Y001/D)은 항목 0101000을 지정하지 않으면 다른 금리가 섞여 가짜
   변경일이 생긴다(mpc_day_moves.py 주석). 식별한 변경일 전체를 한국은행 기준금리
   추이표(상수)와 양방향으로 대조하고, 2024년 이후 변경일은 mpc_day_moves의 금통위
   일정에도 포함되는지 검사한다. 어긋나면 RuntimeError(python -O에서도 산다).
3. 결측. 3·10·30년이 모두 호가된 영업일만 표본으로 쓴다. 5·20·50년은 거울 표와
   최근 궤적에만 쓰고, 그 날짜에 호가가 없으면 메우지 않고 중단한다.

AS_OF를 오늘로 바꿔 재실행하면 갱신된다. 다만 마지막 호가일(END)의 10년이 LEVEL(4.45%)
미만이거나 REFERENCE_AFTER(2022-10-24) 이후 최고가 아니면 글의 전제('2022년 10월 이후
최고')가 바뀐 것이라 RuntimeError로 중단한다 - 그때는 이 스크립트를 갱신할 것이 아니라
글을 다시 써야 한다. 백분위와 '이후 최고'는 표본이 늘면 달라질 수 있다(expected/와의
차이가 곧 그 사이의 변화다). 기준금리가 또 바뀌면 BASE_RATE_CHANGES에, 해가 바뀌면
mpc_day_moves.MPC_DATES에 먼저 적어야 한다. ECOS 기준금리 계열은 며칠 늦게 갱신되는데,
계열 끝과 END 사이에 금통위가 있으면 옛 값을 조용히 이어 붙이게 되므로 그 경우도 중단한다.

실행:
    ECOS_API_KEY=... python3 -m analyses.ktb_10y_curve_mirror
"""

from __future__ import annotations

from bisect import bisect_left
from datetime import date, datetime
from typing import NamedTuple

from farosdata import EcosClient, Observation

from analyses.mpc_day_moves import MPC_DATES, find_change_days, last_on_or_before, quantile

# 글을 쓴 시점에 볼 수 있었던 마지막 국고채 호가일. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 9, 10)

# 조회 시작. 10년 4.45% 이상인 날을 전수로 세려면 2022년 10월을 넉넉히 앞에서 덮어야 한다.
SAMPLE_START = "20200101"

# --- ECOS 코드 -------------------------------------------------------------
BASE_RATE = "722Y001"                 # 한국은행 기준금리 등 (일)
BASE_RATE_ITEM = "0101000"            # 한국은행 기준금리 - 항목을 안 주면 대출금리들이 섞인다.

KTB = "817Y002"                       # 시장금리 - 국고채 최종호가수익률 (일)
# 항목 코드는 ECOS StatisticItemList/817Y002 응답으로 2026-09-10 확인했다.
#   국고채(1년) 010190000 (2000-02-01~), 국고채(2년) 010195000 (2021-03-10~, 표본 시작보다 늦어 안 쓴다)
#   국고채(5년) 010200001 - 3년(010200000)과 마지막 한 자리만 다르다. 10년은 010210000.
KTB_ITEMS = {
    "3년": "010200000",
    "5년": "010200001",
    "10년": "010210000",
    "20년": "010220000",
    "30년": "010230000",
    "50년": "010240000",
}
# ECOS 응답의 항목명(ITEM_NAME1). 조회 결과의 항목명이 이와 다르면 코드를 잘못 적은 것이다 - 실행 시 대조한다.
KTB_ITEM_NAMES = {t: f"국고채({t})" for t in KTB_ITEMS}          # "국고채(3년)", ... (2026-09-10 확인)
BASE_RATE_ITEM_NAME = "한국은행 기준금리"                          # 722Y001 항목 0101000의 ITEM_NAME1
CORE = ("3년", "10년", "30년")        # 표본(공통 영업일)과 스프레드 계산에 쓰는 만기
EXTRA = ("5년", "20년", "50년")       # 거울 표·최근 궤적에만 쓰는 만기

# 조회 구간의 기준금리 변경일 전체. 출처: 한국은행 기준금리 추이
#   https://www.bok.or.kr/portal/singl/baseRate/list.do?dataSeCd=01&menuNo=200643 (2026-09-10 확인)
#   2020-03-16 임시 금통위의 0.50%p 인하는 ECOS 일별 계열에 이튿날(03-17)부터 실린다. 나머지는
#   전부 정기 회의 당일이다. ECOS에서 식별한 변경일 집합이 이 표와 정확히 같아야 한다(양방향).
BASE_RATE_CHANGES = (
    "20200317", "20200528",
    "20210826", "20211125",
    "20220114", "20220414", "20220526", "20220713", "20220825", "20221012", "20221124",
    "20230113",
    "20241011", "20241128",
    "20250225", "20250529",
    "20260716", "20260827",
)

# 기준금리를 3.00%로 올린 두 날. (일자, 직전, 당일). ECOS 변경일 목록과 대조한다.
HIKES_TO_300 = (("20221012", 2.50, 3.00), ("20260827", 2.75, 3.00))

# 거울 표의 날짜. 2022년: 인상일·10년 표본 고점·그 다음 날·월말. 2026년: 인상일과 END(실행 시 붙인다).
MIRROR_2022 = ("20221012", "20221021", "20221024", "20221031")
MIRROR_2026 = ("20260827",)
# 2026년의 두 인상일(7/16 첫 인상 2.50→2.75, 8/27 두 번째 2.75→3.00). 백분위 표에 표시한다.
HIKES_2026 = ("20260716", "20260827")

LEVEL = 4.45                          # '이 값 이상인 날'을 전수로 세는 10년 금리 문턱(%)
REFERENCE_AFTER = "20221024"          # '이 날 이후 최고'의 기준일 (2022년 10월 급등의 마지막 4.45% 이상 일)
WINDOW = 10                           # 인상 이후 몇 영업일을 볼 것인가
MAX_LAG_DAYS = 7                      # 국고채 마지막 호가일과 AS_OF의 허용 간격(주말·연휴)
BASE_MAX_LAG_DAYS = 14                # 기준금리 계열은 며칠 늦게 갱신되는 것이 정상
PERCENTILE_DECIMALS = 1               # 스프레드(bp) 백분위 비교 전 반올림 자리(호가 단위 0.1bp)
PRINT_DECIMALS = 1                    # 출력에 찍는 bp 소수 자리. 항등식 검산도 이 자리로 반올림한 값끼리 한다.
RECENT_DAYS = 10


class DataUnavailable(RuntimeError):
    """분석에 필요한 관측치가 원본에 없는 경우. 조용히 메우지 않고 여기서 멈춘다."""


class Pieces(NamedTuple):
    """10년 금리를 세 조각으로 나눈 결과. 단위 bp."""
    day: str
    base_bp: float          # 기준금리
    carry_bp: float         # 3년 − 기준금리 조각 (정책 기대·기간 프리미엄 등을 가르지 않은 채)
    term_bp: float          # 10년 − 3년 조각 (마찬가지)
    total_bp: float         # 10년 금리 (= 세 조각의 합, 항등식)


def to_date(s: str) -> date:
    return datetime.strptime(s, "%Y%m%d").date()


def ensure_fresh(last: str, as_of: date, max_lag_days: int = MAX_LAG_DAYS) -> None:
    """마지막 호가일이 AS_OF보다 뒤면 구간 절단 실패, 너무 뒤처지면 갱신 지연 - 둘 다 중단."""
    lag = (as_of - to_date(last)).days
    if lag < 0:
        raise RuntimeError(f"마지막 호가일({last})이 AS_OF({as_of})보다 뒤다 - 구간 절단이 안 됐다.")
    if lag > max_lag_days:
        raise RuntimeError(
            f"마지막 호가일({last})이 AS_OF({as_of})보다 {lag}일 뒤처진다(허용 {max_lag_days}일) "
            f"- 조회 구간이나 ECOS 갱신 상태를 확인하라.")


def ensure_base_rate_coverage(base_days: list[str], start: str, as_of: date,
                              max_lag_days: int = BASE_MAX_LAG_DAYS) -> None:
    """기준금리 계열이 조회 구간을 실제로 덮는지 - 첫값·끝값 날짜로 검사한다."""
    if not base_days:
        raise RuntimeError("기준금리 계열이 비어 있다 - ECOS 코드·항목·구간을 확인하라.")
    if base_days[0] > start:
        raise RuntimeError(
            f"기준금리 계열의 첫 관측({base_days[0]})이 조회 시작일({start})보다 늦다 - 구간 앞부분이 누락됐다.")
    lag = (as_of - to_date(base_days[-1])).days
    if lag > max_lag_days:
        raise RuntimeError(
            f"기준금리 계열의 마지막 관측({base_days[-1]})이 AS_OF({as_of})보다 {lag}일 뒤처진다"
            f"(허용 {max_lag_days}일) - 구간 뒷부분이 누락됐다.")


def ensure_no_mpc_after_base_end(base_days: list[str], end: str,
                                 mpc_dates: tuple[str, ...] = MPC_DATES) -> None:
    """기준금리 계열 끝과 마지막 호가일(END) 사이에 금통위가 있으면 중단한다.

    기준금리 계열은 며칠 늦게 갱신되는 것이 정상이라 END까지 마지막 값을 이어 붙이는데(base_on),
    그 사이에 금통위가 있었다면 결정이 반영되지 않은 옛 값을 조용히 쓰게 된다.
    """
    if not base_days:
        raise RuntimeError("기준금리 계열이 비어 있다 - ECOS 코드·항목·구간을 확인하라.")
    pending = [d for d in mpc_dates if base_days[-1] < d <= end]
    if pending:
        raise RuntimeError(
            f"기준금리 계열 끝({base_days[-1]}) 이후 마지막 호가일({end})까지 금통위가 있다 {pending} "
            f"- 결정이 계열에 실릴 때까지 기다려라(옛 값을 이어 붙이면 틀린다).")


def ensure_changes_match(changes: list[tuple[str, float, float]],
                         expected: tuple[str, ...] = BASE_RATE_CHANGES,
                         mpc_dates: tuple[str, ...] = MPC_DATES) -> None:
    """ECOS에서 식별한 변경일이 한국은행 추이표와 양방향으로 같고, 2024년 이후는 금통위 일정에도 있는지.

    한 방향(부분집합)만 검사하면 계열이 잘려 변경일을 통째로 놓쳐도 통과한다. 항목 코드를
    빼먹어 가짜 변경일이 생기면 반대 방향에서 잡힌다.
    """
    found = {d for d, _, _ in changes}
    exp = set(expected)
    extra = sorted(found - exp)
    missing = sorted(exp - found)
    if extra or missing:
        raise RuntimeError(
            f"기준금리 변경일이 한국은행 추이표와 다르다 - 추이표에 없는 변경일 {extra}, "
            f"ECOS에서 못 찾은 변경일 {missing}. 항목 코드(0101000)와 조회 구간을 확인하라.")
    horizon = min(mpc_dates)[:4]
    off_schedule = sorted(d for d in found if d[:4] >= horizon and d not in mpc_dates)
    if off_schedule:
        raise RuntimeError(f"{horizon}년 이후 변경일이 금통위 일정(MPC_DATES)에 없다: {off_schedule}")


def ensure_hikes(changes: list[tuple[str, float, float]],
                 hikes: tuple[tuple[str, float, float], ...] = HIKES_TO_300) -> None:
    """'3.00%로 올린 두 날'이 ECOS 변경일 목록에 그 값 그대로 있는지."""
    table = {d: (p, n) for d, p, n in changes}
    for d, p, n in hikes:
        if d not in table:
            raise RuntimeError(f"{d}에 기준금리 변경이 없다 - 거울 비교의 전제가 깨진다.")
        if table[d] != (p, n):
            raise RuntimeError(f"{d}의 변경이 {table[d]}이라 기대({p}, {n})와 다르다.")


def ensure_quoted(curve: dict[str, dict[str, float]], days: tuple[str, ...] | list[str],
                  tenors: tuple[str, ...]) -> None:
    """지정한 날짜·만기에 호가가 전부 있는지. 없으면 메우지 않고 중단한다.

    조회하지 않은 만기 이름도 KeyError가 아니라 같은 DataUnavailable로 알린다.
    """
    unknown = [t for t in tenors if t not in curve]
    if unknown:
        raise DataUnavailable(f"조회하지 않은 만기: {unknown} - KTB_ITEMS와 curve의 키를 확인하라.")
    missing = [(d, t) for d in days for t in tenors if d not in curve[t]]
    if missing:
        raise DataUnavailable(f"호가가 없는 (일자, 만기): {missing} - 휴장일이거나 계열이 잘렸다.")


def identity_gap_bp(parts: tuple[float, ...], total: float, decimals: int = PRINT_DECIMALS) -> float:
    """출력에 찍는 자리(0.1bp)로 반올림한 조각의 합과 반올림한 합계의 차이(bp).

    출력 반올림 일관성 검사(계산 경로 검산)다. 같은 원계열에서 산술적으로 만든 항등식은
    반올림 전에는 실패할 수 없고, 계열을 잘못 골라도 성립한다(계열 오선택은 항목명 대조
    ensure_item_names가 잡는다). 독자가 보는 것은 반올림된 숫자들이므로, 그 숫자들끼리
    더해서 표와 같은지를 검산한다. 호가가 0.001%(0.1bp) 단위라 정상이면 0이고, 어긋나면
    호가 단위가 바뀌었거나 조각을 만드는 계산 경로가 달라진 것이다.
    """
    return abs(round(sum(round(x, decimals) for x in parts), decimals) - round(total, decimals))


def ensure_spread_identity(sp: dict[str, dict[str, float]], days: list[str], tol_bp: float = 1e-6) -> None:
    """30−3 = (10−3) + (30−10). 출력 자리(0.1bp)로 반올림한 값끼리 매일 검산한다(출력 반올림 일관성)."""
    worst = max(days, key=lambda d: identity_gap_bp((sp["10-3"][d], sp["30-10"][d]), sp["30-3"][d]))
    gap = identity_gap_bp((sp["10-3"][worst], sp["30-10"][worst]), sp["30-3"][worst])
    if gap > tol_bp:
        raise RuntimeError(f"스프레드 항등식이 {worst}에 {gap:.1f}bp 어긋난다(반올림 값 기준) - 호가 단위·계산 경로를 확인하라.")


def ensure_item_names(label: str, names: set[str] | frozenset[str], expected: str) -> None:
    """조회 결과의 항목명(ECOS ITEM_NAME1) 집합이 정확히 {expected} 하나인지. 아니면 계열 오선택.

    항등식 검산과 독립인 검사다. 항목 코드를 한 자리 잘못 적어 3년을 5년이라 부르면
    산술은 그대로 성립하지만 항목명은 '국고채(5년)'로 돌아와 여기서 잡힌다. 항목을 지정하지
    않아 여러 금리가 섞인 경우도 집합 크기가 1이 아니라 잡힌다.
    """
    if set(names) != {expected}:
        raise RuntimeError(
            f"{label}의 ECOS 항목명이 기대({expected!r})와 다르다: {sorted(names)} - 항목 코드를 확인하라.")


def first_item_names(obs: list[Observation]) -> set[str]:
    """관측치 목록의 첫 항목명(ITEM_NAME1) 집합. 항목명이 없는 행은 ''로 센다(그러면 대조에서 걸린다)."""
    return {o.item_names[0] if o.item_names else "" for o in obs}


def common_days(curve: dict[str, dict[str, float]], tenors: tuple[str, ...], end: str) -> list[str]:
    """지정 만기가 전부 호가된 영업일만 오름차순으로. end 이후는 버린다."""
    days = set(curve[tenors[0]])
    for t in tenors[1:]:
        days &= set(curve[t])
    return sorted(d for d in days if d <= end)


def spreads_bp(curve: dict[str, dict[str, float]], days: list[str]) -> dict[str, dict[str, float]]:
    """10−3, 30−10, 30−3 스프레드(bp)."""
    return {
        "10-3": {d: (curve["10년"][d] - curve["3년"][d]) * 100.0 for d in days},
        "30-10": {d: (curve["30년"][d] - curve["10년"][d]) * 100.0 for d in days},
        "30-3": {d: (curve["30년"][d] - curve["3년"][d]) * 100.0 for d in days},
    }


def days_at_or_above(series: dict[str, float], days: list[str], level: float) -> list[str]:
    """level 이상인 날을 값 내림차순(동점이면 먼저 온 날)으로."""
    return sorted((d for d in days if series[d] >= level), key=lambda d: (-series[d], d))


def highest_after(series: dict[str, float], days: list[str], after: str, before: str) -> tuple[str, float]:
    """after 초과 before 미만 구간의 최고값과 그 날짜(동점이면 먼저 온 날)."""
    seg = [d for d in days if after < d < before]
    if not seg:
        raise ValueError(f"{after}와 {before} 사이에 영업일이 없다.")
    best = min(seg, key=lambda d: (-series[d], d))
    return best, series[best]


def nearest_by_value(series: dict[str, float], days: list[str], target: float) -> str:
    """target에 값이 가장 가까운 날. 거리가 같으면 먼저 온 날."""
    if not days:
        raise ValueError("빈 구간에서 가장 가까운 날은 정의되지 않는다.")
    return min(days, key=lambda d: (abs(series[d] - target), d))


def window_after(days: list[str], start: str, n: int) -> list[str]:
    """start 당일부터 n영업일 뒤까지 n+1개의 날짜. 구간이 모자라면 DataUnavailable."""
    if start not in days:
        raise DataUnavailable(f"{start}가 영업일 목록에 없다.")
    i = days.index(start)
    if i + n >= len(days):
        raise DataUnavailable(f"{start} 이후 {n}영업일이 표본에 없다(있는 것 {len(days) - 1 - i}일).")
    return days[i:i + n + 1]


def decompose_10y(base: float, y3: float, y10: float, day: str = "") -> Pieces:
    """10년 = 기준금리 + (3년 − 기준금리) + (10년 − 3년). 출력 자리(0.1bp)로 반올림한 조각의 합이 10년과 같아야 한다(출력 반올림 일관성)."""
    p = Pieces(day, base * 100.0, (y3 - base) * 100.0, (y10 - y3) * 100.0, y10 * 100.0)
    if identity_gap_bp((p.base_bp, p.carry_bp, p.term_bp), p.total_bp) > 1e-6:
        raise RuntimeError(f"{day} 세 조각(0.1bp 반올림)의 합이 10년 금리와 다르다: {p} - 호가 단위·계산 경로를 확인하라.")
    return p


def percentile_rank(sorted_vals: list[float], x: float, decimals: int = PERCENTILE_DECIMALS) -> float:
    """x '미만'인 값의 비율(%). 동점은 세지 않는다. 비교 전에 양쪽을 decimals 자리로 반올림한다.

    스프레드는 뺄셈 결과라 부동소수점 노이즈가 붙는다(4.453 − 3.930 = 0.5229999…). 그대로 두면
    같은 52.3bp인 날이 노이즈 크기에 따라 '미만'과 '동점'으로 제멋대로 갈린다.
    """
    if not sorted_vals:
        raise ValueError("빈 분포에서의 백분위는 정의되지 않는다.")
    rounded = [round(v, decimals) for v in sorted_vals]
    return 100.0 * bisect_left(rounded, round(x, decimals)) / len(rounded)


def main() -> None:
    ecos = EcosClient()
    end = AS_OF.strftime("%Y%m%d")

    base_obs = ecos.search(BASE_RATE, "D", SAMPLE_START, end, BASE_RATE_ITEM)
    ensure_item_names("기준금리", first_item_names(base_obs), BASE_RATE_ITEM_NAME)
    base = {o.time: o.value for o in base_obs}
    curve: dict[str, dict[str, float]] = {}
    for t, code in KTB_ITEMS.items():
        obs = ecos.search(KTB, "D", SAMPLE_START, end, code)
        ensure_item_names(t, first_item_names(obs), KTB_ITEM_NAMES[t])
        curve[t] = {o.time: o.value for o in obs}

    days = common_days(curve, CORE, end)
    if not days:
        raise DataUnavailable("3·10·30년 공통 영업일이 없다 - ECOS 817Y002 조회 결과를 확인하라.")
    END = days[-1]
    ensure_fresh(END, AS_OF)

    base_days = sorted(base)
    ensure_base_rate_coverage(base_days, SAMPLE_START, AS_OF)
    ensure_no_mpc_after_base_end(base_days, END)
    changes = find_change_days(base)
    ensure_changes_match(changes)
    ensure_hikes(changes)

    def base_on(d: str) -> float:
        return last_on_or_before(base_days, base, d)

    sp = spreads_bp(curve, days)
    ensure_spread_identity(sp, days)
    y3, y10, y30 = curve["3년"], curve["10년"], curve["30년"]

    # ---------------------------------------------------------------- 1. 원자료 요약
    print("=== 원자료 요약 ===")
    print(f"  국고채 3·10·30년 공통 영업일 {len(days)}일 ({days[0]} ~ {days[-1]})")
    print(f"  AS_OF {AS_OF}, 마지막 호가일 {END}")
    print(f"  기준금리 달력일 {len(base_days)}일 ({base_days[0]} ~ {base_days[-1]}, 마지막 값 {base[base_days[-1]]:.2f}%)")
    print(f"  검산: ECOS 항목명 - 기준금리 '{BASE_RATE_ITEM_NAME}', 국고채 "
          + ", ".join(f"'{KTB_ITEM_NAMES[t]}'" for t in KTB_ITEMS) + " (만기 라벨과 일치)")
    print(f"  기준금리 변경 {len(changes)}회 - 한국은행 추이표와 일치, 2024년 이후는 금통위 일정에도 포함")
    print("    " + ", ".join(f"{d} {p:.2f}→{n:.2f}" for d, p, n in changes))
    for d, p, n in changes:
        if (d, p, n) in HIKES_TO_300:
            print(f"    {d}  {p:.2f}% → {n:.2f}%  ← 3.00%로 올린 날")
    print(f"  {END}  기준금리 {base_on(END):.2f}%  3년 {y3[END]:.3f}%  10년 {y10[END]:.3f}%  30년 {y30[END]:.3f}%"
          f"  10−3 {sp['10-3'][END]:+.1f}bp  30−10 {sp['30-10'][END]:+.1f}bp")

    # ---------------------------------------------------------------- 2. 4.45% 이상인 날 전수
    print(f"\n=== 국고 10년 {LEVEL:.2f}% 이상인 날 전수 ({days[0]} ~ {END}) ===")
    high = days_at_or_above(y10, days, LEVEL)
    print(f"  {'순위':<4}{'일자':<10}{'10년':>7}{'3년':>7}{'30년':>7}{'기준금리':>9}{'10−3':>8}{'30−10':>8}")
    for rank, d in enumerate(high, start=1):
        print(f"  {rank:<4}{d:<10}{y10[d]:>7.3f}{y3[d]:>7.3f}{y30[d]:>7.3f}{base_on(d):>9.2f}"
              f"{sp['10-3'][d]:>+8.1f}{sp['30-10'][d]:>+8.1f}")
    rank_end = high.index(END) + 1 if END in high else None
    if rank_end is None:
        raise RuntimeError(f"{END}의 10년({y10[END]:.3f}%)이 {LEVEL:.2f}% 아래다 - 글의 전제가 바뀌었다. AS_OF를 확인하라.")
    print(f"  표본 {len(days)}일 중 {len(high)}일. {END} {y10[END]:.3f}%는 {rank_end}위.")
    hb_d, hb_v = highest_after(y10, days, REFERENCE_AFTER, END)
    if y10[END] <= hb_v:
        raise RuntimeError(f"{END}의 10년이 {REFERENCE_AFTER} 이후 최고가 아니다({hb_d} {hb_v:.3f}%).")
    print(f"  {REFERENCE_AFTER} 이후 {END} 전까지의 최고는 {hb_d} {hb_v:.3f}% - 즉 {END}의 10년은 {REFERENCE_AFTER} 이후 최고다.")
    days_2022 = [d for d in days if d[:4] == "2022"]
    near = nearest_by_value(y10, days_2022, y10[END])
    print(f"  2022년에서 {END}의 10년({y10[END]:.3f}%)에 가장 가까운 날: {near} {y10[near]:.3f}% "
          f"(차이 {(y10[near] - y10[END]) * 100:+.1f}bp)")

    # ---------------------------------------------------------------- 3. 거울 표
    mirror = (*MIRROR_2022, *MIRROR_2026, END)
    ensure_quoted(curve, mirror, CORE + EXTRA)
    print("\n=== 거울 표: 같은 기준금리 3.00%, 비슷한 10년 - 다른 커브 ===")
    print(f"  {'일자':<10}{'기준금리':>7}{'3년':>7}{'5년':>7}{'10년':>7}{'20년':>7}{'30년':>7}{'50년':>7}")
    for d in mirror:
        print(f"  {d:<10}{base_on(d):>7.2f}" + "".join(f"{curve[t][d]:>7.3f}" for t in ("3년", "5년", "10년", "20년", "30년", "50년")))
    print(f"\n  {'일자':<10}{'3년−기준':>9}{'10−3':>8}{'30−10':>8}{'30−3':>8}  (bp)")
    for d in mirror:
        print(f"  {d:<10}{(y3[d] - base_on(d)) * 100:>+9.1f}{sp['10-3'][d]:>+8.1f}{sp['30-10'][d]:>+8.1f}{sp['30-3'][d]:>+8.1f}")
    print("  * 30−3 = (10−3) + (30−10). 스크립트가 표본 전 영업일에서 0.1bp로 반올림한 값끼리 이 항등식이 맞는지 확인한 뒤 출력한다.")
    print(f"  2022-10-12: 10−3 {sp['10-3']['20221012']:+.1f}bp, 30−10 {sp['30-10']['20221012']:+.1f}bp  |  "
          f"{END}: 10−3 {sp['10-3'][END]:+.1f}bp, 30−10 {sp['30-10'][END]:+.1f}bp")

    # ---------------------------------------------------------------- 4. 스프레드의 표본 내 위치
    print(f"\n=== 스프레드의 표본 내 위치 ({days[0]} ~ {END}, {len(days)}일) ===")
    print(f"  * 백분위 = 표본에서 이 값 '미만'인 날의 비율(%). 동점은 세지 않는다. 뺄셈의 부동소수점 노이즈를 "
          f"없애려고 소수 {PERCENTILE_DECIMALS}자리(0.1bp)로 반올림한 뒤 비교한다.")
    marks = (*MIRROR_2022, *HIKES_2026, END)
    ensure_quoted(curve, marks, CORE)
    for key, label in (("10-3", "10년 − 3년"), ("30-10", "30년 − 10년")):
        vals = sorted(sp[key].values())
        lo_d = min(days, key=lambda d: (sp[key][d], d))
        hi_d = max(days, key=lambda d: (sp[key][d], d))
        neg = sum(1 for v in vals if v < 0)
        print(f"\n  [{label}]  중앙값 {quantile(vals, 0.5):+.1f}bp  p10 {quantile(vals, 0.1):+.1f}bp  "
              f"p90 {quantile(vals, 0.9):+.1f}bp  최저 {sp[key][lo_d]:+.1f}bp({lo_d})  최고 {sp[key][hi_d]:+.1f}bp({hi_d})"
              f"  음수인 날 {neg}일({100.0 * neg / len(vals):.0f}%)")
        print(f"  {'일자':<10}{'스프레드':>9}{'백분위':>7}")
        for d in marks:
            print(f"  {d:<10}{sp[key][d]:>+9.1f}{percentile_rank(vals, sp[key][d]):>7.1f}")

    # ---------------------------------------------------------------- 5. 인상 이후 10영업일
    print(f"\n=== 3.00%로 올린 날 이후 {WINDOW}영업일 ===")
    for hike, _, _ in HIKES_TO_300:
        w = window_after(days, hike, WINDOW)
        d0, d1 = w[0], w[-1]
        print(f"\n  [{hike} 인상 → {d1} (D+{WINDOW})]")
        print(f"  {'일자':<10}{'3년':>7}{'10년':>7}{'30년':>7}{'10−3':>8}{'30−10':>8}")
        for d in w:
            print(f"  {d:<10}{y3[d]:>7.3f}{y10[d]:>7.3f}{y30[d]:>7.3f}{sp['10-3'][d]:>+8.1f}{sp['30-10'][d]:>+8.1f}")
        print(f"  D+{WINDOW} 변화: 3년 {(y3[d1] - y3[d0]) * 100:+.1f}bp  10년 {(y10[d1] - y10[d0]) * 100:+.1f}bp  "
              f"30년 {(y30[d1] - y30[d0]) * 100:+.1f}bp  |  10−3 {sp['10-3'][d1] - sp['10-3'][d0]:+.1f}bp  "
              f"30−10 {sp['30-10'][d1] - sp['30-10'][d0]:+.1f}bp")
        pk = min(w, key=lambda d: (-y10[d], d))
        print(f"  창 안의 10년 고점 {pk} {y10[pk]:.3f}% (인상일 대비 {(y10[pk] - y10[d0]) * 100:+.1f}bp)")

    # ---------------------------------------------------------------- 6. 세 조각 분해
    print("\n=== 10년 금리의 세 조각: 기준금리 + (3년 − 기준금리) + (10년 − 3년) ===")
    pieces_days = ("20221012", near, "20221024", "20260827", END)
    ensure_quoted(curve, pieces_days, CORE)
    print(f"  {'일자':<10}{'기준금리':>9}{'3년−기준':>9}{'10−3':>8}{'합':>8}{'10년':>8}  (bp)")
    pieces = {}
    for d in pieces_days:
        p = decompose_10y(base_on(d), y3[d], y10[d], d)
        pieces[d] = p
        print(f"  {d:<10}{p.base_bp:>9.1f}{p.carry_bp:>+9.1f}{p.term_bp:>+8.1f}"
              f"{p.base_bp + p.carry_bp + p.term_bp:>8.1f}{p.total_bp:>8.1f}")
    a, b = pieces[near], pieces[END]
    print(f"  {near} → {END}: 10년 {b.total_bp - a.total_bp:+.1f}bp = 기준금리 {b.base_bp - a.base_bp:+.1f}bp "
          f"+ (3년−기준) {b.carry_bp - a.carry_bp:+.1f}bp + (10−3) {b.term_bp - a.term_bp:+.1f}bp")
    print(f"  같은 4.4%대 10년이지만 2022년은 3년−기준금리 조각({a.carry_bp:+.0f}bp)에, 2026년은 10−3 조각({b.term_bp:+.0f}bp)에 실려 있었다.")

    # ---------------------------------------------------------------- 7. 최근 궤적
    recent = days[-RECENT_DAYS:]
    ensure_quoted(curve, recent, CORE + EXTRA)
    print(f"\n=== 최근 {RECENT_DAYS}영업일 ===")
    print(f"  {'일자':<10}{'기준금리':>7}{'3년':>7}{'5년':>7}{'10년':>7}{'20년':>7}{'30년':>7}{'50년':>7}{'10−3':>8}{'30−10':>8}")
    for d in recent:
        print(f"  {d:<10}{base_on(d):>7.2f}"
              + "".join(f"{curve[t][d]:>7.3f}" for t in ("3년", "5년", "10년", "20년", "30년", "50년"))
              + f"{sp['10-3'][d]:>+8.1f}{sp['30-10'][d]:>+8.1f}")


if __name__ == "__main__":
    main()
