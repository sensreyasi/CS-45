import csv
import hashlib
import io
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import UploadFile


ALLOWED_EXTENSIONS = {
    ".csv",
    ".json",
    ".ndjson",
}

ALLOWED_CONTENT_TYPES_BY_EXTENSION = {
    ".csv": {
        "text/csv",
        "application/csv",
        "application/vnd.ms-excel",
        "text/plain",
    },
    ".json": {
        "application/json",
        "text/json",
        "text/plain",
    },
    ".ndjson": {
        "application/x-ndjson",
        "application/ndjson",
        "application/json",
        "text/plain",
    },
}

ALLOWED_CONTENT_TYPES = set().union(
    *ALLOWED_CONTENT_TYPES_BY_EXTENSION.values()
)

MAX_FILE_SIZE_MB = int(
    os.getenv("MAX_UPLOAD_SIZE_MB", "10")
)

MAX_FILE_SIZE = (
    MAX_FILE_SIZE_MB * 1024 * 1024
)

MAX_RECORD_SIZE_BYTES = int(
    os.getenv(
        "MAX_RECORD_SIZE_BYTES",
        str(1024 * 1024),
    )
)


class FileSecurityError(Exception):
    """Raised when an uploaded file fails a security check."""

    pass


def get_extension(filename: str) -> str:
    return Path(filename).suffix.lower()


def detect_source_format(filename: str) -> str:
    extension = get_extension(filename)

    formats = {
        ".csv": "csv",
        ".json": "json",
        ".ndjson": "ndjson",
    }

    if extension not in formats:
        raise FileSecurityError(
            "UPLOAD-002: Unsupported file extension. "
            "Only .csv, .json and .ndjson files are allowed."
        )

    return formats[extension]


def validate_extension(filename: str) -> None:
    if not filename:
        raise FileSecurityError(
            "UPLOAD-001: Filename is missing."
        )

    extension = get_extension(filename)

    if extension not in ALLOWED_EXTENSIONS:
        raise FileSecurityError(
            "UPLOAD-002: Unsupported file extension. "
            "Only .csv, .json and .ndjson files are allowed."
        )


def validate_content_type(
    content_type: str | None,
    filename: str | None = None,
) -> None:
    if not content_type:
        return

    normalised_type = (
        content_type
        .split(";", 1)[0]
        .strip()
        .lower()
    )

    if normalised_type not in ALLOWED_CONTENT_TYPES:
        raise FileSecurityError(
            "UPLOAD-003: Unsupported content type: "
            f"{content_type}"
        )

    if filename:
        extension = get_extension(filename)

        allowed_for_extension = (
            ALLOWED_CONTENT_TYPES_BY_EXTENSION.get(
                extension
            )
        )

        if (
            allowed_for_extension
            and normalised_type
            not in allowed_for_extension
        ):
            raise FileSecurityError(
                "UPLOAD-003: Content type does not "
                "match the uploaded file format."
            )


def sanitise_filename(filename: str) -> str:
    if not filename:
        filename = "upload.dat"

    filename = filename.replace("\\", "/")
    filename = os.path.basename(filename)

    filename = re.sub(
        r"[^A-Za-z0-9._-]",
        "_",
        filename,
    )

    filename = filename.lstrip(".")

    if not filename:
        filename = "upload.dat"

    unique_id = uuid.uuid4().hex

    return f"{unique_id}_{filename}"


def validate_file_size(content: bytes) -> None:
    size = len(content)

    if size == 0:
        raise FileSecurityError(
            "UPLOAD-004: Empty files are not allowed."
        )

    if size > MAX_FILE_SIZE:
        raise FileSecurityError(
            "UPLOAD-005: File exceeds the configured "
            f"maximum size of {MAX_FILE_SIZE_MB} MB."
        )


def validate_record_size(
    record_bytes: bytes,
) -> None:
    if len(record_bytes) > MAX_RECORD_SIZE_BYTES:
        raise FileSecurityError(
            "UPLOAD-010: Record exceeds the "
            "configured maximum record size."
        )


