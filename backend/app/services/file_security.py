import codecs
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
    ".tsv",
    ".json",
    ".ndjson",
    ".json.zst",
}

ALLOWED_CONTENT_TYPES_BY_EXTENSION = {
    ".csv": {
        "text/csv",
        "application/csv",
        "application/vnd.ms-excel",
        "text/plain",
    },
    ".tsv": {
        "text/tab-separated-values",
        "text/tsv",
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
        "application/octet-stream",
        "text/plain",
    },
    ".json.zst": {
        "application/zstd",
        "application/x-zstd",
        "application/octet-stream",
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

UPLOAD_VALIDATION_CHUNK_SIZE = 1024 * 1024


class FileSecurityError(Exception):
    """Raised when an uploaded file fails a security check."""



def get_extension(filename: str) -> str:
    lowered = filename.lower()

    if lowered.endswith(".json.zst"):
        return ".json.zst"

    return Path(filename).suffix.lower()


def detect_source_format(filename: str) -> str:
    extension = get_extension(filename)

    formats = {
        ".csv": "csv",
        ".tsv": "tsv",
        ".json": "json",
        ".ndjson": "ndjson",
        ".json.zst": "json_zst",
    }

    if extension not in formats:
        raise FileSecurityError(
            "UPLOAD-002: Unsupported file extension. "
            "Only .csv, .tsv, .json, .ndjson and .json.zst "
            "files are allowed."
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
            "Only .csv, .tsv, .json, .ndjson and .json.zst "
            "files are allowed."
        )


def _normalise_content_type(
    content_type: str | None,
) -> str:
    if not content_type:
        return ""

    return (
        content_type
        .split(";", 1)[0]
        .strip()
        .lower()
    )


def validate_content_type(
    content_type: str | None,
    filename: str | None = None,
) -> None:
    if not content_type:
        return

    normalised_type = _normalise_content_type(
        content_type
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


def _validate_ndjson_fallback_line(
    line: str,
    line_number: int,
) -> bool:
    """
    Validate one NDJSON line when the client sends
    the generic application/octet-stream MIME type.

    Returns True when the line contains a record and
    False for a blank line.
    """

    stripped = line.strip()

    if not stripped:
        return False

    validate_record_size(
        stripped.encode("utf-8")
    )

    try:
        payload = json.loads(stripped)

    except json.JSONDecodeError as exc:
        raise FileSecurityError(
            "UPLOAD-012: Invalid NDJSON record "
            f"at line {line_number}."
        ) from exc

    if not isinstance(payload, dict):
        raise FileSecurityError(
            "UPLOAD-012: NDJSON record must be "
            f"a JSON object at line {line_number}."
        )

    return True


def calculate_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def validate_uploaded_file(
    file: UploadFile,
) -> dict[str, Any]:
    """
    Validate upload metadata and text content using
    bounded reads.

    Detailed CSV, JSON and NDJSON structure validation
    is delegated to the authoritative streaming readers.
    """

    original_filename = file.filename or ""

    validate_extension(
        original_filename
    )

    validate_content_type(
        file.content_type,
        original_filename,
    )

    source_format = detect_source_format(
        original_filename
    )

    normalised_content_type = (
        _normalise_content_type(
            file.content_type
        )
    )

    validate_ndjson_fallback = (
        source_format == "ndjson"
        and normalised_content_type
        == "application/octet-stream"
    )

    checksum = hashlib.sha256()
    size_bytes = 0
    contains_text = False

    ndjson_pending_text = ""
    ndjson_line_number = 0
    ndjson_record_count = 0

    decoder = codecs.getincrementaldecoder(
        "utf-8-sig"
    )()

    try:
        await file.seek(0)

        while True:
            chunk = await file.read(
                UPLOAD_VALIDATION_CHUNK_SIZE
            )

            if not chunk:
                break

            size_bytes += len(chunk)

            if size_bytes > MAX_FILE_SIZE:
                raise FileSecurityError(
                    "UPLOAD-005: File exceeds the "
                    "configured maximum size of "
                    f"{MAX_FILE_SIZE_MB} MB."
                )

            if source_format == "json_zst":
                checksum.update(chunk)
                contains_text = True
                continue

            if b"\x00" in chunk:
                if source_format == "csv":
                    raise FileSecurityError(
                        "UPLOAD-006: Binary content "
                        "detected. File is not a "
                        "valid CSV."
                    )

                raise FileSecurityError(
                    "UPLOAD-006: Binary content detected."
                )

            checksum.update(
                chunk
            )

            try:
                decoded_text = decoder.decode(
                    chunk,
                    final=False,
                )

            except UnicodeDecodeError as error:
                raise FileSecurityError(
                    "UPLOAD-007: File must contain "
                    "valid UTF-8 text."
                ) from error

            if decoded_text.strip():
                contains_text = True

            if validate_ndjson_fallback:
                ndjson_pending_text += (
                    decoded_text
                )

                while "\n" in ndjson_pending_text:
                    (
                        line,
                        ndjson_pending_text,
                    ) = ndjson_pending_text.split(
                        "\n",
                        1,
                    )

                    ndjson_line_number += 1

                    if _validate_ndjson_fallback_line(
                        line,
                        ndjson_line_number,
                    ):
                        ndjson_record_count += 1

                if (
                    len(
                        ndjson_pending_text.encode(
                            "utf-8"
                        )
                    )
                    > MAX_RECORD_SIZE_BYTES
                ):
                    raise FileSecurityError(
                        "UPLOAD-010: Record exceeds the "
                        "configured maximum record size."
                    )

        if source_format == "json_zst":
            final_text = ""
        else:
            try:
                final_text = decoder.decode(
                    b"",
                    final=True,
                )

            except UnicodeDecodeError as error:
                raise FileSecurityError(
                    "UPLOAD-007: File must contain "
                    "valid UTF-8 text."
                ) from error

        if final_text.strip():
            contains_text = True

        if validate_ndjson_fallback:
            ndjson_pending_text += final_text

            if ndjson_pending_text:
                ndjson_line_number += 1

                if _validate_ndjson_fallback_line(
                    ndjson_pending_text,
                    ndjson_line_number,
                ):
                    ndjson_record_count += 1

            if ndjson_record_count == 0:
                raise FileSecurityError(
                    "UPLOAD-004: Empty files are not allowed."
                )

        if size_bytes == 0 or not contains_text:
            raise FileSecurityError(
                "UPLOAD-004: Empty files are not allowed."
            )

        safe_filename = sanitise_filename(
            original_filename
        )

        return {
            "valid": True,
            "original_filename": original_filename,
            "safe_filename": safe_filename,
            "content_type": file.content_type,
            "source_format": source_format,
            "size_bytes": size_bytes,
            "sha256": checksum.hexdigest(),
        }

    finally:
        await file.seek(0)
