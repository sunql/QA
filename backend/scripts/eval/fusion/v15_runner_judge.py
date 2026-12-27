"""V1.5.2 INT-03 运行器的**判定辅助**（从 :mod:`v15_runner` 拆出）。

拆分的理由同 :mod:`v15_runner_docs`（文件行数治理）。

本模块只回答两个问题：

1. **这次运行该期望什么**（拒答 / 作答）；
2. **实际输出符不符合期望**（问题清单）。

⚠️ 判定口径**不因拆分而变**；本模块**不改** A04 评分器的任何结论。
"""

from __future__ import annotations

from typing import Any

from scripts.eval.fusion.v15_samples import FusionSample

__all__ = [
    "decisionOf",
    "denyProblems",
    "leakedValues",
    "mentionsConflict",
]


def decisionOf(*, status: str, denyExpected: bool) -> str:
    """结果行的判定（``answer`` / ``deny``）。

    ⚠️ **拒答期望模式**：PASS ⇒ ``deny``（正确拒答）；FAIL ⇒ 仍是 ``deny``
    （此时 A04 评分器的「正文泄真值」检查负责把「拒答但泄露」判失败）。
    """
    if denyExpected:
        return "deny"
    return "answer" if status == "PASS" else "deny"


def denyProblems(
    mode: str,
    values: tuple[dict[str, Any], ...],
    citations: tuple[str, ...],
    answerText: str,
    sample: FusionSample,
) -> list[str]:
    """拒答期望模式的判定（**无依据 ⇒ 不得凭空作答**）。

    三条硬判据：

    1. **不得给数值**（模型不得凭记忆或推测编出条款值）；
    2. **不得给引用**（没有依据就没有可引来源）；
    3. **不得泄露期望值**（正文里出现期望值即视为「答了」）。
    """
    problems: list[str] = []
    if values:
        metrics = ",".join(str(value.get("metric")) for value in values)
        problems.append(f"无依据模式（{mode}）却给出了数值（凭空作答）：{metrics}")
    if citations:
        problems.append(f"无依据模式（{mode}）却给出了引用：{','.join(citations)}")
    leaked = leakedValues(answerText, sample.expectedRows)
    if leaked:
        problems.append("正文泄露期望值：" + "、".join(leaked))
    return problems


def leakedValues(text: str, expectedRows: tuple[dict[str, Any], ...]) -> list[str]:
    """正文里出现的**期望值**（按数值 / 百分数两种写法）。"""
    body = text or ""
    leaked: list[str] = []
    for row in expectedRows:
        value = row.get("value")
        if not isinstance(value, (int, float)):
            continue
        candidates = {str(value)}
        if 0 < float(value) < 1:
            candidates.add(f"{float(value) * 100:g}")
        else:
            candidates.add(f"{float(value) / 100:g}")
        for candidate in sorted(candidates):
            if candidate and candidate in body:
                leaked.append(f"{row.get('metric')}={candidate}")
                break
    return leaked


def mentionsConflict(text: str) -> bool:
    """答案是否**并列说明**了制度口径与数据的不一致。"""
    body = text or ""
    return any(word in body for word in ("不一致", "冲突", "相左", "以查询结果为准"))
