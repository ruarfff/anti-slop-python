from __future__ import annotations

import ast
from pathlib import Path

import pytest

from anti_slop_python import check_source
from anti_slop_python.checker import check_file
from anti_slop_python.cli import main
from anti_slop_python.configuration import ModuleSizeSettings
from anti_slop_python.rules.too_complex_function import _cognitive_complexity

_COMPLEX_FUNCTION = """\
def deeply_nested(items: list[dict[str, int]], target: int) -> int:
    for item in items:
        if item["active"]:
            for index in range(item["count"]):
                if index == target:
                    if item["priority"] > 1:
                        if item["discount"] > 0:
                            return item["discount"]
    return 0
"""

_SIMPLE_FUNCTION = """\
def simple(items: list[dict[str, int]], target: int) -> int:
    for item in items:
        if not item["active"] or item["priority"] <= 1 or item["discount"] <= 0:
            continue
        if 0 <= target < item["count"]:
            return item["discount"]
    return 0
"""


def _score(source: str) -> int:
    tree = ast.parse(source)
    node = next(
        child
        for child in ast.walk(tree)
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
    )
    is_method = any(
        isinstance(parent, ast.ClassDef) and node in parent.body
        for parent in ast.walk(tree)
    )
    return _cognitive_complexity(node, is_method=is_method)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("def f(x: int) -> int:\n    return x\n", 0),
        (
            "def f(x: int) -> int:\n"
            "    if x == 1:\n"
            "        return 1\n"
            "    elif x == 2:\n"
            "        return 2\n"
            "    else:\n"
            "        return 3\n",
            3,
        ),
        (
            "def f(a: bool, b: bool) -> int:\n"
            "    if a:\n"
            "        if b:\n"
            "            return 1\n"
            "    return 0\n",
            3,
        ),
        (
            "def f(xs: list[int]) -> int:\n"
            "    for x in xs:\n"
            "        if x:\n"
            "            break\n"
            "    else:\n"
            "        return 1\n"
            "    return 0\n",
            4,
        ),
        (
            "def f(x: str) -> int:\n"
            "    try:\n"
            "        return int(x)\n"
            "    except ValueError:\n"
            "        return 0\n"
            "    except TypeError:\n"
            "        return -1\n"
            "    else:\n"
            "        return 1\n"
            "    finally:\n"
            "        pass\n",
            3,
        ),
        (
            "def f(x: int) -> str:\n"
            "    match x:\n"
            "        case 1:\n"
            "            return 'a'\n"
            "        case 2 if x > 0:\n"
            "            return 'b'\n"
            "        case _:\n"
            "            return 'c'\n",
            1,
        ),
        (
            "def f(a: bool, b: bool) -> int:\n    return (1 if b else 2) if a else 3\n",
            3,
        ),
        (
            "def f(a: bool, b: bool, c: bool) -> bool:\n    return a and b and c\n",
            1,
        ),
        (
            "def f(a: bool, b: bool, c: bool) -> bool:\n    return a and b or c\n",
            2,
        ),
        (
            "def f(a: bool, b: bool, c: bool) -> bool:\n    return a and (b and c)\n",
            1,
        ),
        (
            "def f(a: bool, b: bool, c: bool) -> bool:\n"
            "    return a and not (b and c)\n",
            2,
        ),
        (
            "def f(x: int) -> int:\n"
            "    def g(y: int) -> int:\n"
            "        if y:\n"
            "            return 1\n"
            "        return 0\n"
            "    return g(x)\n",
            2,
        ),
        (
            "def dec(fn: object) -> object:\n"
            "    def wrapper(x: int) -> int:\n"
            "        if x:\n"
            "            return 1\n"
            "        return 0\n"
            "    return wrapper\n",
            1,
        ),
        (
            "def f(n: int) -> int:\n"
            "    if n <= 1:\n"
            "        return 1\n"
            "    return n * f(n - 1)\n",
            2,
        ),
        (
            "class Counter:\n"
            "    def count(self, n: int) -> int:\n"
            "        if n <= 0:\n"
            "            return 0\n"
            "        return 1 + self.count(n - 1)\n",
            2,
        ),
        (
            "def f(xs: list[int]) -> list[int]:\n"
            "    return sorted(xs, key=lambda x: x if x > 0 else -x)\n",
            2,
        ),
    ],
)
def test_cognitive_complexity_scoring(source: str, expected: int) -> None:
    assert _score(source) == expected


