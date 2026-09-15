from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

from app.database.connection import SessionLocal
from app.models.database_models import (
    Dataset,
    RejectedRecord,
    ValidationError,
)
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
)
from app.services.rejection_service import (
    get_rejection_page,
    get_validation_error_count,
    save_structured_rejection,
    save_structured_rejections,
)


def remove_test_dataset(
    database_session,
    dataset_id: int,
) -> None:
    """Delete a test dataset and all dependent records."""

    database_session.rollback()
    database_session.execute(
        delete(Dataset).where(Dataset.id == dataset_id)
    )
    database_session.commit()


def create_test_job(database_session):
    """Create a dataset, file asset, and ingestion job."""

    content = (
        f"rejection-service-test-{uuid4()}".encode("utf-8")
    )
    checksum = sha256(content).hexdigest()

    dataset = create_dataset(
        database_session=database_session,
        name=f"Rejection Test {uuid4()}",
        description="Structured rejection persistence test",
    )

    file_asset = create_file_asset(
        database_session=database_session,
        dataset_id=dataset.id,
        original_filename="rejections.ndjson",
        stored_filename=(
            f"temporary/rejections-{uuid4()}.ndjson"
        ),
        file_size=len(content),
        checksum_sha256=checksum,
    )

    job_id = str(uuid4())

    create_ingestion_job(
        database_session=database_session,
        job_id=job_id,
        file_id=file_asset.id,
    )

    return dataset.id, job_id


def count_rejected_records(
    database_session,
    job_id: str,
) -> int:
    """Count rejected records belonging to one job."""

    count = database_session.scalar(
        select(func.count(RejectedRecord.id)).where(
            RejectedRecord.job_id == job_id
        )
    )

    return int(count or 0)


def count_validation_errors(
    database_session,
    job_id: str,
) -> int:
    """Count structured validation errors for one job."""

    count = database_session.scalar(
        select(func.count(ValidationError.id)).where(
            ValidationError.job_id == job_id
        )
    )

    return int(count or 0)


