"""版本化向量底座：``document_index_run``（批 3a 0188/0189）。

批 3b Task 1 自 ``document_pipeline_models`` 迁出（文档域大文件瘦身，
≤800 行台账）；原位 re-export 保持
``from app.domain.document_pipeline_models import DocumentIndexRun``
的 import 兼容（``document_pipeline_models`` 以 **import 模块不取类名**
方式引用本模块——本模块反过来 ``from app.domain.models import Base, ...``，
环上取类名会撞 partially initialized module，模块 import 走 sys.modules
回退，任何 import 顺序都成立）。

**Base.metadata 注册链不变**：``app/domain/models.py`` →
``document_pipeline_models`` → 本模块（drift 工具只认 domain models 的
``Base.metadata``，链断 ⇒ 表被误报 ``missing_table``）。

一行 = 一次向量索引批次（对账载体：expected_count vs written_count 对 v2
集合记账）。RESTRICT FK 挂 ``document_version`` / ``document_parse_run``：
删除序红线（批 2a/2b-iii 同款）——必须先于 parse_run / version 删除，
``document_service.deleteDocument`` 级联序已补 index_run 跳。
"""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.models import Base, BigIntFk, BigIntPk, TimestampMixin

#: 向量批次状态机常量（CHECK 与迁移 0190 逐字一致；0190 起 VERIFIED/RETIRED）。
#: ⚠️ 改这里必须同步改迁移 0190（`_STATE_CHECK`）——两处字符串逐字对称
#: （0188/0189 CHECK 两处同步已知坑；test_publish_pointer_migration 钉住）。
INDEX_RUN_STATE_PENDING = "PENDING"
INDEX_RUN_STATE_WRITING = "WRITING"
INDEX_RUN_STATE_WRITTEN = "WRITTEN"
INDEX_RUN_STATE_VERIFIED = "VERIFIED"
INDEX_RUN_STATE_RETIRED = "RETIRED"
INDEX_RUN_STATE_FAILED = "FAILED"
INDEX_RUN_STATE_CHECK = (
    "state IN ('PENDING','WRITING','WRITTEN','VERIFIED','RETIRED','FAILED')"
)


class DocumentIndexRun(Base, TimestampMixin):
    """向量索引批次（批 3a）：版本内一次向量化 = 一行，v2 影子写的记账头。

    ``run_no`` 版本内序号（``(version_id, run_no)`` UNIQUE）；``model_id``/
    ``chunk_profile`` 记录本批次用的嵌入模型标识与切分配置标识（chunk_id
    稳定口径的输入之一）；``expected_count``/``written_count`` 支撑写后对账
    （不一致 ⇒ FAILED + ``error_code``）。
    """

    __tablename__ = "document_index_run"

    __table_args__ = (
        # ⚠️ **UNIQUE**（不是普通索引）：同版本内 run_no 唯一（幂等重跑的
        # DB 层兜底）。ORM 与迁移 0188 必须双向一致（本仓 schema drift 已知坑）。
        sa.Index("uq_document_index_run_no", "version_id", "run_no", unique=True),
        # 批 5c（0198）：看板 index 耗时查询按 created_time 扫时间窗。
        # ORM 与迁移 0198 双向一致（本仓 schema drift 已知坑）。
        sa.Index("ix_document_index_run_created_at", "created_time"),
        sa.CheckConstraint(INDEX_RUN_STATE_CHECK, name="ck_document_index_run_state"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_document_index_run_version",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["parse_run_id"],
            ["document_parse_run.id"],
            name="fk_document_index_run_parse_run",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPk, primary_key=True, autoincrement=True)
    #: 所属版本（0189 起可空）：NULL = **哨兵 run**（手动向量化/同步上传路径，
    #: 内存解析直切无版本行可挂；v2 记录侧以 0 表达同款哨兵）。FK 仍 RESTRICT。
    version_id: Mapped[int | None] = mapped_column(BigIntFk, nullable=True)
    #: 溯源 parse run（0189 起可空）：NULL = 哨兵 run（无 DB blocks，内存解析
    #: 直切；v2 记录侧 parse_run_id=0 同款哨兵）。
    parse_run_id: Mapped[int | None] = mapped_column(BigIntFk, nullable=True)
    #: 版本内批次序号（UNIQUE per version；chunk_id 口径 ``v{version}r{run_no}``）
    run_no: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    #: 嵌入模型标识（本批次实际用的模型）
    model_id: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    #: **实际激活的** embedding provider 的模型名（0214，P1-07 T06）。
    #:
    #: ⚠️ 与 ``model_id`` 的差别是**关键**的：``model_id`` 写入的是 env 里的
    #: 默认模型名，**不是**真正建向量时用的模型（见
    #: ``services/document_index_run_open.py``）⇒ 它无法判定索引归属哪个模型。
    #: 本列记的是「建这批向量时实际用的 provider 模型名」+ 维度，是
    #: 「换版不混用」判定的**数据依据**。
    #:
    #: 可空 ⇒ 存量批次为 NULL（身份未知，读取侧按既定口径兼容放行并登记重建债）。
    embedding_model: Mapped[str | None] = mapped_column(sa.String(128), nullable=True)
    #: 建这批向量时的向量维度（换模型可能维度不变 ⇒ 只比模型名不够）。
    embedding_dimension: Mapped[int | None] = mapped_column(sa.Integer, nullable=True)
    #: 切分配置标识（切分参数指纹；chunk_profile）
    chunk_profile: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    #: 预期片段数（切分产出；对账分母）
    expected_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: 实际写入 v2 的片段数（对账分子）
    written_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, default=0)
    #: 批次状态（PENDING → WRITING → WRITTEN → VERIFIED → RETIRED / FAILED；
    #: 0190 起六值——VERIFIED = 对账通过可发布，RETIRED = 被 newer 批次取代/
    #: 清理标记。发布/清理链见批 3b 设计 §发布/回退时序）
    state: Mapped[str] = mapped_column(
        sa.String(16), nullable=False, default=INDEX_RUN_STATE_PENDING
    )
    #: 失败码（终态 FAILED 时落）
    error_code: Mapped[str | None] = mapped_column(sa.String(64), nullable=True)
