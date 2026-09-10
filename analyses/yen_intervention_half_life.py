"""「15.4조엔 개입, 33일 만에 160엔 재돌파 – 6번 중 오래 간 2번은 미 2년이 내려온 때였다」 재현 코드.

글: https://faros.co/insights/yen-intervention-half-life/

일본 재무성의 외환평형조작 실시 상황(일별 개입 CSV)과 St. Louis Fed FRED만 쓴다.
  재무성 CSV   foreign_exchange_intervention_operations.csv (1991.4~, cp932, 억엔)
               런타임에 내려받아 파싱한다. 분기 합계 행(…期計)으로 검산한다.
  DEXJPUS      달러-엔 (뉴욕 정오 매입률, 엔/달러)
  DGS2         미 국채 2년 고정만기 수익률 - "미 2년이 내려왔는가"의 미국 쪽 지표

무엇을 재는가 - 2022년 이후 재무성의 엔 매수(달러 매도) 개입을 에피소드로 묶고,
에피소드마다 달러-엔이 개입 직전 수준으로 되돌아오기까지 며칠 걸렸는지 센다.
'개입 직전 수준' = 개입 첫날 직전 FRED 관측일의 DEXJPUS. 15관측일 안 저점을 찾고,
저점 이후 처음 (직전 수준 − 저점)의 50%·100%를 회복한 날을 잡는다(처음부터 센트 정수로
계산한다 - 부동소수점 반값을 다시 반올림하면 센트 합이 홀수일 때 문턱이 1센트 어긋난다).
그 위에 개입 첫날 기준 30·60관측일 뒤와 복귀일(미복귀면 마지막 관측일)의 미 2년 금리
변화를 붙여, 되돌림이 빨랐던 에피소드와 오래 간 에피소드에서 미 2년 경로가 어땠는지를
나란히 놓는다.
복귀일에서 다음 개입 첫날까지의 달러-엔·미 2년 변화도 찍는다(표 안 반례 확인용).

에피소드 - 개입일이 직전 개입일로부터 EPISODE_GAP_DAYS(달력 14일, 대략 10영업일)
안에 이어지면 하나로 묶는다. 일별 행 10개가 5개 에피소드가 되고, 일별이 아직 공표되지
않은 2026-07-30~08-26 창(월차 합계만 공표)이 여섯 번째다.

함정 - 네 가지.
1. 재무성 CSV의 연·월 열은 이어지는 행에서 빈칸이다('令和4年,10月,21日' 다음 행이
   ',,24日'). 서양력 열(Year/Month/Day)도 같은 방식이라 앞 행에서 물려받는다. 분기
   합계 행의 영문 라벨은 띄어쓰기·전각 숫자가 들쭉날쭉하다('April -June 1995',
   'April - June 200１'). 금액은 "56,202"처럼 따옴표 안 천단위 구분이다.
2. DEXJPUS는 뉴욕 정오 매입률이다. 도쿄 시간 개입은 그날 정오 값에 들어가지만,
   뉴욕 시간대(정오 이후)에 들어간 개입은 다음 관측일에야 반영된다. 그래서 '개입
   첫날 값'과 '15관측일 안 저점'을 따로 본다. 저점 창이 15관측일에 못 미치면(표본 끝)
   출력에 '미완'으로 표시한다. DEXJPUS는 연준 H.10 주간 공표(월요일 오후)라 1주쯤
   늦고, AS_OF를 잘못 잡으면 MAX_LAG_DAYS 초과로 중단된다.
3. 도쿄 휴장일 개입(2024-04-29 쇼와의 날)도 뉴욕은 열려 있어 FRED 관측이 있다.
   개입 첫날이 FRED 관측일이 아니면 그 다음 관측일을 첫날로 쓰되 며칠 뒤인지 출력하고,
   FIRST_DAY_MAX_LAG를 넘으면 중단한다.
4. 2026-07-30~08-26 창은 일별이 미공표(11월 분기 공표 예정)라 합계만 상수로 둔다.
   시작일 7/30은 월차 공표 기간의 시작일이자 언론이 전한 미일 공조개입일이고, 마지막
   개입일은 알 수 없다. 일별 CSV에 이 창이 실리면 MONTHLY_ONLY_WINDOW = None으로
   바꾼다(바꾸지 않으면 겹침 검사가 RuntimeError로 막는다). None이면 월차 에피소드·
   '두 창' 비교 줄을 건너뛰고 나머지는 그대로 돈다.

표본이 6개라 통계가 아니라 사례 비교다. 미 2년은 미국 쪽만 보는 지표다(일본
정책금리·국채 일별 계열은 FRED에 없다). 정합성 검사는 assert가 아니라 명시적
RuntimeError다(python -O에서도 산다).

실행:
    FRED_API_KEY=... python3 -m analyses.yen_intervention_half_life
"""

from __future__ import annotations

import csv
import io
import re
import urllib.error
import urllib.request
from bisect import bisect_left, bisect_right
from datetime import date, timedelta
from typing import NamedTuple

from farosdata import FredClient

# 글을 쓴 날. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 9, 10)
MAX_LAG_DAYS = 7               # DEXJPUS 마지막 관측일이 AS_OF보다 이보다 뒤처지면 중단(H.10 주간 공표라 1주쯤 늦다)

