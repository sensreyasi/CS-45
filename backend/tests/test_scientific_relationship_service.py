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

def make_annotation_source(context, *, register_job=True, **overrides):
    from app.models import database_models as db

    # Reuse the fixture's metadata factory, then replace its placeholder
    # observation with a JSON annotation before exercising the service.
    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "JSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = "gene_annotations"
    version.source_format = "JSON"
    job.file_asset.original_filename = "annotations.json"
    job.file_asset.stored_filename = f"test-{uuid4().hex}.json"
    job.file_asset.source_format = "json"
    job.file_asset.parser_version = "json-v1"

    values = {
        "source_gene_key": "ACAP3",
        "gene_symbol": "ACAP3",
        "source_base_url": "https://example.org/gene",
        "extracted_at_unix": 1767878500,
        "function_summary": "Supplied annotation",
        "ensembl_gene_id": "ENSG00000131584",
        "coding_sequence": "1:1227756-1244989",
        "length_bp": 17234,
        "source_assembly": "GRCh37",
        "alternative_names": ["CENTB5"],
        "gene_sources": ["Ensembl"],
        "record_fields_present": [
            "gene", "function_summary", "info", "extracted_at_unix",
        ],
        "info_fields_present": [
            "ensembl_gene_id", "coding_sequence", "length_bp",
            "assembly", "alternative_names", "gene_sources",
        ],
    }
    values.update(overrides)
    source = db.GeneAnnotationRecord(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=None,
        batch_number=1,
        **values,
    )
    session.add(source)
    session.flush()

    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def annotation_link(context, source):
    return context.service.link_gene_annotation(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        source_record_id=source.id,
    )


def test_annotation_reuses_supplied_ensembl_identity(context):
    evidence = gene_evidence(context)
    source = make_annotation_source(context)

    result = annotation_link(context, source)

    assert result.gene_id == evidence.gene_id
    assert result.resolution_method == "source_ensembl"
    assert source.coding_sequence == "1:1227756-1244989"
    assert context.source.start_position == 1227770


@pytest.mark.parametrize("accession", [None, "", "   "])
def test_annotation_without_ensembl_never_guesses_from_symbol(
    context, accession,
):
    gene_evidence(context)
    source = make_annotation_source(context, ensembl_gene_id=accession)

    result = annotation_link(context, source)

    assert result.gene_id is None
    assert result.resolution_method == "unresolved"
    assert result.resolution_note
    assert source.ensembl_gene_id == accession


def test_annotation_source_error_is_preserved_and_unresolved(context):
    source = make_annotation_source(
        context,
        source_gene_key="AAED1",
        gene_symbol="AAED1",
        ensembl_gene_id=None,
        function_summary=None,
        source_error="No MyGene.info hit found for symbol",
    )

    result = annotation_link(context, source)

    assert result.gene_id is None
    assert result.resolution_method == "unresolved"
    assert source.source_error == "No MyGene.info hit found for symbol"


def test_annotation_linking_is_idempotent_without_commits(context):
    source = make_annotation_source(context)

    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = annotation_link(context, source)
        second = annotation_link(context, source)

    assert first.id == second.id
    assert first.gene_id == second.gene_id


def test_annotation_requires_explicit_job_membership(context):
    source = make_annotation_source(context, register_job=False)

    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        annotation_link(context, source)


def test_annotation_with_wrong_target_lineage_is_rejected(context):
    from app.models.database_models import TargetProfileVersionModel

    source = make_annotation_source(context)
    version = context.session.get(
        TargetProfileVersionModel, source.target_profile_version_id
    )
    version.target_kind = "huge_common"
    context.session.flush()

    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        annotation_link(context, source)


def make_nearest_gene_source(context, *, register_job=True, **overrides):
    from app.models import database_models as db

    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "NDJSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = "nearest_genes"
    version.source_format = "NDJSON"
    job.file_asset.source_format = "ndjson"
    job.file_asset.parser_version = "ndjson-v1"

    values = {
        "variant_id": "1:1247494:A:G",
        "ensembl_gene_id": "ENSG00000131584",
    }
    values.update(overrides)
    source = db.NearestGeneRecord(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=1,
        batch_number=1,
        **values,
    )
    session.add(source)
    session.flush()

    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def nearest_gene_link(context, source):
    return context.service.link_nearest_gene(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        source_record_id=source.id,
    )


def test_nearest_gene_reuses_supplied_ensembl_identity(context):
    from app.models import scientific_relationship_models as models

    evidence = gene_evidence(context)
    source = make_nearest_gene_source(context)
    result = nearest_gene_link(context, source)

    assert result.gene_id == evidence.gene_id
    variant = context.session.get(models.ScientificVariant, result.variant_id)
    assert variant.identifier == source.variant_id
    assert variant.namespace == f"nearest_gene_run:{context.run.id}:varId"


