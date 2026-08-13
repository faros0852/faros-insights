"""분석에 쓰는 최소 통계 함수.

numpy를 쓰면 한 줄이지만, 이 저장소는 "글의 숫자가 어떻게 나왔는가"를 보이는 것이
목적이라 계산 과정이 코드에 드러나는 편을 택했다. 의존성도 줄어든다.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

__all__ = ["pearson_r", "diff"]


def pearson_r(xs: Sequence[float], ys: Sequence[float]) -> float:
    """표본 피어슨 상관계수.

    상관계수는 평행이동과 양의 스케일 변환에 불변이다. 그 성질을 이용해 계산 전에
    ``(값 − 기준값) ÷ 최대 절댓값``으로 옮겨 놓으면, 결과는 그대로이면서 부동소수가
    무너지는 경로만 사라진다. **순서가 중요하다** — 빼기가 먼저고 나누기가 나중이다.

    교과서 공식을 그대로 쓰면 세 군데서 무너진다.

    1. ``cov / sqrt(vx * vy)``의 제곱 단계가 ``inf``가 되어 상관계수가 0으로 붕괴한다.
    2. 그 앞의 ``sum(xs) / n``도 합이 상한을 넘으면 평균이 ``inf``가 되고 이후 전부
       ``nan``이 된다. 편차를 정규화하는 것만으로는 못 막는다.
    3. 나누기를 먼저 하면 값들이 1.0 근처로 몰리면서 ULP 수준의 차이가 반올림으로
       사라진다. 넘치지도 않고 예외도 없이 **틀린 값이 조용히 나온다.**

    셋 중 3번이 가장 나쁘다. 그래서 뺄셈을 앞에 둔다.

    Args:
        xs: 설명변수 관측치.
        ys: 피설명변수 관측치. ``xs``와 길이가 같아야 한다.

    Returns:
        -1.0 ~ 1.0 범위의 상관계수.

    Raises:
        ValueError: 길이가 다르거나, 관측치가 2개 미만이거나, NaN/무한대가
            섞였거나, 한쪽 편차가 모두 0이어서 상관계수가 정의되지 않는 경우.
    """
    if len(xs) != len(ys):
        raise ValueError(f"길이가 다르다: {len(xs)} vs {len(ys)}")
    n = len(xs)
    if n < 2:
        raise ValueError("관측치가 2개 미만이면 상관계수를 정의할 수 없다.")
    # NaN은 비교·산술을 조용히 통과해 결과만 NaN으로 만든다. 여기서 끊어야
    # 호출부가 "상관계수가 nan"이라는 무의미한 값을 받지 않는다.
    if not all(math.isfinite(v) for v in (*xs, *ys)):
        raise ValueError("NaN 또는 무한대가 섞여 있어 상관계수를 정의할 수 없다.")

    # 1) 공통 크기를 먼저 빼낸다. 상관계수는 평행이동에도 불변이다.
    #    크기가 비슷한 두 값의 뺄셈은 반올림 없이 정확하므로(Sterbenz) ULP 수준의
    #    차이가 그대로 남는다. 이 단계를 건너뛰고 스케일부터 낮추면, 값들이 1.0 근처에
    #    몰리면서 그 미세한 차이가 반올림으로 사라져 상관계수가 조용히 틀어진다.
    ref_x, ref_y = xs[0], ys[0]
    shifted_x = [x - ref_x for x in xs]
    shifted_y = [y - ref_y for y in ys]
    # 부호가 크게 엇갈리면 뺄셈 자체가 넘칠 수 있다. 그때만 절반으로 줄여 다시 뺀다.
    if not all(math.isfinite(v) for v in (*shifted_x, *shifted_y)):
        shifted_x = [x * 0.5 - ref_x * 0.5 for x in xs]
        shifted_y = [y * 0.5 - ref_y * 0.5 for y in ys]
        if not all(math.isfinite(v) for v in (*shifted_x, *shifted_y)):
            raise ValueError("값의 범위가 너무 넓어 상관계수를 계산할 수 없다.")

    # 2) 평균을 구하기 전에 스케일을 낮춘다. 여기서 나누지 않으면 sum()이 inf가 된다.
    #    전부 0인 계열은 나눌 수 없으므로 1.0을 써서 그대로 두고, 아래 편차 검사에서 걸린다.
    span_x = max(abs(v) for v in shifted_x) or 1.0
    span_y = max(abs(v) for v in shifted_y) or 1.0
    sx = [x / span_x for x in shifted_x]
    sy = [y / span_y for y in shifted_y]

    # 3) 이제 모든 항이 [-1, 1]이라 합도 편차도 넘치지 않는다.
    mx = sum(sx) / n
    my = sum(sy) / n
    dx = [x - mx for x in sx]
    dy = [y - my for y in sy]

    scale_x = max(abs(v) for v in dx)
    scale_y = max(abs(v) for v in dy)
    if scale_x == 0 or scale_y == 0:
        raise ValueError("한쪽 편차가 모두 0이라 상관계수를 정의할 수 없다.")

    nx = [v / scale_x for v in dx]
    ny = [v / scale_y for v in dy]

    cov = sum(a * b for a, b in zip(nx, ny))
    vx = sum(a * a for a in nx)
    vy = sum(b * b for b in ny)

    r = cov / math.sqrt(vx * vy)
    # nan을 clamp에 그대로 넣으면 min/max가 비교에 실패해 1.0으로 통과시킨다.
    # 정의되지 않은 결과를 유효한 상관계수로 둔갑시키지 않으려면 여기서 끊어야 한다.
    if not math.isfinite(r):
        raise ValueError("상관계수를 계산할 수 없다(중간 결과가 유한하지 않다).")
    # 부동소수 오차로 |r|이 1을 아주 살짝 넘는 경우가 있어 구간에 가둔다.
    return max(-1.0, min(1.0, r))


def diff(values: Sequence[float]) -> list[float]:
    """1차 차분. 길이는 하나 줄어든다."""
    return [b - a for a, b in zip(values, values[1:])]
