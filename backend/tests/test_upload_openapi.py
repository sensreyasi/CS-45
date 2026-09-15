from app.main import app


def test_openapi_documents_upload_responses():
    responses = app.openapi()["paths"][
        "/api/files/upload"
    ]["post"]["responses"]

    assert {
        "202",
        "400",
        "413",
        "415",
        "422",
        "503",
    }.issubset(responses)