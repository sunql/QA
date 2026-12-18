"""A04.01 **模型维度**登记册（评测批次的模型身份；离线声明，不连库）。

## 为什么要有模型维度

A04.01 要求「逐题关联来源、日期、**模型**、角色、真值、版本和审批凭据」。
V1.3 之前题库只绑定了**数据版本**（``as_of`` + ``snapshot``），**没有模型维度**：

- 同一道题在**不同模型版本**下期望的作答形态（引用粒度、口径解释深度）不同；
- 验收矩阵 **A04-C04「模型或数据版本变化 ⇒ 生成新批次并核验批准适用性」**
  要求「批准结论」绑定到具体模型版本，否则换模型后旧结论会被误用。

⇒ 模型版本进入**三层**：① 题目（``model_ref``：这题是**对哪个模型**签的核）；
② 批次（``batch.modelVersions``：本批**用哪些模型**跑）；③ 快照（``manifest.batch``）。

## 为什么登记册默认是空的

生产可用模型在 ``llm_model_config`` 表 + ``system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS``
（见 :mod:`app.services.model_gateway.sensitivity`）。本模块**离线**、不连库 ⇒
**不猜测生产模型名**：默认登记册为空，需要时由调用方用 :func:`declareModel`
**显式声明**（返回新元组，不改原对象 —— 遵守不可变约定）。

未声明 / 未绑定 ⇒ 状态为 ``unbound``（**unknown，不写 0**），
并由 :mod:`scripts.eval.fusion.approval` 登记为缺件 ``MODEL_REF_UNBOUND``。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "EvalModel",
    "MODEL_REGISTRY",
    "MODEL_BINDING_BOUND",
    "MODEL_BINDING_UNBOUND",
    "declareModel",
    "modelByRef",
    "modelRefOf",
    "modelBindingStatus",
    "modelRefsOf",
]

#: 题目已绑定模型版本。
MODEL_BINDING_BOUND = "bound"
#: 题目未绑定模型版本（**unknown**，不是「没有这个模型」）。
MODEL_BINDING_UNBOUND = "unbound"


@dataclass(frozen=True)
class EvalModel:
    """一个评测批次可用的模型身份声明。"""

    ref: str
    provider: str
    modelName: str
    version: str
    note: str = ""

    def identity(self) -> str:
        """稳定身份串（``provider:model@version``）—— 进批次与哈希。"""
        return f"{self.provider}:{self.modelName}@{self.version}"

    def toDict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "provider": self.provider,
            "model_name": self.modelName,
            "version": self.version,
            "identity": self.identity(),
            "note": self.note,
        }


#: 已声明的评测模型（默认空 —— 生产模型名不猜，见模块说明）。
MODEL_REGISTRY: tuple[EvalModel, ...] = ()


def declareModel(
    registry: tuple[EvalModel, ...], model: EvalModel
) -> tuple[EvalModel, ...]:
    """登记一个模型；返回**新**元组（不修改入参，遵守不可变约定）。"""
    kept = tuple(item for item in registry if item.ref != model.ref)
    return (*kept, model)


def modelByRef(
    registry: tuple[EvalModel, ...], ref: str
) -> EvalModel | None:
    """按 ``ref`` 取模型声明；未登记 ⇒ ``None``（**不静默造一个**）。"""
    target = (ref or "").strip()
    if not target:
        return None
    for model in registry:
        if model.ref == target:
            return model
    return None


def modelRefOf(case: dict[str, Any]) -> str:
    """题目绑定的模型引用（``model_ref``）；未绑定 ⇒ 空串。"""
    if not isinstance(case, dict):
        return ""
    return str(case.get("model_ref") or "").strip()


def modelBindingStatus(case: dict[str, Any]) -> str:
    """题目的模型绑定状态（``bound`` / ``unbound``）。"""
    return (
        MODEL_BINDING_BOUND if modelRefOf(case) else MODEL_BINDING_UNBOUND
    )


def modelRefsOf(cases: list[dict[str, Any]]) -> tuple[str, ...]:
    """一组题目用到的模型引用（去重、排序）。"""
    refs = {modelRefOf(case) for case in cases if isinstance(case, dict)}
    return tuple(sorted(ref for ref in refs if ref))
