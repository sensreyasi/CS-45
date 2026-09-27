import os
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Locate the CS-45 project root and load its private .env file.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")


POSTGRES_HOST = os.getenv("POSTGRES_HOST", "localhost")
POSTGRES_PORT = os.getenv("POSTGRES_PORT", "5434")
POSTGRES_DB = os.getenv("POSTGRES_DB", "genengine")
POSTGRES_USER = os.getenv(
    "APP_POSTGRES_USER",
    os.getenv("POSTGRES_USER", "app_user"),
)

POSTGRES_PASSWORD = os.getenv(
    "APP_POSTGRES_PASSWORD",
    os.getenv("POSTGRES_PASSWORD"),
)

if not POSTGRES_PASSWORD:
    raise RuntimeError(
        "POSTGRES_PASSWORD is missing. Add it to the project root .env file."
    )


DATABASE_URL = (
    f"postgresql+psycopg2://"
    f"{quote_plus(POSTGRES_USER)}:"
    f"{quote_plus(POSTGRES_PASSWORD)}@"
    f"{POSTGRES_HOST}:{POSTGRES_PORT}/"
    f"{POSTGRES_DB}"
)


engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


Base = declarative_base()


def get_db():
    """Provide a database session and always close it afterwards."""
    database_session = SessionLocal()

    try:
        yield database_session
    finally:
        database_session.close()
