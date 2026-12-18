"""HTTP-интерфейс верификатора и форматы запросов и ответов."""

from typing import Annotated, Generic, Literal, TypeVar

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from .app import build_verifier
from .proof import Failed, Proved, Unknown, VCKind
from .service import Report, SolverUnavailable, Status, Verifier
from .syntax import SourceError
from .ui import install_ui


class VerifyRequest(BaseModel):
    """Исходный текст программы и имя решателя для одной проверки.

    - source — программа на языке верификатора.
    - solver — имя решателя, z3 по умолчанию или dpll.
    """

    source: str
    solver: Literal["z3", "dpll"] = "z3"


class CheckResponse(BaseModel):
    """Условие верификации с координатой в программе, формулой и результатом.

    - id — идентификатор условия в дереве программы.
    - kind — назначение проверки — вход, сохранение инварианта или выход.
    - line — номер строки в исходной программе с единицы.
    - formula — текстовое представление формулы.
    - result — вариант ответа, определяемый полем status.
    """

    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: VCKind
    line: int
    formula: str
    # По status выбирается схема результата с моделью, причиной unknown или одним статусом.
    result: Annotated[Proved | Failed | Unknown, Field(discriminator="status")]


class VerifyResponse(BaseModel):
    """Ответ с общим статусом программы и подробностями каждой проверки.

    - program — имя проверенной функции.
    - status — итоговый статус проверки.
    - checks — все условия с результатами в порядке отчёта.
    """

    model_config = ConfigDict(from_attributes=True)

    program: str
    status: Status
    checks: tuple[CheckResponse, ...]


class SourceDiagnostic(BaseModel):
    """Ошибка в тексте программы с номером строки и столбца для редактора.

    - message — текст диагностики.
    - line — строка ошибки с единицы.
    - column — столбец ошибки с единицы.
    """

    message: str
    line: int
    column: int


class RequestValidationIssue(BaseModel):
    """Описание ошибки в поле HTTP-запроса с путём до этого поля.

    - type — код нарушения схемы запроса.
    - loc — путь из имён полей и индексов.
    - msg — описание нарушения.
    """

    model_config = ConfigDict(extra="allow")

    type: str
    loc: list[str | int]
    msg: str


Detail = TypeVar("Detail")


class ErrorResponse(BaseModel, Generic[Detail]):
    """Оболочка HTTP-ошибки с типом поля detail, заданным для конкретного ответа.

    - detail — текст ошибки, диагностика исходника либо список ошибок запроса.
    """

    detail: Detail


def create_app(verifier: Verifier | None = None) -> FastAPI:
    """Создаёт приложение с редактором и схемой API даже без подключённого верификатора.

    :param verifier: Сервис проверки или None для работы только со схемой и интерфейсом.
    :return: Настроенный экземпляр FastAPI с маршрутами API и редактора.
    """
    app = FastAPI(title="Program Verifier")

    @app.post(
        "/api/verify",
        response_model=VerifyResponse,
        responses={
            # Код 422 объединяет два источника ошибок — структуру запроса и текст программы.
            422: {
                "model": ErrorResponse[SourceDiagnostic | list[RequestValidationIssue]],
                "description": "Invalid source program or request body",
            },
            503: {
                "model": ErrorResponse[str],
                "description": "Verifier or selected solver is not available",
            },
        },
    )
    def verify(request: VerifyRequest) -> Report:
        """Проверяет программу и возвращает отчёт по всем условиям верификации.

        Параметр request содержит исходный текст и имя решателя.
        Возвращает отчёт по схеме VerifyResponse. Ошибки исходного текста дают HTTP 422,
        недоступность верификатора или решателя — HTTP 503.
        """
        if verifier is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Verifier is not configured",
            )

        try:
            return verifier.verify(request.source, request.solver)
        except SourceError as error:
            # Ошибка разбора даёт HTTP 422. Контрмодель входит в обычный отчёт с HTTP 200.
            diagnostic = SourceDiagnostic(
                message=error.message,
                line=error.line,
                column=error.column,
            )
            raise HTTPException(
                status_code=422,
                detail=diagnostic.model_dump(),
            ) from error
        except SolverUnavailable as error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(error),
            ) from error

    install_ui(app)
    return app


app = create_app(build_verifier())
