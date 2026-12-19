"""V1.4 · B01 真实语义召回与版本恢复 —— 共享夹具（**真实模型** + 真实 Milvus v2 集合）。

## 为什么需要它（相对 V1.3 的增量）

V1.3（B01 · P0-02，``Harness/changes/2026-12-16-v13-b01-p0-02/``）在**真实
Milvus v2 集合**上取证了发布 / 回退的机械口径（行数、归属、指针、topK、过滤、
幂等、清理），但**向量是确定性合成向量**（本地 embedding 服务当时不可用）⇒
「真实模型下的语义召回质量」在 V1.3 归档里明确登记为**外部待验**。

本模块（V1.4）补的就是这一项：**接真实 embedding 服务**（OpenAI 兼容
``/v1/embeddings``），让「真实模型语义结果」成为可复核的实测读数，而不是
用合成向量冒充。

## 真实模型从哪来（凭据不进仓库）

生产口径的 embedding 端点由 ``embedding_provider`` 表的**激活行**决定
（``app/infrastructure/llm/embedding_provider_factory.py``）⇒ 本模块把
「真实服务的运行参数」通过**环境变量**注入（运行脚本负责取值，仓库里只留
变量名）：

===========================  ==================================================
环境变量                     含义
===========================  ==================================================
``V14_B01_EMBEDDING_BASE_URL``  OpenAI 兼容端点 base（如 ``http://127.0.0.1:8888/v1``）
``V14_B01_EMBEDDING_MODEL``     模型名（如 ``bge-m3-mlx-8bit``）
``V14_B01_EMBEDDING_API_KEY``   端点凭据（**只进环境，不进仓库/归档**）
``V14_B01_EMBEDDING_DIMENSION`` 输出维数（默认 1024）
``V14_B01_EMBEDDING_PROVIDER_TYPE`` provider 类型（默认 ``omlx``）
===========================  ==================================================

未注入 ⇒ 相关用例 ``pytest.skip``（**如实登记为外部待验**，不静默改用合成向量）。

## 凭据落库：为什么要「重种一行 provider」

测试进程里 ``SECRET_KEY`` 被根 conftest **无条件覆盖**为本次进程生成的临时
Fernet 密钥 ⇒ 开发库里那行 provider 的 ``api_key_encrypted``（用真实
SECRET_KEY 加密）**解不开**。故本模块在测试库里**重种**一行激活 provider：
密文用**测试进程自己的**密钥加密 ⇒ 生产解析路径（registry → 解密 →
``EmbeddingClient`` → ``/v1/embeddings``）被**原样**走通，而不是绕过注册表
直接调 HTTP。

⚠️ 重种的行与开发库同源同参（base_url / model / dimension 由环境注入）⇒
批次身份（``document_index_run.embedding_model``）必须与**激活 provider 的
model_name** 逐字一致，否则检索侧「Embedding 换版不混用」闸门会丢批次
（``app/services/model_gateway/embedding_identity.py``）。

## 语料

本模块的语料是**自撰脱敏**文本（不取业务正文）⇒ 固定提问 + 真值片段 +
硬干扰 / 远干扰片段 + 两版同名文档。真值口径写在 ``TRUTH_KEYS``，
**召回分母 = 真值片段数**（不是命中数、不是 topK）。
"""

from __future__ import annotations

import csv
import math
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

#: 向量维度（bge-m3 家族 1024 维；与 ``milvus_client._DIM`` 同款）。
EMBED_DIM = 1024

#: 证据目录（可选）：未设 ⇒ 只在断言里校验，不落盘。
EVIDENCE_DIR_ENV = "V14_B01_EVIDENCE_DIR"

#: 真实 embedding 服务的运行参数（运行脚本注入；**凭据只进环境**）。
ENV_BASE_URL = "V14_B01_EMBEDDING_BASE_URL"
ENV_MODEL = "V14_B01_EMBEDDING_MODEL"
ENV_API_KEY = "V14_B01_EMBEDDING_API_KEY"
ENV_DIMENSION = "V14_B01_EMBEDDING_DIMENSION"
ENV_PROVIDER_TYPE = "V14_B01_EMBEDDING_PROVIDER_TYPE"

#: 本轮造出的文档 id（收尾统一清理 ⇒ 真实集合不留残留）。
CREATED_DOCUMENT_IDS: list[str] = []


