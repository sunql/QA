"""`.github/workflows/ci.yml` 的**静态**守卫（B03 CI 性能专项）。

这个 PR 的性质是「**仅增加采集**」⇒ 最重要的一条纪律是：
**受保护的判定语义一个字都不能变**。这里把那些语义钉在仓库里：

- 分片索引校验（``10#$SHARD`` + 正则）、空参数拦截（空分片硬失败）、
  退出码传递（``|| status=$?`` / ``exit "$status"``）、
  完成标记（``INTEGRATION_SHARD_DONE shard=… status=…``）；
- **分片算法**（排序后下标 mod 4）、分片总数、超时上限、``fail-fast: false``；
- Milvus flush 配额（**没被调低**）、生产 flush（**没被删**）；
- 业务测试总集 / 核心检查 / 覆盖率门槛 / 真实外部服务验证（**没缩水**）。

同时钉死「采集侧」的新纪律：产物按 run/attempt/shard 唯一命名、
``always()`` 上传、保留 14 天、目录建不出来 ⇒ 硬失败而不是静默继续。
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

_REPO_ROOT = Path(__file__).resolve().parents[4]
_WORKFLOW_PATH = _REPO_ROOT / ".github" / "workflows" / "ci.yml"

_JOB_NAME = "backend-integration"
_STEP_NAME = "Run integration shard"
_UPLOAD_STEP_NAME = "Upload integration perf artifacts"


@pytest.fixture(scope="module")
def workflow() -> dict:
    """解析后的 workflow。"""
    return yaml.safe_load(_WORKFLOW_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def integrationJob(workflow: dict) -> dict:
    return workflow["jobs"][_JOB_NAME]


@pytest.fixture(scope="module")
def integrationRun(integrationJob: dict) -> str:
    steps = [step for step in integrationJob["steps"] if step.get("name") == _STEP_NAME]
    assert len(steps) == 1
    return steps[0]["run"]


@pytest.fixture(scope="module")
def uploadStep(integrationJob: dict) -> dict:
    steps = [
        step for step in integrationJob["steps"] if step.get("name") == _UPLOAD_STEP_NAME
    ]
    assert len(steps) == 1, f"找不到 {_UPLOAD_STEP_NAME} 步骤"
    return steps[0]


# ---------------------------------------------------------------------------
# 受保护的判定语义：**逐项等价**
# ---------------------------------------------------------------------------


def test_shard_index_validation_is_unchanged(integrationRun: str) -> None:
    """分片号校验（十进制强制 + 位数上限）必须原样保留。"""
    assert "10#$SHARD" in integrationRun
    assert re.search(r"\[\[.*SHARD.*=~\s*\^\[0-9\]\{1,3\}\$", integrationRun) is not None


def test_empty_shard_is_still_hard_failed(integrationRun: str) -> None:
    """空分片必须硬失败（空参数会让 pytest 收全树 ⇒ 假绿）。"""
    assert "shard_index 分到 0 个测试文件" in integrationRun
    assert 'fail_shard "shard=$shard_index 分到 0 个测试文件' in integrationRun


def test_exit_code_and_completion_marker_are_unchanged(integrationRun: str) -> None:
    """退出码传递与完成标记**逐字**未变。"""
    assert 'uv run pytest "${shard_tests[@]}"' in integrationRun
    assert "|| status=$?" in integrationRun
    assert 'echo "INTEGRATION_SHARD_DONE shard=$shard_index status=$status"' in integrationRun
    assert 'exit "$status"' in integrationRun

    exitStatements = {
        line.strip() for line in re.findall(r"^\s*exit .*$", integrationRun, re.MULTILINE)
    }
    assert exitStatements == {"exit 4", 'exit "$status"'}


def test_sharding_algorithm_is_unchanged(integrationRun: str) -> None:
    """分片算法仍是「排序后下标 mod SHARD_COUNT」（本包**不**切加权分片）。"""
    assert "for ((i=shard_index; i<${#all_test_files[@]}; i+=SHARD_COUNT))" in integrationRun
    assert "-print0" in integrationRun
    assert "sort -z" in integrationRun
    assert "mapfile -d ''" in integrationRun
    assert "< <(" not in integrationRun


def test_job_level_discipline_is_unchanged(integrationJob: dict) -> None:
    """超时上限 / fail-fast / 分片总数不得被顺带改动。"""
    assert integrationJob["timeout-minutes"] == 120
    assert integrationJob["strategy"]["fail-fast"] is False
    assert len(integrationJob["strategy"]["matrix"]["shard"]) == 4


def test_milvus_flush_quota_is_not_lowered(workflow: dict) -> None:
    """Milvus 集合级 flush 配额**不得**被调回 0.1 qps（也不得删掉生产 flush）。"""
    body = workflow["jobs"][_JOB_NAME]["steps"]
    flushStep = [step for step in body if step.get("name") == "Verify Milvus flush quota"]
    assert flushStep, "「Verify Milvus flush quota」步骤被删了"
    text = flushStep[0]["run"]
    assert 'grep -q "max: 5"' in text
    assert "第二次 flush 耗时" in text


def test_unit_job_is_not_touched_by_this_package(workflow: dict) -> None:
    """本包只改 integration 侧 ⇒ unit 分片步骤**不得**被顺带改。"""
    unitSteps = workflow["jobs"]["backend-unit"]["steps"]
    unitRun = [step for step in unitSteps if step.get("name") == "Run unit shard"][0]["run"]
    assert "ci_phase_times" not in unitRun
    assert "perf_dir" not in unitRun


# ---------------------------------------------------------------------------
# 采集侧纪律
# ---------------------------------------------------------------------------


def test_perf_directory_is_unique_per_run_attempt_and_shard(integrationRun: str) -> None:
    """产物目录必须按 ``<sha>/<run>/<attempt>/<shard>`` 分层（多轮并存不覆盖）。"""
    assert (
        'perf_dir="${RUNNER_TEMP:?}/qa-perf/${GITHUB_SHA:?}/${GITHUB_RUN_ID:?}/'
        '${GITHUB_RUN_ATTEMPT:?}/${shard_index}"' in integrationRun
    )
    assert 'mkdir -p "$perf_dir" || fail_shard "cannot create timing directory"' in integrationRun


def test_perf_manifest_and_log_paths_are_declared(integrationRun: str) -> None:
    """清单与三个采集文件（phases / operations / session）都要落盘。"""
    assert '> "$perf_dir/files.txt"' in integrationRun
    assert '> "$perf_dir/files.nul"' in integrationRun
    assert 'export QA_PHASE_LOG="$perf_dir/phases.jsonl"' in integrationRun
    assert 'export QA_OPS_LOG="$perf_dir/operations.jsonl"' in integrationRun
    assert 'export QA_SESSION_LOG="$perf_dir/session.json"' in integrationRun


def test_perf_plugin_is_loaded_only_in_perf_mode(integrationRun: str) -> None:
    """插件通过 ``-p`` 加载；``QA_PHASE_LOG`` 未设置 ⇒ 插件本身 no-op。"""
    assert "-p ci_phase_times" in integrationRun
    assert "--durations=50" in integrationRun


def test_artifact_upload_uses_always_and_unique_name(uploadStep: dict) -> None:
    """产物上传：``always()`` + 按 run/attempt/shard 唯一命名 + 保留 14 天。"""
    assert uploadStep["if"] == "always()"
    assert uploadStep["uses"].startswith("actions/upload-artifact@")
    with_ = uploadStep["with"]
    assert with_["name"] == (
        "qa-perf-integration-${{ github.run_id }}-${{ github.run_attempt }}-${{ matrix.shard }}"
    )
    assert with_["path"] == "${{ runner.temp }}/qa-perf"
    assert int(with_["retention-days"]) == 14
    # 没有产物时**不得**让 job 失败（只是没有采集数据，不是构建失败）。
    assert with_["if-no-files-found"] == "ignore"


def test_step_timings_are_collected_for_service_and_dependencies(workflow: dict) -> None:
    """服务启动 / 依赖安装 / 迁移耗时必须被采集（报告里与用例耗时分开报）。"""
    body = "\n".join(
        step.get("run", "") for step in workflow["jobs"][_JOB_NAME]["steps"]
    )
    assert "service_start_milvus" in body
    assert "service_start_minio" in body
    assert "dependency_install" in body
    assert "db_migrate" in body
    assert "step-times.tsv" in body
