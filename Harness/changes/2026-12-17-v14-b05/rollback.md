# B05 · CI 性能归因与条件优化 —— rollback.md（V1.4）

包号 **B05**｜ 代码提交 `a358cc75` + `2d076d7a` + `815e2acb`
归档 `Harness/changes/2026-12-17-v14-b05/`

## 1. 本包改了什么（回退面）

| # | 文件 | 类型 | 回退动作 | 回退后影响 |
|---|---|---|---|---|
| 1 | `scripts/ci/analyze_three_rounds.py` | **新增** | `git rm` | 无运行时影响（**离线脚本，不在 CI 路径上**，不参与任何 job） |
| 2 | `backend/app/tests/unit/test_v14_b05_three_rounds.py` | **新增** | `git rm` | 无运行时影响（不在 CI 路径上） |
| 3 | `backend/app/utils/ci_surface.py` | 改（**加 1 条 pattern**） | 删掉那 1 条 | 只影响「CI 相关面」判定范围；**不影响任何判定逻辑**（清单只多不少 ⇒ 判定更严） |
| 4 | `.github/CODEOWNERS` | 改（**加 2 行**） | 删掉那 2 行 | 只影响授权面提示；**不影响任何判定逻辑** |

**零改动**（逐项核对，`git diff 55a8f2db..HEAD` 为空）：

- `.github/workflows/ci.yml` —— 分片算法、限额、超时、fail-fast、产物上传**全部未动**
- `backend/ci_phase_times.py`、`backend/app/utils/qa_perf_ops.py`、`scripts/ci/summarize_integration.py`
  （#237 已在 main 的采集链，**本包只读复用**）
- 业务代码、迁移（**零 alembic 变更**）、前端、配置

⇒ **回退本包不需要回退任何运行时行为**。

## 2. 回退验证

```bash
cd .worktrees/v14-b05
# 回退到基线，验证采集链与既有守卫仍全绿（本包不破坏既有语义）
git checkout 55a8f2db -- .
cd backend
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest \
  app/tests/unit/test_ci_integration_step.py \
  app/tests/unit/test_ci_perf_ops.py \
  app/tests/unit/test_ci_perf_summarize.py \
  app/tests/unit/test_ci_perf_workflow.py \
  app/tests/unit/test_ci_phase_times.py -q
```

**预期**：85 passed（= 本包新增前的既有基线，见 R-02 同批去掉本包文件后的条数）。
**回退后本包新增的 17 例自然消失**（文件被删），无残留引用
（本包未改动任何既有模块的接口 ⇒ 无 import 悬挂）。

## 3. 「失效时全局统一回退原算法」的约束

> 本节针对**将来**若要切换分片算法。**当前 B05 未切换**（`ci.yml` 零改动）。

### 3.1 现行算法（回退目标）

`.github/workflows/ci.yml` 的 integration 分片步骤：

```bash
find app/tests/integration -name 'test_*.py' -print0 | sort -z > "$list_file"
mapfile -d '' -t all_test_files < "$list_file"
shard_tests=()
for ((i=shard_index; i<${#all_test_files[@]}; i+=SHARD_COUNT)); do
  shard_tests+=("${all_test_files[$i]}")
done
```

⇒ **回退 = 恢复这段表达式**，**不是**手工改文件清单。

### 3.2 切换的前置条件（缺一即不切）

| # | 条件 | 判定方式 | 当前状态 |
|---|---|---|---|
| P-1 | **同环境三轮**：同一 CI 镜像 / 同一配额 / 同一并发度下重跑三轮，且三轮偏斜**均 ≤ 15%** | `analyze_three_rounds.py` 复算（**不人工看**） | ❌ 未做 |
| P-2 | **偏离源已判定为文件分布**（不是环境） | `evidence/static-vs-observed.csv` 的 argmax 逐轮一致 + 残差小 | ❌ **当前相反**（round1 argmax 不一致、残差 52.7%）⇒ **不切** |
| P-3 | **跨文件副作用已根治**：Milvus `qa_ci` 库惰性创建、Neo4j 残留 Class 节点等（换算法会移动 241/314 个文件的归属） | `ci.yml` 现有注释已把这条列为前置 | ❌ 未做 |
| P-4 | **清单校验通过**：文件并集不变 / 无重复 / 无空分片 / 分片数仍为 4 | 脚本自动判定（**不人工看 480 行**） | —— 待切换时执行 |

### 3.3 回退约束（**全局统一**，不是逐片回退）

| # | 约束 | 理由 |
|---|---|---|
| **1** | **全局统一**：四个分片**同时**切到新算法，**不允许**部分片切、部分片不切 | 部分切换 ⇒ 「文件↔分片」映射在轮次间**漂移** ⇒ 三轮对照与失败集合比对**全部失效**（失败集合对差的前提是「两次 run 跑的是同一批测试」） |
| **2** | **清单失效即回退**：新清单若与现行算法的文件集合不一致（丢文件 / 重复文件 / 空分片 / 分片数变化）⇒ **立即全局回退** | 半套清单比旧算法更糟：会**静默漏跑**用例 ⇒ 失败集合变小 ⇒ 门禁判「净新增 0」 |
| **3** | **回退路径唯一**：回退 = **改回** `ci.yml` 的分片表达式；**不是**手工改文件清单 | 手工清单不可复现、下一轮就漂移 |
| **4** | **回退判据可自动判定**：由 `analyze_three_rounds.py` 的并集 / 重复项 / 空分片检查产出**机器可读结论** | 人工核对 480 行清单不可靠 |
| **5** | **回退不动采集链**：T01/T02 采集与 `summarize_integration.py` **不随分片算法改动** ⇒ 回退只动**一处** | 减少回退面与误伤面 |
| **6** | **回退前后同口径可比**：回退后仍用同一套 `analyze_three_rounds.py` 复算 | 否则「回退是否真的变好」无法判定 |

### 3.4 当前状态

⇒ **不满足 P-1 / P-2 / P-3** ⇒ **本包不切换分片算法**，`ci.yml` 零改动。
⇒ 本约束随包归档，供**将来**评审切换时直接引用（避免「切了一半再回退」）。

## 4. 数据侧回退

| 项 | 说明 |
|---|---|
| 测试库 | `qa_metadata_test_v14b05` —— **专用可销毁**，回退时 `DROP DATABASE` 即可，不影响其他库 |
| 归档产物 | `Harness/changes/2026-12-17-v14-b05/` —— 只读归档，**无回退需求**（它是交付物） |
| 上游产物 | `Harness/changes/2026-12-17-v13-three-round-g1/` —— **本包只读**，未改动 |
| Actions artifact | `qa-perf-integration-50034312600-3-*` —— **14 天后过期**；本包已把关键数字落成 CSV 归档 |
| 生产 | **未部署任何东西** ⇒ 无生产回退面 |