# --- 재무성 -------------------------------------------------------------------
# 外国為替平衡操作の実施状況 일별 CSV. 2026-09-10 확인. 분기(4~6월기 등) 공표 뒤 갱신된다.
MOF_CSV_URL = ("https://www.mof.go.jp/policy/international_policy/reference/feio/"
               "foreign_exchange_intervention_operations.csv")
MOF_ENCODING = "cp932"
YEN_BUY = "円買い"               # 売買通貨 열에 이 문구가 있어야 엔 매수(달러 매도) 개입이다
SAMPLE_START = date(2022, 1, 1)  # 이 날 이후의 일별 행만 에피소드로 쓴다(2011-11-04 이후 첫 개입이 2022-09-22)
# 분기 합계 검산 허용 오차(억엔). CSV 주2: 일별 값이 억엔 단위로 반올림돼 있어 합계가 총액과
# 어긋날 수 있다. 1991~2026 전체 141개 분기 중 16개가 1~2억엔 어긋나고(2022-10~12월기 63,498 vs
# 63,499, 2026-4~6월기 117,348 vs 117,349 포함), 행마다 반올림 반폭 ±0.5억엔을 허용하면 전부 안이다.
QUARTER_TOL_PER_ROW = 0.5

# 월차 공표만 있는 창. 出典: 「外国為替平衡操作の実施状況(令和8年7月30日～令和8年8月26日)」
# https://www.mof.go.jp/policy/international_policy/reference/feio/data/monthly/20260828.html
# 2026-08-28 공표, 2026-09-10 확인. 합계 15조3,993억엔. 일별 내역은 7~9월기 공표(11월 예정) 뒤에
# 위 CSV에 실린다. 그때 이 상수를 None으로 바꾸면 CSV의 일별 행으로 대체된다 - 바꾸지 않으면
# ensure_monthly_window_absent가 겹침을 잡아 중단한다.
# 시작일 7/30은 월차 공표 기간의 시작일이자 언론(니혼게이자이 등)이 전한 미일 공조개입일이다.
# 종료일 8/26은 공표 기간의 끝이지 마지막 개입일이 아니다.
MONTHLY_ONLY_WINDOW: dict | None = {
    "start": date(2026, 7, 30),
    "period_end": date(2026, 8, 26),
    "amount_oku": 153_993,
    "published": date(2026, 8, 28),
}

# --- FRED ---------------------------------------------------------------------
FX_ID = "DEXJPUS"
US2Y_ID = "DGS2"
FRED_START = date(2021, 12, 1)   # 첫 개입(2022-09-22)의 '직전 관측'이 있어야 하므로 표본 시작보다 앞서 받는다
TITLE_RULES: dict[str, tuple[str, ...]] = {
    FX_ID: ("Japan", "Yen"),
    US2Y_ID: ("2-Year",),
}

# --- 에피소드·되돌림 -----------------------------------------------------------
EPISODE_GAP_DAYS = 14            # 직전 개입일로부터 이 달력일 안이면 같은 에피소드(대략 10영업일)
TROUGH_WINDOW_OBS = 15           # 개입 첫날부터 이 관측일 수 안에서 저점을 찾는다(첫날 포함)
FIRST_DAY_MAX_LAG = 4            # 개입 첫날과 FRED 첫 관측일의 허용 간격(달력일): 주말 + 휴일 하루
RATE_HORIZONS_OBS = (30, 60)     # 개입 첫날 기준 미 2년 변화를 보는 관측일 수
RECENT_DAYS = 15                 # 최근 궤적 표의 길이


class DataUnavailable(RuntimeError):
    """분석에 필요한 관측치가 원본에 없는 경우. 조용히 메우지 않고 여기서 멈춘다."""


class Intervention(NamedTuple):
    """재무성 CSV의 일별 행 하나."""
    day: date
    amount_oku: int              # 억엔
    pair: str                    # 売買通貨 열 원문 (예: 米ドル売り・日本円買い)


class QuarterTotal(NamedTuple):
    """재무성 CSV의 분기 합계 행(…期計)."""
    start: date                  # 분기 첫날
    end: date                    # 분기 마지막 날
    amount_oku: int


class Episode(NamedTuple):
    first: date
    last: date | None            # 일별 미공표면 None
    n_days: int | None           # 개입 일수. 일별 미공표면 None
    amount_oku: int
    period_end: date | None      # 월차 공표 창의 종료일(일별 미공표 창만)


class Retrace(NamedTuple):
    """에피소드 하나의 달러-엔 되돌림 계측."""
    pre_day: date
    pre: float
    day0: date
    day0_lag: int                # 개입 첫날 → FRED 첫 관측일 달력일 차이(0이면 같은 날)
    fx0: float
    trough_day: date
    trough: float
    trough_obs: int              # 저점을 찾은 창의 실제 관측일 수(TROUGH_WINDOW_OBS보다 작으면 표본 끝에 걸린 것)
    half_day: date | None
    full_day: date | None
    low_before_full_day: date    # 저점 이후 복귀(또는 마지막 관측)까지의 전 구간 최저
    low_before_full: float
    high_after_trough_day: date  # 미복귀일 때 저점 이후 최고(복귀했으면 복귀일)
    high_after_trough: float


_MONTHS = {m: i for i, m in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), 1)}
_MONTHS_FULL = {m: i for i, m in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August",
     "September", "October", "November", "December"), 1)}
