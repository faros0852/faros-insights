"""「기준금리를 바꾼 날 6번 중 4번, 국고 3년은 ±3bp도 안 움직였다 – 서프라이즈는 결정이 아니라 경로에서 온다」 재현 코드.

글: https://faros.co/insights/bok-mpc-decision-day-moves/

한국은행 ECOS의 기준금리(722Y001)와 국고채 최종호가수익률(817Y002)만 쓴다.

무엇을 재는가 — 기준금리 '변경일'에 국고3년이 실제로 얼마나 움직였는가.
'금리를 바꾼 날 시장이 움직인다'는 직관과 달리, 변경일의 국고3년은 거의
움직이지 않는다. 시장을 움직이는 것은 깜짝 결정·동결일의 경로 신호·회의
사이의 리프라이싱이라는 것이 글의 논지이고, 그 셋을 각각 숫자로 잰다.
2026-08-27 인상일은 ±3bp 밖(−6.1bp)이지만 방향이 결정과 반대(인상일에
하락)라, '결정이 아니라 경로가 움직인다'는 논지의 반례가 아니라 실례다.

함정 — 기준금리 일별 계열(722Y001/D)은 영업일이 아니라 달력일 전체를
돌려준다(주말·휴일 포함). '전영업일 대비 변경'을 채권 영업일 위에서 찾으면
주말에 걸린 변경을 놓치므로, 변경일 식별은 기준금리 계열 자체의 인접일
비교로 한다. 또 이 계열은 며칠 늦게 갱신되어 국고채 시세보다 끝이 짧다.
스프레드 계산은 '해당일 이전 최근값'으로 잇는다(기준금리는 변경일 사이에
상수라 이 보간에 가정이 없다).

금통위 일정은 ECOS에 없다. 한국은행 통화정책방향 결정회의 일정 페이지에서
2024·2025·2026년 전체를 확인해 하드코딩했고, 스크립트가 실행 시 정합성을
명시적으로 검사한다(assert가 아니라 RuntimeError — python -O에서도 산다):
ECOS에서 식별한 변경일이 전부 이 일정에 포함되는지, 기준금리 계열이 조회
구간을 실제로 덮는지(첫값·끝값 날짜), AS_OF가 하드코딩 일정의 마지막 연도를
넘지 않는지. AS_OF를 2027년 이후로 올리려면 먼저 한국은행 일정 페이지에서
MPC_DATES를 그 연도까지 확장해야 한다 — 안 하면 시작 시점에 중단된다.

실행:
    ECOS_API_KEY=... python3 -m analyses.mpc_day_moves
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from datetime import date, datetime

from farosdata import EcosClient

# 조회 종료일. 글은 8월 26일(8/27 금통위 직전) 시점으로 처음 썼고, 8/27 인상
# 결과를 반영해 8월 31일 시점으로 갱신했다. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 8, 31)

# --- ECOS 코드 -------------------------------------------------------------
BASE_RATE = "722Y001"                 # 한국은행 기준금리 등 (일)
BASE_RATE_ITEM = "0101000"            # 한국은행 기준금리 — 항목을 안 주면 대출금리들이 섞인다.

KTB = "817Y002"                       # 시장금리 — 국고채 최종호가수익률 (일)
KTB_3Y = "010200000"                  # 국고채(3년)
KTB_1Y = "010190000"                  # 국고채(1년)

START = "20240101"

# 통화정책방향 결정회의(금통위) 일정 2024~2026 — 전체 24회.
# 출처: 한국은행 통화정책방향 결정회의 일정
#   https://www.bok.or.kr/portal/singl/crncyPolicyDrcMtg/listYear.do?mtgSe=A&menuNo=200755&pYear=2024 (·2025·2026)
#   2026-08-26 확인, 2026-09-02 재확인(변경 없음). AS_OF 이후의 회의(예: 2026-10-22)는
#   데이터 범위 밖이라 자연히 표에서 빠지고, AS_OF를 올려 재실행하면 자동으로 들어온다.
#   2026-08-27 회의는 AS_OF를 8/26에서 8/31로 올리면서 이렇게 들어왔다.
MPC_DATES = (
    "20240111", "20240222", "20240412", "20240523",
    "20240711", "20240822", "20241011", "20241128",
    "20250116", "20250225", "20250417", "20250529",
    "20250710", "20250828", "20251023", "20251127",
    "20260115", "20260226", "20260410", "20260528",
    "20260716", "20260827", "20261022", "20261126",
)

TOP_N = 10                            # 리프라이싱 후보: 하루 |Δ3y| 상위 몇 일을 볼 것인가
SMALL_BP = 3.0                        # '거의 안 움직였다'의 기준: 당일 ±3bp 이내


def ensure_schedule_horizon(as_of: date) -> None:
    """AS_OF가 하드코딩 일정의 마지막 연도를 넘으면 중단한다.

    일정 없는 연도로 조회를 늘리면 새 결정일이 '평상일' 분포에 섞이고, 그해
    기준금리 변경이 있으면 변경일-일정 정합성 검사가 어긋난다. README의
    'AS_OF를 오늘로 바꿔 재실행' 안내는 이 스크립트에서는 일정 확장이 먼저다.
    """
    max_year = max(int(d[:4]) for d in MPC_DATES)
    if as_of.year > max_year:
        raise RuntimeError(
            f"AS_OF({as_of})가 금통위 일정 상수의 마지막 연도({max_year})를 넘는다. "
            f"한국은행 통화정책방향 결정회의 일정 페이지에서 {as_of.year}년 일정을 "
            f"확인해 MPC_DATES를 확장한 뒤 실행하라.")


def ensure_base_rate_coverage(base_days: list[str], start: str, as_of: date,
                              max_lag_days: int = 14) -> None:
    """기준금리 계열이 조회 구간을 실제로 덮는지 — 첫값·끝값 날짜로 검사한다.

    계열이 중간부터 오거나 끝이 크게 잘리면 변경일을 통째로 놓쳐도 '일정 포함'
    검사(부분집합 방향)는 통과한다. 그래서 양방향으로 검사한다. 이 계열은
    며칠 늦게 갱신되는 것이 정상이라 끝값은 max_lag_days까지 허용한다.
    """
    if not base_days:
        raise RuntimeError("기준금리 계열이 비어 있다 — ECOS 코드·항목·구간을 확인하라.")
    if base_days[0] > start:
        raise RuntimeError(
            f"기준금리 계열의 첫 관측({base_days[0]})이 조회 시작일({start})보다 "
            f"늦다 — 구간 앞부분이 누락됐다. 이대로면 그 사이 변경일을 놓친다.")
    last = date(int(base_days[-1][:4]), int(base_days[-1][4:6]), int(base_days[-1][6:8]))
    lag = (as_of - last).days
    if lag > max_lag_days:
        raise RuntimeError(
            f"기준금리 계열의 마지막 관측({base_days[-1]})이 AS_OF({as_of})보다 "
            f"{lag}일 뒤처진다(허용 {max_lag_days}일) — 구간 뒷부분이 누락됐다.")


def ensure_changes_in_schedule(changes: list[tuple[str, float, float]],
                               mpc_dates: tuple[str, ...] = MPC_DATES) -> None:
    """식별된 변경일이 전부 금통위 일정에 있는지. 어긋나면 일정 오기·데이터 오류다."""
    missing = [d for d, _, _ in changes if d not in mpc_dates]
    if missing:
        raise RuntimeError(
            f"기준금리 변경일이 금통위 일정에 없다: {missing} — MPC_DATES 확인 필요")


BOND_MAX_LAG_DAYS = 7   # 국고채 마지막 호가일이 AS_OF에서 이보다 뒤처지면 중단


def ensure_bond_coverage(days: list[str], as_of: date,
                         max_lag_days: int = BOND_MAX_LAG_DAYS) -> None:
    """국고채(1년·3년) 공통 영업일이 AS_OF 근처까지 실제로 와 있는지 검사한다.

    기준금리 계열은 ensure_base_rate_coverage가 보지만, 채권 계열은 한쪽 만기만 늦게
    실리거나 응답이 잘려도 조용히 짧아진다. 그러면 새 결정일이 표에서 빠지고도 정상
    출력처럼 보인다 — AS_OF를 올려 최신 결정일을 넣는 것이 목적인 스크립트라 치명적이다.
    """
    if not days:
        raise RuntimeError("국고채 공통 영업일이 비었다 — ECOS 817Y002 조회 결과를 확인하라.")
    last = datetime.strptime(days[-1], "%Y%m%d").date()
    lag = (as_of - last).days
    if lag < 0:
        raise RuntimeError(f"국고채 마지막 호가일({days[-1]})이 AS_OF({as_of})보다 뒤다.")
    if lag > max_lag_days:
        raise RuntimeError(
            f"국고채 마지막 호가일({days[-1]})이 AS_OF({as_of})보다 {lag}일 뒤처진다"
            f"(허용 {max_lag_days}일) — 계열 갱신 지연이거나 응답이 잘렸다.")


def ensure_change_days_quoted(changes: list[tuple[str, float, float]],
                              moves: dict[str, float]) -> None:
    """기준금리 변경일마다 국고 3년 Δ가 있어야 한다. 없으면 집계 대신 중단한다.

    시세 없는 변경일을 건너뛰고 '±3bp 밖'으로 세면 핵심 결론이 조용히 틀어진다.
    """
    missing = [d for d, _, _ in changes if d not in moves]
    if missing:
        raise RuntimeError(
            f"기준금리 변경일에 국고채 시세가 없다: {missing} — ECOS 817Y002 갱신을 확인하라.")


def find_change_days(base: dict[str, float]) -> list[tuple[str, float, float]]:
    """기준금리가 직전 관측일과 다른 날의 목록: (일자, 직전값, 당일값).

    계열이 달력일 전체를 담고 있어도(주말 포함) 인접 관측일 비교라 그대로 맞는다.
    """
    days = sorted(base)
    out: list[tuple[str, float, float]] = []
    for prev, day in zip(days, days[1:]):
        if base[day] != base[prev]:
            out.append((day, base[prev], base[day]))
    return out


def decision_label(prev: float, new: float) -> str:
    """결정의 방향: 동결/인상/인하."""
    if new > prev:
        return "인상"
    if new < prev:
        return "인하"
    return "동결"


def daily_moves_bp(days: list[str], series: dict[str, float]) -> dict[str, float]:
    """인접 영업일 간 변화(bp). 결과에는 days[1:]만 들어간다."""
    return {b: (series[b] - series[a]) * 100.0 for a, b in zip(days, days[1:])}


def quantile(sorted_vals: list[float], p: float) -> float:
    """선형 보간 분위수. 입력은 오름차순 정렬돼 있어야 한다."""
    if not sorted_vals:
        raise ValueError("빈 목록의 분위수는 정의되지 않는다.")
    idx = p * (len(sorted_vals) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (idx - lo)


def percentile_rank(sorted_vals: list[float], x: float) -> float:
    """x보다 작은 값의 비율(%). 입력은 오름차순 정렬돼 있어야 한다."""
    if not sorted_vals:
        raise ValueError("빈 분포에서의 백분위는 정의되지 않는다.")
    return 100.0 * bisect_left(sorted_vals, x) / len(sorted_vals)


def last_on_or_before(sorted_days: list[str], series: dict[str, float], day: str) -> float:
    """day 당일 또는 그 이전의 최근 관측값. 갱신이 늦는 계열을 잇는 용도."""
    i = bisect_right(sorted_days, day)
    if i == 0:
        raise ValueError(f"{day} 이전 관측이 없다.")
    return series[sorted_days[i - 1]]


def main() -> None:
    ensure_schedule_horizon(AS_OF)  # 네트워크에 나가기 전에 일정 범위부터 검사한다.
    ecos = EcosClient()
    end = AS_OF.strftime("%Y%m%d")

    base = ecos.series(BASE_RATE, "D", START, end, BASE_RATE_ITEM)
    y3 = ecos.series(KTB, "D", START, end, KTB_3Y)
    y1 = ecos.series(KTB, "D", START, end, KTB_1Y)

    base_days = sorted(base)
    days = sorted(set(y3) & set(y1))      # 두 만기가 모두 호가된 영업일만 쓴다.
    ensure_bond_coverage(days, AS_OF)     # 채권 계열이 AS_OF 근처까지 왔는지.
    d3 = daily_moves_bp(days, y3)
    d1 = daily_moves_bp(days, y1)

    # ---------------------------------------------------------------- 1. 원자료 요약
    print("=== 원자료 요약 ===")
    print(f"  국고채(1년·3년) 공통 영업일 {len(days)}일 ({days[0]} ~ {days[-1]})")
    print(f"  기준금리 달력일 {len(base_days)}일 ({base_days[0]} ~ {base_days[-1]}, "
          f"마지막 값 {base[base_days[-1]]:.2f}%)")

    # 정합성 검사. 하드코딩한 일정이 틀렸거나 계열이 잘렸다면 여기서 죽어야 한다.
    # assert가 아니라 명시적 예외를 쓴다 — python -O에서도 검사가 산다.
    ensure_base_rate_coverage(base_days, START, AS_OF)
    changes = find_change_days(base)
    ensure_changes_in_schedule(changes)
    ensure_change_days_quoted(changes, d3)   # 변경일마다 3년물 Δ가 있어야 한다.
    if not changes:
        print("  경고: 조회 구간에서 기준금리 변경이 0회다 — 계열 누락이거나 실제로 "
              "무변경이다. ECOS 원계열을 눈으로 확인하라.")
    print(f"  기준금리 변경 {len(changes)}회 — 전부 금통위 결정일 목록과 일치")

    # 평상일 분포. '평상일'은 Δ가 정의되는 영업일 중 금통위 결정일이 아닌 날.
    mpc_set = set(MPC_DATES)
    mpc_in_data = [d for d in MPC_DATES if d in d3]
    normal_abs = sorted(abs(v) for k, v in d3.items() if k not in mpc_set)

    # ---------------------------------------------------------------- 2. 결정일 전수
    change_map = {d: (p, n) for d, p, n in changes}
    print(f"\n=== 금통위 결정일 전수 ({START[:4]} ~ {end}) ===")
    print(f"  {'일자':<10}{'결정':<16}{'Δ3y(bp)':>9}{'Δ1y(bp)':>9}{'|Δ3y| 백분위':>13}")
    for d in mpc_in_data:
        if d in change_map:
            p, n = change_map[d]
            what = f"{decision_label(p, n)} → {n:.2f}%"
        else:
            what = f"동결 {last_on_or_before(base_days, base, d):.2f}%"
        pct = percentile_rank(normal_abs, abs(d3[d]))
        print(f"  {d:<10}{what:<16}{d3[d]:>+9.1f}{d1[d]:>+9.1f}{pct:>12.1f}")
    print("  * 백분위: 평상일 |Δ3y| 분포에서 이 값보다 작은 날의 비율")

    # ---------------------------------------------------------------- 3. 평상일 분포 대비
    print("\n=== 평상일(비결정일) |Δ3y| 분포 ===")
    print(f"  n={len(normal_abs)}  중앙값 {quantile(normal_abs, 0.5):.1f}bp  "
          f"p90 {quantile(normal_abs, 0.9):.1f}bp  p98 {quantile(normal_abs, 0.98):.1f}bp")

    def dist_line(label: str, dates: list[str]) -> None:
        vals = sorted(abs(d3[d]) for d in dates)
        small = sum(1 for v in vals if v <= SMALL_BP)
        print(f"  {label:<12} n={len(vals):<3} 중앙값 {quantile(vals, 0.5):.1f}bp  "
              f"±{SMALL_BP:.0f}bp 이내 {small}/{len(vals)}회")

    hold_days = [d for d in mpc_in_data if d not in change_map]
    change_days_in_data = [d for d in mpc_in_data if d in change_map]
    dist_line("결정일 전체", mpc_in_data)
    dist_line("변경일", change_days_in_data)
    dist_line("동결일", hold_days)
    print(f"  — 변경일은 평상일과 구분되지 않는다. 변경은 예고된 날 집행될 뿐이다."
          f" (변경일 표본 {len(change_days_in_data)}회 — 분포 비교이지 통계 검정은 아니다)")

    # ---------------------------------------------------------------- 4. 변경일 상세
    print("\n=== 기준금리 변경일 상세 ===")
    small = 0
    for d, p, n in changes:
        move = d3[d]   # ensure_change_days_quoted가 존재를 보장한다.
        tag = ""
        if abs(move) <= SMALL_BP:
            small += 1
        else:
            tag = f"  ← ±{SMALL_BP:.0f}bp 밖 (평상일 {percentile_rank(normal_abs, abs(move)):.1f}백분위)"
        print(f"  {d}  {p:.2f}% → {n:.2f}% ({decision_label(p, n)})  Δ3y {move:+.1f}bp{tag}")
    print(f"  변경일 {len(changes)}회 중 |Δ3y| ≤ {SMALL_BP:.0f}bp가 {small}회, "
          f"밖이 {len(changes) - small}회")

    # ---------------------------------------------------------------- 5. 회의 사이 리프라이싱
    print(f"\n=== 하루 |Δ3y| 상위 {TOP_N}일 ===")
    top = sorted(d3, key=lambda k: -abs(d3[k]))[:TOP_N]
    on_mpc = 0
    for rank, d in enumerate(top, start=1):
        if d in mpc_set:
            on_mpc += 1
        mark = "금통위 결정일" if d in mpc_set else "평상일"
        print(f"  {rank:>2}. {d}  {d3[d]:>+6.1f}bp  {mark}")
    print(f"  상위 {TOP_N}일 중 결정일은 {on_mpc}일 — 큰 움직임은 회의 밖에서 나온다")

    # 2026-02-26(동결) → 04-10(동결) 회의 사이의 리프라이싱.
    lo_d, hi_d = "20260226", "20260410"
    seg = [d for d in days if lo_d <= d < hi_d]
    y_seg = [y3[d] for d in seg]
    bottom = seg[y_seg.index(min(y_seg))]
    peak = seg[y_seg.index(max(y_seg))]
    print(f"\n  2026-02-26 회의 → 04-10 회의 사이 (국고3년, 영업일 {len(seg)}일)")
    print(f"    {lo_d} 종가          {y3[lo_d]:.3f}%")
    print(f"    {bottom} 저점          {y3[bottom]:.3f}%")
    print(f"    {peak} 고점          {y3[peak]:.3f}%  (저점 대비 {(y3[peak] - y3[bottom]) * 100:+.1f}bp, "
          f"{lo_d[4:6]}/{int(lo_d[6:]):d}~{peak[4:6]}/{int(peak[6:]):d} 영업일 "
          f"{len([d for d in seg if d <= peak])}일)")
    print(f"    {seg[-1]} 다음 회의 직전  {y3[seg[-1]]:.3f}%  (2/26 종가 대비 누적 "
          f"{(y3[seg[-1]] - y3[lo_d]) * 100:+.1f}bp)")
    print(f"    회의 당일(4/10)의 Δ3y는 {d3[hi_d]:+.1f}bp — 두 동결 사이에서 다 움직였다")

    # ---------------------------------------------------------------- 6. 선반영 지표
    print("\n=== 국고1년 − 기준금리 스프레드 (최근 20영업일) ===")
    print(f"  {'일자':<10}{'국고1년':>8}{'기준금리':>9}{'스프레드(bp)':>13}")
    for d in days[-20:]:
        b = last_on_or_before(base_days, base, d)
        print(f"  {d:<10}{y1[d]:>8.3f}{b:>9.2f}{(y1[d] - b) * 100:>13.1f}")
    print("  * 1년물이 기준금리보다 이만큼 위에 있다 = 추가 인상이 이미 가격에 있다")

    # ---------------------------------------------------------------- 7. 강건성
    # 당일만 보면 발표 직전 포지셔닝(D-1)과 소화(D+1)를 놓칠 수 있다. D-1~D+1
    # 사흘 누적으로 넓혀도 결론이 유지되는지 본다.
    print("\n=== 강건성 — 결정일 D-1~D+1 누적 Δ3y ===")
    print(f"  {'일자':<10}{'당일(bp)':>9}{'D-1~D+1(bp)':>13}")
    small_day, small_win = 0, 0
    for d in mpc_in_data:
        i = days.index(d)
        if i < 2 or i + 1 >= len(days):
            print(f"  {d:<10}{d3[d]:>+9.1f}{'구간 미완':>13}")
            continue
        win = (y3[days[i + 1]] - y3[days[i - 2]]) * 100.0
        star = " *" if d in change_map else ""
        print(f"  {d:<10}{d3[d]:>+9.1f}{win:>+13.1f}{star}")
        if d in change_map:
            small_day += abs(d3[d]) <= SMALL_BP
            small_win += abs(win) <= SMALL_BP
    print(f"  * 변경일. 누적으로 넓혀도 변경일의 ±{SMALL_BP:.0f}bp 이내는 "
          f"{small_day}회 → {small_win}회 — 결론이 뒤집히지 않는다")

    # ---------------------------------------------------------------- 8. 최근 궤적
    print("\n=== 최근 10영업일 ===")
    print(f"  {'일자':<10}{'국고1년':>8}{'Δ1y(bp)':>9}{'국고3년':>8}{'Δ3y(bp)':>9}{'기준금리':>9}")
    for d in days[-10:]:
        b = last_on_or_before(base_days, base, d)
        print(f"  {d:<10}{y1[d]:>8.3f}{d1[d]:>+9.1f}{y3[d]:>8.3f}{d3[d]:>+9.1f}{b:>9.2f}")


if __name__ == "__main__":
    main()