def decode_text_content(
    content: bytes,
) -> str:
    if b"\x00" in content:
        raise FileSecurityError(
            "UPLOAD-006: Binary content detected."
        )

    try:
        text = content.decode("utf-8-sig")

    except UnicodeDecodeError as exc:
        raise FileSecurityError(
            "UPLOAD-007: File must contain "
            "valid UTF-8 text."
        ) from exc

    if not text.strip():
        raise FileSecurityError(
            "UPLOAD-004: Empty files are not allowed."
        )

    return text


def decode_csv_content(content: bytes) -> str:
    """
    Decode CSV content while preserving the
    existing CSV-specific security error.
    """

    if b"\x00" in content:
        raise FileSecurityError(
            "UPLOAD-006: Binary content detected. "
            "File is not a valid CSV."
        )

    return decode_text_content(content)

def validate_csv_structure(text: str) -> None:
    try:
        stream = io.StringIO(text)

        sample = text[:4096]

        try:
            dialect = csv.Sniffer().sniff(sample)
        except csv.Error:
            dialect = csv.excel

        reader = csv.reader(stream, dialect)

        try:
            header = next(reader)

        except StopIteration as exc:
            raise FileSecurityError(
                "UPLOAD-008: CSV file does not "
                "contain a header."
            ) from exc

        cleaned_header = [
            column.strip()
            for column in header
            if column and column.strip()
        ]

        if not cleaned_header:
            raise FileSecurityError(
                "UPLOAD-008: CSV file does not "
                "contain a valid header."
            )

        validate_record_size(
            ",".join(header).encode("utf-8")
        )

        for row in reader:
            validate_record_size(
                ",".join(row).encode("utf-8")
            )

    except FileSecurityError:
        raise

    except Exception as exc:
        raise FileSecurityError(
            "UPLOAD-009: Malformed CSV file."
        ) from exc


def _json_size(value: Any) -> int:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    return len(encoded)


def validate_json_structure(text: str) -> None:
    try:
        parsed = json.loads(text)

    except json.JSONDecodeError as exc:
        raise FileSecurityError(
            "UPLOAD-011: Malformed JSON file."
        ) from exc

    if not isinstance(parsed, (dict, list)):
        raise FileSecurityError(
            "UPLOAD-011: JSON document must contain "
            "an object or array."
        )

    if isinstance(parsed, list):
        for record in parsed:
            if _json_size(record) > MAX_RECORD_SIZE_BYTES:
                raise FileSecurityError(
                    "UPLOAD-010: JSON record exceeds "
                    "the configured maximum record size."
                )

    else:
        if _json_size(parsed) > MAX_RECORD_SIZE_BYTES:
            raise FileSecurityError(
                "UPLOAD-010: JSON record exceeds "
                "the configured maximum record size."
            )


def validate_ndjson_structure(text: str) -> None:
    record_count = 0

    for line_number, line in enumerate(
        text.splitlines(),
        start=1,
    ):
        stripped = line.strip()

        if not stripped:
            continue

        record_count += 1

        validate_record_size(
            stripped.encode("utf-8")
        )

        try:
            json.loads(stripped)

        except json.JSONDecodeError as exc:
            raise FileSecurityError(
                "UPLOAD-012: Invalid NDJSON record "
                f"at line {line_number}."
            ) from exc

    if record_count == 0:
        raise FileSecurityError(
            "UPLOAD-004: Empty files are not allowed."
        )


def calculate_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def validate_uploaded_file(
    file: UploadFile,
) -> dict:
    original_filename = file.filename or ""

    validate_extension(original_filename)

    validate_content_type(
        file.content_type,
        original_filename,
    )

    source_format = detect_source_format(
        original_filename
    )

    content = await file.read()

    try:
        validate_file_size(content)

        if source_format == "csv":
            text = decode_csv_content(content)
            validate_csv_structure(text)

        elif source_format == "json":
            text = decode_text_content(content)
            validate_json_structure(text)

        elif source_format == "ndjson":
            text = decode_text_content(content)
            validate_ndjson_structure(text)

        safe_filename = sanitise_filename(
            original_filename
        )

        checksum = calculate_sha256(content)

        return {
            "valid": True,
            "original_filename": original_filename,
            "safe_filename": safe_filename,
            "content_type": file.content_type,
            "source_format": source_format,
            "size_bytes": len(content),
            "sha256": checksum,
        }

    finally:
        await file.seek(0)
