"""St. Louis Fed FRED API 클라이언트.

ECOS와 달리 FRED는 결측을 ``"."``으로 표기한다. 이걸 float로 바꾸려 들면 터지므로
값을 읽기 전에 걸러 낸다.

API 키는 https://fredaccount.stlouisfed.org/apikey 에서 무료로 발급받아 환경변수
FRED_API_KEY에 둔다.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime

__all__ = ["FredError", "FredClient"]

_BASE = "https://api.stlouisfed.org/fred/series/observations"
_META = "https://api.stlouisfed.org/fred/series"


class FredError(RuntimeError):
    """FRED가 오류를 돌려주거나 요청이 실패한 경우."""


class FredClient:
    """FRED 시계열 조회용 최소 클라이언트."""

    def __init__(self, api_key: str | None = None, timeout: float = 30.0) -> None:
        key = api_key or os.environ.get("FRED_API_KEY")
        if not key:
            raise FredError(
                "FRED 인증키가 없다. 환경변수 FRED_API_KEY를 설정하거나 api_key 인자를 넘긴다."
            )
        self._key = key
        self._timeout = timeout

    def series(self, series_id: str, start: str | None = None) -> dict[date, float]:
        """관측치를 {날짜: 값} 사전으로 돌려준다. 결측(".")은 제외한다."""
        params = {
            "series_id": series_id,
            "api_key": self._key,
            "file_type": "json",
        }
        if start:
            params["observation_start"] = start

        payload = self._get(_BASE, params)
        out: dict[date, float] = {}
        for obs in payload.get("observations", []):
            raw = obs.get("value", ".")
            if raw in (".", "", None):
                continue  # FRED의 결측 표기
            out[datetime.strptime(obs["date"], "%Y-%m-%d").date()] = float(raw)
        return out

    def title(self, series_id: str) -> str:
        """시리즈의 공식 제목. 만기 같은 정의를 확인할 때 쓴다.

        국가 간 금리를 비교할 때 이 제목을 확인하지 않으면 만기가 다른 계열을
        나란히 놓는 사고가 난다. 실제로 이 저장소의 국고채 분석이 그 함정을 다룬다.
        """
        payload = self._get(_META, {
            "series_id": series_id,
            "api_key": self._key,
            "file_type": "json",
        })
        seriess = payload.get("seriess") or []
        if not seriess:
            raise FredError(f"시리즈를 찾을 수 없다: {series_id}")
        return seriess[0]["title"]

    # ------------------------------------------------------------------ 내부

    def _get(self, base: str, params: dict[str, str]) -> dict:
        url = f"{base}?{urllib.parse.urlencode(params)}"
        try:
            with urllib.request.urlopen(url, timeout=self._timeout) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            raise FredError(f"FRED 오류 HTTP {exc.code}: {exc.read()[:200]!r}") from exc
        except urllib.error.URLError as exc:
            raise FredError(f"FRED 요청 실패: {exc}") from exc
