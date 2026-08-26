"""「코스피가 11% 가까이 빠진 날, 원화가 강해졌다」 재현 코드.

글: https://faros.co/insights/kospi-fx-correlation-breakdown/

한국은행 ECOS의 KOSPI지수(802Y001)와 서울환시 원/달러 종가(731Y003)만 쓴다.

무엇을 재는가 — KOSPI 일간 수익률과 원/달러 일간 변화율의 롤링 상관계수.
'주가가 빠지는 날 원화도 약해진다'(상관 음수)가 교과서 공식이고, 이 부호가
언제 뒤집혔는지를 찾는다.

함정 — 환율은 반드시 종가(731Y003, 15:30) 계열을 쓴다. 흔히 쓰는
매매기준율(731Y001)은 '전 영업일 거래의 가중평균'이라 하루 늦다. 실제로
매매기준율로 같은 계산을 하면 당일 상관이 +0.005로 사라지고, 하루 밀어
corr(KOSPI[t], 기준율[t+1])을 재야 -0.409가 나온다. 같은 '일별 원/달러'라도
어느 계열인지에 따라 상관이 0이 되기도 한다.

실행:
    ECOS_API_KEY=... python3 -m analyses.kospi_fx_correlation
"""

from __future__ import annotations

import math
from datetime import date

from farosdata import EcosClient, pearson_r

# 글을 쓴 날. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 8, 19)

# --- ECOS 코드 -------------------------------------------------------------
KOSPI = "802Y001"                     # 주식시장 (일)
KOSPI_ITEM = "0001000"                # KOSPI지수 종가

FX = "731Y003"                        # 원/달러 시가·고가·저가·종가 (일)
FX_ITEM = "0000003"                   # 종가 15:30 — KOSPI 종가와 같은 시각

START = "20150101"                    # '역대'가 몇 년을 본 것인지 밝히기 위해 길게 받는다.

WINDOWS = (20, 60, 120)               # 롤링 상관 창 (영업일)
CRASH = -0.03                         # 'KOSPI 급락일'의 기준: 일간 -3% 이하


def simple_returns(values: list[float]) -> list[float]:
    """인접 관측치 간 단순 수익률. 뉴스 보도·기존 글(「하루 −12%」)과 같은 기준."""
    return [b / a - 1.0 for a, b in zip(values, values[1:])]


def rolling_corr(xs: list[float], ys: list[float], window: int) -> list[float]:
    """창 크기 window의 롤링 피어슨 상관. 결과 i는 [i-window+1, i] 구간."""
    out: list[float] = []
    for i in range(window - 1, len(xs)):
        out.append(pearson_r(xs[i - window + 1 : i + 1], ys[i - window + 1 : i + 1]))
    return out


def sign_runs(series: list[str], values: list[float]) -> list[tuple[str, str, int, bool]]:
    """부호가 유지된 구간 목록: (시작일, 종료일, 길이, 양수 여부)."""
    runs: list[tuple[str, str, int, bool]] = []
    run_start, run_pos = None, None
    for day, v in zip(series, values):
        pos = v > 0
        if run_pos is None or pos != run_pos:
            if run_pos is not None:
                runs.append((run_start, prev_day, run_len, run_pos))
            run_start, run_pos, run_len = day, pos, 1
        else:
            run_len += 1
        prev_day = day
    if run_pos is not None:
        runs.append((run_start, prev_day, run_len, run_pos))
    return runs


