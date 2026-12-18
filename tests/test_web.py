import json
from unittest.mock import Mock

from fastapi.testclient import TestClient

from verifier.proof import Failed, Proved, Solver, Unknown, VCGenerator, VCKind
from verifier.service import Check, Report, SolverUnavailable, Status, Verifier
from verifier.syntax import Parser, SourceError
from verifier.web import create_app

from .samples import EXAMPLES, inc_entry, inc_program


def test_inc_example_through_http_and_verifier():
    """Сравнивает HTTP-ответ на ошибочную версию inc с эталонным JSON.

    Без аргументов. Возвращает None.
    """
    parser, generator, solver = Mock(spec=Parser), Mock(spec=VCGenerator), Mock(spec=Solver)
    parser.parse.return_value = inc_program(broken=True)
    generator.generate.return_value = (inc_entry(broken=True),)
    solver.check.return_value = Failed({"x": 0})
    app = create_app(Verifier(parser, generator, {"z3": solver}))
    source = (EXAMPLES / "inc_bug.vfy").read_text(encoding="utf-8")

    response = TestClient(app).post("/api/verify", json={"source": source})
    expected = json.loads((EXAMPLES / "inc_bug.response.json").read_text(encoding="utf-8"))
    assert response.status_code == 200
    assert response.json() == expected


def test_web_returns_exact_model_values_and_all_three_result_shapes():
    """Проверяет сериализацию трёх видов результата и точность значений контрмодели.

    Без аргументов. Возвращает None.
    """
    service = Mock(spec=Verifier)
    model = {"flag": True, "x": 1, "q": "1/2", "p": ["0/1", "-3/2"]}
    service.verify.return_value = Report("sample", Status.FAILED, (
        Check("entry", VCKind.ENTRY, 1, "true", Proved()),
        Check("body/1/preservation", VCKind.PRESERVATION, 5, "I", Unknown("timeout")),
        Check("body/1/exit", VCKind.EXIT, 5, "Q", Failed(model)),
    ))
    source = (EXAMPLES / "inc_ok.vfy").read_text(encoding="utf-8")

    response = TestClient(create_app(service)).post("/api/verify", json={"source": source})

    service.verify.assert_called_once_with(source, "z3")
    assert response.status_code == 200
    body = response.json()
    assert (body["program"], body["status"]) == ("sample", "failed")
    results = [check["result"] for check in body["checks"]]
    assert results == [
        {"status": "proved"},
        {"status": "unknown", "reason": "timeout"},
        {"status": "failed", "model": model},
    ]
    assert results[2]["model"]["flag"] is True
    assert type(results[2]["model"]["x"]) is int


def test_source_error_has_position():
    """Проверяет передачу позиции синтаксической ошибки в теле ответа 422.

    Без аргументов. Возвращает None.
    """
    service = Mock(spec=Verifier)
    service.verify.side_effect = SourceError("expected a function", 2, 4)
    response = TestClient(create_app(service)).post("/api/verify", json={"source": "\n   broken"})

    assert response.status_code == 422
    assert response.json()["detail"] == {"message": "expected a function", "line": 2, "column": 4}


def test_contract_is_available_before_implementations():
    """Проверяет доступность схемы OpenAPI и коды ошибок без подключённого верификатора.

    Без аргументов. Возвращает None.
    """
    client = TestClient(create_app())
    assert client.get("/docs").status_code == 200
    operation = client.get("/openapi.json").json()["paths"]["/api/verify"]["post"]
    assert {"200", "422", "503"} <= operation["responses"].keys()
    assert client.post("/api/verify", json={"source": "sample"}).status_code == 503
    assert client.post("/api/verify", json={"source": "sample", "solver": "typo"}).status_code == 422


def test_request_for_a_solver_that_is_not_connected():
    """Ожидает HTTP 503 и имя запрошенного решателя, если он не подключён.

    Без аргументов. Возвращает None.
    """
    service = Mock(spec=Verifier)
    service.verify.side_effect = SolverUnavailable("Solver 'dpll' is not configured")
    response = TestClient(create_app(service)).post(
        "/api/verify", json={"source": "sample", "solver": "dpll"}
    )
    assert response.status_code == 503
    assert "dpll" in response.json()["detail"]
