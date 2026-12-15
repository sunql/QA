"""0214：模型网关能力维度 + Embedding 索引身份（P1-07 模型网关）。

背景：P1-07 任务书 §T02 要求冻结「**能力类型不串**」的路由契约，且契约必须
「以可执行断言落地」而不是文档描述。冻结它需要一个**落在数据上的判据** ——
此前 ``llm_config`` 只有 provider/model_name/成本/权重，没有任何维度能区分
「对话模型」与「向量模型」，于是「Chat 失败降级到 Embedding 模型」在数据层
不可表达、也不可断言。

本迁移加三列（纯结构、零数据语义变更、可逆）：

1. ``llm_config.capability_type``（String(20)，NOT NULL，默认 ``chat``）
   —— 路由契约的**唯一判据**。默认 ``chat`` ⇒ **存量行逐字等价于"全部是对话
   模型"** ⇒ 上线零行为变化。CHECK 约束把取值钉死在四个能力上
   （chat / embedding / rerank / vision）。

2. ``document_index_run.embedding_model``（String(128)，可空）
3. ``document_index_run.embedding_dimension``（Integer，可空）
   —— T06「Embedding 版本与索引绑定」的落点。此前该表只有 ``model_id``，
   而写入侧填的是 **env 里的默认模型名**（不是实际激活的 provider 的模型），
   索引行因此**无法判定自己是用哪个模型建的**；换版后旧索引与新查询会被静默
   混用。新列可空 ⇒ 存量 run 保持 NULL（"身份未知"），由读取侧按既定口径
   兼容放行并登记重建债。

回退（downgrade）：drop 三列 + drop CHECK。**数据可逆性**——
``capability_type`` 的信息量为「存量行全是 chat」，可由默认值无损重建；
``embedding_model`` / ``embedding_dimension`` 是**只增的观测字段**，
删列即丢弃观测值（不影响任何业务判定，因为读取侧把 NULL 视为"未知"）。

Revision ID: 0214；down_revision: "0213"。

Create Date: 2026-12-15
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0214"
down_revision = "0213"
branch_labels = None
depends_on = None

_LLM_CONFIG = "llm_config"
_DOCUMENT_INDEX_RUN = "document_index_run"

#: 能力取值域（与 ``app.domain.enums.ModelCapability`` 一一对应）。
_CAPABILITY_VALUES = ("chat", "embedding", "rerank", "vision")


def upgrade() -> None:
    op.add_column(
        _LLM_CONFIG,
        sa.Column(
            "capability_type",
            sa.String(length=20),
            nullable=False,
            server_default="chat",
        ),
    )
    op.create_check_constraint(
        "ck_llm_config_capability_type",
        _LLM_CONFIG,
        "capability_type IN ('chat', 'embedding', 'rerank', 'vision')",
    )

    op.add_column(
        _DOCUMENT_INDEX_RUN,
        sa.Column("embedding_model", sa.String(length=128), nullable=True),
    )
    op.add_column(
        _DOCUMENT_INDEX_RUN,
        sa.Column("embedding_dimension", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_llm_config_capability_type", _LLM_CONFIG, type_="check"
    )
    op.drop_column(_LLM_CONFIG, "capability_type")
    op.drop_column(_DOCUMENT_INDEX_RUN, "embedding_dimension")
    op.drop_column(_DOCUMENT_INDEX_RUN, "embedding_model")