def test_nearest_gene_link_is_idempotent_without_commits(context):
    source = make_nearest_gene_source(context)
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = nearest_gene_link(context, source)
        second = nearest_gene_link(context, source)
    assert first.id == second.id


def test_nearest_gene_requires_explicit_job_membership(context):
    source = make_nearest_gene_source(context, register_job=False)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        nearest_gene_link(context, source)


def test_nearest_gene_rejects_wrong_target_lineage(context):
    source = make_nearest_gene_source(context)
    version = context.session.get(
        TargetProfileVersionModel, source.target_profile_version_id
    )
    version.target_kind = "huge_common"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        nearest_gene_link(context, source)


def test_nearest_gene_preserves_multiple_supplied_associations(context):
    first = nearest_gene_link(context, make_nearest_gene_source(context))
    second = nearest_gene_link(
        context,
        make_nearest_gene_source(
            context, ensembl_gene_id="ENSG00000230928"
        ),
    )
    assert first.variant_id == second.variant_id
    assert first.gene_id != second.gene_id
    assert first.source_record_id != second.source_record_id


def test_nearest_gene_does_not_merge_results_snp_identity(context):
    evidence = gene_evidence(context)
    raw = make_results_source(context, "cluster_variant_trait")
    raw_link = results_link(
        context, raw, "cluster_variant_trait", evidence
    )
    nearest = nearest_gene_link(
        context, make_nearest_gene_source(context, variant_id=raw.snp)
    )
    assert nearest.gene_id == evidence.gene_id
    assert nearest.variant_id != raw_link.variant_id


def test_viewer_cannot_link_nearest_gene(context):
    source = make_nearest_gene_source(context)
    service = ScientificRelationshipService(
        context.session, Principal(sub=context.actor, role="VIEWER")
    )
    with pytest.raises(HTTPException) as error:
        service.link_nearest_gene(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            source_record_id=source.id,
        )
    assert error.value.status_code == 403


def test_other_administrator_cannot_link_nearest_gene(context):
    source = make_nearest_gene_source(context)
    service = ScientificRelationshipService(
        context.session,
        Principal(sub=f"other-{uuid4().hex}", role="ADMIN"),
    )
    with pytest.raises(HTTPException) as error:
        service.link_nearest_gene(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            source_record_id=source.id,
        )
    assert error.value.status_code == 404


def prepare_wes_batch_context(context):
    from decimal import Decimal

    from app.services.wes_ndjson_mapper import map_wes_record

    session = context.session
    session.delete(context.source)
    context.version.target_kind = "wes"
    context.job.status = "processing"
    context.job.total_records = 0
    context.job.processed_records = 0
    context.job.accepted_records = 0
    context.job.rejected_records = 0
    context.job.skipped_records = 0
    context.job.error_count = 0
    context.job.current_batch = 0
    session.flush()

    source = {
        "source": "AMP T2D-GENES",
        "phenotype": "2hrG",
        "gene": "RNF14",
        "pValue": Decimal("0.36312718816642"),
        "beta": Decimal("-1.0787"),
        "masks": [{
            "mask": "5of5",
            "pValue": Decimal("0.08628544755042822"),
            "beta": Decimal("-1.0787"),
            "stdErr": Decimal("0.6288600000000001"),
            "n": 1655,
            "combinedAF": Decimal("0.0036254"),
            "singleVariants": 4,
            "passingVariants": 5,
        }],
    }
    return map_wes_record(
        source, source_record_number=1, source_line=1
    )


def stage_test_wes_batch(context, record):
    from app.services.wes_batch_service import stage_wes_batch

    return stage_wes_batch(
        context.session,
        job_id=context.job.job_id,
        batch_number=1,
        schema_configuration_version_id=(
            context.job.schema_configuration_version_id
        ),
        target_profile_version_id=context.job.target_profile_version_id,
        last_record_index=1,
        last_source_line=1,
        accepted_records=[record],
        rejected_records=[],
    )


def test_wes_batch_stages_parent_masks_and_checkpoint_without_commit(context):
    from app.models.database_models import (
        JobCheckpoint,
        WesGeneRecord,
        WesMaskRecord,
    )

    record = prepare_wes_batch_context(context)
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Batch service must not commit"),
    ):
        stage_test_wes_batch(context, record)

    parent = context.session.scalar(
        select(WesGeneRecord).where(
            WesGeneRecord.job_id == context.job.job_id
        )
    )
    assert parent is not None
    masks = context.session.scalars(
        select(WesMaskRecord).where(WesMaskRecord.parent_id == parent.id)
    ).all()
    assert len(masks) == 1
    assert masks[0].std_err == record.masks[0]["std_err"]
    assert masks[0].mask_index == 1
    assert context.session.scalar(
        select(func.count()).select_from(JobCheckpoint).where(
            JobCheckpoint.job_id == context.job.job_id
        )
    ) == 1
    context.session.refresh(context.job)
    assert context.job.processed_records == context.job.accepted_records == 1


