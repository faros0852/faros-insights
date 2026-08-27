"""「외국인 주식자금 역대 최대 유출 – 그래도 환율 변동의 11%만 설명한다」 재현 코드.

글: https://faros.co/insights/foreign-equity-outflows-explain-11pct-of-fx/

한국은행 ECOS의 국제수지(301Y013)와 일별 원/달러 환율(731Y001)만 쓴다.

주의 — 국제수지는 확정 전까지 개정된다. 이 스크립트를 나중에 돌리면 글에 실린 숫자와
소수점이 어긋날 수 있다. 그건 코드나 글이 틀린 게 아니라 원자료가 갱신된 것이다.
글 작성 시점은 AS_OF에 박아 두었다.

실행:
    ECOS_API_KEY=... python3 -m analyses.foreign_flows_vs_fx
"""

from __future__ import annotations

from collections import OrderedDict
from datetime import date

from farosdata import EcosClient, pearson_r

# 글을 쓴 날. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 8, 13)

# --- ECOS 코드 -------------------------------------------------------------
BOP = "301Y013"                       # 국제수지 (월)
BOP_ASSET = "BOPF21000000"            # 증권투자(자산) = 내국인의 해외 증권투자
BOP_LIAB = "BOPF22000000"             # 증권투자(부채) = 외국인의 국내 증권투자
BOP_LIAB_EQUITY = "BOPF22100000"      # └ 주식(부채)
BOP_LIAB_DEBT = "BOPF22200000"        # └ 부채성증권(부채)

FX = "731Y001"                        # 원/달러 환율 (일)
FX_ITEM = "0000001"

# 국제수지는 백만달러 단위로 온다. 글은 억달러를 쓴다.
MILLION_TO_100M = 100.0


def _to_100m(series: dict[str, float]) -> dict[str, float]:
    """백만달러 → 억달러."""
    return {k: v / MILLION_TO_100M for k, v in series.items()}


def _parse_day(yyyymmdd: str) -> date:
    """ECOS 일별 시점 문자열(YYYYMMDD)을 날짜로."""
    return date(int(yyyymmdd[:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:8]))


def monthly_fx_average(daily: dict[str, float]) -> "OrderedDict[str, float]":
    """일별 환율을 월평균으로 접는다. 키는 YYYYMM."""
    buckets: OrderedDict[str, list[float]] = OrderedDict()
    for day in sorted(daily):
        buckets.setdefault(day[:6], []).append(daily[day])
    return OrderedDict((m, sum(v) / len(v)) for m, v in buckets.items())


def main() -> None:
    ecos = EcosClient()

    # ---------------------------------------------------------------- 1. 원자료
    # 2015-01부터 받는 이유: 글의 '역대 최대'가 몇 개월을 본 것인지 밝히기 위해서다.
    equity = _to_100m(ecos.series(BOP, "M", "201501", "202607", BOP_LIAB_EQUITY))
    debt = _to_100m(ecos.series(BOP, "M", "201501", "202607", BOP_LIAB_DEBT))
    liab = _to_100m(ecos.series(BOP, "M", "201501", "202607", BOP_LIAB))
    asset = _to_100m(ecos.series(BOP, "M", "201501", "202607", BOP_ASSET))
    fx_daily = ecos.series(FX, "D", "20240101", AS_OF.strftime("%Y%m%d"), FX_ITEM)

    print(f"[원자료] 국제수지 {len(liab)}개월, 환율 {len(fx_daily)}영업일\n")

    # ---------------------------------------------------------------- 2. 월별 내역
    print("=== 외국인의 국내 증권투자 (억달러, +는 유입) ===")
    print(f"{'월':<10}{'주식':>10}{'부채성증권':>13}{'합계':>10}")
    for m in sorted(k for k in liab if k >= "202512"):
        print(f"{m:<10}{equity.get(m, 0):>10.1f}{debt.get(m, 0):>13.1f}{liab[m]:>10.1f}")

    # ---------------------------------------------------------------- 3. 역대 최대
    ranked = sorted(equity.items(), key=lambda kv: kv[1])
    print(f"\n=== 주식(부채) 순유출 상위 6개월 / 관측 {len(equity)}개월 "
          f"({min(equity)}~{max(equity)}) ===")
    for rank, (m, v) in enumerate(ranked[:6], start=1):
        print(f"  {rank}. {m}  {v:>9.1f}")

    # ---------------------------------------------------------------- 4. 환율 설명력
    # 짝짓는 대상은 '유입액 수준'과 '월평균 환율의 전월 대비 변화'다.
    # 환율은 수준이 아니라 변화로 봐야 자금 흐름과 같은 차원이 된다.
    fx_month = monthly_fx_average(fx_daily)
    months = sorted(set(fx_month) & set(liab))
    months = [m for m in months if m >= "202401"]

    def explain(label: str, flow: dict[str, float]) -> None:
        xs, ys = [], []
        for prev, cur in zip(months, months[1:]):
            if cur not in flow:
                continue
            xs.append(flow[cur])
            ys.append(fx_month[cur] - fx_month[prev])
        r = pearson_r(xs, ys)
        print(f"  {label:<24} r={r:+.3f}  R²={r * r:.3f}  (n={len(xs)})")

    print("\n=== 자금 흐름이 월별 환율 변화를 얼마나 설명하는가 ===")
    explain("부채(외국인)만", liab)
    explain("순증권투자(부채-자산)", {m: liab[m] - asset.get(m, 0.0) for m in liab})

    # ---------------------------------------------------------------- 5. 자산 측
    print("\n=== 자산(내국인 해외투자) vs 부채(외국인 국내투자), 억달러 ===")
    print(f"{'월':<10}{'자산':>10}{'부채':>10}")
    for m in sorted(k for k in liab if k >= "202601"):
        print(f"{m:<10}{asset.get(m, 0):>10.1f}{liab[m]:>10.1f}")

    # ---------------------------------------------------------------- 6. 환율 궤적
    latest_day = max(fx_daily)
    latest = fx_daily[latest_day]
    year = {d: v for d, v in fx_daily.items() if d.startswith("2026")}
    high_day = max(year, key=lambda d: year[d])

    print("\n=== 원/달러 궤적 ===")
    print(f"  최신          {latest_day}  {latest:,.1f}원")
    print(f"  2026 고점     {high_day}  {year[high_day]:,.1f}원")
    print(f"  고점 대비     {latest - year[high_day]:+,.1f}원 "
          f"({latest / year[high_day] - 1:+.2%})")

    lower = [d for d in sorted(fx_daily) if d < latest_day and fx_daily[d] < latest]
    if lower:
        last = lower[-1]
        gap = (_parse_day(latest_day) - _parse_day(last)).days
        print(f"  현재보다 낮았던 마지막 날: {last} {fx_daily[last]:,.1f}원 "
              f"→ {gap}일(약 {gap / 30.44:.1f}개월) 만의 최저")

    print("\n  월평균 (2026)")
    prev_avg = None
    for m in [k for k in sorted(fx_month) if k >= "202512"]:
        delta = f"{fx_month[m] - prev_avg:+7.1f}" if prev_avg is not None else "      -"
        print(f"    {m}  {fx_month[m]:>8.1f}원   전월비 {delta}")
        prev_avg = fx_month[m]



if __name__ == "__main__":
    main()
