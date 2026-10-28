"""PostgreSQL integration tests for target profile storage."""

from uuid import uuid4

import pytest

from app.database.connection import SessionLocal
from app.models.database_models import (
    Dataset,
    FileAsset,
    IngestionJob,
    TargetProfileModel,
    TargetProfileVersionModel,
)
from app.services.target_profile_repository import (
    TargetProfileInactiveError,
    TargetProfileIntegrityError,
    TargetProfileRepository,
    TargetProfileUnavailableError,
)


@pytest.fixture
def profile_data():
    session = SessionLocal()
    actor = f"profile-test-{uuid4()}"
    profile_id = str(uuid4())
    version_id = str(uuid4())

    try:
        profile = TargetProfileModel(
            id=profile_id,
            name="Temporary gene mapping",
            created_by=actor,
            is_active=True,
        )
        session.add(profile)
        session.flush()

        version = TargetProfileVersionModel(
            id=version_id,
            profile_id=profile_id,
            version=1,
            target_kind="gene_identifier_mapping",
            source_format="NDJSON",
            extraction_config={},
            fields=[
                {
                    "name": "gene_symbol",
                    "data_type": "string",
                    "required": True,
                    "nullable": False,
                }
            ],
            mappings=[
                {
                    "source_field": "symbol",
                    "target_field": "gene_symbol",
                }
            ],
            validation_rules=[],
            is_active=True,
            created_by=actor,
        )
        session.add(version)
        session.flush()

        profile.active_version_id = version_id
        session.flush()

        yield (
            session,
            TargetProfileRepository(session),
            actor,
            profile,
            version,
        )
    finally:
        session.rollback()
        session.close()


def test_reads_profile_and_version(profile_data):
    _, repository, _, profile, version = profile_data

    assert repository.get_profile(profile.id).id == profile.id
    assert repository.get_version(version.id).id == version.id

    versions = repository.list_versions(profile.id)
    assert [item.id for item in versions] == [version.id]


def test_creator_filter_and_pagination(profile_data):
    _, repository, actor, profile, _ = profile_data

    records = repository.list_profiles(
        created_by=actor,
        limit=1,
        offset=0,
    )
    assert [item.id for item in records] == [profile.id]

    assert repository.list_profiles(
        created_by=actor,
        limit=1,
        offset=1,
    ) == []

    assert repository.list_profiles(
        created_by=f"another-{uuid4()}",
    ) == []


def test_active_version_resolves(profile_data):
    _, repository, _, _, version = profile_data

    result = repository.resolve_active_version(version.id)

    assert result.id == version.id
    assert result.target_kind == "gene_identifier_mapping"


def test_inactive_version_blocks_new_selection(profile_data):
    session, repository, _, _, version = profile_data
    version.is_active = False
    session.flush()

    with pytest.raises(TargetProfileInactiveError):
        repository.resolve_active_version(version.id)

    # Historical lookup must still find an inactive version.
    assert repository.get_version(version.id).id == version.id


def test_inactive_profile_blocks_new_selection(profile_data):
    session, repository, _, profile, version = profile_data
    profile.is_active = False
    session.flush()

    with pytest.raises(TargetProfileInactiveError):
        repository.resolve_active_version(version.id)


def test_missing_version_is_reported(profile_data):
    _, repository, _, _, _ = profile_data

    with pytest.raises(TargetProfileUnavailableError):
        repository.resolve_active_version(uuid4())


def test_invalid_pagination_is_rejected(profile_data):
    _, repository, actor, profile, _ = profile_data

    with pytest.raises(ValueError):
        repository.list_profiles(created_by=actor, limit=201)

    with pytest.raises(ValueError):
        repository.list_versions(profile.id, offset=-1)


