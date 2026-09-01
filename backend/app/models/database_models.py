from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship

from app.database.connection import Base


class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    files = relationship(
        "FileAsset",
        back_populates="dataset",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class FileAsset(Base):
    __tablename__ = "file_assets"

    id = Column(Integer, primary_key=True)
    dataset_id = Column(
        Integer,
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_size = Column(BigInteger, nullable=False)
    checksum_sha256 = Column(String(64), nullable=False, index=True)
    uploaded_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    dataset = relationship("Dataset", back_populates="files")

    jobs = relationship(
        "IngestionJob",
        back_populates="file_asset",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    job_id = Column(
        UUID(as_uuid=False),
        primary_key=True,
    )
    file_id = Column(
        Integer,
        ForeignKey("file_assets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = Column(
        String(20),
        nullable=False,
        server_default="received",
    )
    total_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    accepted_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    rejected_records = Column(
        Integer,
        nullable=False,
        server_default="0",
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    error_message = Column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('received', 'running', 'completed', 'failed')",
            name="ck_ingestion_jobs_status",
        ),
        CheckConstraint(
            "total_records >= 0",
            name="ck_ingestion_jobs_total_records",
        ),
        CheckConstraint(
            "accepted_records >= 0",
            name="ck_ingestion_jobs_accepted_records",
        ),
        CheckConstraint(
            "rejected_records >= 0",
            name="ck_ingestion_jobs_rejected_records",
        ),
    )

    file_asset = relationship("FileAsset", back_populates="jobs")

    accepted_rows = relationship(
        "AcceptedRecord",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    rejected_rows = relationship(
        "RejectedRecord",
        back_populates="job",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class AcceptedRecord(Base):
    __tablename__ = "accepted_records"

    id = Column(Integer, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number = Column(Integer, nullable=False)
    record_data = Column(JSONB, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    job = relationship("IngestionJob", back_populates="accepted_rows")


class RejectedRecord(Base):
    __tablename__ = "rejected_records"

    id = Column(Integer, primary_key=True)
    job_id = Column(
        UUID(as_uuid=False),
        ForeignKey("ingestion_jobs.job_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    row_number = Column(Integer, nullable=False)
    record_data = Column(JSONB, nullable=False)
    error_reason = Column(Text, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    job = relationship("IngestionJob", back_populates="rejected_rows")