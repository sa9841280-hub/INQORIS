"""Replaceable object-storage abstraction with a local filesystem backend."""

from __future__ import annotations

import os
import re
import tempfile
from abc import ABC, abstractmethod
from typing import Any
from pathlib import Path

from .errors import ValidationError

_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


class Storage(ABC):
    """Minimal object-storage interface. Keys are server-generated."""

    @abstractmethod
    def put(self, key: str, data: bytes) -> str:
        ...

    @abstractmethod
    def get(self, key: str) -> bytes:
        ...

    @abstractmethod
    def delete(self, key: str) -> None:
        ...

    @abstractmethod
    def exists(self, key: str) -> bool:
        ...


class LocalStorage(Storage):
    """Safe local filesystem storage rooted at one directory.

    Keys are validated and resolved inside the storage root. User-supplied
    filenames are never used as storage paths.
    """

    def __init__(self, root: str):
        self.root = os.path.realpath(os.path.abspath(str(root)))
        os.makedirs(self.root, exist_ok=True)

    def _resolve(self, key: str) -> str:
        if not isinstance(key, str) or not _SAFE_KEY_RE.match(key):
            raise ValidationError("invalid storage key")
        if ".." in key.split("/") or key.startswith("/"):
            raise ValidationError("invalid storage key")
        candidate = os.path.realpath(os.path.join(self.root, key))
        try:
            inside = os.path.commonpath([self.root, candidate]) == self.root
        except ValueError:
            inside = False
        if not inside:
            raise ValidationError("storage key escapes storage root")
        return candidate

    def put(self, key: str, data: bytes) -> str:
        if not isinstance(data, (bytes, bytearray)):
            raise ValidationError("stored data must be bytes")
        path = self._resolve(key)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(bytes(data))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return key

    def get(self, key: str) -> bytes:
        path = self._resolve(key)
        if not os.path.isfile(path):
            raise KeyError(key)
        with open(path, "rb") as stream:
            return stream.read()

    def delete(self, key: str) -> None:
        path = self._resolve(key)
        try:
            os.unlink(path)
        except FileNotFoundError:
            return
        parent = os.path.dirname(path)
        if os.path.isdir(parent) and parent != self.root:
            try:
                os.rmdir(parent)
            except OSError:
                pass

    def exists(self, key: str) -> bool:
        try:
            return os.path.isfile(self._resolve(key))
        except ValidationError:
            return False


def create_storage(backend: str = "local", **kwargs) -> Storage:
    """Factory for storage backends.

    ``local`` is always available. ``s3`` requires boto3 and uses an
    S3-compatible service configured via kwargs/env.
    """
    backend = (backend or "local").strip().lower()
    if backend == "local":
        return LocalStorage(kwargs.get("root") or kwargs.get("storage_dir"))
    if backend in ("s3", "s3-compatible", "object"):
        try:
            import boto3  # type: ignore
        except Exception as exc:
            raise RuntimeError("boto3 is required for S3 storage") from exc
        bucket = kwargs.get("bucket") or os.environ.get("CHAOSMIND_S3_BUCKET")
        if not bucket:
            raise ValueError("S3 bucket is required")
        endpoint = kwargs.get("endpoint_url") or os.environ.get("CHAOSMIND_S3_ENDPOINT")
        client = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=kwargs.get("access_key") or os.environ.get("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=kwargs.get("secret_key") or os.environ.get("AWS_SECRET_ACCESS_KEY"),
            region_name=kwargs.get("region") or os.environ.get("AWS_DEFAULT_REGION"),
        )
        return S3Storage(client, bucket, prefix=kwargs.get("prefix", ""))
    raise ValueError("unknown storage backend: " + backend)


class S3Storage(Storage):
    """S3-compatible object storage backend (requires boto3)."""

    def __init__(self, client: Any, bucket: str, prefix: str = ""):
        self.client = client
        self.bucket = bucket
        self.prefix = prefix.strip("/")

    def _key(self, key: str) -> str:
        if not _SAFE_KEY_RE.match(key):
            raise ValidationError("invalid storage key")
        return (self.prefix + "/" + key).lstrip("/") if self.prefix else key

    def put(self, key: str, data: bytes) -> str:
        self.client.put_object(Bucket=self.bucket, Key=self._key(key), Body=bytes(data))
        return key

    def get(self, key: str) -> bytes:
        obj = self.client.get_object(Bucket=self.bucket, Key=self._key(key))
        return obj["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self._key(key))

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._key(key))
            return True
        except Exception:
            return False
