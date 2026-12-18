"""Правила слабейшего предусловия (WP) для частичной корректности."""

from __future__ import annotations

from .syntax import (
    Assert,
    Assign,
    Assume,
    Binary,
    Block,
    Call,
    Expr,
    If,
    Literal,
    Quantified,
    Skip,
    Stmt,
    Unary,
    Var,
    VarDecl,
    While,
)

TRUE = Literal(True)
FALSE = Literal(False)
ZERO = Literal(0)


def _same_small_expression(left: Expr, right: Expr) -> bool:
    # Большие формулы сравниваем по ссылке, чтобы не обходить общие поддеревья многократно.
    return left is right or (
        (
            isinstance(left, (Var, Literal))
            or isinstance(left, Binary)
            and isinstance(left.left, (Var, Literal))
            and isinstance(left.right, (Var, Literal))
        )
        and left == right
    )


def negate(expr: Expr) -> Expr:
    if expr == TRUE:
        return FALSE
    if expr == FALSE:
        return TRUE
    if isinstance(expr, Unary) and expr.op == "not":
        return expr.operand
    return Unary("not", expr)


def conjoin(left: Expr, right: Expr) -> Expr:
    if left == FALSE or right == FALSE:
        return FALSE
    if left == TRUE:
        return right
    if right == TRUE or _same_small_expression(left, right):
        return left
    return Binary("and", left, right)


def implies(left: Expr, right: Expr) -> Expr:
    if left == FALSE or right == TRUE or _same_small_expression(left, right):
        return TRUE
    if left == TRUE:
        return right
    if right == FALSE:
        return negate(left)
    return Binary("->", left, right)


def defined(expr: Expr) -> Expr:
    """Строит условие определённости выражения, например d ≠ 0 для x div d."""
    cache: dict[int, Expr] = {}

    def visit(node: Expr) -> Expr:
        key = id(node)
        if key not in cache:
            cache[key] = condition(node)
        return cache[key]

    def condition(node: Expr) -> Expr:
        match node:
            case Var() | Literal():
                return TRUE
            case Unary(operand=operand):
                return visit(operand)
            case Binary(op, left, right):
                right_defined = visit(right)
                # Правый операнд должен быть определён лишь там, где он вычисляется.
                if op in ("and", "->"):
                    right_defined = implies(left, right_defined)
                elif op == "or":
                    right_defined = implies(negate(left), right_defined)
                operands_defined = conjoin(visit(left), right_defined)
                if op in ("/", "div", "%"):
                    nonzero = (
                        Literal(right.value != 0)
                        if isinstance(right, Literal)
                        else Binary("!=", right, ZERO)
                    )
                    return conjoin(operands_defined, nonzero)
                return operands_defined
            case Quantified(variable=variable, body=body):
                # Даже для ∃ требуем определённости тела при всех значениях переменной.
                body_defined = visit(body)
                if isinstance(body_defined, Literal):
                    return body_defined
                return Quantified("forall", variable, body_defined)
            case Call(name, args):
                args_defined: Expr = TRUE
                for arg in args:
                    args_defined = conjoin(args_defined, visit(arg))
                if name == "zero_poly":
                    length = args[0]
                    length_valid = (
                        Literal(length.value >= 0)
                        if isinstance(length, Literal)
                        else Binary("<=", ZERO, length)
                    )
                    return conjoin(args_defined, length_valid)
                if name == "set_coeff":
                    polynomial, index, _ = args
                    lower_bound = (
                        Literal(index.value >= 0)
                        if isinstance(index, Literal)
                        else Binary("<=", ZERO, index)
                    )
                    upper_bound = Binary("<", index, Call("len", (polynomial,)))
                    return conjoin(args_defined, conjoin(lower_bound, upper_bound))
                return args_defined
        raise TypeError(f"Unsupported expression {node!r}")

    return visit(expr)


def checked(expr: Expr) -> Expr:
    """Предикат должен быть и определён, и истинен."""
    return conjoin(defined(expr), expr)