def test_wes_mask_failure_rolls_back_entire_batch(context):
    from sqlalchemy.exc import IntegrityError

    from app.models.database_models import (
        JobCheckpoint,
        WesGeneRecord,
        WesMaskRecord,
    )

    record = prepare_wes_batch_context(context)
    # Bypass mapper validation deliberately to exercise the SQL constraint.
    record.masks[0]["sample_size"] = -1

    with pytest.raises(IntegrityError):
        stage_test_wes_batch(context, record)

    assert context.session.scalar(
        select(func.count()).select_from(WesGeneRecord).where(
            WesGeneRecord.job_id == context.job.job_id
        )
    ) == 0
    assert context.session.scalar(
        select(func.count())
        .select_from(WesMaskRecord)
        .join(WesGeneRecord, WesGeneRecord.id == WesMaskRecord.parent_id)
        .where(WesGeneRecord.job_id == context.job.job_id)
    ) == 0
    assert context.session.scalar(
        select(func.count()).select_from(JobCheckpoint).where(
            JobCheckpoint.job_id == context.job.job_id
        )
    ) == 0
    context.session.refresh(context.job)
    assert context.job.processed_records == 0
    assert context.job.accepted_records == 0
    assert context.job.current_batch == 0

    # The session remains usable and the same source batch can succeed.
    record.masks[0]["sample_size"] = 1655
    stage_test_wes_batch(context, record)
    context.session.refresh(context.job)
    assert context.job.accepted_records == 1


def make_wes_relationship_source(context, *, register_job=True):
    from app.models import database_models as db

    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "NDJSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = "wes"
    version.source_format = "NDJSON"
    job.file_asset.source_format = "ndjson"
    job.file_asset.parser_version = "ndjson-v1"

    from decimal import Decimal

    source = db.WesGeneRecord(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=1,
        batch_number=1,
        source_name="AMP T2D-GENES",
        phenotype="2hrG",
        gene_symbol="ACAP3",
        pvalue=Decimal("0.36312718816642"),
        beta=Decimal("-1.0787"),
    )
    session.add(source)
    session.flush()
    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def wes_link(context, source, evidence=None):
    return context.service.link_wes_observation(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        source_record_id=source.id,
        gene_mapping_link_id=evidence.id if evidence else None,
    )


def test_wes_resolves_using_explicit_mapping_evidence(context):
    evidence = gene_evidence(context)
    source = make_wes_relationship_source(context)
    result = wes_link(context, source, evidence)
    assert result.gene_id == evidence.gene_id
    assert result.gene_mapping_link_id == evidence.id
    assert result.resolution_method == "gene_mapping"


def test_wes_without_evidence_remains_unresolved(context):
    gene_evidence(context)
    source = make_wes_relationship_source(context)
    result = wes_link(context, source)
    assert result.gene_id is None
    assert result.gene_mapping_link_id is None
    assert result.resolution_method == "unresolved"
    assert result.resolution_note


def test_wes_link_is_idempotent_without_commits(context):
    source = make_wes_relationship_source(context)
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = wes_link(context, source)
        second = wes_link(context, source)
    assert first.id == second.id


def test_wes_requires_explicit_job_membership(context):
    source = make_wes_relationship_source(context, register_job=False)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        wes_link(context, source)


def test_wes_rejects_wrong_gene_evidence(context):
    evidence = gene_evidence(context)
    source = make_wes_relationship_source(context)
    source.gene_symbol = "DIFFERENT-GENE"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="does not match"
    ):
        wes_link(context, source, evidence)


def test_wes_rejects_evidence_from_another_analysis(context):
    evidence = gene_evidence(context)
    source = make_wes_relationship_source(context)
    _, other_run = context.service.create_analysis(
        collection_name=context.actor, run_key="other-wes-analysis"
    )
    context.service.register_job(
        collection_id=context.collection.id,
        analysis_run_id=other_run.id,
        job_id=source.job_id,
    )
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="selected analysis"
    ):
        context.service.link_wes_observation(
            collection_id=context.collection.id,
            analysis_run_id=other_run.id,
            source_record_id=source.id,
            gene_mapping_link_id=evidence.id,
        )


def test_wes_rejects_wrong_target_lineage(context):
    source = make_wes_relationship_source(context)
    version = context.session.get(
        TargetProfileVersionModel, source.target_profile_version_id
    )
    version.target_kind = "huge_common"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        wes_link(context, source)


def test_wes_does_not_silently_replace_existing_resolution(context):
    evidence = gene_evidence(context)
    source = make_wes_relationship_source(context)
    wes_link(context, source)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="different resolution"
    ):
        wes_link(context, source, evidence)


