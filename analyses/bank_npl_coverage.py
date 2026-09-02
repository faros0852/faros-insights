"""「부실채권 '8년 만에 최대' 18.9조를 2018년 여신으로 나누면 1.04%다 – 정말 움직인 숫자는 충당금적립률 188→143%」 재현 코드.

글: https://faros.co/insights/bank-npl-denominator-and-coverage/

금융감독원 보도자료 「국내은행 부실채권 현황」의 분기표(총여신·부실채권·
부실채권비율·대손충당금 잔액·대손충당금적립률)와 한국은행 ECOS의 은행대출금
연체율(901Y054)만 쓴다. 금감원 수치는 공개 PDF/HTML에서 옮겨 적은 상수다
(출처 nttId와 확인일을 상수 옆에 적었다). ECOS에는 고정이하여신(NPL) 비율
통계표가 없다(확인 완료).

무엇을 재는가 — "부실채권 18.9조원, 8년 만에 최대"라는 헤드라인에서 분자만
읽으면 놓치는 것 셋. (1) 분모: 같은 18.9조원을 2018년 6월말 총여신으로 나누면
비율이 얼마인가. (2) 위치: 0.63%가 확보한 39개 분기 분포에서 어디인가, 금감원
스스로 적은 팬데믹 전 10년 평균 1.49%와는 얼마나 다른가. (3) 정말 움직인 숫자는
대손충당금적립률(2024.6 188.0% → 2026.6 142.9%)이며, 그 하락의 몇 %p가 분모
(부실채권 증가)에서 왔고 몇 %p가 충당금 자체에서 왔는가. 여기에 은행별 적립률
100% 미만 명단, 신규발생/정리 흐름, ECOS 연체율의 장기 백분위를 붙인다.

함정 — 금감원 표는 0.1조원·0.01%p 단위로 반올림돼 있어 NPL/총여신을 다시
계산하면 공표 비율과 마지막 자리에서 어긋날 수 있다. 그래서 정합성 검사는
반올림 오차 범위(비율 ±0.01%p, 적립률은 행별 반올림 구간)를 허용하고 그 밖이면 RuntimeError로
중단한다(assert가 아니라 명시적 예외 — python -O에서도 산다). 같은 이유로
은행별 적립률의 전년 동기 대비는 반올림된 적립률의 차이를 다시 계산하지 않고
붙임2의 **공표 증감란**을 그대로 담는다(재계산과 0.1%p 다른 행이 5개 있다 —
제주·아이엠·광주·케이·카카오). 잠정치는 다음 분기 보도자료에서 확정치로 바뀌므로 겹치는
분기는 **가장 최근 보도자료의 값**을 쓰고 차이는 주석에 남겼다. 대손충당금
잔액은 2022.6 이후 표에만 실려 그 이전은 None이다(적립률만 공표). 2016.12
이전 행은 적립률 기준이 달라 보여 통째로 제외했다.

네트워크 — §1~§5는 상수만으로 돈다. §6 금감원 최신 보도자료 HTML 본문 대조
(정규식으로 "부실채권비율은 X%", "부실채권은 X조원" 등을 뽑아 상수와 비교)와
§7 ECOS 연체율 조회는 네트워크가 필요하며, 요청 실패는 조용히 넘기지 않고
RuntimeError로 드러낸다. 본문 대조는 값이 다르면 '불일치', 정규식이 못 잡으면
'본문에서 못 찾음'으로 명시 출력한다 — 정규식은 nttId 226296의 문구 기준이라
분기마다 문구가 달라질 수 있고(218085·216330 본문에서는 일부 항목이 안 잡히는
것을 확인), LATEST_NTT_ID를 바꿀 때는 패턴을 다시 확인해야 한다.
ECOS 조회 종료월은 AS_OF가 아니라 금감원 최신 분기말(FSS_QUARTERLY의 마지막
행)에 맞춘다 — AS_OF의 달로 두면 월별 연체율이 ECOS에 실리는 시점에 따라
백분위·표본 수가 저절로 바뀌어 expected와 어긋난다.

실행:
    ECOS_API_KEY=... python3 -m analyses.bank_npl_coverage
"""

from __future__ import annotations

import html as html_mod
import re
import urllib.error
import urllib.request
from bisect import bisect_left, bisect_right
from datetime import date

from farosdata import EcosClient

# 글을 쓴 날. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 9, 2)

# --- 금감원 보도자료 ----------------------------------------------------------
# 「국내은행 부실채권 현황」 목록: https://www.fss.or.kr/fss/bbs/B0000188/list.do?menuNo=200218
# 개별 보도자료: https://www.fss.or.kr/fss/bbs/B0000188/view.do?nttId=<nttId>&menuNo=200218
# 2026-09-02 확인. 아래 표의 각 행은 그 분기를 담은 **가장 최근** 보도자료의
# 1쪽 표 값이다(잠정치 → 확정치 갱신 반영). 겹치는 분기는 앞뒤 자료를 대조했다.
FSS_VIEW_URL = "https://www.fss.or.kr/fss/bbs/B0000188/view.do?nttId={ntt}&menuNo=200218"
LATEST_NTT_ID = 226296        # '26.6월말 국내은행의 부실채권 현황[잠정] (2026-09-02 석간)

