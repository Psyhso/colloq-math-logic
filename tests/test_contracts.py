from fractions import Fraction
from unittest.mock import Mock

import pytest

from verifier.proof import Failed, Proved, Solver, Unknown, VCGenerator, VCKind, VerificationCondition
from verifier.service import Verifier
from verifier.syntax import Binary, Literal, Parser, Sort, Var, VarDecl

from .samples import EXAMPLES, inc_entry, inc_program


def test_ast_preserves_boolean_integer_and_rational_literal_types():
    """Различает в дереве три константы, которые Python считает равными.

    Без аргументов. Возвращает None.
    """
    assert len({Literal(True), Literal(1), Literal(Fraction(1, 1))}) == 3


@pytest.mark.parametrize(
    ("filename", "broken", "result", "formula"),
    [
        ("inc_ok.vfy", False, Proved(), "((x >= 0) -> ((x + 1) > x))"),
        ("inc_bug.vfy", True, Failed({"x": 0}), "((x >= 0) -> ((x - 1) > x))"),
    ],
)
def test_verifier_checks_the_conditions_from_the_selected_program(filename, broken, result, formula):
    """Проверяет передачу текста, дерева и условия между компонентами и выбор решателя.

    :param filename: Имя файла программы inc.
    :param broken: Признак ошибочной версии.
    :param result: Ответ тестового решателя.
    :param formula: Ожидаемый текст входного условия.
    :return: None.
    """
    source = (EXAMPLES / filename).read_text(encoding="utf-8")
    program, entry = inc_program(broken), inc_entry(broken)
    parser = Mock(spec=Parser)
    parser.parse.return_value = program
    generator = Mock(spec=VCGenerator)
    generator.generate.return_value = (entry,)
    z3, dpll = Mock(spec=Solver), Mock(spec=Solver)
    z3.check.return_value = result

    report = Verifier(parser, generator, {"z3": z3, "dpll": dpll}).verify(source)

    parser.parse.assert_called_once_with(source)
    generator.generate.assert_called_once_with(program)
    z3.check.assert_called_once_with(entry)
    dpll.check.assert_not_called()
    assert (report.program, report.status) == ("inc", result.status)
    assert report.checks[0].result == result
    assert report.checks[0].formula == formula


@pytest.mark.parametrize(
    ("last", "expected"), [(Proved(), "unknown"), (Failed({"flag": False}), "failed")]
)
def test_all_checks_are_reported_even_after_unknown(last, expected):
    """Проверяет полноту отчёта после unknown и приоритет найденного контрпримера.

    :param last: Результат второй проверки после unknown.
    :param expected: Ожидаемый итог программы.
    :return: None.
    """
    flag = Var("flag")
    symbols = (VarDecl("flag", Sort.BOOL),)
    checks = (
        VerificationCondition("entry", VCKind.ENTRY, 1, Binary("->", flag, flag), symbols),
        VerificationCondition("body/1/exit", VCKind.EXIT, 5, flag, symbols),
    )
    parser = Mock(spec=Parser)
    parser.parse.return_value = inc_program()
    generator = Mock(spec=VCGenerator)
    generator.generate.return_value = checks
    solver = Mock(spec=Solver)
    solver.check.side_effect = [Unknown("test timeout"), last]

    report = Verifier(parser, generator, {"dpll": solver}).verify("sample", "dpll")

    assert report.status == expected
    assert [c.id for c in report.checks] == [c.id for c in checks]
    assert [c.result for c in report.checks] == [Unknown("test timeout"), last]


def test_empty_condition_list_cannot_produce_a_proof():
    """Требует ошибку генератора, если тот пропустил даже входное условие.

    Без аргументов. Возвращает None.
    """
    generator = Mock(spec=VCGenerator)
    generator.generate.return_value = ()
    solver = Mock(spec=Solver)
    with pytest.raises(ValueError, match="entry"):
        Verifier(Mock(spec=Parser), generator, {"z3": solver}).verify("sample")
    solver.check.assert_not_called()


def test_exponentially_expanding_substitution_returns_unknown():
    """Проверяет возврат unknown при превышении лимита размера печатной формулы.

    Без аргументов. Возвращает None.
    """
    from verifier.app import build_verifier

    # Каждая обратная подстановка удваивает число вхождений r в развёрнутом выражении.
    source = (
        "function duplicate(x: int) returns (r: int)\n"
        "requires true\nensures r > 0\n{\nr := x;\n"
        + "r := r + r;\n" * 30
        + "}"
    )
    report = build_verifier().verify(source)
    assert report.status == "unknown"
    assert "size limit" in report.checks[0].result.reason