def main() -> None:
    ecos = EcosClient()
    end = AS_OF.strftime("%Y%m%d")

    kospi = ecos.series(KOSPI, "D", START, end, KOSPI_ITEM)
    fx = ecos.series(FX, "D", START, end, FX_ITEM)

    # 두 시계열 모두 있는 날만 쓴다. 휴장일 어긋남을 이렇게 정리한다.
    days = sorted(set(kospi) & set(fx))
    px = [kospi[d] for d in days]
    fxv = [fx[d] for d in days]
    print(f"[원자료] 공통 영업일 {len(days)}일 ({days[0]} ~ {days[-1]})\n")

    k_ret = simple_returns(px)
    f_ret = simple_returns(fxv)
    ret_days = days[1:]

    # 표기 검증용 — 2015년 이후 일간 낙폭 순위.
    worst = sorted(range(len(k_ret)), key=lambda i: k_ret[i])[:5]
    print("=== KOSPI 일간 낙폭 상위 5 ===")
    for rank, i in enumerate(worst, start=1):
        print(f"  {rank}. {ret_days[i]}  {k_ret[i]:+.2%}")
    print()

    # ---------------------------------------------------------------- 1. 전체 표본
    r_all = pearson_r(k_ret, f_ret)
    print(f"=== 전체 표본 일간 상관 (KOSPI 수익률 vs 원/달러 변화율) ===")
    print(f"  {ret_days[0]}~{ret_days[-1]}  r={r_all:+.3f}  (n={len(k_ret)})")

    print("\n  연도별 (해당 연도 일간 수익률로 계산)")
    for year in range(2015, 2027):
        idx = [i for i, d in enumerate(ret_days) if d.startswith(str(year))]
        if len(idx) < 30:
            continue
        r = pearson_r([k_ret[i] for i in idx], [f_ret[i] for i in idx])
        print(f"    {year}  r={r:+.3f}  (n={len(idx)})")

    # ---------------------------------------------------------------- 2. 롤링 상관
    print("\n=== 롤링 상관 최신값 ===")
    latest: dict[int, float] = {}
    for w in WINDOWS:
        rc = rolling_corr(k_ret, f_ret, w)
        latest[w] = rc[-1]
        print(f"  {w:>3}일  r={rc[-1]:+.3f}   (기준일 {ret_days[-1]})")

    # 60일 상관이 2026년에 어떻게 풀렸는지 — 각 월의 마지막 관측일 기준.
    w = 60
    rc = rolling_corr(k_ret, f_ret, w)
    rc_days = ret_days[w - 1 :]
    print("\n  60일 상관, 2026년 월말 궤적")
    for month in ("202601", "202602", "202603", "202604", "202605", "202606", "202607", "202608"):
        idx = [i for i, d in enumerate(rc_days) if d.startswith(month)]
        if idx:
            i = idx[-1]
            print(f"    {rc_days[i]}  r={rc[i]:+.3f}")

    # 현재 60일 상관이 역사적으로 얼마나 이례적인가.
    weaker = sum(1 for v in rc if v > rc[-1])
    print(f"\n  현재(60일 r={rc[-1]:+.3f})보다 상관이 약했던 날: "
          f"{weaker}/{len(rc)}일 ({weaker / len(rc):.1%})")

    # ---------------------------------------------------------------- 3. 부호 반전 여부
    # 부호 자체는 뒤집힌 적이 없다는 사실도 결과다. 글에서 '반전'이 아니라
    # '붕괴/해제'라고 쓰는 근거가 이 절이다.
    runs = sign_runs(rc_days, rc)
    cur = runs[-1]
    print(f"\n=== 60일 상관 부호 구간 ===")
    print(f"  현재 구간: {cur[0]} ~ {cur[1]}  {'양(+)' if cur[3] else '음(−)'}  {cur[2]}영업일째")
    pos_runs = sorted((r for r in runs if r[3]), key=lambda r: -r[2])
    print(f"  양(+) 구간: 전체 {len(pos_runs)}회, 최장 {max((r[2] for r in pos_runs), default=0)}영업일 "
          f"— 부호가 뒤집혀 오래 머문 적은 없다")

    # ---------------------------------------------------------------- 4. 급락일의 환율
    crash_idx = [i for i, r in enumerate(k_ret) if r <= CRASH]
    up = [i for i in crash_idx if f_ret[i] > 0]
    print(f"\n=== KOSPI 일간 {CRASH:.0%} 이하 급락일의 당일 환율 ===")
    print(f"  전체 {len(crash_idx)}일 중 원/달러 상승(원화 약세) {len(up)}일 "
          f"({len(up) / len(crash_idx):.0%})")
    print(f"  급락일 평균 원/달러 변화율 {sum(f_ret[i] for i in crash_idx) / len(crash_idx):+.2%}")

    def crash_stats(label: str, lo: str, hi: str) -> None:
        idx = [i for i in crash_idx if lo <= ret_days[i] < hi]
        if not idx:
            return
        n_up = sum(1 for i in idx if f_ret[i] > 0)
        avg = sum(f_ret[i] for i in idx) / len(idx)
        print(f"  {label:<26} {len(idx):>3}일  원화 약세 {n_up}일  평균 {avg:+.2%}")

    print("\n  기간별 — 6월에 금이 가고 7월에 뒤집힌다")
    crash_stats("2015-01 ~ 2025-12", "20150101", "20260101")
    crash_stats("2026-01 ~ 2026-05", "20260101", "20260601")
    crash_stats("2026-06", "20260601", "20260701")
    crash_stats("2026-07 ~", "20260701", "99999999")

    # -5% 초과 폭락일 중 원화가 오히려 강해진 날 — 전부 언제인가.
    big = [i for i, r in enumerate(k_ret) if r <= -0.05 and f_ret[i] <= 0]
    total_big = sum(1 for r in k_ret if r <= -0.05)
    print(f"\n  KOSPI -5% 이하 폭락일 {total_big}일 중 원/달러가 오르지 않은 날 {len(big)}일")
    for i in big:
        print(f"    {ret_days[i]}  KOSPI {k_ret[i]:+.2%}  원/달러 {f_ret[i]:+.2%}")

    recent = [i for i in crash_idx if ret_days[i] >= "20260101"]
    print(f"\n  2026년 급락일 {len(recent)}일 전체")
    for i in recent:
        print(f"    {ret_days[i]}  KOSPI {k_ret[i]:+.2%}  원/달러 {f_ret[i]:+.2%}")

    # ---------------------------------------------------------------- 4b. 매매기준율 함정 검산
    # 모듈 머리말에 적은 함정을 실제 출력으로 남긴다. 매매기준율(731Y001)은 전
    # 영업일 거래의 가중평균이라, 당일로 짝지으면 상관이 사라지고 하루 당겨야
    # 되살아난다.
    mar = ecos.series("731Y001", "D", START, end, "0000001")
    m_days = sorted(set(kospi) & set(mar))
    m_px = [kospi[d] for d in m_days]
    m_fx = [mar[d] for d in m_days]
    mk = simple_returns(m_px)
    mf = simple_returns(m_fx)
    print("\n=== 매매기준율(731Y001)로 재면 ===")
    print(f"  당일 짝짓기            r={pearson_r(mk, mf):+.3f}")
    print(f"  기준율을 하루 당겨 짝짓기  r={pearson_r(mk[:-1], mf[1:]):+.3f}")

    # ---------------------------------------------------------------- 5. 변동성 대비
    # 주식 변동성은 폭발했는데 환율 변동성은 어떤가 — 월별 일간 표준편차.
    def monthly_std(rets: list[float], month: str) -> float | None:
        vals = [r for r, d in zip(rets, ret_days) if d.startswith(month)]
        if len(vals) < 5:
            return None
        mean = sum(vals) / len(vals)
        return math.sqrt(sum((v - mean) ** 2 for v in vals) / (len(vals) - 1))

    print("\n=== 월별 일간 변동성 (표준편차) ===")
    print(f"  {'월':<10}{'KOSPI':>8}{'원/달러':>9}{'배율':>7}")
    for month in ("202601", "202602", "202603", "202604", "202605", "202606", "202607", "202608"):
        ks, fs = monthly_std(k_ret, month), monthly_std(f_ret, month)
        if ks is None or fs is None:
            continue
        print(f"  {month:<10}{ks:>8.2%}{fs:>9.2%}{ks / fs:>7.1f}")

    # ---------------------------------------------------------------- 5. 최근 궤적
    print("\n=== 최근 10영업일 ===")
    print(f"  {'일자':<10}{'KOSPI':>10}{'수익률':>9}{'원/달러':>10}{'변화율':>9}")
    for i in range(len(ret_days) - 10, len(ret_days)):
        print(f"  {ret_days[i]:<10}{px[i + 1]:>10.2f}{k_ret[i]:>+9.2%}"
              f"{fxv[i + 1]:>10.1f}{f_ret[i]:>+9.2%}")


if __name__ == "__main__":
    main()
