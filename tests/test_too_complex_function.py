from __future__ import annotations

from pathlib import Path

import pytest

from anti_slop_python import check_source
from anti_slop_python.checker import check_file
from anti_slop_python.cli import main
from anti_slop_python.configuration import ModuleSizeSettings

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


def test_accepts_function_at_or_below_default_limit() -> None:
    assert check_source(_SIMPLE_FUNCTION, "example.py") == []


def test_rejects_function_above_default_limit() -> None:
    diagnostics = check_source(_COMPLEX_FUNCTION, "example.py")

    assert len(diagnostics) == 1
    diagnostic = diagnostics[0]
    assert diagnostic.path == Path("example.py")
    assert (diagnostic.line, diagnostic.column, diagnostic.code) == (1, 1, "SPY004")
    assert diagnostic.message == ("`deeply_nested` has cognitive complexity 21 (> 15)")
    assert str(diagnostic).splitlines()[1:] == [
        "  Reduce nesting with early returns and guard clauses.",
        "  Extract cohesive helper functions with clear inputs and return values.",
        "  Preserve edge cases and behavior; do not hide control flow in lambdas"
        " or raise the limit.",
    ]


def test_ignores_inline_complexipy_noqa_comments() -> None:
    source = _COMPLEX_FUNCTION.replace("-> int:\n", "-> int:  # noqa: complexipy\n", 1)

    diagnostics = check_source(source, "example.py")

    assert [item.code for item in diagnostics] == ["SPY004"]


def test_reports_method_qualified_name_and_line() -> None:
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
    assert (diagnostics[0].line, diagnostics[0].code) == (2, "SPY004")
    assert diagnostics[0].message == (
        "`Pricing::evaluate` has cognitive complexity 21 (> 15)"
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
