import pytest

from app.services.audit_security import sanitise_audit_details


def test_audit_details_keep_safe_fields():
    details = {
        "username": "admin",
        "action": "retry",
        "job_id": "job-123",
    }

    safe_details = sanitise_audit_details(details)

    assert safe_details == details


def test_audit_details_remove_sensitive_fields():
    details = {
        "username": "admin",
        "action": "retry",
        "password": "secret123",
        "token": "very-secret-token",
        "authorization": "Bearer secret-token",
        "api_key": "api-secret",
        "secret": "hidden-value",
    }

    safe_details = sanitise_audit_details(details)

    assert safe_details == {
        "username": "admin",
        "action": "retry",
    }


def test_audit_details_remove_nested_sensitive_fields():
    details = {
        "request": {
            "job_id": "job-123",
            "token": "nested-secret",
            "password": "nested-password",
        }
    }

    safe_details = sanitise_audit_details(details)

    assert safe_details == {
        "request": {
            "job_id": "job-123",
        }
    }


def test_audit_details_remove_sensitive_fields_from_lists():
    details = {
        "items": [
            {
                "record_id": "record-1",
                "token": "secret-token",
            },
            {
                "record_id": "record-2",
                "password": "secret-password",
            },
        ]
    }

    safe_details = sanitise_audit_details(details)

    assert safe_details == {
        "items": [
            {"record_id": "record-1"},
            {"record_id": "record-2"},
        ]
    }


def test_audit_details_reject_non_dictionary():
    with pytest.raises(ValueError, match="Audit details must be a dictionary"):
        sanitise_audit_details("not-a-dictionary")