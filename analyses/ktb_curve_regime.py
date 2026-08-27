"""「일본 10년물 6% 전망 – 그런데 국고채 커브는 이미 6월 9일에 국면을 바꿨다」 재현 코드.

글: https://faros.co/insights/ktb-curve-regime-shift-june-9/

한국은행 ECOS 시장금리(817Y002)와 FRED 일본 장기국채금리만 쓴다.

이 분석의 출발점은 만기 확인이다. 국가 간 금리를 비교할 때 계열의 만기를 확인하지
않으면 서로 다른 만기를 나란히 놓고 "얼마나 더 올랐다"를 말하게 된다. 그래서
main()은 FRED에 시리즈 제목부터 물어본다.

실행:
    ECOS_API_KEY=... FRED_API_KEY=... python3 -m analyses.ktb_curve_regime
"""

from __future__ import annotations

from datetime import date

from farosdata import EcosClient, FredClient

AS_OF = date(2026, 8, 13)

# 글을 쓴 날(AS_OF)과 그날 쓸 수 있었던 최신 국고채 관측일은 다르다. 당일 금리는 장이
# 끝나야 반영되므로 8월 13일 오전에 볼 수 있는 마지막 시세는 8월 12일 자다.
# 이 값을 최신일로 두지 않고 고정해야 글의 스냅샷이 그대로 재현된다.
# 현재 시세로 보고 싶으면 AS_OF.strftime("%Y%m%d")로 바꿔 실행한다.
DATA_END = "20260812"

RATES = "817Y002"  # 시장금리 (일)
KTB = {
    "3년": "010200000",
    "10년": "010210000",
    "20년": "010220000",
    "30년": "010230000",
    "50년": "010240000",
}

# OECD 'Long-Term Government Bond Yields: 10-Year' 일본 계열 (월)
JGB_SERIES = "IRLTLT01JPM156N"

# 일본 계열의 최신 관측치에 맞춘 비교 창. 양쪽을 같은 구간으로 잘라야 비교가 성립한다.
WINDOW_START = "20250731"
WINDOW_END = "20260630"

# 국면 전환 판정: 스프레드가 플러스로 돌아선 뒤 이만큼 연속으로 유지되면
# 하루짜리 흔들림이 아니라 국면이 바뀐 것으로 본다.
REGIME_CONFIRM_DAYS = 5


class DataUnavailable(RuntimeError):
    """분석에 필요한 관측치가 원본에 없는 경우.

    원자료가 없으면 조용히 넘어가지 않고 여기서 멈춘다. 없는 값을 0이나 직전 값으로
    메우면 글의 숫자와 어긋난 결과가 정상인 척 출력되고, 그게 가장 나쁜 실패다.
    """


def on_or_before(series: dict[str, float], ref: str) -> tuple[str, float] | None:
    """``ref`` 이하 시점 중 가장 최근 관측치. 휴장일을 피해 실제 거래일을 잡는다."""
    days = [d for d in sorted(series) if d <= ref]
    return (days[-1], series[days[-1]]) if days else None


def require_on_or_before(series: dict[str, float], ref: str, label: str) -> tuple[str, float]:
    """``on_or_before``와 같되 관측치가 없으면 명확한 예외를 던진다."""
    obs = on_or_before(series, ref)
    if obs is None:
        raise DataUnavailable(f"{label}: {ref} 이하 관측치가 없다. 조회 구간이나 항목 코드를 확인하라.")
    return obs


def require_month(series: dict[date, float], key: date, label: str) -> float:
    """월 단위 계열에서 특정 시점 값을 꺼낸다. 없으면 명확한 예외를 던진다."""
    if key not in series:
        raise DataUnavailable(
            f"{label}: {key} 관측치가 없다. 원본이 해당 월을 결측으로 두었거나 발표가 늦어졌을 수 있다."
        )
    return series[key]