# (분기말, 총여신 조원, 부실채권 조원, 부실채권비율 %, 대손충당금 잔액 조원 | None, 적립률 %, 출처 nttId)
FSS_QUARTERLY: tuple[tuple[str, float, float, float, float | None, float, int], ...] = (
    ("2016.12", 1732.9, 24.7, 1.42, None, 82.8, 15586),   # 14876 표는 24.6·82.7
    ("2017.03", 1721.8, 23.7, 1.38, None, 84.0, 14876),
    ("2017.06", 1744.5, 21.8, 1.25, None, 82.9, 14876),
    ("2017.09", 1774.0, 20.5, 1.15, None, 90.9, 14876),
    ("2017.12", 1775.9, 21.1, 1.19, None, 93.7, 15760),
    ("2018.03", 1783.7, 21.1, 1.18, None, 101.9, 15760),  # 14876(잠정)은 102.0
    ("2018.06", 1821.7, 19.4, 1.06, None, 102.6, 15760),  # 14876은 102.7
    ("2018.09", 1852.3, 17.8, 0.96, None, 110.0, 15760),  # 14876은 110.1
    ("2018.12", 1872.6, 18.2, 0.97, None, 104.2, 15760),  # 14876(잠정)은 104.9
    ("2019.03", 1888.0, 18.5, 0.98, None, 100.8, 15760),
    ("2019.06", 1920.6, 17.5, 0.91, None, 104.9, 15760),
    ("2019.09", 1959.7, 16.8, 0.86, None, 109.8, 15760),
    ("2019.12", 1980.6, 15.3, 0.77, None, 112.1, 15760),  # 15586(잠정)은 113.2
    ("2020.03", 2046.1, 15.9, 0.78, None, 110.6, 55865),
    ("2020.06", 2105.0, 15.0, 0.71, None, 121.2, 55865),
    ("2020.09", 2148.7, 14.1, 0.65, None, 130.6, 55865),
    # 2020.12: 55865('22.3월말) 표는 13.9·0.64. 후속 자료가 확정치로 고쳤다 — 134865('23.12월말) 4쪽과
    # 137968('24.6월말) 3·4쪽의 연말 추이표가 0.65%·적립률 138.3, 226296 2쪽 차트 라벨이 14.0조원.
    ("2020.12", 2171.7, 14.0, 0.65, None, 138.3, 137968),
    ("2021.03", 2222.1, 13.8, 0.62, None, 137.3, 55865),
    ("2021.06", 2264.6, 12.2, 0.54, None, 155.1, 55865),
    ("2021.09", 2333.6, 11.9, 0.51, None, 156.7, 55865),
    ("2021.12", 2371.9, 11.8, 0.50, None, 165.9, 55865),
    ("2022.03", 2414.2, 10.8, 0.45, None, 181.6, 55865),
    ("2022.06", 2475.2, 10.3, 0.41, 21.1, 205.6, 137968),
    ("2022.09", 2541.1, 9.7, 0.38, 21.7, 223.9, 137968),
    ("2022.12", 2532.4, 10.1, 0.40, 23.0, 227.2, 137968),
    ("2023.03", 2540.7, 10.4, 0.41, 24.0, 229.9, 137968),
    ("2023.06", 2564.1, 10.5, 0.41, 23.8, 226.4, 137968),
    ("2023.09", 2616.2, 11.5, 0.44, 24.7, 215.3, 137968),
    ("2023.12", 2629.0, 12.5, 0.47, 26.7, 214.0, 137968),  # 134865(잠정)은 26.5·212.2
    ("2024.03", 2676.9, 13.4, 0.50, 27.2, 203.1, 137968),
    ("2024.06", 2739.9, 14.4, 0.53, 27.1, 188.0, 226296),
    ("2024.09", 2765.7, 14.5, 0.53, 27.2, 187.4, 226296),
    ("2024.12", 2799.1, 15.0, 0.54, 28.1, 187.0, 226296),
    ("2025.03", 2817.0, 16.6, 0.59, 28.4, 170.5, 226296),
    ("2025.06", 2830.1, 16.6, 0.59, 27.4, 165.5, 226296),
    ("2025.09", 2874.4, 16.4, 0.57, 27.1, 164.8, 226296),
    ("2025.12", 2905.8, 16.6, 0.57, 26.7, 160.3, 226296),
    ("2026.03", 2958.9, 17.7, 0.60, 26.7, 150.4, 226296),
    ("2026.06", 3011.9, 18.9, 0.63, 26.9, 142.9, 226296),
)

# 금감원이 최신 보도자료 4쪽에 직접 적은 장기평균: "코로나19 펜데믹 前 10년간('10.1Q~'19.4Q)
# 평균 부실채권비율 1.49% > '26.2Q말 0.63%". 위 표는 2016.12부터라 이 값은 인용 상수다.
FSS_PRE_PANDEMIC_10Y_AVG = 1.49

