"""expected/<name>.txt와 스크립트·README의 가벼운 정합 검사(네트워크 없음). 테스트 모듈이 공유한다.

클라이언트 전체를 픽스처로 대체해 main()의 출력을 expected와 byte-for-byte 비교하는 스냅샷
테스트는 tests/_fixture_clients.py(SnapshotTest)가 맡는다. 여기서는 그와 별개로 (a) 절 제목이
main()의 print 문과 순서대로 맞는지, (b) U+2014가 없는지, (c) README 절이 인용하는 핵심 수치가
expected 안에 있는지를 본다 - 스냅샷이 깨졌을 때 무엇이 어긋났는지 빨리 좁히는 용도다.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EM_DASH = "\u2014"          # 리터럴을 두면 이 파일이 자기 검사에 걸린다


def read_expected(name: str) -> str:
    return (ROOT / "expected" / f"{name}.txt").read_text(encoding="utf-8")


def readme_section(name: str) -> str:
    """README의 `### analyses/<name>.py` 절 본문(다음 ##/### 제목 전까지)."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    head = f"### `analyses/{name}.py`"
    i = text.index(head)
    m = re.search(r"^##+ ", text[i + len(head):], re.M)
    return text[i:i + len(head) + m.start()] if m else text[i:]


def section_title_patterns(name: str) -> list[re.Pattern]:
    """main()의 print 문 가운데 '=== … ==='로 시작하는 절 제목을 순서대로 정규식으로.

    f-string의 치환 자리는 .*? 로 바꾼다. 절 제목이 아닌 print(f"..." + ...) 같은 식은
    첫 인자가 문자열 리터럴(또는 f-string)이 아니면 건너뛴다.
    """
    src = (ROOT / "analyses" / f"{name}.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    out = []
    for node in ast.walk(main):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print"):
            continue
        if not node.args:
            continue
        pat = _literal_pattern(node.args[0])
        if pat is None:
            continue
        pat = pat.lstrip("\\\n")            # 앞의 "\n"(re.escape로 '\\\n')를 벗긴다
        if pat.startswith("==="):
            out.append(re.compile(pat))
    return out


def _literal_pattern(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return re.escape(node.value)
    if isinstance(node, ast.JoinedStr):
        parts = []
        for v in node.values:
            if isinstance(v, ast.Constant):
                parts.append(re.escape(str(v.value)))
            else:
                parts.append(".*?")
        return "".join(parts)
    return None


def section_titles_in(expected: str) -> list[str]:
    return [line for line in expected.splitlines() if line.startswith("===")]


def check_sections(case, name: str) -> None:
    """(a) 절 제목 집합·순서: expected의 '=== … ===' 줄이 main()의 print 문과 순서대로 하나씩 맞아야 한다."""
    pats = section_title_patterns(name)
    lines = section_titles_in(read_expected(name))
    case.assertEqual(len(lines), len(pats), f"절 수가 다르다: expected {len(lines)}개, main() {len(pats)}개")
    for line, pat in zip(lines, pats):
        case.assertTrue(pat.fullmatch(line), f"절 제목이 main()의 print 문과 다르다: {line!r} vs /{pat.pattern}/")


def check_no_em_dash(case, name: str) -> None:
    """(b) expected 파일에 U+2014가 없어야 한다(저장소 규칙: en dash 또는 하이픈)."""
    case.assertNotIn(EM_DASH, read_expected(name))


def check_readme_numbers(case, name: str, anchors: tuple[str, ...]) -> None:
    """(c) README 절이 인용하는 핵심 수치(문자열)가 README 절과 expected 양쪽에 있어야 한다."""
    section = readme_section(name)
    expected = read_expected(name)
    for s in anchors:
        case.assertIn(s, section, f"README 절에 없다: {s!r}")
        case.assertIn(s, expected, f"expected에 없다: {s!r}")
