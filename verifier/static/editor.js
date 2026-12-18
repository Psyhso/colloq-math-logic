const form = document.querySelector("#verify");
const examples = document.querySelector("#examples");
const exampleStatus = document.querySelector("#example-status");
const solver = document.querySelector("#solver");
const source = document.querySelector("#source");
const submit = document.querySelector("#submit");
const status = document.querySelector("#status");
const checks = document.querySelector("#checks");
const controlRun = document.querySelector("#control-run");
const controlRunVerdict = document.querySelector("#control-run-verdict");
const controlRunInput = document.querySelector("#control-run-input");
const controlRunOutput = document.querySelector("#control-run-output");

const statusLabels = {
  proved: "Доказано",
  failed: "Найден контрпример",
  unknown: "Результат неизвестен",
};

const kindLabels = {
  entry: "Условие на входе",
  preservation: "Сохранение инварианта",
  exit: "Условие при выходе из цикла",
};

/**
 * Создаёт элемент и вставляет текст программы как обычный текст, без интерпретации HTML.
 * @param {string} tag Имя HTML-элемента.
 * @param {string} text Текстовое содержимое.
 * @param {string} [className] CSS-класс элемента.
 * @returns {HTMLElement} Новый элемент без привязки к документу.
 */
function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

/**
 * Создаёт кнопку перехода к строке или к точной позиции ошибки в редакторе.
 * @param {string} program Текст на момент отправки запроса.
 * @param {number} line Строка с единицы.
 * @param {number} [column] Начальный столбец выделения с единицы.
 * @returns {HTMLButtonElement} Кнопка перехода к фрагменту программы.
 */
function sourceLocation(program, line, column) {
  const lines = program.split("\n");
  const label = column ? `Строка ${line}, столбец ${column}` : `Строка ${line}`;
  const location = element("button", label);
  location.type = "button";
  /** Выделяет фрагмент, пока текст совпадает с проверенной версией. @returns {void} */
  location.addEventListener("click", () => {
    if (source.value !== program) return;
    // К смещению offset прибавляем длину очередной строки item и символ перевода строки.
    const start = lines.slice(0, line - 1).reduce((offset, item) => offset + item.length + 1, 0);
    source.focus();
    source.setSelectionRange(start + (column ? column - 1 : 0), start + lines[line - 1].length);
  });
  return location;
}

/**
 * Форматирует скаляры и коэффициенты для контрмодели и контрольного запуска.
 * @param {boolean|number|string|string[]} value Значение из модели или контрольного запуска.
 * @returns {string} Значение в текстовом виде с сохранением точной записи дробей.
 */
function modelValue(value) {
  if (typeof value === "boolean") return value ? "true" : "false";
  if (Array.isArray(value)) return `[${value.join(", ")}]`;
  return String(value);
}

/**
 * Показывает контрольные данные из манифеста только для неизменённого примера.
 * @param {Object} [program] Пример из каталога. Без него панель скрывается.
 * @returns {void} Обновляет панель контрольного запуска.
 */
function showControlRun(program) {
  controlRun.hidden = true;
  if (!program?.input || !program.output || source.value !== program.source) return;
  /**
   * Форматирует набор значений для текстовых полей контрольного запуска.
   * @param {Object} bindings Значения переменных по именам.
   * @returns {string} По одной паре «имя = значение» на строку.
   */
  const display = (bindings) => Object.entries(bindings)
    .map(([name, value]) => `${name} = ${modelValue(value)}`)
    .join("\n");
  controlRunInput.textContent = display(program.input);
  controlRunOutput.textContent = display(program.output);
  controlRunVerdict.textContent = program.expected === "failed"
    ? "На этих данных постусловие нарушено."
    : "На этих данных постусловие выполнено.";
  controlRun.hidden = false;
}

/**
 * Выводит контрмодель с пояснением, в какой точке программы заданы значения.
 * @param {HTMLElement} parent Контейнер результата проверки.
 * @param {string} kind Вид условия верификации.
 * @param {Object} model Значения свободных переменных по именам.
 * @returns {void} Добавляет описание состояния и доступные значения в контейнер.
 */
function renderModel(parent, kind, model) {
  const titles = {
    entry: "Значения на входе в функцию",
    preservation: "Состояние в начале итерации",
    exit: "Состояние при выходе из цикла",
  };
  parent.append(element("h4", titles[kind] ?? "Значения переменных"));
  if (kind !== "entry") {
    parent.append(element("p", "Эти значения удовлетворяют предпосылкам условия цикла. Достижимость состояния из входных данных не проверялась."));
  }
  const bindings = Object.entries(model);
  if (bindings.length === 0) {
    parent.append(element("p", "Для контрпримера значения переменных не требуются."));
    return;
  }
  // Массив в модели однозначно обозначает коэффициенты многочлена.
  if (bindings.some(([, value]) => Array.isArray(value))) {
    parent.append(element("p", "Коэффициенты многочлена перечислены от младшей степени к старшей."));
  }
  const table = element("table", "");
  const head = table.createTHead().insertRow();
  for (const label of ["Переменная", "Значение"]) {
    const header = element("th", label);
    header.scope = "col";
    head.append(header);
  }
  const body = table.createTBody();
  for (const [name, value] of bindings) {
    const row = body.insertRow();
    row.insertCell().append(element("code", name));
    row.insertCell().append(element("code", modelValue(value)));
  }
  parent.append(table);
}

