from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.auth import router as auth_router
from app.api.files import router as files_router
from app.api.google_auth import (
    callback_router as google_callback_router,
)
from app.api.google_auth import (
    router as google_auth_router,
)
from app.api.google_picker import router as google_picker_router
from app.api.ingestions import router as ingestions_router
from app.api.schema_configurations_contract import (
    router as schema_configurations_router,
)
from app.api.scientific_relationships import router as scientific_relationships_router
from app.api.target_profiles import (
    router as target_profiles_router,
)

STATIC_DIRECTORY = (
    Path(__file__).resolve().parent / "static"
)

app = FastAPI(
    title="CS-45 Scientific Data Ingestion API",
    version="0.1.0",
)

app.mount(
    "/static",
    StaticFiles(directory=STATIC_DIRECTORY),
    name="static",
)

app.include_router(files_router)
app.include_router(ingestions_router)
app.include_router(schema_configurations_router)
app.include_router(target_profiles_router)
app.include_router(scientific_relationships_router)
app.include_router(auth_router)
app.include_router(google_auth_router)
app.include_router(google_callback_router)
app.include_router(google_picker_router)


@app.get("/", include_in_schema=False)
def demo_ui():
    return FileResponse(
        STATIC_DIRECTORY / "index.html"
    )


@app.get("/health")
def health_check():
    return {"status": "healthy"}
