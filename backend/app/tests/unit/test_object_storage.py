"""对象存储客户端单测（P0 溯源地基）。MinIO 客户端被 mock。"""

from __future__ import annotations

from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest

from app.infrastructure.object_storage import (
    ObjectStorageError,
    buildSourceObjectName,
    deleteSourceObject,
    hashContent,
    hashStream,
    putSourceObject,
    putSourceObjectStream,
    sourceObjectExists,
)


class TestHashContent:
    def test_sha256_known_value(self) -> None:
        # echo -n "" | sha256sum
        assert hashContent(b"") == (
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        )

    def test_same_content_same_hash(self) -> None:
        assert hashContent(b"abc") == hashContent(b"abc")

    def test_different_content_different_hash(self) -> None:
        assert hashContent(b"abc") != hashContent(b"abd")


class TestBuildSourceObjectName:
    def test_content_addressed_layout(self) -> None:
        h = hashContent(b"abc")
        name = buildSourceObjectName(h, "制度.pdf")
        assert name == f"sources/{h[:2]}/{h}/制度.pdf"

    def test_same_content_same_name_regardless_of_filename(self) -> None:
        h = hashContent(b"abc")
        assert buildSourceObjectName(h, "a.pdf") != buildSourceObjectName(h, "b.pdf")

    def test_path_traversal_in_filename_is_neutralized(self) -> None:
        h = hashContent(b"abc")
        name = buildSourceObjectName(h, "../../etc/passwd")
        assert ".." not in name
        assert name.startswith(f"sources/{h[:2]}/{h}/")


class TestPutSourceObject:
    def test_missing_config_raises(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            with pytest.raises(ObjectStorageError, match="MINIO_ENDPOINT"):
                putSourceObject("sources/aa/x/a.pdf", b"data", "application/pdf")

    def test_returns_s3_url(self) -> None:
        fake = MagicMock()
        with patch.dict(
            "os.environ",
            {
                "MINIO_ENDPOINT": "objects:9000",
                "MINIO_ROOT_USER": "u",
                "MINIO_ROOT_PASSWORD": "p",
            },
        ), patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ):
            url = putSourceObject("sources/aa/x/a.pdf", b"data", "application/pdf")
        assert url == "s3://qa-knowledge-sources/sources/aa/x/a.pdf"
        fake.put_object.assert_called_once()

    def test_client_error_wrapped_as_object_storage_error(self) -> None:
        fake = MagicMock()
        fake.put_object.side_effect = RuntimeError("connection refused")
        with patch.dict(
            "os.environ",
            {
                "MINIO_ENDPOINT": "objects:9000",
                "MINIO_ROOT_USER": "u",
                "MINIO_ROOT_PASSWORD": "p",
            },
        ), patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ), pytest.raises(ObjectStorageError, match="connection refused"):
            putSourceObject("sources/aa/x/a.pdf", b"data", "application/pdf")


class TestHashStream:
    def test_matches_hashContent(self) -> None:
        stream = BytesIO(b"abc")
        digest, size = hashStream(stream)
        assert digest == hashContent(b"abc")
        assert size == 3

    def test_empty_stream(self) -> None:
        digest, size = hashStream(BytesIO(b""))
        assert digest == hashContent(b"")
        assert size == 0

    def test_reads_in_chunks_without_truncation(self) -> None:
        body = b"x" * 4096
        digest, size = hashStream(BytesIO(body), chunkSize=7)
        assert digest == hashContent(body)
        assert size == len(body)

    def test_rejects_non_positive_chunk_size(self) -> None:
        with pytest.raises(ValueError):
            hashStream(BytesIO(b"abc"), chunkSize=0)


class TestPutSourceObjectStream:
    def test_streams_to_client_with_length(self) -> None:
        fake = MagicMock()
        fake.bucket_exists.return_value = True
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ):
            url = putSourceObjectStream(
                "sources/aa/x/a.pdf",
                BytesIO(b"data"),
                "application/pdf",
                length=4,
            )
        assert url == "s3://qa-knowledge-sources/sources/aa/x/a.pdf"
        fake.put_object.assert_called_once()
        _, kwargs = fake.put_object.call_args
        assert kwargs["length"] == 4
        assert kwargs["content_type"] == "application/pdf"

    def test_derives_length_when_not_given(self) -> None:
        fake = MagicMock()
        fake.bucket_exists.return_value = True
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ):
            putSourceObjectStream(
                "sources/aa/x/a.pdf", BytesIO(b"data"), "application/pdf"
            )
        _, kwargs = fake.put_object.call_args
        assert kwargs["length"] == 4

    def test_client_error_wrapped(self) -> None:
        fake = MagicMock()
        fake.bucket_exists.return_value = True
        fake.put_object.side_effect = RuntimeError("boom")
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ), pytest.raises(ObjectStorageError, match="boom"):
            putSourceObjectStream(
                "sources/aa/x/a.pdf", BytesIO(b"data"), "application/pdf"
            )

    def test_non_seekable_stream_rejected(self) -> None:
        fake = MagicMock()
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ), pytest.raises(ObjectStorageError, match="不可回绕"):
            putSourceObjectStream(
                "sources/aa/x/a.pdf", object(), "application/pdf", length=4
            )


class TestSourceObjectExistsAndDelete:
    def test_exists_true_when_stat_succeeds(self) -> None:
        fake = MagicMock()
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ):
            assert sourceObjectExists("sources/aa/x/a.pdf") is True

    def test_exists_false_when_stat_raises(self) -> None:
        fake = MagicMock()
        fake.stat_object.side_effect = RuntimeError("NoSuchKey")
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ):
            assert sourceObjectExists("sources/aa/x/a.pdf") is False

    def test_delete_calls_remove_object(self) -> None:
        fake = MagicMock()
        fake.bucket_exists.return_value = True
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ):
            deleteSourceObject("sources/aa/x/a.pdf")
        fake.remove_object.assert_called_once_with(
            "qa-knowledge-sources", "sources/aa/x/a.pdf"
        )

    def test_delete_error_wrapped(self) -> None:
        fake = MagicMock()
        fake.bucket_exists.return_value = True
        fake.remove_object.side_effect = RuntimeError("network down")
        with patch(
            "app.infrastructure.object_storage._getClient", return_value=fake
        ), pytest.raises(ObjectStorageError, match="network down"):
            deleteSourceObject("sources/aa/x/a.pdf")