def make_burden_relationship_source(context, *, register_job=True, **overrides):
    from app.models import database_models as db

    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "NDJSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = "burden_binning"
    version.source_format = "NDJSON"
    job.file_asset.source_format = "ndjson"
    job.file_asset.parser_version = "ndjson-v1"

    values = {
        "variant_id": "1:1247494:A:G",
        "ensembl_gene_id": "ENSG00000131584",
        "gene_symbol": "ACAP3",
        "transcript_id": "ENST-test",
        "impact": "MODERATE",
        "burden_bin_id": "0of5_1pct",
        "datatype": "TOPMed",
        "consequence_terms": ["missense_variant"],
        "record_fields_present": [
            "varId", "geneId", "geneSymbol", "transcriptId",
            "impact", "burdenBinId", "datatype", "consequenceTerms",
        ],
    }
    values.update(overrides)
    source = db.BurdenBinningRecord(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=1,
        batch_number=1,
        **values,
    )
    session.add(source)
    session.flush()
    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def burden_link(context, source):
    return context.service.link_burden_observation(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        source_record_id=source.id,
    )


def test_burden_reuses_supplied_ensembl_identity(context):
    evidence = gene_evidence(context)
    source = make_burden_relationship_source(context)
    result = burden_link(context, source)
    assert result.gene_id == evidence.gene_id


def test_burden_link_is_idempotent_without_commits(context):
    source = make_burden_relationship_source(context)
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = burden_link(context, source)
        second = burden_link(context, source)
    assert first.id == second.id


def test_burden_requires_explicit_job_membership(context):
    source = make_burden_relationship_source(context, register_job=False)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        burden_link(context, source)


def test_burden_rejects_wrong_target_lineage(context):
    source = make_burden_relationship_source(context)
    version = context.session.get(
        TargetProfileVersionModel, source.target_profile_version_id
    )
    version.target_kind = "huge_common"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        burden_link(context, source)


def test_burden_same_symbol_does_not_merge_different_ensembl_genes(context):
    first = burden_link(context, make_burden_relationship_source(context))
    second = burden_link(
        context,
        make_burden_relationship_source(
            context, ensembl_gene_id="ENSG00000230928"
        ),
    )
    assert first.gene_id != second.gene_id
    assert first.variant_id == second.variant_id


def test_burden_transcript_observations_remain_separate(context):
    first = burden_link(context, make_burden_relationship_source(context))
    second = burden_link(
        context,
        make_burden_relationship_source(context, transcript_id="ENST-other"),
    )
    assert first.gene_id == second.gene_id
    assert first.variant_id == second.variant_id
    assert first.source_record_id != second.source_record_id


def test_burden_variant_is_not_automatically_merged_with_nearest_gene(context):
    burden_source = make_burden_relationship_source(context)
    nearest_source = make_nearest_gene_source(
        context, variant_id=burden_source.variant_id
    )
    burden = burden_link(context, burden_source)
    nearest = nearest_gene_link(context, nearest_source)
    assert burden.gene_id == nearest.gene_id
    assert burden.variant_id != nearest.variant_id


def test_viewer_cannot_link_burden_observations(context):
    source = make_burden_relationship_source(context)
    service = ScientificRelationshipService(
        context.session, Principal(sub=context.actor, role="VIEWER")
    )
    with pytest.raises(HTTPException) as error:
        service.link_burden_observation(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            source_record_id=source.id,
        )
    assert error.value.status_code == 403


def make_ldsc_relationship_source(context, *, register_job=True, **overrides):
    from decimal import Decimal

    from app.models import database_models as db

    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "NDJSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = "ldsc_genetic_correlation"
    version.source_format = "NDJSON"
    job.file_asset.source_format = "ndjson"
    job.file_asset.parser_version = "ndjson-v1"

    values = {
        "phenotype": "2hrI",
        "other_phenotype": "2hrFFA",
        "ancestry": "EU",
        "project": "portal",
        "rg": Decimal("0.2646"),
        "std_err": Decimal("0.556"),
        "pvalue": Decimal("0.6341"),
    }
    values.update(overrides)
    source = db.LdscGeneticCorrelationRecord(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=1,
        batch_number=1,
        **values,
    )
    session.add(source)
    session.flush()
    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def ldsc_link(context, source):
    return context.service.link_ldsc_correlation(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        source_record_id=source.id,
    )


def test_ldsc_link_preserves_phenotype_roles(context):
    from app.models import scientific_relationship_models as models

    source = make_ldsc_relationship_source(context)
    result = ldsc_link(context, source)
    first = context.session.get(models.ScientificPhenotype, result.phenotype_id)
    second = context.session.get(
        models.ScientificPhenotype, result.other_phenotype_id
    )
    assert first.identifier == "2hrI"
    assert second.identifier == "2hrFFA"
    assert first.namespace == second.namespace == "client_results_label"


