"""「2026년 회사합병결정 전수: 합병가액 산식」 재현 코드.

글: https://faros.co/insights/merger-ratio-formula-census/

금융감독원 DART 공시검색(list.json)과 공시서류원본파일(document.xml)만 쓴다.

무엇을 재는가 — 2026년 상장사 「주요사항보고서(회사합병결정)」 원본 전수의
합병비율 분포와 합병가액 산식. 4분의 3은 비율 1:0(완전자회사 흡수·무증자
합병)이라 가격 산식이 아예 작동하지 않고, 산식이 작동한 상장-상장 딜에서
법이 허용한 ±10% 할인·할증 재량(자본시장법 시행령 176조의5 1항 1호,
계열회사간)을 쓴 곳이 있는지를 원문으로 센다. 기준시가가 쓰이는 딜에 남는
재량은 기산일 선택이라는 것을 SK이노베이션-SK아이이테크놀로지 합병가액을
직접 재계산해 보인다. 기산일의 법령 정의는 '이사회 결의일과 합병계약
체결일 중 앞서는 날의 전일'(시행령 176조의5 1항 1호) — 올해 표본은 전 건
이사회가 앞서, 실질 지렛대는 이사회 날짜다. 산식 안의 또 다른 갈림길
(기준시가가 자산가치에 미달하면 자산가치를 택할 수 있는 단서)은 APS 딜이
실제로 밟았다.

함정 — 항목 추출은 단순 substring 검색을 쓰지 않는다. 회사합병결정 서식은
항목마다 ACODE가 붙은 입력 셀(<TE>/<TU>)을 갖고 있어(합병비율 OTH_MGR_RATE,
산출근거 MGR_RT_CALC, 매수예정가격 MGR_STP), 서식 구조에 앵커해야 서술문에
스친 단어를 집계하는 과대측정을 피한다. 8/19 유상증자 글과 같은 교훈이다.

함정 2 — 원본/정정 구분. 정정은 [기재정정]·[첨부정정]·[정정명령부과] 접두가
붙는다. [첨부추가]는 첨부서류를 더한 재제출이지 기재 정정이 아니므로 원본으로
센다(접두에 '정정'이 들어가는지로 가른다). 유상증자 글의 접두 규칙과 다르니
주의 — 거기서는 모든 [..] 접두를 정정으로 봤다.

함정 3 — 공시 건수 ≠ 딜 수. 상장-상장 합병은 양쪽이 각자 공시해 같은 딜이
두 번 잡힌다. 합병비율 문안의 회사쌍을 정규화해 중복을 접는다. 여기서 '딜'은
존속회사 기준 공시 묶음이다: 진에어처럼 한 공시에 두 건의 흡수(에어부산·
에어서울)가 담기면 딜 1건으로 세고, 회사쌍(법적 합병 건) 기준으로는 2쌍이다.
글의 '딜 19건'이 이 단위이고, 스크립트는 회사쌍 수도 함께 출력한다.

함정 4 — 파싱 실패 ≠ 1:0. 합병비율 셀(OTH_MGR_RATE)이 없거나 표기를 정규식이
못 읽은 공시를 1:0에 넣으면 '완전자회사 흡수' 비중이 부푼다. 1:0 판정은
필드가 존재하고 파싱된 값이 전부 0일 때만 내리고, 나머지는 '미분류'로 분리해
따로 출력한다. 같은 이유로 '할인·할증 적용 0건'도 문구 분류에만 맡기지 않고,
산출근거의 기준시가·합병가액 수치를 재계산해 산술로 검산한다.

주의 — DART의 과거 접수 목록·원문 제공 상태는 시간이 지나며 변한다. 같은
AS_OF로 다시 돌려도 그 사이 접수된 공시가 표본에 더해질 수 있다(글 시점
96건이 같은 날 저녁 재실행에서 97건이 된 사례가 실제로 있다). expected/와의
차이는 곧 '그 사이 무엇이 접수·변경됐는가'다.

실행:
    DART_API_KEY=... python3 -m analyses.merger_ratio_census
    (원본 약 100건의 원문을 내려받아 2분쯤 걸린다)
"""

from __future__ import annotations

import io
import re
import time
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date

from farosdata import DartClient

# 글을 쓴 날. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 8, 26)

START = "20260101"                    # 관측 창: 2026년 초부터 AS_OF까지

