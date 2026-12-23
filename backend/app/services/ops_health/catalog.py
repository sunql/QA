"""探针清单（OPS-02）——每项探针登记来源、时限、阈值、处置建议与责任人。

清单是**交付物之一**（「交付探针清单、阈值来源、故障演练和运维步骤」），
也是代码侧的 SSOT：API 的 ``GET /api/v1/ops-health/probes`` 直接返回它。

⚠️ **阈值来源的诚实口径**：本包给出的是**建议值**，来源一律标
``建议值（待确认）`` —— 尚未取得业务/运维签署。**不得**在任何产物里把它
写成「已确认」或引用为既定 SLA。签署后由运维回填 ``thresholdSource``。

覆盖范围（对齐任务书「建设顺序」）：
PG、Milvus、MinIO、**可选** Neo4j、外部数据源、LLM、Embedding、
文档队列、索引延迟、后台任务、备份、迁移、服务版本。
"""

from __future__ import annotations

from dataclasses import dataclass

#: 阈值来源标记：**建议值，尚未签署**。
ADVISORY_SOURCE = "建议值（待确认）"

#: 探针分组（前端分区展示）。
GROUP_DEPENDENCY = "dependency"
GROUP_PIPELINE = "pipeline"
GROUP_PLATFORM = "platform"


@dataclass(frozen=True)
class ProbeDefinition:
    """一项探针的登记信息（不可变）。"""

    key: str
    group: str
    required: bool
    timeoutSeconds: float
    staleAfterSeconds: int
    threshold: float | None
    thresholdUnit: str
    thresholdSource: str
    remediation: str
    owner: str
    description: str


