"""PostgreSQL integrity tests for the scientific relationship layer."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.database.connection import SessionLocal
from app.models import database_models  # noqa: F401
from app.models import scientific_relationship_models as models


@pytest.fixture
def context():
    session = SessionLocal()
    suffix = uuid4().hex
    try:
        collections = [
            models.ScientificCollection(
                name=f"constraint-test-{suffix}-{number}",
                owner_sub="relationship-constraint-test",
            )
            for number in (1, 2)
        ]
        session.add_all(collections)
        session.flush()
        first, second = collections

        run = models.ScientificAnalysisRun(
            collection_id=first.id, run_key="analysis-one"
        )
        other_run = models.ScientificAnalysisRun(
            collection_id=first.id, run_key="analysis-two"
        )
        foreign_run = models.ScientificAnalysisRun(
            collection_id=second.id, run_key="analysis-one"
        )
        gene = models.ScientificGene(
            collection_id=first.id, namespace="test", accession="GENE-A"
        )
        other_gene = models.ScientificGene(
            collection_id=first.id, namespace="test", accession="GENE-B"
        )
        foreign_gene = models.ScientificGene(
            collection_id=second.id, namespace="test", accession="GENE-A"
        )
        phenotype = models.ScientificPhenotype(
            collection_id=first.id,
            namespace="test",
            identifier="SBP",
            display_name="SBP",
        )
        session.add_all([
            run, other_run, foreign_run, gene, other_gene,
            foreign_gene, phenotype,
        ])
        session.flush()

        yield SimpleNamespace(
            session=session,
            collection=first,
            foreign_collection=second,
            run=run,
            other_run=other_run,
            foreign_run=foreign_run,
            gene=gene,
            other_gene=other_gene,
            foreign_gene=foreign_gene,
            phenotype=phenotype,
        )
    finally:
        session.rollback()
        session.close()


def cluster(context, *, gene=None, run=None):
    return models.ScientificCluster(
        collection_id=context.collection.id,
        analysis_run_id=(run or context.run).id,
        gene_id=(gene or context.gene).id,
        source_label="0.0",
    )


def test_cluster_label_is_specific_to_gene_and_run(context):
    rows = [
        cluster(context),
        cluster(context, gene=context.other_gene),
        cluster(context, run=context.other_run),
    ]
    context.session.add_all(rows)
    context.session.flush()
    assert len({row.id for row in rows}) == 3


def test_duplicate_cluster_identity_is_rejected(context):
    context.session.add(cluster(context))
    context.session.flush()

    with pytest.raises(IntegrityError) as error, context.session.begin_nested():
        context.session.add(cluster(context))
        context.session.flush()

    assert error.value.orig.diag.constraint_name == (
        "uq_scientific_cluster_identity"
    )


@pytest.mark.parametrize("mismatch", ["gene", "run"])
def test_cluster_cannot_reference_another_collection(context, mismatch):
    row = cluster(
        context,
        gene=context.foreign_gene if mismatch == "gene" else None,
        run=context.foreign_run if mismatch == "run" else None,
    )

    with pytest.raises(IntegrityError) as error, context.session.begin_nested():
        context.session.add(row)
        context.session.flush()

    expected = (
        "fk_scientific_cluster_gene_scope"
        if mismatch == "gene"
        else "fk_scientific_cluster_run_scope"
    )
    assert error.value.orig.diag.constraint_name == expected


def test_gene_symbols_can_be_ambiguous(context):
    aliases = [
        models.ScientificGeneIdentifier(
            collection_id=context.collection.id,
            gene_id=gene.id,
            namespace="source-symbol",
            identifier="SHARED-SYMBOL",
        )
        for gene in (context.gene, context.other_gene)
    ]
    context.session.add_all(aliases)
    context.session.flush()
    assert aliases[0].gene_id != aliases[1].gene_id


def test_variant_namespaces_do_not_auto_merge(context):
    variants = [
        models.ScientificVariant(
            collection_id=context.collection.id,
            namespace=namespace,
            identifier="same-source-text",
        )
        for namespace in ("dbsnp", "source-allele-id")
    ]
    context.session.add_all(variants)
    context.session.flush()
    assert variants[0].id != variants[1].id


def test_gene_identifier_cannot_cross_collection(context):
    with pytest.raises(IntegrityError) as error, context.session.begin_nested():
        context.session.add(models.ScientificGeneIdentifier(
            collection_id=context.collection.id,
            gene_id=context.foreign_gene.id,
            namespace="source-symbol",
            identifier="TEST",
        ))
        context.session.flush()

    assert error.value.orig.diag.constraint_name == (
        "fk_scientific_gene_identifier_scope"
    )


def test_link_requires_an_existing_typed_source_row(context):
    row = cluster(context)
    context.session.add(row)
    context.session.flush()

    with pytest.raises(IntegrityError) as error, context.session.begin_nested():
        context.session.add(models.ScientificClusterTraitLink(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            source_record_id=-1,
            cluster_id=row.id,
            phenotype_id=context.phenotype.id,
        ))
        context.session.flush()

    assert error.value.orig.diag.sqlstate == "23503"
    assert "source_record_id" in error.value.orig.diag.message_detail


def test_run_membership_requires_an_existing_job(context):
    with pytest.raises(IntegrityError) as error, context.session.begin_nested():
        context.session.add(models.ScientificRunJob(
            collection_id=context.collection.id,
            analysis_run_id=context.run.id,
            job_id=str(uuid4()),
        ))
        context.session.flush()

    assert error.value.orig.diag.sqlstate == "23503"
    assert "job_id" in error.value.orig.diag.message_detail