def test_save_rejection_with_multiple_structured_errors():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        rejected_record = save_structured_rejection(
            database_session=database_session,
            job_id=job_id,
            row_number=7,
            source_line=8,
            batch_number=2,
            record_data={
                "variant_id": "rs-test",
                "position": "abc",
                "p_value": 1.5,
            },
            validation_errors=[
                {
                    "field_path": "position",
                    "reason_code": "INVALID_INTEGER",
                    "message": "position must be an integer",
                    "value_preview": "abc",
                },
                {
                    "field_path": "p_value",
                    "reason_code": "OUT_OF_RANGE",
                    "message": (
                        "p_value must be between 0 and 1"
                    ),
                    "value_preview": 1.5,
                },
            ],
        )

        assert rejected_record.row_number == 7
        assert rejected_record.source_line == 8
        assert rejected_record.batch_number == 2
        assert rejected_record.error_reason == (
            "position must be an integer; "
            "p_value must be between 0 and 1"
        )

        records, total = get_rejection_page(
            database_session=database_session,
            job_id=job_id,
        )

        assert total == 1
        assert len(records) == 1
        assert records[0].id == rejected_record.id
        assert len(records[0].validation_errors) == 2

        errors_by_code = {
            error.reason_code: error
            for error in records[0].validation_errors
        }

        assert set(errors_by_code) == {
            "INVALID_INTEGER",
            "OUT_OF_RANGE",
        }
        assert (
            errors_by_code["INVALID_INTEGER"].field_path
            == "position"
        )
        assert (
            errors_by_code["INVALID_INTEGER"].value_preview
            == "abc"
        )
        assert (
            errors_by_code["OUT_OF_RANGE"].value_preview
            == "1.5"
        )

        assert get_validation_error_count(
            database_session=database_session,
            job_id=job_id,
        ) == 2

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_rejection_retry_is_idempotent():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        rejection_arguments = {
            "database_session": database_session,
            "job_id": job_id,
            "row_number": 3,
            "source_line": 4,
            "batch_number": 1,
            "record_data": {
                "variant_id": "rs-duplicate",
                "position": "invalid",
            },
            "validation_errors": [
                {
                    "field_path": "position",
                    "reason_code": "INVALID_INTEGER",
                    "message": "position must be an integer",
                    "value_preview": "invalid",
                },
                {
                    "field_path": "variant_id",
                    "reason_code": "INVALID_FORMAT",
                    "message": (
                        "variant_id has an invalid format"
                    ),
                    "value_preview": "rs-duplicate",
                },
            ],
        }

        first_result = save_structured_rejection(
            **rejection_arguments
        )

        repeated_result = save_structured_rejection(
            **rejection_arguments
        )

        assert repeated_result.id == first_result.id
        assert count_rejected_records(
            database_session,
            job_id,
        ) == 1
        assert count_validation_errors(
            database_session,
            job_id,
        ) == 2

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_conflicting_rejection_retry_is_rejected():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        save_structured_rejection(
            database_session=database_session,
            job_id=job_id,
            row_number=2,
            source_line=3,
            batch_number=1,
            record_data={
                "variant_id": "rs-original",
                "position": "abc",
            },
            validation_errors=[
                {
                    "field_path": "position",
                    "reason_code": "INVALID_INTEGER",
                    "message": "position must be an integer",
                    "value_preview": "abc",
                }
            ],
        )

        with pytest.raises(
            ValueError,
            match=(
                "Rejected record already exists with "
                "different record_data"
            ),
        ):
            save_structured_rejection(
                database_session=database_session,
                job_id=job_id,
                row_number=2,
                source_line=3,
                batch_number=1,
                record_data={
                    "variant_id": "rs-changed",
                    "position": 100,
                },
                validation_errors=[
                    {
                        "field_path": "position",
                        "reason_code": "INVALID_INTEGER",
                        "message": (
                            "position must be an integer"
                        ),
                        "value_preview": "abc",
                    }
                ],
            )

        assert count_rejected_records(
            database_session,
            job_id,
        ) == 1
        assert count_validation_errors(
            database_session,
            job_id,
        ) == 1

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_rejection_batch_rolls_back_atomically():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        with pytest.raises(
            ValueError,
            match="At least one validation error is required",
        ):
            save_structured_rejections(
                database_session=database_session,
                job_id=job_id,
                records=[
                    {
                        "row_number": 1,
                        "source_line": 2,
                        "batch_number": 1,
                        "record_data": {
                            "variant_id": "rs-valid-rejection",
                            "position": "abc",
                        },
                        "errors": [
                            {
                                "field_path": "position",
                                "reason_code": (
                                    "INVALID_INTEGER"
                                ),
                                "message": (
                                    "position must be an integer"
                                ),
                                "value_preview": "abc",
                            }
                        ],
                    },
                    {
                        "row_number": 2,
                        "source_line": 3,
                        "batch_number": 1,
                        "record_data": {
                            "variant_id": "rs-no-errors",
                        },
                        "errors": [],
                    },
                ],
            )

        assert count_rejected_records(
            database_session,
            job_id,
        ) == 0
        assert count_validation_errors(
            database_session,
            job_id,
        ) == 0

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_rejection_pagination_is_deterministic():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        records = []

        for row_number in (1, 2, 3):
            records.append(
                {
                    "row_number": row_number,
                    "source_line": row_number + 1,
                    "batch_number": 1,
                    "record_data": {
                        "variant_id": (
                            f"rs-pagination-{row_number}"
                        )
                    },
                    "errors": [
                        {
                            "field_path": "variant_id",
                            "reason_code": "TEST_REJECTION",
                            "message": (
                                f"record {row_number} was rejected"
                            ),
                            "value_preview": (
                                f"rs-pagination-{row_number}"
                            ),
                        }
                    ],
                }
            )

        save_structured_rejections(
            database_session=database_session,
            job_id=job_id,
            records=records,
        )

        page, total = get_rejection_page(
            database_session=database_session,
            job_id=job_id,
            limit=2,
            offset=1,
        )

        assert total == 3
        assert [
            rejected_record.row_number
            for rejected_record in page
        ] == [2, 3]

        assert all(
            len(rejected_record.validation_errors) == 1
            for rejected_record in page
        )

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_value_preview_is_bounded():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset_id, job_id = create_test_job(
            database_session
        )

        save_structured_rejection(
            database_session=database_session,
            job_id=job_id,
            row_number=1,
            source_line=2,
            batch_number=1,
            record_data={
                "large_field": "stored in full record data"
            },
            validation_errors=[
                {
                    "field_path": "large_field",
                    "reason_code": "VALUE_TOO_LONG",
                    "message": "large_field is too long",
                    "value_preview": "x" * 500,
                }
            ],
        )

        page, total = get_rejection_page(
            database_session=database_session,
            job_id=job_id,
        )

        assert total == 1

        value_preview = (
            page[0].validation_errors[0].value_preview
        )

        assert value_preview is not None
        assert len(value_preview) == 200
        assert value_preview.endswith("...")

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()
