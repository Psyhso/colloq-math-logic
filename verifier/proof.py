"""Интерфейсы построения предусловий и проверки частичной корректности."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, Protocol, TypeAlias

from .syntax import Block, Expr, Program, VarDecl


class VCKind(StrEnum):
    ENTRY = "entry"
    PRESERVATION = "preservation"
    EXIT = "exit"


@dataclass(frozen=True)
class VerificationCondition:
    """Формула, которую нужно доказать при всех значениях свободных переменных."""

    id: str
    kind: VCKind
    line: int
    formula: Expr
    symbols: tuple[VarDecl, ...]


ModelValue: TypeAlias = str | bool | int | list[str]


@dataclass(frozen=True)
class Proved:
    """Формула общезначима, её отрицание невыполнимо."""

    status: Literal["proved"] = field(init=False, default="proved")


@dataclass(frozen=True)
class Failed:
    """Контрмодель опровергает формулу. Для цикла такое состояние может быть недостижимо."""

    model: dict[str, ModelValue]
    status: Literal["failed"] = field(init=False, default="failed")


@dataclass(frozen=True)
class Unknown:
    """Доказательства и контрмодели нет, причина указана в reason."""

    reason: str
    status: Literal["unknown"] = field(init=False, default="unknown")


SolverResult: TypeAlias = Proved | Failed | Unknown


class WeakestPrecondition(Protocol):
    def pre(self, block: Block, post: Expr) -> Expr:
        """Строит предусловие блока, требуя инвариант на входе в каждый цикл."""
        ...


class VCGenerator(Protocol):
    def generate(self, program: Program) -> tuple[VerificationCondition, ...]:
        """С помощью WP строит условия верификации в порядке исходного кода."""
        ...


class Solver(Protocol):
    def check(self, vc: VerificationCondition) -> SolverResult:
        """Ищет модель отрицания формулы. Невыполнимость отрицания даёт доказательство."""
        ...
