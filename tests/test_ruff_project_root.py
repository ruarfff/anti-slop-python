"""Project-relative Ruff settings must not depend on the caller's directory."""

import sys
from pathlib import Path

import pytest

from anti_slop_python.ruff_integration import check_with_ruff


def test_unconfigured_files_use_the_running_python_version(tmp_path: Path) -> None:
    path = tmp_path / "example.py"
    path.write_text('MISSING = sentinel("MISSING")\n')

    result = check_with_ruff([path], [path])

    expected = [] if sys.version_info >= (3, 15) else ["F821"]
    assert [item.code for item in result.diagnostics] == expected


@pytest.mark.parametrize("config", [None, "ruff.toml", ".ruff.toml"])
def test_infers_python_version_from_project_metadata(
    tmp_path: Path, config: str | None
) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.15"\n')
    if config:
        (tmp_path / config).write_text('[lint]\nselect = ["F"]\n')
    path = tmp_path / "example.py"
    path.write_text('MISSING = sentinel("MISSING")\nvalues = frozendict()\n')

    result = check_with_ruff([path], [path])

    assert result.diagnostics == ()
    assert result.warnings == ()


def test_explicit_ruff_target_overrides_project_metadata(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.15"\n')
    (tmp_path / "ruff.toml").write_text('target-version = "py314"\n')
    path = tmp_path / "example.py"
    path.write_text("values = frozendict()\n")

    result = check_with_ruff([path], [path])

    assert [item.code for item in result.diagnostics] == ["F821"]


def test_nested_project_metadata_preserves_parent_ruff_policy(tmp_path: Path) -> None:
    (tmp_path / "ruff.toml").write_text('[lint]\nignore = ["ANN201"]\n')
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.15"\n')
    path = nested / "example.py"
    path.write_text("def missing_return_type():\n    pass\n")

    result = check_with_ruff([path], [path])

    assert result.diagnostics == ()
    assert result.notices == ("ANN201 is disabled; recommended: enabled",)


@pytest.mark.parametrize("caller", ["project", "parent", "nested"])
def test_resolves_source_roots_relative_to_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caller: str
) -> None:
    project = tmp_path / "project"
    library = project / "lib"
    library.mkdir(parents=True)
    (library / "local_api.py").write_text("VALUE = 1\n")
    (project / "pyproject.toml").write_text(
        '[tool.ruff]\nsrc = ["lib"]\n[tool.ruff.lint]\nselect = ["I"]\n'
    )
    path = project / "entry.py"
    path.write_text(
        "import external_api\n\nimport local_api\n\n"
        '__all__ = ["external_api", "local_api"]\n'
    )
    directories = {"project": project, "parent": tmp_path, "nested": library}
    monkeypatch.chdir(directories[caller])
    target = Path("../entry.py") if caller == "nested" else path.relative_to(Path.cwd())

    result = check_with_ruff([target], [target])

    assert result.diagnostics == ()
    assert result.notices == ()


def test_resolves_path_exclusions_in_each_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = []
    for name in ["one", "two"]:
        project = tmp_path / name
        (project / "generated").mkdir(parents=True)
        (project / "pyproject.toml").write_text(
            '[tool.ruff]\nexclude = ["generated/*.py"]\n'
        )
        path = project / "generated/client.py"
        path.write_text("def missing_annotations(value):\n    return value\n")
        files.append(path.relative_to(tmp_path))
    monkeypatch.chdir(tmp_path)

    result = check_with_ruff(files, files)

    assert result.diagnostics == ()
