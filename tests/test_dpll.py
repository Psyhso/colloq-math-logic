from itertools import product
from operator import and_, eq, ne, or_

import pytest

from verifier.dpll import DPLLSolver
from verifier.proof import Failed, Proved, Unknown, VCKind, VerificationCondition
from verifier.syntax import Binary, Call, Literal, Quantified, Sort, Unary, Var, VarDecl

P, Q = Var("p"), Var("q")
X = Var("x")
SYMBOLS = (VarDecl("p", Sort.BOOL), VarDecl("q", Sort.BOOL), VarDecl("x", Sort.INT))
# Для эталонной таблицы раскрываем импликацию по тождеству a → b ≡ ¬a ∨ b.
OPERATORS = {"and": and_, "or": or_, "->": lambda a, b: not a or b, "==": eq, "!=": ne}


def check(formula):
    """Проверяет формулу через DPLL с фиксированным набором объявлений.

    :param formula: Булево выражение для проверки на общезначимость.
    :return: Ответ DPLL для входного условия.
    """
    return DPLLSolver().check(VerificationCondition("entry", VCKind.ENTRY, 1, formula, SYMBOLS))


def evaluate(formula, values):
    """Вычисляет булеву формулу при заданных значениях без перевода в КНФ.

    :param formula: Дерево булева выражения.
    :param values: Логические значения переменных по именам.
    :return: Значение формулы на заданном наборе.
    """
    match formula:
        case Var(name):
            return values[name]
        case Literal(value):
            return value
        case Unary("not", operand):
            return not evaluate(operand, values)
        case Binary(operator, left, right):
            return OPERATORS[operator](evaluate(left, values), evaluate(right, values))
    raise AssertionError(f"Unexpected Boolean formula: {formula!r}")


def test_boolean_constants_and_source_model():
    """Проверяет константы и минимальную модель, опровергающую одиночную переменную.

    Без аргументов. Возвращает None.
    """
    assert check(Literal(True)) == Proved()
    assert check(Literal(False)) == Failed({})
    assert check(P) == Failed({"p": False})


@pytest.mark.parametrize("operator", OPERATORS)
def test_operators_match_truth_table(operator):
    """Сверяет оператор и отрицание результата с перебором всех значений p и q.

    :param operator: Логическая операция для всех пар тестовых выражений.
    :return: None.
    """
    terms = (P, Q, Literal(True), Literal(False), Unary("not", P), Binary("or", P, Q))
    for left, right in product(terms, repeat=2):
        formula = Binary(operator, left, right)
        for expression in (formula, Unary("not", formula)):
            values = ({"p": p, "q": q} for p, q in product((False, True), repeat=2))
            result = check(expression)
            if all(evaluate(expression, assignment) for assignment in values):
                assert result == Proved(), expression
            else:
                assert isinstance(result, Failed), expression
                assert set(result.model) <= {"p", "q"}
                assert all(isinstance(value, bool) for value in result.model.values())
                assert evaluate(expression, result.model) is False


def test_exhausts_both_branches_to_prove_a_tautology():
    """Проверяет доказательство тавтологии, требующее отката и разбора обеих ветвей.

    Без аргументов. Возвращает None.
    """
    not_p, not_q = Unary("not", P), Unary("not", Q)
    formula = Binary(
        "or",
        Binary("or", Binary("and", P, Q), Binary("and", P, not_q)),
        Binary("or", Binary("and", not_p, Q), Binary("and", not_p, not_q)),
    )
    assert check(formula) == Proved()


@pytest.mark.parametrize(
    ("formula", "reason"),
    [
        (Binary("==", X, X), "sort int"),
        (Binary("!=", Literal(1), Literal(2)), "int literal"),
        (Binary("<", X, Literal(1)), "operator '<'"),
        (Quantified("forall", SYMBOLS[0], P), "quantifier 'forall'"),
        (Call("zero_poly", ()), "builtin 'zero_poly'"),
        (Var("unknown"), "undeclared variable"),
    ],
)
def test_unknown_explains_unsupported_expression(formula, reason):
    """Требует указать в причине unknown конкретную неподдерживаемую конструкцию.

    :param formula: Выражение вне поддерживаемого фрагмента.
    :param reason: Ожидаемый фрагмент причины unknown.
    :return: None.
    """
    result = check(formula)
    assert isinstance(result, Unknown)
    assert reason in result.reason
