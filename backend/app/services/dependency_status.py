"""依赖范围状态口径（P1-03.T02）——状态词汇表的**唯一来源**。

三个状态词与 P1-03.T01 契约夹具
``Harness/changes/2026-12-14-p103-t01-dependency-contract/dependency-v1.json``
的 ``statusSemantics`` 逐字一致；测试用**同一份夹具**断言两侧不跑偏
（见 ``app/tests/unit/test_dependency_status.py``）。

含义（消费侧派生）：

- ``complete`` —— 执行时指纹已记录，且与**当前**授权下重算的指纹逐字相等
  ⇒ 该回答的数据范围可证，且当前规则与当时规则一致；
- ``narrowed`` —— 执行时指纹已记录，但与当前重算值不等
  ⇒ 行 / 列 / 脱敏范围已收窄，旧聚合值（在更宽策略下算出的）不得继续展示；
- ``unknown`` —— 无法判定 ⇒ **不可证**。两种成因：
  (a) 执行时未记录指纹（存量行 / 无身份路径 / 无数据执行）；
  (b) 当前范围重算不出来（引用解析不出）。

**unknown 的放行行为沿用 P1-03.T01 的既定决策**：不因 unknown 而隔离
（推翻会隔离全部存量历史，需业务确认追溯强度）。本批只把它**标记出来**
（见 ``ChatMessageRead.policy_status``）。

**``narrowed`` 这个词的方向性是契约继承来的，不是本模块证出来的**：指纹是
**不透明哈希**，比较只能得出「相等 / 不等」，判不出「变宽还是变窄」——
而授权**变宽**（新增可见列 / 新增行谓词）同样会让指纹不等 ⇒ 也会落进
``narrowed``。T01 契约夹具 ``statusSemantics.narrowed`` 本身就是这么定义的
（"recorded != current ⇒ 行列/脱敏已收窄"），本批**逐字沿用**该口径以保证
与契约一致。⇒ 使用方须知：``narrowed`` = 「与当时不一致」，**不等于**
「已证明变窄」。方向判定需要两侧策略的**结构化差分**（随 T03 的存储设计）。
隔离侧是 fail-safe（宁可多隔离），受影响的只有「标记」这一层的措辞。

判定口径的一处**细化**（与夹具措辞的差异，刻意为之）：

夹具把 ``complete`` 描述为「三列齐备」。本模块改用**指纹列**作为可证判据：
``policy_assets`` 在「整体放行 / 无逐资产约束」时本就为空 ⇒ 落库为 NULL
（见 ``chat_context._policySnapshotColumns``），此时三列不齐备但范围**完全可证**。
指纹才是 J03 比对的决定性列，故以其为准。
"""

from __future__ import annotations

#: 执行时指纹已记录，且与当前重算值一致（范围可证，规则未变）。
DEPENDENCY_STATUS_COMPLETE = "complete"

#: 无法判定 ⇒ **不可证**（未记录指纹，或当前范围重算不出来）。
DEPENDENCY_STATUS_UNKNOWN = "unknown"

#: 执行时指纹已记录，但与当前重算值不等（**与当时不一致**）。
#: ⚠️ 词源来自 T01 契约（"recorded != current ⇒ 已收窄"），但指纹是**不透明
#: 哈希** ⇒ 比较判不出「变宽还是变窄」⇒ 该词**不等于**「已证明变窄」。
#: 方向判定需两侧策略的结构化差分（随 T03）。详见模块 docstring。
DEPENDENCY_STATUS_NARROWED = "narrowed"

#: 三个状态词（顺序固定，测试与文档共用）。
DEPENDENCY_STATUSES = (
    DEPENDENCY_STATUS_COMPLETE,
    DEPENDENCY_STATUS_UNKNOWN,
    DEPENDENCY_STATUS_NARROWED,
)


def deriveDependencyStatus(*, recorded: str | None, current: str | None) -> str:
    """派生依赖范围状态（纯函数，无 IO）。

    - 两端都有指纹且相等 ⇒ ``complete``；
    - 两端都有指纹且不等 ⇒ ``narrowed``；
    - 任一端缺失 ⇒ ``unknown``（不可证）。
    """
    if not recorded or not current:
        return DEPENDENCY_STATUS_UNKNOWN
    if recorded == current:
        return DEPENDENCY_STATUS_COMPLETE
    return DEPENDENCY_STATUS_NARROWED

