"""Независимая проверка пропозициональных формул методом DPLL."""

from __future__ import annotations

from .proof import Failed, Proved, SolverResult, Unknown, VerificationCondition
from .syntax import Binary, Call, Expr, Literal, Quantified, Sort, Unary, Var

# В КНФ каждый дизъюнкт состоит из литералов. Номер i обозначает переменную, −i — её отрицание.
Clause = tuple[int, ...]
CNF = tuple[Clause, ...]


class _Unsupported(ValueError):
    pass


class _SearchLimit(RuntimeError):
    pass


class _Tseitin:
    """Строит КНФ по Цейтину, связывая каждую бинарную подформулу с новой переменной."""

    def __init__(self, vc: VerificationCondition) -> None:
        self.sorts = {symbol.name: symbol.sort for symbol in vc.symbols}
        self.variables: dict[str, int] = {}
        self.clauses: list[Clause] = []
        self.next_variable = 1

    def _fresh(self) -> int:
        variable = self.next_variable
        self.next_variable += 1
        return variable

    def _add(self, *literals: int) -> None:
        # Дизъюнкт с парой i и −i всегда истинен, его можно пропустить.
        unique = dict.fromkeys(literals)
        if all(-literal not in unique for literal in unique):
            self.clauses.append(tuple(unique))

    def _binary(self, operator: str, left: int, right: int) -> int:
        result = self._fresh()
        if operator == "->":
            operator, left = "or", -left
        if operator == "and":
            # Первые два дизъюнкта задают result → (left ∧ right), третий — обратную импликацию.
            self._add(-result, left)
            self._add(-result, right)
            self._add(result, -left, -right)
        elif operator == "or":
            self._add(result, -left)
            self._add(result, -right)
            self._add(-result, left, right)
        else:
            # Для == кодируем эквивалентность, для != отрицаем её литерал.
            self._add(-result, -left, right)
            self._add(-result, left, -right)
            self._add(result, -left, -right)
            self._add(result, left, right)
            if operator == "!=":
                return -result
        return result

    def encode_negation(self, formula: Expr) -> CNF:
        """Строит КНФ, равновыполнимую с отрицанием формулы."""
        encoded: dict[int, int] = {}
        pending = [(formula, False)]
        while pending:
            node, children_encoded = pending.pop()
            key = id(node)
            if key in encoded:
                continue
            match node:
                case Var(name):
                    if name not in self.sorts:
                        raise _Unsupported(f"undeclared variable {name!r}")
                    if self.sorts[name] != Sort.BOOL:
                        raise _Unsupported(f"variable {name!r} has sort {self.sorts[name]}")
                    if name not in self.variables:
                        self.variables[name] = self._fresh()
                    encoded[key] = self.variables[name]
                case Literal(value) if node.sort == Sort.BOOL:
                    variable = self._fresh()
                    self._add(variable if value else -variable)
                    encoded[key] = variable
                case Literal():
                    raise _Unsupported(f"{node.sort} literal")
                case Unary("not", operand):
                    if children_encoded:
                        encoded[key] = -encoded[id(operand)]
                    else:
                        pending.extend(((node, True), (operand, False)))
                case Binary(operator, left, right) if operator in ("and", "or", "->", "==", "!="):
                    if children_encoded:
                        encoded[key] = self._binary(operator, encoded[id(left)], encoded[id(right)])
                    else:
                        pending.extend(((node, True), (right, False), (left, False)))
                case Unary(operator, _) | Binary(operator, _, _):
                    raise _Unsupported(f"operator {operator!r}")
                case Quantified(kind, _, _):
                    raise _Unsupported(f"quantifier {kind!r}")
                case Call(name, _):
                    raise _Unsupported(f"builtin {name!r}")
        self._add(-encoded[id(formula)])
        return tuple(self.clauses)


def _assign(clauses: CNF, literal: int) -> CNF:
    """Удаляет истинные дизъюнкты и вычёркивает из остальных отрицание выбранного литерала."""
    return tuple(
        tuple(term for term in clause if term != -literal) if -literal in clause else clause
        for clause in clauses
        if literal not in clause
    )


def _dpll(clauses: CNF, clause_budget: int) -> dict[int, bool] | None:
    """Возвращает частичную модель КНФ (SAT) или None, если все ветви дали конфликт (UNSAT)."""
    model: dict[int, bool] = {}
    alternatives: list[tuple[CNF, dict[int, bool], int]] = []
    while clauses:
        # Лимит учитывает размер КНФ на каждом шаге поиска.
        clause_budget -= len(clauses)
        if clause_budget < 0:
            raise _SearchLimit
        shortest = min(clauses, key=len)
        if not shortest:
            # Пустой дизъюнкт означает конфликт. Возвращаемся к последней развилке.
            if not alternatives:
                return None
            clauses, model, literal = alternatives.pop()
        else:
            # В единичном дизъюнкте выбор вынужден. Для более длинного сохраняем вторую ветвь.
            literal = shortest[0]
            if len(shortest) > 1:
                alternatives.append((clauses, model.copy(), -literal))
        model[abs(literal)] = literal > 0
        clauses = _assign(clauses, literal)
    return model


class DPLLSolver:
    """Ищет модель отрицания условия. Если её нет, условие доказано."""

    def check(self, vc: VerificationCondition) -> SolverResult:
        encoder = _Tseitin(vc)
        try:
            clauses = encoder.encode_negation(vc.formula)
            model = _dpll(clauses, clause_budget=2_000_000)
        except _Unsupported as error:
            return Unknown(f"DPLL supports quantifier-free Boolean formulas only: {error}")
        except _SearchLimit:
            return Unknown("DPLL search limit exceeded")
        if model is None:
            return Proved()
        # Выводим только исходные переменные. Пропуски в частичной модели заполняем False.
        return Failed({name: model.get(variable, False) for name, variable in encoder.variables.items()})