def test_ldsc_reversed_pair_keeps_reversed_roles(context):
    first = ldsc_link(context, make_ldsc_relationship_source(context))
    second = ldsc_link(
        context,
        make_ldsc_relationship_source(
            context, phenotype="2hrFFA", other_phenotype="2hrI"
        ),
    )
    assert first.phenotype_id == second.other_phenotype_id
    assert first.other_phenotype_id == second.phenotype_id
    assert first.source_record_id != second.source_record_id


def test_ldsc_ancestry_observations_remain_separate(context):
    first_source = make_ldsc_relationship_source(context, ancestry="EU")
    second_source = make_ldsc_relationship_source(context, ancestry="Mixed")
    first = ldsc_link(context, first_source)
    second = ldsc_link(context, second_source)
    assert first.phenotype_id == second.phenotype_id
    assert first.other_phenotype_id == second.other_phenotype_id
    assert first.source_record_id != second.source_record_id
    assert first_source.ancestry == "EU"
    assert second_source.ancestry == "Mixed"


def test_ldsc_link_is_idempotent_without_commits(context):
    source = make_ldsc_relationship_source(context)
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = ldsc_link(context, source)
        second = ldsc_link(context, source)
    assert first.id == second.id


def test_ldsc_requires_explicit_job_membership(context):
    source = make_ldsc_relationship_source(context, register_job=False)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        ldsc_link(context, source)


def test_ldsc_rejects_wrong_target_lineage(context):
    source = make_ldsc_relationship_source(context)
    version = context.session.get(
        TargetProfileVersionModel, source.target_profile_version_id
    )
    version.target_kind = "huge_common"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        ldsc_link(context, source)


def test_viewer_cannot_link_ldsc(context):
    source = make_ldsc_relationship_source(context)
    service = ScientificRelationshipService(
        context.session, Principal(sub=context.actor, role="VIEWER")
    )
    with pytest.raises(HTTPException) as error:
        service.link_ldsc_correlation(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            source_record_id=source.id,
        )
    assert error.value.status_code == 403


def test_other_administrator_cannot_link_ldsc(context):
    source = make_ldsc_relationship_source(context)
    service = ScientificRelationshipService(
        context.session,
        Principal(sub=f"other-{uuid4().hex}", role="ADMIN"),
    )
    with pytest.raises(HTTPException) as error:
        service.link_ldsc_correlation(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            source_record_id=source.id,
        )
    assert error.value.status_code == 404


def make_heritability_relationship_source(
    context, *, register_job=True, **overrides,
):
    from decimal import Decimal

    from app.models import database_models as db

    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "NDJSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = "ldsc_partitioned_heritability"
    version.source_format = "NDJSON"
    job.file_asset.source_format = "ndjson"
    job.file_asset.parser_version = "ndjson-v1"

    values = {
        "phenotype": "2hrG",
        "annotation": "accessible_chromatin",
        "tissue": "adipose_tissue",
        "biosample": None,
        "ancestry": "EU",
        "snps": Decimal("0.021470311595507805"),
        "h2_beta": Decimal("0.004739604674110275"),
        "h2_std_err": Decimal("0.10367808231240658"),
        "enrichment_beta": Decimal("0.22075155514286687"),
        "enrichment_std_err": Decimal("4.8289044083598185"),
        "coefficient_beta": Decimal("-4.1227205735809977E-7"),
        "coefficient_std_err": Decimal("2.2400351172857933E-7"),
        "diff_beta": Decimal("-3.0852276446826045E-8"),
        "diff_std_err": Decimal("1.9127917869614828E-7"),
        "pvalue": Decimal("0.8720242831085296"),
    }
    values.update(overrides)
    source = db.LdscPartitionedHeritabilityRecord(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=1,
        batch_number=1,
        **values,
    )
    session.add(source)
    session.flush()
    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def heritability_link(context, source):
    return context.service.link_ldsc_heritability(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        source_record_id=source.id,
    )


def test_heritability_links_supplied_phenotype(context):
    from app.models import scientific_relationship_models as models

    source = make_heritability_relationship_source(context)
    result = heritability_link(context, source)
    phenotype = context.session.get(
        models.ScientificPhenotype, result.phenotype_id
    )
    assert phenotype.identifier == source.phenotype
    assert phenotype.namespace == "client_results_label"
    assert source.biosample is None


def test_heritability_link_is_idempotent_without_commits(context):
    source = make_heritability_relationship_source(context)
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = heritability_link(context, source)
        second = heritability_link(context, source)
    assert first.id == second.id


