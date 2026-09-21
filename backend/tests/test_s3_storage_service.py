import io

import pytest
from botocore.exceptions import ClientError

from app.services.s3_storage_service import (
    S3StorageService,
)
from app.services.storage_service import StorageError


class TrackingBody(io.BytesIO):
    """Track bounded reads and resource cleanup."""

    def __init__(self, content: bytes):
        super().__init__(content)
        self.read_sizes: list[int] = []
        self.was_closed = False

    def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        return super().read(size)

    def close(self) -> None:
        self.was_closed = True
        super().close()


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

def test_download_to_stream_reads_s3_object():
    client = FakeS3Client()
    service = make_service(client)

    content = b"bounded-s3-download"
    response_body = TrackingBody(content)
    requests = []

    def get_object(**kwargs):
        requests.append(kwargs)

        return {
            "Body": response_body,
        }

    client.get_object = get_object

    output = io.BytesIO()

    service.download_to_stream(
        "raw/download.json",
        output,
        chunk_size=4,
    )

    assert requests == [
        {
            "Bucket": "cs45-raw",
            "Key": "raw/download.json",
        }
    ]

    assert output.getvalue() == content
    assert output.tell() == 0

    assert response_body.read_sizes
    assert -1 not in response_body.read_sizes
    assert all(
        read_size == 4
        for read_size in response_body.read_sizes
    )

    assert response_body.was_closed is True


def test_s3_download_rejects_unsafe_key():
    client = FakeS3Client()
    service = make_service(client)

    with pytest.raises(
        StorageError,
        match="Unsafe storage key",
    ):
        service.download_to_stream(
            "../secret.json",
            io.BytesIO(),
        )


def test_s3_download_failure_is_wrapped():
    client = FakeS3Client()
    service = make_service(client)

    def get_object(**kwargs):
        del kwargs
        raise RuntimeError(
            "forced download failure"
        )

    client.get_object = get_object

    with pytest.raises(
        StorageError,
        match="Object storage download failed",
    ):
        service.download_to_stream(
            "raw/missing.json",
            io.BytesIO(),
        )
def test_delete_object_accepts_own_s3_reference():
    client = FakeS3Client()
    client.deletes = []

    def delete_object(**kwargs):
        client.deletes.append(kwargs)

    client.delete_object = delete_object

    service = make_service(client)

    service.delete_object(
        "s3://cs45-raw/raw/delete-test.json"
    )

    assert client.deletes == [
        {
            "Bucket": "cs45-raw",
            "Key": "raw/delete-test.json",
        }
    ]


def test_download_accepts_own_s3_reference():
    client = FakeS3Client()
    service = make_service(client)

    content = b"s3-reference-download"
    response_body = TrackingBody(content)
    requests = []

    def get_object(**kwargs):
        requests.append(kwargs)

        return {
            "Body": response_body,
        }

    client.get_object = get_object

    output = io.BytesIO()

    service.download_to_stream(
        "s3://cs45-raw/raw/download.json",
        output,
        chunk_size=4,
    )

    assert requests == [
        {
            "Bucket": "cs45-raw",
            "Key": "raw/download.json",
        }
    ]

    assert output.getvalue() == content
    assert output.tell() == 0
    assert response_body.was_closed is True


def test_s3_reference_for_different_bucket_is_rejected():
    client = FakeS3Client()
    service = make_service(client)

    with pytest.raises(
        StorageError,
        match="different bucket",
    ):
        service.download_to_stream(
            (
                "s3://different-bucket/"
                "raw/download.json"
            ),
            io.BytesIO(),
        )
