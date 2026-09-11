import io

import pytest
from botocore.exceptions import ClientError

from app.services.s3_storage_service import (
    S3StorageService,
)
from app.services.storage_service import StorageError


class FakeS3Client:
    def __init__(
        self,
        bucket_exists=True,
    ):
        self.bucket_exists = bucket_exists
        self.created_buckets = []
        self.uploads = []

    def head_bucket(
        self,
        Bucket,
    ):
        if self.bucket_exists:
            return {}

        raise ClientError(
            {
                "Error": {
                    "Code": "404",
                    "Message": "Not Found",
                }
            },
            "HeadBucket",
        )

    def create_bucket(
        self,
        **kwargs,
    ):
        self.created_buckets.append(kwargs)
        self.bucket_exists = True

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


def make_service(
    client,
):
    return S3StorageService(
        endpoint_url="http://localhost:9000",
        access_key="test-access",
        secret_key="test-secret",
        bucket_name="cs45-raw",
        region_name="us-east-1",
        client=client,
    )


def test_existing_bucket_is_used():
    client = FakeS3Client(
        bucket_exists=True
    )

    service = make_service(client)

    assert service.bucket_name == "cs45-raw"
    assert client.created_buckets == []


def test_missing_bucket_is_created():
    client = FakeS3Client(
        bucket_exists=False
    )

    make_service(client)

    assert len(
        client.created_buckets
    ) == 1

    assert (
        client.created_buckets[0]["Bucket"]
        == "cs45-raw"
    )


def test_store_stream_uploads_content():
    client = FakeS3Client()

    service = make_service(client)

    stream = io.BytesIO(
        b'{"variant_id":"rs123"}'
    )

    reference = service.store_stream(
        stream,
        "raw/test.json",
    )

    assert len(client.uploads) == 1

    upload = client.uploads[0]

    assert upload["bucket"] == "cs45-raw"
    assert (
        upload["storage_key"]
        == "raw/test.json"
    )

    assert upload["content"] == (
        b'{"variant_id":"rs123"}'
    )

    assert reference == (
        "s3://cs45-raw/raw/test.json"
    )


def test_stream_pointer_is_reset():
    client = FakeS3Client()
    service = make_service(client)

    stream = io.BytesIO(
        b"test-content"
    )

    service.store_stream(
        stream,
        "raw/test.csv",
    )

    assert stream.tell() == 0


@pytest.mark.parametrize(
    "storage_key",
    [
        "../secret.txt",
        "raw/../secret.txt",
        "/etc/passwd",
        "raw//test.json",
        "raw\\test.json",
        "",
    ],
)
def test_reject_unsafe_storage_keys(
    storage_key,
):
    client = FakeS3Client()
    service = make_service(client)

    with pytest.raises(
        StorageError,
        match=(
            "Unsafe storage key"
            "|Storage key cannot be empty"
        ),
    ):
        service.store_stream(
            io.BytesIO(b"test"),
            storage_key,
        )


def test_missing_access_key_rejected():
    client = FakeS3Client()

    with pytest.raises(
        StorageError,
        match="access key",
    ):
        S3StorageService(
            endpoint_url="http://localhost:9000",
            access_key="",
            secret_key="secret",
            bucket_name="cs45-raw",
            client=client,
        )


def test_missing_secret_key_rejected():
    client = FakeS3Client()

    with pytest.raises(
        StorageError,
        match="secret key",
    ):
        S3StorageService(
            endpoint_url="http://localhost:9000",
            access_key="access",
            secret_key="",
            bucket_name="cs45-raw",
            client=client,
        )


def test_delete_object_removes_stored_key():
    client = FakeS3Client()
    client.deletes = []

    def delete_object(**kwargs):
        client.deletes.append(kwargs)

    client.delete_object = delete_object

    service = make_service(client)

    service.delete_object(
        "raw/delete-test.json"
    )

    assert client.deletes == [
        {
            "Bucket": "cs45-raw",
            "Key": "raw/delete-test.json",
        }
    ]