def make_temporary_job(session, actor, *, status="received"):
    dataset = Dataset(
        name=f"temporary-{uuid4()}",
        owner=actor,
    )
    session.add(dataset)
    session.flush()

    file_asset = FileAsset(
        dataset_id=dataset.id,
        original_filename="temporary.csv",
        stored_filename=f"{uuid4()}.csv",
        file_size=1,
        checksum_sha256="0" * 64,
        source_format="csv",
        parser_version="csv-v1",
    )
    session.add(file_asset)
    session.flush()

    job = IngestionJob(
        job_id=str(uuid4()),
        file_id=file_asset.id,
        status=status,
    )
    session.add(job)
    session.flush()

    return job


def test_job_binding_persists_version(profile_data):
    session, repository, actor, _, version = profile_data
    job = make_temporary_job(session, actor)

    repository.bind_job_version(job.job_id, version.id)
    session.expire(job)

    assert job.target_profile_version_id == version.id
    assert repository.get_job_version(job.job_id).id == version.id


def test_job_cannot_switch_profile_version(profile_data):
    session, repository, actor, _, version = profile_data
    job = make_temporary_job(session, actor)
    repository.bind_job_version(job.job_id, version.id)

    with pytest.raises(TargetProfileIntegrityError):
        repository.bind_job_version(job.job_id, uuid4())

    assert job.target_profile_version_id == version.id


def test_pinned_version_survives_deactivation(profile_data):
    session, repository, actor, profile, version = profile_data
    job = make_temporary_job(session, actor)
    repository.bind_job_version(job.job_id, version.id)

    version.is_active = False
    profile.is_active = False
    job.status = "failed"
    session.flush()

    assert repository.get_job_version(job.job_id).id == version.id
    assert (
        repository.bind_job_version(job.job_id, version.id).id
        == version.id
    )


def test_initial_binding_requires_active_version(profile_data):
    session, repository, actor, _, version = profile_data
    job = make_temporary_job(session, actor)
    version.is_active = False
    session.flush()

    with pytest.raises(TargetProfileInactiveError):
        repository.bind_job_version(job.job_id, version.id)

    assert job.target_profile_version_id is None


def test_initial_binding_cannot_follow_queueing(profile_data):
    session, repository, actor, _, version = profile_data
    job = make_temporary_job(session, actor, status="queued")

    with pytest.raises(TargetProfileIntegrityError):
        repository.bind_job_version(job.job_id, version.id)

    assert job.target_profile_version_id is None


def make_scientific_job(profile_data):
    from app.models.database_models import (
        SchemaConfiguration,
        SchemaConfigurationVersion,
    )

    session, _, actor, _, version = profile_data

    configuration = SchemaConfiguration(
        id=str(uuid4()),
        name=f"temporary-schema-{uuid4()}",
        created_by=actor,
    )
    session.add(configuration)
    session.flush()

    schema = SchemaConfigurationVersion(
        id=str(uuid4()),
        configuration_id=configuration.id,
        version_number=1,
        format="NDJSON",
        created_by=actor,
    )
    session.add(schema)
    session.flush()

    job = make_temporary_job(session, actor)
    job.schema_configuration_version_id = schema.id
    job.target_profile_version_id = version.id
    session.flush()

    return job, schema, version


def test_scientific_typed_insert(profile_data):
    from uuid import UUID

    from sqlalchemy import select

    from app.models.database_models import GeneIdentifierMappingRecord
    from app.services.scientific_target_repository import (
        ScientificTargetRepository,
    )
    from app.services.typed_batch_writer_contract import TypedBatchRecord

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)
    repository = ScientificTargetRepository(session)

    count = repository.stage_typed_records(
        job_id=UUID(job.job_id),
        batch_number=1,
        schema_configuration_version_id=UUID(schema.id),
        target_profile_version_id=UUID(version.id),
        records=[
            TypedBatchRecord(
                source_record_number=1,
                source_line=1,
                values={
                    "chromosome": "X",
                    "start_position": 148663309,
                    "end_position": 148669116,
                    "gene_symbol": "MAGEA9B",
                    "ensembl_id": "ENSG00000123584",
                },
            )
        ],
    )

    row = session.scalar(
        select(GeneIdentifierMappingRecord).where(
            GeneIdentifierMappingRecord.job_id == job.job_id
        )
    )

    assert count == 1
    assert row is not None
    assert row.chromosome == "X"
    assert row.gene_symbol == "MAGEA9B"
    assert row.target_profile_version_id == version.id
    assert row.source_record_number == 1


