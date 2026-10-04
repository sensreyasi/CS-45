from app.services.safe_messages import (
    MAX_DISPLAY_LENGTH,
    sanitise_rejection_message,
)


def test_script_like_input_is_rendered_as_text():
    message = '<script>alert("x")</script>'

    safe_message = sanitise_rejection_message(message)

    assert "<script>" not in safe_message
    assert "&lt;script&gt;" in safe_message
    assert "alert" in safe_message


def test_html_event_handler_is_escaped():
    message = '<img src="x" onerror="alert(1)">'

    safe_message = sanitise_rejection_message(message)

    assert "<img" not in safe_message
    assert "onerror=" not in safe_message
    assert "&lt;img" in safe_message


def test_internal_windows_path_is_removed():
    message = r"Validation failed at C:\Users\admin\secret\data.csv"

    safe_message = sanitise_rejection_message(message)

    assert "C:\\Users\\admin\\secret" not in safe_message
    assert "[internal path removed]" in safe_message


def test_internal_unix_path_is_removed():
    message = "Validation failed at /var/lib/app/secrets/data.csv"

    safe_message = sanitise_rejection_message(message)

    assert "/var/lib/app/secrets" not in safe_message
    assert "[internal path removed]" in safe_message


def test_stack_trace_is_not_exposed():
    message = (
        "Validation failed\n"
        "Traceback (most recent call last):\n"
        '  File "/app/services/parser.py", line 42\n'
        "    process_record()\n"
        "ValueError: invalid value"
    )

    safe_message = sanitise_rejection_message(message)

    assert "Traceback" not in safe_message
    assert "/app/services/parser.py" not in safe_message
    assert "line 42" not in safe_message
    assert "process_record()" not in safe_message
    assert "ValueError" not in safe_message


def test_password_is_redacted():
    message = "Database connection failed password=SuperSecret123"

    safe_message = sanitise_rejection_message(message)

    assert "SuperSecret123" not in safe_message
    assert "[redacted]" in safe_message


def test_bearer_token_is_redacted():
    message = "Authorization: Bearer very-secret-token-123"

    safe_message = sanitise_rejection_message(message)

    assert "very-secret-token-123" not in safe_message
    assert "[redacted]" in safe_message


def test_api_key_is_redacted():
    message = "Request failed api_key=abc123-super-secret-key"

    safe_message = sanitise_rejection_message(message)

    assert "abc123-super-secret-key" not in safe_message
    assert "[redacted]" in safe_message


def test_generic_token_is_redacted():
    message = "Validation failed token=my-private-token-987"

    safe_message = sanitise_rejection_message(message)

    assert "my-private-token-987" not in safe_message
    assert "[redacted]" in safe_message


def test_long_message_is_truncated():
    message = "A" * (MAX_DISPLAY_LENGTH + 500)

    safe_message = sanitise_rejection_message(message)

    assert len(safe_message) <= MAX_DISPLAY_LENGTH
    assert safe_message.endswith("...")


def test_deeply_nested_json_is_safe():
    value = {
        "level1": {
            "level2": {
                "level3": {
                    "level4": {
                        "message": '<script>alert("x")</script>'
                    }
                }
            }
        }
    }

    safe_message = sanitise_rejection_message(str(value))

    assert "<script>" not in safe_message
    assert "&lt;script&gt;" in safe_message