import html
import re


MAX_DISPLAY_LENGTH = 500


_WINDOWS_PATH_PATTERN = re.compile(
    r"[A-Za-z]:\\(?:[^\\\s]+\\)*[^\\\s]+"
)

_UNIX_PATH_PATTERN = re.compile(
    r"(?<!\w)/(?:[^/\s]+/){1,}[^/\s]+"
)

_STACK_TRACE_LINE_PATTERN = re.compile(
    r"^\s*(?:Traceback \(most recent call last\):|"
    r'File ".*?", line \d+.*|'
    r"raise .*|"
    r"\w+(?:Error|Exception):.*)$",
    re.MULTILINE,
)

_SCRIPT_PATTERN = re.compile(
    r"<\s*/?\s*script\b[^>]*>",
    re.IGNORECASE,
)

_EVENT_HANDLER_PATTERN = re.compile(
    r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)",
    re.IGNORECASE,
)

_PASSWORD_PATTERN = re.compile(
    r"(?i)(password|passwd|pwd)\s*[:=]\s*[^\s,;]+"
)

_BEARER_PATTERN = re.compile(
    r"(?i)Bearer\s+[A-Za-z0-9._~+/=-]+"
)

_TOKEN_PATTERN = re.compile(
    r"(?i)(token|secret|api[_-]?key)\s*[:=]\s*[^\s,;]+"
)


def sanitise_rejection_message(message: str) -> str:
    """
    Convert an internal rejection/error message into safe display text.

    The function:
    - removes stack-trace content
    - removes internal filesystem paths
    - redacts passwords, bearer tokens and secret values
    - removes executable script/event-handler markup
    - HTML-escapes remaining markup
    - truncates excessively long messages
    """
    if not message:
        return "Validation failed."

    safe_message = str(message).strip()

    safe_message = _STACK_TRACE_LINE_PATTERN.sub(
        "",
        safe_message,
    )

    safe_message = _WINDOWS_PATH_PATTERN.sub(
        "[internal path removed]",
        safe_message,
    )

    safe_message = _UNIX_PATH_PATTERN.sub(
        "[internal path removed]",
        safe_message,
    )

    safe_message = _PASSWORD_PATTERN.sub(
        r"\1=[redacted]",
        safe_message,
    )

    safe_message = _BEARER_PATTERN.sub(
        "Bearer [redacted]",
        safe_message,
    )

    safe_message = _TOKEN_PATTERN.sub(
        r"\1=[redacted]",
        safe_message,
    )


    safe_message = _EVENT_HANDLER_PATTERN.sub(
        "",
        safe_message,
    )

    safe_message = html.escape(
        safe_message,
        quote=True,
    )

    safe_message = re.sub(
        r"\n{3,}",
        "\n\n",
        safe_message,
    ).strip()

    if len(safe_message) > MAX_DISPLAY_LENGTH:
        safe_message = (
            safe_message[: MAX_DISPLAY_LENGTH - 3]
            + "..."
        )

    return safe_message or "Validation failed."