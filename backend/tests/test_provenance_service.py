from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.database.connection import SessionLocal
from app.models.database_models import Dataset
from app.services.database_service import (
    create_dataset,
    create_file_asset,
    create_ingestion_job,
)
from app.services.provenance_service import (
    attach_file_provenance,
    create_dataset_version,
    get_ingestion_provenance,
    list_dataset_versions,
)


def remove_test_dataset(
    database_session,
    dataset_id: int,
) -> None:
    """Delete a test dataset and its dependent records."""

    database_session.rollback()
    database_session.execute(
        delete(Dataset).where(Dataset.id == dataset_id)
    )
    database_session.commit()


def test_dataset_version_creation_and_duplicate_detection():
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name=f"Version Test {uuid4()}",
            description="Dataset-version repository test",
        )
        dataset_id = dataset.id

        first_checksum = sha256(
            b"first dataset version"
        ).hexdigest()

        second_checksum = sha256(
            b"second dataset version"
        ).hexdigest()

        version_one = create_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=first_checksum,
        )

        assert version_one.version_number == 1
        assert version_one.checksum_sha256 == first_checksum

        duplicate = create_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=first_checksum,
        )

        assert duplicate.id == version_one.id
        assert duplicate.version_number == 1

        version_two = create_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=second_checksum,
        )

        assert version_two.version_number == 2

        versions = list_dataset_versions(
            database_session=database_session,
            dataset_id=dataset.id,
        )

        assert [
            version.version_number
            for version in versions
        ] == [1, 2]

        assert [
            version.checksum_sha256
            for version in versions
        ] == [
            first_checksum,
            second_checksum,
        ]

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


@pytest.mark.parametrize(
    (
        "source_format",
        "filename",
        "parser_version",
        "content",
    ),
    [
        (
            "tsv",
            "variants.tsv",
            "tsv-v1",
            (
                b"variant_id\tchromosome\tposition\tp_value\n"
                b"rs-tsv-1\t1\t12345\t0.01\n"
            ),
        ),
        (
            "json",
            "genes_function_info.json",
            "json-v1",
            b'{"genes":{"A1BG":{"gene":"A1BG"}}}',
        ),
        (
            "ndjson",
            "2hrI.ndjson",
            "ndjson-v1",
            (
                b'{"phenotype":"A","pValue":0.05}\n'
                b'{"phenotype":"B","pValue":0.01}\n'
            ),
        ),
    ],
)
def test_attach_file_metadata_and_get_provenance(
    source_format,
    filename,
    parser_version,
    content,
):
    database_session = SessionLocal()
    dataset_id = None

    try:
        dataset = create_dataset(
            database_session=database_session,
            name=f"Provenance Test {uuid4()}",
            description="JSON and NDJSON provenance test",
        )
        dataset_id = dataset.id

        dataset.owner = "test-admin"
        database_session.commit()
        database_session.refresh(dataset)

        checksum = sha256(content).hexdigest()

        dataset_version = create_dataset_version(
            database_session=database_session,
            dataset_id=dataset.id,
            checksum_sha256=checksum,
        )

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=dataset.id,
            original_filename=filename,
            stored_filename=f"temporary/{filename}",
            file_size=len(content),
            checksum_sha256=checksum,
        )

        storage_reference = (
            f"raw/{dataset.id}/"
            f"{dataset_version.version_number}/"
            f"{filename}"
        )

        file_asset = attach_file_provenance(
            database_session=database_session,
            file_id=file_asset.id,
            dataset_version_id=dataset_version.id,
            source_format=source_format,
            parser_version=parser_version,
            storage_reference=storage_reference,
        )

        assert (
            file_asset.dataset_version_id
            == dataset_version.id
        )
        assert file_asset.source_format == source_format
        assert file_asset.parser_version == parser_version
        assert (
            file_asset.stored_filename
            == storage_reference
        )

        job_id = str(uuid4())

        ingestion_job = create_ingestion_job(
            database_session=database_session,
            job_id=job_id,
            file_id=file_asset.id,
            status="received",
        )

        ingestion_job.validation_config = {
            "required_fields": ["gene"]
        }
        database_session.commit()
        database_session.refresh(ingestion_job)

        provenance = get_ingestion_provenance(
            database_session=database_session,
            job_id=job_id,
        )

        assert provenance["dataset_id"] == dataset.id
        assert provenance["dataset_owner"] == "test-admin"
        assert provenance["dataset_version"] == 1
        assert provenance["job_id"] == job_id
        assert provenance["source_file_id"] == file_asset.id
        assert provenance["original_filename"] == filename
        assert provenance["checksum_sha256"] == checksum
        assert provenance["source_format"] == source_format
        assert provenance["parser_version"] == parser_version
        assert (
            provenance["storage_reference"]
            == storage_reference
        )
        assert provenance["status"] == "received"
        assert provenance["processed_records"] == 0
        assert provenance["accepted_records"] == 0
        assert provenance["rejected_records"] == 0
        assert provenance["error_count"] == 0
        assert provenance["validation_config"] == {
            "required_fields": ["gene"]
        }

    finally:
        if dataset_id is not None:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()


def test_file_and_version_must_belong_to_same_dataset():
    database_session = SessionLocal()
    dataset_ids = []

    try:
        first_dataset = create_dataset(
            database_session=database_session,
            name=f"First Dataset {uuid4()}",
        )
        dataset_ids.append(first_dataset.id)

        second_dataset = create_dataset(
            database_session=database_session,
            name=f"Second Dataset {uuid4()}",
        )
        dataset_ids.append(second_dataset.id)

        content = b'{"gene":"A1BG"}'
        checksum = sha256(content).hexdigest()

        file_asset = create_file_asset(
            database_session=database_session,
            dataset_id=first_dataset.id,
            original_filename="genes.json",
            stored_filename="temporary/genes.json",
            file_size=len(content),
            checksum_sha256=checksum,
        )

        second_version = create_dataset_version(
            database_session=database_session,
            dataset_id=second_dataset.id,
            checksum_sha256=checksum,
        )

        with pytest.raises(
            ValueError,
            match="different datasets",
        ):
            attach_file_provenance(
                database_session=database_session,
                file_id=file_asset.id,
                dataset_version_id=second_version.id,
                source_format="json",
                parser_version="json-v1",
            )

    finally:
        for dataset_id in dataset_ids:
            remove_test_dataset(
                database_session,
                dataset_id,
            )

        database_session.close()