# 은행별 (nttId 226296 붙임1·2, 2026.6월말 잠정). 2026-09-02 확인.
# (은행, 그룹, 총여신 조원, 고정이하여신 조원, NPL비율 25.6 / 26.3 / 26.6, 적립률 25.6 / 26.3 / 26.6,
#  적립률 전년동월말 대비 %p — 붙임2 증감란(C−A) 공표치)
# 마지막 열은 반올림된 적립률의 차이와 0.1%p 다를 수 있어(제주 +7.3 vs 재계산 +7.2, 아이엠 −19.3 vs
# −19.2, 광주 −47.5 vs −47.4, 케이 −34.1 vs −34.2, 카카오 −9.7 vs −9.8) 재계산하지 않고 공표치를
# 담는다. 붙임1의 NPL비율 증감란은 재계산과 전 행 일치해 따로 담지 않았다.
BANKS: tuple[tuple[str, str, float, float, float, float, float, float, float, float, float], ...] = (
    ("신한",   "시중", 391.4, 1.2, 0.33, 0.30, 0.31, 152.2, 162.1, 153.4,  +1.2),
    ("우리",   "시중", 344.4, 1.3, 0.32, 0.33, 0.39, 179.9, 161.1, 132.9, -47.0),
    ("SC",     "시중",  44.8, 0.3, 0.49, 0.56, 0.71, 181.4, 147.7, 118.7, -62.7),
    ("하나",   "시중", 382.3, 1.9, 0.35, 0.37, 0.48, 138.7, 123.5, 100.4, -38.3),
    ("씨티",   "시중",   7.5, 0.1, 1.42, 1.31, 1.29, 280.6, 242.6, 252.3, -28.3),
    ("국민",   "시중", 428.9, 1.2, 0.35, 0.34, 0.28, 189.1, 168.5, 197.3,  +8.2),
    ("아이엠", "시중",  62.4, 0.6, 0.94, 0.83, 0.94, 107.9, 107.1,  88.7, -19.3),
    ("부산",   "지방",  68.3, 0.7, 1.04, 1.26, 1.10, 117.0,  87.4,  98.2, -18.8),
    ("광주",   "지방",  27.8, 0.3, 0.68, 1.00, 1.01, 138.0,  96.5,  90.6, -47.5),
    ("제주",   "지방",   6.7, 0.1, 1.84, 1.50, 1.50,  78.1,  90.5,  85.3,  +7.3),
    ("전북",   "지방",  20.2, 0.3, 0.89, 1.22, 1.34, 121.1,  95.4,  83.0, -38.1),
    ("경남",   "지방",  47.0, 0.5, 0.91, 0.94, 1.09, 108.9,  87.1,  74.4, -34.5),
    ("케이",   "인터넷", 19.8, 0.1, 0.51, 0.58, 0.59, 295.5, 268.9, 261.3, -34.1),
    ("카카오", "인터넷", 48.2, 0.3, 0.54, 0.53, 0.54, 219.1, 215.0, 209.3,  -9.7),
    ("토스",   "인터넷", 15.6, 0.1, 0.98, 0.87, 0.91, 287.8, 320.8, 315.6, +27.8),
    ("산업",   "특수", 207.2, 1.8, 0.60, 0.83, 0.88, 269.4, 221.1, 216.1, -53.3),
    ("기업",   "특수", 344.4, 4.4, 1.37, 1.28, 1.27, 105.7, 105.2, 100.9,  -4.8),
    ("수출입", "특수", 150.9, 1.3, 0.91, 0.85, 0.87, 279.3, 234.7, 222.2, -57.1),
    ("농협",   "특수", 342.2, 1.8, 0.47, 0.53, 0.52, 214.3, 173.3, 172.1, -42.2),
    ("수협",   "특수",  51.9, 0.5, 0.81, 0.83, 0.89, 135.1, 122.0, 110.1, -25.0),
)
# 그룹 소계 (같은 붙임). (그룹, 총여신, 고정이하여신, NPL비율 25.6/26.3/26.6, 적립률 25.6/26.3/26.6)
BANK_GROUPS: tuple[tuple[str, float, float, float, float, float, float, float, float], ...] = (
    ("시중",   1661.6, 6.6, 0.37, 0.36, 0.40, 162.7, 150.6, 136.5),
    ("지방",    170.1, 1.9, 0.96, 1.13, 1.13, 115.0,  89.8,  87.9),
    ("인터넷",   83.6, 0.5, 0.62, 0.60, 0.62, 254.6, 255.7, 250.2),
    ("특수",   1096.6, 9.8, 0.86, 0.88, 0.89, 171.0, 156.7, 152.3),
    ("국내",   3011.9, 18.9, 0.59, 0.60, 0.63, 165.5, 150.4, 142.9),
)

# 부문별 부실채권비율 (nttId 226296 3쪽 표). (부문, 25.6, 26.3, 26.6)
SECTOR_RATIOS: tuple[tuple[str, float, float, float], ...] = (
    ("기업여신",     0.72, 0.74, 0.77),
    ("  대기업",     0.41, 0.50, 0.53),
    ("  중소기업",   0.90, 0.88, 0.92),
    ("    중소법인", 1.11, 1.03, 1.08),
    ("    개인사업자", 0.59, 0.66, 0.67),
    ("가계여신",     0.32, 0.32, 0.33),
    ("  주택담보대출", 0.23, 0.22, 0.22),
    ("  신용대출등", 0.61, 0.66, 0.67),
    ("신용카드",     1.93, 1.82, 1.88),
)

# 신규발생·정리 (nttId 226296 2쪽 표, 조원). (분기, 신규발생, 정리실적)
NPL_FLOWS: tuple[tuple[str, float, float], ...] = (
    ("2024.2Q", 6.4, 5.4),
    ("2025.2Q", 6.4, 6.5),
    ("2026.1Q", 5.5, 4.4),
    ("2026.2Q", 7.2, 6.1),
)
# 2026.2Q 구성 (같은 표)
NEW_2Q26 = {"기업여신": 5.7, "  대기업": 1.2, "  중소기업": 4.5, "가계여신": 1.4, "  주담대": 0.5, "  가계신용": 0.8}
RESOLVED_2Q26 = {"상·매각": 3.9, "  대손상각": 1.4, "  매각": 2.5, "담보처분 회수": 1.2, "여신 정상화": 0.8}

# --- ECOS ----------------------------------------------------------------------
DELINQ = "901Y054"            # 은행대출금 연체율(1일 이상), 월. 부문(항목1) x 은행군(항목2)
DELINQ_BANK_ALL = "AB"        # 은행전체
DELINQ_SECTORS = (("기업대출", "MO3AA"), ("가계대출", "MO3AB"), ("신용카드대출", "MO3AC"))
DELINQ_START = "200505"       # 월간 계열의 시작
# 조회 종료월은 금감원 최신 분기말과 같은 달로 고정한다(FSS_QUARTERLY의 마지막 행에서 파생).
# AS_OF의 달로 두면 그 사이 ECOS에 새 달이 실릴 때 백분위·표본 수가 바뀐다. 새 분기를 반영할 때
# FSS_QUARTERLY에 행을 추가하면 이 값도 같이 움직인다.
DELINQ_END = FSS_QUARTERLY[-1][0].replace(".", "")

