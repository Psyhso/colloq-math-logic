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
    source: str
    solver: Literal["z3", "dpll"] = "z3"


class CheckResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: VCKind
    line: int
    formula: str
    result: Annotated[Proved | Failed | Unknown, Field(discriminator="status")]


class VerifyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    program: str
    status: Status
    checks: tuple[CheckResponse, ...]


class SourceDiagnostic(BaseModel):
    message: str
    line: int
    column: int


class RequestValidationIssue(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: str
    loc: list[str | int]
    msg: str


Detail = TypeVar("Detail")


class ErrorResponse(BaseModel, Generic[Detail]):
    detail: Detail


def create_app(verifier: Verifier | None = None) -> FastAPI:
    app = FastAPI(title="Program Verifier")

    @app.post(
        "/api/verify",
        response_model=VerifyResponse,
        responses={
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
