import json
import operator
from fractions import Fraction
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from verifier.app import build_verifier
from verifier.proof import Failed, Proved, Unknown
from verifier.syntax import Assign, Binary, Call, If, Literal, Unary, Var, While
from verifier.web import create_app


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CASES = json.loads((EXAMPLES / "cases.json").read_text(encoding="utf-8"))
LOOP_CHECKS = {
    "gcd_ok.vfy": ("body/7", None),
    "gcd_bug.vfy": ("body/7", "exit"),
    "derivative_ok.vfy": ("body/1/else/3", None),
    "derivative_bug.vfy": ("body/1/else/3", "preservation"),
    "simplify_ok.vfy": ("body/6", None),
    "simplify_bug.vfy": ("body/6", "exit"),
}
_OPERATIONS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": lambda a, b: Fraction(a) / Fraction(b),
    "div": lambda a, b: (a - a % abs(b)) // b,
    "%": lambda a, b: a % abs(b),
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def evaluate(expr, state):
    """Concrete semantics for the examples and countermodel replay."""
    match expr:
        case Var(name):
            return state[name]
        case Literal(value):
            return value
        case Unary("-", operand):
            return -evaluate(operand, state)
        case Unary("not", operand):
            return not evaluate(operand, state)
        case Binary("and", left, right):
            return evaluate(left, state) and evaluate(right, state)
        case Binary("or", left, right):
            return evaluate(left, state) or evaluate(right, state)
        case Binary("->", left, right):
            return not evaluate(left, state) or evaluate(right, state)
        case Binary(op, left, right):
            return _OPERATIONS[op](evaluate(left, state), evaluate(right, state))
        case Call(name, args):
            values = [evaluate(arg, state) for arg in args]
            if name == "len":
                return len(values[0])
            if name == "zero_poly":
                return [Fraction(0)] * values[0]
            if name == "coeff":
                poly, index = values
                return poly[index] if 0 <= index < len(poly) else Fraction(0)
            if name == "set_coeff":
                poly, index, value = values
                assert 0 <= index < len(poly)
                result = poly.copy()
                result[index] = Fraction(value)
                return result
    raise AssertionError(f"Unexpected expression in concrete replay: {expr!r}")


def execute(block, state):
    for statement in block:
        match statement:
            case Assign(target, expr):
                state[target] = evaluate(expr, state)
            case If(condition, then_body, else_body):
                execute(then_body if evaluate(condition, state) else else_body, state)
            case While(condition, _, body):
                for _ in range(100):
                    if not evaluate(condition, state):
                        break
                    execute(body, state)
                else:
                    raise AssertionError("Example exceeded its execution bound")
            case _:
                raise AssertionError(f"Unexpected statement in concrete replay: {statement!r}")


def decode_model(model):
    return {
        name: [Fraction(coefficient) for coefficient in value]
        if isinstance(value, list)
        else Fraction(value) if isinstance(value, str) else value
        for name, value in model.items()
    }


def assert_model_values(model, symbols):
    sorts = {symbol.name: symbol.sort.value for symbol in symbols}
    assert model.keys() <= sorts.keys()
    for name, value in model.items():
        match sorts[name]:
            case "int":
                assert type(value) is int
            case "bool":
                assert type(value) is bool
            case "rat":
                assert type(value) is str
                assert value == format_rational(Fraction(value))
            case "poly":
                assert type(value) is list
                assert all(type(coeff) is str and coeff == format_rational(Fraction(coeff)) for coeff in value)


def format_rational(value):
    return f"{value.numerator}/{value.denominator}"


@pytest.fixture(scope="module")
def verifier():
    return build_verifier()


@pytest.fixture(scope="module")
def client(verifier):
    with TestClient(create_app(verifier)) as http:
        yield http


@pytest.mark.parametrize("case", CASES, ids=[f"{case['file']}:{case['solver']}" for case in CASES])
def test_manifest_examples(case, verifier, client):
    source = (EXAMPLES / case["file"]).read_text(encoding="utf-8")
    program = verifier.parser.parse(source)
    conditions = verifier.generator.generate(program)
    response = client.post("/api/verify", json={"source": source, "solver": case["solver"]})
    assert response.status_code == 200
    report = response.json()
    assert report["program"] == program.name
    assert report["status"] == case["expected"]
    assert [check["id"] for check in report["checks"]] == [condition.id for condition in conditions]
    if case["file"] in LOOP_CHECKS:
        path, failed_kind = LOOP_CHECKS[case["file"]]
        assert [(c["id"], c["kind"], c["result"]["status"]) for c in report["checks"]] == [
            ("entry", "entry", "proved"),
            (f"{path}/preservation", "preservation", "failed" if failed_kind == "preservation" else "proved"),
            (f"{path}/exit", "exit", "failed" if failed_kind == "exit" else "proved"),
        ]
    for condition, check in zip(conditions, report["checks"], strict=True):
        assert check["kind"] == condition.kind
        assert check["line"] == condition.line
        assert check["formula"]
        result = check["result"]
        if result["status"] == "failed":
            assert_model_values(result["model"], condition.symbols)
            concrete = decode_model(result["model"])
            assert evaluate(condition.formula, concrete) is False
            if condition.kind == "entry" and all(symbol.name in concrete for symbol in program.inputs):
                state = {symbol.name: concrete[symbol.name] for symbol in program.inputs}
                assert evaluate(program.requires, state) is True
                execute(program.body, state)
                assert evaluate(program.ensures, state) is False
    if case["expected"] == "failed":
        assert any(check["result"]["status"] == "failed" for check in report["checks"])
    else:
        assert all(check["result"]["status"] == "proved" for check in report["checks"])

    if "input" in case:
        state = decode_model(case["input"])
        assert evaluate(program.requires, state) is True
        execute(program.body, state)
        assert {name: state[name] for name in case["output"]} == decode_model(case["output"])
        assert evaluate(program.ensures, state) is (case["expected"] == "proved")


