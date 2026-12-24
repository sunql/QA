# B05 · CI性能归因与条件优化

QA-System　｜　Harness V1.4　｜　W1–3　｜　B03 性能 T03–T06

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　T01/T02 计时、上传与汇总脚本已合入 #237。#238 报告三轮偏斜 16.1%、59.1%、48.1%，需据原始产物复核统计区间及调用总量。不要重复开发采集。

**协作与依赖**　复用 #749 三轮现有产物，B05 独占性能脚本及分片策略，交 B03 定版。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [scripts/ci/summarize_integration.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/scripts/ci/summarize_integration.py)
- [.github/workflows/ci.yml](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/.github/workflows/ci.yml)
- [.github/ci-core-test-set.json](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/.github/ci-core-test-set.json)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'summarize_integration|phase_times|perf_ops' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **B05.01**　T03 核对 #749 三轮同 SHA、四分片、文件清单、节点、依赖调用量和计时口径。缺少某轮先查归档，无法获取则列缺口，不默认开三轮新作业
- [ ] **B05.02**　生成文件、用例、分片、归因四报表。分开 pytest 时间、作业墙钟和排队。追踪 Wiki 批量操作、PG 初始化、Neo4j、Milvus 真实等待与故障注入。核对旧报表偏斜差异
- [ ] **B05.03**　T04 仅优化可复现的重复开销。用相同清单单变量比较，保留真实持久化、隔离、失败注入和超时保护；未定位则只交报告
- [ ] **B05.04**　T05 仅调用总量稳定、连续三轮偏斜均超过 15% 时离线模拟。按文件三轮耗时中位数降序放入最轻分片，路径和分片号稳定打破平局。新文件用同类中位数，保留片内旧顺序和隔离约束。实际切换另评审
- [ ] **B05.05**　T06 校验文件并集、重复项、收集节点、跳过、失败退出码、取消上传及回退。独立评审前保持现行分片

### 可复核的性能输入

[Actions #749](https://github.com/sunql/QA/actions/runs/50034312600) 各次执行单独存放为 attempt-1 至 attempt-3。准备完毕后在根目录执行以下命令，PERF_ROOT 指向脱敏原始目录，OUT 指向新的空输出目录。

```bash
set -eu
: "${PERF_ROOT:?设置三轮输入目录}" "${OUT:?设置空输出目录}"
for i in 1 2 3; do test -d "$PERF_ROOT/attempt-$i"; done
python3 scripts/ci/summarize_integration.py --out "$OUT" "$PERF_ROOT"/attempt-{1,2,3}
```

比较 P50、P95、最大值、依赖调用数量和分片偏斜。按各轮文件、阶段、依赖拆解，嵌套时间不重复相加。不能以单次最慢用例或配置注释认定限流根因。


## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| B05-C01 | 任一轮缺片、不同 SHA 或调用量变化 | 暂不切分，列出缺件 |
| B05-C02 | 最慢分片除以平均值减一 | 三轮分别计算，作业时间与 pytest 时间不混用 |
| B05-C03 | 仅调分片 | 目标偏斜 ≤15%、最慢分片中位耗时降 ≥10%，模拟不计实测 |
| B05-C04 | 公共夹具优化 | 总执行器时间降 ≥15%，最慢分片不退化，采集开销 ≤3% |
| B05-C05 | 回退模拟 | 测试全集、核心节点和失败语义不变 |

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_b05_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_ci_integration_step.py app/tests/unit/test_ci_perf_ops.py app/tests/unit/test_ci_perf_summarize.py app/tests/unit/test_ci_perf_workflow.py app/tests/unit/test_ci_phase_times.py)
  for x in app/tests/{integration,unit}/test_v14_b05*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　file-times.csv、slow-tests.csv、shards.csv、findings.md、分片模拟差异与对照记录 → B03/D07。

**回退验证**　撤回优化策略并恢复原始排序取模，保留 T01/T02 和基线产物。

在 Harness/changes/实际日期-v14-b05/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