# ---------------------------------------------------------------------------
# 真实 embedding 服务（配置 + 落库 + 调用）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RealEmbeddingConfig:
    """真实 embedding 服务的运行参数（不可变）。"""

    baseUrl: str
    model: str
    apiKey: str
    dimension: int
    providerType: str

    def describe(self) -> dict[str, Any]:
        """摘要（**不含**凭证明文；只给存在性与长度）。"""
        return {
            "providerType": self.providerType,
            "baseUrl": self.baseUrl,
            "model": self.model,
            "dimension": self.dimension,
            "apiKeyPresent": bool(self.apiKey),
            "apiKeyLength": len(self.apiKey),
        }

    def isInternal(self) -> bool:
        """端点是否内网（回环 / 私有网段 / 内网短名）。

        口径与 ``app/services/model_gateway/sensitivity.isInternalEndpoint`` 同源：
        内网端点 = **内部模型** ⇒ 受控数据恒授权（D04 的模型许可口径），
        且样本不出内网。
        """
        from app.services.model_gateway.sensitivity import isInternalEndpoint

        return isInternalEndpoint(self.baseUrl)


def readRealEmbeddingConfig() -> RealEmbeddingConfig | None:
    """从环境读真实 embedding 服务参数；**缺项 ⇒ None**（调用方须如实登记外部待验）。"""
    baseUrl = os.environ.get(ENV_BASE_URL, "").strip()
    model = os.environ.get(ENV_MODEL, "").strip()
    if not baseUrl or not model:
        return None
    rawDimension = os.environ.get(ENV_DIMENSION, "").strip()
    try:
        dimension = int(rawDimension) if rawDimension else EMBED_DIM
    except ValueError:
        return None
    return RealEmbeddingConfig(
        baseUrl=baseUrl,
        model=model,
        apiKey=os.environ.get(ENV_API_KEY, "").strip(),
        dimension=dimension,
        providerType=os.environ.get(ENV_PROVIDER_TYPE, "omlx").strip() or "omlx",
    )


async def seedActiveEmbeddingProvider(
    session: Any, config: RealEmbeddingConfig
) -> int:
    """在**测试库**里种一行**激活** provider ⇒ 生产解析路径可用。

    密文用**本测试进程**的 Fernet 密钥加密（根 conftest 把 ``SECRET_KEY``
    覆盖成临时密钥 ⇒ 开发库的密文解不开 ⇒ 必须重种）。

    Returns:
        provider 行 id。
    """
    from app.domain.models import EmbeddingProvider
    from app.infrastructure.security.crypto import encryptApiKey

    provider = EmbeddingProvider(
        name=f"V14B01 {config.model}",
        provider_type=config.providerType,
        base_url=config.baseUrl,
        model_name=config.model,
        api_key_encrypted=encryptApiKey(config.apiKey),
        dimension=config.dimension,
        is_active=True,
    )
    session.add(provider)
    await session.commit()
    await session.refresh(provider)
    return int(provider.id)


async def realEmbeddings(texts: list[str]) -> tuple[list[list[float]], int, str | None]:
    """走**生产** embedding 服务生成向量 ⇒ ``(向量列表, prompt_tokens, 模型名)``。

    路径 = ``EmbeddingService`` → ``getActiveEmbeddingClient()``（registry 解析）
    → ``EmbeddingClient.embedWithUsage`` → 真实 ``/v1/embeddings``。

    ⚠️ 调用前必须已种好激活 provider（``seedActiveEmbeddingProvider``）且
    清过客户端缓存（``resetEmbeddingClientCache``）⇒ 否则会解析到旧缓存或
    env 回退路径。
    """
    from app.services.embedding_service import EmbeddingService

    service = EmbeddingService()
    try:
        vectors, promptTokens, modelName = await service.embedWithUsage(list(texts))
    finally:
        await service.close()
    return vectors, promptTokens, modelName


def vectorNorm(vector: list[float]) -> float:
    """向量 L2 范数（归一化核对用）。"""
    return math.sqrt(sum(value * value for value in vector))


# ---------------------------------------------------------------------------
# 语料（自撰脱敏文本；真值 / 干扰 / 两版）
# ---------------------------------------------------------------------------