# 정합성 허용 오차. 표가 0.1조원·0.01%p·0.1%p로 반올림돼 있어 재계산은 이만큼 흔들린다.
RATIO_TOL = 0.011             # NPL/총여신 vs 공표 비율(%p)
# 적립률 검산은 고정 %p가 아니라 행마다 반올림 폭에서 유도한 구간을 쓴다(coverage_bounds).
# 충당금·NPL이 각각 ±0.05조원 흔들리면 NPL 10조원·적립률 200%대에서는 1%p를 넘게 움직인다.
QUANT_ROUNDING = 0.05         # 조원 단위 표의 반올림 반폭
COVERAGE_PUBLISHED_ROUNDING = 0.05   # 공표 적립률(0.1%p 단위)의 반올림 반폭
COVERAGE_DIFF_TOL = 0.11      # 붙임2 공표 증감 vs 반올림 적립률 차이(%p) — 0.1 단위 반올림 두 번

# 은행별 검산은 고정이하여신이 0.1조원 단위라 작은 은행일수록 반올림 오차가 크다.
# 허용 오차 = 0.05조원이 비율에 미치는 폭 + 비율 자체의 반올림 0.006%p.
BANK_NPL_ROUNDING = 0.05


# ------------------------------------------------------------------ 순수 함수

def coverage_bounds(prov: float, npl: float,
                    rounding: float = QUANT_ROUNDING,
                    published_rounding: float = COVERAGE_PUBLISHED_ROUNDING) -> tuple[float, float]:
    """반올림된 충당금·NPL(조원)로부터 공표 적립률이 있을 수 있는 구간(%)을 돌려준다.

    참값은 prov±0.05, npl±0.05 안에 있으므로 적립률 참값은
    [100·(prov−0.05)/(npl+0.05), 100·(prov+0.05)/(npl−0.05)] 안이고, 공표치는 거기서
    다시 0.1%p로 반올림되므로 양끝을 0.05%p씩 넓힌다.
    """
    if npl - rounding <= 0:
        raise ValueError("NPL이 반올림 폭보다 작아 적립률 구간을 만들 수 없다.")
    lo = 100.0 * (prov - rounding) / (npl + rounding) - published_rounding
    hi = 100.0 * (prov + rounding) / (npl - rounding) + published_rounding
    return lo, hi


def ensure_series_consistent(rows=FSS_QUARTERLY) -> tuple[float, float, int]:
    """분기표 정합성: NPL/총여신 ≈ 비율, 충당금/NPL ≈ 적립률, 분기 정렬·중복.

    돌려주는 값: (비율 최대 오차 %p, 적립률 최대 오차 %p, 충당금 잔액이 있는 분기 수).
    """
    quarters = [r[0] for r in rows]
    if quarters != sorted(set(quarters)):
        raise RuntimeError("FSS_QUARTERLY의 분기가 정렬돼 있지 않거나 중복이다.")
    max_ratio_err = 0.0
    max_cov_err = 0.0
    n_cov = 0
    for q, loans, npl, ratio, prov, cov, _ntt in rows:
        err = abs(100.0 * npl / loans - ratio)
        max_ratio_err = max(max_ratio_err, err)
        if err > RATIO_TOL:
            raise RuntimeError(
                f"{q}: 부실채권/총여신 = {100.0 * npl / loans:.3f}%가 공표 비율 {ratio}%와 "
                f"{err:.3f}%p 어긋난다(허용 {RATIO_TOL}) – 옮겨 적은 값을 확인하라.")
        if prov is not None:
            n_cov += 1
            cerr = abs(100.0 * prov / npl - cov)
            max_cov_err = max(max_cov_err, cerr)
            lo, hi = coverage_bounds(prov, npl)
            if not (lo <= cov <= hi):
                raise RuntimeError(
                    f"{q}: 공표 적립률 {cov}%가 충당금 {prov}·부실채권 {npl}조원의 반올림 구간 "
                    f"[{lo:.1f}, {hi:.1f}]% 밖이다 – 옮겨 적은 값을 확인하라.")
    return max_ratio_err, max_cov_err, n_cov


def ensure_banks_consistent(banks=BANKS, groups=BANK_GROUPS) -> int:
    """은행별 표 정합성: 개별 NPL/총여신 ≈ 비율(반올림 폭 허용), 공표 증감 ≈ 적립률 차이, 그룹 합계 = 개별 합.

    돌려주는 값: 붙임2 공표 증감이 반올림 적립률의 차이와 0.1%p 다른 은행 수.
    """
    n_diff = 0
    for name, _grp, loans, npl, _r1, _r2, r3, c1, _c2, c3, dc in banks:
        tol = 100.0 * BANK_NPL_ROUNDING / loans + 0.006
        err = abs(100.0 * npl / loans - r3)
        if err > tol:
            raise RuntimeError(
                f"{name}: 고정이하여신/총여신 = {100.0 * npl / loans:.3f}%가 공표 {r3}%와 "
                f"{err:.3f}%p 어긋난다(허용 {tol:.3f}).")
        derr = abs((c3 - c1) - dc)
        if derr > COVERAGE_DIFF_TOL:
            raise RuntimeError(
                f"{name}: 적립률 차이 {c3 - c1:+.1f}%p가 붙임2 공표 증감 {dc:+.1f}%p와 "
                f"{derr:.1f}%p 어긋난다(허용 {COVERAGE_DIFF_TOL}) – 옮겨 적은 값을 확인하라.")
        if derr > 0.05:
            n_diff += 1
    by_group: dict[str, list[float]] = {}
    for _name, grp, loans, npl, *_ in banks:
        acc = by_group.setdefault(grp, [0.0, 0.0])
        acc[0] += loans
        acc[1] += npl
    all_loans = all_npl = 0.0
    for grp, loans, npl, *_ in groups:
        if grp == "국내":
            continue
        all_loans += loans
        all_npl += npl
        got = by_group.get(grp)
        if got is None:
            raise RuntimeError(f"그룹 {grp}에 속한 은행이 BANKS에 없다.")
        # 소계는 개별 반올림값의 합과 마지막 자리에서 어긋날 수 있다(은행 수 x 0.05).
        n = sum(1 for b in banks if b[1] == grp)
        if abs(got[0] - loans) > 0.05 * n + 0.05 or abs(got[1] - npl) > 0.05 * n + 0.05:
            raise RuntimeError(
                f"그룹 {grp}: 개별 합 총여신 {got[0]:.1f}/NPL {got[1]:.1f}이 소계 {loans}/{npl}과 어긋난다.")
    dom = next(g for g in groups if g[0] == "국내")
    if abs(all_loans - dom[1]) > 0.2 or abs(all_npl - dom[2]) > 0.2:
        raise RuntimeError(f"그룹 소계 합 {all_loans:.1f}/{all_npl:.1f}이 국내 합계 {dom[1]}/{dom[2]}과 어긋난다.")
    return n_diff


