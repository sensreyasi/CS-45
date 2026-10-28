"""Database-backed authorization and evidence-linking regression tests."""

from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.auth.authorization_contract import Principal
from app.database.connection import SessionLocal
from app.models.database_models import (
    Dataset,
    FileAsset,
    GeneIdentifierMappingRecord,
    IngestionJob,
    SchemaConfiguration,
    SchemaConfigurationVersion,
    TargetProfileModel,
    TargetProfileVersionModel,
)
from app.models.scientific_relationship_models import ScientificGeneMappingLink
from app.services.scientific_relationship_service import (
    ScientificRelationshipIntegrityError,
    ScientificRelationshipService,
)


@pytest.fixture
def context():
    session = SessionLocal()
    actor = f"relationship-test-{uuid4().hex}"
    try:
        dataset = Dataset(name="relationship-test", owner=actor)
        session.add(dataset)
        session.flush()

        asset = FileAsset(
            dataset_id=dataset.id,
            original_filename="genes.ndjson",
            stored_filename=f"test-{uuid4().hex}.ndjson",
            file_size=100,
            checksum_sha256="a" * 64,
            source_format="ndjson",
            parser_version="ndjson-v1",
        )
        configuration = SchemaConfiguration(
            id=str(uuid4()), name=actor, created_by=actor, is_active=True,
        )
        profile = TargetProfileModel(
            id=str(uuid4()), name=actor, created_by=actor, is_active=True,
        )
        session.add_all([asset, configuration, profile])
        session.flush()

        schema = SchemaConfigurationVersion(
            id=str(uuid4()),
            configuration_id=configuration.id,
            version_number=1,
            format="NDJSON",
            has_header=False,
            encoding="utf-8",
            validation_rules=[],
            transformations=[],
            is_active=True,
            created_by=actor,
        )
        version = TargetProfileVersionModel(
            id=str(uuid4()),
            profile_id=profile.id,
            version=1,
            target_kind="gene_identifier_mapping",
            source_format="NDJSON",
            extraction_config={},
            fields=[{"name": "gene_symbol", "data_type": "string"}],
            mappings=[],
            validation_rules=[],
            is_active=True,
            created_by=actor,
        )
        session.add_all([schema, version])
        session.flush()

        job = IngestionJob(
            job_id=str(uuid4()),
            file_id=asset.id,
            schema_configuration_version_id=schema.id,
            target_profile_version_id=version.id,
            status="completed",
            total_records=1,
            processed_records=1,
            accepted_records=1,
        )
        session.add(job)
        session.flush()

        source = GeneIdentifierMappingRecord(
            job_id=job.job_id,
            schema_configuration_version_id=schema.id,
            target_profile_version_id=version.id,
            source_record_number=1,
            source_line=1,
            batch_number=1,
            chromosome="1",
            start_position=1227770,
            end_position=1244989,
            gene_symbol="ACAP3",
            ensembl_id="ENSG00000131584",
        )
        session.add(source)
        session.flush()

        service = ScientificRelationshipService(
            session, Principal(sub=actor, role="ADMIN")
        )
        collection, run = service.create_analysis(
            collection_name=actor, run_key="analysis-one",
        )
        yield SimpleNamespace(
            session=session,
            actor=actor,
            service=service,
            collection=collection,
            run=run,
            job=job,
            source=source,
            version=version,
        )
    finally:
        session.rollback()
        session.close()


def register(context):
    return context.service.register_job(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        job_id=context.job.job_id,
    )


def link(context):
    return context.service.link_gene_mapping(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        source_record_id=context.source.id,
    )


def test_requires_explicit_source_job_membership(context):
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        link(context)


def test_registration_and_linking_are_idempotent_without_commits(context):
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first_membership = register(context)
        second_membership = register(context)
        first = link(context)
        second = link(context)

    assert first_membership is second_membership
    assert first.id == second.id
    count = context.session.scalar(
        select(func.count()).select_from(ScientificGeneMappingLink).where(
            ScientificGeneMappingLink.collection_id == context.collection.id
        )
    )
    assert count == 1


def test_viewer_cannot_create_analysis(context):
    service = ScientificRelationshipService(
        context.session, Principal(sub=context.actor, role="VIEWER")
    )
    with pytest.raises(HTTPException) as error:
        service.create_analysis(
            collection_name="forbidden", run_key="forbidden"
        )
    assert error.value.status_code == 403


def test_another_administrator_cannot_write_collection(context):
    service = ScientificRelationshipService(
        context.session,
        Principal(sub=f"other-{uuid4().hex}", role="ADMIN"),
    )
    with pytest.raises(HTTPException) as error:
        service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=context.job.job_id,
        )
    assert error.value.status_code == 404


def test_incomplete_job_cannot_be_registered(context):
    context.job.status = "processing"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="completed"
    ):
        register(context)


def test_wrong_target_kind_cannot_supply_gene_mapping_evidence(context):
    register(context)
    context.version.target_kind = "huge_common"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        link(context)


def test_mismatched_source_schema_is_rejected_before_writing(context):
    register(context)
    # Deliberately inconsistent in-memory input; never flush this mutation.
    context.source.schema_configuration_version_id = str(uuid4())
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        link(context)

