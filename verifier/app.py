"""Сборка верификатора из парсера, генератора условий и двух решателей."""

from .dpll import DPLLSolver
from .parser import ProgramParser
from .service import Verifier
from .vc import ConditionGenerator
from .wp import WP
from .z3_solver import Z3Solver


def build_verifier() -> Verifier:
    """Создаёт стандартную конфигурацию сервиса проверки.

    Без аргументов.

    :return: Готовый Verifier с правилами WP и решателями z3 и dpll.
    """
    return Verifier(
        ProgramParser(),
        ConditionGenerator(WP()),
        {"z3": Z3Solver(), "dpll": DPLLSolver()},
    )