def hypothetical_ratio(npl: float, loans: float) -> float:
    """같은 부실채권 잔액을 다른 시점의 총여신으로 나눈 가상 비율(%)."""
    return 100.0 * npl / loans


def last_quarter_at_or_above(rows, key: int, value: float, before: str) -> tuple[str, float] | None:
    """`before` 이전 분기 중 지표(key 열)가 value 이상이었던 가장 최근 분기. 없으면 None."""
    for r in reversed(rows):
        if r[0] >= before:
            continue
        if r[key] >= value:
            return r[0], r[key]
    return None


def quarters_between(q_from: str, q_to: str) -> int:
    """'YYYY.MM' 분기말 사이의 분기 수."""
    y1, m1 = int(q_from[:4]), int(q_from[5:7])
    y2, m2 = int(q_to[:4]), int(q_to[5:7])
    return (y2 - y1) * 4 + (m2 - m1) // 3


def percentile_rank(sorted_vals: list[float], x: float, inclusive: bool = False) -> float:
    """x보다 작은 값의 비율(%). inclusive=True면 x와 같은 값까지 센다.

    입력은 오름차순 정렬돼 있어야 한다. 0.1%p 단위로 반올림된 계열처럼 동점이 많으면
    두 정의의 차이가 크다 — 연체율 §7은 둘 다 찍는다.
    """
    if not sorted_vals:
        raise ValueError("빈 분포에서의 백분위는 정의되지 않는다.")
    cut = bisect_right if inclusive else bisect_left
    return 100.0 * cut(sorted_vals, x) / len(sorted_vals)


def median(sorted_vals: list[float]) -> float:
    n = len(sorted_vals)
    if n == 0:
        raise ValueError("빈 목록의 중앙값은 정의되지 않는다.")
    mid = n // 2
    return sorted_vals[mid] if n % 2 else (sorted_vals[mid - 1] + sorted_vals[mid]) / 2.0


def coverage_decomposition(prov0: float, npl0: float, prov1: float, npl1: float) -> tuple[float, float, float]:
    """적립률 변화(%p)를 분모(NPL 변화) 기여와 분자(충당금 변화) 기여로 나눈다.

    순서: 충당금을 고정한 채 NPL만 바꾼 뒤(분모 효과), 충당금을 바꾼다(분자 효과).
    돌려주는 값: (총변화, 분모 기여, 분자 기여). 재계산 적립률 기준이라 공표 적립률
    차이와 반올림만큼 다를 수 있다.
    """
    c0 = 100.0 * prov0 / npl0
    c_mid = 100.0 * prov0 / npl1
    c1 = 100.0 * prov1 / npl1
    return c1 - c0, c_mid - c0, c1 - c_mid


def provisions_needed(npl: float, target_coverage: float) -> float:
    """적립률을 target(%)으로 맞추는 데 필요한 충당금 잔액(조원)."""
    return npl * target_coverage / 100.0


FSS_SUMMARY_PATTERNS = {
    "npl_ratio": r"부실채권비율은\s*([0-9]+\.[0-9]+)\s*%",
    "npl": r"부실채권은\s*([0-9]+\.[0-9]+)\s*조\s*원",
    "provisions": r"대손충당금\s*잔액\s*\(\s*([0-9]+\.[0-9]+)\s*조\s*원\s*\)",
    "coverage": r"대손충당금적립률\*?\s*\(\s*([0-9]+\.[0-9]+)\s*%\s*\)",
}


def parse_fss_summary(text: str) -> dict[str, float | None]:
    """금감원 보도자료 본문에서 핵심 4개 수치를 정규식으로 뽑는다.

    본문 예(nttId 226296): "부실채권비율은 0.63%로 전분기말(0.60%) 대비 …", "부실채권은
    18.9조원으로 …", "대손충당금 잔액(26.9조원)은 …", "대손충당금적립률(142.9%)은 …".
    못 찾은 항목은 예외 대신 None으로 돌려준다 — 호출 측이 '본문에서 못 찾음'으로 출력한다.
    분기마다 문구가 달라 직전 자료(218085·216330)에서는 일부 항목이 안 잡힌다. 그래도
    §1~§5의 순수 계산은 이미 찍힌 뒤라 남는다.
    """
    flat = re.sub(r"\s+", " ", text)
    out: dict[str, float | None] = {}
    for key, pat in FSS_SUMMARY_PATTERNS.items():
        m = re.search(pat, flat)
        out[key] = float(m.group(1)) if m else None
    return out


