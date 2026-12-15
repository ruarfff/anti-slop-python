# anti-slop-python

[![PyPI - Version](https://img.shields.io/pypi/v/anti-slop-python)](https://pypi.org/project/anti-slop-python/)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/anti-slop-python)](https://pypi.org/project/anti-slop-python/)
[![skills.sh](https://skills.sh/b/ruarfff/anti-slop-python)](https://skills.sh/ruarfff/anti-slop-python)
[![License: MIT](https://img.shields.io/github/license/ruarfff/anti-slop-python)](LICENSE)

`anti-slop-python` is a small, opinionated architectural linter for Python, inspired by [dmmulroy/anti-slop](https://github.com/dmmulroy/anti-slop). It wraps [Ruff](https://github.com/astral-sh/ruff) (and requires Python 3.11+), so it isn't a standalone linter.

It doesn't try to tell whether a human or an LLM wrote the code. The rules just push back on common shortcuts coding agents reach for to get something passing quickly (giant functions, sprawling files, `Any` stuffed into containers, blocking calls in async code, mocking everything in tests) so these issues don't compound in a Python codebase.

## Setup

The linter runs on Python 3.11 through 3.15. Its native rules use the parser from the Python interpreter that runs the linter. For Python 3.15 syntax like `lazy import` or unpacking in comprehensions, run `uvx --python 3.15 anti-slop-python .` or set `language_version: python3.15` on the pre-commit hook.

### Agent skill

If you want a coding agent to wire this up for you, the repo includes an `install-anti-slop-python` skill via the [`skills` CLI](https://github.com/vercel-labs/skills) (see its [supported agents](https://github.com/vercel-labs/skills#supported-agents)):

```bash
# Install interactively for the current project
npx skills add ruarfff/anti-slop-python --skill install-anti-slop-python

# Or install globally for every supported agent
npx skills add ruarfff/anti-slop-python --skill install-anti-slop-python --agent '*' --global --yes
```

### Pre-commit

Add the hook to `.pre-commit-config.yaml` and pin a release tag:

```yaml
repos:
  - repo: https://github.com/ruarfff/anti-slop-python
    rev: v0.3.0
    hooks:
      - id: anti-slop-python
```

Then run it across the repo:

```bash
uv run pre-commit run anti-slop-python --all-files
```

### Gradual adoption

If you're adding this to an existing codebase, pre-commit's `files` and `exclude` [regular expression filters](https://pre-commit.com/#regular-expressions) are a handy way to roll it out directory by directory or skip legacy oversized files while you chip away at them:

```yaml
repos:
  - repo: https://github.com/ruarfff/anti-slop-python
    rev: v0.3.0
    hooks:
      - id: anti-slop-python
        files: ^(?:src/new_module/|tests/new_module/)
        exclude: ^(?:src/new_module/legacy_report\.py)$
```

A few things to watch out for when scoping the hook:

- `exclude` skips the **entire** `anti-slop-python` hook for matching files (all native and Ruff-backed checks), not just `SPY003`. A separate Ruff hook will still check them.
- Native rules (`SPY001` to `SPY004`) don't support `# noqa`, Ruff's `per-file-ignores`, or Ruff's `exclude`.
- Pre-commit filters don't apply to direct CLI runs. When running the CLI directly, pass only the paths you want checked (for example `uvx anti-slop-python src/new_module/`).
- To exempt legacy files from specific Ruff-backed rules like `ANN` or `F403` without turning off native rules, use `[tool.ruff.lint.per-file-ignores]` in your Ruff config instead.

## Rules

### Native rules

These cover checks Ruff doesn't provide:

| Rule | Name | What it flags |
| --- | --- | --- |
| `SPY001` | `no-any-containers` | `dict`, `frozendict`, `list`, `set`, or `tuple` parameterized with `Any` (including `typing` and `typing_extensions` aliases) |
| `SPY002` | `no-dynamic-attribute-access` | Calls to `getattr()`, `setattr()`, or `delattr()` |
| `SPY003` | `too-many-module-lines` | Modules over 500 physical lines, or test modules over 1,500 (both configurable) |
| `SPY004` | `too-complex-function` | Functions or methods with cognitive complexity over 15 (configurable) |

Why these four are native:

- `SPY001` catches `Any` hidden inside containers like `dict[str, Any]`, which Ruff's [`ANN401`](https://docs.astral.sh/ruff/rules/any-type/) misses because `ANN401` only checks direct `Any` parameters. Once a container holds `Any`, everything pulled from it loses static checking. It's a burden you probably wouldn't always want for yourself, but an LLM can deal with it and maybe produce better code because of it.
- `SPY002` rejects `getattr`, `setattr`, and `delattr` even when the attribute name isn't a constant string (Ruff's [`B009`](https://docs.astral.sh/ruff/rules/get-attr-with-constant/), [`B010`](https://docs.astral.sh/ruff/rules/set-attr-with-constant/), and preview [`B043`](https://docs.astral.sh/ruff/rules/del-attr-with-constant/) only flag constant names). Dynamic attribute lookups let agents guess at object shapes instead of using an explicit interface.
- `SPY003` counts all physical lines (code, comments, blanks, docstrings). 500 lines is an opinionated review threshold, not proof a file is badly designed, and it catches modules that quietly bloat even when every function inside them stays small. Test files (`test_*.py`, `*_test.py`, `conftest.py`, plus any configured `test-file-patterns`) get a 1,500-line budget so related test cases can stay together.
- `SPY004` measures cognitive complexity (default 15, matching SonarQube). Unlike `C901`'s branch count, it penalizes nesting and breaks in linear flow, so it catches functions that stay under `C901` while still being hard to trace. The same threshold applies to production and test files.

### Ruff-backed defaults

For everything Ruff already checks well, `anti-slop-python` turns on this policy by default:

| Rule | Default policy |
| --- | --- |
| [`ANN001`, `ANN002`, `ANN003`, `ANN201`, `ANN202`, `ANN204`, `ANN205`, `ANN206`](https://docs.astral.sh/ruff/rules/#flake8-annotations-ann), [`ANN401`](https://docs.astral.sh/ruff/rules/any-type/) | Require parameter and return annotations (including `*args`/`**kwargs`), and reject `Any` parameters. Local variables and `self`/`cls` don't need annotations. |
| [`ASYNC210`](https://docs.astral.sh/ruff/rules/blocking-http-call-in-async-function/), [`ASYNC212`](https://docs.astral.sh/ruff/rules/blocking-http-call-httpx-in-async-function/), [`ASYNC220`](https://docs.astral.sh/ruff/rules/create-subprocess-in-async-function/), [`ASYNC221`](https://docs.astral.sh/ruff/rules/run-process-in-async-function/), [`ASYNC222`](https://docs.astral.sh/ruff/rules/wait-for-process-in-async-function/), [`ASYNC230`](https://docs.astral.sh/ruff/rules/blocking-open-call-in-async-function/), [`ASYNC240`](https://docs.astral.sh/ruff/rules/blocking-path-method-in-async-function/), [`ASYNC250`](https://docs.astral.sh/ruff/rules/blocking-input-in-async-function/), [`ASYNC251`](https://docs.astral.sh/ruff/rules/blocking-sleep-in-async-function/) | Reject recognized blocking HTTP, subprocess, file/path, `input()`, and `time.sleep()` calls inside `async def`. |
| [`F403`](https://docs.astral.sh/ruff/rules/undefined-local-with-import-star/) | Require named imports instead of `import *`. |
| [`C901`](https://docs.astral.sh/ruff/rules/complex-structure/) | McCabe cyclomatic complexity of at most 10. |
| [`PLR0915`](https://docs.astral.sh/ruff/rules/too-many-statements/) | At most 40 statements per function or method. |
| [`TID251`](https://docs.astral.sh/ruff/rules/banned-api/) | Ban `unittest.mock.patch` and `mock.patch`. |
| [`E722`](https://docs.astral.sh/ruff/rules/bare-except/) | Reject bare `except:` handlers. |
| [`BLE001`](https://docs.astral.sh/ruff/rules/blind-except/) | Reject broad `except Exception` / `except BaseException` handlers unless they re-raise or log the exception trace. |

A few details worth calling out:

- For `ASYNC2`, use an async client/API or offload unavoidable sync I/O with [`asyncio.to_thread`](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread) (for CPU-heavy work, use a separate process or worker). [FastAPI runs plain `def` endpoints in a thread pool](https://fastapi.tiangolo.com/async/#very-technical-details), but calling a sync helper from `async def` or scheduling it with `asyncio.create_task()` still blocks the event loop. Diagnostic examples use `asyncio`, so stick to your own framework's APIs if you're on Trio or AnyIO.
- For `F403` (and Ruff's `F401` on re-exports), keep named imports and declare public re-exports in `__all__` instead of switching to `import *` or dropping public names.
- `TID251` bans `patch()` to nudge agents away from testing implementation details and toward passing dependencies explicitly. That helps a bit, though it's usually not enough on its own and LLMs still need direction to get to a cleaner interface-based design.

## Configuration

### Native options

Configure native rules in `pyproject.toml`:

```toml
[tool.anti-slop-python]
max-module-lines = 500
max-test-module-lines = 1500
max-cognitive-complexity = 15
test-file-patterns = ["tests/**", "specs/**"]  # default: []
```

All four options are optional, and the three limits must be positive integers. `test-file-patterns` extends the built-in test filenames (`test_*.py`, `*_test.py`, `conftest.py`) using case-sensitive, `/`-separated shell globs relative to that `pyproject.toml` (`*` matches across `/`, so `tests/**` covers nested files; absolute paths and `..` aren't allowed).

For each file, the checker walks up from its directory to the nearest `pyproject.toml` containing `[tool.anti-slop-python]`. A nearer table replaces a parent table, with omitted keys falling back to defaults. Invalid options exit with status `2`.

### Ruff overrides and policy notices

Ruff uses your project's `target-version` or infers it from `requires-python`. If neither is set, `anti-slop-python` targets the Python version running the linter. Set `target-version = "py315"` in `[tool.ruff]` to tell Ruff that your code can use the new `frozendict` and `sentinel` builtins.

You don't need any Ruff config to run `anti-slop-python`. If your project already has a [Ruff config](https://docs.astral.sh/ruff/configuration/) (`pyproject.toml`, `ruff.toml`, or `.ruff.toml`), your settings take precedence: `ignore`, `extend-ignore`, `per-file-ignores`, custom thresholds, exclusions, and `# noqa` all work as usual, with relative paths resolved from that config file's directory.

Two things to keep in mind:

- If you define `flake8-tidy-imports.banned-api` yourself, it replaces `anti-slop-python`'s default banned-API table rather than merging with it.
- Whenever your Ruff config weakens a default (disabling a recommended rule, raising `max-complexity` or `max-statements`, dropping a default banned API, ignoring a rule per file, or suppressing one with `# noqa`), `anti-slop-python` prints a non-failing `anti-slop-python policy notice:` to stderr. Stricter settings don't trigger notices.

Ruff always runs in check-only mode even if your project sets `fix = true`. The defaults also only apply when Ruff runs through `anti-slop-python`; if you run `ruff check` separately and want the same policy, add the equivalent settings to your Ruff config:

```toml
[tool.ruff.lint]
extend-select = ["ANN", "ASYNC2", "BLE001", "C901", "E722", "F403", "PLR0915", "TID251"]

[tool.ruff.lint.mccabe]
max-complexity = 10

[tool.ruff.lint.pylint]
max-statements = 40

[tool.ruff.lint.flake8-tidy-imports.banned-api]
"mock.patch".msg = "Avoid patching state. Pass the dependency explicitly instead."
"unittest.mock.patch".msg = "Avoid patching state. Pass the dependency explicitly instead."
```

## Usage

Run the CLI directly with `uvx` on directories or individual files:

```console
uvx anti-slop-python .
uvx anti-slop-python src/ tests/test_orders.py
```

Diagnostics exit with status `1` (config or Ruff errors exit with `2`). Native rules and recommended Ruff rules print short refactoring guidance right under each finding so coding agents see what to fix and which shortcuts to avoid:

```text
src/api/parser.py:41:12 SPY001 Avoid containers parameterized with Any
  Describe the actual data with concrete types, TypedDict, or a dataclass.
  Validate untrusted data at the boundary; narrow unknown values before use.
  Do not remove annotations or hide Any behind aliases, casts, or bare containers.
src/orders/service.py:18:5 SPY004 `create_order` has cognitive complexity 19 (> 15)
  Reduce nesting with early returns and guard clauses.
  Extract cohesive helper functions with clear inputs and return values.
  Preserve edge cases and behavior; do not hide control flow in lambdas or raise the limit.
```

Policy notices go to stderr and don't fail the run:

```text
anti-slop-python policy notice: C901 is disabled; recommended: enabled
```

For Python callers, `anti_slop_python.check_file()` discovers `[tool.anti-slop-python]` automatically, while `check_source()` uses defaults unless you pass a `ModuleSizeSettings` instance from `anti_slop_python.configuration`.

For local development in this repo:

```console
uv sync --dev
uv run pre-commit install
uv run anti-slop-python src tests
uv run pytest
uv run ruff format --check .
uv run ruff check .
```

## Examples

[`examples/basic_project`](examples/basic_project) has intentional violations for the native and Ruff-backed rules alongside preferred versions. This repo excludes `examples/` from its own Ruff and pre-commit checks, so run it explicitly if you want to see the output:

```console
uv run anti-slop-python examples/basic_project
```

There's also a [refactoring trial write-up](examples/basic_project/REFACTOR_TRIAL.md) comparing agent runs on an oversized module. It's a useful reminder that a clean lint run doesn't guarantee API compatibility or correct behavior.

## Scope and limitations

- Native checks use Python's stdlib `ast` with a simple import alias map. They don't do scope-aware name resolution, type checking, cross-file analysis, inline suppressions, or autofixes.
- Native configuration currently covers module-size limits, `test-file-patterns`, and `max-cognitive-complexity`.
- `ASYNC2` checks only spot recognized direct blocking calls. They don't trace through sync helpers, recognize arbitrary blocking clients (like Kafka consumers), or measure CPU work, so a clean run doesn't prove your event loop stays responsive.
- Annotations are only checked for presence (and `Any`), not correctness; you still need a type checker and tests.

## License

[MIT](LICENSE)
