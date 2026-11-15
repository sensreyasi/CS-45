from pydantic import BaseModel


class QueuedIngestionResponse(BaseModel):
    job_id: str
    status: str
    message: str


class IngestionJobStatusResponse(BaseModel):
    job_id: str
    status: str
    total_records: int
    processed_records: int
    accepted_records: int
    rejected_records: int
    skipped_records: int = 0
    error_count: int


class RetryIngestionResponse(BaseModel):
    job_id: str
    status: str
    message: str


class RejectionReason(BaseModel):
    record_index: int
    source_line: int | None = None
    field_path: str | None = None
    reason_code: str
    message: str


class RejectionListResponse(BaseModel):
    job_id: str
    total: int
    limit: int
    offset: int
    rejections: list[RejectionReason]