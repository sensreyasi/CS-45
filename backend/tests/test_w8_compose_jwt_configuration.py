import re
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = PROJECT_ROOT / "docker-compose.yml"


def _backend_service_block() -> str:
    compose_text = COMPOSE_FILE.read_text(
        encoding="utf-8"
    )

    match = re.search(
        r"(?ms)^  backend:\n"
        r"(?P<body>.*?)"
        r"(?=^  [a-zA-Z0-9_-]+:\n|\Z)",
        compose_text,
    )

    assert match is not None

    return match.group("body")


@pytest.mark.parametrize(
    ("variable", "mapping"),
    [
        (
            "AUTH_JWT_SECRET",
            "AUTH_JWT_SECRET: ${AUTH_JWT_SECRET:-}",
        ),
        (
            "AUTH_JWT_ISSUER",
            "AUTH_JWT_ISSUER: ${AUTH_JWT_ISSUER:-}",
        ),
        (
            "AUTH_JWT_AUDIENCE",
            "AUTH_JWT_AUDIENCE: ${AUTH_JWT_AUDIENCE:-}",
        ),
    ],
)
def test_backend_receives_jwt_configuration(
    variable: str,
    mapping: str,
):
    backend_service = _backend_service_block()

    assert mapping in backend_service, (
        f"{variable} must be forwarded to the backend container"
    )
