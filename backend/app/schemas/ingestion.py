from pydantic import BaseModel


class IngestionResponse(BaseModel):
    job_id: str
    filename: str
    status: str
    total_records: int
    accepted_records: int
    rejected_records: int