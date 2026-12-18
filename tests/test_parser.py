import unittest

from verifier.parser import ProgramParser
from verifier.syntax import Binary, Literal, Quantified, Sort, SourceError, Var

from .samples import EXAMPLES, inc_program


class ProgramParserTests(unittest.TestCase):
    """Проверки грамматики, типов, областей видимости и позиций ошибок парсера."""

    def setUp(self):
        """Создаёт отдельный парсер для каждого теста.

        Без аргументов.

        :return: None.
        """
        self.parser = ProgramParser()

    def parse_body(self, body, requires="true", ensures="true"):
        """Помещает проверяемые команды в функцию с готовым контрактом.

        :param body: Текст команд между фигурными скобками.
        :param requires: Предусловие функции, по умолчанию true.
        :param ensures: Постусловие функции, по умолчанию true.
        :return: Дерево Program для собранного исходника.
        """
        return self.parser.parse(
            "function f(x: int, p: poly) returns (r: rat) locals (i: int)\n"
            f"requires {requires}\nensures {ensures}\n{{\n{body}\n}}"
        )

    def test_example_programs(self):
        """Проверяет разбор программ из каталога примеров.

        Без аргументов. Возвращает None.
        """
        for path in EXAMPLES.glob("*.vfy"):
            with self.subTest(path=path.name):
                parsed = self.parser.parse(path.read_text(encoding="utf-8"))
                self.assertTrue(parsed.body)
                if path.name == "inc_ok.vfy":
                    self.assertEqual(parsed, inc_program())

    def test_comments_positions_and_arithmetic_precedence(self):
        """Проверяет координаты после пропуска комментариев и порядок арифметических операций.

        Без аргументов. Возвращает None.
        """
        program = self.parser.parse(
            "# start\r\nfunction f() returns (r: rat) // header\r\n"
            "requires true ensures true {\r\nr := 1 + 2 * 3 / 4;\r\n}"
        )
        self.assertEqual(program.line, 2)
        self.assertEqual(program.body[0].line, 4)
        self.assertEqual(
            program.body[0].value,
            Binary("+", Literal(1), Binary("/", Binary("*", Literal(2), Literal(3)), Literal(4))),
        )

    def test_implication_associativity_and_equality_alias(self):
        """Проверяет правую ассоциативность импликации и эквивалентность двух записей равенства.

        Без аргументов. Возвращает None.
        """
        program = self.parse_body("r := 0;", requires="true -> x = 0 -> false")
        self.assertEqual(
            program.requires,
            Binary("->", Literal(True), Binary("->", Binary("==", Var("x"), Literal(0)), Literal(False))),
        )

    def test_builtins_and_coercion(self):
        """Проверяет встроенные операции и допустимое расширение целого аргумента до rat.

        Без аргументов. Возвращает None.
        """
        self.parse_body(
            "i := len(p); r := coeff(set_coeff(zero_poly(i + 1), i, x), i);",
            ensures="r == x",
        )

    def test_quantifiers_shadow_lexically(self):
        """Проверяет, что имя под квантором затеняет внешнее только в теле формулы.

        Без аргументов. Возвращает None.
        """
        program = self.parse_body(
            "r := x;", requires="(forall x: bool. exists i: rat. x -> i == 1) and x > 0",
        )
        quantified = program.requires.left
        self.assertIsInstance(quantified, Quantified)
        self.assertEqual(quantified.variable.sort, Sort.BOOL)
        self.assertEqual(quantified.body.variable.sort, Sort.RAT)
        self.assertEqual(program.requires.right.left, Var("x"))

    def test_initialization_branch_intersection_and_loop_entry(self):
        """Проверяет гарантированность присваиваний после ветвления и при нуле итераций.

        Без аргументов. Возвращает None.
        """
        self.parse_body(
            "if x > 0 { i := 1; } else { i := 0; }\n"
            "while i > 0 invariant i >= 0 { i := i - 1; }\n"
            "r := i;"
        )
        for body in (
            "if x > 0 { i := 1; } else { skip; } r := i;",
            "while x > 0 invariant true { i := 1; } r := i;",
            "while x > 0 invariant i >= 0 { i := 1; } r := 0;",
            "while x > 0 invariant true { r := 1; }",
        ):
            with self.subTest(body=body), self.assertRaisesRegex(SourceError, "initialized"):
                self.parse_body(body)

    def test_invalid_at_source_location(self):
        """Сверяет позицию ошибки с местом нарушения в исходной программе.

        Без аргументов. Возвращает None.
        """
        with self.assertRaises(SourceError) as diagnostic:
            self.parse_body("  r := true;")
        self.assertEqual((diagnostic.exception.line, diagnostic.exception.column), (5, 3))

    def test_rejects_invalid_types_and_visibility(self):
        """Проверяет отклонение недоступных имён и несовместимых типов.

        Без аргументов. Возвращает None.
        """
        cases = (
            ("x := 1; r := 0;", "read-only"),
            ("r := true;", "cannot assign"),
            ("r := len(1);", "expects poly"),
            ("r := coeff(p);", "expects 2 argument"),
            ("r := coeff(p, 1 / 2);", "expects int"),
            ("r := x div (1 / 2);", "does not accept"),
            ("r := x; assert 1 < x < 3;", "chained comparisons"),
            ("r := x; assert (forall p: poly. true);", "quantifier variable"),
            ("r := x; if forall b: bool. b { skip; } else { skip; }", "specifications"),
        )
        for body, error in cases:
            with self.subTest(body=body), self.assertRaisesRegex(SourceError, error):
                self.parse_body(body)
        with self.assertRaisesRegex(SourceError, "unavailable"):
            self.parse_body("r := 0;", requires="r == 0")
        with self.assertRaisesRegex(SourceError, "unavailable"):
            self.parse_body("i := 0; r := 0;", ensures="i == 0")

    def test_integer_literal_digit_limit(self):
        """Проверяет границу допустимого числа цифр целой константы.

        Без аргументов. Возвращает None.
        """
        digits = "9" * 1024
        value = self.parse_body(f"r := {digits};").body[0].value.value
        self.assertEqual(value, 10 ** 1024 - 1)
        with self.assertRaisesRegex(SourceError, "1024 decimal digits") as diagnostic:
            self.parse_body(f"r := {digits}9;")
        self.assertEqual((diagnostic.exception.line, diagnostic.exception.column), (5, 6))

    def test_expression_depth_limit(self):
        """Проверяет предел глубины выражения для разных способов вложения.

        Без аргументов. Возвращает None.
        """
        self.parse_body("r := " + " + ".join(["1"] * 129) + ";")
        self.parse_body("r := " + "(" * 128 + "1" + ")" * 128 + ";")
        for expression in (
            " + ".join(["1"] * 130),
            "(" * 129 + "1" + ")" * 129,
            "-" * 129 + "1",
        ):
            with self.subTest(expression=expression), self.assertRaisesRegex(
                SourceError, "expression nesting exceeds 128 levels",
            ) as diagnostic:
                self.parse_body(f"r := {expression};")
            self.assertEqual(diagnostic.exception.line, 5)
            self.assertGreater(diagnostic.exception.column, 6)

    def test_command_block_depth_limit(self):
        """Проверяет ограничение глубины вложенных блоков команд.

        Без аргументов. Возвращает None.
        """
        prefix = "if true {\n"
        self.parse_body("r := 0;\n" + prefix * 128 + "skip;\n" + "}\n" * 128)
        with self.assertRaisesRegex(SourceError, "block nesting exceeds 128 levels") as diagnostic:
            self.parse_body("r := 0;\n" + prefix * 129 + "skip;\n" + "}\n" * 129)
        self.assertEqual((diagnostic.exception.line, diagnostic.exception.column), (134, 9))
