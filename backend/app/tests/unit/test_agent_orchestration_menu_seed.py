"""编排 Worker 部署形状 + 编排菜单种子契约单测（Task 11）。

两块契约：

1. **部署形状（Compose）** —— Worker 必须 profile 门控、默认不启动、不发布
   宿主端口、不被 API/前端服务拉起、镜像与 backend 同源。
2. **菜单种子** —— 两个新菜单项**不得**出现在默认 ``seed_menu_config.ITEMS``
   里（默认暴露 = 提前上线），必须由显式脚本播种。

「有效形状」优先于「原始 YAML」：是否默认启动是 Compose 的 profile 语义决定的，
只看 YAML 文本看不出门禁/合并结果。所以除了纯 YAML 断言，还用
``docker compose config`` 渲染**生效后**的配置来断言（默认 vs ``--profile``）。

⚠️ 假绿防线：有效形状断言一律针对「渲染后的服务集合」，禁止只断言某个字段
存在就算过（服务缺失时字段同样「不存在」，会静默通过）。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[4]
BASE_COMPOSE = REPO_ROOT / "docker" / "docker-compose.yml"
CENTOS_COMPOSE = REPO_ROOT / "docker" / "docker-compose.centos.yml"

WORKER_SERVICE = "agent-orchestration-worker"
WORKER_PROFILE = "agent-orchestration"
WORKER_COMMAND = ["python", "-m", "app.workers.agent_orchestration_worker"]
WORKER_MODULE = "app.workers.agent_orchestration_worker"

#: compose 里所有 profile 门控的服务 → 各自的 profile 名（**白名单**）。
#: 新增门控服务必须在此登记（运维手册/发版 runbook 同步）。
EXPECTED_PROFILED_SERVICES = {
    "agent-orchestration-worker": "agent-orchestration",
    "document-worker": "document",
    "parse-engine": "parse-engine",
}

#: 编排菜单的 code / path（与 seed 脚本的 ITEMS 一一对应）。
ORCHESTRATION_MENU_CODES = {"item.agentOrchestration", "item.agentTasks"}
ORCHESTRATION_MENU_PATHS = {"/agent-orchestrations", "/agent-tasks"}

#: 渲染 compose 时用的假环境变量。`docker/.env` 在仓库里被 gitignore，
#: 缺失会让 `docker compose config` 直接报错，所以这里自造一份。
DUMMY_ENV: dict[str, str] = {
    "POSTGRES_PASSWORD": "dummy",
    "NEO4J_PASSWORD": "dummy",
    "MINIO_ROOT_USER": "dummy",
    "MINIO_ROOT_PASSWORD": "dummy",
    "MYSQL_ROOT_PASSWORD": "dummy",
    "MYSQL_USER": "dummy",
    "MYSQL_PASSWORD": "dummy",
    # 敌意值：worker 必须用自己的 `environment` 把它盖成 true，
    # 否则「Worker 起来了但 flag 是 false ⇒ 静默不轮询」。
    "ENABLE_AGENT_ORCHESTRATION": "false",
}


# ----------------------------------------------------------------------
# Compose 文件解析（!override 容错）
# ----------------------------------------------------------------------
class _ComposeLoader(yaml.SafeLoader):
    """能读懂 Compose 专属 YAML 标签的 SafeLoader（overlay 里有 `!override`）。"""


def _unwrapUnknownTag(loader, suffix, node):
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    return loader.construct_scalar(node)


_ComposeLoader.add_multi_constructor("", _unwrapUnknownTag)


def _loadComposeFile(path: Path) -> dict:
    """读 compose 文件；文件不存在时抛 FileNotFoundError（测试 ERROR），不 skip。"""
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_ComposeLoader)


@pytest.fixture(scope="module")
def baseCompose() -> dict:
    return _loadComposeFile(BASE_COMPOSE)


@pytest.fixture(scope="module")
def centosOverlay() -> dict:
    return _loadComposeFile(CENTOS_COMPOSE)


def _profiledServices(compose: dict) -> dict:
    """返回带 profiles 键的服务（profile 门控的服务）。"""
    return {
        name: svc
        for name, svc in (compose.get("services") or {}).items()
        if isinstance(svc, dict) and "profiles" in svc
    }


# ----------------------------------------------------------------------
# 1. 纯 YAML 层面的部署契约
# ----------------------------------------------------------------------
def test_base_compose_defines_exactly_one_profiled_service(baseCompose):
    """每个 profile 门控的服务都**恰好挂一个** profile，且 profile 集合已知。

    ⚠️ 本断言 2026-12-12 更新过：原断言是「整个 compose 只允许有一个被
    profile 门控的服务（就是编排 Worker）」。此后**有意**新增了两个同样
    profile 门控的服务：
      - `document-worker`（`e047cd74` 建服务 + `f3b40053` 加 profile 门控，
        批 0 上传异步化）
      - `parse-engine`（`fa10adbd`，解析引擎 sidecar）
    ⇒ 「只有一个门控服务」已不成立。

    但原断言的**本意**（防运维启动命令含义漂移）仍然必须守住，改写成
    两条更强、也更贴本意的契约：
      1. 每个被门控的服务**只挂一个** profile（挂两个 ⇒ `--profile X` 的
         含义随另一条命令漂移）；
      2. 门控服务与 profile 名的对应关系是**已知白名单**（新增门控服务必须
         在此登记，否则运维手册与本仓漂移）。
    """
    profiled = _profiledServices(baseCompose)
    assert set(profiled) == set(EXPECTED_PROFILED_SERVICES), (
        f"带 profiles 的服务集合应为 {sorted(EXPECTED_PROFILED_SERVICES)}，"
        f"实际 {sorted(profiled)}"
    )
    for service, profile in EXPECTED_PROFILED_SERVICES.items():
        assert profiled[service]["profiles"] == [profile], (
            f"{service} 的 profiles 应恰好是 [{profile!r}]，"
            f"实际 {profiled[service]['profiles']}"
        )
    assert WORKER_PROFILE in profiled[WORKER_SERVICE]["profiles"]


def test_worker_command_runs_worker_module(baseCompose):
    worker = baseCompose["services"][WORKER_SERVICE]
    assert worker.get("command") == WORKER_COMMAND


def test_worker_enables_feature_flag(baseCompose):
    """Worker 必须显式打开 flag —— 否则容器起来了却不轮询（静默空转）。"""
    worker = baseCompose["services"][WORKER_SERVICE]
    env = worker.get("environment") or {}
    assert str(env.get("ENABLE_AGENT_ORCHESTRATION")).lower() == "true"


def test_worker_publishes_no_ports(baseCompose):
    """Worker 不对外提供服务，绝不能发布宿主端口。"""
    worker = baseCompose["services"][WORKER_SERVICE]
    assert "ports" not in worker, f"Worker 不得发布端口：{worker.get('ports')}"
    assert not worker.get("network_mode", "").startswith("host")


def test_worker_reuses_backend_build(baseCompose):
    """Worker 必须与 backend 同源构建（同一 Dockerfile + 同一 context）。"""
    services = baseCompose["services"]
    assert services[WORKER_SERVICE]["build"] == services["backend"]["build"]


def test_worker_matches_backend_service_conventions(baseCompose):
    """env_file / restart / extra_hosts / depends_on 与 backend 保持一致。

    依赖集合必须完全相同：少一个（如 neo4j）会随机启动失败，多一个会拖慢启动。
    """
    services = baseCompose["services"]
    worker = services[WORKER_SERVICE]
    backend = services["backend"]
    assert worker["env_file"] == backend["env_file"]
    assert worker["restart"] == backend["restart"]
    assert worker["extra_hosts"] == backend["extra_hosts"]
    assert set(worker["depends_on"]) == set(backend["depends_on"])


def test_backend_service_does_not_run_worker(baseCompose):
    """默认 backend 服务的命令里不得含 Worker 入口。

    禁止「API 顺手把 Worker 拉起来」：那会让 feature flag 关闭时也起进程。
    """
    backend = baseCompose["services"]["backend"]
    serialized = json.dumps(backend, ensure_ascii=False)
    assert WORKER_MODULE not in serialized
    assert "agent_orchestration_worker" not in serialized
    assert WORKER_SERVICE not in serialized


def test_no_service_auto_starts_worker(baseCompose):
    """没有任何服务（API / 前端 / 其他）通过 depends_on 拉起 Worker。"""
    services = baseCompose["services"]
    for name, svc in services.items():
        if name == WORKER_SERVICE:
            continue
        depends = svc.get("depends_on") or {}
        assert WORKER_SERVICE not in depends, f"{name} 依赖了 Worker"
        assert WORKER_MODULE not in json.dumps(svc, ensure_ascii=False)


def test_centos_overlay_does_not_redefine_worker(centosOverlay):
    """CentOS overlay 不重复定义 Worker —— 基础文件里的定义会被合并继承。

    重复定义会引入漂移风险（overlay 少写一个 profiles ⇒ 生产默认就起 Worker）。
    """
    assert WORKER_SERVICE not in (centosOverlay.get("services") or {})


# ----------------------------------------------------------------------
# 2. 有效形状：docker compose config 渲染后的结果
# ----------------------------------------------------------------------
def _dockerComposeAvailable() -> bool:
    if shutil.which("docker") is None:
        return False
    proc = subprocess.run(
        ["docker", "compose", "version"], capture_output=True, text=True, check=False
    )
    return proc.returncode == 0


@pytest.fixture(scope="module")
def composeWorkspace(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """把两个 compose 文件复制到临时目录，并造一份假的 .env。

    `docker/.env` 在仓库里被 gitignore，缺失时 `docker compose config` 直接失败；
    复制到临时目录可以避免测试读真实凭据（也避免打印 .env）。
    """
    workspace = tmp_path_factory.mktemp("compose")
    shutil.copyfile(BASE_COMPOSE, workspace / "docker-compose.yml")
    shutil.copyfile(CENTOS_COMPOSE, workspace / "docker-compose.centos.yml")
    (workspace / ".env").write_text(
        "\n".join(f"{key}={value}" for key, value in DUMMY_ENV.items()) + "\n",
        encoding="utf-8",
    )
    return workspace


def _renderComposeConfig(workspace: Path, *, profile: str | None = None,
                          withCentos: bool = False) -> dict:
    args = ["docker", "compose", "-f", str(workspace / "docker-compose.yml")]
    if withCentos:
        args += ["-f", str(workspace / "docker-compose.centos.yml")]
    if profile:
        args += ["--profile", profile]
    args += ["config", "--format", "json"]
    env = dict(os.environ)
    env.update(DUMMY_ENV)
    proc = subprocess.run(args, capture_output=True, text=True, env=env, check=False)
    assert proc.returncode == 0, (
        f"docker compose config 失败：{' '.join(args)}\n{proc.stderr or ''}"
    )
    return json.loads(proc.stdout)


@pytest.fixture(scope="module")
def defaultConfig(composeWorkspace: Path) -> dict:
    if not _dockerComposeAvailable():
        pytest.skip("docker compose 不可用，有效形状断言无法执行")
    return _renderComposeConfig(composeWorkspace)


@pytest.fixture(scope="module")
def profileConfig(composeWorkspace: Path) -> dict:
    if not _dockerComposeAvailable():
        pytest.skip("docker compose 不可用，有效形状断言无法执行")
    return _renderComposeConfig(composeWorkspace, profile=WORKER_PROFILE)


def test_default_config_excludes_worker_service(defaultConfig):
    """默认部署形状：Worker 不在生效服务集合里（profile 门控生效）。"""
    services = defaultConfig["services"]
    assert WORKER_SERVICE not in services, (
        f"默认 config 里出现了 Worker：{sorted(services)}"
    )


def test_profile_config_includes_worker_with_expected_shape(profileConfig):
    services = profileConfig["services"]
    assert WORKER_SERVICE in services, (
        f"--profile {WORKER_PROFILE} 后仍缺 Worker：{sorted(services)}"
    )
    worker = services[WORKER_SERVICE]
    assert worker.get("command") == WORKER_COMMAND
    assert str(worker["environment"]["ENABLE_AGENT_ORCHESTRATION"]).lower() == "true"
    assert worker.get("profiles") == [WORKER_PROFILE]
    assert worker["build"] == services["backend"]["build"]
    assert "ports" not in worker


def test_profile_config_keeps_backend_unchanged(profileConfig):
    """打开 profile 不得改变 backend 服务的形状（命令仍是镜像默认 CMD）。"""
    backend = profileConfig["services"]["backend"]
    assert not backend.get("command")
    assert WORKER_MODULE not in json.dumps(backend, ensure_ascii=False)


def test_profile_config_has_no_service_depending_on_worker(profileConfig):
    for name, svc in profileConfig["services"].items():
        if name == WORKER_SERVICE:
            continue
        assert WORKER_SERVICE not in (svc.get("depends_on") or {})
        assert WORKER_MODULE not in json.dumps(svc, ensure_ascii=False)


def test_centos_merged_config_keeps_worker_opt_in(composeWorkspace: Path):
    """CentOS 部署（base + overlay 合并）同样必须默认不起 Worker。"""
    if not _dockerComposeAvailable():
        pytest.skip("docker compose 不可用，有效形状断言无法执行")
    mergedDefault = _renderComposeConfig(composeWorkspace, withCentos=True)
    assert WORKER_SERVICE not in mergedDefault["services"]

    mergedProfile = _renderComposeConfig(
        composeWorkspace, profile=WORKER_PROFILE, withCentos=True
    )
    assert WORKER_SERVICE in mergedProfile["services"]
    worker = mergedProfile["services"][WORKER_SERVICE]
    assert worker.get("profiles") == [WORKER_PROFILE]
    assert "ports" not in worker
    assert worker["build"] == mergedProfile["services"]["backend"]["build"]


def test_default_compose_config_is_valid(defaultConfig):
    """**默认**（不带 `--profile`）config 必须能被 compose 正常渲染。

    这里用的是 `defaultConfig` 而不是 `profileConfig`：本用例校验的是
    **默认部署**的渲染结果，渲染失败时 fixture 会直接失败（不是 skip）。
    """
    if not _dockerComposeAvailable():
        pytest.skip("docker compose 不可用，有效形状断言无法执行")
    services = defaultConfig["services"]
    assert "backend" in services
    assert "frontend" in services
    # 默认渲染里不该有 Worker（profile 门控生效）；这条与
    # test_default_config_excludes_worker_service 互为「默认 vs 带 profile」对照。
    assert WORKER_SERVICE not in services, (
        f"默认 config 里出现了 Worker：{sorted(services)}"
    )


# ----------------------------------------------------------------------
# 3. 菜单种子脚本契约
# ----------------------------------------------------------------------
def _loadSeedModule() -> Any:
    """加载 seed 脚本模块。

    刻意用**包路径**导入（`scripts.seed_agent_orchestration_menu`），不用
    `importlib` 按文件路径加载：按路径加载会让同一份源码在 `sys.modules` 里
    出现两个身份（`seed_agent_orchestration_menu` 与
    `scripts.seed_agent_orchestration_menu`），集成测试 monkeypatch 的正是后者，
    两份模块互不可见 ⇒ monkeypatch 不生效（假绿/假红都可能）。
    """
    from scripts import seed_agent_orchestration_menu

    return seed_agent_orchestration_menu


def test_orchestration_seed_declares_exactly_two_items():
    """种子项的字段值必须与**菜单基线快照**一致（path / sort_order / label_key）。

    2026-12-16：编排入口在基线里挂在用户自定义分区「Agent 管理」下，
    文案/图标/排序取自菜单管理里的最终状态 ⇒ 这里锁定的是基线事实。
    """
    module = _loadSeedModule()
    items = {item["code"]: item for item in module.ITEMS}
    assert set(items) == ORCHESTRATION_MENU_CODES
    assert items["item.agentOrchestration"] == {
        "code": "item.agentOrchestration",
        "label_key": "通用 Agent 编排",
        "icon_code": "cluster",
        "sort_order": 383,
        "path": "/agent-orchestrations",
    }
    assert items["item.agentTasks"] == {
        "code": "item.agentTasks",
        "label_key": "Agent 任务",
        "icon_code": "cluster",
        "sort_order": 384,
        "path": "/agent-tasks",
    }


def test_orchestration_seed_targets_agent_management_section():
    """编排入口挂目标分组 group.app.agents（旧分区 agentmg 由迁移重挂）。"""
    module = _loadSeedModule()
    assert module.GROUP_CODE == "group.app.agents"
    assert module.SECTION_CODE == module.GROUP_CODE


def test_default_menu_seed_does_not_expose_orchestration_items():
    """默认 seed 不得包含编排菜单项 —— 否则新装库就提前暴露入口。

    这是「不提前上线」的第一道闸门：菜单行进了默认 ITEMS，就等于默认上线。
    （编排能力默认关闭 ⇒ 后端不注册路由 ⇒ 菜单入口必须由运维显式播种。）
    """
    module = _loadSeedModule()
    assert module.GROUP_CODE == "group.app.agents"
    from scripts import seed_menu_config as defaultSeed

    defaultCodes = {item["code"] for item in defaultSeed.ITEMS}
    defaultPaths = {item.get("path") for item in defaultSeed.ITEMS}
    assert defaultCodes.isdisjoint(ORCHESTRATION_MENU_CODES)
    assert defaultPaths.isdisjoint(ORCHESTRATION_MENU_PATHS)
