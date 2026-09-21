import os

import pytest


@pytest.fixture(
    scope="session",
    autouse=True,
)
def configure_test_auth_tokens():
    """
    Provide deterministic test authentication
    without using private .env values.
    """

    previous_admin_token = os.environ.get(
        "AUTH_ADMIN_TOKEN"
    )

    previous_viewer_token = os.environ.get(
        "AUTH_VIEWER_TOKEN"
    )

    os.environ[
        "AUTH_ADMIN_TOKEN"
    ] = "admin-local-test-token"

    os.environ[
        "AUTH_VIEWER_TOKEN"
    ] = "viewer-local-test-token"

    yield

    if previous_admin_token is None:
        os.environ.pop(
            "AUTH_ADMIN_TOKEN",
            None,
        )
    else:
        os.environ[
            "AUTH_ADMIN_TOKEN"
        ] = previous_admin_token

    if previous_viewer_token is None:
        os.environ.pop(
            "AUTH_VIEWER_TOKEN",
            None,
        )
    else:
        os.environ[
            "AUTH_VIEWER_TOKEN"
        ] = previous_viewer_token
