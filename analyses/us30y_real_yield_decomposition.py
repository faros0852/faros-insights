"""「미 30년물 올해 +41bp 중 37bp는 실질금리다 – 인플레 기대는 4bp밖에 안 움직였다」 재현 코드.

글: https://faros.co/insights/us30y-real-yield-not-inflation/

St. Louis Fed FRED의 미 국채 명목·물가연동(TIPS) 고정만기 수익률만 쓴다.
  DGS30 / DFII30  30년 명목 / 30년 TIPS 실질
  DGS10 / DFII10  10년 명목 / 10년 TIPS 실질
  T10YIE          10년 BEI(FRED 공식 계열) — 계산한 BEI10과 대조하는 검산용

무엇을 재는가 — 올해 미 장기 명목금리 상승분이 실질금리(TIPS)에서 왔는가,
기대인플레(BEI = 명목 − 실질)에서 왔는가. '금리 상승 = 인플레 우려'라는
독해가 맞으려면 BEI가 올라야 한다. 명목·실질·BEI 변화를 bp로 나란히 놓고
실질의 기여 비중을 세 창(연초 이후·최근 3개월·최근 1개월)에서 잰다.
그 위에 30년 TIPS 수준이 표본(2010년 계열 시작부터) 어디쯤인지, BEI는
움직였는지, 30년−10년 커브 기울기가 실질에서 왔는지를 붙인다.

함정 — 세 가지.
1. 만기·정의. FRED 계열 제목을 물어 30년/10년, Inflation-Indexed 여부를
   실행 시 확인한다(제목이 어긋나면 RuntimeError). 계열 코드를 하나 잘못
   적으면 5년 TIPS와 30년 명목을 빼서 'BEI'라고 부르게 된다.
2. 결측. FRED는 휴장일·미발표일을 "."로 준다(FredClient가 걸러 낸다). 명목과
   실질의 관측일이 다르면 BEI가 하루 어긋나므로 두 계열의 공통 영업일만 쓴다.
3. 소수 둘째 자리. FRED 수익률은 0.01% 단위라 BEI = 명목 − 실질도 ±0.01%p
   오차를 품는다. 계산 BEI10을 FRED T10YIE와 대조해 그 범위 안인지 검산한다.

AS_OF를 오늘로 바꿔 재실행하면 갱신된다. 표본 백분위와 '표본 내 최고' 판정은
표본이 늘면 달라질 수 있다(expected/와의 차이가 곧 그 사이의 변화다).

실행:
    FRED_API_KEY=... python3 -m analyses.us30y_real_yield_decomposition
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date
from typing import NamedTuple

from farosdata import FredClient

# 글을 쓴 시점에 볼 수 있었던 마지막 FRED 관측일. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 8, 31)

# 연초 이후 창의 기준일. 2025-12-31 당일 또는 그 이전 마지막 공통 영업일을 잡는다.
YEAR_END = date(2025, 12, 31)

# 조회 시작. DFII30(30년 TIPS)이 2010-02-22부터 있어 그 이전은 관측이 없다. 10년 쌍은
# 2003년부터 있지만 조회 시작을 같이 잡는다 — 실제 공통 관측은 30년 쌍이 2010-02-22,
# 10년 쌍이 2010-01-04부터라 33일 차이가 나며, 출력의 '원자료 요약'에 그대로 드러난다.
SAMPLE_START = date(2010, 1, 1)

# --- FRED 계열 -------------------------------------------------------------
NOMINAL = {"30년": "DGS30", "10년": "DGS10"}
REAL = {"30년": "DFII30", "10년": "DFII10"}
BEI10_OFFICIAL = "T10YIE"             # FRED가 직접 계산해 올리는 10년 BEI

# 계열 제목이 반드시 담아야 할 문구 / 담으면 안 되는 문구 (만기·정의 검산)
TITLE_RULES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "DGS30": (("30-Year",), ("Inflation-Indexed",)),
    "DFII30": (("30-Year", "Inflation-Indexed"), ()),
    "DGS10": (("10-Year",), ("Inflation-Indexed",)),
    "DFII10": (("10-Year", "Inflation-Indexed"), ()),
    "T10YIE": (("10-Year", "Breakeven"), ()),
}

BEI_TOLERANCE = 0.011                 # 계산 BEI10 vs T10YIE 허용 오차(%p): 반올림 0.01 + 여유
SHARE_MIN_NOMINAL_BP = 5.0            # |Δ명목|이 이보다 작으면 실질 비중은 '의미 없음' (−2bp 위의 200% 같은 수를 막는다)
MAX_LAG_DAYS = 7                      # AS_OF와 마지막 관측일의 허용 간격(주말·휴일·FRED 갱신 지연)
WINDOW_MONTHS = (3, 1)                # '최근 n개월' 창
PERCENTILE_DECIMALS = 2               # 백분위·동점 비교 전 반올림 자리(FRED 수익률 단위 0.01% = 1bp)
TOP_N = 10                            # 표본 내 상위 몇 일을 보여줄 것인가
RECENT_DAYS = 10                      # 최근 궤적 표의 길이


class DataUnavailable(RuntimeError):
    """분석에 필요한 관측치가 원본에 없는 경우. 조용히 메우지 않고 여기서 멈춘다."""


class Decomposition(NamedTuple):
    """명목 변화를 실질 변화와 BEI 변화로 나눈 결과. 단위 bp, 비중은 %."""
    start: date
    end: date
    nominal_start: float
    nominal_end: float
    real_start: float
    real_end: float
    nominal_bp: float
    real_bp: float
    bei_bp: float
    real_share_pct: float | None      # 명목 변화가 0이면 정의되지 않는다


def ensure_definition(series_id: str, title: str,
                      rules: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = TITLE_RULES) -> None:
    """계열 제목으로 만기·정의를 검산한다. 어긋나면 계열 코드를 잘못 적은 것이다."""
    must, must_not = rules[series_id]
    missing = [w for w in must if w not in title]
    extra = [w for w in must_not if w in title]
    if missing or extra:
        raise RuntimeError(
            f"{series_id}의 제목이 기대와 다르다: {title!r} "
            f"(없어야 할 문구 {extra}, 있어야 할 문구 {missing}) - 계열 코드를 확인하라.")


def ensure_fresh(last: date, as_of: date, max_lag_days: int = MAX_LAG_DAYS) -> None:
    """마지막 관측일이 AS_OF에서 너무 멀면 중단한다.

    AS_OF가 주말이면 직전 금요일 관측을 쓰는 것이 맞지만, 몇 주씩 비어 있으면
    조회 구간이 잘렸거나 FRED가 갱신을 멈춘 것이다. 그 상태로 '최근'을 말하면 안 된다.
    """
    lag = (as_of - last).days
    if lag < 0:
        raise RuntimeError(f"마지막 관측일({last})이 AS_OF({as_of})보다 뒤다 - 구간 절단이 안 됐다.")
    if lag > max_lag_days:
        raise RuntimeError(
            f"마지막 관측일({last})이 AS_OF({as_of})보다 {lag}일 뒤처진다(허용 {max_lag_days}일) "
            f"- 조회 구간이나 FRED 갱신 상태를 확인하라.")


def common_days(*series: dict[date, float], start: date | None = None,
                end: date | None = None) -> list[date]:
    """모든 계열에 관측이 있는 날짜만 오름차순으로. FRED 결측을 이 단계에서 맞춘다."""
    if not series:
        raise ValueError("계열이 하나도 없다.")
    days = set(series[0])
    for s in series[1:]:
        days &= set(s)
    return sorted(d for d in days
                  if (start is None or d >= start) and (end is None or d <= end))


def on_or_before(days: list[date], ref: date, label: str = "") -> date:
    """ref 당일 또는 그 이전의 마지막 영업일. 없으면 DataUnavailable."""
    i = bisect_right(days, ref)
    if i == 0:
        raise DataUnavailable(f"{label or '계열'}: {ref} 이하 관측이 없다. 조회 구간을 확인하라.")
    return days[i - 1]


def months_back(d: date, n: int) -> date:
    """달력 기준 n개월 전. 말일이 없으면 그 달의 말일로 당긴다 (예: 5/31 → 2/28)."""
    y, m = d.year, d.month - n
    while m <= 0:
        m += 12
        y -= 1
    day = d.day
    while True:
        try:
            return date(y, m, day)
        except ValueError:   # 그 달에 없는 날(29~31) - 하루씩 당긴다
            day -= 1


def decompose(nominal: dict[date, float], real: dict[date, float],
              start: date, end: date) -> Decomposition:
    """start→end의 명목 변화(bp)를 실질 변화와 BEI 변화로 나눈다.

    BEI = 명목 − 실질이므로 실질 변화 + BEI 변화 = 명목 변화가 항등식으로 성립한다.
    실질 기여 비중 = 실질 변화 / 명목 변화. 명목이 안 움직였으면 비중은 정의되지 않는다.
    """
    for d in (start, end):
        if d not in nominal or d not in real:
            raise DataUnavailable(f"{d}에 명목 또는 실질 관측이 없다 - 공통 영업일로 잡았는지 확인하라.")
    n_bp = (nominal[end] - nominal[start]) * 100.0
    r_bp = (real[end] - real[start]) * 100.0
    b_bp = n_bp - r_bp
    share = None if n_bp == 0 else 100.0 * r_bp / n_bp
    return Decomposition(start, end, nominal[start], nominal[end], real[start], real[end],
                         n_bp, r_bp, b_bp, share)


def peak(series: dict[date, float], days: list[date]) -> tuple[date, float]:
    """days 안에서의 최고값과 그 날짜. 동점이면 먼저 온 날."""
    if not days:
        raise ValueError("빈 구간의 고점은 정의되지 않는다.")
    best = days[0]
    for d in days[1:]:
        if series[d] > series[best]:
            best = d
    return best, series[best]


def percentile_rank(sorted_vals: list[float], x: float, decimals: int = PERCENTILE_DECIMALS) -> float:
    """x '미만'인 값의 비율(%). 동점은 세지 않는다. 입력은 오름차순 정렬돼 있어야 한다.

    비교 전에 양쪽을 decimals 자리로 반올림한다. FRED 값은 0.01% 단위지만 BEI(명목 − 실질)나
    30년−10년 스프레드는 뺄셈에서 부동소수점 노이즈가 붙는다(4.73 − 2.42 = 2.3100000000000005).
    그대로 두면 같은 2.31%p인 날이 노이즈 크기에 따라 '미만'과 '동점'으로 제멋대로 갈린다.
    """
    if not sorted_vals:
        raise ValueError("빈 분포에서의 백분위는 정의되지 않는다.")
    rounded = [round(v, decimals) for v in sorted_vals]
    return 100.0 * bisect_left(rounded, round(x, decimals)) / len(rounded)


def quantile(sorted_vals: list[float], p: float) -> float:
    """선형 보간 분위수. 입력은 오름차순 정렬돼 있어야 한다."""
    if not sorted_vals:
        raise ValueError("빈 목록의 분위수는 정의되지 않는다.")
    idx = p * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def spread(a: dict[date, float], b: dict[date, float], days: list[date]) -> dict[date, float]:
    """a − b (같은 단위, %p). BEI(명목−실질)와 30년−10년 스프레드에 같이 쓴다."""
    return {d: a[d] - b[d] for d in days}


def max_abs_gap(a: dict[date, float], b: dict[date, float], days: list[date]) -> tuple[date, float]:
    """두 계열의 최대 절대 괴리와 그 날짜. 계산 BEI와 공식 BEI의 대조에 쓴다."""
    if not days:
        raise ValueError("대조할 날짜가 없다.")
    worst = max(days, key=lambda d: abs(a[d] - b[d]))
    return worst, abs(a[worst] - b[worst])


def share_text(r: Decomposition, min_nominal_bp: float = SHARE_MIN_NOMINAL_BP) -> str:
    """실질 비중의 표기. 명목 변화가 0이면 '정의 안 됨', 작으면 '의미 없음', 그 외 정수 %.

    분모가 작으면 비율은 커지지만 정보는 없다(명목 −2bp에 실질 −4bp면 200%). 그런 수를
    표에 찍는 대신 명시적으로 비운다. 임계값은 min_nominal_bp(기본 5bp).
    """
    if r.real_share_pct is None:
        return "정의 안 됨"
    # FRED 값은 0.01% 단위라 bp 차이는 정수여야 하지만 (5.05−5.00)*100은 4.999…로 나온다.
    # 경계값이 부동소수점 때문에 반대편으로 떨어지지 않도록 반올림하고 비교한다.
    if round(abs(r.nominal_bp), 6) < min_nominal_bp:
        return "의미 없음"
    return f"{r.real_share_pct:.0f}%"


def main() -> None:
    fred = FredClient()
    start_iso = SAMPLE_START.isoformat()

    # ---------------------------------------------------------------- 1. 계열 정의 확인
    print("=== 계열 정의부터 (FRED 제목 검산) ===")
    for sid in (*NOMINAL.values(), *REAL.values(), BEI10_OFFICIAL):
        title = fred.title(sid)
        ensure_definition(sid, title)
        print(f"  {sid:<7} {title}")
    print("  즉 30년/10년 명목과 30년/10년 물가연동(TIPS)이 만기별로 짝이 맞는다.")

    nom = {k: fred.series(v, start=start_iso) for k, v in NOMINAL.items()}
    real = {k: fred.series(v, start=start_iso) for k, v in REAL.items()}
    official10 = fred.series(BEI10_OFFICIAL, start=start_iso)

    days = {k: common_days(nom[k], real[k], start=SAMPLE_START, end=AS_OF) for k in NOMINAL}
    bei = {k: spread(nom[k], real[k], days[k]) for k in NOMINAL}

    # 두 만기 쌍의 마지막 공통 관측일. 같아야 30년과 10년을 같은 날로 비교할 수 있다.
    ends = {k: on_or_before(days[k], AS_OF, f"{k} 쌍") for k in NOMINAL}
    if len(set(ends.values())) != 1:
        raise DataUnavailable(f"만기별 마지막 관측일이 다르다: {ends} - 한쪽 계열이 아직 갱신되지 않았다.")
    END = ends["30년"]
    ensure_fresh(END, AS_OF)

    # ---------------------------------------------------------------- 2. 원자료 요약
    print("\n=== 원자료 요약 ===")
    for k in NOMINAL:
        ds = days[k]
        print(f"  {k} 명목·실질 공통 영업일 {len(ds)}일 ({ds[0]} ~ {ds[-1]})")
    print(f"  AS_OF {AS_OF}, 마지막 관측일 {END}")
    for k in NOMINAL:
        print(f"  {END}  {k} 명목 {nom[k][END]:.2f}%  실질 {real[k][END]:.2f}%  BEI {bei[k][END]:.2f}%p")

    # 계산 BEI10 vs FRED 공식 T10YIE. 반올림 오차(±0.01) 안이어야 한다.
    check_days = [d for d in days["10년"] if d in official10]
    worst_day, gap = max_abs_gap(bei["10년"], official10, check_days)
    if gap > BEI_TOLERANCE:
        raise RuntimeError(
            f"계산 BEI10과 T10YIE의 괴리가 {gap:.3f}%p({worst_day}) - 허용 {BEI_TOLERANCE}을 넘는다. "
            f"계열 코드나 결측 처리를 확인하라.")
    print(f"  검산: 계산 BEI10 vs FRED T10YIE, 공통 {len(check_days)}일 최대 괴리 {gap:.2f}%p"
          f" ({worst_day}) - 반올림 범위 안")

    # ---------------------------------------------------------------- 3. 분해
    windows: list[tuple[str, date]] = [("연초 이후", YEAR_END)]
    windows += [(f"최근 {m}개월", months_back(END, m)) for m in WINDOW_MONTHS]

    print("\n=== 명목금리 변화의 분해: 실질(TIPS) vs 기대인플레(BEI) ===")
    print("  BEI = 명목 − 실질. 실질 변화 + BEI 변화 = 명목 변화. 실질 비중 = 실질 변화 / 명목 변화.")
    results: dict[tuple[str, str], Decomposition] = {}
    for k in NOMINAL:
        print(f"\n  [{k}]  {'창':<9}{'시작일':<12}{'명목(%)':<12}{'Δ명목':>7}  {'실질(%)':<12}{'Δ실질':>7}"
              f"  {'BEI(%p)':<12}{'ΔBEI':>7}  {'실질 비중':>6}")
        for label, ref in windows:
            s = on_or_before(days[k], ref, f"{k} 쌍")
            r = decompose(nom[k], real[k], s, END)
            results[(k, label)] = r
            print(f"  {'':<6}{label:<9}{s!s:<12}"
                  f"{f'{r.nominal_start:.2f}→{r.nominal_end:.2f}':<12}{r.nominal_bp:>+5.0f}bp  "
                  f"{f'{r.real_start:.2f}→{r.real_end:.2f}':<12}{r.real_bp:>+5.0f}bp  "
                  f"{f'{r.nominal_start - r.real_start:.2f}→{r.nominal_end - r.real_end:.2f}':<12}"
                  f"{r.bei_bp:>+5.0f}bp  {share_text(r):>8}")
    ytd30 = results[("30년", "연초 이후")]
    ytd10 = results[("10년", "연초 이후")]
    print(f"\n  종료일은 모두 {END}. 30년 연초 이후 명목 {ytd30.nominal_bp:+.0f}bp 중 실질 {ytd30.real_bp:+.0f}bp, "
          f"BEI {ytd30.bei_bp:+.0f}bp - 실질 비중 {share_text(ytd30)}")
    print(f"  10년도 같다: 명목 {ytd10.nominal_bp:+.0f}bp 중 실질 {ytd10.real_bp:+.0f}bp, "
          f"BEI {ytd10.bei_bp:+.0f}bp - 실질 비중 {share_text(ytd10)}")
    print("  * 비중이 100%를 넘으면 BEI가 반대로 움직인 것이다. 명목 변화가 0이면 비중은 정의되지 않고, "
          f"|Δ명목|이 {SHARE_MIN_NOMINAL_BP:.0f}bp 미만이면 비율이 커도 정보가 없어 '의미 없음'으로 적는다.")

    # ---------------------------------------------------------------- 4. 2026년 고점
    print("\n=== 2026년 중 고점 ===")
    y2026 = {k: [d for d in days[k] if d.year == 2026] for k in NOMINAL}
    for k in NOMINAL:
        pn, vn = peak(nom[k], y2026[k])
        pr, vr = peak(real[k], y2026[k])
        pb, vb = peak(bei[k], y2026[k])
        print(f"  {k} 명목 고점 {pn} {vn:.2f}%   ({END} 대비 {(nom[k][END] - vn) * 100:+.0f}bp)")
        print(f"  {k} 실질 고점 {pr} {vr:.2f}%   ({END} 대비 {(real[k][END] - vr) * 100:+.0f}bp)")
        print(f"  {k} BEI 고점  {pb} {vb:.2f}%p  ({END} 대비 {(bei[k][END] - vb) * 100:+.0f}bp)")

    # ---------------------------------------------------------------- 5. 30년 TIPS의 표본 내 위치
    print(f"\n=== 30년 실질금리(DFII30)의 표본 내 위치 ({days['30년'][0]} ~ {END}) ===")
    r30 = real["30년"]
    sorted_r30 = sorted(r30[d] for d in days["30년"])
    cur = r30[END]
    pmax, vmax = peak(r30, days["30년"])
    at_or_above = sum(1 for d in days["30년"] if r30[d] >= cur)
    print(f"  {END} {cur:.2f}%  백분위 {percentile_rank(sorted_r30, cur):.1f}  "
          f"(표본 {len(sorted_r30)}일 중 이 값 이상 {at_or_above}일)")
    print(f"  * 백분위 = 표본에서 이 값 '미만'인 날의 비율(%). 동점은 세지 않는다. "
          f"명목−실질 뺄셈의 부동소수점 노이즈를 없애려고 소수 {PERCENTILE_DECIMALS}자리(0.01%)로 "
          f"반올림한 뒤 비교한다. 아래 BEI·스프레드 백분위도 같은 정의다.")
    print(f"  표본 최고 {pmax} {vmax:.2f}%")
    print(f"  표본 중앙값 {quantile(sorted_r30, 0.5):.2f}%  p90 {quantile(sorted_r30, 0.9):.2f}%  "
          f"p99 {quantile(sorted_r30, 0.99):.2f}%")
    top = sorted(days["30년"], key=lambda d: (-r30[d], d))[:TOP_N]
    print(f"  상위 {TOP_N}일: " + ", ".join(f"{d} {r30[d]:.2f}" for d in top))
    print(f"  상위 {TOP_N}일 중 2026년: {sum(1 for d in top if d.year == 2026)}일")
    r10 = real["10년"]
    sorted_r10 = sorted(r10[d] for d in days["10년"])
    p10, v10 = peak(r10, days["10년"])
    print(f"  참고 10년 실질(DFII10) {END} {r10[END]:.2f}%  백분위 {percentile_rank(sorted_r10, r10[END]):.1f}  "
          f"표본 최고 {p10} {v10:.2f}%")

    # ---------------------------------------------------------------- 6. BEI는 움직였는가
    print("\n=== 기대인플레(BEI)의 표본 내 위치 ===")
    for k in NOMINAL:
        b = bei[k]
        sorted_b = sorted(b[d] for d in days[k])
        y = y2026[k]
        lo_d = min(y, key=lambda d: b[d])
        hi_d = max(y, key=lambda d: b[d])
        print(f"  {k} BEI {END} {b[END]:.2f}%p  백분위 {percentile_rank(sorted_b, b[END]):.1f}  "
              f"표본 중앙값 {quantile(sorted_b, 0.5):.2f}%p")
        print(f"       2026년 범위 {b[lo_d]:.2f}({lo_d}) ~ {b[hi_d]:.2f}({hi_d})%p, "
              f"폭 {(b[hi_d] - b[lo_d]) * 100:.0f}bp")

    # ---------------------------------------------------------------- 7. 커브 기울기는 실질에서 왔는가
    print("\n=== 30년 − 10년 스프레드: 명목 vs 실질 ===")
    both = common_days(nom["30년"], real["30년"], nom["10년"], real["10년"],
                       start=SAMPLE_START, end=END)
    nom_sp = spread(nom["30년"], nom["10년"], both)
    real_sp = spread(real["30년"], real["10년"], both)
    bei_sp = spread(bei["30년"], bei["10년"], both)
    print(f"  {'일자':<12}{'명목 30−10':>11}{'실질 30−10':>11}{'BEI 30−10':>11}")
    marks = [on_or_before(both, ref, "커브") for _, ref in windows] + [END]
    for d in marks:
        print(f"  {d!s:<12}{nom_sp[d] * 100:>+9.0f}bp{real_sp[d] * 100:>+9.0f}bp{bei_sp[d] * 100:>+9.0f}bp")
    d0 = marks[0]
    print(f"  연초 이후 명목 스프레드 {(nom_sp[END] - nom_sp[d0]) * 100:+.0f}bp 변화 중 "
          f"실질 {(real_sp[END] - real_sp[d0]) * 100:+.0f}bp, BEI {(bei_sp[END] - bei_sp[d0]) * 100:+.0f}bp")
    sorted_rs = sorted(real_sp[d] for d in both)
    prs, vrs = peak(real_sp, [d for d in both if d.year == 2026])
    print(f"  실질 30−10 {END} {real_sp[END] * 100:+.0f}bp  백분위 {percentile_rank(sorted_rs, real_sp[END]):.1f}  "
          f"2026년 고점 {prs} {vrs * 100:+.0f}bp")

    # ---------------------------------------------------------------- 8. 최근 궤적
    print(f"\n=== 최근 {RECENT_DAYS}영업일 ===")
    print(f"  {'일자':<12}{'30년 명목':>9}{'30년 실질':>9}{'BEI30':>7}{'10년 명목':>9}{'10년 실질':>9}{'BEI10':>7}")
    for d in both[-RECENT_DAYS:]:
        print(f"  {d!s:<12}{nom['30년'][d]:>9.2f}{real['30년'][d]:>9.2f}{bei['30년'][d]:>7.2f}"
              f"{nom['10년'][d]:>9.2f}{real['10년'][d]:>9.2f}{bei['10년'][d]:>7.2f}")


if __name__ == "__main__":
    main()