@pytest.mark.parametrize("a,b,expected", [(0, 5, 5), (5, 0, 5), (48, 18, 6), (0, 0, None)])
def test_gcd(verifier, a, b, expected):
    program = verifier.parser.parse((EXAMPLES / "gcd_ok.vfy").read_text(encoding="utf-8"))
    state = {"a": a, "b": b}
    if expected is None:
        assert evaluate(program.requires, state) is False
        return
    assert evaluate(program.requires, state) is True
    execute(program.body, state)
    assert state["g"] == expected
    assert abs(a * state["t"] - b * state["v"]) == expected
    assert evaluate(program.ensures, state) is True


@pytest.mark.parametrize("p,expected", [([5], [0]), ([5, 3, 2, 0, 4], [3, 4, 0, 16])])
def test_derivative(verifier, p, expected):
    program = verifier.parser.parse((EXAMPLES / "derivative_ok.vfy").read_text(encoding="utf-8"))
    for k in range(len(p)):
        state = decode_model({"p": p, "k": k})
        assert evaluate(program.requires, state) is True
        execute(program.body, state)
        assert state["dp"] == expected
        assert evaluate(program.ensures, state) is True


@pytest.mark.parametrize("num,den,expected", [(0, 5, (0, 1)), (-42, 63, (-2, 3))])
def test_simplify(verifier, num, den, expected):
    program = verifier.parser.parse((EXAMPLES / "simplify_ok.vfy").read_text(encoding="utf-8"))
    state = {"num": num, "den": den}
    assert evaluate(program.requires, state) is True
    execute(program.body, state)
    assert (state["n"], state["d"]) == expected
    assert abs(state["n"] * state["t"] - state["d"] * state["v"]) == 1
    assert evaluate(program.ensures, state) is True


def test_weak_invariant_reports_exit_state(verifier):
    source = """function count(n: int) returns (x: int)
requires n >= 0
ensures x == n
{
    x := 0;
    while x < n invariant 0 <= x {
        x := x + 1;
    }
}
"""
    report = verifier.verify(source)
    assert report.status == "failed"
    entry, preservation, exit_check = report.checks
    assert (entry.id, entry.line, entry.result) == ("entry", 1, Proved())
    assert (preservation.id, preservation.line, preservation.result) == ("body/2/preservation", 6, Proved())
    assert (exit_check.id, exit_check.line) == ("body/2/exit", 6)
    assert isinstance(exit_check.result, Failed)
    model = exit_check.result.model
    assert model["x"] >= 0 and model["x"] > model["n"]

    # The weak invariant admits states that the loop does not reach.
    program = verifier.parser.parse(source)
    state = {"n": 1}
    execute(program.body, state)
    assert state["x"] == 1


@pytest.mark.parametrize("solver", ("dpll", "z3"))
def test_assume_false_blocks_later_assertion_and_postcondition(verifier, solver):
    source = """function blocked() returns ()
requires true
ensures false
{
    assume false;
    assert false;
}
"""
    report = verifier.verify(source, solver)
    assert report.status == "proved"
    assert len(report.checks) == 1
    assert report.checks[0].result == Proved()


def test_dpll_arithmetic_returns_unknown(verifier):
    source = (EXAMPLES / "inc_ok.vfy").read_text(encoding="utf-8")
    report = verifier.verify(source, "dpll")
    assert report.status == "unknown"
    assert isinstance(report.checks[0].result, Unknown)
    assert report.checks[0].result.reason


def test_http_preserves_exact_rational_integer_and_boolean_model(client):
    source = """function exact(q: rat, n: int, ok: bool) returns ()
requires q == -2 / 3 and n == 7 and ok
ensures false
{ skip; }
"""
    response = client.post("/api/verify", json={"source": source})
    assert response.status_code == 200
    check, = response.json()["checks"]
    assert check["result"] == {"status": "failed", "model": {"q": "-2/3", "n": 7, "ok": True}}
    assert type(check["result"]["model"]["ok"]) is bool


def test_euclidean_division_and_short_circuit_guard(verifier):
    source = """function arithmetic(d: int) returns (q: int, remainder: int)
requires d == 0 or d == -3
ensures q == 3 and remainder == 2
{
    assert d == 0 or -7 div d == 3;
    q := -7 div -3;
    remainder := -7 % -3;
}
"""
    report = verifier.verify(source)
    assert report.status == "proved"
    assert report.checks[0].result == Proved()


@pytest.mark.parametrize(
    "condition",
    ("x == " + "1" * 4301, " and ".join(["x == x"] * 1300)),
    ids=("oversized-integer-literal", "deep-boolean-chain"),
)
def test_http_reports_excessive_source_as_a_diagnostic(client, condition):
    source = f"function bounded(x: int) returns ()\nrequires true\nensures {condition}\n{{ skip; }}"
    response = client.post("/api/verify", json={"source": source})
    assert response.status_code == 422
    diagnostic = response.json()["detail"]
    assert diagnostic["line"] == 3
    assert diagnostic["column"] > 0
    assert diagnostic["message"]
