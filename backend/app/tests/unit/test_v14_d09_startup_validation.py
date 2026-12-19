"""D09 · V1.4 启动校验覆盖矩阵 + 工作流开关对照。

本文件把「启动期到底校验了什么」变成**可执行**的矩阵，而不是文档描述：

**两类处置必须分开记账**（本文件的核心断言）：

| 处置 | 载体 | 行为 | 后果 |
|---|---|---|---|
| **启动拒绝**（硬闸） | `app.config.validateProduction()` | `raise ProductionConfigError` | 进程起不来 |
| **模块告警**（软闸） | `productionAuthMisconfiguration` / `semanticReleaseAuthMisconfiguration` / `semanticRegistryNl2sqlAuthMisconfiguration` / `semanticRegistryRagAuthMisconfiguration` / `knowledgeFacadeAuthMisconfiguration` / `workflowAuthMisconfiguration` | 返回原因字符串，`main.py` 只 `logger.error` | 进程照常起（本地/测试依赖 stub 鉴权） |

**硬闸覆盖清单**（`validateProduction` 在 `APP_ENV=production` 时逐项校验）：
`AUTH_MODE=real` / `AUTH_STUB_ENABLED=false` / `JWT_SECRET` 非默认值 / `FERNET_KEY` 已设。

**软闸（只告警）覆盖清单**：`productionAuthMisconfiguration`（全局）+
5 条「按开关启用才生效」的治理/工作流面（语义发布、语义注册表 NL2SQL、
语义注册表 RAG、知识 Facade、工作流审批面）。

**D09.04 工作流开关对照**：V1.4 总控 §1 明确「**V2 只保留工作流开关对照**」，
且把「拆分采购配置」移出范围 ⇒ 本文件**只对照**开关启停对路由表的影响，
**不拆分**采购配置（`procurement_rfqs` 与工作流同属 `ENABLE_WORKFLOW` 开关，
此处只做**登记**，不改）。

纯函数 + 纯内存路由枚举：**不连数据库**。
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Any

import pytest
import pytest_asyncio

from app import __file__ as appInitFile
from app.config import (
    ProductionConfigError,
    Settings,
    knowledgeFacadeAuthMisconfiguration,
    productionAuthMisconfiguration,
    semanticRegistryNl2sqlAuthMisconfiguration,
    semanticRegistryRagAuthMisconfiguration,
    semanticReleaseAuthMisconfiguration,
    validateProduction,
    workflowAuthMisconfiguration,
)

_APP_DIR = Path(appInitFile).resolve().parent
_MAIN_PY = _APP_DIR / "main.py"

# 展开失效守卫下限。
_MIN_ENUMERATED_ROUTES = 300

# 硬闸覆盖清单：(配置键, 违规取值, 期望错误片段)
# ⚠️ **单项行为**由既有套件 app/tests/integration/test_startup_gate.py 覆盖；
# 本清单在此只用于「一次性报出全部问题」的聚合断言（见
# TestValidateProductionHardGate::test_全部不合规时一次性报出全部四项）。
_HARD_GATE_CASES: tuple[tuple[str, dict[str, str], str], ...] = (
    (
        "AUTH_MODE 非 real",
        {"AUTH_MODE": "stub"},
        "AUTH_MODE",
    ),
    (
        "AUTH_STUB_ENABLED 为 true",
        {"AUTH_STUB_ENABLED": "true"},
        "AUTH_STUB_ENABLED",
    ),
    (
        "JWT_SECRET 为默认值",
        {"JWT_SECRET": "dev-secret-change-me"},
        "JWT_SECRET",
    ),
    (
        "FERNET_KEY 缺失",
        {"FERNET_KEY": ""},
        "FERNET_KEY",
    ),
)

# 合规生产配置（可被逐项破坏）。
_COMPLIANT_PRODUCTION_ENV: dict[str, str] = {
    "APP_ENV": "production",
    "AUTH_MODE": "real",
    "AUTH_STUB_ENABLED": "false",
    "JWT_SECRET": "x" * 32,
    "FERNET_KEY": "x" * 44,
}

# 软闸（只告警）清单：(函数名, 函数, 使其触发所需的开关字段名)
_SOFT_GATE_CASES: tuple[tuple[str, Any, str], ...] = (
    ("productionAuthMisconfiguration", productionAuthMisconfiguration, "AUTH_MODE"),
    ("semanticReleaseAuthMisconfiguration", semanticReleaseAuthMisconfiguration, "ENABLE_SEMANTIC_RELEASE"),
    ("semanticRegistryNl2sqlAuthMisconfiguration", semanticRegistryNl2sqlAuthMisconfiguration, "ENABLE_SEMANTIC_REGISTRY_NL2SQL"),
    ("semanticRegistryRagAuthMisconfiguration", semanticRegistryRagAuthMisconfiguration, "ENABLE_SEMANTIC_REGISTRY_RAG"),
    ("knowledgeFacadeAuthMisconfiguration", knowledgeFacadeAuthMisconfiguration, "ENABLE_KNOWLEDGE_FACADE"),
    ("workflowAuthMisconfiguration", workflowAuthMisconfiguration, "ENABLE_WORKFLOW"),
)

# 工作流开关**拥有**的路径前缀（开关打开才注册）。
_WORKFLOW_OWNED_PREFIXES: tuple[str, ...] = ("/api/v1/workflow", "/api/v1/procurement/rfqs")


# ---------------------------------------------------------------------------
# 覆写 unit/conftest.py 的 autouse DB 夹具：本文件不碰数据库。
# ---------------------------------------------------------------------------

@pytest.fixture()
def dbSession() -> Any:
    """覆写 conftest autouse dbSession —— 本文件不用 DB。"""
    return None


@pytest_asyncio.fixture()
async def seedEngine() -> Any:
    """覆写 conftest autouse seedEngine —— 本文件不用 DB。"""
    return None


@pytest_asyncio.fixture()
async def warmBusinessObjectRegistry() -> Any:
    """覆写 conftest autouse warmBusinessObjectRegistry —— 无需 DB 的 no-op。"""
    yield


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def _calledFunctionNames(path: Path) -> set[str]:
    """源码里**被调用**的函数名集合（AST 判定，不是子串匹配）。

    `ast.Call` 且 `func` 是 `ast.Name` ⇒ 裸函数调用（`validateProduction()`）。
    方法调用（`ast.Attribute`）不计入 —— 本守卫只关心模块级函数。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name):
            names.add(func.id)
    return names


