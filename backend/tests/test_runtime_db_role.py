"""Verify the restricted PostgreSQL application runtime role."""

import os
from pathlib import Path

import psycopg2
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
