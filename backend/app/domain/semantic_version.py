"""语义版本标识（复用 ONT-03 发布版本，不新建第二套版本体系）。

语义版本 = 一份 ``semantic_release`` 发布行的身份投影：

    (releaseId, version, manifestHash, schemaVersion, domainCode, status)
    + baseReleaseId（审批基线；ONLY 治理元数据，NULL = 未知）

任何消费方（C4 受控查询 / ONT-04 指标解释 / ONT-05 动作绑定试算 /
P1-08 应用清单 / ONT-06 只读演示）都应引用**同一个**标识，不得自行
编造版本号（例如自造 ``"ONT05-SANDBOX-V1"`` 之类的字符串代替发布版本）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class SemanticVersionRef:
    """一次查询钉住的语义版本标识（不可变）。"""

    releaseId: int
    version: str
    manifestHash: str
    schemaVersion: str
    domainCode: str | None
    status: str
    baseReleaseId: int | None = None


def semanticVersionRefFromSnapshot(
    snapshot: Any, *, baseReleaseId: int | None = None
) -> SemanticVersionRef:
    """从 ``SemanticReleaseSnapshot``（鸭子类型）构造版本标识。

    ``snapshot`` 必须携带 ``id`` / ``version`` / ``manifest_hash`` /
    ``schema_version`` / ``domain_code`` / ``status`` —— 缺字段直接报错（不猜）。
    """
    return SemanticVersionRef(
        releaseId=int(snapshot.id),
        version=str(snapshot.version),
        manifestHash=str(snapshot.manifest_hash),
        schemaVersion=str(snapshot.schema_version),
        domainCode=getattr(snapshot, "domain_code", None),
        status=str(getattr(snapshot, "status", "")),
        baseReleaseId=baseReleaseId,
    )
