from dataclasses import replace

import pytest

from verifier.proof import VCKind
from verifier.syntax import Assert, Binary, If, Literal, Program, Skip, Sort, Var, VarDecl, While
from verifier.vc import ConditionGenerator
from verifier.wp import WP, conjoin, implies, negate

from .samples import inc_entry, inc_program


class PublicWP:
    """Минимальная реализация интерфейса WP без вспомогательного метода step."""

    def pre(self, block, post):
        """Передаёт блок стандартной реализации через единственный публичный метод.

        :param block: Упорядоченная последовательность команд.
        :param post: Постусловие на выходе из блока.
        :return: Предусловие, рассчитанное через WP.pre.
        """
        return WP().pre(block, post)


@pytest.mark.parametrize("wp", [WP(), PublicWP()])
@pytest.mark.parametrize("broken", [False, True])
def test_entry_uses_injected_wp(wp, broken):
    """Сравнивает входное условие с эталоном для обеих реализаций интерфейса WP.

    :param wp: Проверяемая реализация интерфейса WeakestPrecondition.
    :param broken: Признак ошибочной версии inc.
    :return: None.
    """
    assert ConditionGenerator(wp).generate(inc_program(broken)) == (inc_entry(broken),)


def test_nested_loop_order_and_continuations():
    """Проверяет порядок вложенных циклов и требования к состоянию после каждого из них.

    Без аргументов. Возвращает None.
    """
    flag, invariant, post = Var("flag"), Var("invariant"), Var("post")
    true = Literal(True)
    inner = While(flag, true, (), 23)
    outer = While(flag, invariant, (inner,), 22)
    other = While(flag, true, (), 25)
    program = Program(
        "nested",
        (VarDecl("flag", Sort.BOOL),),
        (VarDecl("post", Sort.BOOL),),
        (VarDecl("invariant", Sort.BOOL),),
        flag,
        post,
        (Skip(20), If(flag, (outer,), (other,), 21), Assert(invariant, 26)),
        line=19,
    )

    vcs = ConditionGenerator(WP()).generate(program)

    expected_locations = (
        ("entry", VCKind.ENTRY, 19),
        ("body/2/then/1/preservation", VCKind.PRESERVATION, 22),
        ("body/2/then/1/exit", VCKind.EXIT, 22),
        ("body/2/then/1/body/1/preservation", VCKind.PRESERVATION, 23),
        ("body/2/then/1/body/1/exit", VCKind.EXIT, 23),
        ("body/2/else/1/preservation", VCKind.PRESERVATION, 25),
        ("body/2/else/1/exit", VCKind.EXIT, 25),
    )
    assert tuple((vc.id, vc.kind, vc.line) for vc in vcs) == expected_locations
    assert all(vc.symbols == program.symbols for vc in vcs)

    after_if = conjoin(invariant, post)
    assert vcs[2].formula == implies(conjoin(invariant, negate(flag)), after_if)
    assert vcs[4].formula == implies(negate(flag), invariant)
    assert vcs[6].formula == implies(negate(flag), after_if)

    # Сдвиг строк меняет координаты, но сохраняет путь к команде в дереве.
    shifted_if = replace(
        program.body[1],
        line=121,
        then_body=(replace(outer, line=122, body=(replace(inner, line=123),)),),
        else_body=(replace(other, line=125),),
    )
    shifted = replace(program, body=(Skip(120), shifted_if, Assert(invariant, 126)), line=119)
    assert tuple(vc.id for vc in ConditionGenerator(WP()).generate(shifted)) == tuple(
        vc.id for vc in vcs
    )


def test_preservation_requires_defined_guard_from_invariant():
    """Требует определённости деления в условии цикла для всех состояний инварианта.

    Без аргументов. Возвращает None.
    """
    x = Var("x")
    zero = Literal(0)
    requires = Binary("!=", x, zero)
    guard = Binary(">", Binary("div", Literal(1), x), zero)
    program = Program(
        "partial",
        (VarDecl("x", Sort.INT),),
        (),
        (),
        requires,
        Literal(True),
        (While(guard, Literal(True), (), 4),),
    )

    _, preservation, _ = ConditionGenerator(WP()).generate(program)

    assert preservation.formula == requires

def test_loop_conditions_use_previous_and_next_loop_invariants():
    """Проверяет, что выход первого цикла устанавливает инвариант второго.

    Без аргументов. Возвращает None.
    """
    first, second, post = Var("first"), Var("second"), Var("post")
    program = Program(
        "consecutive",
        tuple(VarDecl(name, Sort.BOOL) for name in ("first", "second", "post")),
        (),
        (),
        Literal(True),
        post,
        (
            While(Literal(False), first, (), 4),
            While(Literal(False), second, (), 6),
        ),
    )

    entry, first_preservation, first_exit, second_preservation, second_exit = (
        ConditionGenerator(WP()).generate(program)
    )

    assert entry.formula == first
    assert first_preservation.formula == second_preservation.formula == Literal(True)
    assert first_exit.formula == implies(first, second)
    assert second_exit.formula == implies(second, post)
