from fastapi import APIRouter, File, HTTPException, UploadFile

router = APIRouter(
    prefix="/api/files",
    tags=["files"]
)


@router.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No file provided"
        )

    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed"
        )

    return {
        "filename": file.filename,
        "status": "received"
    }