# 회사합병결정의 서식 이름. 주요사항보고서 계열(상장사·일부 기타법인)과
# 접두 없는 계열(기타법인)이 섞여 있어 둘 다 모집단에 넣고, 상장 여부는
# corp_cls(Y=유가, K=코스닥)로 가른다.
BASE_NAMES = ("주요사항보고서(회사합병결정)", "회사합병결정")

SPAC_MARKS = ("스팩", "기업인수목적")

_PREFIX_RUN = re.compile(r"^(?:\[[^\]]+\])+")
_TAG = re.compile(r"<[^>]+>")

# 합병비율 문안의 'A : B = 1 : x' 구획. 한 공시에 둘 이상일 수 있다(진에어).
_SEG = re.compile(r"([^=]+?)=\s*1(?:\.0+)?\s*:\s*([0-9][\d,.]*)")
# 구획 좌변 없이 비율 값만 뽑을 때('=' 없는 문안 대비).
_VAL = re.compile(r"1(?:\.0+)?\s*:\s*([0-9][\d,.]*)")

# 할인·할증 문구. 산출근거(MGR_RT_CALC) 안에서만 본다.
_NOT_APPLIED = re.compile(r"할[인증][^.]{0,120}?적용하지\s*(?:않|아니)")
_SPAC_DISCOUNT = re.compile(r"할인율을\s*반영한\s*평가가액")
_DISC_RATE = re.compile(r"([\d.]+)\s*%\s*할인한\s*가액")
# '할증(할인)률 : (6.67%)', '할인율 : (1.40 %)' 같은 표 형식 표기.
_DISC_RATE2 = re.compile(r"할[인증]\s*(?:\(할[인증]\))?\s*[률율]\s*[:：]\s*\(?\s*([\d.]+)\s*%")

# SK 산출근거의 가격 표기. '- 1개월 가중평균종가(기간) : 118,611원' 꼴.
_MONTH1 = re.compile(r"1개월\s*가중평균종가\s*\([^)]*\)\s*[:：]\s*([\d,]+)\s*원")
_WEEK1 = re.compile(r"1주일\s*가중평균종가\s*\([^)]*\)\s*[:：]\s*([\d,]+)\s*원")
_LASTDAY = re.compile(r"최근일\s*종가\s*\([^)]*\)\s*[:：]\s*([\d,]+)\s*원")
_MERGER_VALUE = re.compile(r"합병가액\s*[:：]\s*([\d,]+)\s*원")

# 산술 검산용 — 산출근거의 가격 표기 전반. 서식마다 문구가 달라('가중산술평균종가',
# '가중평균 주가', '①' 접두, 괄호 주석, 항목 번호 등) 헐겁게 잡되, 값 바로 앞에
# 콜론이 오는 표 형식만 본다(서술문에 스친 단어의 과대매치 방지).
# 한계 — 이 정규식들은 2026년 표본에서 실제로 관찰된 표기 변형만 커버한다.
# 여기 없는 새 서식은 check_no_discount가 자동 해석하지 않고 'no_data'(검산
# 불가)로 돌려보내며, 출력의 '검산 불가 N건' 줄에 드러난다.
_ANY_MONTH = re.compile(
    r"1개월[^:：원]{0,40}?평균\s*(?:종가|주가)\s*(?:\([^)]*\))?\s*[:：]\s*([\d,]+)\s*원")
_ANY_WEEK = re.compile(
    r"1주일[^:：원]{0,40}?평균\s*(?:종가|주가)\s*(?:\([^)]*\))?\s*[:：]\s*([\d,]+)\s*원")
_ANY_LAST = re.compile(
    r"최근일[^:：원]{0,20}?(?:종가|주가)\s*(?:\([^)]*\))?\s*[:：]\s*([\d,]+)\s*원")
# '합병가액 (Max[A, B]) : 2,000원', '합병가액[Max(①,②)]: 7,706 원', '합병가액/1주 : 4,336 원'.
_ANY_VALUE = re.compile(r"합병가액[^:：원]{0,20}[:：]\s*([\d,]+)\s*원")
# '④ 기준시가 : 7,706원' 표 형식과 '기준시가(4,789원)' 괄호 형식.
_ANY_BASEPRICE = re.compile(
    r"기준시가[^:：원]{0,20}[:：]\s*([\d,]+)\s*원|기준시가\s*\(\s*([\d,]+)\s*원\s*\)")