FSS_BODY_CONTAINER = re.compile(r'<div[^>]*class="[^"]*\bn-dbdata\b[^"]*"[^>]*>(.*)', re.S | re.I)
_NON_CONTENT = re.compile(r"<(script|style|noscript|template)\b.*?</\1\s*>|<!--.*?-->", re.S | re.I)


def html_to_text(page: str) -> str:
    """본문 텍스트만 남긴다.

    순서가 중요하다. (1) 금감원 보도자료 페이지는 본문을 <div class="n-dbdata">에 담으므로
    그 이후만 본다 — 앞쪽의 검색창·메뉴·스크립트에 같은 문구가 있어도 안 잡힌다(없으면
    페이지 전체). (2) script/style/noscript/template 블록과 HTML 주석은 태그를 걷어내기 전에
    통째로 지운다 — 태그만 지우면 스크립트 문자열이 본문처럼 남는다. (3) 태그 제거, 엔티티 해제.
    """
    m = FSS_BODY_CONTAINER.search(page)
    scope = m.group(1) if m else page
    scope = _NON_CONTENT.sub(" ", scope)
    return html_mod.unescape(re.sub(r"<[^>]+>", " ", scope))


# ------------------------------------------------------------------ 네트워크

def fetch_fss_view(ntt_id: int, timeout: float = 30.0) -> str:
    url = FSS_VIEW_URL.format(ntt=ntt_id)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as exc:
        raise RuntimeError(f"금감원 보도자료 요청 실패({url}): {exc}") from exc


# ------------------------------------------------------------------ main

