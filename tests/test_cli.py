from __future__ import annotations

import sys
from pathlib import Path

import pytest

from anti_slop_python.cli import main


@pytest.fixture(autouse=True)
def recommended_ruff_config(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        """[tool.ruff]
exclude = ["examples"]

[tool.ruff.lint]
select = ["BLE001", "C901", "E722", "PLR0915", "TID251"]

[tool.ruff.lint.mccabe]
max-complexity = 10

[tool.ruff.lint.pylint]
max-statements = 40

[tool.ruff.lint.flake8-tidy-imports.banned-api]
"mock.patch".msg = "Pass the dependency explicitly"
"unittest.mock.patch".msg = "Pass the dependency explicitly"
"""
    )


def test_returns_one_and_prints_conventional_diagnostic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "example.py"
    source.write_text('getattr(value, "name")\n')

    exit_code = main([str(source)])

    assert exit_code == 1
    assert capsys.readouterr().out == (
        f"{source}:1:1 SPY002 Avoid dynamic attribute access\n"
        "  Use direct attribute access for a known interface.\n"
        "  For runtime choices, use an explicit mapping of supported operations.\n"
        "  Preserve missing-value behavior explicitly.\n"
        "  Do not replace this call with __dict__, vars(), or a reflection wrapper.\n"
    )


def test_returns_zero_when_no_violations(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "example.py"
    source.write_text("value.name\n")

    assert main([str(source)]) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.skipif(sys.version_info < (3, 15), reason="Requires Python 3.15 syntax")
def test_checks_lazy_imports_and_unpacking_comprehensions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.ruff]\ntarget-version = "py315"\n')
    source = tmp_path / "example.py"
    source.write_text(
        "lazy import typing as t\n"
        "lazy from builtins import getattr as read\n"
        "\n"
        'MISSING = sentinel("MISSING")\n'
        "payload: frozendict[str, t.Any]\n"
        "\n\n"
        "def flatten(rows: list[object], name: str):\n"
        "    return [*read(row, name) for row in rows]\n"
    )

    assert main([str(source)]) == 1
    captured = capsys.readouterr()
    findings = [
        line.removeprefix(str(source)).split()[1]
        for line in captured.out.splitlines()
        if line.startswith(str(source))
    ]
    assert findings == ["SPY001", "ANN201", "SPY002"]
    assert captured.err == ""


def test_async_blocking_finding_explains_impact_and_repair(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "consumer.py"
    original = "import time\n\nasync def consume() -> None:\n    time.sleep(1)\n"
    source.write_text(original)

    exit_code = main([str(source)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out.startswith(
        f"{source}:4:5 ASYNC251 Async functions should not call `time.sleep`\n"
    )
    assert "event-loop thread" in captured.out
    assert "await asyncio.sleep(delay)" in captured.out
    assert "let task cancellation propagate" in captured.out
    assert "asyncio.create_task does not offload blocking work" in captured.out
    assert captured.err == ""
    assert source.read_text() == original


@pytest.mark.parametrize("lines", [500, 501])
def test_module_size_controls_exit_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], lines: int
) -> None:
    source = tmp_path / "example.py"
    source.write_text("value = 1\n" * lines)

    exit_code = main([str(source)])

    assert exit_code == (1 if lines > 500 else 0)
    expected = (
        f"{source}:1:1 SPY003 Too many lines in module (501 > 500)\n"
        "  Separate distinct responsibilities into cohesive modules"
        " with clear interfaces.\n"
        "  Keep closely related code together and preserve public APIs and behavior.\n"
        "  Preserve validation order, side effects, and type information"
        " when moving code.\n"
        "  Verify package and standalone imports where supported,"
        " plus each entry point.\n"
        "  Check that every supported import mode exposes the full public API.\n"
        "  Do not compress code, remove useful comments,"
        " split at arbitrary line counts,\n"
        "  or move unrelated code into a generic helpers module"
        " to satisfy this limit.\n"
        if lines > 500
        else ""
    )
    assert capsys.readouterr().out == expected


def test_discovers_files_recursively_and_ignores_environments(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    package = tmp_path / "package"
    package.mkdir()
    checked = package / "checked.py"
    checked.write_text('setattr(value, "name", 1)\n')
    ignored_directory = tmp_path / ".venv"
    ignored_directory.mkdir()
    ignored = ignored_directory / "ignored.py"
    ignored.write_text('getattr(value, "name")\n')
    examples_directory = tmp_path / "examples"
    examples_directory.mkdir()
    example = examples_directory / "example.py"
    example.write_text('getattr(value, "name")\n')

    exit_code = main([str(tmp_path)])
    output = capsys.readouterr().out

    assert exit_code == 1
    assert str(checked) in output
    assert str(example) in output
    assert str(ignored) not in output


def test_checks_excluded_directory_when_passed_explicitly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    examples_directory = tmp_path / "examples"
    examples_directory.mkdir()
    example = examples_directory / "violations.py"
    example.write_text('getattr(value, "name")\n')

    exit_code = main([str(examples_directory)])

    assert exit_code == 1
    assert str(example) in capsys.readouterr().out


def test_syntax_error_returns_one(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "broken.py"
    source.write_text("def broken(:\n")

    exit_code = main([str(source)])

    assert exit_code == 1
    output = capsys.readouterr().out
    assert "SyntaxError invalid syntax" in output
    assert "invalid-syntax" not in output


@pytest.mark.skipif(sys.version_info < (3, 15), reason="Requires Python 3.15 syntax")
def test_rejects_unpacking_comprehension_for_older_ruff_target(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text('[tool.ruff]\ntarget-version = "py314"\n')
    source = tmp_path / "example.py"
    source.write_text("items = [*part for part in [[1], [2]]]\n")

    assert main([str(source)]) == 1
    output = capsys.readouterr().out
    assert "invalid-syntax" in output
    assert "Python 3.14" in output


def test_policy_notice_does_not_change_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "pyproject.toml").write_text(
        """[tool.ruff.lint]
extend-ignore = ["C901"]
"""
    )
    source = tmp_path / "example.py"
    source.write_text("value = 1\n")

    exit_code = main([str(source)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out == ""
    assert "anti-slop-python policy notice: C901 is disabled" in captured.err