_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
_QUARTER_RE = re.compile(r"([A-Za-z]+)\s*-\s*([A-Za-z]+)\s+(\d{4})")


# ------------------------------------------------------------------ 순수 함수: 재무성 CSV

def _to_int(text: str) -> int:
    """'56,202' → 56202. 따옴표는 csv 모듈이 벗긴다. 숫자가 아니면 RuntimeError."""
    try:
        return int(text.replace(",", "").strip())
    except ValueError as exc:
        raise RuntimeError(f"금액 열 서식이 바뀌었는가: {text!r}") from exc


def _month(text: str, table: dict[str, int]) -> int:
    """'Apr'/'April' → 4. 표에 없으면 RuntimeError."""
    try:
        return table[text]
    except KeyError as exc:
        raise RuntimeError(f"월 열 서식이 바뀌었는가: {text!r}") from exc


def parse_mof_csv(text: str) -> tuple[list[Intervention], list[QuarterTotal]]:
    """재무성 일별 개입 CSV 본문(디코딩된 문자열)을 (일별 행, 분기 합계 행)으로 파싱한다.

    열: 年,月,日,Year,Month,Day,金額,売買通貨,Currency pairs. 이어지는 행은 연·월(서양력 열도)이
    빈칸이라 앞 행에서 물려받는다. 분기 합계 행은 첫 열에 '期計'가 있고 영문 라벨
    ('April - June 1991')로 분기를 잡는다. 주석·빈 행은 건너뛴다.
    """
    daily: list[Intervention] = []
    quarters: list[QuarterTotal] = []
    year: int | None = None
    month: int | None = None
    for row in csv.reader(io.StringIO(text)):
        if len(row) < 8:
            continue
        if "期計" in row[0]:
            label = row[3].translate(_FULLWIDTH_DIGITS)
            m = _QUARTER_RE.search(label)
            if not m:
                raise RuntimeError(f"분기 합계 행의 라벨을 읽을 수 없다: {row[:4]}")
            m1, m2, y = _month(m.group(1), _MONTHS_FULL), _month(m.group(2), _MONTHS_FULL), int(m.group(3))
            end = (date(y + 1, 1, 1) if m2 == 12 else date(y, m2 + 1, 1)) - timedelta(days=1)
            quarters.append(QuarterTotal(date(y, m1, 1), end, _to_int(row[6])))
            continue
        day_txt = row[5].strip()
        if not day_txt.isdigit():
            continue                               # 머리글·주석·빈 행
        if row[3].strip():
            year = int(row[3].strip())
        if row[4].strip():
            month = _month(row[4].strip()[:3], _MONTHS)
        if year is None or month is None:
            raise RuntimeError(f"연·월을 물려받을 앞 행이 없다: {row[:6]}")
        try:
            day = date(year, month, int(day_txt))
        except ValueError as exc:
            raise RuntimeError(f"일자 열 서식이 바뀌었는가: {row[:6]}") from exc
        daily.append(Intervention(day, _to_int(row[6]), row[7].strip()))
    if not daily or not quarters:
        raise RuntimeError("재무성 CSV에서 일별 행 또는 분기 합계 행을 하나도 읽지 못했다 - 서식이 바뀌었는가.")
    return daily, quarters


def ensure_quarter_totals(daily: list[Intervention], quarters: list[QuarterTotal],
                          tol_per_row: float = QUARTER_TOL_PER_ROW) -> tuple[int, int]:
    """분기마다 일별 합 = 분기 합계인지 검산한다. 돌려주는 값: (검산한 분기 수, 최대 괴리 억엔).

    일별 행이 어느 분기에도 속하지 않거나, 분기 안의 일별 합이 합계와 허용 오차
    (행 수 x tol_per_row, 최소 tol_per_row) 밖이면 RuntimeError.
    """
    covered = 0
    worst = 0
    for q in quarters:
        rows = [r for r in daily if q.start <= r.day <= q.end]
        covered += len(rows)
        s = sum(r.amount_oku for r in rows)
        gap = abs(s - q.amount_oku)
        worst = max(worst, gap)
        if gap > max(tol_per_row, tol_per_row * len(rows)):
            raise RuntimeError(
                f"{q.start}~{q.end} 분기: 일별 합 {s:,}억엔이 분기 합계 {q.amount_oku:,}억엔과 "
                f"{gap:,}억엔 어긋난다 - 파싱(연·월 물려받기)을 확인하라.")
    if covered != len(daily):
        raise RuntimeError(f"일별 행 {len(daily)}개 중 {len(daily) - covered}개가 어느 분기 합계에도 속하지 않는다.")
    return len(quarters), worst


def ensure_yen_buy(daily: list[Intervention]) -> None:
    """표본의 모든 행이 엔 매수(달러 매도)인지. 아니면 '엔 방어 개입' 서사가 성립하지 않는다."""
    bad = [r for r in daily if YEN_BUY not in r.pair]
    if bad:
        raise RuntimeError(f"엔 매수가 아닌 개입이 표본에 있다: {[(r.day.isoformat(), r.pair) for r in bad]}")


