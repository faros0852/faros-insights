"""「유상증자 공시 10건 중 7건은 정정본이다」 재현 코드.

글: https://faros.co/insights/rights-issue-correction-census/

금융감독원 DART 공시검색(list.json), 공시서류원본파일(document.xml),
유상증자 결정 주요정보(piicDecsn.json)만 쓴다.

방법 — 관측 창 6개월의 「주요사항보고서(유상증자결정)」 접수를 전부 받은 뒤,
정정본(「[기재정정]…」 등)은 원문을 내려받아 정정신고 머리말을 파싱한다.
머리말에는 '정정대상 공시서류의 최초제출일'과 '정정사항(항목·정정전·정정후)'
표가 정형으로 들어 있어, 정정이 어느 원본의 몇 차 정정인지와 무엇을 고쳤는지를
공시 원문만으로 복원할 수 있다.

주의 — 유상증자 결정 주요정보 API(piicDecsn)는 같은 건의 최신 상태 한 행만
돌려주므로 정정 전후 비교에는 쓸 수 없다. 그래서 원문 파싱으로 간다.

주의 2 — 정정은 시간이 지나며 쌓인다(우측검열). '정정될 확률'은 접수 후 30일
관측이 확보된 원본 코호트로만 계산한다. 8/6 글과 같은 원칙이다.

실행:
    DART_API_KEY=... python3 -m analyses.rights_issue_corrections
"""

from __future__ import annotations

import io
import re
import time
import urllib.request
import zipfile
from collections import Counter, defaultdict
from datetime import date, timedelta

from farosdata import DartClient

# 글을 쓴 날. 이 시점의 원자료로 아래 숫자들이 나왔다.
AS_OF = date(2026, 8, 19)

WINDOW_DAYS = 182                     # 관측 창: 약 6개월
COHORT_MARGIN = 30                    # 정정 확률 계산에 요구하는 최소 관측일

TARGET = "주요사항보고서(유상증자결정)"
PREFIX = re.compile(r"^\[([^\]]+)\]")

# 유상증자결정 서식의 항목 이름들. 정정사항 표의 '항 목' 열에는 서식 번호가 붙어
# 나오므로(예: "9. 납입일", "12. 신주의 상장 예정일"), 번호 접두가 붙은 표기를
# 우선 매칭한다. 단순 부분 문자열 매칭은 정정사유 서술("기준주가 하락에 따라…")에
# 스친 단어까지 세는 과대측정이 있어 쓰지 않는다. 번호 없는 표를 위해, 문서에
# 번호 접두 매칭이 하나도 없을 때만 느슨한 매칭으로 물러난다.
ITEM_CONCEPTS = [
    ("신주의 종류와 수", r"신주의\s*종류와\s*수"),
    ("1주당 액면가액", r"1주당\s*액면가액"),
    ("증자전 발행주식총수", r"증자전\s*발행주식총수"),
    ("자금조달의 목적", r"자금조달의\s*목적"),
    ("증자방식", r"증자방식"),
    ("신주 발행가액", r"신주\s*발행가액"),
    ("기준주가", r"기준주가"),
    ("할인율", r"할인율|할증율"),
    ("신주배정기준일", r"신주배정기준일"),
    ("1주당 신주배정주식수", r"1주당\s*신주배정주식수"),
    ("청약(예정)일", r"청약(?:예정)?일"),
    ("납입일", r"납입일"),
    ("배당기산일", r"배당기산일"),
    ("신주권교부예정일", r"신주권교부예정일"),
    ("신주의 상장 예정일", r"신주의\s*상장\s*예정일"),
    ("신주인수권증서", r"신주인수권증서"),
    ("이사회결의일", r"이사회결의일"),
    ("우리사주조합", r"우리사주조합"),
    ("현물출자", r"현물출자"),
    ("기타 투자판단", r"기타\s*투자판단"),
]

# 항목 열의 서식 번호 접두: "9.", "7-1.", "12 ." 등.
_NUM_PREFIX = r"\d{1,2}(?:-\d)?\s*\.\s*"