_ANY_ASSET = re.compile(
    r"자산가치[^:：원]{0,20}[:：]\s*([\d,]+)\s*원|자산가치\s*\(\s*([\d,]+)\s*원\s*\)")

# SK 산식 재현에 반드시 필요한 두 공시. 다운로드 실패 시 즉시 중단한다.
SK_RCPNOS = ("20260825000420", "20260825000424")

# 원문 다운로드 재시도 횟수와 첫 백오프(초). 1초 → 2초 → 포기.
_FETCH_TRIES = 3
_FETCH_BACKOFF = 1.0


def prefixes(report_nm: str) -> list[str]:
    """보고서명 앞의 [..] 접두 목록. '[정정명령부과][기재정정]…' → 둘 다."""
    m = _PREFIX_RUN.match(report_nm.strip())
    return re.findall(r"\[([^\]]+)\]", m.group(0)) if m else []


def base_name(report_nm: str) -> str:
    """접두를 벗긴 서식 이름."""
    return _PREFIX_RUN.sub("", report_nm.strip())


def is_correction(report_nm: str) -> bool:
    """정정본인가. '정정'이 든 접두([기재정정]·[첨부정정]·[정정명령부과])만
    정정으로 본다. [첨부추가]는 원본이다."""
    return any("정정" in p for p in prefixes(report_nm))


def parse_ratio_value(token: str) -> float:
    """비율 우변 표기를 수치로.

    '0.1174540', '0.0000000', 천단위 쉼표('1,306.4048276')를 처리한다.
    소수점 없는 0 접두 정수('02806763')는 소수점 누락 오기로 보고 '0.'을
    복원한다 — 파라택시스이더리움 20260407 원문이 '1:02806763'인데 상대측
    공시(파라택시스코리아)는 같은 딜을 0.2806763으로 적었다.
    """
    t = token.replace(",", "").rstrip(".")
    if "." not in t and t.startswith("0") and t.strip("0"):
        t = "0." + t.lstrip("0")
    return float(t)


def ratio_values(rate_text: str) -> list[float]:
    """합병비율 문안에서 '1 : x'의 x를 전부 뽑는다."""
    return [parse_ratio_value(v) for v in _VAL.findall(rate_text)]


def classify_ratio(rate_text: str | None) -> str:
    """합병비율 셀 하나의 분류: 'unparsed' / 'zero' / 'nonzero'.

    1:0 판정은 필드가 존재하고 파싱된 값이 전부 0일 때만 내린다. 필드가
    없거나(ACODE 추출 실패) 정규식이 아무 값도 못 뽑은 표기("합병비율은
    해당 없음" 류)는 '미분류(unparsed)'로 분리한다 — 파싱 실패를 완전자회사
    흡수로 오인하면 1:0 비중이 부풀기 때문이다.
    """
    if rate_text is None:
        return "unparsed"
    vals = ratio_values(rate_text)
    if not vals:
        return "unparsed"
    return "nonzero" if any(v > 0 for v in vals) else "zero"


def classify_discount(calc_text: str, is_spac: bool) -> str:
    """딜 하나의 할인·할증 분류: 'applied' / 'stated_no' / 'silent'.

    '적용하지 않았다' 명기(_NOT_APPLIED)가 없는데 할인 문구(_SPAC_DISCOUNT·
    _DISC_RATE·_DISC_RATE2)가 있으면 '적용'으로 분류한다. 비스팩 딜에서
    '적용'이 나오면 글의 결론(적용 0건)이 뒤집히는 사안이라 그대로 출력한다.
    """
    if is_spac and _SPAC_DISCOUNT.search(calc_text):
        return "applied"
    if _NOT_APPLIED.search(calc_text):
        return "stated_no"
    if (_SPAC_DISCOUNT.search(calc_text) or _DISC_RATE.search(calc_text)
            or _DISC_RATE2.search(calc_text)):
        return "applied"
    return "silent"


def _nums(matches: list) -> list[int]:
    """findall 결과(문자열 또는 대안 그룹 튜플)를 정수 목록으로."""
    out = []
    for m in matches:
        token = m if isinstance(m, str) else next(g for g in m if g)
        out.append(int(token.replace(",", "")))
    return out


