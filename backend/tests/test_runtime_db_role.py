"""Verify the restricted PostgreSQL application runtime role."""

import os
from pathlib import Path

import psycopg2
import pytest
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


def runtime_connection():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"),
        port=os.getenv("POSTGRES_PORT", "5434"),
        dbname=os.getenv("POSTGRES_DB", "genengine"),
        user=os.getenv("APP_POSTGRES_USER", "app_runtime"),
        password=require_env("APP_POSTGRES_PASSWORD"),
    )


def assert_runtime_ddl_denied(statement: str) -> None:
    """Prove that the runtime role cannot change the database schema."""

    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            try:
                cursor.execute(statement)
            except psycopg2.errors.InsufficientPrivilege:
                connection.rollback()
                return

        # PostgreSQL DDL is transactional. Rolling back here removes any
        # unexpected schema change before the test reports the failure.
        connection.rollback()
        pytest.fail(
            "Restricted runtime role unexpectedly executed schema DDL"
        )
    finally:
        connection.close()


def test_runtime_role_is_not_privileged():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    rolsuper,
                    rolcreaterole,
                    rolcreatedb,
                    rolreplication,
                    rolbypassrls,
                    rolcanlogin
                FROM pg_roles
                WHERE rolname = current_user
                """
            )

            result = cursor.fetchone()

            assert result == (
                False,
                False,
                False,
                False,
                False,
                True,
            )
    finally:
        connection.close()


def test_runtime_role_cannot_create_database():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT rolcreatedb
                FROM pg_roles
                WHERE rolname = current_user
                """
            )

            assert cursor.fetchone() == (False,)
    finally:
        connection.close()


def test_runtime_role_cannot_create_role():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT rolcreaterole
                FROM pg_roles
                WHERE rolname = current_user
                """
            )

            assert cursor.fetchone() == (False,)
    finally:
        connection.close()


def test_runtime_role_has_schema_usage_without_create():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    has_schema_privilege(
                        current_user,
                        'public',
                        'USAGE'
                    ),
                    has_schema_privilege(
                        current_user,
                        'public',
                        'CREATE'
                    )
                """
            )

            assert cursor.fetchone() == (True, False)
    finally:
        connection.close()



def test_runtime_role_can_access_dataset_permissions():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT dataset_id, subject, permission
                FROM dataset_permissions
                LIMIT 0
                """
            )
    finally:
        connection.close()


def test_runtime_role_can_use_dataset_permission_sequence():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT has_sequence_privilege(
                    current_user,
                    'dataset_permissions_id_seq',
                    'USAGE'
                )
                """
            )

            assert cursor.fetchone() == (True,)
    finally:
        connection.close()



def test_runtime_role_can_access_week9_configuration_tables():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    has_table_privilege(
                        current_user,
                        'schema_configurations',
                        'SELECT,INSERT,UPDATE,DELETE'
                    ),
                    has_table_privilege(
                        current_user,
                        'schema_configuration_versions',
                        'SELECT,INSERT,UPDATE,DELETE'
                    ),
                    has_table_privilege(
                        current_user,
                        'schema_fields',
                        'SELECT,INSERT,UPDATE,DELETE'
                    )
                """
            )

            assert cursor.fetchone() == (True, True, True)
    finally:
        connection.close()


def test_runtime_role_can_use_schema_fields_sequence():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT has_sequence_privilege(
                    current_user,
                    'schema_fields_id_seq',
                    'USAGE'
                )
                """
            )

            assert cursor.fetchone() == (True,)
    finally:
        connection.close()


def test_runtime_role_cannot_create_schema_objects():
    assert_runtime_ddl_denied(
        """
        CREATE TABLE public.runtime_role_create_probe (
            id INTEGER PRIMARY KEY
        )
        """
    )


def test_runtime_role_cannot_alter_schema_objects():
    assert_runtime_ddl_denied(
        """
        ALTER TABLE public.datasets
        ADD COLUMN runtime_role_alter_probe TEXT
        """
    )


def test_runtime_role_cannot_drop_schema_objects():
    assert_runtime_ddl_denied(
        "DROP TABLE public.datasets"
    )


WEEK10_TARGET_TABLES = [
    "target_profiles",
    "target_profile_versions",
    "skipped_source_records",
    "target_cluster_trait",
    "target_cluster_variant_trait",
    "target_gene_identifier_mapping",
    "target_gene_summary",
    "target_huge_common",
    "target_huge_rare",
]


WEEK10_TARGET_SEQUENCES = [
    "skipped_source_records_id_seq",
    "target_cluster_trait_id_seq",
    "target_cluster_variant_trait_id_seq",
    "target_gene_identifier_mapping_id_seq",
    "target_gene_summary_id_seq",
    "target_huge_common_id_seq",
    "target_huge_rare_id_seq",
]


def test_runtime_role_can_access_week10_target_tables():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            for table_name in WEEK10_TARGET_TABLES:
                cursor.execute(
                    """
                    SELECT has_table_privilege(
                        current_user,
                        %s,
                        'SELECT,INSERT,UPDATE,DELETE'
                    )
                    """,
                    (table_name,),
                )

                assert cursor.fetchone() == (True,), (
                    f"Runtime role lacks required access to {table_name}"
                )
    finally:
        connection.close()


def test_runtime_role_can_use_week10_target_sequences():
    connection = runtime_connection()

    try:
        with connection.cursor() as cursor:
            for sequence_name in WEEK10_TARGET_SEQUENCES:
                cursor.execute(
                    """
                    SELECT has_sequence_privilege(
                        current_user,
                        %s,
                        'USAGE,SELECT,UPDATE'
                    )
                    """,
                    (sequence_name,),
                )

                assert cursor.fetchone() == (True,), (
                    f"Runtime role lacks required access to {sequence_name}"
                )
    finally:
        connection.close()
