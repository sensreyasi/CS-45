import os
from typing import BinaryIO

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.services.storage_service import StorageError


class _NonClosingStream:
    """
    Proxy a binary stream while preventing boto3
    from closing the caller-owned stream.
    """

    def __init__(self, stream):
        self._stream = stream

    def read(self, *args, **kwargs):
        return self._stream.read(*args, **kwargs)

    def seek(self, *args, **kwargs):
        return self._stream.seek(*args, **kwargs)

    def tell(self):
        return self._stream.tell()

    def close(self):
        # boto3 may close the object passed to upload_fileobj().
        # The original UploadFile stream must remain reusable.
        pass

    def __getattr__(self, name):
        return getattr(self._stream, name)


class S3StorageService:
    """
    S3-compatible object storage service.

    Designed for MinIO locally and can later
    work with AWS S3-compatible storage.
    """

    def __init__(
        self,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        bucket_name: str,
        region_name: str = "us-east-1",
        client=None,
    ):
        if not endpoint_url.strip():
            raise StorageError(
                "Object storage endpoint is required."
            )

        if not access_key.strip():
            raise StorageError(
                "Object storage access key is required."
            )

        if not secret_key.strip():
            raise StorageError(
                "Object storage secret key is required."
            )

        if not bucket_name.strip():
            raise StorageError(
                "Object storage bucket is required."
            )

        self.endpoint_url = endpoint_url.strip()
        self.bucket_name = bucket_name.strip()
        self.region_name = region_name.strip() or "us-east-1"

        self.client = client or boto3.client(
            "s3",
            endpoint_url=self.endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=self.region_name,
            config=Config(
                signature_version="s3v4",
                s3={
                    "addressing_style": "path",
                },
            ),
        )

        self._ensure_bucket()


    @classmethod
    def from_environment(cls):
        endpoint_url = os.getenv(
            "OBJECT_STORAGE_ENDPOINT",
            "http://localhost:9000",
        )

        access_key = (
            os.getenv("OBJECT_STORAGE_ACCESS_KEY")
            or os.getenv("MINIO_ROOT_USER")
            or ""
        )

        secret_key = (
            os.getenv("OBJECT_STORAGE_SECRET_KEY")
            or os.getenv("MINIO_ROOT_PASSWORD")
            or ""
        )

        bucket_name = os.getenv(
            "OBJECT_STORAGE_BUCKET",
            "cs45-raw",
        )

        region_name = os.getenv(
            "OBJECT_STORAGE_REGION",
            "us-east-1",
        )

        return cls(
            endpoint_url=endpoint_url,
            access_key=access_key,
            secret_key=secret_key,
            bucket_name=bucket_name,
            region_name=region_name,
        )


    def _ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(
                Bucket=self.bucket_name
            )
            return

        except ClientError as exc:
            error_code = str(
                exc.response.get(
                    "Error",
                    {},
                ).get(
                    "Code",
                    "",
                )
            )

            if error_code not in {
                "404",
                "NoSuchBucket",
                "NotFound",
            }:
                raise StorageError(
                    "Unable to access object storage bucket."
                ) from exc

        create_arguments = {
            "Bucket": self.bucket_name,
        }

        if self.region_name != "us-east-1":
            create_arguments[
                "CreateBucketConfiguration"
            ] = {
                "LocationConstraint": self.region_name,
            }

        try:
            self.client.create_bucket(
                **create_arguments
            )

        except ClientError as exc:
            raise StorageError(
                "Unable to create object storage bucket."
            ) from exc


    @staticmethod
    def _validate_storage_key(
        storage_key: str,
    ) -> None:
        if not storage_key:
            raise StorageError(
                "Storage key cannot be empty."
            )

        if (
            storage_key.startswith("/")
            or storage_key.startswith("\\")
            or "\\" in storage_key
        ):
            raise StorageError(
                "Unsafe storage key."
            )

        parts = storage_key.split("/")

        if any(
            part in {"", ".", ".."}
            for part in parts
        ):
            raise StorageError(
                "Unsafe storage key."
            )

    def _resolve_storage_key(
        self,
        storage_reference: str,
    ) -> str:
        """
        Convert this backend's S3 reference into an
        object key while continuing to accept plain keys.
        """

        s3_prefix = (
            f"s3://{self.bucket_name}/"
        )

        if storage_reference.startswith("s3://"):
            if not storage_reference.startswith(
                s3_prefix
            ):
                raise StorageError(
                    "Storage reference belongs to "
                    "a different bucket."
                )

            storage_key = storage_reference[
                len(s3_prefix):
            ]

        else:
            storage_key = storage_reference

        self._validate_storage_key(
            storage_key
        )

        return storage_key

    def download_to_stream(
        self,
        storage_key: str,
        output_stream: BinaryIO,
        chunk_size: int = 1024 * 1024,
    ) -> None:
        """
        Download an object from MinIO/S3 into a
        caller-owned stream using bounded chunks.
        """

        storage_key = (
            self._resolve_storage_key(
                storage_key
            )
        )

        if chunk_size < 1:
            raise StorageError(
                "Download chunk size must be positive."
            )

        response_body = None

        try:
            response = self.client.get_object(
                Bucket=self.bucket_name,
                Key=storage_key,
            )

            response_body = response["Body"]

            while True:
                chunk = response_body.read(
                    chunk_size
                )

                if not chunk:
                    break

                output_stream.write(chunk)

            output_stream.seek(0)

        except Exception as exc:
            raise StorageError(
                "Object storage download failed."
            ) from exc

        finally:
            if response_body is not None:
                close = getattr(
                    response_body,
                    "close",
                    None,
                )

                if callable(close):
                    close()

    def delete_object(
        self,
        storage_key: str,
    ) -> None:
        """
        Delete an object created by this storage service.
        Used to clean up orphaned uploads when a later
        ingestion/database operation fails.
        """

        storage_key = (
            self._resolve_storage_key(
                storage_key
            )
        )

        try:
            self.client.delete_object(
                Bucket=self.bucket_name,
                Key=storage_key,
            )
        except Exception as exc:
            raise StorageError(
                "Object storage cleanup failed."
            ) from exc


    def store_stream(
        self,
        stream: BinaryIO,
        storage_key: str,
        chunk_size: int = 1024 * 1024,
    ) -> str:
        """
        Stream an object into MinIO/S3 without
        exposing internal storage paths.
        """

        del chunk_size

        self._validate_storage_key(
            storage_key
        )

        try:
            upload_stream = _NonClosingStream(stream)

            self.client.upload_fileobj(
                upload_stream,
                self.bucket_name,
                storage_key,
            )

        except Exception as exc:
            raise StorageError(
                "Object storage upload failed."
            ) from exc

        finally:
            stream.seek(0)

        return (
            f"s3://{self.bucket_name}/"
            f"{storage_key}"
        )