def test_scientific_insert_rejects_version_mismatch(profile_data):
    from uuid import UUID

    from app.services.scientific_target_repository import (
        ScientificTargetIntegrityError,
        ScientificTargetRepository,
    )
    from app.services.typed_batch_writer_contract import TypedBatchRecord

    session = profile_data[0]
    job, schema, _ = make_scientific_job(profile_data)

    with pytest.raises(ScientificTargetIntegrityError):
        ScientificTargetRepository(session).stage_typed_records(
            job_id=UUID(job.job_id),
            batch_number=1,
            schema_configuration_version_id=UUID(schema.id),
            target_profile_version_id=uuid4(),
            records=[
                TypedBatchRecord(
                    source_record_number=1,
                    source_line=1,
                    values={},
                )
            ],
        )


def test_scientific_decimal_round_trip(profile_data):
    from decimal import Decimal
    from uuid import UUID

    from sqlalchemy import select

    from app.models.database_models import HugeRareRecord
    from app.services.scientific_target_repository import (
        ScientificTargetRepository,
    )
    from app.services.typed_batch_writer_contract import TypedBatchRecord

    session = profile_data[0]

    # This temporary fixture has not been committed or used by a job.
    version = profile_data[4]
    version.target_kind = "huge_rare"
    session.flush()

    job, schema, version = make_scientific_job(profile_data)
    exact_value = Decimal("0.6937300000000001")

    ScientificTargetRepository(session).stage_typed_records(
        job_id=UUID(job.job_id),
        batch_number=1,
        schema_configuration_version_id=UUID(schema.id),
        target_profile_version_id=UUID(version.id),
        records=[
            TypedBatchRecord(
                source_record_number=1,
                source_line=1,
                values={
                    "gene_symbol": "HIF3A",
                    "phenotype": "2hrG",
                    "pvalue": Decimal("0.8865548496821851"),
                    "beta": exact_value,
                    "z": Decimal("0.1426648862691949"),
                    "std_err": Decimal("-1.1861374519859635"),
                    "v": Decimal("23.64540529551654"),
                    "bf_rare": Decimal("1.0"),
                },
            )
        ],
    )

    row = session.scalar(
        select(HugeRareRecord).where(
            HugeRareRecord.job_id == job.job_id
        )
    )

    assert row is not None
    assert row.beta == exact_value
    assert row.std_err == Decimal("-1.1861374519859635")


def test_mixed_typed_rejected_batch(profile_data):
    from uuid import UUID

    from sqlalchemy import select

    from app.models.database_models import (
        GeneIdentifierMappingRecord,
        RejectedRecord,
        ValidationError,
    )
    from app.services.scientific_target_repository import (
        ScientificTargetRepository,
    )
    from app.services.typed_batch_writer_contract import (
        RejectedBatchRecord,
        TypedBatchRecord,
    )
    from app.services.typed_batch_writer_service import (
        RepositoryTypedBatchWriter,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)

    writer = RepositoryTypedBatchWriter(
        ScientificTargetRepository(session)
    )
    result = writer.stage_batch(
        job_id=UUID(job.job_id),
        batch_number=1,
        schema_configuration_version_id=UUID(schema.id),
        target_profile_version_id=UUID(version.id),
        accepted_records=[
            TypedBatchRecord(
                source_record_number=1,
                source_line=1,
                values={
                    "chromosome": "X",
                    "start_position": 148663309,
                    "end_position": 148669116,
                    "gene_symbol": "MAGEA9B",
                    "ensembl_id": "ENSG00000123584",
                },
            )
        ],
        rejected_records=[
            RejectedBatchRecord(
                source_record_number=2,
                source_line=2,
                record_data={"symbol": ""},
                errors=[
                    {
                        "reason_code": "REQUIRED_FIELD",
                        "field_path": "symbol",
                        "message": "Gene symbol is required",
                    }
                ],
            )
        ],
    )

    assert result.staged_typed_records == 1
    assert result.staged_rejected_records == 1

    assert session.scalar(
        select(GeneIdentifierMappingRecord.id).where(
            GeneIdentifierMappingRecord.job_id == job.job_id
        )
    ) is not None

    rejection = session.scalar(
        select(RejectedRecord).where(
            RejectedRecord.job_id == job.job_id
        )
    )
    assert rejection is not None
    assert rejection.row_number == 2

    error = session.scalar(
        select(ValidationError).where(
            ValidationError.job_id == job.job_id
        )
    )
    assert error is not None
    assert error.reason_code == "REQUIRED_FIELD"


