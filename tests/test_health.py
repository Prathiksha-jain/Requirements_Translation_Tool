import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client():
    settings = Settings(
        _env_file=None,
        app_name="IAST Requirements Translator",
        app_env="test",
        debug=False,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_health_returns_http_200(client):
    assert client.get("/health").status_code == 200


def test_health_status_is_ok(client):
    assert client.get("/health").json()["status"] == "ok"


def test_health_application_name(client):
    assert client.get("/health").json()["application"] == "IAST Requirements Translator"


def test_home_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "IAST Requirements Translator" in response.text
    assert "Local Engineering Translation &amp; Review" in response.text