#: 固定提问（**同义改写**，与真值片段用词不同 ⇒ 测的是语义而非字面重合）。
FIXED_QUERY = "统计供应商到货数量的时候，应该按哪个口径来算？"

#: 真值片段的语料键（两版各一份；召回分母 = 2）。
TRUTH_KEYS: tuple[str, ...] = ("truth-a", "truth-b")

#: 语料片段定义：``(key, 文本, 角色)``。
#: 角色：``truth`` = 直接回答提问；``distractor-hard`` = 用词相近但答非所问；
#: ``distractor-far`` = 主题不同；``filler`` = 同文档的无关片段。
CORPUS_V1: tuple[tuple[str, str, str], ...] = (
    (
        "truth-a",
        "到货明细的统计口径：以采购订单行的到货数量为准，未到货的缺行不计入到货统计。",
        "truth",
    ),
    (
        "truth-b",
        "跨批次的到货统计按采购订单行合并计算，不按到货批次累计。",
        "truth",
    ),
    (
        "filler-a",
        "到货明细的导出字段包含订单号、供应商名称、物料编码与到货数量。",
        "filler",
    ),
    (
        "filler-b",
        "到货数据的复核频率为每周一次，异常由采购员在系统中登记。",
        "filler",
    ),
)

#: 第二版（同名文档的换版）：真值片段**改写**（语义等价、措辞不同）。
CORPUS_V2: tuple[tuple[str, str, str], ...] = (
    (
        "truth-a",
        "到货数量的统计口径：按采购订单行对应的实际到货数量计算，缺到货的行不计入统计。",
        "truth",
    ),
    (
        "truth-b",
        "跨批次的到货数据按采购订单行为单位合并，不以到货批次为准。",
        "truth",
    ),
    (
        "filler-a",
        "到货明细导出字段新增到货批次号与库位信息。",
        "filler",
    ),
    (
        "filler-b",
        "到货复核周期调整为每两周一次。",
        "filler",
    ),
)

#: 干扰文档（与提问**不同**的文档；同批入库 ⇒ 抢占 top-K 窗口）。
DISTRACTOR_DOC: tuple[tuple[str, str, str], ...] = (
    (
        "distractor-hard-a",
        "供应商实际交付数量与到货单登记数量不一致时，按交付异常流程发起索赔。",
        "distractor-hard",
    ),
    (
        "distractor-hard-b",
        "交付异常的受理时限为三个工作日，超时转上级采购主管处理。",
        "distractor-hard",
    ),
    (
        "distractor-far-a",
        "月度采购成本分析以采购订单金额合计为口径，不含运费与安装费。",
        "distractor-far",
    ),
)


@dataclass(frozen=True)
class CorpusDoc:
    """一份语料文档（自撰脱敏；不含业务正文）。"""

    documentKey: str
    documentName: str
    chunks: tuple[tuple[str, str, str], ...]


#: 三份语料文档：真值文档（两版同名）+ 干扰文档。
TRUTH_DOC_V1 = CorpusDoc(
    documentKey="truth-doc",
    documentName="到货统计口径说明（样例）",
    chunks=CORPUS_V1,
)
TRUTH_DOC_V2 = CorpusDoc(
    documentKey="truth-doc",
    documentName="到货统计口径说明（样例）",
    chunks=CORPUS_V2,
)
DISTRACTOR_DOC = CorpusDoc(
    documentKey="distractor-doc",
    documentName="交付异常处理规范（样例）",
    chunks=DISTRACTOR_DOC,
)


def documentIdFor(key: str) -> str:
    """语料文档的 Milvus ``document_id``（≤50 字符；每次运行唯一 ⇒ 跨运行零串扰）。"""
    documentId = f"DOC-V14B01-{key}-{uuid.uuid4().hex[:8]}"
    CREATED_DOCUMENT_IDS.append(documentId)
    return documentId


# ---------------------------------------------------------------------------
# 证据落盘
# ---------------------------------------------------------------------------


