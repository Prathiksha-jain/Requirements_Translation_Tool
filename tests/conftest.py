"""Offline fixtures; allow loopback for Windows event-loop socket pairs."""
import socket
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture(autouse=True)
def prohibit_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("Tests must not open network connections.")
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def local_connect(sock: socket.socket, address: Any) -> None:
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            blocked()
        original_connect(sock, address)

    def local_connect_ex(sock: socket.socket, address: Any) -> int:
        if not isinstance(address, tuple) or address[0] not in ("127.0.0.1", "::1"):
            blocked()
        return original_connect_ex(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", local_connect_ex)
    monkeypatch.setattr(socket, "create_connection", blocked)


@pytest.fixture
def payload() -> dict[str, Any]:
    return {
        "unit_id": "TEST-001",
        "source_text": "The ECU shall activate the warning lamp.",
        "source_language": "en",
        "target_language": "ja",
        "source_reference": {"source_type": "text"},
    }


@pytest.fixture
def api_client() -> Iterator[TestClient]:
    settings = Settings(_env_file=None, app_name="IAST Requirements Translator",
                        app_env="test", debug=False)
    with TestClient(create_app(settings)) as client:
        yield client