def test_typed_rows_rollback_when_rejection_fails(profile_data):
    from uuid import UUID

    from sqlalchemy import select

    from app.models.database_models import GeneIdentifierMappingRecord
    from app.services.scientific_target_repository import (
        ScientificTargetRepository,
    )
    from app.services.typed_batch_writer_contract import (
        RejectedBatchRecord,
        TypedBatchRecord,
    )
    from app.services.typed_batch_writer_service import (
        RepositoryTypedBatchWriter,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)

    with pytest.raises(ValueError), session.begin_nested():
        writer = RepositoryTypedBatchWriter(
            ScientificTargetRepository(session)
        )
        writer.stage_batch(
            job_id=UUID(job.job_id),
            batch_number=1,
            schema_configuration_version_id=UUID(schema.id),
            target_profile_version_id=UUID(version.id),
            accepted_records=[
                TypedBatchRecord(
                    source_record_number=1,
                    source_line=1,
                    values={
                        "chromosome": "1",
                        "start_position": 100,
                        "end_position": 200,
                        "gene_symbol": "TEST",
                        "ensembl_id": "TEST-ID",
                    },
                )
            ],
            rejected_records=[
                RejectedBatchRecord(
                    source_record_number=2,
                    source_line=2,
                    record_data={"symbol": ""},
                    errors=[
                        {
                            "reason_code": "",
                            "message": "Invalid reason code",
                        }
                    ],
                )
            ],
        )

    assert session.scalar(
        select(GeneIdentifierMappingRecord.id).where(
            GeneIdentifierMappingRecord.job_id == job.job_id
        )
    ) is None


def test_skipped_record_staging_and_replay(profile_data):
    from sqlalchemy import func, select

    from app.models.database_models import SkippedSourceRecord
    from app.services.skipped_record_service import (
        SkippedBatchRecord,
        stage_skipped_records,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)

    records = [
        SkippedBatchRecord(
            source_record_number=2,
            source_line=3,
            reason_code="MISSING_GWAS_FIELDS",
            message="All four required GWAS source fields are missing",
        )
    ]
    arguments = {
        "job_id": job.job_id,
        "batch_number": 1,
        "schema_configuration_version_id": schema.id,
        "target_profile_version_id": version.id,
        "records": records,
    }

    assert stage_skipped_records(session, **arguments) == 1
    assert stage_skipped_records(session, **arguments) == 1

    count = session.scalar(
        select(func.count())
        .select_from(SkippedSourceRecord)
        .where(SkippedSourceRecord.job_id == job.job_id)
    )
    assert count == 1

    # Staging alone must not advance progress.
    session.refresh(job)
    assert job.skipped_records == 0
    assert job.processed_records == 0


def test_conflicting_skip_replay_is_rejected(profile_data):
    from app.services.scientific_target_repository import (
        ScientificTargetIntegrityError,
    )
    from app.services.skipped_record_service import (
        SkippedBatchRecord,
        stage_skipped_records,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)

    arguments = {
        "job_id": job.job_id,
        "batch_number": 1,
        "schema_configuration_version_id": schema.id,
        "target_profile_version_id": version.id,
    }

    stage_skipped_records(
        session,
        **arguments,
        records=[
            SkippedBatchRecord(2, 3, "MISSING_GWAS_FIELDS", "Missing fields")
        ],
    )

    with pytest.raises(ScientificTargetIntegrityError):
        stage_skipped_records(
            session,
            **arguments,
            records=[
                SkippedBatchRecord(2, 3, "OTHER_REASON", "Different reason")
            ],
        )


