"""document_receive 接收管线单元测试：魔数 / zip 预算 / 大小边界 / 哈希与对象名。

这些用例锁的是从 upload-async 抽取出来的「行为契约」：既有
``app/tests/integration/test_document_upload_async_api.py`` 不改一行且全绿，
才是零行为变化的证明；本文件只单测抽取出的函数本身。

测试上限时把 ``MAX_UPLOAD_BYTES`` 压小（测机制不测数字，同
``test_upload_size_limit.py`` 口径），避免每次分配 50 MB。
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException, UploadFile

from app.infrastructure.object_storage import DEFAULT_BUCKET
from app.services.document_receive import (
    DOCX_MIME,
    MAX_UPLOAD_BYTES,
    assertMagicBytes,
    assertZipBudget,
    receiveUploadedSource,
)


def _docxBytes(*, body: str = "<doc/>", extraEntries: int = 0) -> bytes:
    """最小合法 docx（PK 魔数 + zip 容器）。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", body)
        for i in range(extraEntries):
            zf.writestr(f"word/part{i}.xml", "<x/>")
    return buf.getvalue()


class _FakeMinio:
    """最小 MinIO 替身：只实现接收管线用到的桶/对象操作。"""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}
        self.putCalls: list[dict[str, Any]] = []

    def bucket_exists(self, bucket: str) -> bool:
        return True

    def make_bucket(self, bucket: str) -> None:
        return None

    def stat_object(self, bucket: str, objectName: str) -> Any:
        if (bucket, objectName) not in self.objects:
            raise RuntimeError("NoSuchKey: not found")
        return SimpleNamespace(size=len(self.objects[(bucket, objectName)]))

    def put_object(
        self, bucket, objectName, data, length=None, content_type=None
    ) -> None:
        content = data.read() if hasattr(data, "read") else bytes(data)
        self.objects[(bucket, objectName)] = content
        self.putCalls.append(
            {
                "bucket": bucket,
                "objectName": objectName,
                "content": content,
                "length": length,
                "contentType": content_type,
            }
        )


@pytest.fixture()
def fakeMinio(monkeypatch: pytest.MonkeyPatch) -> _FakeMinio:
    fake = _FakeMinio()
    monkeypatch.setattr(
        "app.infrastructure.object_storage._getClient", lambda: fake
    )
    return fake


# --- 魔数 ---------------------------------------------------------------


def test_assert_magic_bytes_rejects_forged_docx() -> None:
    """声明 docx 但文件头不是 PK ⇒ 400（伪造后缀）。"""
    with pytest.raises(HTTPException) as ei:
        assertMagicBytes(b"not-a-zip", DOCX_MIME)
    assert ei.value.status_code == 400


def test_assert_magic_bytes_accepts_valid_docx() -> None:
    assertMagicBytes(_docxBytes(), DOCX_MIME)


def test_assert_magic_bytes_skips_mime_without_signature() -> None:
    """纯文本等无魔数类型跳过校验（不得误伤）。"""
    assertMagicBytes(b"plain text", "text/plain")


# --- zip 预算 -----------------------------------------------------------


def test_assert_zip_budget_rejects_entry_explosion() -> None:
    """docx 条目数超过预算 ⇒ 400（zip 炸弹拦截）。"""
    stream = io.BytesIO(_docxBytes(extraEntries=500))  # 2 + 500 > 500
    with pytest.raises(HTTPException) as ei:
        assertZipBudget(stream, DOCX_MIME)
    assert ei.value.status_code == 400


def test_assert_zip_budget_rejects_corrupt_container() -> None:
    """PK 魔数对但 zip 结构损坏 ⇒ 400（而不是让 zipfile 抛到 500）。"""
    stream = io.BytesIO(b"PK\x03\x04garbage")
    with pytest.raises(HTTPException) as ei:
        assertZipBudget(stream, DOCX_MIME)
    assert ei.value.status_code == 400


def test_assert_zip_budget_ignores_non_zip_mime() -> None:
    """非 zip 容器类型直接跳过（stream 甚至不必是合法 zip）。"""
    assertZipBudget(io.BytesIO(b"anything"), "text/plain")


# --- receiveUploadedSource ---------------------------------------------


async def test_receive_rejects_oversize(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """超过上传上限 ⇒ 413。"""
    from app.services import document_receive as receiveModule

    monkeypatch.setattr(receiveModule, "MAX_UPLOAD_BYTES", 1024)
    big = io.BytesIO(b"\x00" * 2048)
    file = UploadFile(file=big, filename="big.bin")
    with pytest.raises(HTTPException) as ei:
        await receiveUploadedSource(
            file=file, mime="text/plain", filename="big.bin"
        )
    assert ei.value.status_code == 413


async def test_receive_rejects_empty_file() -> None:
    file = UploadFile(file=io.BytesIO(b""), filename="empty.txt")
    with pytest.raises(HTTPException) as ei:
        await receiveUploadedSource(
            file=file, mime="text/plain", filename="empty.txt"
        )
    assert ei.value.status_code == 400


async def test_receive_rejects_magic_mismatch() -> None:
    file = UploadFile(file=io.BytesIO(b"not-a-zip"), filename="fake.docx")
    with pytest.raises(HTTPException) as ei:
        await receiveUploadedSource(
            file=file, mime=DOCX_MIME, filename="fake.docx"
        )
    assert ei.value.status_code == 400


async def test_receive_success_hashes_and_writes_source(
    fakeMinio: _FakeMinio,
) -> None:
    """成功路径：SHA-256/字节数/内容寻址对象名/写入 URL 一并返回。"""
    payload = _docxBytes()
    file = UploadFile(file=io.BytesIO(payload), filename="t.docx")

    received = await receiveUploadedSource(
        file=file, mime=DOCX_MIME, filename="t.docx"
    )

    expectedHash = hashlib.sha256(payload).hexdigest()
    assert received.content_hash == expectedHash
    assert received.file_size == len(payload)
    assert received.mime_type == DOCX_MIME
    assert received.created_object is True
    assert received.object_name == (
        f"sources/{expectedHash[:2]}/{expectedHash}/t.docx"
    )
    assert received.object_url == f"s3://{DEFAULT_BUCKET}/{received.object_name}"
    assert len(fakeMinio.putCalls) == 1
    assert fakeMinio.putCalls[0]["content"] == payload
    assert fakeMinio.putCalls[0]["length"] == len(payload)


async def test_receive_reuses_existing_object_without_rewrite(
    fakeMinio: _FakeMinio,
) -> None:
    """内容寻址去重：对象已存在 ⇒ 不重写、created_object=False（不误删他人源文件）。"""
    payload = _docxBytes()
    contentHash = hashlib.sha256(payload).hexdigest()
    objectName = f"sources/{contentHash[:2]}/{contentHash}/t.docx"
    fakeMinio.objects[(DEFAULT_BUCKET, objectName)] = payload

    received = await receiveUploadedSource(
        file=UploadFile(file=io.BytesIO(payload), filename="t.docx"),
        mime=DOCX_MIME,
        filename="t.docx",
    )

    assert received.created_object is False
    assert received.object_url == f"s3://{DEFAULT_BUCKET}/{objectName}"
    assert fakeMinio.putCalls == []


def test_max_upload_bytes_is_still_fifty_mb() -> None:
    """迁移常量不得改值：50 MB 是既有契约。"""
    assert MAX_UPLOAD_BYTES == 50 * 1024 * 1024