def main() -> None:
    ecos = EcosClient()
    fred = FredClient()

    start = "20240101"
    end = DATA_END
    curve = {label: ecos.series(RATES, "D", start, end, code) for label, code in KTB.items()}
    jgb = fred.series(JGB_SERIES, start="2024-01-01")

    # ---------------------------------------------------------------- 1. 만기 확인
    print("=== 비교 대상의 정의부터 ===")
    print(f"  FRED {JGB_SERIES}")
    print(f"    → {fred.title(JGB_SERIES)}")
    print("  즉 일본 쪽은 10년물이다. 국고채 30년과 나란히 놓으면 만기가 어긋난다.\n")

    # ---------------------------------------------------------------- 2. 맞춘 비교
    jp_start = require_month(jgb, date(2025, 7, 1), "일본 10년")
    jp_end = require_month(jgb, date(2026, 6, 1), "일본 10년")
    k10_s = require_on_or_before(curve["10년"], WINDOW_START, "국고채 10년")
    k10_e = require_on_or_before(curve["10년"], WINDOW_END, "국고채 10년")
    k30_s = require_on_or_before(curve["30년"], WINDOW_START, "국고채 30년")
    k30_e = require_on_or_before(curve["30년"], WINDOW_END, "국고채 30년")

    print("=== 2025-07 → 2026-06, 같은 창으로 ===")
    print(f"{'만기':<14}{'시작':>10}{'종료':>10}{'변화':>10}")
    print(f"{'일본 국채 10년':<14}{jp_start:>10.2f}{jp_end:>10.2f}{(jp_end - jp_start) * 100:>9.0f}bp")
    print(f"{'국고채 10년':<14}{k10_s[1]:>10.3f}{k10_e[1]:>10.3f}{(k10_e[1] - k10_s[1]) * 100:>9.0f}bp")
    print(f"{'국고채 30년':<14}{k30_s[1]:>10.3f}{k30_e[1]:>10.3f}{(k30_e[1] - k30_s[1]) * 100:>9.0f}bp")

    same_maturity = ((k10_e[1] - k10_s[1]) - (jp_end - jp_start)) * 100
    term_premium = ((k30_e[1] - k30_s[1]) - (k10_e[1] - k10_s[1])) * 100
    print(f"\n  같은 만기(10년) 격차          {same_maturity:+.0f}bp  ← 국가 간 비교로 말할 수 있는 전부")
    print(f"  국고채 10년→30년 추가 상승    {term_premium:+.0f}bp  ← 한국 커브 내부의 몫")

    # ---------------------------------------------------------------- 3. 스프레드 궤적
    print("\n=== 30년 − 10년 스프레드 ===")
    for ref in ("20250813", "20251113", "20260213", "20260513", "20260630", end):
        a, b = on_or_before(curve["30년"], ref), on_or_before(curve["10년"], ref)
        if not a or not b:
            continue
        print(f"  {a[0]}  30y {a[1]:.3f}%  10y {b[1]:.3f}%  spread {(a[1] - b[1]) * 100:+.0f}bp")

    # ---------------------------------------------------------------- 4. 국면 전환일
    days = [d for d in sorted(curve["30년"]) if d in curve["10년"] and d >= "20260101"]
    spread = [(d, (curve["30년"][d] - curve["10년"][d]) * 100) for d in days]
    flipped = next(
        (
            d
            for i, (d, v) in enumerate(spread)
            if v > 0 and all(x > 0 for _, x in spread[i : i + REGIME_CONFIRM_DAYS])
        ),
        None,
    )
    print(f"\n  플러스로 돌아선 뒤 {REGIME_CONFIRM_DAYS}영업일 연속 유지된 첫날: {flipped}")

    # ---------------------------------------------------------------- 5. 초장기 혹
    latest = max(curve["30년"])
    print(f"\n=== 커브 스냅샷 ({latest}) ===")
    for label in KTB:
        obs = on_or_before(curve[label], latest)
        print(f"  {label:<5} {obs[1]:.3f}%" if obs else f"  {label:<5} (없음)")

    both = [d for d in sorted(curve["50년"]) if d in curve["30년"] and d.startswith("2026")]
    inverted = [d for d in both if curve["50년"][d] < curve["30년"][d]]
    print(f"\n  2026년 중 50년 < 30년 인 날: {len(inverted)}/{len(both)}영업일")
    if inverted:
        # 30년의 최신일에 50년이 결측일 수 있으므로 두 계열 모두 '그 이하 최근값'으로 잡는다.
        gap_day = inverted[-1]
        gap = (curve["50년"][gap_day] - curve["30년"][gap_day]) * 100
        print(f"  {gap_day} 격차: {gap:+.0f}bp — 기간 프리미엄만으로는 나올 수 없는 모양이고,")
        print("  보험·연기금 ALM 수요가 초장기 구간에 비탄력적으로 몰린 결과로 읽는다.")


if __name__ == "__main__":
    main()
