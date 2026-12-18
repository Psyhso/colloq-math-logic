"""Синтаксический разбор и статическая проверка программ верификатора."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import cast

from .syntax import (
    Assert, Assign, Assume, Binary, BinaryOp, Block, Builtin, Call, Expr, If,
    Literal, Program, Quantified, Skip, Sort, SourceError, Unary, Var, VarDecl,
    While,
)


_TOKEN = re.compile(
    r"(?P<comment>//[^\r\n]*|\#[^\r\n]*)|(?P<newline>\r\n|\r|\n)|"
    r"(?P<space>[^\S\r\n]+)|(?P<number>[0-9]+)|(?P<name>[^\W\d]\w*)|"
    r"(?P<symbol>:=|->|==|!=|<=|>=|[(){},.:;=<>+*/%\-])|(?P<invalid>.)"
)
_SIGNATURES = {
    "len": ((Sort.POLY,), Sort.INT),
    "coeff": ((Sort.POLY, Sort.INT), Sort.RAT),
    "set_coeff": ((Sort.POLY, Sort.INT, Sort.RAT), Sort.POLY),
    "zero_poly": ((Sort.INT,), Sort.POLY),
}
_COMPARISONS = {"=", "==", "!=", "<", "<=", ">", ">="}
_PRECEDENCE = {
    "->": 1, "or": 2, "and": 3,
    **dict.fromkeys(_COMPARISONS, 4),
    "+": 5, "-": 5, "*": 6, "/": 6, "div": 6, "%": 6,
}
_RESERVED = {
    "function", "returns", "locals", "requires", "ensures", "if", "else",
    "while", "invariant", "assert", "assume", "skip", "true", "false",
    "forall", "exists", "not", *_PRECEDENCE, *_SIGNATURES, *Sort,
}
_NUMERIC = {Sort.INT, Sort.RAT}
_MAX_LITERAL_DIGITS = 1024
_MAX_NESTING = 128


@dataclass(frozen=True)
class _Token:
    text: str
    kind: str
    line: int
    column: int

    def error(self, message: str) -> SourceError:
        return SourceError(message, self.line, self.column)


def _tokenize(source: str) -> Iterator[_Token]:
    line = column = 1
    for match in _TOKEN.finditer(source):
        value = match.group()
        kind = match.lastgroup
        assert kind is not None
        if kind == "newline":
            line += 1
            column = 1
            continue
        if kind not in {"space", "comment"}:
            yield _Token(value, kind, line, column)
        column += len(value)
    yield _Token("", "eof", line, column)


def _accepts(actual: Sort, expected: Sort) -> bool:
    """При присваивании и передаче аргументов допускается расширение int до rat."""
    return actual == expected or (actual == Sort.INT and expected == Sort.RAT)


def _check_depth(token: _Token, depth: int, construct: str) -> None:
    if depth > _MAX_NESTING:
        raise token.error(f"{construct} nesting exceeds {_MAX_NESTING} levels")


def _integer(token: _Token) -> int:
    text = token.text
    if len(text) > _MAX_LITERAL_DIGITS:
        raise token.error(f"integer literal exceeds {_MAX_LITERAL_DIGITS} decimal digits")
    # Читаем по частям, чтобы не зависеть от лимита Python на число цифр для int().
    result = 0
    for start in range(0, len(text), 500):
        part = text[start:start + 500]
        result = result * 10 ** len(part) + int(part)
    return result


class ProgramParser:
    """Строит AST и проверяет типы, видимость и инициализацию переменных."""

    def parse(self, source: str) -> Program:
        parser = _Parser(source)
        try:
            return parser.program()
        except RecursionError:
            raise parser.token.error("source nesting is too deep") from None


class _Parser:
    def __init__(self, source: str) -> None:
        self.tokens = iter(_tokenize(source))
        self.token = next(self.tokens)
        self.symbols: dict[str, Sort] = {}

    def take(self) -> _Token:
        token = self.token
        if token.kind != "eof":
            self.token = next(self.tokens)
        return token

    def accept(self, text: str) -> bool:
        if self.token.text == text:
            self.take()
            return True
        return False

    def expect(self, text: str) -> _Token:
        if self.token.text != text:
            raise self.token.error(f"expected {text!r}")
        return self.take()

    def identifier(self) -> _Token:
        token = self.take()
        if token.kind != "name" or token.text in _RESERVED:
            raise token.error("expected an identifier")
        return token

    def declaration(self) -> tuple[_Token, VarDecl]:
        name = self.identifier()
        self.expect(":")
        token = self.take()
        try:
            sort = Sort(token.text)
        except ValueError:
            raise token.error("expected a type (bool, int, rat, poly)") from None
        return name, VarDecl(name.text, sort)

    def declarations(self) -> tuple[VarDecl, ...]:
        self.expect("(")
        if self.accept(")"):
            return ()
        declarations = []
        while True:
            token, declaration = self.declaration()
            if declaration.name in self.symbols:
                raise token.error(f"duplicate variable {declaration.name!r}")
            self.symbols[declaration.name] = declaration.sort
            declarations.append(declaration)
            if not self.accept(","):
                self.expect(")")
                return tuple(declarations)

    def program(self) -> Program:
        start = self.expect("function")
        name = self.identifier().text
        inputs = self.declarations()
        self.expect("returns")
        outputs = self.declarations()
        locals_ = self.declarations() if self.accept("locals") else ()
        # Предусловие видит только входы, постусловие — ещё и выходы.
        input_scope = {declaration.name: declaration.sort for declaration in inputs}
        output_scope = input_scope | {declaration.name: declaration.sort for declaration in outputs}
        self.expect("requires")
        requires = self.boolean(input_scope)
        self.expect("ensures")
        ensures = self.boolean(output_scope)
        initialized = set(input_scope)
        body = self.block(initialized, set(input_scope))
        if self.token.kind != "eof":
            raise self.token.error("expected end of source")
        missing = [d.name for d in outputs if d.name not in initialized]
        if missing:
            raise self.token.error(f"outputs not definitely initialized: {', '.join(missing)}")
        return Program(name, inputs, outputs, locals_, requires, ensures, body, start.line)

    def block(self, initialized: set[str], readonly: set[str], depth: int = 0) -> Block:
        """Разбирает блок и обновляет множество гарантированно инициализированных переменных."""
        _check_depth(self.token, depth, "block")
        inner_depth = depth + 1
        self.expect("{")
        statements = []
        while not self.accept("}"):
            token = self.token
            scope = {name: self.symbols[name] for name in initialized}
            line = token.line
            if self.accept("if"):
                condition = self.boolean(scope, specification=False)
                then_initialized = initialized.copy()
                then_body = self.block(then_initialized, readonly, inner_depth)
                else_initialized = initialized.copy()
                else_body = ()
                if self.accept("else"):
                    else_body = self.block(else_initialized, readonly, inner_depth)
                # После if значение должно быть определено на обоих путях.
                initialized.update(then_initialized & else_initialized)
                statements.append(If(condition, then_body, else_body, line))
            elif self.accept("while"):
                condition = self.boolean(scope, specification=False)
                self.expect("invariant")
                invariant = self.boolean(scope)
                # Цикл может не выполниться ни разу, поэтому проверяем тело на копии множества.
                body = self.block(initialized.copy(), readonly, inner_depth)
                statements.append(While(condition, invariant, body, line))
            elif self.accept("assert"):
                statements.append(Assert(self.boolean(scope), line))
                self.expect(";")
            elif self.accept("assume"):
                statements.append(Assume(self.boolean(scope), line))
                self.expect(";")
            elif self.accept("skip"):
                statements.append(Skip(line))
                self.expect(";")
            else:
                target = self.identifier().text
                if target not in self.symbols:
                    raise token.error(f"unknown variable {target!r}")
                if target in readonly:
                    raise token.error(f"input {target!r} is read-only")
                self.expect(":=")
                value, sort, _ = self.expression(scope, specification=False)
                expected = self.symbols[target]
                if not _accepts(sort, expected):
                    raise token.error(f"cannot assign {sort} to {target!r} of type {expected}")
                self.expect(";")
                initialized.add(target)
                statements.append(Assign(target, value, line))
        return tuple(statements)

    def boolean(self, scope: dict[str, Sort], specification: bool = True) -> Expr:
        start = self.token
        value, sort, _ = self.expression(scope, specification)
        if sort != Sort.BOOL:
            raise start.error(f"expected bool, got {sort}")
        return value

    def expression(
        self, scope: dict[str, Sort], specification: bool, minimum: int = 1,
        *, nesting: int = 0,
    ) -> tuple[Expr, Sort, int]:
        """Возвращает узел выражения, его тип и глубину поддерева."""
        left, left_sort, depth = self.prefix(scope, specification, nesting)
        compared = False
        while (priority := _PRECEDENCE.get(self.token.text, 0)) >= minimum:
            token = self.take()
            operator = token.text
            if operator in _COMPARISONS:
                if compared:
                    raise token.error("write chained comparisons using 'and'")
                compared = True
            # Только импликация группируется справа, как в a -> (b -> c).
            right, right_sort, right_depth = self.expression(
                scope, specification, priority if operator == "->" else priority + 1,
                nesting=nesting + 1,
            )
            # Длинная цепочка сложений углубляет дерево даже при малой глубине рекурсии.
            depth = max(depth, right_depth) + 1
            _check_depth(token, depth, "expression")
            left_sort = self.binary_sort(token, left_sort, right_sort)
            left = Binary(cast(BinaryOp, "==" if operator == "=" else operator), left, right)
        return left, left_sort, depth

    def prefix(
        self, scope: dict[str, Sort], specification: bool, nesting: int,
    ) -> tuple[Expr, Sort, int]:
        _check_depth(self.token, nesting, "expression")
        inner_nesting = nesting + 1
        token = self.take()
        value = token.text
        if value == "(":
            result = self.expression(scope, specification, nesting=inner_nesting)
            self.expect(")")
            return result
        if value == "-":
            operand, sort, depth = self.prefix(scope, specification, inner_nesting)
            if sort not in _NUMERIC:
                raise token.error("unary '-' expects a number")
            _check_depth(token, depth + 1, "expression")
            return Unary("-", operand), sort, depth + 1
        if value == "not":
            operand, sort, depth = self.prefix(scope, specification, inner_nesting)
            if sort != Sort.BOOL:
                raise token.error("'not' expects bool")
            _check_depth(token, depth + 1, "expression")
            return Unary("not", operand), Sort.BOOL, depth + 1
        if value in {"forall", "exists"}:
            if not specification:
                raise token.error("quantifiers are only allowed in specifications")
            name, declaration = self.declaration()
            if declaration.sort == Sort.POLY:
                raise name.error("quantifier variable must have type bool, int, or rat")
            self.expect(".")
            start = self.token
            # Связанное имя затеняет внешнее только в теле квантора.
            body, sort, depth = self.expression(
                scope | {declaration.name: declaration.sort},
                specification,
                nesting=inner_nesting,
            )
            if sort != Sort.BOOL:
                raise start.error(f"expected bool, got {sort}")
            _check_depth(token, depth + 1, "expression")
            kind = "forall" if value == "forall" else "exists"
            return Quantified(kind, declaration, body), Sort.BOOL, depth + 1
        if value in {"true", "false"}:
            return Literal(value == "true"), Sort.BOOL, 0
        if token.kind == "number":
            return Literal(_integer(token)), Sort.INT, 0
        if value in _SIGNATURES:
            return self.call(token, scope, specification, inner_nesting)
        if token.kind == "name" and value not in _RESERVED:
            if value in scope:
                return Var(value), scope[value], 0
            if value in self.symbols:
                raise token.error(f"variable {value!r} is unavailable or uninitialized here")
            raise token.error(f"unknown variable {value!r}")
        raise token.error("expected an expression")

    def call(
        self, token: _Token, scope: dict[str, Sort], specification: bool, nesting: int,
    ) -> tuple[Expr, Sort, int]:
        expected_sorts, result = _SIGNATURES[token.text]
        self.expect("(")
        args = []
        depth = 0
        if not self.accept(")"):
            while True:
                start = self.token
                expr, sort, arg_depth = self.expression(scope, specification, nesting=nesting)
                depth = max(depth, arg_depth + 1)
                index = len(args)
                if index >= len(expected_sorts):
                    raise start.error(f"{token.text!r} expects {len(expected_sorts)} argument(s)")
                expected = expected_sorts[index]
                if not _accepts(sort, expected):
                    raise start.error(f"argument {index + 1} of {token.text!r} expects {expected}, got {sort}")
                args.append(expr)
                if not self.accept(","):
                    self.expect(")")
                    break
        if len(args) != len(expected_sorts):
            raise token.error(f"{token.text!r} expects {len(expected_sorts)} argument(s)")
        _check_depth(token, depth, "expression")
        return Call(cast(Builtin, token.text), tuple(args)), result, depth

    @staticmethod
    def binary_sort(token: _Token, left: Sort, right: Sort) -> Sort:
        operator = token.text
        operands = {left, right}
        numeric = operands <= _NUMERIC
        if operator in {"and", "or", "->"} and operands == {Sort.BOOL}:
            return Sort.BOOL
        if operator in {"=", "==", "!="} and (left == right or numeric):
            return Sort.BOOL
        if operator in {"<", "<=", ">", ">="} and numeric:
            return Sort.BOOL
        if operator in {"div", "%"} and operands == {Sort.INT}:
            return Sort.INT
        if operator in {"+", "-", "*", "/"} and numeric:
            return Sort.RAT if Sort.RAT in operands or operator == "/" else Sort.INT
        raise token.error(f"operator {operator!r} does not accept {left} and {right}")
