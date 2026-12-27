"""FastAPI 应用工厂。

负责：lifespan（启动建表/关闭释放）、CORS、异常处理、路由挂载、健康检查。
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy.ext.asyncio import create_async_engine

from app import __version__
from app.config import getSettings
from app.dependencies import getDataAccessScope, mustChangePasswordGuard, requireAdmin
from app.domain.error_messages import MSG_API_DESCRIPTION
from app.domain.exceptions import DomainError, statusForError
from app.domain.schemas import ErrorResponse, HealthResponse
from app.infrastructure.database import disposeEngine, getEngine
from app.infrastructure.rate_limit import limiter, rateLimitDep, rateLimitExceededHandler
# P2-1 review M1：DomainError handler 用脱敏文案，避免 LLM/provider 原始信息走 HTTP
from app.services.error_classification import classifyError, sanitizeErrorMessage
from app.services.error_payload import redactDomainError

logger = logging.getLogger(__name__)

# 启动期 Milvus 就绪探针的时限（秒）：探针要真连 Milvus，
# Milvus 端口黑洞时不能把容器启动拖住（pymilvus 单次连接超时 10s × 类型数）。
RAG_READINESS_TIMEOUT_SECONDS = 10.0


async def _bootstrapChatConcurrencyConfig() -> None:
    """feat-chat-concurrency-params: 启动期一次性读 system_config 三 key。

    一次性用一个临时引擎（默认 pool）读 ``DB_POOL_SIZE / DB_MAX_OVERFLOW /
    RATE_LIMIT_KEY_STRATEGY`` 三行，写入 module-level 缓存：

    - ``app.infrastructure.database._db_pool_config`` → 后续 ``getEngine()`` 创建
      engine 时用最终 pool_size / max_overflow。
    - ``app.infrastructure.rate_limit._rate_limit_strategy_cache`` → 请求路径
      ``_dynamic_key`` 直接读 dict，无 IO。

    失败策略：DB 不可达 / 值非法 → logger.warning 后回退到 Settings 默认值
    （env 可覆盖），**不阻塞启动**。这是配置项而非 hard deps,生产偶发抖动
    不应让 uvicorn 拉不起来。
    """
    from sqlalchemy import text

    from app.config import getSettings
    from app.infrastructure.database import init_db_pool_config
    from app.infrastructure.rate_limit import set_rate_limit_strategy

    settings = getSettings()
    bootstrap_engine = create_async_engine(settings.databaseUrl, pool_pre_ping=False)
    try:
        async with bootstrap_engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT key, value FROM system_config "
                        "WHERE key = ANY(:keys)"
                    ),
                    {
                        "keys": [
                            "DB_POOL_SIZE",
                            "DB_MAX_OVERFLOW",
                            "RATE_LIMIT_KEY_STRATEGY",
                            "LLM_CONCURRENCY_LIMIT",
                        ]
                    },
                )
            ).fetchall()
    except Exception:
        logger.exception(
            "启动期读 system_config 三 key 失败，使用 Settings 默认值 "
            "(pool_size=%d, max_overflow=%d, strategy='ip', llm_concurrency=%d)",
            settings.dbPoolSize,
            settings.dbMaxOverflow,
            settings.llmConcurrencyLimit,
        )
        return
    finally:
        await bootstrap_engine.dispose()

    row_map = {r.key: r.value for r in rows}
    pool_size = settings.dbPoolSize
    raw_pool = row_map.get("DB_POOL_SIZE")
    if raw_pool not in (None, ""):
        try:
            candidate = int(raw_pool)
            if candidate < 1:
                raise ValueError("must be positive")
            pool_size = candidate
        except (TypeError, ValueError):
            logger.warning(
                "system_config[DB_POOL_SIZE]=%r 非法，回退默认值 %d",
                raw_pool,
                pool_size,
            )

    max_overflow = settings.dbMaxOverflow
    raw_overflow = row_map.get("DB_MAX_OVERFLOW")
    if raw_overflow not in (None, ""):
        try:
            candidate = int(raw_overflow)
            if candidate < 0:
                raise ValueError("must be non-negative")
            max_overflow = candidate
        except (TypeError, ValueError):
            logger.warning(
                "system_config[DB_MAX_OVERFLOW]=%r 非法，回退默认值 %d",
                raw_overflow,
                max_overflow,
            )

    strategy = row_map.get("RATE_LIMIT_KEY_STRATEGY") or "ip"

    llm_concurrency_limit = settings.llmConcurrencyLimit
    raw_llm_limit = row_map.get("LLM_CONCURRENCY_LIMIT")
    if raw_llm_limit not in (None, ""):
        try:
            candidate = int(raw_llm_limit)
            if candidate < 1:
                raise ValueError("must be positive")
            llm_concurrency_limit = candidate
        except (TypeError, ValueError):
            logger.warning(
                "system_config[LLM_CONCURRENCY_LIMIT]=%r 非法，回退默认值 %d",
                raw_llm_limit,
                llm_concurrency_limit,
            )

    init_db_pool_config(pool_size=pool_size, max_overflow=max_overflow)
    set_rate_limit_strategy(strategy)
    try:
        from app.infrastructure.llm.factory import reload_llm_concurrency_limit

        reload_llm_concurrency_limit(llm_concurrency_limit)
    except Exception:
        logger.exception(
            "LLMConcurrencyManager 初始化失败；limit 保持首次懒加载时的默认值"
        )

    logger.info(
        "chat 并发配置（system_config 覆盖生效）: "
        "DB_POOL_SIZE=%d DB_MAX_OVERFLOW=%d RATE_LIMIT_KEY_STRATEGY=%s "
        "LLM_CONCURRENCY_LIMIT=%d",
        pool_size,
        max_overflow,
        strategy,
        llm_concurrency_limit,
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """应用生命周期：启动时预热引擎 + schema drift 校验，关闭时释放。

    Schema 漂移防护（Harness 工程结构.md）：ORM 与 DB 不一致时启动 fail-fast，
    避免「代码新增模型但 DB 未迁移」运行时踩 "relation does not exist"。
    通过环境变量 SKIP_SCHEMA_CHECK=1 可临时跳过（如紧急回滚 + 旧镜像兼容）。
    """
    settings = getSettings()
    logging.basicConfig(level=getattr(logging, settings.logLevel.upper(), logging.INFO))
    logger.info("启动 QA System 后端 v%s (env=%s)", __version__, settings.appEnv)
    # Phase 4.5 安全护栏：生产环境鉴权配置错误应大声告警。
    # 判断收敛到 config.productionAuthMisconfiguration（纯函数，可单测）——原内联检查
    # 只看 AUTH_STUB_ENABLED，漏了 AUTH_MODE（默认 stub），即「生产漏设 AUTH_MODE」
    # 这一最常见形态当时不会告警。仍然只 logger.error，不阻塞启动。
    # Task 1.2 audit-fx-1.2: 生产启动门禁 — fail-fast 关键安全配置缺失/错误。
    from app.config import validateProduction

    validateProduction()
    from app.config import productionAuthMisconfiguration

    _authReason = productionAuthMisconfiguration(settings)
    if _authReason:
        logger.error("🚨 安全告警：%s", _authReason)
    # 语义发布只读 API 下发的完整语义快照属治理 IP；stub 鉴权下 admin 可被伪造。
    # 与上面同一处理方式：只告警，不阻塞（本地/测试依赖 stub）。
    from app.config import semanticReleaseAuthMisconfiguration

    _semanticAuthReason = semanticReleaseAuthMisconfiguration(settings)
    if _semanticAuthReason:
        logger.error("🚨 安全告警：%s", _semanticAuthReason)
    # 语义注册表影子接入（P2 D15）：问答链路按已发布快照作答 = 治理 IP 对匿名可达。
    # 与上面同一处理方式：只告警，不阻塞（本地/测试依赖 stub）。
    from app.config import semanticRegistryNl2sqlAuthMisconfiguration

    _semanticNl2sqlAuthReason = semanticRegistryNl2sqlAuthMisconfiguration(settings)
    if _semanticNl2sqlAuthReason:
        logger.error("🚨 安全告警：%s", _semanticNl2sqlAuthReason)
    # 语义注册表 RAG 过滤（P3a D19）：过滤维度若来自「按身份解析的可见域」，
    # 它就是授权边界；stub 鉴权下身份可伪造 ⇒ 收窄形同虚设。与上面同一处理方式。
    from app.config import semanticRegistryRagAuthMisconfiguration

    _semanticRagAuthReason = semanticRegistryRagAuthMisconfiguration(settings)
    if _semanticRagAuthReason:
        logger.error("🚨 安全告警：%s", _semanticRagAuthReason)
    # 知识服务 Facade（P4）：域可见性按调用方身份推导 ⇒ stub 鉴权下身份可伪造
    # ⇒ 域级隔离形同虚设。与上面同一处理方式：只告警，不阻塞。
    from app.config import knowledgeFacadeAuthMisconfiguration

    _knowledgeFacadeAuthReason = knowledgeFacadeAuthMisconfiguration(settings)
    if _knowledgeFacadeAuthReason:
        logger.error("🚨 安全告警：%s", _knowledgeFacadeAuthReason)
    # 工作流审批面（P5）：审批是**写入口**（能推进审批 = 能放行业务写）。
    # stub 鉴权下 X-User-Id / X-User-Roles 可伪造 ⇒ 「谁有资格批」形同虚设。
    # 与上面同一处理方式：只告警，不阻塞（本地/测试依赖 stub）。
    from app.config import workflowAuthMisconfiguration

    _workflowAuthReason = workflowAuthMisconfiguration(settings)
    if _workflowAuthReason:
        logger.error("🚨 安全告警：%s", _workflowAuthReason)
    # 本体发现域（WP-ONT-AI A1）：路由**无条件挂载**，写入口是 requireAdmin，
    # 读入口回吐业务库 schema 结构 ⇒ 生产必须跑真鉴权。
    # ⚠️ 这里**不再**加域级自检（安全审查 LOW-1）：`validateProduction()` 已在
    # 生产硬闸（stub 鉴权 ⇒ 进程起不来），上面的 `productionAuthMisconfiguration`
    # 也已按 Settings 判定并告警 ⇒ 再加一条只告警不阻塞的域级检查 = 冗余，
    # 且会给人「本域另有更强守卫」的错觉。
    # 语义注册表 RAG 过滤（P3a）：开关打开时探一次 v2 就绪度 ——
    # v2 缺失/空 ⇒ 带过滤的召回「安静地」返回空（fail-closed），没有任何降级痕迹
    # ⇒ 用户只看到「查不到实体」⇒ 启动期就喊出来，别等到问答时才排查。
    if settings.enableSemanticRegistryRag:
        from app.services.semantic_registry_rag_gate import registryRagReadiness

        try:
            # 探针要连 Milvus（阻塞）⇒ 放线程里跑 + 限时，
            # 否则 Milvus 不可达会把容器启动拖住（pymilvus 连接超时 10s × 类型数）。
            _ragReadiness = await asyncio.wait_for(
                asyncio.to_thread(registryRagReadiness),
                timeout=RAG_READINESS_TIMEOUT_SECONDS,
            )
            # 三种情形分别给不同处置（别都写成「请先回填」——那是误导排障方向）：
            # ① 探不到（Milvus 不可达）② 集合为空/缺失 ③ 行在但维度全空。
            _ragUnreachable = {
                t: r for t, r in _ragReadiness.items() if r.rows is None
            }
            _ragEmpty = {t: r for t, r in _ragReadiness.items() if r.rows == 0}
            _ragNoDimension = {
                t: r
                for t, r in _ragReadiness.items()
                if r.rows is not None
                and r.rows > 0
                and r.dimensionedRows == 0
            }
            if _ragUnreachable:
                logger.error(
                    "🚨 语义注册表 RAG 就绪探针失败（Milvus 不可达或集合未加载）：%s "
                    "⇒ 无法确认 v2 是否回填；带过滤的召回可能恒空。",
                    {t: "unreachable" for t in _ragUnreachable},
                )
            if _ragEmpty:
                logger.error(
                    "🚨 语义注册表 RAG 开关已开启，但 v2 集合缺失或为空：%s "
                    "⇒ 带过滤的召回会返回空结果（fail-closed）。"
                    "请先执行回填 scripts/backfill_registry_v2.py。",
                    {t: r.rows for t, r in _ragEmpty.items()},
                )
            if _ragNoDimension:
                logger.error(
                    "🚨 语义注册表 RAG v2 有行但治理维度全空：%s "
                    "⇒ 带过滤的召回恒空（fail-closed）。"
                    "请检查回填的维度解析（scripts/backfill_registry_v2.py）。",
                    {t: r.rows for t, r in _ragNoDimension.items()},
                )
            if not (_ragUnreachable or _ragEmpty or _ragNoDimension):
                logger.info("语义注册表 RAG v2 就绪：%s", _ragReadiness)
        except Exception as exc:  # noqa: BLE001 —— 探针不许把启动带崩
            logger.error("🚨 语义注册表 RAG 就绪探针失败：%s", exc)
    # config 重复字段批：jwtSecret 曾有两份声明（旧块 default="" 被占位符覆盖），
    # 漏配时静默用公开已知的开发密钥；旧注释承诺的「启动期校验」当时从未实现，此处补上。
    from app.config import jwtSecretInsecurityReason

    _jwtReason = jwtSecretInsecurityReason(settings.jwtSecret)
    if _jwtReason:
        logger.warning("⚠️ JWT 密钥自检：%s", _jwtReason)
    # feat-chat-concurrency-params: 启动期一次性读 system_config 三个 key
    # （DB_POOL_SIZE / DB_MAX_OVERFLOW / RATE_LIMIT_KEY_STRATEGY），注入到对应
    # module-level 缓存，让 getEngine() 创建的 engine pool 走最终值。失败用
    # Settings 默认值（env 可覆盖），启动期不可阻塞。
    await _bootstrapChatConcurrencyConfig()
    engine = getEngine()
    logger.info("元数据库引擎已就绪: %s", engine.url.render_as_string(hide_password=True))

    # 端口契约预检：连不上时给精确提示（容器外常见 5432 vs 5433 错配）。
    # SSOT 详见 Harness/wiki/operations-runbook.md「SSOT 端口契约」段。
    from sqlalchemy import text
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:
        url = engine.url.render_as_string(hide_password=True)
        hint = ""
        if "localhost:5432" in url or "127.0.0.1:5432" in url:
            hint = (
                "\n[端口契约提示] DATABASE_URL 用了 5432，但宿主端口已重映射到 5433。"
                "\n  - 容器外运行：把 backend/.env 的 DATABASE_URL 改成 localhost:5433，或用 ./scripts/run_local.sh"
                "\n  - 容器内运行：DATABASE_URL 应是 postgres:5432（容器 service 名 + 容器端口）"
            )
        logger.error("❌ 元数据库连接失败: %s%s", e, hint)
        raise RuntimeError(f"启动失败：无法连接到 {url}。{hint}") from e
    # Schema drift 校验：默认开启，SKIP_SCHEMA_CHECK=1 可关闭（紧急场景）
    if os.environ.get("SKIP_SCHEMA_CHECK") != "1":
        # 必须从 app.* 里 import（不是 scripts.*）：本调用与 _splitBySeverity 是
        # 一对必须同版本部署的两半，同处 app/ 才能被 `docker cp backend/app/.`
        # 一次带全。放 scripts/ 时该 cp 会留下旧实现 → AttributeError 或起不来。
        from app.infrastructure.schema_drift import _checkDriftAsync, _splitBySeverity

        try:
            issues = await _checkDriftAsync(engine)
        except Exception as e:
            logger.exception("Schema drift 校验异常: %s", e)
            raise RuntimeError(
                "Schema drift 校验失败：无法确认 ORM 与 DB 一致。"
                "如确认 DB 状态正确可设置 SKIP_SCHEMA_CHECK=1 跳过。"
            ) from e
        # 只对 blocking 阻断启动。DB 上多出来的列/索引是历史残留（手工 DDL、
        # 旧迁移遗留），不影响正确性，且删它们有真实丢数据风险 —— 判成阻断
        # 等于让线上起不来。CLI 的 --strict 才把非阻断项升级为门禁。
        blocking, warnings = _splitBySeverity(issues)
        for issue in warnings:
            logger.warning("Schema drift（非阻断）: %s", issue)
        if blocking:
            logger.error("Schema drift 校验失败（%d 类阻断漂移）：", len(blocking))
            for issue in blocking:
                logger.error("  - %s", issue)
            raise RuntimeError(
                "DB schema 与 ORM 不一致，禁止启动。"
                "请执行 alembic upgrade head 后重启。"
                "如紧急回滚可设置 SKIP_SCHEMA_CHECK=1。"
            )
    # Task 10+11：启动回收孤儿任务。上一进程崩在跑中的 run 会让会话 active_run_id 永久
    # 占用（用户此后每次提交都 409）—— 启动时把 leased 台账标 orphaned 并释放会话。
    # 置于 schema drift 校验**之后**（表已存在）、**不受** SKIP_SCHEMA_CHECK 管辖；
    # 失败只记 ERROR、不阻塞启动（善后路径不掩盖启动，且回收失败不致命）。
    #
    # V1.4 · C03（V24）多副本语义：**只回收租约已过期的 leased 行** ⇒ 另一副本正在跑
    # 的任务（租约仍有效，且有续租心跳维持）在本副本启动时**一个字节都不动**。
    # 崩溃实例的任务在租约过期后由**周期回收**（researchTaskReaperLoop）收走。
    try:
        from app.infrastructure.database import getSessionFactory as _getSessionFactory
        from app.services.research_session_service import ResearchSessionService
        from app.services.research_task_service import (
            markInterruptedPendingTasks,
            reapOrphanedTasks,
        )

        async with _getSessionFactory()() as reapSession:
            orphanedSessionIds = await reapOrphanedTasks(
                reapSession, sessionService=ResearchSessionService()
            )
            await reapSession.commit()
        if orphanedSessionIds:
            logger.warning("启动回收孤儿研究任务：释放 %d 个会话", len(orphanedSessionIds))
    except Exception:
        logger.exception("启动回收孤儿研究任务失败（不阻塞启动）")

    # pending 中断（入队成功、认领之前崩溃）走**独立处置**：只落台账记录，
    # **不动会话**、**不自动重派**（重派须用户重新答检查点 = 显式批准）。
    # 与上面的 leased 回收**分开 try**：两条处置互不因对方失败而被跳过。
    try:
        from app.infrastructure.database import getSessionFactory as _getSessionFactory
        from app.services.research_task_service import markInterruptedPendingTasks

        async with _getSessionFactory()() as pendingSession:
            interruptedSessionIds = await markInterruptedPendingTasks(pendingSession)
            await pendingSession.commit()
        if interruptedSessionIds:
            logger.warning(
                "启动处置 pending 中断研究任务：%d 个会话（会话未动、未自动重派）",
                len(interruptedSessionIds),
            )
    except Exception:
        logger.exception("启动处置 pending 中断研究任务失败（不阻塞启动）")

    # 启动期 seed：把 AGENT_DEFAULT_BINDINGS 常量中的 binding 写入 agent_definition.tool_name。
    # 幂等（仅处理 tool_name IS NULL 的行）；失败 fail-fast，由 lifespan 抛 RuntimeError。
    # 置于连接预检 + schema drift 校验之后，享受既有 fail-fast 防线。
    from scripts.seed_agent_tool_bindings import seed_agent_tool_bindings

    from app.infrastructure.database import getSessionFactory
    from app.services.agent_binding_cache import agent_binding_cache

    session_factory = getSessionFactory()
    async with session_factory() as session:
        # seed 顺序：
        # 1. agent_definition.tool_name（AGENT_DEFAULT_BINDINGS 常量 → DB；既有）
        # 2. agent_tool_config 元数据（3 个内置工具 upsert；T10）
        # 3. binding cache warmUp（读 agent_definition.tool_name）
        # 4. tool config registry warmUp（读 agent_tool_config 元数据 → 装配 AgentTool）
        seeded = await seed_agent_tool_bindings(session)
        if seeded:
            logger.info("agent_tool_binding seed: %d new rows", seeded)
        from scripts.seed_agent_tool_configs import TOOL_SEEDS, seedAgentToolConfigs
        from app.services.agent_tool_config_registry import (
            agent_tool_config_registry,
        )

        tool_changed = await seedAgentToolConfigs(session)
        if tool_changed:
            # 分母用 len(TOOL_SEEDS)：写死 3 会让人以为只有 3 个工具被 seed 管理，
            # 而实际是 7 个 —— 这条日志是操作员发现 seed 重置 input_schema 的线索。
            logger.info(
                "agent_tool_config seed: %d/%d updated", tool_changed, len(TOOL_SEEDS)
            )
        # Task 6：cache 预热必须在 seed 之后（seed 写入了 tool_name）；
        # 若 seed 失败（RuntimeError），不继续 warmUp（fail-fast）。
        await agent_binding_cache.warmUp(session)
        await agent_tool_config_registry.warmUp(session)
        # Task 6：feature_rule seed + registry warmUp（必须在 tool config warmUp 之后）
        from scripts.seed_feature_rules import seedFeatureRules
        from app.services.feature_rule_registry import feature_rule_registry

        rule_changed = await seedFeatureRules(session)
        if rule_changed:
            logger.info("feature_rule seed: %d/%d created", rule_changed, 4)
        await feature_rule_registry.warmUp(session)
        # FIX-02（B04.03）：feature_rule 注册表跨进程失效监听。失败不阻塞启动
        # —— 单副本语义仍由写 API 的 reloadOne 保证，跨副本延迟恢复待重载。
        try:
            from app.services.feature_rule_cache_monitor import (
                getFeatureRuleCacheMonitor,
            )

            await getFeatureRuleCacheMonitor().start()
        except Exception:
            logger.exception(
                "feature_rule 注册表监听启动失败：跨副本失效降级为重启同步（不影响单副本正确性）"
            )
        from app.services.business_object_registry import businessObjectRegistry

        await businessObjectRegistry.warmUp(session)
        # feat-data-domain-layer：数据域 + 数据层规则注册表（Agent 词表 DB SSOT；
        # schema validator / chat_recall 经同步快路径消费，未 warmUp fallback 常量）。
        # 幂等 seed 先行（迁移 0133/0134 已管 prod 首装，此处兜底防漂移）
        from scripts.seed_data_domain import seedDataDomains, seedLayerRules

        await seedDataDomains(session)
        await seedLayerRules(session)
        from app.services.data_domain_registry import dataDomainRegistry
        from app.services.layer_rule_registry import layerRuleRegistry

        await dataDomainRegistry.warmUp(session)
        await layerRuleRegistry.warmUp(session)
        # Phase 1 Task 1.3：KpiMatchCache 启动预热，加载所有 PUBLISHED KPI
        from app.services.kpi_match_cache import kpi_match_cache

        await kpi_match_cache.warmUp(session)
        # 幂等 seed 菜单基线（6 section + 28 item，含 feat-rbac-identity 4 个 RBAC
        # 管理叶子）；on_conflict_do_update 不会丢已有行，仅刷新可变更列。
        # 置于其它 seed 之前，确保 `GET /menu-config` 启动即可返回完整菜单。
        from scripts.seed_menu_config import seed_menu_config as seedMenuConfig

        seeded_n = await seedMenuConfig(session_factory)
        logger.info("menu_config seed: %d rows upserted", seeded_n)
        # feat-rbac-identity：幂等 seed RBAC 基线（admin 角色 + admin 用户 + 绑定），
        # 保证启动后必有超管入口（admin 角色旁路全量菜单权限）。置于 schema drift
        # 校验与其它 seed 之后。
        from scripts.seed_rbac import seedRbacBaseline

        await seedRbacBaseline(session)
        # 品牌配置（feat-configurable-brand）：保证 4 个品牌键**存在**，让 admin
        # 能在「系统配置」页看到并改。insert-if-absent —— admin 改过的值不会被
        # 发版重置（与阈值种子的 DO UPDATE 语义相反，见 seed_system_config 模块注释）。
        from scripts.seed_system_config import seed_brand_config

        await seed_brand_config(session_factory)
        # 催货函抬头（催货单导出）：保证 `chase.letter.company_name` **存在**
        # （value=NULL ⇒ 未配置）—— 否则 `PUT /admin/system-config/{key}` 对
        # 不存在的键抛 404，admin 在后台**根本改不了抬头**。同样是内容型种子：
        # admin 改过的值不会被发版重置（见 seed_system_config 模块注释）。
        from scripts.seed_system_config import seed_chase_letter_config

        await seed_chase_letter_config(session_factory)
        # P5 到货跟踪（C1）：补采购只读工具依赖的**全部**本体源+属性绑定
        # （`DIM_FACILITY` + `DWD_PURCHASE_ORDER_DTL` + `DWD_GOODS_RECEIPT_DTL`）。
        # 缺订单行/收货行两个类时，待到货与到货跟踪都会 fail-closed
        # （2026-11-26 生产实测：绑定表总共只有 1 行，两个 DWD 类从未录入）。
        # 绑定解析本身已改为**按需**（不带基地过滤的 summary/lines 不受影响）⇒
        # 这里**明确告警**而不阻塞启动：失败时相关场景不可用，但其余 Agent 不受影响；
        # 运维按日志手动 `python -m scripts.seed_procurement_bindings` 后重启。
        try:
            from scripts.seed_procurement_bindings import seed_procurement_bindings

            createdBindings = await seed_procurement_bindings(session_factory)
            logger.info(
                "procurement binding seed: %s",
                {name: count for name, count in createdBindings.items()},
            )
        except Exception:
            logger.exception(
                "采购本体绑定 seed 失败：待到货 / 到货跟踪 / 基地过滤将不可用。"
                "请在 backend/ 下手动运行 `python -m scripts.seed_procurement_bindings` 后重启。"
            )
        # P5 到货跟踪：补采购场景 Agent 的**编排 profile**。缺 profile 的 Agent
        # 调 Copilot 直接 409「尚无编排配置」（2026-11-25 本地端到端实测踩到）——
        # 新增 Agent 只进 AGENT_SEEDS 是不够的，profile 由独立脚本负责。
        # 同样**明确告警不阻塞启动**：失败时该 Agent 不可运行，其余 Agent 不受影响。
        try:
            from scripts.seed_procurement_agent_profiles import (
                seedProcurementAgentProfiles,
            )

            profileStats = await seedProcurementAgentProfiles(session)
            logger.info("procurement agent profile seed: %s", profileStats)
        except Exception:
            logger.exception(
                "采购场景 Agent 编排 profile seed 失败：对应 Agent 调 Copilot 会 409。"
                "请在 backend/ 下手动运行 `python -m scripts.seed_procurement_agent_profiles` 后重启。"
            )
    # P0-07：权限版本监听（跨进程缓存失效）。失败不阻塞启动 —— 降级为
    # 「每次读权威版本」的安全模式（见 permission_cache_monitor）。
    try:
        from app.services.permission_cache_monitor import (
            getPermissionCacheMonitor,
        )

        await getPermissionCacheMonitor().start()
    except Exception:
        logger.exception(
            "权限版本监听启动失败：降级为每次权威读取（不影响正确性，延迟略增）"
        )

    # V1.4 · C03：周期回收守护（多副本安全的运行期回收）。
    # 启动期回收只处理「本进程启动那一刻已过期」的租约；崩溃实例的任务要等租约到期
    # ⇒ 必须有**周期**回收，否则崩溃后用户要等到下次重启才解锁。
    # 守护只回收**租约已过期**的行 ⇒ 别的副本正在跑的任务不受影响。
    #
    # ⚠️ **刻意放在启动流程的最后**（所有 fail-fast seed 之后、`yield` 之前）：
    # 若启动中途抛错，lifespan 不会走到 `yield` ⇒ 关停分支也就不会执行 ⇒ 提前创建的
    # 后台任务会泄漏（"Task was destroyed but it is pending"）。
    researchReaperTask: asyncio.Task | None = None
    try:
        from app.infrastructure.database import getSessionFactory as _getSessionFactory
        from app.services.research_session_service import ResearchSessionService
        from app.services.research_task_lease import researchTaskReaperLoop

        researchReaperTask = asyncio.create_task(
            researchTaskReaperLoop(
                sessionFactory=_getSessionFactory(),
                sessionServiceFactory=ResearchSessionService,
            )
        )
    except Exception:
        researchReaperTask = None
        logger.exception("研究任务周期回收守护启动失败（不阻塞启动；崩溃回收退化为启动期回收）")

    yield
    logger.info("关闭中，释放外部连接...")
    # V1.4 · C03：停周期回收守护（不取消 ⇒ 关停时守护会在无连接状态下空转报错）。
    if researchReaperTask is not None:
        researchReaperTask.cancel()
        try:
            await researchReaperTask
        except asyncio.CancelledError:
            pass
        except Exception:  # noqa: BLE001 —— 善后失败不阻塞关停
            logger.exception("研究任务周期回收守护停止异常")
    await shutdownCleanup()
    logger.info("已关闭")


async def shutdownCleanup() -> None:
    """释放外部连接。

    每个清理步骤独立 try/except：任一失败只记录日志，不阻断后续清理，
    保证数据库引擎一定能被释放。
    """
    from app.api.v1 import chat as chat_module

    try:
        from app.services.permission_cache_monitor import (
            getPermissionCacheMonitor,
        )

        await getPermissionCacheMonitor().stop()
    except Exception:
        logger.exception("关闭权限版本监听失败")
    try:
        from app.services.feature_rule_cache_monitor import (
            getFeatureRuleCacheMonitor,
        )

        await getFeatureRuleCacheMonitor().stop()
    except Exception:
        logger.exception("关闭 feature_rule 注册表监听失败")
    try:
        await chat_module._embeddingService.close()
    except Exception:
        logger.exception("关闭 Embedding 连接失败")
    from app.api.v1 import ontology as ontology_module

    try:
        await ontology_module._embeddingService.close()
    except Exception:
        logger.exception("关闭本体 Embedding 连接失败")
    from app.infrastructure import milvus_client

    try:
        milvus_client.closeConnection()
    except Exception:
        logger.exception("关闭 Milvus 连接失败")
    try:
        from app.infrastructure import neo4j_client
        neo4j_client.closeDriver()
    except Exception:
        logger.exception("关闭 Neo4j driver 失败")
    from app.infrastructure.llm.embedding_provider_factory import (
        invalidateEmbeddingClientCache,
    )

    try:
        await invalidateEmbeddingClientCache()  # 关闭 resolver 缓存的 embedding 客户端
    except Exception:
        logger.exception("关闭 embedding 客户端失败")
    try:
        await disposeEngine()
    except Exception:
        logger.exception("关闭数据库引擎失败")


def createApp() -> FastAPI:
    """构建 FastAPI 应用实例。"""
    settings = getSettings()
    app = FastAPI(
        title="QA System API",
        description=MSG_API_DESCRIPTION,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # CORS：非生产仅允许本地 Vite dev server；生产由 Nginx 反代同源承载（allow_origins=[]）。
    # 显式 origin 而非 "*"：* 与 allow_credentials=True 组合违反 CORS 规范，浏览器会拒绝 SSE。
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.corsOriginList,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.limiter = limiter

    # 注册领域异常 -> JSON 响应
    registerExceptionHandlers(app)
    app.add_exception_handler(RateLimitExceeded, rateLimitExceededHandler)

    # 挂载路由 — 直接包含子路由，避免 FastAPI 0.141 _IncludedRouter
    # prefix 双重叠加 bug（v1Router.include_router(sub, prefix="/x") +
    # app.include_router(v1Router, prefix="/api/v1") 会导致 /api/v1/x/x/...）
    from app.api.v1 import (
        agent_runtime,
        agent_tools,
        agents,
        audit,
        auth,
        branding,
        business_object,
        chat,
        contract_clauses,
        data_domains,
        data_lineage,
        data_permission,
        data_quality,
        data_quality_generate,
        data_quality_rule_params,
        datasource,
        dictionaries,
        document_jobs,
        document_relations_review,
        document_versions,
        object_workbench,
        open_api,
        documents,
        embedding_provider,
        workbook_review,
        entity_mapping,
        evaluation_report,
        evidences,
        id_mapping,
        features,
        feature_rules,
        business_rules,
        gov_quality,
        graph,
        graph_traversal,
        home,
        kpi_catalog,
        kpi_diagnose,
        local_import,
        menu_config,
        messages,
        model_config,
        ontology,
        ontology_canvas,
        ontology_templates,
        ops_dashboard,
        ops_feedback,
        ops_health,
        ops_metrics,
        organizations,
        procurement_bindings,
        retrieval_eval,
        research,
        roles,
        reports,
        session,
        supplier_360,
        supplier_risk,
        system,
        system_config,
        term_dictionary,
        users,
        vectors,
        wiki,
        wiki_compile,
        wiki_graph,
        wiki_import,
    )

    app.include_router(model_config.router, prefix="/api/v1/models", tags=["models"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        embedding_provider.router,
        prefix="/api/v1/embedding-providers",
        tags=["embedding-providers"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(session.router, prefix="/api/v1/sessions", tags=["sessions"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(ontology.router, prefix="/api/v1", tags=["ontology"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        ontology_canvas.router,
        prefix="/api/v1",
        tags=["ontology-canvas"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        ontology_templates.router,
        prefix="/api/v1",
        tags=["ontology-templates"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(evidences.router, prefix="/api/v1", tags=["evidences"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(id_mapping.router, prefix="/api/v1", tags=["id-mapping"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        term_dictionary.router, prefix="/api/v1", tags=["term-dictionary"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(
        procurement_bindings.router,
        prefix="/api/v1",
        tags=["procurement-bindings"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(datasource.router, prefix="/api/v1/datasources", tags=["datasources"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(local_import.router, prefix="/api/v1/datasources", tags=["datasources"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        dictionaries.router,
        prefix="/api/v1/dictionaries",
        tags=["dictionaries"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        data_quality.router, prefix="/api/v1/data-quality/rules", tags=["data-quality"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(
        data_quality_rule_params.router,
        prefix="/api/v1",
        tags=["dq-rule-params"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        data_quality.scores_router,
        prefix="/api/v1/data-quality/scores",
        tags=["data-quality"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        data_quality_generate.router,
        prefix="/api/v1/data-quality/rules/generate",
        tags=["data-quality-generate"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        evaluation_report.router,
        prefix="/api/v1/data-quality/reports",
        tags=["data-quality"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 公开的 share/{token} 解析：与 authRouter 同样模式（不带 mustChangePasswordGuard），
    # 详见 app/api/v1/evaluation_report_share_resolve.py 头部注释。
    # fix/data-quality-share-auth-policy 2026-10-16。
    from app.api.v1 import evaluation_report_share_resolve

    app.include_router(
        evaluation_report_share_resolve.router,
        prefix="/api/v1/data-quality/reports",
        tags=["data-quality"],
    )
    app.include_router(
        data_lineage.router, prefix="/api/v1/lineage/edges", tags=["lineage"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(
        entity_mapping.router,
        prefix="/api/v1/entity-mappings",
        tags=["entity-mapping"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        kpi_catalog.router, prefix="/api/v1/kpi-catalog", tags=["kpi-catalog"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(
        business_object.router, prefix="/api/v1", tags=["business-object"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    # ONT-02 对象工作台：/api/v1/object-workbench/{code}
    app.include_router(
        object_workbench.router, prefix="/api/v1", tags=["object-workbench"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(
        data_domains.router, prefix="/api/v1/data-domains", tags=["data-domain"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(features.router, prefix="/api/v1/features", tags=["features"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        supplier_360.router,
        prefix="/api/v1/supplier-360",
        tags=["supplier-360"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        reports.router, prefix="/api/v1", tags=["reports"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(
        supplier_risk.router,
        prefix="/api/v1/supplier-risk",
        tags=["supplier-risk"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 合同条款候选复核 API（批 4a Task 5）：候选列表 + 确认/拒绝入图。
    app.include_router(
        contract_clauses.router,
        prefix="/api/v1",
        tags=["contract-clauses"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 文档↔本体自动关联待复核 API（批 1 Task 1.3）。
    app.include_router(
        document_relations_review.router,
        prefix="/api/v1",
        tags=["document-relations-review"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # ⚠️ 顺序：document_jobs 在 documents **之前**注册——它的路径带
    # `{catalogId:int}` 约束，比 documents 的 `{documentKey}`（str）更精确，
    # 先注册可保证 int 路由优先匹配（当前两条路径的字面量不重叠，
    # 但这是防御性顺序，_testapp.py 必须与此处保持一致）。
    app.include_router(
        document_jobs.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    # document_versions 与 document_jobs 同为 `{catalogId:int}` 路径，必须早于
    # documents 的 `{documentKey}`（str）注册（_testapp.py 顺序保持一致）。
    app.include_router(
        document_versions.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    # 作业指导书复核 API：同为 `{catalogId:int}` 路径，必须早于 documents 的
    # `{documentKey}`（与 _testapp.py 顺序一致）。
    app.include_router(
        workbook_review.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    # A5 检索评估只读 API：与 document_versions 紧邻注册（_testapp.py 顺序一致）。
    app.include_router(
        retrieval_eval.router,
        prefix="/api/v1/retrieval-evals",
        tags=["retrieval-evals"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 运行看板只读 API（批 5c）：与 retrieval_eval 紧邻注册（_testapp.py 顺序一致）。
    app.include_router(
        ops_dashboard.router,
        prefix="/api/v1",
        tags=["ops-dashboard"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 服务健康 / 容量 / 恢复监控只读 API（OPS-02 · V1.5.1 D 线）：与 ops_dashboard
    # 紧邻注册；admin-only，路由自身另挂 requireAdmin 依赖。
    app.include_router(
        ops_health.router,
        prefix="/api/v1",
        tags=["ops-health"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 数据 / 本体 / 知识质量联查 API（GOV-01 · V1.5.1 B 线）：与 ops_health
    # 紧邻注册；读接口登录即可（按 owner ACL 裁剪），写接口路由自身挂
    # requireAdmin。**只写 gov_quality_* 台账**，不改业务数据。
    app.include_router(
        gov_quality.router,
        prefix="/api/v1",
        tags=["governance-quality"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # AI 运营指标 / 反馈闭环（OPS-01 · V1.5.1 D 线）：与 ops_health 紧邻注册。
    # 路由**始终注册**，开关 ENABLE_OPS_METRICS 关闭时端点 404
    # （回退 = 关开关；数据与审批历史保留在库里）。
    app.include_router(
        ops_metrics.router,
        prefix="/api/v1",
        tags=["ops-metrics"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        ops_feedback.router,
        prefix="/api/v1",
        tags=["ops-feedback"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 默认首页（工作台）只读 API（批 6 T4）：与 ops_dashboard 紧邻注册
    # （_testapp.py 顺序一致）。
    app.include_router(
        home.router,
        prefix="/api/v1",
        tags=["home"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(
        documents.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(agents.router, prefix="/api/v1/agents", tags=["agents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        agent_runtime.router, prefix="/api/v1/agents", tags=["agents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(agent_tools.router, tags=["agent-tools"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 通用 Agent 编排（Task 3）：feature flag 关闭时整组路由不注册（404），
    # 且模块级 import 也必须留在条件内，避免未启用的子系统被加载。
    if settings.enableAgentOrchestration:
        from app.api.v1 import agent_orchestrations

        app.include_router(
            agent_orchestrations.router,
            prefix="/api/v1/agent-orchestrations",
            tags=["agent-orchestrations"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        # Task 7：run 生命周期（create/list/get/steps/resume/cancel）
        from app.api.v1 import agent_runs

        app.include_router(
            agent_runs.router,
            prefix="/api/v1/agent-runs",
            tags=["agent-runs"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        # I3-a 采购 Copilot 入口（设计稿 §8.4）：创建的就是一次 agent-run，
        # 所以与 run 生命周期同开关——编排关闭时这个面整体不存在（404）。
        from app.api.v1 import procurement_copilot

        app.include_router(
            procurement_copilot.router,
            prefix="/api/v1/procurement",
            tags=["procurement-copilot"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
    # 语义发布只读 API（P1b / D9）：开关关闭时整组不注册（404），
    # import 也留在条件内；整组挂 requireAdmin —— 草稿/归档版本与 created_by/note
    # 属于治理元数据，不对普通用户开放。
    if settings.enableSemanticRelease:
        from app.api.v1 import semantic_releases

        app.include_router(
            semantic_releases.router,
            prefix="/api/v1/semantic/releases",
            tags=["semantic-release"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
                Depends(requireAdmin),
            ],
        )
    # 本体治理面板（ONT-03 · V1.4）：对象工作台的「治理」页签。
    # **独立开关**（ENABLE_ONTOLOGY_GOVERNANCE，默认关）：关掉新入口**不得**
    # 连带关掉既有的发布管理页（「关新入口后原发布管理可用」）。
    # 整组**只读**（登录即可）⇒ 不新增治理写面。
    if settings.enableOntologyGovernance:
        from app.api.v1 import ontology_governance

        app.include_router(
            ontology_governance.router,
            prefix="/api/v1/ontology-governance",
            tags=["ontology-governance"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 草稿隔离 / 成组发布（V1.5 INT-02 · C 线）：独立开关（默认关）。
    # 写面挂 ``requireAdmin``（与既有本体治理写面同一档）⇒ 草稿的建 / 批 / 发
    # 都需要管理员；读面登录即可。
    if settings.enableKnowledgeDraft:
        from app.api.v1 import knowledge_drafts

        app.include_router(
            knowledge_drafts.router,
            prefix="/api/v1/knowledge-drafts",
            tags=["knowledge-drafts"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # AI 辅助本体建模（ONT-08 · V1.5.1）：独立开关（默认关；关 ⇒ 整组 404）。
    # 写面（发起 / 接受 / 修改 / 合并 / 驳回）挂 requireAdmin；候选含未确认
    # 内容 ⇒ 读面也限 admin（与「发现候选」同档）。
    if settings.enableOntologyModeling:
        from app.api.v1 import ontology_modeling

        app.include_router(
            ontology_modeling.router,
            prefix="/api/v1",
            tags=["ontology-modeling"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 对象实例 / 指标 / 知识与证据面板（ONT-04 · V1.4）：独立开关（默认关）。
    if settings.enableObjectKnowledge:
        from app.api.v1 import object_knowledge

        app.include_router(
            object_knowledge.router,
            prefix="/api/v1/object-knowledge",
            tags=["object-knowledge"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 规则函数与动作绑定沙箱（ONT-05 · V1.4）：**独立开关**，默认关闭 ⇒ 整组 404。
    # 写配置面逐路由挂 requireAdmin；执行面由服务端重查身份/组织/角色/授权/禁用。
    if settings.enableOntologyActions:
        from app.api.v1 import ontology_actions

        app.include_router(
            ontology_actions.router,
            prefix="/api/v1",
            tags=["ontology-actions"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # C4 受控查询契约（P1-04 · V1.4）：独立开关（默认关）。
    # 只读编译端点（不执行 SQL）；鉴权/限流/请求作用域依赖与知识 Facade 同构。
    if settings.enableSemanticQuery:
        from app.api.v1 import semantic_query

        app.include_router(
            semantic_query.router,
            prefix="/api/v1/semantic/query",
            tags=["semantic-query"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # AI 应用管理（P1-08 · V1.4）：独立开关，默认关 ⇒ 整组路由不注册（404）。
    if settings.enableAiApplications:
        from app.api.v1 import ai_applications

        app.include_router(
            ai_applications.router,
            prefix="/api/v1/ai-applications",
            tags=["ai-applications"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
        # APP-02 · 普通用户应用目录（独立前缀避开动态 /{appKey}；同一开关门控）
        from app.api.v1 import me_ai_applications

        app.include_router(
            me_ai_applications.router,
            prefix="/api/v1",
            tags=["me-ai-applications"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 回答反馈（CHAT-01 · V1.5.1 A 线）：反馈入口关联 executionId ⇒ 交 OPS-01。
    from app.api.v1 import answer_feedback

    app.include_router(
        answer_feedback.router,
        prefix="/api/v1",
        tags=["answer-feedback"],
        dependencies=[
            Depends(mustChangePasswordGuard),
            Depends(rateLimitDep),
            Depends(getDataAccessScope),
        ],
    )
    # 标准响应样本（CHAT-01 · V1.5.1 A 线）：**演练数据**的展示面。
    # 路由**始终注册**（`/capabilities` 供前端探测），但样本数据端点由
    # `ENABLE_ANSWER_SAMPLES` 闸（默认关 ⇒ 404）。样本不落库 ⇒ 回退零残留。
    from app.api.v1 import answer_samples

    app.include_router(
        answer_samples.router,
        prefix="/api/v1",
        tags=["answer-samples"],
        dependencies=[
            Depends(mustChangePasswordGuard),
            Depends(rateLimitDep),
            Depends(getDataAccessScope),
        ],
    )
    # 明细下钻 / 收藏 / 分析报告（CHAT-02 · V1.5.1 A 线）：路由**始终注册**，
    # 端点由 `ENABLE_CHAT_ANALYSIS` 闸门控（默认关 ⇒ 404）。取数经 INT-01
    # 统一语义查询服务；收藏只存查询定义，导出 / 下载 / 分享每次重新判权。
    from app.api.v1 import chat_analysis

    app.include_router(
        chat_analysis.router,
        prefix="/api/v1/chat-analysis",
        tags=["chat-analysis"],
        dependencies=[
            Depends(mustChangePasswordGuard),
            Depends(rateLimitDep),
            Depends(getDataAccessScope),
        ],
    )
    # 本体发现 API（WP-ONT-AI A1-4）：发现源登记 / 快照采集 / 差异分析。
    # **写入口逐路由挂 requireAdmin**（登记授权目录、采集快照是治理动作），
    # 读入口只要求登录（快照与差异是只读元数据）。
    # 注意：必须**直接 include 子路由**——FastAPI 0.141 的 include 上下文会让
    # v1Router.include_router(sub) 的 prefix 双重叠加。
    from app.api.v1 import ontology_discovery

    app.include_router(
        ontology_discovery.router,
        prefix="/api/v1/ontology-discovery",
        tags=["ontology-discovery"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 知识服务 Facade（P4 D32）：跨域通用知识查询 + 采购薄别名。
    # 开关关闭时整组不注册（404）⇒ 未部署时对外完全不存在。
    # 读侧只要求登录（域级可见性由服务层的权限口径判定 ⇒ 不可见 = 查不到，不是 403）。
    if settings.enableKnowledgeFacade:
        from app.api.v1 import knowledge_facade, procurement_agents, procurement_knowledge, procurement_knowledge_documents, procurement_knowledge_entities, procurement_knowledge_graph

        app.include_router(
            knowledge_facade.router,
            prefix="/api/v1/semantic/knowledge",
            tags=["semantic-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        app.include_router(
            procurement_knowledge.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        app.include_router(
            procurement_knowledge_entities.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        app.include_router(
            procurement_knowledge_graph.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        app.include_router(
            procurement_knowledge_documents.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        app.include_router(
            procurement_agents.router,
            prefix="/api/v1/procurement",
            tags=["procurement-agents"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
    # P5 工作流 / 审批（L 级独立立项）：开关关闭时整组不注册（404）⇒
    # 「没开 = 没有这个面」；import 也留在条件内（未启用的子系统不加载）。
    if settings.enableWorkflow:
        from app.api.v1 import procurement_rfqs, workflow

        app.include_router(
            workflow.router,
            prefix="/api/v1/workflow",
            tags=["workflow"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        app.include_router(
            procurement_rfqs.router,
            prefix="/api/v1/procurement/rfqs",
            tags=["procurement-rfqs"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
    # 催货单（feat/delivery-chase-closed-loop）：到货跟踪的业务闭环 ——
    # 未到货行 → 按供应商创建催货单 → validate → approve → send（经命令端口）。
    # 不挂在 enableWorkflow 下（催货单是采购域自有单据，不经 P5 工作流实例）。
    from app.api.v1 import procurement_chase

    app.include_router(
        procurement_chase.router,
        prefix="/api/v1/procurement/chase",
        tags=["procurement-chase"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(feature_rules.router, tags=["feature-rules"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # V1.5 RULE-01（B 线）：版本化业务规则与决策表（只判定不执行）。
    app.include_router(business_rules.router, tags=["business-rules"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 待到货场景轻量统计（欢迎态业务现状卡；只读，登录即可）
    from app.api.v1 import procurement_analytics

    app.include_router(
        procurement_analytics.router,
        prefix="/api/v1/procurement",
        tags=["procurement-analytics"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(audit.router, prefix="/api/v1/audit", tags=["audit"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 认证端点（feat-user-auth）：login/me/logout/me-password/password-policy。
    #
    # ⚠️ **只注册一次**（D09 · V1.4 路由去重）。此前同一份 `app.api.v1.auth.router`
    # 被注册了**两次**：
    #   ① 本行 —— 带 `dependencies=[Depends(rateLimitDep)]`；
    #   ② 下方「认证端点（feat-user-auth）」块 —— **不带任何依赖**。
    # Starlette 按注册顺序匹配 ⇒ 实际命中的是 ①（限流生效），② 是被遮蔽的
    # 「影子路由」：路由表里多出 5 条重复条目、OpenAPI 出现重复 operation id，
    # 且一旦 ① 被挪动/删除，② 就会**静默接管** ⇒ 限流凭空消失（安全降级）。
    # 现保留**携带限流**的那一次注册（限流依赖是 ① 独有的，② 没有）。
    #
    # 不加 `mustChangePasswordGuard`：待改密用户必须仍能调
    # /api/v1/auth/me、/api/v1/auth/me/password、/api/v1/auth/logout
    # （守卫要求改密的用户仍要能登出/改密）。
    # 防回退守卫（两处，不重复）：
    #   app/tests/unit/test_v14_d09_route_dedup.py（AST 源码级）
    #   app/tests/integration/test_app_wiring.py（真实 app 路由表）
    app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"], dependencies=[Depends(rateLimitDep)])
    app.include_router(wiki_import.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(wiki.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(chat.router, prefix="/api/v1/chat", tags=["chat"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(research.router, prefix="/api/v1", tags=["research"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(users.router, tags=["users"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(roles.router, tags=["roles"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(organizations.router, tags=["organizations"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 表级数据权限管理面（feat-data-table-permission P5）：三主体 set-replace + 有效集。
    app.include_router(data_permission.router, tags=["data-permissions"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # ⚠️ 认证端点**已在上方注册**（唯一注册，带 rateLimitDep）—— 此处曾存在第二份
    # 不带依赖的注册（D09 · V1.4 已移除）。新增认证路由请改 app/api/v1/auth.py，
    # **不要**在此处再 include 一次 auth.router。
    # 品牌配置（feat-configurable-brand）：**公开**只读端点（无鉴权）——
    # 登录页也要显示系统名称/标题，此时用户尚未登录。端点只返回产品命名
    # （4 个短字符串），不含租户/用户/业务数据。
    # ⚠️ 改配置的**写**入口仍是 admin-only 的 PUT /api/v1/admin/system-config/{key}。
    app.include_router(
        branding.router, prefix="/api/v1", tags=["branding"], dependencies=[Depends(rateLimitDep)]
    )
    app.include_router(
        menu_config.router, prefix="/api/v1/menu-config", tags=["menu-config"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(
        messages.router, prefix="/api/v1/messages", tags=["messages"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(system.router, prefix="/api/v1/system", tags=["system"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        system_config.router,
        prefix="/api/v1/admin/system-config",
        tags=["system-config"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # KPI 诊断（P0 D2）：router 自带 /api/v1/admin/kpi 前缀；admin 校验在端点内。
    app.include_router(
        kpi_diagnose.router,
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    app.include_router(graph.router, prefix="/api/v1/system", tags=["system"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(
        graph_traversal.router, prefix="/api/v1/graph", tags=["graph"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    app.include_router(vectors.router, prefix="/api/v1/system", tags=["system"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(wiki_compile.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    app.include_router(wiki_graph.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    from app.api.v1.admin_wiki_links import router as admin_wiki_links_router
    app.include_router(admin_wiki_links_router, dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 开放 API（P1-10 T04 独立部分）：只读 REST 适配层。委托授权（P1-08 应用版本
    # + P1-06 上下文）未就绪 ⇒ 默认 fail-closed 拒绝（不开放）。
    app.include_router(
        open_api.router,
        tags=["open-api"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )

    # 健康检查。**必须注册在下方 MCP 挂载之前**：MCP 用 `Mount("")` 挂到 ASGI 树
    # 末端，而 Starlette 按注册顺序匹配 —— catch-all Mount 之后注册的路由永远不会
    # 被命中（2026-09-25 起 /api/v1/health 因此静默 404，直到真机探活才发现）。
    # 新增路由一律加在本行以上；不变量守卫见 tests/integration/test_app_wiring.py。
    @app.get("/api/v1/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, appEnv=settings.appEnv)

    # MCP Server（Phase 6）：HTTP/SSE 端点 `/mcp`，复用 FastAPI app + DB session
    # + Bearer 鉴权（MCP 客户端的 stdio 模式走 `python -m app.services.mcp_server`）。
    # 挂载而非 include_router：MCP 走 streamable-http transport（FastAPI route
    # 适配不到），用 Starlette Mount 拼到 ASGI 树末端。
    # **鉴权**：Mount 绕过 FastAPI 依赖注入（不是 APIRoute），router 级
    # `Depends(getCurrentUser)` 覆盖不到它 —— 必须用 ASGI 中间件在进子 app 前
    # 拦一道（2026-09-30 安全批次；见 app/api/mcp_auth.py）。
    # **关键**：fastmcp http_app 自带 lifespan（管理 streamable-http session
    # task group），必须在 FastAPI() 构造时把 lifespan 合并进去 —— 否则
    # ``StreamableHTTPSessionManager task group was not initialized``。
    # 因为 createApp() 已经把 lifespan 显式传给 FastAPI()，这里改用
    # starlette lifespan_context 替换为合并版。
    from starlette.routing import Mount
    from app.api.mcp_auth import McpAuthMiddleware
    from app.services.mcp_server import mcp as _mcpServer

    # ⚠️ 内层 path 必须是 "/"（不是 "/mcp"）：Mount("/mcp") 已消费掉前缀，
    # 内层再注册 "/mcp" 会让「请求 /mcp/」剥前缀后剩 "/" 匹配不上 ⇒ **404**。
    # 而「请求 /mcp（无尾斜杠）」会被 Starlette 的 Mount PARTIAL match 规则
    # 重定向成 307（发生在 McpAuthMiddleware 之前，无法避免；安全上无漏洞，
    # 客户端跟随 /mcp/ 后仍受鉴权）。⇒ 对外契约是「/mcp/ 直达鉴权中间件」。
    _mcpApp = _mcpServer.http_app(path="/", transport="streamable-http")
    app.router.routes.append(Mount("/mcp", app=McpAuthMiddleware(_mcpApp)))

    # 合并 fastmcp 子 app 的 lifespan 到现有 lifespan（schema drift / 引擎预热）。
    _origFastapiLifespan = lifespan

    @asynccontextmanager
    async def _mergedLifespan(fastapiApp: FastAPI) -> AsyncIterator[None]:
        async with _origFastapiLifespan(fastapiApp):
            async with _mcpApp.lifespan(_mcpApp):
                yield

    app.router.lifespan_context = _mergedLifespan

    return app


def registerExceptionHandlers(app: FastAPI) -> None:
    """注册领域异常处理器，统一错误响应格式。"""

    @app.exception_handler(DomainError)
    async def handleDomainError(request: Request, exc: DomainError) -> JSONResponse:
        status = statusForError(exc)
        # P2-1 review M1：原始 provider/LLM 文案进日志；HTTP 响应体走 sanitize
        # 避免 status_code / API key hint / provider 内部结构泄露给前端
        errorType = classifyError(exc)
        # P1-07.T07：错误文本统一脱敏（密钥不进响应体）。脱敏收口在
        # `error_payload.redactDomainError` —— 生产 app 与测试 app 共用，
        # 避免"生产脱敏、测试不脱敏"的口径分叉。
        safeMessage, safeDetail, safeDetails = redactDomainError(exc)
        logger.warning(
            "领域异常 %s [%s]: %s (path=%s)",
            type(exc).__name__, errorType.value, safeMessage, request.url.path,
        )
        return JSONResponse(
            status_code=status,
            content=ErrorResponse(
                error=sanitizeErrorMessage(exc, errorType),
                detail=safeDetail,
                details=safeDetails,
            ).model_dump(by_alias=True),
        )


app = createApp()
