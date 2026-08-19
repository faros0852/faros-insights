"""금융감독원 DART Open API 클라이언트.

공시검색(list.json)과 유상증자 결정 주요정보(piicDecsn.json)만 감싼다.
인증키는 https://opendart.fss.or.kr 에서 무료로 발급받아 환경변수 DART_API_KEY에 둔다.

DART는 실패해도 HTTP 200으로 응답하고 본문의 status로 구분한다. "013"(조회 결과
없음)은 빈 구간이지 오류가 아니므로 빈 목록으로 돌려준다.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

__all__ = ["DartError", "DartClient"]


def _date_chunks(bgn_de: str, end_de: str, days: int):
    """[bgn, end] 폐구간을 겹치지 않는 최대 days일 조각으로 나눈다."""
    from datetime import date, timedelta

    cur = date(int(bgn_de[:4]), int(bgn_de[4:6]), int(bgn_de[6:8]))
    stop = date(int(end_de[:4]), int(end_de[4:6]), int(end_de[6:8]))
    step = timedelta(days=days - 1)
    while cur <= stop:
        chunk_end = min(cur + step, stop)
        yield cur.strftime("%Y%m%d"), chunk_end.strftime("%Y%m%d")
        cur = chunk_end + timedelta(days=1)

_BASE = "https://opendart.fss.or.kr/api"

# 한 페이지 최대 행 수 (API 상한).
_PAGE = 100

# 연속 호출 사이 간격(초). 일일 한도(2만 건)와 별개로 서버를 배려한다.
_PAUSE = 0.1


class DartError(RuntimeError):
    """DART가 오류 응답을 돌려준 경우."""


class DartClient:
    """DART 공시 조회용 최소 클라이언트."""

    def __init__(self, api_key: str | None = None, timeout: float = 30.0) -> None:
        key = api_key or os.environ.get("DART_API_KEY")
        if not key:
            raise DartError(
                "DART 인증키가 없다. 환경변수 DART_API_KEY를 설정하거나 api_key 인자를 넘긴다."
            )
        self._key = key
        self._timeout = timeout

    def filings(self, bgn_de: str, end_de: str, pblntf_ty: str) -> list[dict]:
        """공시검색. 기간·유형에 걸리는 접수 전체를 페이지 순회로 받아 온다.

        corp_code 없는 검색은 DART가 기간을 3개월로 제한하므로(오류 100),
        긴 기간은 여기서 90일 조각으로 나눠 받아 이어 붙인다.

        Args:
            bgn_de: 시작일(YYYYMMDD).
            end_de: 종료일(YYYYMMDD).
            pblntf_ty: 공시유형 코드(예: "B"=주요사항보고).

        Returns:
            접수번호 오름차순 목록. 각 행은 DART 원본 필드(corp_code, corp_name,
            stock_code, corp_cls, report_nm, rcept_no, rcept_dt, rm)를 그대로 갖는다.
        """
        rows: list[dict] = []
        for chunk_bgn, chunk_end in _date_chunks(bgn_de, end_de, days=90):
            page = 1
            while True:
                payload = self._get(
                    "list.json",
                    bgn_de=chunk_bgn,
                    end_de=chunk_end,
                    pblntf_ty=pblntf_ty,
                    page_no=str(page),
                    page_count=str(_PAGE),
                )
                rows.extend(payload.get("list", []))
                if page >= int(payload.get("total_page", 1)):
                    break
                page += 1
                time.sleep(_PAUSE)
        rows.sort(key=lambda r: r["rcept_no"])
        return rows

    def rights_issues(self, corp_code: str, bgn_de: str, end_de: str) -> list[dict]:
        """유상증자 결정 주요정보. 접수(정정 포함)별로 한 행씩 온다."""
        payload = self._get(
            "piicDecsn.json", corp_code=corp_code, bgn_de=bgn_de, end_de=end_de
        )
        return payload.get("list", [])

    # ------------------------------------------------------------------ 내부

    def _get(self, endpoint: str, **params: str) -> dict:
        query = urllib.parse.urlencode({"crtfc_key": self._key, **params})
        url = f"{_BASE}/{endpoint}?{query}"
        try:
            with urllib.request.urlopen(url, timeout=self._timeout) as resp:
                payload = json.load(resp)
        except urllib.error.URLError as exc:
            raise DartError(f"DART 요청 실패: {exc}") from exc

        status = payload.get("status")
        if status == "013":  # 조회 결과 없음 — 빈 구간
            return {"list": [], "total_page": 1}
        if status != "000":
            raise DartError(f"DART 오류 [{status}] {payload.get('message')}")
        return payload