def test_heritability_contexts_remain_separate_observations(context):
    first_source = make_heritability_relationship_source(context)
    second_source = make_heritability_relationship_source(
        context, ancestry="Mixed", tissue="liver", biosample="liver",
    )
    first = heritability_link(context, first_source)
    second = heritability_link(context, second_source)
    assert first.phenotype_id == second.phenotype_id
    assert first.source_record_id != second.source_record_id
    assert first_source.biosample is None
    assert second_source.biosample == "liver"


def test_heritability_requires_explicit_job_membership(context):
    source = make_heritability_relationship_source(context, register_job=False)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        heritability_link(context, source)


def test_heritability_rejects_wrong_target_lineage(context):
    source = make_heritability_relationship_source(context)
    version = context.session.get(
        TargetProfileVersionModel, source.target_profile_version_id
    )
    version.target_kind = "huge_common"
    context.session.flush()
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="lineage"
    ):
        heritability_link(context, source)


def test_viewer_cannot_link_heritability(context):
    source = make_heritability_relationship_source(context)
    service = ScientificRelationshipService(
        context.session, Principal(sub=context.actor, role="VIEWER")
    )
    with pytest.raises(HTTPException) as error:
        service.link_ldsc_heritability(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            source_record_id=source.id,
        )
    assert error.value.status_code == 403


def make_meta_relationship_source(
    context, kind, *, register_job=True, **overrides,
):
    from decimal import Decimal

    from app.models import database_models as db

    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "NDJSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = kind
    version.source_format = "NDJSON"
    job.file_asset.source_format = "ndjson"
    job.file_asset.parser_version = "ndjson-v1"

    values = {
        "variant_id": "10:114752503:T:C",
        "chromosome": "10",
        "position": 114752503,
        "reference_allele": "T",
        "alternate_allele": "C",
        "phenotype": "2hrG",
        "ancestry": "EU",
        "meta_type_context": "bottom-line",
        "beta": Decimal("0.13"),
        "std_err": Decimal("0.025"),
        "pvalue": Decimal("2.755E-7"),
        "sample_size": Decimal("15234.0"),
        "sample_size_source": "15234.0",
    }
    if kind == "meta_analysis_clumped":
        values.update({
            "clump_label": 3,
            "clump_start": 114752503,
            "clump_end": 114808903,
            "freq_type": "common",
            "in_meta_types": "bottom-line;min_p;largest",
            "meta_type": "bottom-line",
            "param_type": "analysis",
            "lead_snp": False,
            "alignment": Decimal("-1.0"),
        })
    values.update(overrides)
    version.extraction_config = {
        "ancestry": values["ancestry"],
        "meta_type_context": values["meta_type_context"],
    }
    model = {
        "meta_analysis_specific": db.MetaAnalysisSpecificRecord,
        "meta_analysis_clumped": db.MetaAnalysisClumpedRecord,
    }[kind]
    source = model(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=1,
        batch_number=1,
        **values,
    )
    session.add(source)
    session.flush()
    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def meta_link(context, source, kind, service=None):
    return (service or context.service).link_meta_analysis_observation(
        collection_id=context.collection.id,
        analysis_run_id=context.run.id,
        target_kind=kind,
        source_record_id=source.id,
    )


@pytest.mark.parametrize(
    "kind", ["meta_analysis_specific", "meta_analysis_clumped"]
)
def test_meta_link_preserves_identities_and_values(context, kind):
    from decimal import Decimal

    from app.models import scientific_relationship_models as models

    source = make_meta_relationship_source(context, kind)
    before = {
        column.name: getattr(source, column.name)
        for column in source.__table__.columns
    }
    result = meta_link(context, source, kind)
    variant = context.session.get(models.ScientificVariant, result.variant_id)
    phenotype = context.session.get(
        models.ScientificPhenotype, result.phenotype_id
    )
    assert variant.identifier == source.variant_id
    assert phenotype.identifier == "2hrG"
    assert phenotype.namespace == "client_results_label"
    assert result.source_record_id == source.id
    context.session.refresh(source)
    assert before == {
        column.name: getattr(source, column.name)
        for column in source.__table__.columns
    }
    assert source.sample_size_source == "15234.0"
    assert source.pvalue == Decimal("2.755E-7")
    if kind == "meta_analysis_clumped":
        assert source.alignment == Decimal("-1.0")
        assert source.lead_snp is False


@pytest.mark.parametrize(
    "kind", ["meta_analysis_specific", "meta_analysis_clumped"]
)
def test_meta_link_is_idempotent_without_commits(context, kind):
    from app.models import scientific_relationship_models as models

    source = make_meta_relationship_source(context, kind)
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = meta_link(context, source, kind)
        second = meta_link(context, source, kind)
    assert first.id == second.id
    model = {
        "meta_analysis_specific": models.ScientificMetaSpecificLink,
        "meta_analysis_clumped": models.ScientificMetaClumpedLink,
    }[kind]
    assert context.session.scalar(
        select(func.count()).select_from(model).where(
            model.analysis_run_id == context.run.id,
            model.source_record_id == source.id,
        )
    ) == 1


