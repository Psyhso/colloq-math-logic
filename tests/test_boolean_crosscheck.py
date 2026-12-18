from itertools import product

import pytest

from verifier.dpll import DPLLSolver
from verifier.proof import Failed, Proved, VCKind, VerificationCondition
from verifier.syntax import Binary, Literal, Sort, Unary, Var, VarDecl
from verifier.z3_solver import Z3Solver

from .test_dpll import OPERATORS, evaluate


@pytest.mark.parametrize("op", OPERATORS)
def test_dpll_and_z3_agree_with_truth_tables(op):
    """Сверяет ответы обоих решателей на вложенных формулах с полной таблицей истинности.

    :param op: Внешняя логическая операция в проверяемой формуле.
    :return: None.
    """
    pytest.importorskip("z3")
    p, q = Var("p"), Var("q")
    symbols = (VarDecl("p", Sort.BOOL), VarDecl("q", Sort.BOOL))
    atoms = (p, q, Unary("not", p), Literal(False), Literal(True))
    dpll, z3 = DPLLSolver(), Z3Solver()
    assignments = [{"p": a, "q": b} for a, b in product((False, True), repeat=2)]
    for left, right in product(atoms, repeat=2):
        nested = Binary(op, left, Binary("or", right, Unary("not", q)))
        condition = VerificationCondition("entry", VCKind.ENTRY, 1, nested, symbols)
        expected_valid = all(evaluate(nested, assignment) for assignment in assignments)
        for result in (dpll.check(condition), z3.check(condition)):
            if expected_valid:
                assert result == Proved(), nested
            else:
                assert isinstance(result, Failed), nested
                # Решатели могут вернуть разные модели. Каждая должна опровергать формулу.
                assert evaluate(nested, result.model) is False
