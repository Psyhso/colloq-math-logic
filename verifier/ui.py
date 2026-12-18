"""Веб-редактор и библиотека примеров."""

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .proof import ModelValue


STATIC = Path(__file__).with_name("static")
EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def install_ui(app: FastAPI) -> None:
    """Подключает статические файлы, страницу редактора и каталог программ.

    :param app: Приложение FastAPI, в котором регистрируются маршруты.
    :return: None. Изменяет таблицу маршрутов переданного приложения.
    """
    app.mount("/static/verifier", StaticFiles(directory=STATIC), name="verifier-static")

    @app.get("/", include_in_schema=False)
    def editor() -> FileResponse:
        """Отдаёт стартовую HTML-страницу по корневому адресу.

        Без аргументов.

        :return: Файловый ответ с HTML-страницей редактора.
        """
        return FileResponse(STATIC / "index.html", media_type="text/html")

    @app.get("/api/examples", include_in_schema=False)
    def examples() -> list[dict[str, str | dict[str, ModelValue]]]:
        """Загружает исходники и ожидаемые результаты примеров в порядке манифеста.

        Без аргументов.

        :return: Список описаний с исходником, решателем и доступными контрольными данными.
        """
        # Контрольный запуск берём из манифеста. Модель Z3 приходит отдельно из /api/verify.
        cases = json.loads((EXAMPLES / "cases.json").read_text(encoding="utf-8"))
        return [
            {
                "file": case["file"],
                "title": case.get("title", case["file"]),
                "solver": case["solver"],
                "expected": case["expected"],
                "source": (EXAMPLES / case["file"]).read_text(encoding="utf-8"),
                **{key: case[key] for key in ("input", "output") if key in case},
            }
            for case in cases
        ]
