"""A04 通用哈希口径（**唯一**规范化序列化入口）。

抽出独立模块的原因：``manifest.py``（快照）与 ``sets.py``（集合）都需要同一套
哈希口径；若 ``sets.py`` 从 ``manifest.py`` 导入，``manifest.py`` 又要 import
``sets.py``（汇总预跑集 / 正式集）⇒ **循环导入**。

⇒ 哈希原语放这里，两个模块都依赖它（单向依赖，无环）。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

__all__ = ["canonicalJson", "fileSha256", "sha256Text"]


def canonicalJson(payload: Any) -> str:
    """规范化 JSON（键排序、无多余空白）—— 哈希用的唯一序列化口径。"""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256Text(text: str) -> str:
    """文本 SHA-256（十六进制）。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fileSha256(path: str) -> str:
    """文件 SHA-256（十六进制全量）。"""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()
