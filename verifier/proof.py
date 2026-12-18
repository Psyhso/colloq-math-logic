"""Интерфейсы построения предусловий и проверки частичной корректности."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal, Protocol, TypeAlias

from .syntax import Block, Expr, Program, VarDecl


class VCKind(StrEnum):
    """Назначение условия верификации — вход, сохранение инварианта или выход из цикла."""

    ENTRY = "entry"
    PRESERVATION = "preservation"
    EXIT = "exit"


@dataclass(frozen=True)
class VerificationCondition:
    """Формула, которую нужно доказать при всех значениях свободных переменных.

    :param id: Идентификатор условия в дереве программы.
    :param kind: Назначение проверки — вход, сохранение инварианта или выход.
    :param line: Номер строки в исходной программе с единицы.
    :param formula: Формула над переменными программы.
    :param symbols: Объявления, задающие типы переменных при переводе в решатель.
    """

    id: str
    kind: VCKind
    line: int
    formula: Expr
    symbols: tuple[VarDecl, ...]


# Рациональные значения храним в виде строк, в том числе в списке коэффициентов.
ModelValue: TypeAlias = str | bool | int | list[str]


@dataclass(frozen=True)
class Proved:
    """Формула общезначима, её отрицание невыполнимо.

    Создаётся без аргументов. Поле status всегда равно proved.
    """

    status: Literal["proved"] = field(init=False, default="proved")


@dataclass(frozen=True)
class Failed:
    """Контрмодель опровергает формулу. Для цикла такое состояние может быть недостижимо.

    :param model: Значения свободных переменных, при которых формула ложна.
    """

    model: dict[str, ModelValue]
    status: Literal["failed"] = field(init=False, default="failed")


@dataclass(frozen=True)
class Unknown:
    """Доказательства и контрмодели нет, причина указана в reason.

    :param reason: Объяснение, почему решатель не смог установить результат.
    """

    reason: str
    status: Literal["unknown"] = field(init=False, default="unknown")


SolverResult: TypeAlias = Proved | Failed | Unknown


class WeakestPrecondition(Protocol):
    """Правила переноса требований к результату блока на его вход."""

    def pre(self, block: Block, post: Expr) -> Expr:
        """Строит предусловие блока, требуя инвариант на входе в каждый цикл.

        :param block: Упорядоченная последовательность команд.
        :param post: Постусловие на выходе из блока.
        :return: Формула требований к состоянию перед блоком.
        """
        ...


class VCGenerator(Protocol):
    """Интерфейс построения условий частичной корректности всей программы."""

    def generate(self, program: Program) -> tuple[VerificationCondition, ...]:
        """С помощью WP строит условия верификации в порядке исходного кода.

        :param program: Дерево программы после статической проверки.
        :return: Входное условие и проверки циклов в порядке исходного текста.
        """
        ...


class Solver(Protocol):
    """Общий интерфейс решателей для проверки одной логической формулы."""

    def check(self, vc: VerificationCondition) -> SolverResult:
        """Ищет модель отрицания формулы. Невыполнимость отрицания даёт доказательство.

        :param vc: Условие верификации с формулой и объявлениями переменных.
        :return: Доказательство, контрмодель либо причина неопределённости.
        """
        ...