@pytest.mark.parametrize(
    "kind", ["meta_analysis_specific", "meta_analysis_clumped"]
)
def test_meta_requires_explicit_job_membership(context, kind):
    source = make_meta_relationship_source(context, kind, register_job=False)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        meta_link(context, source, kind)


@pytest.mark.parametrize(
    "kind", ["meta_analysis_specific", "meta_analysis_clumped"]
)
@pytest.mark.parametrize("mismatch", ["target_kind", "schema_version"])
def test_meta_rejects_wrong_lineage(context, kind, mismatch):
    source = make_meta_relationship_source(context, kind)
    if mismatch == "target_kind":
        version = context.session.get(
            TargetProfileVersionModel, source.target_profile_version_id
        )
        version.target_kind = "huge_common"
    else:
        source.schema_configuration_version_id = (
            context.job.schema_configuration_version_id
        )
    context.session.flush()
    with pytest.raises(ScientificRelationshipIntegrityError, match="lineage"):
        meta_link(context, source, kind)


@pytest.mark.parametrize(
    "kind", ["meta_analysis_specific", "meta_analysis_clumped"]
)
@pytest.mark.parametrize(
    ("role", "other_actor", "status"),
    [("VIEWER", False, 403), ("ADMIN", True, 404)],
)
def test_meta_link_requires_collection_owner(
    context, kind, role, other_actor, status,
):
    source = make_meta_relationship_source(context, kind)
    actor = f"other-{uuid4().hex}" if other_actor else context.actor
    service = ScientificRelationshipService(
        context.session, Principal(sub=actor, role=role)
    )
    with pytest.raises(HTTPException) as error:
        meta_link(context, source, kind, service)
    assert error.value.status_code == status


@pytest.mark.parametrize("dimension", ["family", "ancestry", "meta_context"])
def test_meta_variant_contexts_remain_separate(context, dimension):
    first_source = make_meta_relationship_source(
        context, "meta_analysis_specific"
    )
    second_kind = (
        "meta_analysis_clumped"
        if dimension == "family" else "meta_analysis_specific"
    )
    overrides = {}
    if dimension == "ancestry":
        overrides["ancestry"] = "Mixed"
    if dimension == "meta_context":
        overrides["meta_type_context"] = "largest"
    second_source = make_meta_relationship_source(
        context, second_kind, **overrides
    )
    first = meta_link(context, first_source, "meta_analysis_specific")
    second = meta_link(context, second_source, second_kind)
    assert first.variant_id != second.variant_id
    assert first.phenotype_id == second.phenotype_id


def test_meta_clumped_rejects_conflicting_context(context):
    source = make_meta_relationship_source(
        context, "meta_analysis_clumped", meta_type="largest"
    )
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicit context"
    ):
        meta_link(context, source, "meta_analysis_clumped")


def make_huge_relationship_source(
    context, kind, *, register_job=True, **overrides,
):
    from decimal import Decimal

    from app.models import database_models as db

    placeholder = make_results_source(
        context, "gene_summary", register_job=False
    )
    session = context.session
    job = session.get(db.IngestionJob, placeholder.job_id)
    schema = session.get(
        db.SchemaConfigurationVersion, job.schema_configuration_version_id
    )
    version = session.get(
        db.TargetProfileVersionModel, job.target_profile_version_id
    )
    session.delete(placeholder)
    session.flush()

    schema.format = "NDJSON"
    schema.delimiter = None
    schema.has_header = False
    version.target_kind = kind
    version.source_format = "NDJSON"
    job.file_asset.source_format = "ndjson"
    job.file_asset.parser_version = "ndjson-v1"

    values = {"gene_symbol": "ACAP3", "phenotype": "2hrG"}
    if kind == "huge_common":
        values.update({
            "chromosome": "1",
            "start_position": 1227770,
            "end_position": 1244989,
            "ensembl_id": "ENSG00000131584",
            "bf_common": Decimal("1.234567890123456789"),
            "causal_variant_id": None,
        })
        model = db.HugeCommonRecord
    else:
        values.update({
            "pvalue": Decimal("0.1234567890123456789"),
            "beta": Decimal("-0.25"),
            "z": Decimal("1.5"),
            "std_err": Decimal("-0.1666666666666667"),
            "v": Decimal("0.01"),
            "bf_rare": Decimal("2.5"),
        })
        model = db.HugeRareRecord

    values.update(overrides)
    source = model(
        job_id=job.job_id,
        schema_configuration_version_id=schema.id,
        target_profile_version_id=version.id,
        source_record_number=1,
        source_line=1,
        batch_number=1,
        **values,
    )
    session.add(source)
    session.flush()
    if register_job:
        context.service.register_job(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=job.job_id,
        )
    return source


