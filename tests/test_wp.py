from verifier.syntax import (
    Assert,
    Assign,
    Assume,
    Binary,
    Call,
    If,
    Literal,
    Quantified,
    Skip,
    Sort,
    Unary,
    Var,
    VarDecl,
    While,
)
from verifier.wp import WP, checked, defined, substitute


def test_assignment_substitutes_into_the_postcondition_and_checks_rhs():
    """Проверяет подстановку в постусловие и определённость правой части присваивания.

    Без аргументов. Возвращает None.
    """
    x = Var("x")
    divisor = Var("d")
    value = Binary("div", x, divisor)
    post = Binary("==", Var("r"), x)
    assert WP().pre((Assign("r", value, 1),), post) == Binary(
        "and", Binary("!=", divisor, Literal(0)), Binary("==", value, x)
    )
    assert WP().pre((Assign("r", value, 1),), Literal(True)) == defined(value)


def test_empty_block_and_skip_check_the_postcondition():
    """Проверяет определённость постусловия даже у пустого блока и команды skip.

    Без аргументов. Возвращает None.
    """
    post = Binary("==", Binary("/", Literal(1), Var("d")), Literal(1))
    expected = Binary("and", Binary("!=", Var("d"), Literal(0)), post)
    assert WP().pre((), post) == expected
    assert WP().pre((Skip(1),), post) == expected


def test_assert_requires_condition_and_assume_can_exclude_execution():
    """Сравнивает обязанность доказать assert с возможностью исключить путь через assume.

    Без аргументов. Возвращает None.
    """
    condition, post = Var("b"), Var("q")
    assert WP().pre((Assert(condition, 1),), post) == Binary("and", condition, post)
    assert WP().pre((Assume(condition, 1),), post) == Binary("->", condition, post)
    undefined = Binary("==", Binary("/", Literal(1), Literal(0)), Literal(1))
    assert WP().pre((Assume(undefined, 1),), Literal(True)) == Literal(False)


def test_branch_guards_each_path_and_keeps_a_shared_continuation():
    """Проверяет условия выбора ветвей и общий для них остаток программы.

    Без аргументов. Возвращает None.
    """
    condition, a, b, post = map(Var, ("condition", "a", "b", "post"))
    statement = If(condition, (Assert(a, 2),), (Assert(b, 3),), 1)
    assert WP().pre((statement,), post) == Binary(
        "and",
        Binary("->", condition, Binary("and", a, post)),
        Binary("->", Unary("not", condition), Binary("and", b, post)),
    )
    assert WP().pre((If(condition, (), (), 1),), post) is post


def test_while_wp_stops_at_the_invariant():
    """Проверяет, что перед циклом достаточно установить его инвариант.

    Без аргументов. Возвращает None.
    """
    invariant = Binary("==", Binary("%", Var("x"), Var("d")), Literal(0))
    loop = While(Var("guard"), invariant, (Assert(Literal(False), 2),), 1)
    assert WP().pre((loop,), Literal(False)) == checked(invariant)


def test_substitution_renames_conflicting_binders_and_respects_shadowing():
    """Проверяет защиту от захвата свободного имени и остановку подстановки при затенении.

    Без аргументов. Возвращает None.
    """
    binder = VarDecl("y", Sort.INT)
    nested = Quantified("exists", VarDecl("x", Sort.INT), Binary("<", Var("x"), Var("y")))
    body = Binary("and", Binary("<", Var("x"), Var("y")), nested)
    expr = Quantified("forall", binder, body)
    result = substitute(expr, "x", Var("y"))

    assert isinstance(result, Quantified)
    assert result.variable.name != "y"
    assert result.variable.sort == Sort.INT
    fresh = Var(result.variable.name)
    assert result.body == Binary(
        "and", Binary("<", Var("y"), fresh), Quantified("exists", nested.variable, Binary("<", Var("x"), fresh))
    )
    assert substitute(expr, "y", Var("other")) is expr


def test_definedness_of_short_circuit_operators():
    """Проверяет определённость правого операнда только на путях, где он вычисляется.

    Без аргументов. Возвращает None.
    """
    undefined = Binary("==", Binary("/", Literal(1), Literal(0)), Literal(1))
    for operator, short_circuit in (("and", False), ("or", True), ("->", False)):
        assert defined(Binary(operator, Literal(short_circuit), undefined)) == Literal(True)
        assert defined(Binary(operator, Literal(not short_circuit), undefined)) == Literal(False)
        assert defined(Binary(operator, undefined, Literal(short_circuit))) == Literal(False)


def test_existential_body_definedness_is_universal():
    """Требует определённости тела exists при всех значениях связанной переменной.

    Без аргументов. Возвращает None.
    """
    binder = VarDecl("d", Sort.INT)
    body = Binary("==", Binary("/", Literal(1), Var("d")), Literal(1))
    guard = Binary("!=", Var("d"), Literal(0))
    assert defined(Quantified("exists", binder, body)) == Quantified("forall", binder, guard)
    assert defined(Quantified("forall", binder, body)) == Quantified("forall", binder, guard)
    guarded = Binary("->", guard, body)
    assert defined(Quantified("forall", binder, guarded)) == Literal(True)


def test_polynomial_builtin_bounds_and_argument_definedness():
    """Проверяет границы операций с многочленом и определённость аргументов вызова.

    Без аргументов. Возвращает None.
    """
    poly, index = Var("p"), Var("i")
    value = Binary("/", Literal(1), Var("d"))
    bounds = Binary("and", Binary("<=", Literal(0), index), Binary("<", index, Call("len", (poly,))))
    assert defined(Call("set_coeff", (poly, index, value))) == Binary(
        "and", Binary("!=", Var("d"), Literal(0)), bounds
    )
    assert defined(Call("zero_poly", (Literal(-1),))) == Literal(False)
    assert defined(Call("coeff", (poly, Literal(-1)))) == Literal(True)
    assert defined(Call("len", (Call("zero_poly", (Literal(-1),)),))) == Literal(False)
