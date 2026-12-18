"""Сборка верификатора из парсера, генератора условий и двух решателей."""

from .dpll import DPLLSolver
from .parser import ProgramParser
from .service import Verifier
from .vc import ConditionGenerator
from .wp import WP
from .z3_solver import Z3Solver


def build_verifier() -> Verifier:
    return Verifier(
        ProgramParser(),
        ConditionGenerator(WP()),
        {"z3": Z3Solver(), "dpll": DPLLSolver()},
    )
