"""Неизменяемые узлы абстрактного синтаксического дерева (AST) и интерфейс парсера."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction
from typing import Protocol, TypeAlias
from typing import Literal as TypingLiteral


class Sort(StrEnum):
    """Типы языка для логических значений, целых, рациональных чисел и многочленов."""

    BOOL = "bool"
    INT = "int"
    RAT = "rat"
    POLY = "poly"


@dataclass(frozen=True)
class VarDecl:
    """Объявление, которое связывает имя переменной с её типом.

    :param name: Имя в исходной программе.
    :param sort: Тип переменной.
    """

    name: str
    sort: Sort


@dataclass(frozen=True)
class Var:
    """Ссылка на переменную по имени в текущей области видимости.

    :param name: Имя, разрешаемое в текущей области видимости.
    """

    name: str


@dataclass(frozen=True)
class Literal:
    """Константа с точным значением и типом языка верификатора.

    :param value: Логическое, целое или рациональное значение. Тип sort вычисляется автоматически.
    """

    value: bool | int | Fraction
    sort: Sort = field(init=False)

    def __post_init__(self) -> None:
        """Выводит тип константы из конкретного класса значения Python.

        Без аргументов.

        :return: None. Записывает вычисленный тип в поле sort.
        """
        # Python считает True, 1 и Fraction(1, 1) равными. Поле sort различает их в AST.
        sorts = {bool: Sort.BOOL, int: Sort.INT, Fraction: Sort.RAT}
        object.__setattr__(self, "sort", sorts[type(self.value)])


UnaryOp: TypeAlias = TypingLiteral["-", "not"]
BinaryOp: TypeAlias = TypingLiteral[
    "+", "-", "*", "/", "div", "%", "==", "!=", "<", "<=", ">", ">=", "and", "or", "->"
]
Builtin: TypeAlias = TypingLiteral["len", "coeff", "set_coeff", "zero_poly"]


@dataclass(frozen=True)
class Unary:
    """Арифметическое или логическое отрицание одного выражения.

    :param op: Унарный минус или логическое not.
    :param operand: Выражение, к которому применяется операция.
    """

    op: UnaryOp
    operand: Expr


@dataclass(frozen=True)
class Binary:
    """Операция над двумя выражениями с фиксированным порядком операндов.

    :param op: Символ арифметической операции, сравнения или логической связки.
    :param left: Левое подвыражение.
    :param right: Правое подвыражение.
    """

    op: BinaryOp
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Quantified:
    """Формула с квантором, который связывает переменную в своём теле.

    :param kind: Вид квантора, forall либо exists.
    :param variable: Объявление связанной переменной.
    :param body: Булева формула в области действия квантора.
    """

    kind: TypingLiteral["forall", "exists"]
    variable: VarDecl
    body: Expr


@dataclass(frozen=True)
class Call:
    """Вызов встроенной операции над многочленами с упорядоченными аргументами.

    :param name: Имя встроенной функции.
    :param args: Выражения аргументов в порядке вызова.
    """

    name: Builtin
    args: tuple[Expr, ...]


Expr: TypeAlias = Var | Literal | Unary | Binary | Quantified | Call


@dataclass(frozen=True)
class Assign:
    """Присваивание значения выражения выходной или локальной переменной.

    :param target: Имя изменяемой переменной.
    :param value: Выражение, вычисляемое в состоянии до присваивания.
    :param line: Номер строки в исходной программе с единицы.
    """

    target: str
    value: Expr
    line: int


@dataclass(frozen=True)
class If:
    """Выбор ветви по условию. При отсутствии else вторая ветвь пуста.

    :param condition: Выражение выбора ветви.
    :param then_body: Команды при истинном условии.
    :param else_body: Команды при ложном условии или пустой кортеж.
    :param line: Номер строки в исходной программе с единицы.
    """

    condition: Expr
    then_body: Block
    else_body: Block
    line: int


@dataclass(frozen=True)
class While:
    """Цикл с условием продолжения и инвариантом, заданным в программе.

    :param condition: Условие продолжения итераций.
    :param invariant: Предикат, требуемый перед каждой проверкой условия.
    :param body: Команды одной итерации.
    :param line: Номер строки в исходной программе с единицы.
    """

    condition: Expr
    invariant: Expr
    body: Block
    line: int


@dataclass(frozen=True)
class Assert:
    """Утверждение, которое требуется доказать в этой точке программы.

    :param condition: Проверяемый предикат.
    :param line: Номер строки в исходной программе с единицы.
    """

    condition: Expr
    line: int


@dataclass(frozen=True)
class Assume:
    """Допущение, которое оставляет для дальнейшей проверки пути с истинным условием.

    :param condition: Предикат, ограничивающий дальнейшее выполнение.
    :param line: Номер строки в исходной программе с единицы.
    """

    condition: Expr
    line: int


@dataclass(frozen=True)
class Skip:
    """Пустая команда, сохраняющая состояние программы.

    :param line: Номер строки в исходной программе с единицы.
    """

    line: int


Stmt: TypeAlias = Assign | If | While | Assert | Assume | Skip
Block: TypeAlias = tuple[Stmt, ...]


@dataclass(frozen=True)
class Program:
    """Корень AST одной функции с объявлениями, контрактом и телом.

    :param name: Имя функции.
    :param inputs: Объявления входных параметров, доступных только для чтения.
    :param outputs: Объявления возвращаемых переменных.
    :param locals: Объявления переменных тела функции.
    :param requires: Предусловие на входах.
    :param ensures: Постусловие на входах и выходах.
    :param body: Команды функции в порядке выполнения.
    :param line: Строка заголовка функции, по умолчанию первая.
    """

    name: str
    inputs: tuple[VarDecl, ...]
    outputs: tuple[VarDecl, ...]
    locals: tuple[VarDecl, ...]
    requires: Expr
    ensures: Expr
    body: Block
    line: int = 1

    @property
    def symbols(self) -> tuple[VarDecl, ...]:
        """Перечисляет входы, выходы и локальные переменные в порядке объявления.

        Без аргументов.

        :return: Кортеж объявлений для таблицы символов решателя.
        """
        return self.inputs + self.outputs + self.locals


class SourceError(ValueError):
    """Ошибка в исходном тексте с нумерацией строк и столбцов от единицы."""

    def __init__(self, message: str, line: int, column: int) -> None:
        """Сохраняет координаты для редактора и добавляет их в текст исключения.

        :param message: Текст диагностики без координат.
        :param line: Номер строки с единицы.
        :param column: Номер столбца с единицы.
        :return: None. Сообщение и координаты доступны как отдельные атрибуты.
        """
        self.message = message
        self.line = line
        self.column = column
        super().__init__(f"{line}:{column}: {message}")


class Parser(Protocol):
    """Интерфейс преобразования исходного текста в проверенное дерево программы."""

    def parse(self, source: str) -> Program:
        """Разбирает исходный текст или сообщает об ошибке через SourceError.

        :param source: Исходный текст одной функции.
        :return: Дерево программы после проверки типов и областей видимости.
        """
        ...
