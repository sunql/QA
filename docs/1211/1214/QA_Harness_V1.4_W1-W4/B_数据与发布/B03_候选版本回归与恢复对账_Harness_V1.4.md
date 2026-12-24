# B03 · 候选版本回归与恢复对账

QA-System　｜　Harness V1.4　｜　W3–4　｜　P0-06

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #231 恢复对账 57/57、负例、三轮脚本，复用 #238 的候选记录。独立差异门禁与九项常规作业分列。

**协作与依赖**　B05 提供稳定测试集，D07 指定候选 SHA。先查 #238 的归档和 #749 各 attempt，旧结果不得套给新提交。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [.github/workflows/ci.yml](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/.github/workflows/ci.yml)
- [.github/scripts/check_core_test_set.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/.github/scripts/check_core_test_set.py)
- [backend/app/tests/unit/test_ci_check_core_test_set_absolute.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/tests/unit/test_ci_check_core_test_set_absolute.py)
- [.github/ci-core-test-set.json](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/.github/ci-core-test-set.json)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'check_core_test_set|three_round|failure-set-diff' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **B03.01**　登记候选、迁移 head、核心节点与完整测试清单哈希。比对 PR 及主干，识别候选之后的变更
- [ ] **B03.02**　从隔离备份恢复到独立库，核表数、内容、归属、证据、索引指针和真实查询。只在快照副本复核负例，原数据不动
- [ ] **B03.03**　核对同一候选三轮的 run、attempt、SHA、结束状态、全测试集合、失败和跳过。等价证据复用，候选变化再重跑。无 CI 操作权限给出复跑命令并继续本地验证
- [ ] **B03.04**　按实际 job 列出独立门禁输入、失败集合和裁决来源。将冻结版对账与性能诊断分开，由 D07 汇总



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| B03-C01 | 三轮相同 SHA 且完整结束 | 核对核心节点零丢失，取消和不完整轮不计 |
| B03-C02 | 删证据或移除测试节点的隔离负例 | 检查识别差异 |
| B03-C03 | 恢复后权限、历史引用和向量读回 | 均对账 |
| B03-C04 | 常规成功但独立门禁失败 | 单列未决，禁止代签 |

**原包回归边界**　三轮同 SHA、核心失败0且无静默丢失，常规失败与独立门禁分别披露。恢复库与备份校验一致，旧版迁移成功不能替代恢复。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_b03_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_ci_check_core_test_set_absolute.py app/tests/integration/test_ontology_api.py app/tests/unit/test_pytest_timeout_behaviour.py app/tests/unit/test_three_round_regression_script.py)
  for x in app/tests/{integration,unit}/test_v14_b03*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　runs.csv、gate-diff.md、restore-check.csv、候选清单与核心节点核对 → D07。

**回退验证**　取消候选放行，恢复上个可用配置。恢复演练只操作独立目标库。

在 Harness/changes/实际日期-v14-b03/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
