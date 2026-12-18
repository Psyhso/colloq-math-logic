"""Проверка программы от разбора исходного текста до отчёта по каждому условию."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from typing import assert_never

from .proof import Failed, Solver, SolverResult, Unknown, VCGenerator, VCKind, VerificationCondition
from .syntax import Binary, Call, Expr, Literal, Parser, Quantified, Unary, Var


class Status(StrEnum):
    PROVED = "proved"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Check:
    id: str
    kind: VCKind
    line: int
    formula: str
    result: SolverResult


@dataclass(frozen=True)
class Report:
    program: str
    status: Status
    checks: tuple[Check, ...]


class SolverUnavailable(LookupError):
    """Запрошенный решатель не подключён."""


class FormulaLimit(ValueError):
    """При выводе формулы превышен предел размера или глубины."""


def format_expr(expr: Expr) -> str:
    """Выводит формулу со скобками, сохраняя порядок операций."""
    remaining = 20_000

    def render(node: Expr, depth: int = 1) -> str:
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > 200:
            raise FormulaLimit("Generated formula exceeds the verifier's size limit")
        child_depth = depth + 1
        match node:
            case Var(name):
                return name
            case Literal(value) if isinstance(value, bool):
                return "true" if value else "false"
            case Literal(value) if isinstance(value, Fraction):
                return f"({value.numerator} / {value.denominator})"
            case Literal(value):
                return str(value)
            case Unary(op, operand):
                return f"({op} {render(operand, child_depth)})"
            case Binary(op, left, right):
                return f"({render(left, child_depth)} {op} {render(right, child_depth)})"
            case Quantified(kind, variable, body):
                return f"({kind} {variable.name}: {variable.sort.value}. {render(body, child_depth)})"
            case Call(name, args):
                arguments = ", ".join(render(arg, child_depth) for arg in args)
                return f"{name}({arguments})"
        assert_never(node)

    return render(expr)


def check_condition(vc: VerificationCondition, engine: Solver) -> Check:
    try:
        formula = format_expr(vc.formula)
    except FormulaLimit as error:
        return Check(vc.id, vc.kind, vc.line, "…", Unknown(str(error)))
    return Check(vc.id, vc.kind, vc.line, formula, engine.check(vc))


class Verifier:
    def __init__(self, parser: Parser, generator: VCGenerator, solvers: Mapping[str, Solver]) -> None:
        self.parser = parser
        self.generator = generator
        self.solvers = dict(solvers)

    def verify(self, source: str, solver: str = "z3") -> Report:
        """Строит условия по дереву программы и проверяет каждое выбранным решателем."""
        engine = self.solvers.get(solver)
        if engine is None:
            raise SolverUnavailable(f"Solver '{solver}' is not configured")

        program = self.parser.parse(source)
        try:
            conditions = self.generator.generate(program)
        except RecursionError:
            reason = Unknown("Generated condition exceeds the verifier's recursion limit")
            entry = Check("entry", VCKind.ENTRY, program.line, "…", reason)
            return Report(program.name, Status.UNKNOWN, (entry,))
        if not conditions or conditions[0].kind != VCKind.ENTRY:
            raise ValueError("The generator must return the entry condition first")

        checks = tuple(check_condition(vc, engine) for vc in conditions)

        # Одной контрмодели достаточно для failed, даже если другие проверки дали unknown.
        status = Status.PROVED
        if any(isinstance(check.result, Failed) for check in checks):
            status = Status.FAILED
        elif any(isinstance(check.result, Unknown) for check in checks):
            status = Status.UNKNOWN
        return Report(program.name, status, checks)