def _routeKeys(app: Any) -> set[tuple[str, str]]:
    """应用路由表的 (方法, 路径) 集合。"""
    from fastapi.routing import iter_route_contexts

    keys: set[tuple[str, str]] = set()
    for ctx in iter_route_contexts(app.routes):
        path = ctx.path
        if not path:
            continue
        for method in sorted(ctx.methods or []):
            keys.add((method, path))
    return keys


def _realAppWithWorkflow(enabled: bool) -> Any:
    """在**独立进程语义**下按 ENABLE_WORKFLOW 构建真实 app。

    `getSettings` 是 `@lru_cache` ⇒ 必须 `cache_clear()` 才让环境变量生效
    （否则本用例读到的是上一次构建时的开关值 ⇒ 假绿）。
    """
    from app.config import getSettings
    from app.main import createApp

    previous = os.environ.get("ENABLE_WORKFLOW")
    if enabled:
        os.environ["ENABLE_WORKFLOW"] = "1"
    else:
        os.environ.pop("ENABLE_WORKFLOW", None)
    getSettings.cache_clear()
    try:
        return createApp()
    finally:
        if previous is None:
            os.environ.pop("ENABLE_WORKFLOW", None)
        else:
            os.environ["ENABLE_WORKFLOW"] = previous
        getSettings.cache_clear()


# ---------------------------------------------------------------------------
# D09.03 · 启动校验覆盖矩阵
# ---------------------------------------------------------------------------

