"""한국은행 ECOS Open API 클라이언트.

ECOS는 성공과 실패의 응답 형태가 다르다. 성공하면 ``{"StatisticSearch": {...}}``가,
실패하면 ``{"RESULT": {"CODE": ..., "MESSAGE": ...}}``가 온다. 실패 응답을 그대로
흘려보내면 빈 시계열을 정상값으로 착각하게 되므로 여기서 예외로 바꾼다.

인증키는 https://ecos.bok.or.kr/api/ 에서 무료로 발급받아 환경변수 ECOS_API_KEY에 둔다.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime

__all__ = ["EcosError", "Observation", "EcosClient"]

_BASE = "https://ecos.bok.or.kr/api/StatisticSearch"

# ECOS는 한 요청에 돌려주는 행 수에 상한이 있다. 상한을 넘겨 달라고 하면 오류가 아니라
# 조용히 잘린 결과가 오므로, 넉넉한 크기로 나눠 받고 마지막 조각으로 끝을 판단한다.
_CHUNK = 10_000


class EcosError(RuntimeError):
    """ECOS가 오류 응답을 돌려준 경우."""


@dataclass(frozen=True)
class Observation:
    """관측치 한 건.

    Attributes:
        time: ECOS 원본 시점 문자열. 주기에 따라 형식이 다르다(D=YYYYMMDD, M=YYYYMM).
        value: 관측값.
        unit: 단위 표기(예: "%", "억달러", "원").
        item_names: ECOS가 행마다 돌려주는 항목명(ITEM_NAME1~4 중 비어 있지 않은 것, 순서대로).
            항목 코드를 한 자리 잘못 적어 다른 계열을 받았는지 호출부에서 대조하는 데 쓴다.
            예: ("국고채(3년)",), ("한국은행 기준금리",). 기본값 ()라 예전 호출은 그대로 된다.
    """

    time: str
    value: float
    unit: str
    item_names: tuple[str, ...] = ()

    @property
    def as_date(self) -> date:
        """시점 문자열을 날짜로 바꾼다. 월 주기는 해당 월 1일로 본다."""
        if len(self.time) == 8:
            return datetime.strptime(self.time, "%Y%m%d").date()
        if len(self.time) == 6:
            return datetime.strptime(self.time + "01", "%Y%m%d").date()
        if len(self.time) == 4:
            return date(int(self.time), 1, 1)
        raise ValueError(f"해석할 수 없는 시점 형식: {self.time!r}")


class EcosClient:
    """ECOS 통계 조회용 최소 클라이언트."""

    def __init__(self, api_key: str | None = None, timeout: float = 30.0) -> None:
        key = api_key or os.environ.get("ECOS_API_KEY")
        if not key:
            raise EcosError(
                "ECOS 인증키가 없다. 환경변수 ECOS_API_KEY를 설정하거나 api_key 인자를 넘긴다."
            )
        self._key = key
        self._timeout = timeout

    def search(
        self,
        stat_code: str,
        cycle: str,
        start: str,
        end: str,
        *item_codes: str,
    ) -> list[Observation]:
        """통계 시계열을 받아 온다.

        Args:
            stat_code: 통계표 코드(예: "731Y001").
            cycle: 주기. "D"(일), "M"(월), "Q"(분기), "A"(연).
            start: 시작 시점. 주기 형식에 맞춘다(일=YYYYMMDD, 월=YYYYMM).
            end: 종료 시점.
            *item_codes: 항목 코드. 통계표에 따라 1~4개.

        Returns:
            시점 오름차순으로 정렬된 관측치 목록. 결측(값이 빈 문자열)은 제외한다.
        """
        rows: list[Observation] = []
        cursor = 1
        while True:
            batch, raw_count = self._request(stat_code, cycle, start, end, item_codes, cursor)
            rows.extend(batch)
            # 종료 판단은 반드시 ECOS가 돌려준 '원시 행 수'로 한다. 결측을 걸러낸 뒤의
            # 개수로 판단하면, 한 페이지에 결측이 하나만 섞여도 마지막 페이지로 오인해
            # 그 뒤 구간을 통째로 빠뜨린다.
            if raw_count < _CHUNK:
                break
            cursor += _CHUNK
        rows.sort(key=lambda o: o.time)
        return rows

    def series(
        self,
        stat_code: str,
        cycle: str,
        start: str,
        end: str,
        *item_codes: str,
    ) -> dict[str, float]:
        """``search``와 같되 {시점: 값} 사전으로 돌려준다."""
        return {o.time: o.value for o in self.search(stat_code, cycle, start, end, *item_codes)}

    # ------------------------------------------------------------------ 내부

    def _request(
        self,
        stat_code: str,
        cycle: str,
        start: str,
        end: str,
        item_codes: tuple[str, ...],
        cursor: int,
    ) -> tuple[list[Observation], int]:
        """한 페이지를 받아 (관측치, ECOS가 돌려준 원시 행 수)를 함께 돌려준다.

        원시 행 수를 따로 내보내는 이유는 호출부의 페이지네이션 종료 판단 때문이다.
        결측을 걸러낸 개수로 판단하면 페이지를 조기에 끊는다.
        """
        parts = [
            _BASE,
            self._key,
            "json",
            "kr",
            str(cursor),
            str(cursor + _CHUNK - 1),
            stat_code,
            cycle,
            start,
            end,
            *item_codes,
        ]
        url = "/".join(parts)

        try:
            with urllib.request.urlopen(url, timeout=self._timeout) as resp:
                payload = json.load(resp)
        except urllib.error.URLError as exc:  # 네트워크 단절·타임아웃
            raise EcosError(f"ECOS 요청 실패: {exc}") from exc

        if "StatisticSearch" not in payload:
            result = payload.get("RESULT", {})
            code = result.get("CODE", "UNKNOWN")
            message = result.get("MESSAGE", json.dumps(payload, ensure_ascii=False)[:200])
            # 조회 결과 없음(INFO-200)은 오류가 아니라 빈 구간이다.
            if code == "INFO-200":
                return [], 0
            raise EcosError(f"ECOS 오류 [{code}] {message}")

        raw_rows = payload["StatisticSearch"]["row"]
        out: list[Observation] = []
        for row in raw_rows:
            raw = row.get("DATA_VALUE", "")
            if not raw or not raw.strip():
                continue  # 미발표·결측
            out.append(
                Observation(
                    time=row["TIME"],
                    value=float(raw),
                    unit=row.get("UNIT_NAME", "").strip(),
                    item_names=_item_names(row),
                )
            )
        return out, len(raw_rows)


def _item_names(row: dict) -> tuple[str, ...]:
    """행의 ITEM_NAME1~4 중 비어 있지 않은 것만 순서대로. 항목 차원이 하나면 길이 1이다."""
    names = []
    for k in ("ITEM_NAME1", "ITEM_NAME2", "ITEM_NAME3", "ITEM_NAME4"):
        v = row.get(k)
        if v is not None and str(v).strip():
            names.append(str(v).strip())
    return tuple(names)
