from __future__ import annotations

from collections.abc import Iterable

import complexipy

from anti_slop_python.diagnostics import Diagnostic
from anti_slop_python.rules.base import Rule, RuleContext


def _check(context: RuleContext) -> Iterable[Diagnostic]:
    limit = context.settings.max_cognitive_complexity
    result = complexipy.code_complexity(
        context.source, no_ignore=True, with_plans=False
    )
    for function in result.functions:
        if function.complexity > limit:
            yield Diagnostic(
                path=context.path,
                line=function.line_start,
                column=1,
                code=RULE.code,
                message=(
                    f"`{function.name}` has cognitive complexity"
                    f" {function.complexity} (> {limit})"
                ),
            )


RULE = Rule(
    code="SPY004",
    name="too-complex-function",
    message="Function exceeds maximum cognitive complexity",
    check=_check,
)