def test_accepts_function_at_or_below_default_limit() -> None:
    assert check_source(_SIMPLE_FUNCTION, "example.py") == []


def test_rejects_function_above_default_limit() -> None:
    diagnostics = check_source(_COMPLEX_FUNCTION, "example.py")

    assert len(diagnostics) == 1
    diagnostic = diagnostics[0]
    assert diagnostic.path == Path("example.py")
    assert (diagnostic.line, diagnostic.column, diagnostic.code) == (1, 1, "SPY004")
    assert diagnostic.message == "`deeply_nested` has cognitive complexity 21 (> 15)"
    assert str(diagnostic).splitlines()[1:] == [
        "  Reduce nesting with early returns and guard clauses.",
        "  Extract cohesive helper functions with clear inputs and return values.",
        "  Preserve edge cases and behavior; do not hide control flow in lambdas"
        " or raise the limit.",
    ]


def test_ignores_inline_noqa_comments() -> None:
    source = _COMPLEX_FUNCTION.replace("-> int:\n", "-> int:  # noqa: SPY004\n", 1)

    diagnostics = check_source(source, "example.py")

    assert [item.code for item in diagnostics] == ["SPY004"]


def test_reports_method_qualified_name_and_position() -> None:
    source = (
        "class Pricing:\n"
        "    def evaluate(self, items: list[dict[str, int]], target: int) -> int:\n"
        "        for item in items:\n"
        '            if item["active"]:\n'
        '                for index in range(item["count"]):\n'
        "                    if index == target:\n"
        '                        if item["priority"] > 1:\n'
        '                            if item["discount"] > 0:\n'
        '                                return item["discount"]\n'
        "        return 0\n"
    )

    diagnostics = check_source(source, "pricing.py")

    assert len(diagnostics) == 1
    assert (diagnostics[0].line, diagnostics[0].column, diagnostics[0].code) == (
        2,
        5,
        "SPY004",
    )
    assert diagnostics[0].message == (
        "`Pricing.evaluate` has cognitive complexity 21 (> 15)"
    )


def test_respects_programmatic_limit_setting() -> None:
    relaxed = ModuleSizeSettings(max_cognitive_complexity=21)
    strict = ModuleSizeSettings(max_cognitive_complexity=5)

    assert check_source(_COMPLEX_FUNCTION, "example.py", settings=relaxed) == []
    diagnostics = check_source(_SIMPLE_FUNCTION, "example.py", settings=strict)
    assert len(diagnostics) == 1
    assert diagnostics[0].message == "`simple` has cognitive complexity 6 (> 5)"


def test_applies_same_limit_to_test_files() -> None:
    diagnostics = check_source(_COMPLEX_FUNCTION, "tests/test_pricing.py")

    assert [item.code for item in diagnostics] == ["SPY004"]


def test_reads_max_cognitive_complexity_from_pyproject(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        "[tool.anti-slop-python]\nmax-cognitive-complexity = 25\n"
    )
    path = tmp_path / "example.py"
    path.write_text(_COMPLEX_FUNCTION)

    assert check_file(path) == []

    (tmp_path / "pyproject.toml").write_text(
        "[tool.anti-slop-python]\nmax-cognitive-complexity = 20\n"
    )
    diagnostics = check_file(path)
    assert len(diagnostics) == 1
    assert diagnostics[0].message == (
        "`deeply_nested` has cognitive complexity 21 (> 20)"
    )


def test_cli_reports_cognitive_complexity_violation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "example.py"
    path.write_text(_COMPLEX_FUNCTION)

    exit_code = main([str(path)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert (
        f"{path}:1:1 SPY004 `deeply_nested` has cognitive complexity 21 (> 15)"
        in captured.out
    )
    assert "Reduce nesting with early returns and guard clauses." in captured.out
