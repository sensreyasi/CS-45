import csv
import hashlib
import io
import os
import re
import uuid
from pathlib import Path

from fastapi import UploadFile


ALLOWED_EXTENSIONS = {
    ".csv",
    ".json",
    ".ndjson",
}

ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "application/json",
    "application/x-ndjson",
    "application/ndjson",
    "text/plain",
}

REQUIRED_CSV_COLUMNS = (
    "variant_id",
    "chromosome",
    "position",
    "p_value",
)

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


class FileSecurityError(Exception):
    """Raised when an uploaded file fails a security check."""

    pass


def validate_extension(filename: str) -> None:
    if not filename:
        raise FileSecurityError(
            "UPLOAD-001: Filename is missing."
        )

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise FileSecurityError(
            "UPLOAD-002: Unsupported file extension. "
            "Only .csv, .json, and .ndjson files are allowed."
        )


def validate_content_type(
    content_type: str | None,
) -> None:
    if (
        content_type
        and content_type.lower()
        not in ALLOWED_CONTENT_TYPES
    ):
        raise FileSecurityError(
            "UPLOAD-003: Unsupported content type: "
            f"{content_type}"
        )


def sanitise_filename(filename: str) -> str:
    if not filename:
        filename = "upload.csv"

    filename = filename.replace("\\", "/")
    filename = os.path.basename(filename)

    filename = re.sub(
        r"[^A-Za-z0-9._-]",
        "_",
        filename,
    )

    filename = filename.lstrip(".")

    if not filename:
        filename = "upload.csv"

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
            "UPLOAD-005: File exceeds the maximum "
            "allowed size of 10 MB."
        )


def decode_csv_content(content: bytes) -> str:
    """
    Decode uploaded text safely.

    Despite the legacy function name, this check is shared
    by CSV, JSON, and NDJSON uploads.
    """

    if b"\x00" in content:
        raise FileSecurityError(
            "UPLOAD-006: Binary content detected. "
            "File must contain text data."
        )

    try:
        text = content.decode("utf-8-sig")

    except UnicodeDecodeError as exc:
        raise FileSecurityError(
            "UPLOAD-007: File must contain valid UTF-8 text."
        ) from exc

    if not text.strip():
        raise FileSecurityError(
            "UPLOAD-004: Empty files are not allowed."
        )

    return text


def _detect_csv_dialect(text: str):
    sample = text[:4096]

    try:
        return csv.Sniffer().sniff(sample)
    except csv.Error:
        return csv.excel


def validate_csv_structure(text: str) -> None:
    """
    Validate the basic CSV structure.

    The CSV must contain a valid header and every data row
    must contain the same number of columns as the header.
    """

    try:
        stream = io.StringIO(text)

        dialect = _detect_csv_dialect(text)

        reader = csv.reader(
            stream,
            dialect,
        )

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

        expected_column_count = len(header)

        for row_number, row in enumerate(
            reader,
            start=2,
        ):
            if len(row) != expected_column_count:
                raise FileSecurityError(
                    f"CSV row {row_number} has an "
                    "unexpected number of columns"
                )

    except FileSecurityError:
        raise

    except Exception as exc:
        raise FileSecurityError(
            "UPLOAD-009: Malformed CSV file."
        ) from exc


def validate_required_csv_columns(
    text: str,
) -> None:
    """
    Ensure scientific CSV uploads contain the required fields.
    """

    try:
        stream = io.StringIO(text)

        dialect = _detect_csv_dialect(text)

        reader = csv.reader(
            stream,
            dialect,
        )

        try:
            header = next(reader)

        except StopIteration as exc:
            raise FileSecurityError(
                "UPLOAD-008: CSV file does not "
                "contain a header."
            ) from exc

        header_names = {
            column.strip()
            for column in header
            if column and column.strip()
        }

        missing_columns = [
            column
            for column in REQUIRED_CSV_COLUMNS
            if column not in header_names
        ]

        if missing_columns:
            raise FileSecurityError(
                "CSV is missing required columns: "
                + ", ".join(missing_columns)
            )

    except FileSecurityError:
        raise

    except Exception as exc:
        raise FileSecurityError(
            "UPLOAD-009: Malformed CSV file."
        ) from exc


def calculate_sha256(content: bytes) -> str:
    return hashlib.sha256(
        content
    ).hexdigest()


async def validate_uploaded_file(
    file: UploadFile,
) -> dict:
    original_filename = file.filename or ""

    validate_extension(
        original_filename
    )

    validate_content_type(
        file.content_type
    )

    content = await file.read()

    try:
        validate_file_size(content)

        extension = Path(
            original_filename
        ).suffix.lower()

        try:
            text = decode_csv_content(
                content
            )

        except FileSecurityError as exc:
            if (
                extension == ".csv"
                and str(exc).startswith(
                    "UPLOAD-006"
                )
            ):
                raise FileSecurityError(
                    "UPLOAD-006: Binary content detected. "
                    "File is not a valid CSV."
                ) from exc

            raise

        if extension == ".csv":
            validate_csv_structure(
                text
            )

            validate_required_csv_columns(
                text
            )

        safe_filename = sanitise_filename(
            original_filename
        )

        checksum = calculate_sha256(
            content
        )

        return {
            "valid": True,
            "original_filename": original_filename,
            "safe_filename": safe_filename,
            "content_type": file.content_type,
            "size_bytes": len(content),
            "sha256": checksum,
            "source_format": extension.lstrip("."),
        }

    finally:
        await file.seek(0)