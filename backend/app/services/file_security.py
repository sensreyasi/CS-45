import csv
import hashlib
import io
import os
import re
import uuid
from pathlib import Path

from fastapi import UploadFile


ALLOWED_EXTENSIONS = {".csv"}

ALLOWED_CONTENT_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/plain",
}

MAX_FILE_SIZE_MB  = int(os.getenv("MAX_UPLOAD_SIZE_MB" , "10" ))
MAX_FILE_SIZE = MAX_FILE_SIZE_MB * 1024 * 1024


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
            "UPLOAD-002: Unsupported file extension. Only .csv files are allowed."
        )


def validate_content_type(content_type: str | None) -> None:
    if content_type and content_type.lower() not in ALLOWED_CONTENT_TYPES:
        raise FileSecurityError(
            f"UPLOAD-003: Unsupported content type: {content_type}"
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
		f"UPLOAD-005: File exceeds the maximum allowed size of {MAX_FILE_SIZE_MB} MB."
        )


def decode_csv_content(content: bytes) -> str:
    if b"\x00" in content:
        raise FileSecurityError(
            "UPLOAD-006: Binary content detected. File is not a valid CSV."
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
                "UPLOAD-008: CSV file does not contain a header."
            ) from exc

        cleaned_header = [
            column.strip()
            for column in header
            if column and column.strip()
        ]

        if not cleaned_header:
            raise FileSecurityError(
                "UPLOAD-008: CSV file does not contain a valid header."
            )

    except FileSecurityError:
        raise

    except Exception as exc:
        raise FileSecurityError(
            "UPLOAD-009: Malformed CSV file."
        ) from exc


def calculate_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def validate_uploaded_file(file: UploadFile) -> dict:
    original_filename = file.filename or ""

    validate_extension(original_filename)
    validate_content_type(file.content_type)

    content = await file.read()

    try:
        validate_file_size(content)

        text = decode_csv_content(content)

        validate_csv_structure(text)

        safe_filename = sanitise_filename(original_filename)

        checksum = calculate_sha256(content)

        return {
            "valid": True,
            "original_filename": original_filename,
            "safe_filename": safe_filename,
            "content_type": file.content_type,
            "size_bytes": len(content),
            "sha256": checksum,
        }

    finally:
        await file.seek(0)
