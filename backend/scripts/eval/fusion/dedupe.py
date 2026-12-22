"""V1.5 INT-03.T06 去重与重试台账（**无重复计分、无假成功**）。

## 口径

| 概念 | 定义 |
|---|---|
| **主记录** | ``(题号, 模式, 候选版本)`` 下 **attempt == 1** 的那一条；唯一 |
| **重试** | ``attempt >= 2`` 的记录：**另存**，**不覆盖**主记录、不挑最高分 |
| **候选版本** | 同一批次的候选（提交/镜像/批次标识）；换候选 ⇒ 换键 |
| **假成功** | 超时 / 依赖不可用 / 输出不可解析 ⇒ 状态 **不是** PASS，且**不得**计成功 |

⚠️ **分母口径**：重试**不扩充分母**（同一 ``(题号, 模式, 候选版本)`` 只算一条）；
换候选版本才算**新的**一条（并在报告里单列，避免把重复执行算成新增题）。

## 与 A05 主记录的关系

A05 的 :class:`scripts.eval.fusion.main_record.MainRecordLedger` 键是
``(batch, question_id, mode)``；本模块在其之上加**候选版本**维度
（V1.5 需要「同题不同候选」并存），并额外管**重试另存**与**假成功拦截**。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "STATUS_PASS",
    "STATUS_FAIL",
    "STATUS_BLOCKED",
    "STATUS_TIMEOUT",
    "MAIN_ATTEMPT",
    "AttemptRecord",
    "AttemptLedger",
    "dedupeKey",
    "isSuccessStatus",
]

#: 通过。
STATUS_PASS = "PASS"
#: 失败（期望 vs 实测不符）。
STATUS_FAIL = "FAIL"
#: 依赖不可用 / 配置缺失。
STATUS_BLOCKED = "BLOCKED"
#: 模型超时（**不算成功**）。
STATUS_TIMEOUT = "TIMEOUT"

#: 主记录的 attempt 值。
MAIN_ATTEMPT = 1


def isSuccessStatus(status: str) -> bool:
    """该状态是否可计为成功（**只有 PASS 算**）。"""
    return status == STATUS_PASS


@dataclass(frozen=True)
class AttemptRecord:
    """一条运行尝试记录（不可变）。"""

    sampleId: str
    mode: str
    candidateVersion: str
    attempt: int
    status: str
    detail: str = ""
    payload: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        """去重键（题号 × 模式 × 候选版本）。"""
        return dedupeKey(self.sampleId, self.mode, self.candidateVersion)

    @property
    def isMain(self) -> bool:
        """是否主记录（attempt == 1）。"""
        return self.attempt == MAIN_ATTEMPT

    def toDict(self) -> dict[str, Any]:
        return {
            "sample_id": self.sampleId,
            "mode": self.mode,
            "candidate_version": self.candidateVersion,
            "attempt": self.attempt,
            "status": self.status,
            "detail": self.detail,
            "dedupe_key": self.key,
            "is_main": self.isMain,
        }


def dedupeKey(sampleId: str, mode: str, candidateVersion: str) -> str:
    """去重键（题号 × 模式 × 候选版本）。"""
    return f"{sampleId}#{mode}@{candidateVersion}"


class AttemptLedger:
    """尝试台账（主记录唯一 + 重试另存 + 假成功拦截）。"""

    def __init__(self) -> None:
        self._records: list[AttemptRecord] = []

    @property
    def records(self) -> list[AttemptRecord]:
        """全部记录（按登记顺序；**返回新列表**）。"""
        return list(self._records)

    def mainRecords(self) -> list[AttemptRecord]:
        """主记录（attempt == 1，按登记顺序）。"""
        return [record for record in self._records if record.isMain]

    def retries(self) -> list[AttemptRecord]:
        """重试记录（attempt >= 2，按登记顺序）。"""
        return [record for record in self._records if not record.isMain]

    def hasMain(self, sampleId: str, mode: str, candidateVersion: str) -> bool:
        """该键是否已有主记录。"""
        key = dedupeKey(sampleId, mode, candidateVersion)
        return any(record.key == key and record.isMain for record in self._records)

    def register(self, record: AttemptRecord) -> AttemptRecord:
        """登记一条尝试。

        Raises:
            ValueError: 同一 ``(题号, 模式, 候选版本, attempt)`` 重复登记
                （⇒ 重复计分，必须拒绝而不是覆盖）。
        """
        for existing in self._records:
            if (
                existing.key == record.key
                and existing.attempt == record.attempt
            ):
                raise ValueError(
                    "重复登记的尝试记录："
                    f"{record.key}#attempt={record.attempt}（不得覆盖原记录）"
                )
        self._records.append(record)
        return record

    def counts(self) -> dict[str, int]:
        """状态分布（按状态计数；**没有的状态不出现**，不写 0）。"""
        counts: dict[str, int] = {}
        for record in self._records:
            counts[record.status] = counts.get(record.status, 0) + 1
        return counts

    def successCount(self) -> int:
        """可计成功的记录数（**只有 PASS**；超时 / 阻塞不算）。"""
        return sum(1 for record in self.mainRecords() if isSuccessStatus(record.status))

    def missingCount(self, expectedKeys: list[str]) -> int:
        """缺结果的键数（**缺结果不能签 G2**）。"""
        present = {record.key for record in self.mainRecords()}
        return len([key for key in expectedKeys if key not in present])

    def duplicateMainKeys(self) -> list[str]:
        """出现多条主记录的键（**结构冲突**，须报出而不是悄悄取第一条）。"""
        seen: dict[str, int] = {}
        for record in self.mainRecords():
            seen[record.key] = seen.get(record.key, 0) + 1
        return sorted(key for key, count in seen.items() if count > 1)
