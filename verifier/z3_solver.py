"""Проверка условий верификации в Z3 и восстановление точных контрмоделей."""

from dataclasses import dataclass
from sys import get_int_max_str_digits

from .proof import Failed, ModelValue, Proved, SolverResult, Unknown, VerificationCondition
from .syntax import Binary, Call, Expr, Literal, Quantified, Sort, Unary, Var, VarDecl


class _Unsupported(ValueError):
    pass


def _integer_text(value, digit_limit: int = 4096) -> str:
    text = value.as_string()
    if len(text.removeprefix("-")) > digit_limit:
        raise _Unsupported(f"countermodel integer exceeds {digit_limit} decimal digits")
    return text


@dataclass(frozen=True)
class _Polynomial:
    length: object
    coefficients: object


@dataclass(frozen=True)
class _Term:
    value: object
    bound_rational: bool = False
    free_name: str | None = None


class _Translation:
    """Переводит формулу в Z3 и собирает имена свободных переменных для контрмодели."""

    def __init__(self, z3, context):
        self.z3 = z3
        self.context = context
        self.sorts = {
            Sort.BOOL: z3.BoolSort(context),
            Sort.INT: z3.IntSort(context),
            Sort.RAT: z3.RealSort(context),
        }
        self.zero = z3.RealVal(0, context)
        self.int_quantifier = False
        self.rat_quantifier = False
        self.free_names: set[str] = set()

    def constant(self, decl: VarDecl):
        z3 = self.z3
        if decl.sort == Sort.POLY:
            array_sort = z3.ArraySort(self.sorts[Sort.INT], self.sorts[Sort.RAT])
            return _Polynomial(
                z3.FreshConst(self.sorts[Sort.INT], prefix="length"),
                z3.FreshConst(array_sort, prefix="coefficients"),
            )
        return z3.FreshConst(self.sorts[decl.sort], prefix=decl.name)

    def coefficient(self, poly: _Polynomial, index):
        z3 = self.z3
        return z3.If(z3.And(0 <= index, index < poly.length), poly.coefficients[index], self.zero)

    def equal(self, left, right):
        if not isinstance(left, _Polynomial):
            return left == right
        z3 = self.z3
        index = z3.FreshConst(self.sorts[Sort.INT], prefix="degree")
        # За пределами длины полинома массив может содержать любые значения.
        # Длина не зависит от связанных рациональных переменных, поэтому даже
        # под квантором по ℚ сравниваем конечное число коэффициентов.
        return z3.And(
            left.length == right.length,
            z3.ForAll(
                [index],
                z3.Implies(
                    z3.And(0 <= index, index < left.length),
                    left.coefficients[index] == right.coefficients[index],
                ),
            ),
        )

    def real(self, value):
        return self.z3.ToReal(value) if self.z3.is_int(value) else value

    def expression(self, expr: Expr, names: dict[str, _Term]) -> _Term:
        z3 = self.z3
        match expr:
            case Var(name):
                term = names[name]
                if term.free_name is not None:
                    self.free_names.add(term.free_name)
                return term
            case Literal(value):
                constructor = {
                    Sort.BOOL: z3.BoolVal,
                    Sort.INT: z3.IntVal,
                    Sort.RAT: z3.RealVal,
                }[expr.sort]
                return _Term(constructor(value, self.context))
            case Unary(op, operand):
                term = self.expression(operand, names)
                value = z3.Not(term.value) if op == "not" else -term.value
                return _Term(value, term.bound_rational)
            case Binary(op, lhs, rhs):
                left = self.expression(lhs, names)
                right = self.expression(rhs, names)
                return self.binary(op, left, right)
            case Quantified(kind, variable, body):
                self.int_quantifier |= variable.sort == Sort.INT
                self.rat_quantifier |= variable.sort == Sort.RAT
                value = self.constant(variable)
                term = _Term(value, variable.sort == Sort.RAT)
                predicate = self.expression(body, {**names, variable.name: term}).value
                constructor = z3.ForAll if kind == "forall" else z3.Exists
                return _Term(constructor([value], predicate))
            case Call(name, arguments):
                terms = tuple(self.expression(arg, names) for arg in arguments)
                return self.call(name, terms)
        raise _Unsupported("unrecognized expression")

    def binary(self, op, left: _Term, right: _Term) -> _Term:
        z3 = self.z3
        a, b = left.value, right.value
        if op in ("==", "!="):
            equality = self.equal(a, b)
            return _Term(z3.Not(equality) if op == "!=" else equality)
        if op == "*":
            if left.bound_rational and right.bound_rational:
                raise _Unsupported("nonlinear arithmetic in a rational quantifier")
            value = a * b
        elif op == "/":
            if right.bound_rational:
                raise _Unsupported("division by an expression in a rational quantifier")
            value = self.real(a) / self.real(b)
        else:
            operation = {
                "+": lambda: a + b,
                "-": lambda: a - b,
                "div": lambda: a / b,
                "%": lambda: a % b,
                "<": lambda: a < b,
                "<=": lambda: a <= b,
                ">": lambda: a > b,
                ">=": lambda: a >= b,
                "and": lambda: z3.And(a, b),
                "or": lambda: z3.Or(a, b),
                "->": lambda: z3.Implies(a, b),
            }[op]
            value = operation()
        return _Term(value, left.bound_rational or right.bound_rational)

    def call(self, name, terms: tuple[_Term, ...]) -> _Term:
        z3 = self.z3
        match name, tuple(term.value for term in terms):
            case "len", (poly,):
                return _Term(poly.length)
            case "coeff", (poly, index):
                return _Term(self.coefficient(poly, index), terms[0].bound_rational)
            case "zero_poly", (length,):
                return _Term(_Polynomial(length, z3.K(self.sorts[Sort.INT], self.zero)))
            case "set_coeff", (poly, index, value):
                return _Term(
                    _Polynomial(poly.length, z3.Store(poly.coefficients, index, self.real(value))),
                    terms[0].bound_rational or terms[2].bound_rational,
                )
        raise _Unsupported("unrecognized built-in")

    def model_value(self, model, sort: Sort, value) -> ModelValue:
        """Восстанавливает значение исходного языка без округления дробей."""
        z3 = self.z3
        if sort == Sort.POLY:
            length = self.model_value(model, Sort.INT, value.length)
            if length > 1024:
                raise _Unsupported("countermodel polynomial exceeds 1024 coefficients")
            return [
                self.model_value(model, Sort.RAT, value.coefficients[index])
                for index in range(length)
            ]
        evaluated = z3.simplify(model.eval(value, model_completion=True))
        if sort == Sort.BOOL and (z3.is_true(evaluated) or z3.is_false(evaluated)):
            return z3.is_true(evaluated)
        if sort == Sort.INT and z3.is_int_value(evaluated):
            python_limit = get_int_max_str_digits()
            return int(_integer_text(evaluated, min(4096, python_limit or 4096)))
        if sort == Sort.RAT and z3.is_rational_value(evaluated):
            return f"{_integer_text(evaluated.numerator())}/{_integer_text(evaluated.denominator())}"
        raise _Unsupported("Z3 returned a countermodel without an exact source-language value")


