"""스냅샷 테스트용 기록·재생 클라이언트. 표준 라이브러리만 쓴다.

무엇인가 - 분석 스크립트의 main()이 실제로 부르는 것은 세 가지뿐이다. farosdata의
EcosClient(search/series), FredClient(series/title), 그리고 urllib.request.urlopen(재무성
CSV처럼 클라이언트 없이 직접 받는 파일). 이 셋의 호출 인자와 응답을 tests/fixtures/<name>.json
(+ 원본 바이트 파일)에 기록해 두고, 테스트에서는 같은 인자의 호출에 기록된 응답을 돌려준다.
그러면 main()을 인증키·네트워크 없이 끝까지 돌려 expected/<name>.txt와 byte-for-byte 비교할
수 있다.

픽스처가 곧 판(vintage)의 기록이다 - expected/가 '글 작성 시점의 출력'이라면 fixtures/는
'그 출력을 만든 시점의 원자료'다. 원자료가 나중에 개정돼도 이 테스트는 그대로 통과하며,
개정 여부는 키를 넣고 스크립트를 실제로 돌려 expected/와 diff 해야 보인다(README 참조).

키 - 픽스처에는 호출 인자와 응답만 적는다. ECOS·FRED URL은 인증키를 담고 있으므로 URL을
기록하지 않고, 기록 후 파일 내용에 환경변수의 키 값이 들어 있으면 쓰지 않고 중단한다.

기록(키 필요, 네트워크 필요):
    python3 -m tests._fixture_clients record ktb_10y_curve_mirror
    python3 -m tests._fixture_clients record yen_intervention_half_life

재생(테스트가 한다):
    with replaying(module, "ktb_10y_curve_mirror"):
        module.main()
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import urllib.request
from datetime import date
from importlib import import_module
from pathlib import Path
from typing import Any, Callable, Iterator
from unittest.mock import patch

from farosdata import Observation

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"

# 기록 모드에서 urlopen을 그대로 통과시키는(기록하지 않는) 호스트. 이 호스트들의 URL에는
# 인증키가 들어 있고, 호출은 어차피 클라이언트 수준(search/series/title)에서 기록된다.
API_HOSTS = ("ecos.bok.or.kr", "api.stlouisfed.org", "opendart.fss.or.kr")

# urlopen으로 받은 파일을 저장할 이름. 표에 없는 URL은 <name>_url<k>.bin 으로 저장한다.
URL_FILE_NAMES = {
    "https://www.mof.go.jp/policy/international_policy/reference/feio/"
    "foreign_exchange_intervention_operations.csv": "mof_fx.csv",
}

# 기록 파일 안에 있어서는 안 되는 환경변수. 값은 절대 출력하지 않는다.
SECRET_ENV = ("ECOS_API_KEY", "FRED_API_KEY", "DART_API_KEY")


def ecos_key(stat_code: str, cycle: str, start: str, end: str, item_codes: tuple[str, ...]) -> str:
    return "|".join([stat_code, cycle, start, end, *item_codes])


def fred_series_key(series_id: str, start: str | None) -> str:
    return "|".join([series_id, start or ""])


def _request_url(req: Any) -> str:
    return req.full_url if isinstance(req, urllib.request.Request) else str(req)


def _missing(name: str, what: str) -> AssertionError:
    return AssertionError(
        f"픽스처 tests/fixtures/{name}.json에 없는 호출: {what} - 스크립트의 조회 인자가 바뀌었다. "
        f"다시 기록하라: python3 -m tests._fixture_clients record {name}")


# ------------------------------------------------------------------ 픽스처 파일

class Fixture:
    """tests/fixtures/<name>.json의 내용. 없으면 명확한 메시지로 실패한다(skip이 아니다)."""

    def __init__(self, name: str, data: dict[str, Any], directory: Path = FIXTURE_DIR) -> None:
        self.name = name
        self.directory = directory
        self.ecos: dict[str, Any] = data.get("ecos", {})
        self.fred_series: dict[str, Any] = data.get("fred_series", {})
        self.fred_title: dict[str, str] = data.get("fred_title", {})
        self.urlopen: dict[str, str] = data.get("urlopen", {})   # URL → fixtures/ 안의 파일 이름

    @classmethod
    def load(cls, name: str, directory: Path = FIXTURE_DIR) -> "Fixture":
        path = directory / f"{name}.json"
        if not path.is_file():
            raise AssertionError(
                f"픽스처가 없다: {path} - 키를 넣고 기록하라: python3 -m tests._fixture_clients record {name}")
        with open(path, encoding="utf-8") as f:
            return cls(name, json.load(f), directory)

    def read_bytes(self, file_name: str) -> bytes:
        path = self.directory / file_name
        if not path.is_file():
            raise AssertionError(f"픽스처 파일이 없다: {path} - 다시 기록하라: python3 -m tests._fixture_clients record {self.name}")
        return path.read_bytes()


def _pack_observations(obs: list[Observation]) -> dict[str, Any]:
    """관측치 목록을 JSON으로. 단위·항목명이 전부 같으면(보통 그렇다) 한 번만 적는다."""
    units = {o.unit for o in obs}
    names = {o.item_names for o in obs}
    if len(units) <= 1 and len(names) <= 1:
        return {
            "unit": obs[0].unit if obs else "",
            "item_names": list(obs[0].item_names) if obs else [],
            "rows": [[o.time, o.value] for o in obs],
        }
    return {"rows": [[o.time, o.value, o.unit, list(o.item_names)] for o in obs]}


def _unpack_observations(packed: dict[str, Any]) -> list[Observation]:
    unit = packed.get("unit", "")
    names = tuple(packed.get("item_names", ()))
    out = []
    for row in packed["rows"]:
        if len(row) == 2:
            out.append(Observation(row[0], float(row[1]), unit, names))
        else:
            out.append(Observation(row[0], float(row[1]), row[2], tuple(row[3])))
    return out


# ------------------------------------------------------------------ 재생

class FakeEcosClient:
    """EcosClient와 같은 search/series를 픽스처에서 재생한다. 인증키를 보지 않는다."""

    def __init__(self, fixture: Fixture) -> None:
        self._fx = fixture

    def search(self, stat_code: str, cycle: str, start: str, end: str, *item_codes: str) -> list[Observation]:
        key = ecos_key(stat_code, cycle, start, end, item_codes)
        if key not in self._fx.ecos:
            raise _missing(self._fx.name, f"EcosClient.search({key})")
        return _unpack_observations(self._fx.ecos[key])

    def series(self, stat_code: str, cycle: str, start: str, end: str, *item_codes: str) -> dict[str, float]:
        return {o.time: o.value for o in self.search(stat_code, cycle, start, end, *item_codes)}


class FakeFredClient:
    """FredClient와 같은 series/title을 픽스처에서 재생한다."""

    def __init__(self, fixture: Fixture) -> None:
        self._fx = fixture

    def series(self, series_id: str, start: str | None = None) -> dict[date, float]:
        key = fred_series_key(series_id, start)
        if key not in self._fx.fred_series:
            raise _missing(self._fx.name, f"FredClient.series({key})")
        return {date.fromisoformat(d): float(v) for d, v in self._fx.fred_series[key]}

    def title(self, series_id: str) -> str:
        if series_id not in self._fx.fred_title:
            raise _missing(self._fx.name, f"FredClient.title({series_id})")
        return self._fx.fred_title[series_id]


def fake_urlopen(fixture: Fixture) -> Callable[..., io.BytesIO]:
    """urllib.request.urlopen 대체. 기록된 URL이면 저장된 바이트를, 아니면 AssertionError.

    재생 중에는 이것이 유일한 urlopen이므로, 클라이언트를 거치지 않은 어떤 네트워크 호출도
    (ECOS·FRED 포함) 여기서 걸린다. 테스트가 네트워크 없이 도는 것이 보장된다.
    """
    def _open(req: Any, *args: Any, **kwargs: Any) -> io.BytesIO:
        url = _request_url(req)
        if url not in fixture.urlopen:
            raise _missing(fixture.name, f"urlopen({url.split('?')[0]})")
        return io.BytesIO(fixture.read_bytes(fixture.urlopen[url]))
    return _open


@contextlib.contextmanager
def replaying(module: Any, name: str) -> Iterator[Fixture]:
    """module 안의 EcosClient/FredClient와 urllib.request.urlopen을 픽스처 재생으로 바꾼다.

    스크립트는 `from farosdata import EcosClient`로 가져와 `EcosClient()`로 만들기 때문에
    farosdata가 아니라 스크립트 모듈의 이름을 바꿔 끼운다. urlopen은 전역(urllib.request)이다.
    """
    fx = Fixture.load(name)
    with contextlib.ExitStack() as stack:
        if hasattr(module, "EcosClient"):
            stack.enter_context(patch.object(module, "EcosClient", lambda *a, **k: FakeEcosClient(fx)))
        if hasattr(module, "FredClient"):
            stack.enter_context(patch.object(module, "FredClient", lambda *a, **k: FakeFredClient(fx)))
        stack.enter_context(patch.object(urllib.request, "urlopen", fake_urlopen(fx)))
        yield fx


def run_main_captured(module: Any, name: str) -> str:
    """픽스처로 main()을 돌려 stdout을 문자열로 돌려준다. 스냅샷 테스트의 본체."""
    buf = io.StringIO()
    with replaying(module, name), contextlib.redirect_stdout(buf):
        module.main()
    return buf.getvalue()


def first_difference(actual: str, expected: str) -> str:
    """두 문자열이 처음 달라지는 줄 번호와 그 줄. 같으면 ''."""
    a, e = actual.splitlines(), expected.splitlines()
    for i, (x, y) in enumerate(zip(a, e), start=1):
        if x != y:
            return f"{i}행부터 다르다.\n  실제:   {x!r}\n  expected: {y!r}"
    if len(a) != len(e):
        return f"{min(len(a), len(e)) + 1}행부터 다르다(줄 수 실제 {len(a)}, expected {len(e)})."
    if actual != expected:
        return "줄은 같은데 줄 끝 문자(개행)가 다르다."
    return ""


# ------------------------------------------------------------------ 기록

class _Recorder:
    """실제 클라이언트를 감싸 호출 인자와 응답을 모은다. URL은 모으지 않는다."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.ecos: dict[str, Any] = {}
        self.fred_series: dict[str, Any] = {}
        self.fred_title: dict[str, str] = {}
        self.urlopen: dict[str, str] = {}
        self.blobs: dict[str, bytes] = {}

    def ecos_client(self, real: Any) -> Any:
        rec = self

        class Recording:
            def search(self, stat_code: str, cycle: str, start: str, end: str, *item_codes: str) -> list[Observation]:
                obs = real.search(stat_code, cycle, start, end, *item_codes)
                rec.ecos[ecos_key(stat_code, cycle, start, end, item_codes)] = _pack_observations(obs)
                return obs

            def series(self, stat_code: str, cycle: str, start: str, end: str, *item_codes: str) -> dict[str, float]:
                return {o.time: o.value for o in self.search(stat_code, cycle, start, end, *item_codes)}

        return Recording()

    def fred_client(self, real: Any) -> Any:
        rec = self

        class Recording:
            def series(self, series_id: str, start: str | None = None) -> dict[date, float]:
                out = real.series(series_id, start=start)
                rec.fred_series[fred_series_key(series_id, start)] = [[d.isoformat(), v] for d, v in sorted(out.items())]
                return out

            def title(self, series_id: str) -> str:
                t = real.title(series_id)
                rec.fred_title[series_id] = t
                return t

        return Recording()

    def open_url(self, real_open: Callable[..., Any]) -> Callable[..., Any]:
        rec = self

        def _open(req: Any, *args: Any, **kwargs: Any) -> Any:
            url = _request_url(req)
            host = url.split("/")[2] if "://" in url else ""
            if any(host.endswith(h) for h in API_HOSTS):
                return real_open(req, *args, **kwargs)          # 키가 든 URL - 기록하지 않고 통과
            with real_open(req, *args, **kwargs) as resp:
                raw = resp.read()
            file_name = URL_FILE_NAMES.get(url, f"{rec.name}_url{len(rec.urlopen) + 1}.bin")
            rec.urlopen[url] = file_name
            rec.blobs[file_name] = raw
            return io.BytesIO(raw)

        return _open

    def as_json(self) -> str:
        data = {
            "script": self.name,
            "ecos": self.ecos,
            "fred_series": self.fred_series,
            "fred_title": self.fred_title,
            "urlopen": self.urlopen,
        }
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def _ensure_no_secrets(text: str, label: str) -> None:
    """환경변수의 키 값이 기록 내용에 있으면 쓰지 않고 중단한다. 값은 메시지에 넣지 않는다."""
    for env in SECRET_ENV:
        val = os.environ.get(env)
        if val and val in text:
            raise RuntimeError(f"{label}에 {env}의 값이 들어 있다 - 기록하지 않았다. 기록 경로를 확인하라.")


