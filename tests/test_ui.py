import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from verifier.ui import install_ui


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_browser_page_serves_editor_and_script():
    """Проверяет выдачу редактора и подключение клиентского сценария.

    Без аргументов. Возвращает None.
    """
    app = FastAPI()
    install_ui(app)
    client = TestClient(app)

    page = client.get("/")
    script = client.get("/static/verifier/editor.js")
    stylesheet = client.get("/static/verifier/editor.css")

    assert page.status_code == 200
    assert '<html lang="ru">' in page.text
    assert '<textarea id="source"' in page.text
    assert '<select id="solver"' in page.text
    assert 'id="control-run" aria-labelledby="control-run-title" hidden' in page.text
    assert script.status_code == 200
    assert 'fetch("./api/verify"' in script.text
    assert stylesheet.status_code == 200


def test_lists_project_examples_with_solver_and_source():
    """Сверяет каталог редактора с файлами примеров и указанными для них решателями.

    Без аргументов. Возвращает None.
    """
    app = FastAPI()
    install_ui(app)
    cases = json.loads((EXAMPLES / "cases.json").read_text(encoding="utf-8"))

    response = TestClient(app).get("/api/examples")

    assert response.status_code == 200
    examples = response.json()
    assert [(item["file"], item["solver"]) for item in examples] == [
        (case["file"], case["solver"]) for case in cases
    ]
    assert examples
    for example, case in zip(examples, cases):
        assert example["title"] == case.get("title", case["file"])
        assert example["source"] == (EXAMPLES / case["file"]).read_text(encoding="utf-8")
        assert example["expected"] == case["expected"]
        for field in ("input", "output"):
            assert (field in example) == (field in case)
            assert example.get(field) == case.get(field)

    broken = next(item for item in examples if item["file"] == "gcd_bug.vfy")
    assert broken["expected"] == "failed"
    assert broken["input"] == {"a": 6, "b": 8}
    assert broken["output"] == {"g": 3}
