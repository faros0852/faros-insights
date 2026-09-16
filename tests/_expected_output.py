"""expected/<name>.txt와 스크립트·README의 가벼운 정합 검사(네트워크 없음). 테스트 모듈이 공유한다.

클라이언트 전체를 픽스처로 대체해 main()의 출력을 expected와 byte-for-byte 비교하는 스냅샷
테스트는 tests/_fixture_clients.py(SnapshotTest)가 맡는다. 여기서는 그와 별개로 (a) 절 제목이
main()의 print 문과 순서대로 맞는지, (b) U+2014가 없는지, (c) README 절이 인용하는 핵심 수치가
expected 안에 있는지, (d) 그 수치가 '무엇의 수치인지'(라벨-값 결합)까지 맞는지를 본다
- 스냅샷이 깨졌을 때 무엇이 어긋났는지 빨리 좁히는 용도다.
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


def readme_bullets(name: str) -> list[str]:
    """README 절을 '- '로 시작하는 불릿 단위로 쪼갠다(이어지는 들여쓴 줄은 같은 불릿에 붙인다).

    불릿 하나가 곧 '하나의 주장'이다. 값을 불릿 단위로 묶어 두면 두 나라나 두 구간의 숫자를
    서로 바꿔 적었을 때 - 문서 전체로 보면 모든 숫자가 그대로 남아 있어도 - 여기서 걸린다.
    """
    out: list[str] = []
    for line in readme_section(name).splitlines():
        if line.startswith("- "):
            out.append(line)
        elif out and line.startswith(" "):
            out[-1] += "\n" + line
        elif line.strip() and out:
            out.append(line)          # 불릿이 아닌 문단은 그 자체로 한 덩어리
    return out


def _appears_in_order(text: str, values: tuple[str, ...]) -> bool:
    """values가 text 안에 주어진 순서대로 나타나는가.

    '값이 이 줄에 있는가'만 보면 한 줄 안에서 두 나라의 숫자를 맞바꿔 적어도 통과한다
    (모든 값이 그대로 그 줄에 남아 있기 때문이다). 순서를 강제하면 그 교환이 걸린다.
    겹치지 않게 앞에서부터 찾아 나가므로 같은 값이 두 번 나오는 경우도 제자리를 요구한다.
    """
    pos = -1
    for v in values:
        i = text.find(v, pos + 1)
        if i < 0:
            return False
        pos = i
    return True


def check_labeled_numbers(case, name: str, claims: tuple[tuple[str, str, tuple[str, ...]], ...]) -> None:
    """라벨-값 결합 검사. claims의 각 항목은 (expected 열쇠말, README 열쇠말, 값들)이다.

    check_readme_numbers()는 '이 문자열이 문서 어딘가에 있는가'만 보므로 두 나라·두 구간의 값을
    맞바꿔도 통과한다. 여기서는 값이 '어느 줄·어느 주장에 붙어 있는가'까지 본다.

      (a) expected 안에 열쇠말과 값들을 한꺼번에 담은 줄이 적어도 하나 있어야 한다
          (표의 그 행, 또는 그 문장).
      (b) README 절에서 그 열쇠말을 담은 불릿이 정확히 하나여야 하고, 그 불릿이 값들을
          '주어진 순서대로' 담아야 한다.

    (b)에만 순서를 요구한다. 한 불릿 안에서 두 나라나 두 구간의 값을 맞바꾸면 값 자체는 전부
    남아 있어 '존재 검사'로는 통과하지만 등장 순서가 뒤집히므로 여기서 걸린다. expected는 사람이
    쓰는 문서가 아니라 스크립트 출력이고 SnapshotTest가 byte 단위로 지키므로 (a)는 포함만 본다.
    따라서 values의 순서는 'README 불릿에서 읽히는 순서'로 적는다 - expected 표의 열 순서와
    다를 수 있다.
    """
    expected = read_expected(name)
    bullets = readme_bullets(name)
    for exp_key, readme_key, values in claims:
        lines = [ln for ln in expected.splitlines() if exp_key in ln]
        case.assertTrue(lines, f"expected에 열쇠말이 없다: {exp_key!r}")
        hit = [ln for ln in lines if all(v in ln for v in values)]
        case.assertTrue(
            hit, f"expected에서 {exp_key!r} 줄이 {list(values)}를 함께 담고 있지 않다: {lines[:3]}")
        picked = [b for b in bullets if readme_key in b]
        case.assertEqual(
            len(picked), 1, f"README 절에서 {readme_key!r}를 담은 불릿이 {len(picked)}개다(1개여야 한다).")
        missing = [v for v in values if v not in picked[0]]
        case.assertFalse(
            missing, f"README 불릿({readme_key!r})에 {missing}가 없다 - 값이 다른 주장에 붙어 있다.")
        case.assertTrue(
            _appears_in_order(picked[0], values),
            f"README 불릿({readme_key!r})에 값은 다 있으나 순서가 {list(values)}와 다르다 "
            f"- 두 주체의 값이 서로 바뀌었는지 확인하라.")
