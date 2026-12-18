"""Условия верификации (VC) для входа в программу и каждого цикла."""

from __future__ import annotations

from collections.abc import Callable

from .proof import VCKind, VerificationCondition, WeakestPrecondition
from .syntax import Block, Expr, If, Program, Stmt, While
from .wp import branch, conjoin, defined, implies, negate


class ConditionGenerator:
    """Строит входное условие и отдельную пару проверок для каждого цикла."""

    def __init__(self, wp: WeakestPrecondition) -> None:
        """Связывает генератор условий с реализацией слабейшего предусловия.

        :param wp: Правила переноса постусловия через команды программы.
        :return: None. Сохраняет реализацию WP для последующих вызовов generate.
        """
        self._wp = wp

    def generate(self, program: Program) -> tuple[VerificationCondition, ...]:
        """Обходит тело с конца и возвращает условия в порядке исходной программы.

        :param program: Дерево программы после статической проверки.
        :return: Входное условие entry и по паре условий preservation и exit на цикл.
        """
        symbols = program.symbols
        loop_conditions: list[VerificationCondition] = []

        def public_step(stmt: Stmt, post: Expr) -> Expr:
            """Применяет общий метод pre к одной команде, если у реализации нет step.

            :param stmt: Команда, рассматриваемая как блок из одного элемента.
            :param post: Постусловие на выходе из блока.
            :return: Предусловие этой команды, рассчитанное через pre.
            """
            return self._wp.pre((stmt,), post)

        # Встроенный step учитывает, что post уже содержит условие определённости.
        step: Callable[[Stmt, Expr], Expr] = getattr(self._wp, "step", public_step)

        def pre_block(block: Block, post: Expr, path: str) -> Expr:
            """Переносит требования через блок и собирает проверки вложенных циклов.

            :param block: Упорядоченная последовательность команд.
            :param post: Требование к состоянию на выходе из блока.
            :param path: Путь блока в дереве для формирования идентификаторов проверок.
            :return: Предусловие блока. Условия вложенных циклов добавляются в loop_conditions.
            """
            for index in range(len(block) - 1, -1, -1):
                stmt = block[index]
                # Путь различает даже два цикла на одной строке. Нумерация команд начинается с единицы.
                stmt_path = f"{path}/{index + 1}"
                if isinstance(stmt, If):
                    # Обе ветви сходятся перед одним и тем же продолжением блока, поэтому post общий.
                    else_pre = pre_block(stmt.else_body, post, f"{stmt_path}/else")
                    then_pre = pre_block(stmt.then_body, post, f"{stmt_path}/then")
                    post = branch(stmt.condition, then_pre, else_pre)
                elif isinstance(stmt, While):
                    invariant = self._wp.pre((), stmt.invariant)
                    # К следующей проверке условия тело должно восстановить инвариант.
                    body_pre = pre_block(stmt.body, invariant, f"{stmt_path}/body")
                    # При выходе из цикла инвариант и ложность условия должны влечь post.
                    exit_guard = self._wp.pre((), negate(stmt.condition))
                    # post уже учитывает команды после цикла, включая следующие циклы.
                    exit_formula = implies(conjoin(invariant, exit_guard), post)
                    # Сохранение требует I ⇒ defined(b) и (I ∧ b) ⇒ WP(тело, I).
                    preservation = implies(
                        invariant,
                        conjoin(defined(stmt.condition), implies(stmt.condition, body_pre)),
                    )
                    # После разворота списка проверка сохранения должна предшествовать выходу.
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
