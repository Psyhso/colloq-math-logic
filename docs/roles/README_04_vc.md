# 4. Генератор условий корректности

**Задача по ТЗ.** Преобразовать аннотированную функцию в отдельные утверждения, каждое из которых может проверить решатель.

**Что реализовано.** `ConditionGenerator.generate(program)` создаёт `entry` для всей функции. Для каждого цикла добавляет `preservation` («итерация сохраняет инвариант») и `exit` («при выходе выполняется условие продолжения»). Так, у программы с одним циклом обычно три проверки. Каждая получает ID, формулу и строку исходника.

**Где смотреть**

- `ConditionGenerator.generate()` и его внутренняя функция `pre_block()` обходят команды справа налево и учитывают вложенные циклы и ветвления. [verifier/vc.py](../../verifier/vc.py)
- `VerificationCondition` описывает результат, `VCKind` задаёт три вида проверок. [verifier/proof.py](../../verifier/proof.py)
- Примеры для разбора — у всех трёх функций (`gcd_bug`, `derivative_bug`, `simplify_bug`) по три условия корректности:
  - `gcd_bug` — проваливается `body/7/exit`. [gcd_bug.vfy](../../examples/gcd_bug.vfy)
  - `derivative_bug` — проваливается `preservation`. [derivative_bug.vfy](../../examples/derivative_bug.vfy)
  - `simplify_bug` — проваливается `exit`. [simplify_bug.vfy](../../examples/simplify_bug.vfy)

**Проверка из корня репозитория** — `uv run pytest -q tests/test_vc.py`.