def ensure_monthly_window_absent(daily: list[Intervention], window: dict | None = MONTHLY_ONLY_WINDOW) -> None:
    """월차 상수 창이 일별 CSV에 이미 실렸으면 이중 계산이므로 중단한다. 창이 None이면 검사할 것이 없다."""
    if window is None:
        return
    dup = [r for r in daily if window["start"] <= r.day <= window["period_end"]]
    if dup:
        raise RuntimeError(
            f"{window['start']}~{window['period_end']} 창의 일별 행이 CSV에 실렸다({len(dup)}행). "
            f"MONTHLY_ONLY_WINDOW를 None으로 바꾸고 CSV의 일별 행을 쓰라.")


def fetch_mof_csv(url: str = MOF_CSV_URL, encoding: str = MOF_ENCODING, timeout: float = 30.0) -> str:
    """재무성 CSV를 내려받아 디코딩한다. 실패는 RuntimeError."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.URLError as exc:
        raise RuntimeError(f"재무성 CSV 요청 실패({url}): {exc}") from exc
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError as exc:
        raise RuntimeError(f"재무성 CSV를 {encoding}로 디코딩할 수 없다 - 인코딩이 바뀌었는가: {exc}") from exc


# ------------------------------------------------------------------ 순수 함수: 에피소드

def group_episodes(daily: list[Intervention], gap_days: int = EPISODE_GAP_DAYS) -> list[Episode]:
    """개입일을 날짜순으로 보며 직전 개입일로부터 gap_days 안이면 같은 에피소드로 묶는다."""
    rows = sorted(daily)
    episodes: list[Episode] = []
    bucket: list[Intervention] = []
    for r in rows:
        if bucket and (r.day - bucket[-1].day).days > gap_days:
            episodes.append(_episode(bucket))
            bucket = []
        bucket.append(r)
    if bucket:
        episodes.append(_episode(bucket))
    return episodes


def _episode(rows: list[Intervention]) -> Episode:
    return Episode(rows[0].day, rows[-1].day, len(rows), sum(r.amount_oku for r in rows), None)


def monthly_episode(window: dict | None = MONTHLY_ONLY_WINDOW) -> Episode | None:
    """일별 미공표 창을 에피소드로. 마지막 개입일·일수는 None. 창이 None이면 None."""
    if window is None:
        return None
    return Episode(window["start"], None, None, window["amount_oku"], window["period_end"])


def build_episodes(daily: list[Intervention], window: dict | None = MONTHLY_ONLY_WINDOW,
                   gap_days: int = EPISODE_GAP_DAYS) -> list[Episode]:
    """일별 행의 에피소드 + (있으면) 월차 창 에피소드. 월차 창은 일별 행보다 뒤여야 한다."""
    episodes = group_episodes(daily, gap_days)
    m = monthly_episode(window)
    if m is None:
        return episodes
    if episodes and m.first <= episodes[-1].first:
        raise RuntimeError(f"월차 창 시작일 {m.first}이 마지막 일별 에피소드 {episodes[-1].first}보다 앞이다 - 창 상수를 확인하라.")
    return episodes + [m]


def yearly_totals(episodes: list[Episode]) -> dict[int, int]:
    """연도별 합계(억엔). 에피소드 첫날의 연도로 센다."""
    out: dict[int, int] = {}
    for e in episodes:
        out[e.first.year] = out.get(e.first.year, 0) + e.amount_oku
    return out


# ------------------------------------------------------------------ 순수 함수: FRED

def ensure_definition(series_id: str, title: str, rules: dict[str, tuple[str, ...]] = TITLE_RULES) -> None:
    """계열 제목에 있어야 할 문구가 다 있는지. 없으면 계열 코드를 잘못 적은 것이다."""
    missing = [w for w in rules[series_id] if w not in title]
    if missing:
        raise RuntimeError(f"{series_id}의 제목이 기대와 다르다: {title!r} (없는 문구 {missing}) - 계열 코드를 확인하라.")


def ensure_fresh(last: date, as_of: date, max_lag_days: int = MAX_LAG_DAYS) -> None:
    """마지막 관측일이 AS_OF보다 뒤면 구간 절단 실패, 너무 앞이면 갱신 지연 - 둘 다 중단."""
    lag = (as_of - last).days
    if lag < 0:
        raise RuntimeError(f"마지막 관측일({last})이 AS_OF({as_of})보다 뒤다 - 구간 절단이 안 됐다.")
    if lag > max_lag_days:
        raise RuntimeError(
            f"마지막 관측일({last})이 AS_OF({as_of})보다 {lag}일 뒤처진다(허용 {max_lag_days}일) "
            f"- 조회 구간이나 FRED 갱신 상태를 확인하라.")


def on_or_before(days: list[date], ref: date, label: str = "") -> date:
    """ref 당일 또는 그 이전의 마지막 관측일. 없으면 DataUnavailable."""
    i = bisect_right(days, ref)
    if i == 0:
        raise DataUnavailable(f"{label or '계열'}: {ref} 이하 관측이 없다. 조회 구간을 확인하라.")
    return days[i - 1]


def measure_retrace(fx: dict[date, float], days: list[date], first: date,
                    trough_window: int = TROUGH_WINDOW_OBS,
                    first_day_max_lag: int = FIRST_DAY_MAX_LAG) -> Retrace:
    """개입 첫날 first에 대해 직전 수준·저점·50%·100% 되돌림을 잰다.

    days는 fx의 관측일 오름차순 목록(AS_OF까지 잘라 둔 것). 직전 수준은 first 이전 마지막
    관측, 첫날 값은 first 당일 또는 그 다음 관측(간격이 first_day_max_lag를 넘으면 중단).
    저점은 첫날부터 trough_window개 관측 안의 최저(표본 끝에 걸리면 trough_obs가 그보다 작다).
    50%·100% 복귀는 저점 이후 처음 저점 + (직전 − 저점) x 0.5 / 직전 수준 이상을 찍은 날.
    비교는 처음부터 센트 정수로 한다(FRED 값은 소수 둘째 자리): 50%는
    2 x (값c − 저점c) >= 직전c − 저점c, 100%는 값c >= 직전c. 부동소수점으로 반값을 만든 뒤
    round()로 센트로 돌리면 직전·저점의 센트 합이 홀수일 때(반값이 x.xx5) bankers rounding과
    표현 오차로 문턱이 1센트 낮아질 수 있다(예: 직전 140.00·저점 130.01의 반값 135.005가
    135.00으로 떨어져 50%에 못 미친 관측을 복귀로 판정). 못 찍었으면 None.
    """
    i0 = bisect_left(days, first)
    if i0 == 0:
        raise DataUnavailable(f"{first} 이전 관측이 없어 '개입 직전 수준'을 잡을 수 없다 - FRED_START를 앞당기라.")
    if i0 >= len(days):
        raise DataUnavailable(f"{first} 이후 관측이 없다 - AS_OF 또는 조회 구간을 확인하라.")
    pre_day, day0 = days[i0 - 1], days[i0]
    lag = (day0 - first).days
    if lag > first_day_max_lag:
        raise RuntimeError(
            f"개입 첫날 {first}의 FRED 첫 관측이 {day0}로 {lag}일 뒤다(허용 {first_day_max_lag}일) - "
            f"결측이 길다. 그 사이 시세를 모르는 채로 '첫날 값'을 말할 수 없다.")
    pre = fx[pre_day]
    window = days[i0:i0 + trough_window]
    trough_day = min(window, key=lambda d: (fx[d], d))
    trough = fx[trough_day]
    if trough >= pre:
        raise RuntimeError(f"{first} 개입 뒤 {trough_window}관측일 안에 직전 수준({pre}) 아래로 내려간 날이 없다 - 되돌림을 정의할 수 없다.")
    it = bisect_right(days, trough_day)
    after = days[it:]
    pre_c, trough_c = _cents(pre), _cents(trough)
    half_day = next((d for d in after if 2 * (_cents(fx[d]) - trough_c) >= pre_c - trough_c), None)
    full_day = next((d for d in after if _cents(fx[d]) >= pre_c), None)
    until = after if full_day is None else [d for d in after if d <= full_day]
    span = [trough_day] + until
    low_day = min(span, key=lambda d: (fx[d], d))
    high_day = full_day if full_day is not None else max(span, key=lambda d: (fx[d], -d.toordinal()))
    return Retrace(pre_day, pre, day0, lag, fx[day0], trough_day, trough, len(window), half_day, full_day,
                   low_day, fx[low_day], high_day, fx[high_day])


def _cents(x: float) -> int:
    """155.23 → 15523. FRED 환율은 소수 둘째 자리라 관측값 자체는 정수로 정확히 돌아온다.

    반값 같은 파생값에는 쓰지 않는다(x.xx5의 반올림은 표현 오차와 bankers rounding에 걸린다).
    """
    return round(x * 100)


def ensure_observations(days: list[date], series_id: str, start: date, as_of: date) -> None:
    """AS_OF까지 절단한 관측일 목록이 비어 있으면 DataUnavailable로 중단한다.

    FRED는 계열 ID가 틀리거나 구간이 비어도 성공 응답에 빈 observations를 줄 수 있다.
    그대로 두면 days[-1]에서 IndexError가 나 무엇이 비었는지 알 수 없다.
    """
    if not days:
        raise DataUnavailable(
            f"{series_id}: {start} ~ {as_of} 구간에 관측이 하나도 없다 - 계열 ID·조회 시작일·AS_OF를 확인하라.")


def obs_between(days: list[date], a: date, b: date) -> int:
    """a에서 b까지의 관측일 수(a 제외, b 포함). a·b는 days 안에 있어야 한다."""
    return bisect_right(days, b) - bisect_right(days, a)


def retrace_pct(r: Retrace) -> float:
    """저점 이후 최고(또는 복귀일)까지 (직전 − 저점) 대비 몇 % 되돌렸는가. 복귀했으면 100 이상."""
    return 100.0 * (r.high_after_trough - r.trough) / (r.pre - r.trough)


def rate_change(rates: dict[date, float], days: list[date], first: date,
                horizon_obs: int) -> tuple[date, float, date, float] | None:
    """개입 첫날(당일 또는 직전 관측) 기준 horizon_obs 관측일 뒤의 금리 변화. 표본 밖이면 None."""
    base = on_or_before(days, first, "미 2년")
    i = bisect_left(days, base) + horizon_obs
    if i >= len(days):
        return None
    return base, rates[base], days[i], rates[days[i]]


def rate_change_to(rates: dict[date, float], days: list[date], first: date,
                   target: date) -> tuple[date, float, date, float]:
    """개입 첫날 기준 target(당일 또는 직전 관측)까지의 금리 변화."""
    base = on_or_before(days, first, "미 2년")
    end = on_or_before(days, target, "미 2년")
    return base, rates[base], end, rates[end]


def fmt_cho(oku: int) -> str:
    """억엔 → '15.40조엔' 표기."""
    return f"{oku / 10_000:.2f}조엔"


def main() -> None:
    # ---------------------------------------------------------------- 1. 재무성 CSV
    print("=== 재무성 일별 개입 CSV (런타임 다운로드·검산) ===")
    text = fetch_mof_csv()
    daily_all, quarters = parse_mof_csv(text)
    n_q, worst = ensure_quarter_totals(daily_all, quarters)
    print(f"  {MOF_CSV_URL}")
    print(f"  일별 행 {len(daily_all)}개 ({daily_all[0].day} ~ {daily_all[-1].day}), 분기 합계 행 {n_q}개 "
          f"({quarters[0].start} ~ {quarters[-1].end})")
    print(f"  검산: 분기마다 일별 합 = 분기 합계, 최대 괴리 {worst}억엔 (허용 행당 {QUARTER_TOL_PER_ROW}억엔)")
    daily = [r for r in daily_all if r.day >= SAMPLE_START]
    ensure_yen_buy(daily)
    ensure_monthly_window_absent(daily)
    print(f"  {SAMPLE_START} 이후 일별 행 {len(daily)}개, 전부 '{YEN_BUY}'(달러 매도) - 확인")
    for r in daily:
        print(f"    {r.day}  {r.amount_oku:>7,}억엔  {r.pair}")
    print(f"  {SAMPLE_START.year}년 이후 개입이 있는 분기의 합계 행(억엔 단위 반올림이라 일별 합과 1억엔 다를 수 있다):")
    for q in quarters:
        if q.start >= SAMPLE_START and q.amount_oku:
            s = sum(r.amount_oku for r in daily if q.start <= r.day <= q.end)
            print(f"    {q.start} ~ {q.end}  분기 합계 {q.amount_oku:>8,}  일별 합 {s:>8,}")
    w = MONTHLY_ONLY_WINDOW
    if w is not None:
        print(f"  + 월차 공표만 있는 창: {w['start']} ~ {w['period_end']}  {w['amount_oku']:,}억엔 "
              f"({w['published']} 공표, 일별 미공표 - 상수)")

    # ---------------------------------------------------------------- 2. FRED
    print("\n=== FRED 계열 정의 (제목 검산) ===")
    fred = FredClient()
    for sid in (FX_ID, US2Y_ID):
        title = fred.title(sid)
        ensure_definition(sid, title)
        print(f"  {sid:<8} {title}")
    fx_raw = fred.series(FX_ID, start=FRED_START.isoformat())
    us2_raw = fred.series(US2Y_ID, start=FRED_START.isoformat())
    fx_days = sorted(d for d in fx_raw if d <= AS_OF)
    us2_days = sorted(d for d in us2_raw if d <= AS_OF)
    ensure_observations(fx_days, FX_ID, FRED_START, AS_OF)
    ensure_observations(us2_days, US2Y_ID, FRED_START, AS_OF)
    fx = {d: fx_raw[d] for d in fx_days}
    us2 = {d: us2_raw[d] for d in us2_days}
    ensure_fresh(fx_days[-1], AS_OF)
    ensure_fresh(us2_days[-1], AS_OF)
    print(f"  AS_OF {AS_OF}, {FX_ID} 관측 {len(fx_days)}일 ({fx_days[0]} ~ {fx_days[-1]}), "
          f"{US2Y_ID} 관측 {len(us2_days)}일 (~ {us2_days[-1]})")
    print(f"  * {FX_ID}는 뉴욕 정오 매입률. 도쿄 시간 개입은 당일 값에 반영되지만 뉴욕 정오 이후 개입은 다음 관측일에 반영된다.")

    # ---------------------------------------------------------------- 3. 에피소드
    episodes = build_episodes(daily)
    print(f"\n=== 에피소드 (직전 개입일로부터 {EPISODE_GAP_DAYS}일 안이면 하나로 묶음) ===")
    print(f"  {'#':<3}{'첫 개입일':<12}{'마지막 개입일':<24}{'일수':>4}  {'합계(억엔)':>10}  {'조엔':>8}")
    for i, e in enumerate(episodes, 1):
        last = e.last.isoformat() if e.last else f"미공표(월차 창 종료 {e.period_end})"
        n = str(e.n_days) if e.n_days is not None else "?"
        print(f"  {i:<3}{e.first!s:<12}{last:<24}{n:>4}  {e.amount_oku:>10,}  {fmt_cho(e.amount_oku):>8}")

    # ---------------------------------------------------------------- 4. 연도별 합계
    print("\n=== 연도별 합계 ===")
    totals = yearly_totals(episodes)
    for y in sorted(totals):
        print(f"  {y}년  {totals[y]:>9,}억엔  {fmt_cho(totals[y])}")
    latest = max(totals)
    older = sum(v for y, v in totals.items() if y < latest)
    n_latest = sum(1 for e in episodes if e.first.year == latest)
    label = "두 창" if (w is not None and n_latest == 2) else f"에피소드 {n_latest}개"
    print(f"  {latest}년 {label} 합계 {fmt_cho(totals[latest])} vs {'+'.join(str(y) for y in sorted(totals) if y < latest)} "
          f"합계 {fmt_cho(older)} ({'크다' if totals[latest] > older else '작다'}, 차이 {fmt_cho(abs(totals[latest] - older))})")
    biggest = max(episodes, key=lambda e: e.amount_oku)
    print(f"  단일 에피소드 최대: {biggest.first} 시작 {fmt_cho(biggest.amount_oku)}")

    # ---------------------------------------------------------------- 5. 되돌림
    print(f"\n=== 에피소드별 달러-엔 되돌림 ({FX_ID}, 직전 관측 대비) ===")
    print(f"  직전 = 개입 첫날 직전 관측일 값. 저점 = 첫날부터 {TROUGH_WINDOW_OBS}관측일 안 최저. "
          f"50%·100% 복귀 = 저점 이후 처음 그 수준 이상을 찍은 날. 일수 = 개입 첫날 기준 달력일(관측일).")
    results: list[tuple[Episode, Retrace]] = []
    for e in episodes:
        results.append((e, measure_retrace(fx, fx_days, e.first)))
    lagged = [(e.first, r.day0, r.day0_lag) for e, r in results if r.day0_lag]
    print(f"  검산: 에피소드 {len(results)}개 중 첫 개입일이 FRED 관측일인 것 {len(results) - len(lagged)}개"
          + (f", 다음 관측일을 쓴 것 {lagged}" if lagged else "")
          + f" (도쿄 휴장일 개입 2024-04-29도 뉴욕은 열려 있어 관측이 있다; 허용 간격 {FIRST_DAY_MAX_LAG}일)")
    print(f"\n  {'첫 개입일':<12}{'직전(일자)':<20}{'첫날':>8}{'저점(일자)':>20}{'하락':>14}"
          f"{'50% 복귀':>22}{'100% 복귀':>22}")
    for e, r in results:
        drop = r.pre - r.trough
        half = (f"{r.half_day} {(r.half_day - e.first).days}일({obs_between(fx_days, r.day0, r.half_day)})"
                if r.half_day else "미도달")
        full = (f"{r.full_day} {(r.full_day - e.first).days}일({obs_between(fx_days, r.day0, r.full_day)})"
                if r.full_day else "미복귀")
        print(f"  {e.first!s:<12}{f'{r.pre:.2f} ({r.pre_day})':<20}{r.fx0:>8.2f}"
              f"{f'{r.trough:.2f} ({r.trough_day})':>20}{f'-{drop:.2f}엔 -{100 * drop / r.pre:.1f}%':>14}"
              f"{half:>22}{full:>22}")
    short = [(e.first, r.trough_obs) for e, r in results if r.trough_obs < TROUGH_WINDOW_OBS]
    if short:
        print(f"  * 저점 창 미완(표본 끝에 걸림): " + ", ".join(f"{f} 창 {n}관측일" for f, n in short))
    else:
        print(f"  검산: 에피소드 {len(results)}개 모두 저점 창 {TROUGH_WINDOW_OBS}관측일이 표본 안에 찼다")
    print()
    for e, r in results:
        lag = "" if r.day0_lag == 0 else f" (개입일이 FRED 관측일이 아니라 {r.day0_lag}일 뒤 {r.day0} 값을 첫날로 씀)"
        if r.full_day:
            print(f"  {e.first}: 직전 {r.pre:.2f} → 저점 {r.trough:.2f}({r.trough_day}) → 복귀 {r.full_day} "
                  f"{fx[r.full_day]:.2f}, {(r.full_day - e.first).days}일. 복귀 전 최저 {r.low_before_full:.2f}"
                  f"({r.low_before_full_day}){lag}")
        else:
            print(f"  {e.first}: 직전 {r.pre:.2f} → 저점 {r.trough:.2f}({r.trough_day}) → 미복귀. "
                  f"저점 이후 최고 {r.high_after_trough:.2f}({r.high_after_trough_day}), 되돌림 {retrace_pct(r):.0f}%, "
                  f"마지막 관측 {fx[fx_days[-1]]:.2f}({fx_days[-1]}){lag}")
    fast = [(e, r) for e, r in results if r.full_day and (r.full_day - e.first).days <= 60]
    slow = [(e, r) for e, r in results if r.full_day and (r.full_day - e.first).days > 60]
    print(f"  60일 안 복귀 {len(fast)}회: " + ", ".join(f"{e.first} {(r.full_day - e.first).days}일" for e, r in fast))
    print(f"  60일 넘게 간 {len(slow)}회: " + ", ".join(f"{e.first} {(r.full_day - e.first).days}일" for e, r in slow))
    print(f"  미복귀 {sum(1 for _, r in results if not r.full_day)}회")

    # ---------------------------------------------------------------- 6. 미 2년
    print(f"\n=== 개입 첫날 이후 미 2년({US2Y_ID}) 변화 ===")
    hs = "".join(f"{f'+{h}관측일':>16}" for h in RATE_HORIZONS_OBS)
    print(f"  {'첫 개입일':<12}{'첫날 2년':>9}{hs}{'복귀일(또는 마지막 관측)까지':>28}")
    for e, r in results:
        cells = ""
        for h in RATE_HORIZONS_OBS:
            rc = rate_change(us2, us2_days, e.first, h)
            cells += f"{'표본 밖':>16}" if rc is None else f"{f'{rc[3]:.2f} ({(rc[3] - rc[1]) * 100:+.0f}bp)':>16}"
        target = r.full_day or fx_days[-1]
        b, bv, t, tv = rate_change_to(us2, us2_days, e.first, target)
        print(f"  {e.first!s:<12}{bv:>9.2f}{cells}{f'{tv:.2f} ({(tv - bv) * 100:+.0f}bp, {t})':>28}")
    print(f"  * 첫날 2년 = 개입 첫날(또는 직전 관측일)의 DGS2. 미복귀면 {FX_ID} 마지막 관측일({fx_days[-1]})까지. "
          f"미국 쪽 금리만 본 것이다 - 일본 정책금리·국채는 FRED에 일별 계열이 없다.")
    print(f"  복귀일에서 다음 개입 첫날까지 (달러-엔은 다음 개입의 직전 관측, 미 2년은 다음 개입 첫날):")
    for (e, r), (e2, r2) in zip(results, results[1:]):
        if r.full_day is None:
            continue
        if r.full_day >= e2.first:
            print(f"    {e.first} 에피소드는 복귀({r.full_day})가 다음 개입({e2.first})보다 뒤 - 구간 없음")
            continue
        _, v0, _, v1 = rate_change_to(us2, us2_days, r.full_day, e2.first)
        print(f"    {r.full_day} 복귀 → {e2.first} 개입: 달러-엔 {fx[r.full_day]:.2f} → {r2.pre:.2f} ({r2.pre_day}, {r2.pre - fx[r.full_day]:+.2f}엔), "
              f"미 2년 {v0:.2f} → {v1:.2f} ({(v1 - v0) * 100:+.0f}bp)")

    # ---------------------------------------------------------------- 7. 2026년 고점과 현재
    print(f"\n=== 2026년 달러-엔 고점과 AS_OF ===")
    y26 = [d for d in fx_days if d.year == 2026]
    hi = max(y26, key=lambda d: (fx[d], -d.toordinal()))
    lo = min(y26, key=lambda d: (fx[d], d))
    last = fx_days[-1]
    print(f"  2026년 최고 {fx[hi]:.2f} ({hi}), 최저 {fx[lo]:.2f} ({lo})")
    print(f"  마지막 관측 {fx[last]:.2f} ({last}) - 고점 대비 {fx[last] - fx[hi]:+.2f}엔 ({100 * (fx[last] / fx[hi] - 1):+.1f}%)")
    peak2024 = max((d for d in fx_days if d.year == 2024), key=lambda d: (fx[d], -d.toordinal()))
    print(f"  참고 2024년 최고 {fx[peak2024]:.2f} ({peak2024})")
    above160 = [d for d in y26 if fx[d] >= 160.0]
    print(f"  2026년 160엔 이상 관측일 {len(above160)}일 (첫 {above160[0] if above160 else '-'}, "
          f"마지막 {above160[-1] if above160 else '-'})")
    w_start = episodes[-1].first          # 마지막 에피소드(지금은 월차 창)의 첫 개입일
    re160 = next((d for d in fx_days if d > w_start and fx[d] >= 160.0), None)
    if re160:
        print(f"  {w_start} 개입 시작 후 처음 160엔 이상: {re160} {fx[re160]:.2f}, "
              f"{(re160 - w_start).days}일({obs_between(fx_days, on_or_before(fx_days, w_start), re160)}관측일)")
    else:
        print(f"  {w_start} 개입 시작 후 160엔 이상 관측 없음")
    after = [d for d in fx_days if d > w_start]
    worst_after = min(after, key=lambda d: fx[d] - fx[fx_days[fx_days.index(d) - 1]])
    prev_w = fx_days[fx_days.index(worst_after) - 1]
    d0 = on_or_before(fx_days, w_start)
    p0 = fx_days[fx_days.index(d0) - 1]
    print(f"  개입일 {d0} 당일 {fx[d0] - fx[p0]:+.2f}엔 ({100 * (fx[d0] / fx[p0] - 1):+.1f}%), "
          f"그 이후 최대 일일 하락 {worst_after} {fx[worst_after] - fx[prev_w]:+.2f}엔 "
          f"({100 * (fx[worst_after] / fx[prev_w] - 1):+.1f}%)")
    prev2 = fx_days[fx_days.index(worst_after) - 2]
    print(f"  그 하락일까지 이틀(2관측일): {prev2} {fx[prev2]:.2f} → {worst_after} {fx[worst_after]:.2f}, "
          f"{fx[worst_after] - fx[prev2]:+.2f}엔 ({100 * (fx[worst_after] / fx[prev2] - 1):+.1f}%)")

    # ---------------------------------------------------------------- 8. 최근 궤적
    print(f"\n=== 최근 {RECENT_DAYS}관측일 ===")
    print(f"  {'일자':<12}{FX_ID:>9}{'전일비':>8}{'%':>7}{US2Y_ID:>7}")
    for d in fx_days[-RECENT_DAYS:]:
        prev = fx_days[fx_days.index(d) - 1]
        u = us2.get(d)
        print(f"  {d!s:<12}{fx[d]:>9.2f}{fx[d] - fx[prev]:>+8.2f}{100 * (fx[d] / fx[prev] - 1):>+7.2f}"
              f"{(f'{u:.2f}' if u is not None else '-'):>7}")


if __name__ == "__main__":
    main()