def make_results_source(context, kind, *, register_job=True, **overrides):
    from decimal import Decimal

    from app.models import database_models as db

    session = context.session
    configuration = db.SchemaConfiguration(
        id=str(uuid4()),
        name=f"results-{uuid4().hex}",
        created_by=context.actor,
        is_active=True,
    )
    profile = db.TargetProfileModel(
        id=str(uuid4()),
        name=f"results-{uuid4().hex}",
        created_by=context.actor,
        is_active=True,
    )
    asset = db.FileAsset(
        dataset_id=context.job.file_asset.dataset_id,
        original_filename="results.csv",
        stored_filename=f"results-{uuid4().hex}.csv",
        file_size=100,
        checksum_sha256="b" * 64,
        source_format="csv",
        parser_version="csv-v1",
    )
    session.add_all([configuration, profile, asset])
    session.flush()

    schema = db.SchemaConfigurationVersion(
        id=str(uuid4()),
        configuration_id=configuration.id,
        version_number=1,
        format="CSV",
        delimiter=",",
        has_header=True,
        encoding="utf-8",
        validation_rules=[],
        transformations=[],
        is_active=True,
        created_by=context.actor,
    )
    version = db.TargetProfileVersionModel(
        id=str(uuid4()),
        profile_id=profile.id,
        version=1,
        target_kind=kind,
        source_format="CSV",
        extraction_config={},
        fields=[{"name": "gene_symbol", "data_type": "string"}],
        mappings=[],
        validation_rules=[],
        is_active=True,
        created_by=context.actor,
    )
    session.add_all([schema, version])
    session.flush()

    job = db.IngestionJob(
        job_id=str(uuid4()),
        file_id=asset.id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        status="completed",
        total_records=1,
        processed_records=1,
        accepted_records=1,
    )
    session.add(job)
    session.flush()

    model = {
        "gene_summary": db.GeneSummaryRecord,
        "cluster_trait": db.ClusterTraitRecord,
        "cluster_variant_trait": db.ClusterVariantTraitRecord,
    }[kind]
    values = {
        "gene_symbol": "ACAP3",
        "cluster_label": "0.0",
        "phenotype": "SBP",
    }
    if kind == "cluster_variant_trait":
        values.update({
            "chromosome": "1",
            "snp": "rs12103",
            "position": 1247494,
            "standard_beta_hat": Decimal("0.1"),
            "beta_hat": Decimal("0.1"),
            "sample_size": Decimal("1723019.9999999998"),
            "sample_size_source": "1723019.9999999998",
            "pval": Decimal("0.01"),
        })
    values.update(overrides)
    row = model(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=2,
        batch_number=1,
        **values,
    )
    session.add(row)
    session.flush()

    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return row


def gene_evidence(context):
    register(context)
    return link(context)


def results_link(context, row, kind, evidence):
    return context.service.link_results_observation(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        target_kind=kind,
        source_record_id=row.id,
        gene_mapping_link_id=evidence.id,
    )


@pytest.mark.parametrize("kind", [
    "gene_summary", "cluster_trait", "cluster_variant_trait",
])
def test_results_link_is_idempotent(context, kind):
    evidence = gene_evidence(context)
    source = make_results_source(context, kind)

    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = results_link(context, source, kind, evidence)
        second = results_link(context, source, kind, evidence)

    assert first.id == second.id
    assert first.source_record_id == source.id
    assert first.analysis_run_id == context.run.id


def test_summary_and_raw_results_share_gene_specific_cluster(context):
    evidence = gene_evidence(context)
    links = [
        results_link(
            context,
            make_results_source(context, kind),
            kind,
            evidence,
        )
        for kind in (
            "gene_summary", "cluster_trait", "cluster_variant_trait"
        )
    ]
    assert len({row.cluster_id for row in links}) == 1
    assert len({row.phenotype_id for row in links}) == 1


def test_one_snp_can_link_to_multiple_phenotypes(context):
    evidence = gene_evidence(context)
    kind = "cluster_variant_trait"
    first = results_link(
        context, make_results_source(context, kind), kind, evidence
    )
    second = results_link(
        context,
        make_results_source(context, kind, phenotype="PulsePress"),
        kind,
        evidence,
    )
    assert first.cluster_id == second.cluster_id
    assert first.variant_id == second.variant_id
    assert first.phenotype_id != second.phenotype_id


def test_conflicting_snp_coordinates_are_rejected(context):
    evidence = gene_evidence(context)
    kind = "cluster_variant_trait"
    results_link(
        context, make_results_source(context, kind), kind, evidence
    )
    conflicting = make_results_source(context, kind, position=1247495)

    with pytest.raises(
        ScientificRelationshipIntegrityError, match="conflicting coordinate"
    ):
        results_link(context, conflicting, kind, evidence)


def test_results_require_registered_source_job(context):
    evidence = gene_evidence(context)
    source = make_results_source(
        context, "gene_summary", register_job=False
    )
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        results_link(context, source, "gene_summary", evidence)


def test_wrong_gene_evidence_is_rejected(context):
    evidence = gene_evidence(context)
    source = make_results_source(
        context, "gene_summary", gene_symbol="DIFFERENT-GENE"
    )
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="does not match"
    ):
        results_link(context, source, "gene_summary", evidence)


def test_chromosome_mismatch_is_rejected(context):
    evidence = gene_evidence(context)
    kind = "cluster_variant_trait"
    source = make_results_source(context, kind, chromosome="2")
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="chromosome"
    ):
        results_link(context, source, kind, evidence)


def test_gene_evidence_from_another_run_is_rejected(context):
    _, other_run = context.service.create_analysis(
        collection_name=context.actor,
        run_key="different-analysis",
    )
    context.service.register_job(
        collection_id=context.collection.id,
        analysis_run_id=other_run.id,
        job_id=context.job.job_id,
    )
    evidence = context.service.link_gene_mapping(
        collection_id=context.collection.id,
        analysis_run_id=other_run.id,
        source_record_id=context.source.id,
    )
    source = make_results_source(context, "gene_summary")

    with pytest.raises(
        ScientificRelationshipIntegrityError, match="selected analysis"
    ):
        results_link(context, source, "gene_summary", evidence)