def writeEvidenceCsv(
    fileName: str, header: list[str], rows: list[list[Any]]
) -> str | None:
    """把证据写进 ``V14_B01_EVIDENCE_DIR``（未设 ⇒ 跳过，返回 None）。

    ``lineterminator="\\n"``：csv 默认写 CRLF ⇒ 落进 git 后 ``git diff --check``
    报 trailing whitespace。
    """
    rawDir = os.environ.get(EVIDENCE_DIR_ENV)
    if not rawDir:
        return None
    directory = Path(rawDir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / fileName
    with target.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    return str(target)


def writeEvidenceJson(fileName: str, payload: Any) -> str | None:
    """把 JSON 证据写进 ``V14_B01_EVIDENCE_DIR``（未设 ⇒ 跳过，返回 None）。"""
    import json

    rawDir = os.environ.get(EVIDENCE_DIR_ENV)
    if not rawDir:
        return None
    directory = Path(rawDir)
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / fileName
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    return str(target)


# ---------------------------------------------------------------------------
# 写入 / 发布 / 读取（走生产同款路径）
# ---------------------------------------------------------------------------


def sessionFactory() -> Any:
    """当前测试会话工厂（``client`` 夹具已把它指向真实 PG）。"""
    from app.infrastructure import database as dbModule

    return dbModule.getSessionFactory()


async def embedCorpus(texts: list[str]) -> list[list[float]]:
    """语料文本 → **真实模型**向量。"""
    vectors, _tokens, _model = await realEmbeddings(texts)
    assert len(vectors) == len(texts)
    return vectors


def versionedChunks(versionId: int, runNo: int, texts: list[str]) -> list[Any]:
    """构造**生产同形**的版本化切分产物（chunk_id 走稳定口径）。"""
    from app.services.chunk_splitter import VersionedChunk

    return [
        VersionedChunk(
            chunk_id=f"v{versionId}r{runNo}s{seq:04d}",
            text=text,
            sequence=seq,
            block_ids=(f"blk-v14b01-{runNo}-{seq:04d}",),
            page_number=seq,
            section_name=f"段落{seq}",
            paragraph_no=seq,
        )
        for seq, text in enumerate(texts, start=1)
    ]


async def writeRun(
    dbSession: AsyncSession,
    *,
    documentId: str,
    versionId: int,
    runNo: int,
    corpus: Any,
    config: RealEmbeddingConfig,
) -> tuple[int, list[str]]:
    """走**生产写路径**（``shadowWriteV2``）写入一个批次。

    Returns:
        ``(index_run_id, chunk_id 列表)``（顺序与语料片段顺序一致）。
    """
    from app.services.document_index_service import shadowWriteV2
    from app.tests.integration._p002_v13_support import (
        insertIndexRun,
        insertParseRun,
    )

    texts = [text for _key, text, _role in corpus.chunks]
    versioned = versionedChunks(versionId, runNo, texts)
    embeddings = await embedCorpus(texts)
    parseRunId = await insertParseRun(dbSession, versionId=versionId)
    runId = await insertIndexRun(
        dbSession,
        versionId=versionId,
        parseRunId=parseRunId,
        runNo=runNo,
        expectedCount=len(versioned),
        state="WRITING",
        embeddingModel=config.model,
        embeddingDimension=config.dimension,
    )
    written, status = await shadowWriteV2(
        sessionFactory(),
        origin="v14-b01-test",
        snapshot={
            "document_id": documentId,
            "version_id": versionId,
            "effective_date": "",
            "security_level": "",
        },
        chunks=[SimpleNamespace(text=chunk.text) for chunk in versioned],
        embeddings=embeddings,
        versionedChunks=versioned,
        indexRunId=runId,
        parseRunId=parseRunId,
    )
    assert status == "WRITTEN", (status, written)
    assert written == len(versioned), written
    return runId, [chunk.chunk_id for chunk in versioned]


async def pointerOf(dbSession: AsyncSession, *, catalogId: int) -> int | None:
    """目录当前的发布指针批次（实读，不吃缓存）。"""
    from app.domain.models import DocumentCatalog

    catalog = await dbSession.get(DocumentCatalog, catalogId)
    assert catalog is not None
    await dbSession.refresh(catalog)
    return catalog.published_index_run_id


async def deliveredByQuery(
    dbSession: AsyncSession, *, queryText: str, topK: int = 10
) -> list[dict[str, Any]]:
    """生产同款读取路径（``RagService.searchDocuments``，v2 分支）。"""
    from app.services.rag_service import RagService

    return await RagService().searchDocuments(
        queryText, session=dbSession, top_k=topK
    )


def rawSearch(
    queryEmbedding: list[float], *, topK: int = 10
) -> list[dict[str, Any]]:
    """集合级向量检索（生产同款 ``searchDocumentChunksV2``，不做指针过滤）。"""
    from app.infrastructure.milvus_client import searchDocumentChunksV2

    return searchDocumentChunksV2(queryEmbedding, topK=topK)


def flushTimeoutError() -> Exception:
    """构造与 pymilvus flush 超时同款的异常（消息特征一致）。"""
    from pymilvus.exceptions import MilvusException

    return MilvusException(
        message="wait for flush timeout, collection: document_embeddings_v2, flusht_ts: 1"
    )


def writeHandoffManifest(
    *,
    documentId: str,
    documentName: str,
    versionV1: dict[str, Any],
    versionV2: dict[str, Any],
    pointerRunId: int,
    config: RealEmbeddingConfig,
) -> None:
    """写**同一份版本清单**给 A01 / B02 / C01 / B03（可复跑文件）。

    清单内容 = 版本状态口径 + 索引身份口径 + 本轮实际版本对 + 复跑配方。
    下游三方（B02 换版 / C01 PDF 真值 / A01 统一检索）共用同一份口径 ⇒
    避免各自推导出一套版本/批次标识。
    """
    writeEvidenceJson(
        "handoff-manifest.json",
        {
            "contract": "v14-b01-version-manifest-v1",
            "generatedBy": "B01 · V1.4 真实语义召回与版本恢复",
            "consumers": ["A01", "B02", "C01", "B03"],
            "versionState": {
                "table": "document_version",
                "statusValues": ["PENDING", "PUBLISHED", "SUPERSEDED"],
                "pointerColumn": "document_catalog.published_version_id",
                "rule": (
                    "换版登记 PENDING ⇒ Worker 成功后同事务切 PUBLISHED 并把旧 PUBLISHED 置 "
                    "SUPERSEDED；指针 CAS 的版本守卫取 MAX(document_version.id) ⇒ "
                    "候选批次必须挂在**最新**版本上，且换版版本须在**上一版发布之后**登记"
                ),
                "rollbackNote": "PENDING 版本的批次不可作为回退目标（rollbackToVerifiedRun 拒绝）",
            },
            "indexIdentity": {
                "table": "document_index_run",
                "stateValues": [
                    "PENDING",
                    "WRITING",
                    "WRITTEN",
                    "VERIFIED",
                    "RETIRED",
                    "FAILED",
                ],
                "chunkIdFormat": "v{version_id}r{run_no}s{seq:04d}（seq 从 1 起）",
                "vectorIdFormat": "i{index_run_id}s{seq:04d}（显式主键 ⇒ 按 run 幂等重写）",
                "embeddingIdentity": (
                    "embedding_model + embedding_dimension；写入侧记**实际** provider 模型名"
                    f"（本轮 = {config.model}@{config.dimension}）；与当前生效身份不符 ⇒ "
                    "检索侧隔离该批次"
                ),
                "pointer": "document_catalog.published_index_run_id（单调前进；回退用独立 CAS）",
                "collection": "document_embeddings_v2（生产检索开关 DOCUMENT_VECTOR_COLLECTION 默认 v1）",
            },
            "versionPairUsedThisRound": {
                "documentId": documentId,
                "documentName": documentName,
                "versionV1": versionV1,
                "versionV2": versionV2,
                "pointerRunIdAfterRollback": pointerRunId,
            },
            "fixtureRecipe": [
                "1) 建 catalog + 版本 A（status=PUBLISHED）；同名文件的换版 B 在 A 发布**之后**登记",
                "2) 每个版本各落一个 document_parse_run + 一个 document_index_run（run_no=1，state=WRITTEN，embedding_model/dimension = 当前生效身份）",
                "3) 用真实模型向量 + 生产同款 insertDocumentChunksV2 写入（15 字段；chunk_id/vector_id 按上面口径）",
                "4) 走生产同款 verifyAndPublishIndexRun 发布（对账 → VERIFIED → 指针 CAS）",
                "5) 读数：queryDocumentChunksV2 取归属 + searchDocumentChunksV2 取 topK/距离 + RagService.searchDocuments 取交付面",
            ],
            "embeddingProvider": config.describe(),
        },
    )