def scientific_batch_arguments(job, schema, version):
    from app.services.skipped_record_service import SkippedBatchRecord
    from app.services.typed_batch_writer_contract import (
        RejectedBatchRecord,
        TypedBatchRecord,
    )

    return {
        "job_id": job.job_id,
        "batch_number": 1,
        "schema_configuration_version_id": schema.id,
        "target_profile_version_id": version.id,
        "last_record_index": 3,
        "last_source_line": 4,
        "accepted_records": [
            TypedBatchRecord(
                source_record_number=1,
                source_line=2,
                values={
                    "chromosome": "1",
                    "start_position": 100,
                    "end_position": 200,
                    "gene_symbol": "TEST",
                    "ensembl_id": "TEST-ID",
                },
            )
        ],
        "rejected_records": [
            RejectedBatchRecord(
                source_record_number=2,
                source_line=3,
                record_data={"symbol": ""},
                errors=[
                    {
                        "reason_code": "REQUIRED_FIELD",
                        "field_path": "symbol",
                        "message": "Gene symbol is required",
                    }
                ],
            )
        ],
        "skipped_records": [
            SkippedBatchRecord(
                source_record_number=3,
                source_line=4,
                reason_code="MISSING_GWAS_FIELDS",
                message="All four required GWAS fields are missing",
            )
        ],
    }


def test_scientific_batch_updates_checkpoint(profile_data):
    from app.services.scientific_batch_service import (
        stage_scientific_batch,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)

    checkpoint = stage_scientific_batch(
        session,
        **scientific_batch_arguments(job, schema, version),
    )
    session.refresh(job)

    assert job.processed_records == 3
    assert job.accepted_records == 1
    assert job.rejected_records == 1
    assert job.skipped_records == 1
    assert job.error_count == 1
    assert job.current_batch == 1

    assert checkpoint.last_record_index == 3
    assert checkpoint.last_source_line == 4
    assert checkpoint.processed_records == 3
    assert checkpoint.accepted_records == 1
    assert checkpoint.rejected_records == 1
    assert checkpoint.skipped_records == 1
    assert checkpoint.error_count == 1


def test_scientific_batch_failure_rolls_back_everything(
    profile_data,
    monkeypatch,
):
    from sqlalchemy import func, select

    from app.models.database_models import (
        GeneIdentifierMappingRecord,
        JobCheckpoint,
        RejectedRecord,
        SkippedSourceRecord,
        ValidationError,
    )
    from app.services import scientific_batch_service

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)

    def fail_skip_staging(*args, **kwargs):
        raise RuntimeError("Injected skip staging failure")

    monkeypatch.setattr(
        scientific_batch_service,
        "stage_skipped_records",
        fail_skip_staging,
    )

    with pytest.raises(RuntimeError, match="Injected skip"):
        scientific_batch_service.stage_scientific_batch(
            session,
            **scientific_batch_arguments(job, schema, version),
        )

    session.refresh(job)

    assert job.processed_records == 0
    assert job.accepted_records == 0
    assert job.rejected_records == 0
    assert job.skipped_records == 0
    assert job.error_count == 0
    assert job.current_batch == 0

    for model in (
        GeneIdentifierMappingRecord,
        RejectedRecord,
        ValidationError,
        SkippedSourceRecord,
        JobCheckpoint,
    ):
        count = session.scalar(
            select(func.count())
            .select_from(model)
            .where(model.job_id == job.job_id)
        )
        assert count == 0, model.__tablename__


def test_checkpointed_batch_cannot_advance_twice(profile_data):
    from app.services.scientific_batch_service import (
        ScientificBatchAlreadyCommittedError,
        stage_scientific_batch,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)
    arguments = scientific_batch_arguments(job, schema, version)

    stage_scientific_batch(session, **arguments)

    with pytest.raises(ScientificBatchAlreadyCommittedError):
        stage_scientific_batch(session, **arguments)

    session.refresh(job)
    assert job.processed_records == 3
    assert job.current_batch == 1