def main() -> None:
    rows = FSS_QUARTERLY
    latest = rows[-1]
    q_now, loans_now, npl_now, ratio_now, prov_now, cov_now, _ = latest
    if prov_now is None:
        raise RuntimeError("최신 분기의 대손충당금 잔액이 비어 있다.")

    # ---------------------------------------------------------------- 0. 원자료 요약·정합성
    print("=== 원자료 요약 ===")
    ntts = sorted({r[6] for r in rows})
    print(f"  금감원 「국내은행 부실채권 현황」 분기표 {len(rows)}개 분기 ({rows[0][0]} ~ {q_now}), "
          f"보도자료 {len(ntts)}건에서 취합 (nttId {', '.join(str(n) for n in ntts)})")
    max_ratio_err, max_cov_err, n_cov = ensure_series_consistent(rows)
    n_diff = ensure_banks_consistent()
    print(f"  정합성: 부실채권/총여신 vs 공표 비율 최대 오차 {max_ratio_err:.3f}%p (허용 {RATIO_TOL}), "
          f"충당금/부실채권 vs 공표 적립률 최대 오차 {max_cov_err:.1f}%p "
          f"(허용은 행별 반올림 구간, 잔액 공표 {n_cov}개 분기 전부 구간 안)")
    print(f"  은행별 붙임표: 개별 비율 재계산·그룹 소계 합산 검산 통과. 적립률 전년 동기 대비는 붙임2 "
          f"공표 증감란을 쓴다(반올림 적립률의 차이와 0.1%p 다른 은행 {n_diff}곳)")

    # ---------------------------------------------------------------- 1. 분모 효과
    print("\n=== 1. '8년 만에 최대'의 분모 ===")
    prev = last_quarter_at_or_above(rows, 2, npl_now, q_now)
    if prev is None:
        print(f"  부실채권 {npl_now}조원: 확보 구간({rows[0][0]}~) 전체에서 최대")
    else:
        print(f"  부실채권 {npl_now}조원: {prev[0]}({prev[1]}조원) 이후 최대 "
              f"(= {quarters_between(prev[0], q_now)}분기, 약 {quarters_between(prev[0], q_now) / 4:.0f}년 만)")
    prev_r = last_quarter_at_or_above(rows, 3, ratio_now, q_now)
    if prev_r is None:
        print(f"  부실채권비율 {ratio_now}%: 확보 구간 전체에서 최고")
    else:
        print(f"  부실채권비율 {ratio_now}%: {prev_r[0]}({prev_r[1]}%) 이후 최고 "
              f"(= {quarters_between(prev_r[0], q_now)}분기 만)")
    print(f"\n  같은 {npl_now}조원을 각 연도 6월말 총여신으로 나누면:")
    print(f"  {'분기말':<9}{'총여신(조원)':>12}{'가상 비율':>10}{'실제 비율':>10}{'실제 NPL':>10}")
    june = [r for r in rows if r[0].endswith(".06")]
    for q, loans, npl, ratio, *_ in june:
        print(f"  {q:<9}{loans:>12,.1f}{hypothetical_ratio(npl_now, loans):>9.2f}%{ratio:>9.2f}%{npl:>10.1f}")
    base = next(r for r in rows if r[0] == "2018.06")
    print(f"  총여신 배율 {q_now}/{base[0]} = {loans_now / base[1]:.2f}배, "
          f"부실채권 배율 = {npl_now / base[2]:.2f}배 → 비율은 {base[3]}%에서 {ratio_now}%로")
    print(f"  {npl_now}조원을 {base[0]} 총여신({base[1]:,.1f}조원)으로 나누면 "
          f"{hypothetical_ratio(npl_now, base[1]):.2f}% – 헤드라인의 '8년 전'은 비율로는 이만큼이다")

    # ---------------------------------------------------------------- 2. 비율의 위치
    print("\n=== 2. 0.63%는 분포 어디인가 ===")
    ratios_sorted = sorted(r[3] for r in rows)
    below = bisect_left(ratios_sorted, ratio_now)
    print(f"  {rows[0][0]}~{q_now} {len(rows)}개 분기 부실채권비율: 최소 {ratios_sorted[0]}% "
          f"최대 {ratios_sorted[-1]}% 중앙값 {median(ratios_sorted):.2f}%")
    print(f"  {ratio_now}% 미만 {below}개 분기 → 백분위 {percentile_rank(ratios_sorted, ratio_now):.1f} "
          f"(이 구간 안에서도 중간쯤이다)")
    pre = [r[3] for r in rows if r[0] < "2020.03"]
    print(f"  확보 구간의 팬데믹 전({rows[0][0]}~2019.12, {len(pre)}개 분기) 평균 {sum(pre) / len(pre):.2f}%")
    print(f"  금감원 인용 팬데믹 전 10년('10.1Q~'19.4Q) 평균 {FSS_PRE_PANDEMIC_10Y_AVG}% → "
          f"{ratio_now}%는 그 {ratio_now / FSS_PRE_PANDEMIC_10Y_AVG:.2f}배")
    trough = min(rows, key=lambda r: r[3])
    print(f"  구간 저점 {trough[0]} {trough[3]}% 대비 +{ratio_now - trough[3]:.2f}%p "
          f"({quarters_between(trough[0], q_now)}분기)")

    # ---------------------------------------------------------------- 3. 적립률
    print("\n=== 3. 정말 움직인 숫자: 대손충당금적립률 ===")
    print(f"  {'분기말':<9}{'NPL(조원)':>10}{'충당금(조원)':>12}{'적립률':>8}{'전분기 대비':>12}")
    recent = [r for r in rows if r[4] is not None and r[0] >= "2024.06"]
    prev_cov = None
    for q, _loans, npl, _ratio, prov, cov, _ in recent:
        d = "" if prev_cov is None else f"{cov - prev_cov:+.1f}%p"
        print(f"  {q:<9}{npl:>10.1f}{prov:>12.1f}{cov:>7.1f}%{d:>12}")
        prev_cov = cov
    r0 = next(r for r in rows if r[0] == "2024.06")
    total, denom_part, numer_part = coverage_decomposition(r0[4], r0[2], prov_now, npl_now)
    print(f"\n  {r0[0]} → {q_now}: 공표 적립률 {r0[5]}% → {cov_now}% ({cov_now - r0[5]:+.1f}%p)")
    print(f"    충당금 잔액 {r0[4]}조원 → {prov_now}조원 ({prov_now - r0[4]:+.1f}조원), "
          f"부실채권 {r0[2]}조원 → {npl_now}조원 ({npl_now - r0[2]:+.1f}조원)")
    print(f"    재계산 적립률 변화 {total:+.1f}%p = 분모(부실채권 증가) {denom_part:+.1f}%p "
          f"+ 분자(충당금 변화) {numer_part:+.1f}%p")
    print(f"    → 하락분의 {100.0 * denom_part / total:.0f}%가 분모에서 왔다. 충당금은 거의 그대로였고 부실채권만 늘었다.")
    print(f"\n  {q_now} 부실채권 {npl_now}조원에 대해 적립률을 맞추려면 (충당금 잔액 {prov_now}조원 기준):")
    r_yoy = next(r for r in rows if r[0] == "2025.06")
    for label, target in ((f"{r0[0]} 수준", r0[5]), (f"{r_yoy[0]} 수준(전년 동기)", r_yoy[5]),
                          ("150%", 150.0), ("100%", 100.0)):
        need = provisions_needed(npl_now, target)
        print(f"    {label:<22} {target:>6.1f}% → 필요 잔액 {need:>5.1f}조원, 추가 {need - prov_now:+.1f}조원")

    # ---------------------------------------------------------------- 4. 은행별
    print(f"\n=== 4. 은행별 ({q_now}말 잠정, 붙임1·2) ===")
    print("  적립률 100% 미만:")
    print(f"  {'은행':<8}{'그룹':<6}{'NPL비율':>8}{'적립률':>8}{'전년동기':>9}{'NPL(조원)':>10}{'100%까지(조원)':>15}")
    under = sorted((b for b in BANKS if b[9] < 100.0), key=lambda b: b[9])
    gap_total = 0.0
    for name, grp, _loans, npl, _r1, _r2, r3, _c1, _c2, c3, dc in under:
        gap = npl * (100.0 - c3) / 100.0
        gap_total += gap
        print(f"  {name:<8}{grp:<6}{r3:>7.2f}%{c3:>7.1f}%{dc:>+8.1f}p{npl:>10.1f}{gap:>15.2f}")
    print(f"  {len(under)}개 은행, 100%까지 부족액 합계 약 {gap_total:.2f}조원 "
          f"(고정이하여신이 0.1조원 단위라 근사). 그룹 소계로는 "
          + ", ".join(f"{g[0]} {g[8]}%" for g in BANK_GROUPS if g[8] < 100.0 and g[0] != "국내") + " 이 100% 미만")
    print(f"  100~110%: " + ", ".join(f"{b[0]} {b[9]}%" for b in sorted(BANKS, key=lambda b: b[9]) if 100.0 <= b[9] < 110.0))

    print("\n  NPL비율 전년 동기 대비 상승폭 상위:")
    up = sorted(BANKS, key=lambda b: -(b[6] - b[4]))[:6]
    for name, grp, loans, _npl, r1, _r2, r3, *_ in up:
        print(f"    {name:<8}{grp:<6}{r1:.2f}% → {r3:.2f}% ({r3 - r1:+.2f}%p, 총여신 {loans:,.1f}조원)")
    print("  적립률 전년 동기 대비 하락폭 상위 (붙임2 공표 증감):")
    down = sorted(BANKS, key=lambda b: b[10])[:6]
    for name, grp, _loans, _npl, _r1, _r2, _r3, c1, _c2, c3, dc in down:
        print(f"    {name:<8}{grp:<6}{c1:.1f}% → {c3:.1f}% ({dc:+.1f}%p)")
    print("  그룹 소계:")
    print(f"  {'그룹':<8}{'총여신':>9}{'NPL':>6}{'NPL비율':>9}{'전년':>7}{'적립률':>8}{'전년':>8}")
    for grp, loans, npl, r1, _r2, r3, c1, _c2, c3 in BANK_GROUPS:
        print(f"  {grp:<8}{loans:>9,.1f}{npl:>6.1f}{r3:>8.2f}%{r1:>6.2f}%{c3:>7.1f}%{c1:>7.1f}%")

    # ---------------------------------------------------------------- 5. 부문별·흐름
    print("\n=== 5. 부문별 비율과 신규발생·정리 흐름 ===")
    print(f"  {'부문':<16}{'25.6':>7}{'26.3':>7}{'26.6':>7}{'전년比':>8}")
    for sector, a, b, c in SECTOR_RATIOS:
        print(f"  {sector:<16}{a:>6.2f}%{b:>6.2f}%{c:>6.2f}%{c - a:>+7.2f}p")
    print(f"\n  {'분기':<10}{'신규발생':>8}{'정리':>6}{'순증':>6}")
    for q, new, res in NPL_FLOWS:
        print(f"  {q:<10}{new:>8.1f}{res:>6.1f}{new - res:>+6.1f}")
    q26 = NPL_FLOWS[-1]
    d_npl = npl_now - rows[-2][2]
    print(f"  {q26[0]} 순증 {q26[1] - q26[2]:+.1f}조원 vs 잔액 증가 {d_npl:+.1f}조원 (0.1조원 반올림 차이)")
    print(f"  {q26[0]} 신규발생 {q26[1]}조원 구성: " + ", ".join(f"{k.strip()} {v}" for k, v in NEW_2Q26.items()))
    print(f"  {q26[0]} 정리 {q26[2]}조원 구성: " + ", ".join(f"{k.strip()} {v}" for k, v in RESOLVED_2Q26.items()))
    resolved_share = 100.0 * q26[2] / (rows[-2][2] + q26[1])
    print(f"  분기 초 잔액 + 신규발생({rows[-2][2]}+{q26[1]}={rows[-2][2] + q26[1]:.1f}조원) 중 "
          f"정리된 몫 {resolved_share:.0f}%")

    # ---------------------------------------------------------------- 6. 금감원 본문 대조 (네트워크)
    # 여기부터 네트워크. 위의 §1~§5는 상수만으로 이미 찍혔다.
    print(f"\n=== 6. 최신 보도자료(nttId {LATEST_NTT_ID}) 본문 대조 ===")
    page = fetch_fss_view(LATEST_NTT_ID)
    parsed = parse_fss_summary(html_to_text(page))
    checks = (("부실채권비율", parsed["npl_ratio"], ratio_now, "%"),
              ("부실채권", parsed["npl"], npl_now, "조원"),
              ("대손충당금 잔액", parsed["provisions"], prov_now, "조원"),
              ("적립률", parsed["coverage"], cov_now, "%"))
    missing = [n for n, v, _, _ in checks if v is None]
    mismatch = [c for c in checks if c[1] is not None and abs(c[1] - c[2]) > 1e-9]
    print("  본문: " + ", ".join(f"{n} {'못 찾음' if v is None else f'{v}{u}'}" for n, v, _, u in checks))
    if not missing and not mismatch:
        print("  → 4개 항목 모두 상수와 일치")
    if mismatch:
        print("  → 불일치: " + "; ".join(f"{n} 본문 {v}{u} vs 상수 {c}{u}" for n, v, c, u in mismatch))
    if missing:
        print(f"  → 본문에서 못 찾음: {', '.join(missing)} (정규식은 226296 문구 기준 – 문구가 바뀌었는지 확인)")

    # ---------------------------------------------------------------- 7. ECOS 연체율
    print(f"\n=== 7. ECOS 은행대출금 연체율(1일 이상, 월) – 장기 위치 (~{DELINQ_END}) ===")
    ecos = EcosClient()
    print(f"  {'부문':<10}{'최신':>8}{'값':>6}{'백분위(미만)':>13}{'(이하)':>7}{'동점':>5}{'최대':>14}{'중앙값':>7}{'표본':>6}")
    for label, item in DELINQ_SECTORS:
        obs = ecos.search(DELINQ, "M", DELINQ_START, DELINQ_END, item, DELINQ_BANK_ALL)
        if not obs:
            raise RuntimeError(f"ECOS {DELINQ}/{item}/{DELINQ_BANK_ALL} 계열이 비어 있다.")
        vals = sorted(o.value for o in obs)
        last = obs[-1]
        peak = max(obs, key=lambda o: o.value)
        ties = sum(1 for v in vals if v == last.value)
        print(f"  {label:<10}{last.time:>8}{last.value:>5.1f}%{percentile_rank(vals, last.value):>12.1f}"
              f"{percentile_rank(vals, last.value, inclusive=True):>8.1f}{ties:>5}"
              f"{peak.value:>7.1f}% ({peak.time}){median(vals):>6.1f}%{len(vals):>6}")
    print("  * 백분위(미만): 2005년 5월 이후 월별 분포에서 최신값보다 낮은 달의 비율. (이하): 같은 달까지 센 비율.\n"
          "    값이 0.1%p 단위라 동점이 많아 두 정의가 크게 갈린다 – 글은 둘 다 적는다.")
    corp = ecos.search(DELINQ, "M", "202401", DELINQ_END, "MO3AA", DELINQ_BANK_ALL)
    hh = ecos.search(DELINQ, "M", "202401", DELINQ_END, "MO3AB", DELINQ_BANK_ALL)
    hh_map = {o.time: o.value for o in hh}
    print(f"\n  최근 12개월 (기업 / 가계):")
    print("  " + "  ".join(f"{o.time[2:4]}.{o.time[4:]} {o.value:.1f}/{hh_map.get(o.time, float('nan')):.1f}"
                            for o in corp[-12:]))


if __name__ == "__main__":
    main()