def huge_link(context, source, kind, evidence=None, service=None):
    arguments = {
        "collection_id": context.collection.id,
        "analysis_run_id": context.run.id,
        "source_record_id": source.id,
    }
    service = service or context.service
    if kind == "huge_common":
        return service.link_huge_common(**arguments)
    return service.link_huge_rare(
        **arguments,
        gene_mapping_link_id=evidence.id if evidence else None,
    )


def test_huge_common_uses_supplied_ensembl_without_variant(context):
    from app.models import scientific_relationship_models as models

    source = make_huge_relationship_source(context, "huge_common")
    result = huge_link(context, source, "huge_common")
    gene = context.session.get(models.ScientificGene, result.gene_id)
    phenotype = context.session.get(
        models.ScientificPhenotype, result.phenotype_id
    )
    assert gene.namespace == "ensembl_gene"
    assert gene.accession == source.ensembl_id
    assert phenotype.identifier == source.phenotype
    assert result.variant_id is None


def test_huge_common_preserves_supplied_variant(context):
    from app.models import scientific_relationship_models as models

    source = make_huge_relationship_source(
        context, "huge_common", causal_variant_id="1:1247494:A:G"
    )
    result = huge_link(context, source, "huge_common")
    variant = context.session.get(models.ScientificVariant, result.variant_id)
    assert variant.identifier == source.causal_variant_id
    assert variant.namespace == (
        f"huge_common_run:{context.run.id}:causal_variant_id"
    )


def test_huge_rare_resolves_with_explicit_mapping_evidence(context):
    evidence = gene_evidence(context)
    source = make_huge_relationship_source(context, "huge_rare")
    result = huge_link(context, source, "huge_rare", evidence)
    assert result.gene_id == evidence.gene_id
    assert result.gene_mapping_link_id == evidence.id
    assert result.resolution_method == "gene_mapping"


def test_huge_rare_without_evidence_remains_unresolved(context):
    gene_evidence(context)
    source = make_huge_relationship_source(context, "huge_rare")
    result = huge_link(context, source, "huge_rare")
    assert result.gene_id is None
    assert result.gene_mapping_link_id is None
    assert result.resolution_method == "unresolved"


def test_huge_rare_rejects_mapping_for_different_symbol(context):
    evidence = gene_evidence(context)
    source = make_huge_relationship_source(
        context, "huge_rare", gene_symbol="OTHER_GENE"
    )
    with pytest.raises(ScientificRelationshipIntegrityError):
        huge_link(context, source, "huge_rare", evidence)


@pytest.mark.parametrize("kind", ["huge_common", "huge_rare"])
def test_huge_link_is_idempotent_and_preserves_source(context, kind):
    source = make_huge_relationship_source(context, kind)
    before = {
        column.name: getattr(source, column.name)
        for column in source.__table__.columns
    }
    with patch.object(
        context.session, "commit",
        side_effect=AssertionError("Service must not commit"),
    ):
        first = huge_link(context, source, kind)
        second = huge_link(context, source, kind)
    assert first.id == second.id
    context.session.refresh(source)
    assert before == {
        column.name: getattr(source, column.name)
        for column in source.__table__.columns
    }


@pytest.mark.parametrize("kind", ["huge_common", "huge_rare"])
def test_huge_requires_explicit_job_membership(context, kind):
    source = make_huge_relationship_source(context, kind, register_job=False)
    with pytest.raises(
        ScientificRelationshipIntegrityError, match="explicitly registered"
    ):
        huge_link(context, source, kind)


@pytest.mark.parametrize("kind", ["huge_common", "huge_rare"])
def test_huge_rejects_wrong_target_lineage(context, kind):
    source = make_huge_relationship_source(context, kind)
    version = context.session.get(
        TargetProfileVersionModel, source.target_profile_version_id
    )
    version.target_kind = "nearest_genes"
    context.session.flush()
    with pytest.raises(ScientificRelationshipIntegrityError, match="lineage"):
        huge_link(context, source, kind)


@pytest.mark.parametrize("kind", ["huge_common", "huge_rare"])
@pytest.mark.parametrize(
    ("role", "other_actor", "status"),
    [("VIEWER", False, 403), ("ADMIN", True, 404)],
)
def test_huge_link_requires_collection_owner(
    context, kind, role, other_actor, status,
):
    source = make_huge_relationship_source(context, kind)
    service = ScientificRelationshipService(
        context.session,
        Principal(
            sub=f"other-{uuid4().hex}" if other_actor else context.actor,
            role=role,
        ),
    )
    with pytest.raises(HTTPException) as error:
        huge_link(context, source, kind, service=service)
    assert error.value.status_code == status