def check_no_discount(calc_text: str) -> str:
    """산출근거 한 건의 산술 검산: 합병가액이 정말 기준시가 그대로인가.

    기준시가를 두 경로로 얻는다 — (a) 3요소(1개월·1주일·최근일)를 다시
    산술평균, (b) '기준시가 : x원' 명기값. 각 기준시가가 공시된 합병가액
    어딘가와 ±1원 안에서 일치해야 무할인이다. ±1원 허용은 공시가 반올림·
    절사한 구성값으로 재계산할 때 생기는 끝수 차이 때문이다(파라택시스:
    재계산 1,764원 vs 공시 1,763원, 세기상사: 재계산 5,800.67원 vs 공시
    5,800원). 실제 할인은 1%만 돼도 수원~수천원 차이라 검산력은 잃지 않는다.

    반환:
      'ok'       — 기준시가가 합병가액과 일치(무할인 확인)
      'asset'    — 기준시가가 자산가치에 미달해 자산가치를 합병가액으로 쓴
                   예외 분기(시행령 176조의5 1항 2호 가목 단서) 확인
      'mismatch' — 기준시가가 있는데 어느 합병가액과도 다르다(할인·할증 의심)
      'no_data'  — 기준시가를 추출하지 못했다(검산 불가)
    """
    months = _nums(_ANY_MONTH.findall(calc_text))
    weeks = _nums(_ANY_WEEK.findall(calc_text))
    lasts = _nums(_ANY_LAST.findall(calc_text))
    values = _nums(_ANY_VALUE.findall(calc_text))
    assets = _nums(_ANY_ASSET.findall(calc_text))
    bases: list[float] = [(m + w + l) / 3 for m, w, l in zip(months, weeks, lasts)]
    bases += [float(b) for b in _nums(_ANY_BASEPRICE.findall(calc_text))]
    if not bases:
        return "no_data"
    verdicts = []
    for base in bases:
        if any(abs(v - base) <= 1.0 for v in values):
            verdicts.append("ok")
        elif any(a in values and a > base for a in assets):
            verdicts.append("asset")
        else:
            verdicts.append("mismatch")
    if "mismatch" in verdicts:
        return "mismatch"
    return "asset" if "asset" in verdicts else "ok"


def norm_name(name: str) -> str:
    """회사명 정규화 — 법인 접미·괄호 주석·공백을 벗겨 양측 공시를 짝짓는다."""
    s = re.sub(r"\([^)]*\)|㈜|주식회사", "", name)
    return re.sub(r"\s+", "", s)


def parse_ratio_segments(rate_text: str) -> list[tuple[str, str, float]]:
    """'A : B = 1 : x' 구획을 (A, B, x)로 전부 뽑는다."""
    out: list[tuple[str, str, float]] = []
    for m in _SEG.finditer(rate_text):
        parts = [p.strip() for p in m.group(1).split(":") if p.strip()]
        if len(parts) < 2:
            continue
        out.append((parts[-2], parts[-1], parse_ratio_value(m.group(2))))
    return out


def round_won(x: float) -> int:
    """원 단위 반올림(0.5 올림). round()의 은행가 반올림을 피해 못박는다."""
    return int(x + 0.5)