def branch(condition: Expr, then_pre: Expr, else_pre: Expr) -> Expr:
    if _same_small_expression(then_pre, else_pre):
        return conjoin(defined(condition), then_pre)
    paths = conjoin(implies(condition, then_pre), implies(negate(condition), else_pre))
    return conjoin(defined(condition), paths)


def substitute(expr: Expr, variable: str, value: Expr) -> Expr:
    """Заменяет свободные вхождения переменной без захвата имён кванторами."""
    names: dict[int, tuple[frozenset[str], frozenset[str]]] = {}

    def name_sets(node: Expr) -> tuple[frozenset[str], frozenset[str]]:
        key = id(node)
        if key in names:
            return names[key]
        match node:
            case Var(name):
                free = used = frozenset({name})
            case Literal():
                free = used = frozenset()
            case Unary(operand=operand):
                free, used = name_sets(operand)
            case Binary(left=left, right=right):
                left_free, left_used = name_sets(left)
                right_free, right_used = name_sets(right)
                free, used = left_free | right_free, left_used | right_used
            case Quantified(variable=binder, body=body):
                body_free, body_used = name_sets(body)
                free, used = body_free - {binder.name}, body_used | {binder.name}
            case Call(args=args):
                arg_sets = [name_sets(arg) for arg in args]
                free = frozenset().union(*(arg_free for arg_free, _ in arg_sets))
                used = frozenset().union(*(arg_used for _, arg_used in arg_sets))
        names[key] = free, used
        return free, used

    value_free, value_used = name_sets(value)
    expr_free, expr_used = name_sets(expr)
    if variable not in expr_free:
        return expr
    used_names = set(expr_used | value_used)
    cache: dict[int, Expr] = {}

    def visit(node: Expr) -> Expr:
        key = id(node)
        if key not in cache:
            cache[key] = replace(node) if variable in name_sets(node)[0] else node
        return cache[key]

    def replace(node: Expr) -> Expr:
        match node:
            case Var():
                return value
            case Unary(op, operand):
                return Unary(op, visit(operand))
            case Binary(op, left, right):
                return Binary(op, visit(left), visit(right))
            case Call(name, args):
                return Call(name, tuple(visit(arg) for arg in args))
            case Quantified(kind, binder, body):
                if binder.name in value_free:
                    # При подстановке x ← y в ∀y. x < y переименуем связанную y в y_0.
                    index = 0
                    fresh = f"{binder.name}_{index}"
                    while fresh in used_names:
                        index += 1
                        fresh = f"{binder.name}_{index}"
                    used_names.add(fresh)
                    renamed = substitute(body, binder.name, Var(fresh))
                    return Quantified(
                        kind, VarDecl(fresh, binder.sort), substitute(renamed, variable, value)
                    )
                return Quantified(kind, binder, visit(body))
        raise TypeError(f"Unsupported expression {node!r}")

    return visit(expr)


class WP:
    """Вычисляет требования к началу блока по его постусловию.

    Постусловие требуется, если блок завершится. Перед циклом требуем
    его инвариант, а сохранение инварианта и условие выхода проверяем отдельно.
    """

    def pre(self, block: Block, post: Expr) -> Expr:
        return self.pre_checked(block, checked(post))

    def pre_checked(self, block: Block, checked_post: Expr) -> Expr:
        # По правилу композиции WP(S₁ S₂, Q) = WP(S₁, WP(S₂, Q)).
        for statement in reversed(block):
            checked_post = self.step(statement, checked_post)
        return checked_post

    def step(self, statement: Stmt, checked_post: Expr) -> Expr:
        match statement:
            case Skip():
                return checked_post
            case Assign(target, value):
                # WP(x := e, Q) = defined(e) ∧ Q[x ← e], даже если x не входит в Q.
                return conjoin(defined(value), substitute(checked_post, target, value))
            case Assert(condition):
                return conjoin(checked(condition), checked_post)
            case Assume(condition):
                return conjoin(defined(condition), implies(condition, checked_post))
            case If(condition, then_body, else_body):
                return branch(
                    condition,
                    self.pre_checked(then_body, checked_post),
                    self.pre_checked(else_body, checked_post),
                )
            case While(invariant=invariant):
                return checked(invariant)
        raise TypeError(f"Unsupported statement {statement!r}")