class TestValidateProductionHardGate:
    """硬闸（启动拒绝）：生产模式下必须校验的四项。

    ⚠️ **单项行为**由既有套件 `app/tests/integration/test_startup_gate.py` 覆盖
    （`test_stub_mode_blocked` / `test_stub_enabled_blocked` /
    `test_default_jwt_secret_blocked` / `test_missing_fernet_key_blocked` /
    `test_valid_production_passes`）—— 本文件**不重复**那 5 个场景，
    只补既有套件没有的增量：

    - **一次性报出全部问题**（既有套件是逐项测 ⇒ 从没验证过「4 项同时不合规
      时错误信息是否完整」）；
    - **非生产模式完全不校验**（既有套件没覆盖作用域边界）；
    - **硬闸接线到 lifespan**（既有套件只测函数本身，没测「main.py 真的调用了
      它」—— 函数在 config.py 里休眠也全绿）。
    """

    def test_全部不合规时一次性报出全部四项(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """4 项同时不合规 ⇒ 错误信息必须**包含全部 4 项**（不是只报第一项）。

        运维价值：生产起不来时，一次日志就能看清要改哪几项，不用来回试。
        """
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("AUTH_MODE", "stub")
        monkeypatch.setenv("AUTH_STUB_ENABLED", "true")
        monkeypatch.setenv("JWT_SECRET", "dev-secret-change-me")
        monkeypatch.delenv("FERNET_KEY", raising=False)

        with pytest.raises(ProductionConfigError) as excInfo:
            validateProduction()

        message = str(excInfo.value)
        for _caseName, _override, fragment in _HARD_GATE_CASES:
            assert fragment in message, f"错误信息里缺少 {fragment}：{message}"

    def test_非生产模式不做校验(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """development/test 下即便配置「不合规」也不拒绝（本地/测试依赖 stub）。"""
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("AUTH_MODE", "stub")
        monkeypatch.setenv("AUTH_STUB_ENABLED", "true")
        monkeypatch.setenv("JWT_SECRET", "dev-secret-change-me")
        monkeypatch.delenv("FERNET_KEY", raising=False)
        assert validateProduction() is None

    def test_缺失app_env按非生产处理(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.setenv("AUTH_MODE", "stub")
        assert validateProduction() is None


class TestStartupRejectionVersusModuleWarning:
    """「启动拒绝」与「模块告警」必须分别记账、不得互相替代。"""

    def test_硬闸在生产模式下抛异常(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for key, value in _COMPLIANT_PRODUCTION_ENV.items():
            monkeypatch.setenv(key, value)
        monkeypatch.setenv("AUTH_MODE", "stub")
        with pytest.raises(ProductionConfigError):
            validateProduction()

    @pytest.mark.parametrize(
        ("funcName", "func", "switchKey"),
        _SOFT_GATE_CASES,
        ids=[case[0] for case in _SOFT_GATE_CASES],
    )
    def test_软闸只返回原因不抛异常(
        self, funcName: str, func: Any, switchKey: str
    ) -> None:
        """软闸在「开关打开 + stub 鉴权」下必须给出原因，且**绝不抛异常**。"""
        settingsKwargs: dict[str, Any] = {
            "APP_ENV": "production",
            "AUTH_MODE": "stub",
            "AUTH_STUB_ENABLED": True,
        }
        settingsKwargs[switchKey] = "1"
        settings = Settings(**settingsKwargs)
        reason = func(settings)
        assert reason is not None, f"{funcName} 未能识别 stub 鉴权下的风险"
        assert isinstance(reason, str)

    def test_软闸在开关关闭时静默(self) -> None:
        """开关关闭 ⇒ 软闸不产生告警（否则噪音淹没真信号）。"""
        settings = Settings(
            APP_ENV="production",
            AUTH_MODE="stub",
            AUTH_STUB_ENABLED=True,
        )
        assert productionAuthMisconfiguration(settings) is not None
        assert semanticReleaseAuthMisconfiguration(settings) is None
        assert semanticRegistryNl2sqlAuthMisconfiguration(settings) is None
        assert semanticRegistryRagAuthMisconfiguration(settings) is None
        assert knowledgeFacadeAuthMisconfiguration(settings) is None
        assert workflowAuthMisconfiguration(settings) is None

    def test_main接线了硬闸与全部软闸(self) -> None:
        """main.py 必须**调用**硬闸（validateProduction）与 6 条软闸。

        ⚠️ 断言的是「**被调用**」，不是「名字出现过」——
        `main.py` 里 `validateProduction` 出现两次：`from app.config import
        validateProduction` 与 `validateProduction()`。若只查名字，删掉
        **调用**、留下 **import** ⇒ 守卫照样绿 ⇒ 生产硬闸被静默摘除
        （只剩一条 `logger.error` 告警，进程照常起）。
        ⇒ 用 AST 判定「存在 `ast.Call` 且被调函数名 == 目标名」。
        """
        called = _calledFunctionNames(_MAIN_PY)

        assert "validateProduction" in called, (
            "main.py 未**调用** validateProduction()（生产硬闸不会生效）"
        )
        for funcName, _func, _switchKey in _SOFT_GATE_CASES:
            assert funcName in called, (
                f"main.py 未**调用** {funcName}（启动期告警缺失）"
            )


class TestValidateProductionReadsProcessEnvNotSettings:
    """记录一条**已知的口径差异**（只登记不改）。

    `validateProduction()` 用 `os.getenv` 直读**进程环境变量**；而应用其余部分
    走 `Settings`（Pydantic，会合并 `.env` 文件）。

    ⇒ 若 `APP_ENV=production` **只写在 `.env` 文件里**（没有导出到进程环境），
    硬闸会看到 `development` ⇒ **不拒绝启动**，而 `settings.appEnv` 是
    `production` ⇒ 两处口径不一致。

    现状判定：**生产部署不受影响**（compose / systemd 以环境变量注入
    `APP_ENV=production`，那就在 `os.environ` 里）⇒ 本条**只登记不改**，
    留给 D07 在生产条件核对时确认「APP_ENV 由环境变量注入而非仅 .env」。
    """

    def test_仅在进程环境变量中才生效(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("APP_ENV", raising=False)
        monkeypatch.setenv("AUTH_MODE", "stub")
        # 进程环境里没有 APP_ENV ⇒ 硬闸不生效（不抛异常）。
        assert validateProduction() is None


# ---------------------------------------------------------------------------
# D09.04 · 工作流开关对照（只对照，不拆分采购配置）
# ---------------------------------------------------------------------------

class TestWorkflowFlagOnlyChangesWorkflowRoutes:
    """ENABLE_WORKFLOW 启停**只**影响工作流自有路径，通用入口必须逐条一致。"""

    def test_开关关闭时无工作流路径(self) -> None:
        keys = _routeKeys(_realAppWithWorkflow(enabled=False))
        assert len(keys) >= _MIN_ENUMERATED_ROUTES, (
            f"仅枚举到 {len(keys)} 条路由（下限 {_MIN_ENUMERATED_ROUTES}）—— 枚举失效"
        )
        offending = sorted(
            f"{method} {path}"
            for method, path in keys
            if path.startswith(_WORKFLOW_OWNED_PREFIXES)
        )
        assert offending == [], (
            f"ENABLE_WORKFLOW 关闭时仍注册了工作流路径：{offending}"
        )

    def test_开关打开时工作流路径齐备(self) -> None:
        keys = _routeKeys(_realAppWithWorkflow(enabled=True))
        workflowPaths = {
            path for _method, path in keys if path.startswith("/api/v1/workflow")
        }
        assert workflowPaths, "ENABLE_WORKFLOW 打开时未注册任何工作流路径"
        assert all(path.startswith("/api/v1/workflow") for path in workflowPaths)

    def test_通用入口在开关启停前后完全一致(self) -> None:
        """**通用入口**（非工作流自有路径）在启停前后必须逐条一致。

        这是 V2「只做工作流开关对照」的判定依据：开关不得影响任何非工作流面。
        """
        offKeys = _routeKeys(_realAppWithWorkflow(enabled=False))
        onKeys = _routeKeys(_realAppWithWorkflow(enabled=True))

        def _common(keys: set[tuple[str, str]]) -> set[tuple[str, str]]:
            return {
                (method, path)
                for method, path in keys
                if not path.startswith(_WORKFLOW_OWNED_PREFIXES)
            }

        offCommon = _common(offKeys)
        onCommon = _common(onKeys)

        assert offCommon == onCommon, (
            "工作流开关影响了通用入口：\n"
            f"  仅关闭时存在：{sorted(offCommon - onCommon)}\n"
            f"  仅打开时存在：{sorted(onCommon - offCommon)}"
        )

    def test_开关打开只新增工作流自有路径(self) -> None:
        offKeys = _routeKeys(_realAppWithWorkflow(enabled=False))
        onKeys = _routeKeys(_realAppWithWorkflow(enabled=True))
        added = sorted(onKeys - offKeys)
        removed = sorted(offKeys - onKeys)
        assert removed == [], f"开关打开后反而少了路由：{removed}"
        assert added, "开关打开后没有新增任何路由"
        assert all(path.startswith(_WORKFLOW_OWNED_PREFIXES) for _method, path in added), (
            f"开关打开新增了非工作流路径：{added}"
        )

    def test_采购配置仍与工作流同开关_仅登记不改(self) -> None:
        """**只登记不改**：V1.4 总控 §1 已把「拆分采购配置」移出范围。

        `procurement_rfqs`（询价单）当前与工作流审批面**共用** `ENABLE_WORKFLOW`
        开关。D09 不做拆分；此处把**现状**钉成断言，让后续任何拆分都必须是
        一次**显式**的、有记录的改动，而不是无声漂移。
        """
        offKeys = _routeKeys(_realAppWithWorkflow(enabled=False))
        onKeys = _routeKeys(_realAppWithWorkflow(enabled=True))
        rfqPrefix = "/api/v1/procurement/rfqs"
        offRfqs = {p for _m, p in offKeys if p.startswith(rfqPrefix)}
        onRfqs = {p for _m, p in onKeys if p.startswith(rfqPrefix)}
        assert offRfqs == set(), f"关闭时仍注册了询价路径：{sorted(offRfqs)}"
        assert onRfqs, "打开时未注册询价路径（现状：与工作流同开关）"
