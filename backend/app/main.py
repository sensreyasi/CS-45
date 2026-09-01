from fastapi import FastAPI

from app.api.files import router as files_router

app = FastAPI(
    title="CS-45 Scientific Data Ingestion API",
    version="0.1.0"
)

app.include_router(files_router)


@app.get("/health")
def health_check():
    return {"status": "healthy"}