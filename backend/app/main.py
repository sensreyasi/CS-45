from fastapi import FastAPI

app = FastAPI(
    title="CS-45 Scientific Data Ingestion API",
    version="0.1.0"
)


@app.get("/health")
def health_check():
    return {"status": "healthy"}