def record(name: str, directory: Path = FIXTURE_DIR) -> None:
    """analyses.<name>의 main()을 실제 클라이언트로 돌리며 호출을 기록해 fixtures/에 쓴다."""
    module = import_module(f"analyses.{name}")
    rec = _Recorder(name)
    real_open = urllib.request.urlopen
    buf = io.StringIO()
    with contextlib.ExitStack() as stack:
        if hasattr(module, "EcosClient"):
            real_cls = module.EcosClient
            stack.enter_context(patch.object(module, "EcosClient", lambda *a, **k: rec.ecos_client(real_cls(*a, **k))))
        if hasattr(module, "FredClient"):
            real_fred = module.FredClient
            stack.enter_context(patch.object(module, "FredClient", lambda *a, **k: rec.fred_client(real_fred(*a, **k))))
        stack.enter_context(patch.object(urllib.request, "urlopen", rec.open_url(real_open)))
        stack.enter_context(contextlib.redirect_stdout(buf))
        module.main()

    text = rec.as_json()
    _ensure_no_secrets(text, f"{name}.json")
    for file_name, raw in rec.blobs.items():
        _ensure_no_secrets(raw.decode("latin-1"), file_name)

    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / f"{name}.json"
    json_path.write_text(text, encoding="utf-8")
    for file_name, raw in rec.blobs.items():
        (directory / file_name).write_bytes(raw)

    expected_path = directory.parent.parent / "expected" / f"{name}.txt"
    status = "expected/와 일치" if expected_path.is_file() and expected_path.read_text(encoding="utf-8") == buf.getvalue() \
        else "expected/와 불일치 또는 expected 없음 - diff로 확인하라"
    sizes = ", ".join(f"{p.name} {p.stat().st_size:,}B" for p in [json_path, *(directory / f for f in rec.blobs)])
    print(f"기록 완료: {sizes}. ECOS {len(rec.ecos)}건, FRED series {len(rec.fred_series)}건, "
          f"title {len(rec.fred_title)}건, urlopen {len(rec.urlopen)}건. 출력은 {status}.", file=sys.stderr)


def _cli(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "record":
        record(argv[1])
        return 0
    print("사용법: python3 -m tests._fixture_clients record <analyses 모듈 이름>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