def _fetch_document(api_key: str, rcept_no: str) -> str | None:
    """공시서류원본파일(document.xml)을 받아 본문 문자열로 돌려준다."""
    url = (f"https://opendart.fss.or.kr/api/document.xml"
           f"?crtfc_key={api_key}&rcept_no={rcept_no}")
    with urllib.request.urlopen(url, timeout=60) as resp:
        blob = resp.read()
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        return None  # 오류 응답(JSON)이 온 경우
    raw = zf.read(zf.namelist()[0])
    for enc in ("utf-8", "cp949", "euc-kr"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return None


def _fetch_with_retry(api_key: str, rcept_no: str) -> str | None:
    """원문을 재시도(최대 _FETCH_TRIES회, 백오프)로 받는다. 끝내 실패하면 None.

    일시적 타임아웃 한 건이 그 공시를 모집단에서 조용히 빼면 이후 통계 전체가
    축소 표본이 되므로, 실패는 삼키지 말고 호출부에서 목록으로 모아 출력한다.
    """
    for attempt in range(_FETCH_TRIES):
        try:
            doc = _fetch_document(api_key, rcept_no)
        except Exception:
            doc = None
        if doc is not None:
            return doc
        if attempt + 1 < _FETCH_TRIES:
            time.sleep(_FETCH_BACKOFF * 2 ** attempt)
    return None


def ensure_sk_documents(docs: dict[str, str]) -> None:
    """SK 산식 재현에 필요한 두 원문이 있는지 — 없으면 즉시 중단한다.

    다른 공시의 실패는 '부분 표본' 경고와 함께 계산을 계속하지만, 이 두 건이
    없으면 글의 핵심 절(원 단위 재현)이 통째로 빠지므로 조용히 넘어가지 않는다.
    """
    missing_sk = [no for no in SK_RCPNOS if no not in docs]
    if missing_sk:
        raise RuntimeError(
            f"SK 산식 재현에 필요한 원문을 받지 못했다: rcpNo {', '.join(missing_sk)} — "
            f"네트워크 상태를 확인해 재실행하거나, DART의 원문 제공 상태를 확인하라.")


def acode_field(xml: str, acode: str) -> str | None:
    """서식 입력 셀(<TE>/<TU> ACODE=..)의 값 텍스트. 없으면 None."""
    m = re.search(rf'<T[EU][^>]*ACODE="{acode}"[^>]*>(.*?)</T[EU]>', xml, re.S)
    if not m:
        return None
    return re.sub(r"\s+", " ", _TAG.sub(" ", m.group(1))).strip()


def main() -> None:
    dart = DartClient()
    api_key = dart._key  # document.xml은 클라이언트가 감싸지 않아 직접 쓴다.
    end = AS_OF.strftime("%Y%m%d")

    # ---------------------------------------------------------------- 1. 원자료
    rows = dart.filings(START, end, "B")
    census = [r for r in rows if base_name(r["report_nm"]) in BASE_NAMES]
    originals = [r for r in census if not is_correction(r["report_nm"])]
    corrections = [r for r in census if is_correction(r["report_nm"])]
    listed = [r for r in originals if r["corp_cls"] in ("Y", "K")]

    print(f"[원자료] 주요사항보고 전체 {len(rows)}건 ({START}~{end})")
    print(f"  회사합병결정 {len(census)}건 = 원본 {len(originals)} "
          f"+ 정정 {len(corrections)}")
    print(f"  원본 중 상장사(Y·K) {len(listed)}건 — 이하 이 {len(listed)}건이 모집단")

    # ---------------------------------------------------------------- 2. 원문 전수
    docs: dict[str, str] = {}
    failed: list[str] = []
    for i, r in enumerate(listed, start=1):
        doc = _fetch_with_retry(api_key, r["rcept_no"])
        if doc is None:
            failed.append(r["rcept_no"])
        else:
            docs[r["rcept_no"]] = doc
        if i % 30 == 0:
            print(f"  … 원문 {i}/{len(listed)}건 내려받음")
        time.sleep(0.12)
    print(f"\n=== 원문 파싱 ===")
    print(f"  {len(listed)}건 중 원문 확보 {len(docs)}건, 실패 {len(failed)}건")
    if failed:
        print(f"  경고: 다운로드 실패 rcpNo — {', '.join(failed)}")
        print(f"  경고: 이하 모든 통계는 실패분을 제외한 부분 표본이다")
    ensure_sk_documents(docs)
    partial = " — 부분 표본(다운로드 실패 제외)" if failed else ""

    zero: list[dict] = []          # 비율 1:0 — 필드가 있고 파싱값이 전부 0
    nonzero: list[dict] = []       # 비율이 있는 공시
    unparsed: list[dict] = []      # 미분류 — 필드 부재 또는 표기 미인식
    rate_of: dict[str, str] = {}
    calc_of: dict[str, str] = {}
    for r in listed:
        doc = docs.get(r["rcept_no"])
        if doc is None:
            continue
        rate = acode_field(doc, "OTH_MGR_RATE")
        rate_of[r["rcept_no"]] = rate or ""
        calc_of[r["rcept_no"]] = acode_field(doc, "MGR_RT_CALC") or ""
        bucket = {"zero": zero, "nonzero": nonzero, "unparsed": unparsed}
        bucket[classify_ratio(rate)].append(r)

    n = len(zero) + len(nonzero) + len(unparsed)
    print(f"\n=== 합병비율 분포 (원문 확보 {n}건){partial} ===")
    print(f"  1:0 (완전자회사 흡수·무증자 합병)  {len(zero):>3}건 ({len(zero) / n:.0%})"
          f"  — 가격 산식이 작동하지 않는다")
    print(f"  비율 있음                          {len(nonzero):>3}건 ({len(nonzero) / n:.0%})")
    print(f"  미분류 (필드 부재·표기 미인식)     {len(unparsed):>3}건")
    if unparsed:
        for r in unparsed:
            print(f"    미분류: {r['rcept_no']} {r['corp_name']} — "
                  f"비율 셀 {'부재' if rate_of[r['rcept_no']] == '' else repr(rate_of[r['rcept_no']][:60])}")
        print(f"  경고: 미분류 {len(unparsed)}건은 1:0에도 '비율 있음'에도 넣지 않았다. "
              f"위 분포·이하 딜 통계는 이만큼 불완전하다 — 원문을 눈으로 확인하라")

    # 비율 있는 공시를 회사쌍으로 접는다. 상장-상장 딜은 양쪽이 각자 공시한다.
    deals: dict[frozenset, list[dict]] = defaultdict(list)
    for r in nonzero:
        segs = parse_ratio_segments(rate_of[r["rcept_no"]])
        names = frozenset(norm_name(nm) for a, b, _ in segs for nm in (a, b))
        deals[names or frozenset({r["corp_name"]})].append(r)
    dup_pairs = sum(1 for rs in deals.values() for _ in rs[1:])
    spac_deals = [k for k in deals
                  if any(mark in nm for nm in k for mark in SPAC_MARKS)]
    # 회사쌍(법적 합병 건) 수 — 진에어처럼 한 딜에 흡수가 둘이면 2쌍으로 센다.
    pair_keys: set[frozenset] = set()
    for key, rs in deals.items():
        segs = parse_ratio_segments(rate_of[rs[0]["rcept_no"]])
        if segs:
            pair_keys |= {frozenset((norm_name(a), norm_name(b))) for a, b, _ in segs}
        else:
            pair_keys.add(key)
    print(f"\n  비율 있는 공시 {len(nonzero)}건 → 회사쌍 중복(양측 공시) {dup_pairs}쌍을 접으면 "
          f"딜 {len(deals)}건")
    print(f"    (딜 = 존속회사 기준 공시 묶음. 한 공시의 복수 흡수는 한 딜로 세므로 "
          f"법적 합병 건수인 회사쌍 기준으로는 {len(pair_keys)}쌍)")
    print(f"    스팩 합병 {len(spac_deals)}건 + 비스팩 {len(deals) - len(spac_deals)}건")

    # ---------------------------------------------------------------- 3. 할인·할증
    # 산출근거(MGR_RT_CALC)에서 기준시가 산식 구성과 할인·할증 문구를 본다.
    formula_all3 = sum(
        1 for r in nonzero
        if all(kw in calc_of[r["rcept_no"]] for kw in ("1개월", "1주일", "최근일"))
    )
    print(f"\n=== 할인·할증 — 법이 준 ±10% 재량은 쓰였나{partial} ===")
    print(f"  비율 있는 공시 {len(nonzero)}건 중 기준시가 산식 3요소"
          f"(1개월 가중산술평균·1주일·최근일)를 명기한 공시 {formula_all3}건")

    applied, stated_no, silent = [], [], []
    for key, rs in sorted(deals.items(), key=lambda kv: kv[1][0]["rcept_no"]):
        calcs = " ".join(calc_of[r["rcept_no"]] for r in rs)
        verdict = classify_discount(calcs, key in spac_deals)
        {"applied": applied, "stated_no": stated_no,
         "silent": silent}[verdict].append((key, rs))
    non_spac_applied = [(k, rs) for k, rs in applied if k not in spac_deals]
    print(f"\n  비스팩 딜 {len(deals) - len(spac_deals)}건 (상장-상장 또는 상장-비상장):")
    print(f"    할인·할증 적용            {len(non_spac_applied)}건")
    print(f"    '적용하지 않았다' 명기     "
          f"{sum(1 for k, _ in stated_no if k not in spac_deals)}건")
    print(f"    할인·할증 언급 없음        "
          f"{sum(1 for k, _ in silent if k not in spac_deals)}건")
    for key, rs in non_spac_applied:
        print(f"    !! 비스팩 할인·할증 적용: {rs[0]['rcept_dt']} {rs[0]['corp_name']} — "
              f"글의 '적용 0건' 결론과 어긋난다")
    print(f"  → 계열 상장-상장 합병(SK, 대한항공-아시아나, 진에어-에어부산, "
          f"휴맥스, 로젠-모다이노칩 등)에서 ±10% 적용 {len(non_spac_applied)}건")

    # 문구 분류만으로는 '언급 없음' 딜의 무할인을 보증하지 못한다. 산출근거의
    # 기준시가·합병가액 수치를 재계산해 산술로 검산한다(check_no_discount 참조).
    checked: dict[str, list] = {"ok": [], "asset": [], "mismatch": [], "no_data": []}
    for key, rs in sorted(deals.items(), key=lambda kv: kv[1][0]["rcept_no"]):
        if key in spac_deals:
            continue  # 스팩은 할인 반영이 정상이라 무할인 검산 대상이 아니다
        verdicts = [check_no_discount(calc_of[r["rcept_no"]]) for r in rs]
        if "mismatch" in verdicts:
            v = "mismatch"
        elif all(x == "no_data" for x in verdicts):
            v = "no_data"
        elif "asset" in verdicts:
            v = "asset"
        else:
            v = "ok"
        checked[v].append((key, rs))
    print(f"\n  산술 검산 — 비스팩 {len(deals) - len(spac_deals)}딜의 합병가액이 "
          f"정말 기준시가 그대로인가 (±1원 허용, 반올림·절사 끝수 차이만 흡수):")
    print(f"    기준시가 = 합병가액 일치(무할인 확인)   {len(checked['ok'])}건")
    print(f"    자산가치 예외(기준시가<자산가치 단서)    {len(checked['asset'])}건"
          + (" — " + ", ".join(rs[0]["corp_name"] for _, rs in checked["asset"])
             if checked["asset"] else ""))
    print(f"    불일치(할인·할증 의심)                  {len(checked['mismatch'])}건")
    print(f"    검산 불가(수치 미추출)                  {len(checked['no_data'])}건")
    for key, rs in checked["mismatch"]:
        print(f"    !! 불일치: {rs[0]['rcept_dt']} {rs[0]['corp_name']} — "
              f"산출근거 원문을 눈으로 확인하라. 글의 '적용 0건' 결론이 걸린 사안이다")
    for key, rs in checked["no_data"]:
        print(f"    ?? 검산 불가: {rs[0]['rcept_dt']} {rs[0]['corp_name']} — "
              f"서식이 달라 수치를 못 뽑았다. 조용히 통과시키지 않고 여기 남긴다")
    print(f"\n  스팩 딜 {len(spac_deals)}건은 전부 스팩(상장) 측 기준주가에 할인율을 반영"
          f"(공모가 2,000원 환원 관행 — 비계열이라 한도는 ±30%):")
    for key, rs in applied:
        if key not in spac_deals:
            continue
        calc = calc_of[rs[0]["rcept_no"]]
        m = _DISC_RATE.search(calc) or _DISC_RATE2.search(calc)
        rate_txt = f"할인 {m.group(1)}%" if m else "할인율 표기 미상"
        print(f"    {rs[0]['rcept_dt']}  {rs[0]['corp_name']:<12} {rate_txt}")

    # ---------------------------------------------------------------- 4. SK 산식 재현
    sk = {r["corp_name"]: r for r in listed
          if r["corp_name"] in ("SK이노베이션", "SK아이이테크놀로지")}
    print(f"\n=== SK이노베이션-SK아이이테크놀로지 산식 재현 "
          f"(rcpNo {', '.join(sk[c]['rcept_no'] for c in sorted(sk))}) ===")
    doc = docs[sk["SK이노베이션"]["rcept_no"]]
    calc = acode_field(doc, "MGR_RT_CALC") or ""
    months = [int(v.replace(",", "")) for v in _MONTH1.findall(calc)]
    weeks = [int(v.replace(",", "")) for v in _WEEK1.findall(calc)]
    lasts = [int(v.replace(",", "")) for v in _LASTDAY.findall(calc)]
    values = [int(v.replace(",", "")) for v in _MERGER_VALUE.findall(calc)]
    rate_text = acode_field(doc, "OTH_MGR_RATE") or ""
    disclosed_ratio = re.search(r"1\s*:\s*(0\.\d+)", rate_text).group(1)
    base_day = re.search(r"전일\((\d{4}년 \d{2}월 \d{2}일)\)", rate_text).group(1)

    labels = ("SK이노베이션(존속)", "SK아이이테크(소멸)")
    print(f"  기산일(이사회 결의일과 합병계약일 중 앞서는 날의 전일 — 이 딜은 이사회가 앞선다) = {base_day}")
    print(f"  {'':<20}{'1개월가중':>10}{'1주일가중':>10}{'최근일종가':>10}"
          f"{'산술평균':>12}{'공시 합병가액':>12}")
    computed = []
    for i, label in enumerate(labels):
        avg = round_won((months[i] + weeks[i] + lasts[i]) / 3)
        computed.append(avg)
        ok = "일치" if avg == values[i] else "불일치!"
        print(f"  {label:<20}{months[i]:>10,}{weeks[i]:>10,}{lasts[i]:>10,}"
              f"{avg:>12,}{values[i]:>12,}  {ok}")
    my_ratio = f"{computed[1] / computed[0]:.7f}"
    print(f"  합병비율: 재계산 {computed[1]:,}/{computed[0]:,} = 1:{my_ratio} vs "
          f"공시 1:{disclosed_ratio} — "
          f"{'일치' if my_ratio == disclosed_ratio else '불일치!'}")

    # ---------------------------------------------------------------- 5. 기산일 효과
    # 산식의 세 값 중 둘(1개월·1주일 가중평균)은 기산일을 어디에 두느냐가 정한다.
    # 기산일 종가(=최근일종가)와 견주면 산식이 시세를 얼마나 끌어내렸는지 보인다.
    print(f"\n=== 기산일 효과 — 남은 재량은 산식이 아니라 날짜다 ===")
    gap = computed[1] / lasts[1] - 1
    print(f"  SK아이이테크 합병가액 {computed[1]:,}원 vs 기산일({base_day}) 종가 "
          f"{lasts[1]:,}원 → {gap:+.1%}")
    close_ratio = lasts[1] / lasts[0]
    print(f"  양사 기산일 종가만으로 계산한 비율  1:{close_ratio:.6f}")
    print(f"  산식 비율                          1:{disclosed_ratio}")
    print(f"  차이  {close_ratio / float(disclosed_ratio) - 1:+.1%} — 한 달 주가가 "
          f"어느 방향으로 왔느냐에 따라 산식은 최근 시세보다 유리할 수도 불리할 수도 있다")

    # ---------------------------------------------------------------- 6. 딜 목록
    print(f"\n=== 비율 있는 딜 {len(deals)}건 전체 ===")
    print(f"  {'접수일':<10}{'회사쌍 (존속 : 소멸)':<44}{'비율':<22}"
          f"{'할인·할증':<12}{'스팩':<4}{'양측공시'}")
    applied_keys = {k for k, _ in applied}
    stated_keys = {k for k, _ in stated_no}
    for key, rs in sorted(deals.items(), key=lambda kv: kv[1][0]["rcept_no"]):
        segs = parse_ratio_segments(rate_of[rs[0]["rcept_no"]])
        pair = "; ".join(f"{norm_name(a)}:{norm_name(b)}" for a, b, _ in segs)
        ratio = "; ".join(f"1:{v:.7f}" for _, _, v in segs)
        disc = ("스팩할인" if key in spac_deals and key in applied_keys
                else "적용" if key in applied_keys
                else "미적용 명기" if key in stated_keys else "언급 없음")
        spac = "○" if key in spac_deals else "-"
        both = "○" if len(rs) > 1 else "-"
        print(f"  {rs[0]['rcept_dt']:<10}{pair:<44}{ratio:<22}{disc:<12}{spac:<4}{both}")

    # ---------------------------------------------------------------- 7. 매수예정가격
    # 서식의 '주식매수청구권에 관한 사항 - 매수예정가격'(MGR_STP). 합병가액과
    # 별도 산식(영업일 기준 2개월·1개월·1주일 가중평균의 산술평균)이라 다르다.
    print(f"\n=== SK 두 건의 주식매수청구 매수예정가격 (서식 MGR_STP) ===")
    for corp in ("SK이노베이션", "SK아이이테크놀로지"):
        stp = acode_field(docs[sk[corp]["rcept_no"]], "MGR_STP") or "(없음)"
        note = ""
        if stp.replace(",", "").isdigit() and corp == "SK아이이테크놀로지":
            note = (f"  — 합병가액 {computed[1]:,}원 대비 "
                    f"{int(stp.replace(',', '')) / computed[1] - 1:+.1%}")
        print(f"  {corp:<16} {stp:>8}{note}")
    print(f"  (SK이노베이션은 소규모합병이라 주식매수청구권 자체가 없다)")


if __name__ == "__main__":
    main()