def test_batch_classifications_must_be_disjoint(profile_data):
    from dataclasses import replace

    from app.services.scientific_batch_service import (
        stage_scientific_batch,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)
    arguments = scientific_batch_arguments(job, schema, version)

    arguments["skipped_records"] = [
        replace(
            arguments["skipped_records"][0],
            source_record_number=1,
        )
    ]

    with pytest.raises(ValueError, match="disjoint"):
        stage_scientific_batch(session, **arguments)

    session.refresh(job)
    assert job.processed_records == 0


def test_second_batch_uses_cumulative_counts(profile_data):
    from dataclasses import replace

    from app.services.scientific_batch_service import (
        stage_scientific_batch,
    )

    session = profile_data[0]
    job, schema, version = make_scientific_job(profile_data)
    first = scientific_batch_arguments(job, schema, version)

    stage_scientific_batch(session, **first)

    second = {
        **first,
        "batch_number": 2,
        "last_record_index": 4,
        "last_source_line": 5,
        "accepted_records": [
            replace(
                first["accepted_records"][0],
                source_record_number=4,
                source_line=5,
            )
        ],
        "rejected_records": [],
        "skipped_records": [],
    }

    checkpoint = stage_scientific_batch(session, **second)
    session.refresh(job)

    assert job.processed_records == 4
    assert job.accepted_records == 2
    assert job.rejected_records == 1
    assert job.skipped_records == 1
    assert job.error_count == 1
    assert job.current_batch == 2

    assert checkpoint.processed_records == 4
    assert checkpoint.accepted_records == 2
    assert checkpoint.last_record_index == 4


def test_scientific_result_page_is_bounded(profile_data):
    from app.auth.authorization_contract import Principal
    from app.services.scientific_batch_service import (
        stage_scientific_batch,
    )
    from app.services.scientific_result_reader import ScientificResultReader

    session, _, actor, _, _ = profile_data
    job, schema, version = make_scientific_job(profile_data)

    stage_scientific_batch(
        session,
        **scientific_batch_arguments(job, schema, version),
    )

    reader = ScientificResultReader(session)
    principal = Principal(sub=actor, role="VIEWER")

    page = reader.get_page(principal, job.job_id, limit=1, offset=0)

    assert page["total"] == 1
    assert page["limit"] == 1
    assert page["offset"] == 0
    assert len(page["records"]) == 1
    assert page["records"][0]["values"]["gene_symbol"] == "TEST"

    later = reader.get_page(principal, job.job_id, limit=1, offset=1)
    assert later["total"] == 1
    assert later["records"] == []


def test_scientific_results_deny_unrelated_viewer(profile_data):
    from fastapi import HTTPException

    from app.auth.authorization_contract import Principal
    from app.services.scientific_result_reader import ScientificResultReader

    session = profile_data[0]
    job, _, _ = make_scientific_job(profile_data)

    with pytest.raises(HTTPException) as error:
        ScientificResultReader(session).get_page(
            Principal(sub=f"unrelated-{uuid4()}", role="VIEWER"),
            job.job_id,
        )

    assert error.value.status_code == 404


def test_scientific_results_allow_explicit_read_grant(profile_data):
    from app.auth.authorization_contract import Principal
    from app.models.database_models import DatasetPermission, FileAsset
    from app.services.scientific_result_reader import ScientificResultReader

    session, _, actor, _, _ = profile_data
    job, _, _ = make_scientific_job(profile_data)
    asset = session.get(FileAsset, job.file_id)
    viewer = f"granted-{uuid4()}"

    session.add(
        DatasetPermission(
            dataset_id=asset.dataset_id,
            subject=viewer,
            permission="READ",
            granted_by=actor,
        )
    )
    session.flush()

    page = ScientificResultReader(session).get_page(
        Principal(sub=viewer, role="VIEWER"),
        job.job_id,
    )

    assert page["total"] == 0
    assert page["records"] == []
