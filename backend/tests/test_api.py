from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_health_check():
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_csv_upload():
    csv_content = b"gene,variant,p_value\nBRCA1,rs123,0.01\n"

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "test_data.csv",
                csv_content,
                "text/csv"
            )
        }
    )

    assert response.status_code == 200

    data = response.json()

    assert data["filename"] == "test_data.csv"
    assert data["status"] == "completed"
    assert data["total_records"] == 1
    assert data["accepted_records"] == 1
    assert data["rejected_records"] == 0
    assert "job_id" in data


def test_reject_non_csv_file():
    file_content = b"This is not a CSV file"

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "test_data.txt",
                file_content,
                "text/plain"
            )
        }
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
                "text/csv"
            )
        }
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "CSV file is empty"
    }


def test_reject_inconsistent_csv_columns():
    csv_content = (
        b"gene,variant,p_value\n"
        b"BRCA1,rs123\n"
    )

    response = client.post(
        "/api/files/upload",
        files={
            "file": (
                "invalid.csv",
                csv_content,
                "text/csv"
            )
        }
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": (
            "CSV row 2 has an unexpected number of columns"
        )
    }