class Z3Solver:
    def __init__(self, timeout_ms: int = 5000) -> None:
        if timeout_ms <= 0:
            raise ValueError("Z3 timeout must be positive")
        self.timeout_ms = timeout_ms

    def check(self, vc: VerificationCondition) -> SolverResult:
        """Ищет значения свободных переменных, при которых условие ложно."""
        try:
            import z3
        except (ImportError, OSError):
            return Unknown("Z3 is unavailable; install z3-solver")

        try:
            context = z3.Context()
            translator = _Translation(z3, context)
            names = {
                decl.name: _Term(translator.constant(decl), free_name=decl.name)
                for decl in vc.symbols
            }
            formula = translator.expression(vc.formula, names).value
            # При фиксированных рациональных параметрах кванторы в линейной
            # арифметике дают одинаковый ответ над ℚ и ℝ. Кванторы по целым
            # позволяют выразить принадлежность ℚ и нарушить эту эквивалентность.
            if translator.int_quantifier and translator.rat_quantifier:
                return Unknown("mixed integer and rational quantifiers are unsupported")

            solver = z3.Solver(ctx=context)
            solver.set(timeout=self.timeout_ms)
            for name in translator.free_names:
                term = names[name]
                if isinstance(term.value, _Polynomial):
                    solver.add(term.value.length >= 0)
            # UNSAT для отрицания доказывает условие даже при замене ℚ на ℝ.
            solver.add(z3.Not(formula))
            result = solver.check()
            if result == z3.unsat:
                return Proved()
            if result == z3.unknown:
                return Unknown(solver.reason_unknown())

            model = solver.model()
            # При SAT модель над ℝ годится как контрпример, только если все
            # значения типа rat можно точно представить в ℚ.
            return Failed(
                {
                    decl.name: translator.model_value(model, decl.sort, names[decl.name].value)
                    for decl in vc.symbols
                    if decl.name in translator.free_names
                }
            )
        except (_Unsupported, z3.Z3Exception) as error:
            return Unknown(str(error))
