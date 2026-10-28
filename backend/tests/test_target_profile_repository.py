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