# 정정사항 표의 끝을 알리는 표지들. 가장 먼저 나오는 것까지만 표로 본다.
END_MARKS = ["주요사항보고서 /", "회 사 명", "유상증자 결정 1."]


# piicDecsn 연속 호출 간격(초).
_PIIC_PAUSE = 0.1


def _to_date(yyyymmdd: str) -> date:
    return date(int(yyyymmdd[:4]), int(yyyymmdd[4:6]), int(yyyymmdd[6:8]))


def _norm_method(raw: str) -> str:
    """증자방식 표기를 큰 갈래로 접는다. 세부 문구는 회사마다 조금씩 다르다."""
    s = raw.replace(" ", "")
    if "제3자" in s:
        return "제3자배정"
    if "일반공모" in s and "주주" in s:
        return "주주배정후 실권주 일반공모"
    if "일반공모" in s:
        return "일반공모"
    if "주주배정" in s:
        return "주주배정"
    if "우리사주" in s:
        return "우리사주"
    return raw.strip() or "미상"


def _fetch_correction_head(api_key: str, rcept_no: str) -> tuple[str | None, list[str]]:
    """정정신고 머리말에서 (최초제출일 YYYYMMDD, 정정된 항목들)을 뽑는다.

    파싱에 실패하면 (None, [])를 돌려주고 호출부가 실패로 센다.
    """
    url = (f"https://opendart.fss.or.kr/api/document.xml"
           f"?crtfc_key={api_key}&rcept_no={rcept_no}")
    with urllib.request.urlopen(url, timeout=60) as resp:
        blob = resp.read()
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        return None, []  # 오류 응답(JSON)이 온 경우
    raw = zf.read(zf.namelist()[0])
    for enc in ("utf-8", "cp949", "euc-kr"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return None, []
    plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text))

    # 날짜 표기는 「2026.05.18」과 「2026년 07월 29일」 두 계열이 섞여 있다.
    m = re.search(
        r"최초제출일\s*:?\s*(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})", plain
    )
    first_filed = f"{m.group(1)}{int(m.group(2)):02d}{int(m.group(3)):02d}" if m else None

    items: list[str] = []
    m2 = re.search(r"정정사항", plain)
    if m2:
        chunk = plain[m2.end():]
        cut = min((chunk.find(mark) for mark in END_MARKS if chunk.find(mark) != -1),
                  default=len(chunk))
        chunk = chunk[:cut]
        strict = [
            concept for concept, pat in ITEM_CONCEPTS
            if re.search(_NUM_PREFIX + f"(?:{pat})", chunk)
        ]
        if strict:
            items = strict
        else:
            # 번호 없는 표 형식 — 느슨한 매칭으로 물러난다(과대측정 여지 있음).
            items = [c for c, pat in ITEM_CONCEPTS if re.search(pat, chunk)]
    return first_filed, items


