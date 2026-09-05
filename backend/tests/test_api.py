from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_csv_upload():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs123,1,12345,0.01\n"
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "test_data.csv",
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["filename"] == "test_data.csv"
    assert data["status"] == "completed"
    assert data["total_records"] == 1
    assert data["accepted_records"] == 1
    assert data["rejected_records"] == 0
    assert "job_id" in data


def test_csv_upload_with_rejected_record():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345,0.05\n"
        b"rs1002,2,hello,1.2\n"
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "mixed.csv",
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "completed"
    assert data["total_records"] == 2
    assert data["accepted_records"] == 1
    assert data["rejected_records"] == 1


def test_reject_non_csv_file():
    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "test_data.txt",
                b"This is not a CSV file",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Only CSV files are allowed"
    }


def test_reject_empty_csv():
    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "empty.csv",
                b"",
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "CSV file is empty"
    }


def test_reject_missing_required_column():
    csv_content = (
        b"variant_id,chromosome,p_value\n"
        b"rs1001,1,0.05\n"
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "missing_column.csv",
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "CSV is missing required columns: position"
    }


def test_reject_inconsistent_csv_columns():
    csv_content = (
        b"variant_id,chromosome,position,p_value\n"
        b"rs1001,1,12345\n"
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "invalid.csv",
                csv_content,
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": (
            "CSV row 2 has an unexpected number of columns"
        )
    }