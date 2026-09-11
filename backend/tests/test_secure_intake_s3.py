import asyncio
import io

from fastapi import UploadFile
from starlette.datastructures import Headers

from app.services.s3_storage_service import S3StorageService
from app.services.secure_intake_service import (
    store_secure_raw_upload,
)


class FakeS3Client:
    def __init__(self):
        self.uploads = []

    def head_bucket(self, Bucket):
        return {}

    def upload_fileobj(
        self,
        stream,
        bucket,
        storage_key,
    ):
        self.uploads.append(
            {
                "bucket": bucket,
                "storage_key": storage_key,
                "content": stream.read(),
            }
        )


def test_secure_intake_uses_s3_storage():
    content = b'{"variant_id":"rs123"}'

    upload = UploadFile(
        filename="variants.json",
        file=io.BytesIO(content),
        headers=Headers(
            {
                "content-type": "application/json",
            }
        ),
    )

    client = FakeS3Client()

    storage = S3StorageService(
        endpoint_url="http://localhost:9000",
        access_key="test-access",
        secret_key="test-secret",
        bucket_name="cs45-raw",
        client=client,
    )

    result = asyncio.run(
        store_secure_raw_upload(
            upload,
            storage,
        )
    )

    assert result["source_format"] == "json"
    assert result["storage_reference"].startswith(
        "s3://cs45-raw/raw/"
    )

    assert len(client.uploads) == 1
    assert client.uploads[0]["content"] == content

    assert upload.file.tell() == 0
