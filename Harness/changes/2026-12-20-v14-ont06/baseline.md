# ONT-06 · 基线（baseline）

- **日期**：2026-12-20
- **分支**：`feat/v14-ont-06`
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-ont06`
- **实际 HEAD**：`e8a82983`（`test(p0-06): 第四次重算 CI 基线（本批 9 个新增 integration 文件 + 6 个 unit 文件；核心节点 0 轮转）`）
  - 任务书写基线 `e7e1eeb0` 更早；按任务书「核对实际 HEAD」以当前 HEAD 为准。
- **任务书**：`docs/1211/1214/QA_Batch7_Harness_V1.4/ONT-06_采购只读演示与运营验证_Harness_V1.4.md`
- **关联计划**：`docs/1211/1214/QA_Development_Plan_V1.4.md` §1（V1.4 范围）、§6（第七批衔接）
- **迁移版本**：head `0219`（本包**不新增迁移**）

## 1. 已合入 main 的复用面

| 面 | 现成实现 / 证据 | 本包复用判断 |
|---|---|---|
| 采购 Copilot 入口 / 会话 | `api/v1/procurement_copilot.py`、`services/procurement_copilot.py`、`services/procurement_copilot_conversation.py`、`test_procurement_copilot_api.py` | **复用**（不新建入口/看板） |
| 待到货统计/明细 | `api/v1/procurement_analytics.py`、`services/pending_delivery_query.py`、`test_pending_delivery_summary_api.py` | **复用**（同口径 SQL builder + 明细端点） |
| 催货单（隔离检查对象） | `api/v1/procurement_chase.py`、`services/procurement_chase_service.py` | **只作为只读检查对象**；不调用真实写操作 |
| 数据权限 | P0-01（`data_access_guard` / `data_permission_asset_service` / `data_permission_object_scope`）、D01 角色快照、D02 目录/写闸门、D03 生效绑定 | **复用**；三身份用既有资产授权 + 行谓词表达 |
| 语义发布 / 本体治理 | ONT-03（#255）、D03（#262）、A03（#261）、A01/A02 | **复用证据**；正式联调等 P1-08/P1-09/G1/G2 |
| 文档 / 引用 / 定位 | A03（`document_evidence` / 证据信封 / 出口引用块 / 锚点定位符） | **复用**；新 PDF / Excel 版本与联验受 P1-08/文档管线前置影响 |

## 2. 上游状态（开工时，按任务书「前置与顺序」核对）

| 依赖 | 状态 | 来源 |
|---|---|---|
| P1-08 采购只读应用 | **未开工**（任务书/主仓库无交付） | 正式 T02～T05 联验**真实阻塞** |
| ONT-04 对象实例与指标知识 | **并行未合入**（另一 worktree `v14-ont04`） | 不依赖；本包不引用其分支代码 |
| P1-09 评分与治理确认 | 正式批准题 = 0 | T07 **真实阻塞**（不代签、不擅自发布） |
| G1 / G2 签署 | 未签署 | 不替代签署；不把模拟结果计入 G3 |
| 生产环境 | 只读 / 不得生产变更 | 生产数字 **unknown**，不写 0 |

## 3. 起始回归（开工时）

命令：串行锁 `/tmp/qa_pytest_lock.py`，环境：

```bash
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14ont06"
TEST_NEO4J_URI="bolt://localhost:7688"
MILVUS_TEST_DB_NAME="qa_v14ont06"
MILVUS_URI="http://127.0.0.1:19531"   # 不需要真实 Milvus ⇒ 死端口（避免触碰共享实例）
```

套件（任务书 §5 起始回归）：

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_procurement_copilot_service.py \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/unit/test_p103_v13_a03_locator.py \
  app/tests/unit/test_v13_a02_execution_context.py
```

结果：**82 passed in 52.16s**，退出码 **0**（日志 `/tmp/ont06_baseline.log`）。

## 4. 复用 vs 新增（原则）

- 已有等价实现 / 有效证据：**直接复用**（不复制查询/检索/评分/权限引擎）；
- 证据不足：先用真实 PG + 完整 API 复验；
- 覆盖不足：**仅补测试**（优先扩展已有文件；新增统一 `test_v14_ont06_*.py`）；
- 已复现功能缺口：才做**最小修改**，逐项留存失败/修复/回归/恢复记录。
- 本包**不修改任何原始素材**；不部署生产、不外发/不实际催交、不 ERP 写回、不代签、不 push/不合并。