#: 探针清单（顺序即前端展示顺序）。
PROBE_CATALOG: tuple[ProbeDefinition, ...] = (
    ProbeDefinition(
        key="postgresql",
        group=GROUP_DEPENDENCY,
        required=True,
        timeoutSeconds=5.0,
        staleAfterSeconds=300,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="检查元数据库容器存活与连接池耗尽；确认 alembic 迁移已到 head。",
        owner="平台运维",
        description="元数据库连通性（SELECT 1）。",
    ),
    ProbeDefinition(
        key="milvus",
        group=GROUP_DEPENDENCY,
        required=True,
        timeoutSeconds=5.0,
        staleAfterSeconds=300,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="检查 Milvus 容器与 etcd；确认集合未被误删；必要时按《Milvus 本地损坏重置》清卷重建。",
        owner="平台运维",
        description="向量库连通性（checkHealth / list_collections）。",
    ),
    ProbeDefinition(
        key="minio",
        group=GROUP_DEPENDENCY,
        required=True,
        timeoutSeconds=5.0,
        staleAfterSeconds=600,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="检查 MinIO 容器与 MINIO_ENDPOINT/账号配置；确认桶 qa-knowledge-sources 存在。",
        owner="平台运维",
        description="对象存储连通性（桶存在性）。未配置 ⇒ not_configured。",
    ),
    ProbeDefinition(
        key="neo4j",
        group=GROUP_DEPENDENCY,
        required=False,
        timeoutSeconds=5.0,
        staleAfterSeconds=600,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="检查 Neo4j 容器与 NEO4J_URI；可选组件，停用不影响全站判定。",
        owner="平台运维",
        description="图库连通性（verify_connectivity）。可选。",
    ),
    ProbeDefinition(
        key="external_datasource",
        group=GROUP_DEPENDENCY,
        required=False,
        timeoutSeconds=5.0,
        staleAfterSeconds=900,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="用「数据源 → 连接测试」逐个复测；本监控只核对配置，不发起业务库连接。",
        owner="数据管理员",
        description="外部业务数据源的**配置**可用性（只读计数，不连业务库）。",
    ),
    ProbeDefinition(
        key="llm",
        group=GROUP_DEPENDENCY,
        required=False,
        timeoutSeconds=5.0,
        staleAfterSeconds=900,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="检查 llm_config 中是否存在 is_active 且凭据完整的模型；必要时补配置。",
        owner="平台运维",
        description="LLM 模型配置可用性（**不发起真实调用**，不消耗 Token）。",
    ),
    ProbeDefinition(
        key="embedding",
        group=GROUP_DEPENDENCY,
        required=False,
        timeoutSeconds=5.0,
        staleAfterSeconds=900,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="检查 EMBEDDING_API_BASE / 激活的 provider 与凭据。",
        owner="平台运维",
        description="Embedding 服务连通性（GET /models）。未配置 ⇒ not_configured。",
    ),
    ProbeDefinition(
        key="document_queue",
        group=GROUP_PIPELINE,
        required=True,
        timeoutSeconds=5.0,
        staleAfterSeconds=300,
        threshold=900.0,
        thresholdUnit="秒（最老排队时长）",
        thresholdSource=ADVISORY_SOURCE,
        remediation="检查文档 worker 是否存活/是否被限流；查看 QUEUED 任务是否集中于某一 stage。",
        owner="平台运维",
        description="文档处理队列积压（最老 QUEUED 任务等待时长）。",
    ),
    ProbeDefinition(
        key="index_latency",
        group=GROUP_PIPELINE,
        required=True,
        timeoutSeconds=5.0,
        staleAfterSeconds=900,
        threshold=60000.0,
        thresholdUnit="毫秒（p95）",
        thresholdSource=ADVISORY_SOURCE,
        remediation="查看 index run 失败率与向量写入耗时；确认 Milvus flush 配额未耗尽。",
        owner="平台运维",
        description="索引写入延迟（近 24h p95）。**无样本 ⇒ unknown**，不冒充正常。",
    ),
    ProbeDefinition(
        key="background_task",
        group=GROUP_PIPELINE,
        required=True,
        timeoutSeconds=5.0,
        staleAfterSeconds=300,
        threshold=0.0,
        thresholdUnit="个（过期租约数）",
        thresholdSource=ADVISORY_SOURCE,
        remediation="确认 worker 是否宕机；**由运维按流程回收租约**，本监控只报告不重领。",
        owner="平台运维",
        description="后台任务租约与心跳（过期租约数 / 活跃执行数）。只读，不重领任务。",
    ),
    ProbeDefinition(
        key="backup",
        group=GROUP_PLATFORM,
        required=False,
        timeoutSeconds=5.0,
        staleAfterSeconds=86400,
        threshold=86400.0,
        thresholdUnit="秒（距上次成功备份）",
        thresholdSource=ADVISORY_SOURCE,
        remediation="按备份手册执行备份并回写 OPS_BACKUP_LAST_SUCCESS_AT；恢复演练另记 OPS_BACKUP_LAST_RESTORE_AT。",
        owner="发布负责人",
        description="备份新鲜度。**无备份记录 ⇒ unknown**；有备份**不等于**恢复成功。",
    ),
    ProbeDefinition(
        key="migration",
        group=GROUP_PLATFORM,
        required=True,
        timeoutSeconds=5.0,
        staleAfterSeconds=3600,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="在受控窗口执行 alembic upgrade head；确认部署镜像与迁移版本一致。",
        owner="发布负责人",
        description="数据库迁移版本与代码 head 的一致性。",
    ),
    ProbeDefinition(
        key="service_version",
        group=GROUP_PLATFORM,
        required=False,
        timeoutSeconds=5.0,
        staleAfterSeconds=86400,
        threshold=None,
        thresholdUnit="",
        thresholdSource=ADVISORY_SOURCE,
        remediation="确认镜像 tag 与 APP_VERSION / BUILD_SHA 一致；发版后回写。",
        owner="发布负责人",
        description="服务构建版本可读性。未注入版本 ⇒ unknown。",
    ),
)

#: 键 → 定义。
PROBE_BY_KEY: dict[str, ProbeDefinition] = {probe.key: probe for probe in PROBE_CATALOG}

#: 参与全站汇总的探针键。
REQUIRED_PROBE_KEYS: tuple[str, ...] = tuple(
    probe.key for probe in PROBE_CATALOG if probe.required
)

#: 不参与全站汇总的可选探针键。
OPTIONAL_PROBE_KEYS: tuple[str, ...] = tuple(
    probe.key for probe in PROBE_CATALOG if not probe.required
)


def requiredKeys() -> set[str]:
    """参与全站汇总的探针键集合。"""
    return set(REQUIRED_PROBE_KEYS)
