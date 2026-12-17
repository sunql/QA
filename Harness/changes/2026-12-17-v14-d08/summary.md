# 变更：v14-d08 · 工具停用与目录状态

- **日期**：2026-12-17
- **作者**：Claude（GLM-5.3-Flash · phase3-reconciler 会话）
- **Phase**：V1.4 前四周 · D 线 · 工作包 **D08**（FIX-04 · V5/V9）
- **状态**：**in-review**（代码提交 `ff8ec459`，基于 main `712dc73a`；未 push、未开 PR；待负责人验收）
- **迁移版本**：**无**（零 DDL / 零新表 / 零新列；迁移号 0219 未占用）
- **环境**：`v14-d08`（隔离 PG `qa_metadata_test_v14d08@5433`、Neo4j 7688、Milvus `qa_v14d08`；未连业务源；未部署生产；样本只读）
- **任务书**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D08_工具停用与目录状态_Harness_V1.4.md`

## 1. 需求

FIX-04（V5 工具变更后同步刷新注册表 / V9 执行前核验当前有效性）+ 总控「工具调用和模型计量用 A02 同一执行号」；目录 runnable 判据统一（Agent 状态 + 工具状态）；三层停用有效性（同进程 / 不同副本 / 恢复启用），停用后新请求实际执行次数为零。

## 2. 结论（逐项）

| 判定 | 结论 |
|---|---|
| **能否交接** | **能**。代码 + 测试 + 档案齐；D05 复用夹具已写成文件（`v14_d08_tool_state_support.py`，附使用约束）；P1-06 执行约束已成文（`execution-policy.md`）；D10 同步件已出（`d10-sync.md`） |
| **能否通过验收** | **能（本轮四项 PASS）**。D08-C01/C02/C03/C04 逐用例实跑 rc=0；RED 基线证据在案（层2 `DID NOT RAISE`、目录 runnable 误报）。保留项：真实多副本部署验证 BLOCKED-下游（需部署环境，复跑条件已写明） |
| **是否可启用** | **受限可启用**。修复面为「新请求停用有效性 + 目录判据 + 证据」—— 无行为放宽，全部 fail-closed；`AgentRunRead` 新增可空字段为增量契约。**不代签生产启用**：启用判定按总控须由发布负责人在 G1/G2 通过后另行授权 |

## 3. 复用 / 改动 / 实测

**复用（未改动）**：`agent_tool_config_service.py`（写路径 + outbox + 乐观锁原样）；编排 executor 的执行前核验口径（runtime 对齐它）；A02 统一执行上下文（`currentOrNewExecution`）。

**改动（12 文件，+669/-20）**：
- `backend/app/services/agent_runtime_service.py` — `_resolveTool` 执行前核验（V9）；`_recordToolInvocationEvidence`（FIX-04）
- `backend/app/services/agent_tool_config_registry.py` — `reload_one` 加 `populate_existing=True`
- `backend/app/api/v1/agent_tools.py` — 提交成功后精确 invalidate（V5）
- `backend/app/services/agent_catalog.py` — runnable = ACTIVE 且 enabled（D08.03）
- `backend/app/services/agent_tool_types.py` / `agent_tools.py` / `domain/schemas.py` — `AgentTool.version` / 装配快照 / `AgentRunRead.toolVersion`
- 测试：新增矩阵 9 用例 + 目录 4 用例 + 共享夹具；`test_agent_runtime_service.py` 单测按新 spec 更新（5 处 registry stub + TestResolveToolAsync）；`test_agent_runtime_api.py` 旧形状守卫 +toolVersion

**实测**：起始套件 135→147 passed；相邻 102 passed；ACL/binding/scheduler 46 passed；逐验收用例 rc=0（verification.md §4）；ruff 相对基线零新增；`git diff --check` 干净。

## 4. 复现矩阵（三层停用有效性，修复后）

| 层 | 结论 |
|---|---|
| 直接路径 | ✅ 有效（既有守卫保持） |
| 缓存命中路径 | ✅ 有效（执行前核验；RED 时为穿透缺陷） |
| 跨进程 | ✅ 有效（执行前核验 + populate_existing 防 identity map 旧值；RED 时为穿透缺陷） |

## 5. 阻塞与下一动作

| 项 | 状态 | 下一动作 |
|---|---|---|
| 真实多副本部署验证 | BLOCKED-下游（本包不部署） | 部署环境就绪后按 verification.md §5 复跑命令执行 |
| `agentToRead.runnable` 未核工具 enabled | 判据差异（边界外） | 建议 D02/D10 或 V1.5 处理（execution-policy.md §4） |
| 生产停用窗口历史执行量 | unknown | 不读生产；如需口径走 D07 汇总 |
| 交接给 D05 | 就绪 | `v14_d08_tool_state_support.py` + execution-policy.md §6 约束 |
| 交接给 P1-06 | 就绪 | `execution-policy.md` §1/§2/§5 |
| 交接给 D10 | 就绪 | `d10-sync.md`（V29/V33） |

## 6. 归档物

`Harness/changes/2026-12-17-v14-d08/`：baseline.md · tasks.md · design.md · verification.md · rollback.md · summary.md · tool-state.csv（→D05/D07）· cache-replay.jsonl（→D05/D07）· execution-policy.md（→D05/D07/P1-06）· d10-sync.md（→D10）
