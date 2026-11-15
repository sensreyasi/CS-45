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
    with pytest.raises(TypeError, match="Audit details must be a dictionary"):
        sanitise_audit_details("not-a-dictionary")

@pytest.mark.parametrize(
    "sensitive_key",
    [
        "refresh_token",
        "auth-token",
        "clientSecret",
        "database_password",
        "privateKey",
        "authorization_header",
        "apiKey",
        "service_credentials",
    ],
)
def test_audit_details_remove_sensitive_key_variants(
    sensitive_key,
):
    safe_details = sanitise_audit_details(
        {
            "job_id": "job-123",
            sensitive_key: "must-not-be-stored",
        }
    )

    assert safe_details == {
        "job_id": "job-123"
    }


def test_nested_sensitive_key_variants_are_removed():
    safe_details = sanitise_audit_details(
        {
            "request": {
                "job_id": "job-123",
                "refreshToken": "remove-me",
                "database-password": "remove-me",
            },
            "safe_description": "keep-me",
        }
    )

    assert safe_details == {
        "request": {
            "job_id": "job-123"
        },
        "safe_description": "keep-me",
    }
def test_audit_details_remove_source_record_payloads():
    details = {
        "actor": "admin",
        "dataset_id": 12,
        "target_profile_id": "profile-123",
        "source_record": {
            "email": "person@example.com",
            "medical_data": "sensitive-value",
        },
        "source_records": [
            {"email": "another@example.com"},
        ],
        "record_payload": {
            "customer_name": "Example Customer",
        },
    }

    safe_details = sanitise_audit_details(details)

    assert safe_details == {
        "actor": "admin",
        "dataset_id": 12,
        "target_profile_id": "profile-123",
    }


def test_audit_details_remove_sensitive_fields_from_nested_lists():
    details = {
        "records": [
            {
                "record_id": "record-1",
                "metadata": {
                    "api_key": "must-not-be-stored",
                    "status": "accepted",
                },
            },
        ],
    }

    safe_details = sanitise_audit_details(details)

    assert safe_details == {
        "records": [
            {
                "record_id": "record-1",
                "metadata": {
                    "status": "accepted",
                },
            },
        ],
    }