/**
 * Собирает карточку условия с исходной строкой, формулой и ответом решателя.
 * @param {Object} check Условие с результатом решателя из отчёта API.
 * @param {string} program Исходный текст, к которому относится проверка.
 * @returns {HTMLElement} Карточка для вставки в список результатов.
 */
function renderCheck(check, program) {
  const {id, kind, line, formula, result} = check;
  const article = element("article", "");
  const title = kindLabels[kind] ?? kind;
  article.append(
    element("h3", `${title} · ${id}`),
    element("p", statusLabels[result.status] ?? result.status, result.status),
  );
  const lineText = program.split("\n")[line - 1];
  if (lineText === undefined) {
    article.append(element("p", `Строка ${line}`));
  } else {
    article.append(sourceLocation(program, line), element("pre", lineText));
  }
  article.append(element("h4", "Формула"), element("pre", formula));
  if (result.status === "failed") renderModel(article, kind, result.model);
  if (result.status === "unknown") article.append(element("p", result.reason));
  return article;
}

/**
 * Показывает сообщение сервера и добавляет переход к ошибке при наличии координат.
 * @param {Object|string|null} detail Поле detail из ответа API или null при сбое запроса.
 * @param {string} program Текст отправленной программы.
 * @returns {void} Обновляет статус и при наличии координат добавляет кнопку перехода.
 */
function showError(detail, program) {
  status.className = "failed";
  if (detail?.message && program.split("\n")[detail.line - 1] !== undefined) {
    status.textContent = detail.message;
    checks.append(sourceLocation(program, detail.line, detail.column));
  } else {
    status.textContent = typeof detail === "string" ? detail : "Не удалось выполнить проверку.";
  }
}

/**
 * Блокирует правку программы на время проверки и выводит отчёт или ошибку.
 * @param {SubmitEvent} event Событие отправки формы редактора.
 * @returns {Promise<void>} Завершается после восстановления доступности полей.
 */
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const program = source.value;
  const selectedSolver = solver.value;
  submit.disabled = true;
  source.readOnly = true;
  examples.disabled = true;
  solver.disabled = true;
  checks.replaceChildren();
  status.className = "";
  status.textContent = "Выполняется проверка…";
  try {
    const response = await fetch("./api/verify", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({source: program, solver: selectedSolver}),
    });
    const report = JSON.parse(await response.text(), (_key, value, context) => {
      // Возвращаем value без изменений, кроме больших целых. Для них берём исходную
      // запись из context.source, если браузер передал контекст разбора JSON.
      if (typeof value === "number" && !Number.isSafeInteger(value)) {
        return context?.source ?? value;
      }
      return value;
    });
    if (!response.ok) {
      showError(report.detail, program);
      return;
    }
    status.textContent = `${report.program} · ${selectedSolver.toUpperCase()} · ${statusLabels[report.status] ?? report.status}`;
    status.className = report.status;
    checks.append(...report.checks.map((check) => renderCheck(check, program)));
  } catch {
    showError(null, program);
  } finally {
    submit.disabled = false;
    source.readOnly = false;
    examples.disabled = examples.options.length === 1;
    solver.disabled = false;
  }
});

/** Сбрасывает отчёт и привязку к примеру после правки исходника. @returns {void} */
source.addEventListener("input", () => {
  examples.value = "";
  showControlRun();
  checks.replaceChildren();
  status.className = "";
  status.textContent = "Программа изменена. Запустите проверку.";
});

/**
 * Заполняет список примеров с сервера, оставляя редактор доступным при ошибке загрузки.
 * @returns {Promise<void>} Завершается после обновления списка или вывода ошибки.
 */
async function loadExamples() {
  try {
    const response = await fetch("./api/examples");
    if (!response.ok) throw new Error();
    const programs = await response.json();
    for (const [index, program] of programs.entries()) {
      const option = element("option", `${program.title} · ${program.solver.toUpperCase()}`);
      option.value = String(index);
      examples.append(option);
    }
    examples.disabled = submit.disabled || programs.length === 0;
    /** Загружает выбранный пример и его решатель, очищает прошлый отчёт. @returns {void} */
    examples.addEventListener("change", () => {
      const program = programs[examples.value];
      if (!program) {
        showControlRun();
        return;
      }
      source.value = program.source;
      solver.value = program.solver;
      showControlRun(program);
      checks.replaceChildren();
      status.className = "";
      status.textContent = "Пример загружен. Чтобы проверить его, нажмите «Проверить».";
    });
  } catch {
    exampleStatus.textContent = "Не удалось загрузить список примеров.";
    exampleStatus.hidden = false;
  }
}

loadExamples();
