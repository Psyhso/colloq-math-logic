"""Эталонные деревья и условия для независимой проверки компонентов верификатора."""

from pathlib import Path

from verifier.proof import VCKind, VerificationCondition
from verifier.syntax import Assign, Binary, Literal, Program, Sort, Var, VarDecl


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def inc_program(broken: bool = False) -> Program:
    """Строит дерево inc вручную, выбирая прибавление единицы или ошибочное вычитание.

    :param broken: Признак выбора вычитания вместо прибавления единицы.
    :return: Дерево функции inc с выбранным присваиванием.
    """
    assignment = Binary("-" if broken else "+", Var("x"), Literal(1))
    return Program(
        name="inc",
        inputs=(VarDecl("x", Sort.INT),),
        outputs=(VarDecl("r", Sort.INT),),
        locals=(),
        requires=Binary(">=", Var("x"), Literal(0)),
        ensures=Binary(">", Var("r"), Var("x")),
        body=(Assign("r", assignment, line=5),),
    )


def inc_entry(broken: bool = False) -> VerificationCondition:
    """Задаёт ожидаемую формулу входа в inc независимо от генератора условий.

    :param broken: Признак ошибочной версии inc.
    :return: Входное условие с подставленным выражением для r.
    """
    program = inc_program(broken)
    new_r = Binary("-" if broken else "+", Var("x"), Literal(1))
    formula = Binary("->", program.requires, Binary(">", new_r, Var("x")))
    return VerificationCondition("entry", VCKind.ENTRY, 1, formula, program.symbols)
