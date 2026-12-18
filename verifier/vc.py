"""Условия верификации (VC) для входа в программу и каждого цикла."""

from __future__ import annotations

from collections.abc import Callable

from .proof import VCKind, VerificationCondition, WeakestPrecondition
from .syntax import Block, Expr, If, Program, Stmt, While
from .wp import branch, conjoin, defined, implies, negate


class ConditionGenerator:
    def __init__(self, wp: WeakestPrecondition) -> None:
        self._wp = wp

    def generate(self, program: Program) -> tuple[VerificationCondition, ...]:
        symbols = program.symbols
        loop_conditions: list[VerificationCondition] = []

        def public_step(stmt: Stmt, post: Expr) -> Expr:
            return self._wp.pre((stmt,), post)

        # Встроенный step учитывает, что post уже содержит условие определённости.
        step: Callable[[Stmt, Expr], Expr] = getattr(self._wp, "step", public_step)

        def pre_block(block: Block, post: Expr, path: str) -> Expr:
            """При обратном обходе post задаёт требования к состоянию после команды."""
            for index in range(len(block) - 1, -1, -1):
                stmt = block[index]
                stmt_path = f"{path}/{index + 1}"
                if isinstance(stmt, If):
                    else_pre = pre_block(stmt.else_body, post, f"{stmt_path}/else")
                    then_pre = pre_block(stmt.then_body, post, f"{stmt_path}/then")
                    post = branch(stmt.condition, then_pre, else_pre)
                elif isinstance(stmt, While):
                    invariant = self._wp.pre((), stmt.invariant)
                    body_pre = pre_block(stmt.body, invariant, f"{stmt_path}/body")
                    # При выходе из цикла инвариант и ложность условия должны влечь post.
                    exit_guard = self._wp.pre((), negate(stmt.condition))
                    exit_formula = implies(conjoin(invariant, exit_guard), post)
                    # Сохранение требует I ⇒ defined(b) и (I ∧ b) ⇒ WP(тело, I).
                    preservation = implies(
                        invariant,
                        conjoin(defined(stmt.condition), implies(stmt.condition, body_pre)),
                    )
                    loop_conditions.append(
                        VerificationCondition(
                            f"{stmt_path}/exit", VCKind.EXIT, stmt.line, exit_formula, symbols
                        )
                    )
                    loop_conditions.append(
                        VerificationCondition(
                            f"{stmt_path}/preservation",
                            VCKind.PRESERVATION,
                            stmt.line,
                            preservation,
                            symbols,
                        )
                    )
                    # Код перед циклом должен установить инвариант к первой проверке условия.
                    post = invariant
                else:
                    post = step(stmt, post)
            return post

        requires = self._wp.pre((), program.requires)
        ensures = self._wp.pre((), program.ensures)
        # Вход в программу проверяем импликацией requires ⇒ WP(тело, ensures).
        entry = VerificationCondition(
            "entry",
            VCKind.ENTRY,
            program.line,
            implies(requires, pre_block(program.body, ensures, "body")),
            symbols,
        )
        # Возвращаем условия в порядке исходного кода после обратного обхода ветвей.
        return (entry, *reversed(loop_conditions))
