from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.services.google_oauth_service import (
    GoogleReconnectRequired,
    get_user_google_connection,
)


def test_connected_user_gets_own_google_connection():
    db = MagicMock()

    account = SimpleNamespace(
        id=1,
        username="alice",
        is_active=True,
    )

    connection = SimpleNamespace(
        id=10,
        user_account_id=1,
        is_active=True,
    )

    db.query.return_value.filter.return_value.first.side_effect = [
        account,
        connection,
    ]

    resolved = get_user_google_connection(
        database_session=db,
        subject="alice",
    )

    assert resolved is connection
    assert resolved.user_account_id == account.id


def test_disconnected_user_requires_reconnect():
    db = MagicMock()

    account = SimpleNamespace(
        id=2,
        username="bob",
        is_active=True,
    )

    db.query.return_value.filter.return_value.first.side_effect = [
        account,
        None,
    ]

    with pytest.raises(GoogleReconnectRequired):
        get_user_google_connection(
            database_session=db,
            subject="bob",
        )


def test_user_cannot_use_another_users_google_connection():
    db = MagicMock()

    bob = SimpleNamespace(
        id=2,
        username="bob",
        is_active=True,
    )

    # Bob has no connection of his own.
    # Alice's connection must never be returned for Bob.
    db.query.return_value.filter.return_value.first.side_effect = [
        bob,
        None,
    ]

    with pytest.raises(GoogleReconnectRequired):
        get_user_google_connection(
            database_session=db,
            subject="bob",
        )
