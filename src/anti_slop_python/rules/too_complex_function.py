from __future__ import annotations

import ast
from collections.abc import Iterable
from typing import TypeAlias

from anti_slop_python.diagnostics import Diagnostic
from anti_slop_python.rules.base import Rule, RuleContext

_FunctionNode: TypeAlias = ast.FunctionDef | ast.AsyncFunctionDef
_LoopNode: TypeAlias = ast.For | ast.AsyncFor | ast.While
_TryNode: TypeAlias = ast.Try | ast.TryStar


def _check(context: RuleContext) -> Iterable[Diagnostic]:
    limit = context.settings.max_cognitive_complexity
    for name, node, is_method in _iter_functions(context.tree):
        complexity = _cognitive_complexity(node, is_method=is_method)
        if complexity > limit:
            yield Diagnostic(
                path=context.path,
                line=node.lineno,
                column=node.col_offset + 1,
                code=RULE.code,
                message=f"`{name}` has cognitive complexity {complexity} (> {limit})",
            )


def _iter_functions(
    node: ast.AST, prefix: tuple[str, ...] = ()
) -> Iterable[tuple[str, _FunctionNode, bool]]:
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.ClassDef):
            yield from _iter_functions(child, (*prefix, child.name))
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield ".".join((*prefix, child.name)), child, bool(prefix)
        else:
            yield from _iter_functions(child, prefix)


def _cognitive_complexity(node: _FunctionNode, *, is_method: bool) -> int:
    scorer = _ComplexityScorer(node.name, is_method=is_method)
    wrapper = _decorator_wrapper(node.body)
    if wrapper is not None:
        scorer.visit_nodes(wrapper.body, nesting=0)
    else:
        scorer.visit_nodes(node.body, nesting=0)
    return scorer.score


def _decorator_wrapper(body: list[ast.stmt]) -> _FunctionNode | None:
    statements = body
    if (
        statements
        and isinstance(statements[0], ast.Expr)
        and isinstance(statements[0].value, ast.Constant)
        and isinstance(statements[0].value.value, str)
    ):
        statements = statements[1:]
    if len(statements) != 2:
        return None
    nested, returned = statements
    if (
        isinstance(nested, (ast.FunctionDef, ast.AsyncFunctionDef))
        and isinstance(returned, ast.Return)
        and isinstance(returned.value, ast.Name)
        and returned.value.id == nested.name
    ):
        return nested
    return None


class _ComplexityScorer:
    def __init__(self, function_name: str, *, is_method: bool) -> None:
        self._function_name = function_name
        self._is_method = is_method
        self.score = 0

    def visit_nodes(self, nodes: Iterable[ast.AST], nesting: int) -> None:
        for node in nodes:
            self.visit(node, nesting)

    def visit(self, node: ast.AST, nesting: int) -> None:
        if self._visit_compound(node, nesting) or self._visit_expression(node, nesting):
            return
        self.visit_nodes(ast.iter_child_nodes(node), nesting)

    def _visit_compound(self, node: ast.AST, nesting: int) -> bool:
        if isinstance(node, ast.If):
            self.visit_if(node, nesting)
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            self.visit_loop(node, nesting)
        elif isinstance(node, (ast.Try, ast.TryStar)):
            self.visit_try(node, nesting)
        elif isinstance(node, ast.Match):
            self.visit_match(node, nesting)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.visit_nested_function(node, nesting)
        else:
            return False
        return True

    def _visit_expression(self, node: ast.AST, nesting: int) -> bool:
        if isinstance(node, ast.IfExp):
            self.visit_if_exp(node, nesting)
        elif isinstance(node, ast.BoolOp):
            self.visit_bool_op(node, nesting)
        elif isinstance(node, ast.Lambda):
            self.visit_lambda(node, nesting)
        elif isinstance(node, ast.Call):
            self.visit_call(node, nesting)
        else:
            return False
        return True

    def visit_if(self, node: ast.If, nesting: int, *, is_elif: bool = False) -> None:
        self.score += 1 if is_elif else 1 + nesting
        self.visit(node.test, nesting)
        self.visit_nodes(node.body, nesting + 1)
        if not node.orelse:
            return
        if (
            len(node.orelse) == 1
            and isinstance(node.orelse[0], ast.If)
            and node.orelse[0].col_offset == node.col_offset
        ):
            self.visit_if(node.orelse[0], nesting, is_elif=True)
            return
        self.score += 1
        self.visit_nodes(node.orelse, nesting + 1)

    def visit_loop(self, node: _LoopNode, nesting: int) -> None:
        self.score += 1 + nesting
        if isinstance(node, ast.While):
            self.visit(node.test, nesting)
        else:
            self.visit(node.target, nesting)
            self.visit(node.iter, nesting)
        self.visit_nodes(node.body, nesting + 1)
        if node.orelse:
            self.score += 1
            self.visit_nodes(node.orelse, nesting + 1)

    def visit_try(self, node: _TryNode, nesting: int) -> None:
        self.visit_nodes(node.body, nesting)
        for handler in node.handlers:
            self.score += 1 + nesting
            self.visit_nodes(handler.body, nesting + 1)
        if node.orelse:
            self.score += 1
            self.visit_nodes(node.orelse, nesting + 1)
        self.visit_nodes(node.finalbody, nesting)

    def visit_match(self, node: ast.Match, nesting: int) -> None:
        self.score += 1 + nesting
        self.visit(node.subject, nesting)
        for case in node.cases:
            if case.guard is not None:
                self.visit(case.guard, nesting + 1)
            self.visit_nodes(case.body, nesting + 1)

    def visit_if_exp(self, node: ast.IfExp, nesting: int) -> None:
        self.score += 1 + nesting
        self.visit(node.test, nesting)
        self.visit(node.body, nesting + 1)
        self.visit(node.orelse, nesting + 1)

    def visit_bool_op(self, node: ast.BoolOp, nesting: int) -> None:
        self._walk_bool_op(node, nesting, previous_op=None)

    def _walk_bool_op(
        self,
        node: ast.BoolOp,
        nesting: int,
        previous_op: type[ast.boolop] | None,
    ) -> type[ast.boolop]:
        current_op = type(node.op)
        for index, value in enumerate(node.values):
            if index > 0:
                if current_op is not previous_op:
                    self.score += 1
                previous_op = current_op
            if isinstance(value, ast.BoolOp):
                previous_op = self._walk_bool_op(value, nesting, previous_op)
            else:
                self.visit(value, nesting)
        return previous_op or current_op

    def visit_nested_function(self, node: _FunctionNode, nesting: int) -> None:
        self.visit_nodes(node.decorator_list, nesting)
        self.visit_nodes(node.body, nesting + 1)

    def visit_lambda(self, node: ast.Lambda, nesting: int) -> None:
        self.visit(node.body, nesting + 1)

    def visit_call(self, node: ast.Call, nesting: int) -> None:
        if _is_recursive_call(
            node.func, self._function_name, is_method=self._is_method
        ):
            self.score += 1
        self.visit_nodes(ast.iter_child_nodes(node), nesting)


def _is_recursive_call(func: ast.expr, name: str, *, is_method: bool) -> bool:
    if isinstance(func, ast.Name):
        return not is_method and func.id == name
    return (
        is_method
        and isinstance(func, ast.Attribute)
        and func.attr == name
        and isinstance(func.value, ast.Name)
        and func.value.id in {"self", "cls"}
    )


RULE = Rule(
    code="SPY004",
    name="too-complex-function",
    message="Function exceeds maximum cognitive complexity",
    check=_check,
)