def main() -> None:
    dart = DartClient()
    api_key = dart._key  # document.xml은 클라이언트가 감싸지 않아 직접 쓴다.
    bgn = (AS_OF - timedelta(days=WINDOW_DAYS)).strftime("%Y%m%d")
    end = AS_OF.strftime("%Y%m%d")

    # ---------------------------------------------------------------- 1. 원자료
    rows = dart.filings(bgn, end, "B")
    # 대상: 상장사(Y=유가, K=코스닥)의 유상증자결정 주요사항보고서.
    # 이름이 그냥 「유상증자결정」인 접수(코넥스·기타법인)는 모집단에서 뺀다.
    ri = [
        r for r in rows
        if r["report_nm"].strip().endswith(TARGET) and r["corp_cls"] in ("Y", "K")
    ]
    originals = [r for r in ri if not PREFIX.match(r["report_nm"].strip())]
    corrections = [r for r in ri if PREFIX.match(r["report_nm"].strip())]

    print(f"[원자료] 주요사항보고 전체 {len(rows)}건 ({bgn}~{end})")
    print(f"  유상증자결정 {len(ri)}건 = 원본 {len(originals)} + 정정 {len(corrections)} "
          f"(정정 비중 {len(corrections) / len(ri):.0%})")
    kinds = Counter(PREFIX.match(r["report_nm"].strip()).group(1) for r in corrections)
    for kind, n in kinds.most_common():
        print(f"    [{kind}] {n}건")

    # ---------------------------------------------------------------- 2. 정정 원문 전수
    parsed: dict[str, tuple[str | None, list[str]]] = {}
    fail = 0
    for i, r in enumerate(corrections, start=1):
        try:
            parsed[r["rcept_no"]] = _fetch_correction_head(api_key, r["rcept_no"])
        except Exception:
            parsed[r["rcept_no"]] = (None, [])
        if parsed[r["rcept_no"]][0] is None:
            fail += 1
        if i % 100 == 0:
            print(f"  … 정정 원문 {i}/{len(corrections)}건 내려받음")
        time.sleep(0.12)
    ok = len(corrections) - fail
    print(f"\n=== 정정 원문 파싱 ===")
    print(f"  {len(corrections)}건 중 최초제출일 복원 {ok}건, 실패 {fail}건")

    # ---------------------------------------------------------------- 3. 체인(정확 매칭)
    # 정정 → (회사, 최초제출일)로 원본에 붙인다. 같은 회사가 같은 날 원본을 두 건
    # 낸 경우(드물다)는 한 사건으로 합쳐 센다.
    chain_fixes: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in corrections:
        first, _ = parsed[r["rcept_no"]]
        if first:
            chain_fixes[(r["corp_code"], first)].append(r)
    for fixes in chain_fixes.values():
        fixes.sort(key=lambda r: r["rcept_no"])

    orig_days: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in originals:
        orig_days[(r["corp_code"], r["rcept_dt"])].append(r)

    # ---------------------------------------------------------------- 4. 확률·시차
    cohort_end = AS_OF - timedelta(days=COHORT_MARGIN)
    cohort = [k for k, rs in orig_days.items() if _to_date(rs[0]["rcept_dt"]) <= cohort_end]
    cohort_fixed = [
        k for k in cohort
        if k in chain_fixes
        and (_to_date(chain_fixes[k][0]["rcept_dt"]) - _to_date(k[1])).days <= COHORT_MARGIN
    ]
    print(f"\n=== 접수 후 {COHORT_MARGIN}일 안에 정정될 확률 "
          f"(관측 {COHORT_MARGIN}일 확보 코호트) ===")
    print(f"  원본 사건 {len(cohort)}건 중 {len(cohort_fixed)}건 정정 "
          f"({len(cohort_fixed) / len(cohort):.0%})")

    outside = [
        r for r in corrections
        if parsed[r["rcept_no"]][0] and parsed[r["rcept_no"]][0] < bgn
    ]
    print(f"\n  복원된 정정 중 원본이 관측 창({bgn}) 이전인 것: {len(outside)}건")

    dated = [
        (r, (_to_date(r["rcept_dt"]) - _to_date(parsed[r["rcept_no"]][0])).days)
        for r in corrections if parsed[r["rcept_no"]][0]
    ]
    lags = sorted(d for _, d in dated)
    med = lags[len(lags) // 2]
    print(f"\n  정정이 원본 접수 후 며칠 만에 오나 (복원된 정정 {len(lags)}건 전수)")
    print(f"    중앙값 {med}일, 평균 {sum(lags) / len(lags):.1f}일, 최장 {max(lags)}일")
    for cap in (0, 3, 7, 14, 30, 60, 90):
        n = sum(1 for d in lags if d <= cap)
        print(f"    {cap:>3}일 이내  {n:>3}건 ({n / len(lags):.0%})")

    slowest, slow_days = max(dated, key=lambda t: t[1])
    print(f"    최장 사례: {slowest['corp_name']} — 원본 최초제출일 "
          f"{parsed[slowest['rcept_no']][0]}, 정정 접수일 {slowest['rcept_dt']} "
          f"({slow_days}일)")

    deep = sorted(chain_fixes.items(), key=lambda kv: -len(kv[1]))[:5]
    print("\n  정정 횟수 상위 사건 (회사, 원본 최초제출일 기준)")
    for (corp, first), fixes in deep:
        name = fixes[-1]["corp_name"]
        print(f"    {name:<14} 원본 {first} → 정정 {len(fixes)}회 "
              f"(마지막 {fixes[-1]['rcept_dt']})")

    # ---------------------------------------------------------------- 5. 무엇이 바뀌나
    item_count = Counter()
    counted = 0
    for r in corrections:
        first, items = parsed[r["rcept_no"]]
        if first and items:
            counted += 1
            for it in items:
                item_count[it] += 1
    print(f"\n=== 정정사항 표에 등장한 항목 (항목이 복원된 정정 {counted}건) ===")
    for label, n in item_count.most_common():
        print(f"  {label:<16} {n:>3}건 ({n / counted:.0%})")

    # ---------------------------------------------------------------- 6. 증자방식별
    # 유상증자 결정 주요정보(piicDecsn)는 사건별 최신 상태 한 행을 돌려준다.
    # 정정 전후 비교에는 못 쓰지만 증자방식(ic_mthn)은 사건 불변이므로, 체인의
    # 접수번호 하나가 걸리는 행에서 방식을 읽어 온다.
    all_chain_keys = set(chain_fixes) | set(orig_days)
    corps = {corp for corp, _ in all_chain_keys}
    method_of: dict[tuple[str, str], str] = {}
    for corp in sorted(corps):
        try:
            details = dart.rights_issues(corp, "20200101", end)
        except Exception:
            continue
        time.sleep(_PIIC_PAUSE)
        by_no = {d["rcept_no"]: d.get("ic_mthn", "").strip() for d in details}
        for key in all_chain_keys:
            if key[0] != corp:
                continue
            nos = [r["rcept_no"] for r in orig_days.get(key, [])]
            nos += [r["rcept_no"] for r in chain_fixes.get(key, [])]
            for no in nos:
                if no in by_no and by_no[no]:
                    method_of[key] = _norm_method(by_no[no])
                    break

    print(f"\n=== 증자방식별 (방식이 확인된 사건 {len(method_of)}건"
          f" / 전체 {len(all_chain_keys)}건) ===")
    print(f"  {'방식':<16}{'원본(창 안)':>9}{'정정 붙음':>8}{'정정 중 납입일 항목':>14}")
    methods = sorted({m for m in method_of.values()})
    for m in methods:
        keys = [k for k, v in method_of.items() if v == m]
        in_window = [k for k in keys if k in orig_days]
        with_fix = [k for k in in_window if k in chain_fixes]
        fix_rows = [r for k in keys if k in chain_fixes for r in chain_fixes[k]]
        pay = sum(1 for r in fix_rows
                  if "납입일" in parsed.get(r["rcept_no"], (None, []))[1])
        base = len(fix_rows) if fix_rows else 1
        share = f"{len(with_fix) / len(in_window):.0%}" if in_window else "-"
        print(f"  {m:<16}{len(in_window):>9}{share:>8}"
              f"{pay:>8}/{len(fix_rows)}건 ({pay / base:.0%})")

    # ---------------------------------------------------------------- 7. 이번 주
    print(f"\n=== 이번 주 (20260817~{end}) 유상증자결정 접수 ===")
    week = [r for r in ri if r["rcept_dt"] >= "20260817"]
    for r in sorted(week, key=lambda r: r["rcept_no"]):
        if not PREFIX.match(r["report_nm"].strip()):
            print(f"  {r['rcept_dt']}  {r['corp_name']:<14} 원본")
            continue
        first, items = parsed[r["rcept_no"]]
        if not first:
            print(f"  {r['rcept_dt']}  {r['corp_name']:<14} 정정 (원본 미상)")
            continue
        nth = chain_fixes[(r["corp_code"], first)].index(r) + 1
        what = ", ".join(items[:4]) if items else "항목 미복원"
        print(f"  {r['rcept_dt']}  {r['corp_name']:<14} {nth}차 정정 ← 원본 {first} "
              f"[{what}]")


if __name__ == "__main__":
    main()
