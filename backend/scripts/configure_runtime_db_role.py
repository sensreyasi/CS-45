"""Configure the restricted PostgreSQL application runtime role."""

import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def require_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5434")
POSTGRES_DB = os.getenv("POSTGRES_DB", "genengine")

MIGRATION_USER = os.getenv("POSTGRES_USER", "app_user")
MIGRATION_PASSWORD = require_env("POSTGRES_PASSWORD")

RUNTIME_USER = os.getenv(
    "APP_POSTGRES_USER",
    "app_runtime",
)
RUNTIME_PASSWORD = require_env("APP_POSTGRES_PASSWORD")


if RUNTIME_USER == MIGRATION_USER:
    raise RuntimeError(
        "Runtime and migration database users must be different"
    )


connection = psycopg2.connect(
    host=POSTGRES_HOST,
    port=POSTGRES_PORT,
    dbname=POSTGRES_DB,
    user=MIGRATION_USER,
    password=MIGRATION_PASSWORD,
)

connection.autocommit = True

try:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s",
            (RUNTIME_USER,),
        )

        if cursor.fetchone() is None:
            cursor.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    sql.Identifier(RUNTIME_USER),
                    sql.Literal(RUNTIME_PASSWORD),
                )
            )
        else:
            cursor.execute(
                sql.SQL("ALTER ROLE {} PASSWORD {}").format(
                    sql.Identifier(RUNTIME_USER),
                    sql.Literal(RUNTIME_PASSWORD),
                )
            )

        cursor.execute(
            sql.SQL(
                """
                ALTER ROLE {}
                NOSUPERUSER
                NOCREATEDB
                NOCREATEROLE
                NOREPLICATION
                NOBYPASSRLS
                LOGIN
                """
            ).format(sql.Identifier(RUNTIME_USER))
        )

        cursor.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(POSTGRES_DB),
                sql.Identifier(RUNTIME_USER),
            )
        )

        cursor.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(
                sql.Identifier(RUNTIME_USER)
            )
        )

        cursor.execute(
            sql.SQL(
                """
                GRANT SELECT, INSERT, UPDATE, DELETE
                ON ALL TABLES IN SCHEMA public
                TO {}
                """
            ).format(sql.Identifier(RUNTIME_USER))
        )

        cursor.execute(
            sql.SQL(
                """
                GRANT USAGE, SELECT, UPDATE
                ON ALL SEQUENCES IN SCHEMA public
                TO {}
                """
            ).format(sql.Identifier(RUNTIME_USER))
        )

        cursor.execute(
            sql.SQL(
                """
                ALTER DEFAULT PRIVILEGES
                FOR ROLE {}
                IN SCHEMA public
                GRANT SELECT, INSERT, UPDATE, DELETE
                ON TABLES TO {}
                """
            ).format(
                sql.Identifier(MIGRATION_USER),
                sql.Identifier(RUNTIME_USER),
            )
        )

        cursor.execute(
            sql.SQL(
                """
                ALTER DEFAULT PRIVILEGES
                FOR ROLE {}
                IN SCHEMA public
                GRANT USAGE, SELECT, UPDATE
                ON SEQUENCES TO {}
                """
            ).format(
                sql.Identifier(MIGRATION_USER),
                sql.Identifier(RUNTIME_USER),
            )
        )

    print(
        "Restricted PostgreSQL runtime role configured successfully."
    )

finally:
    connection.close()
