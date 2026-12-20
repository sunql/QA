# ONT-06 · 验证记录（verification）

- **日期**：2026-12-20
- **分支 / HEAD**：`feat/v14-ont-06` / 基线 `e8a82983`
- **测试库（专用可销毁）**：`postgresql+asyncpg://qa_user:...@localhost:5434/qa_metadata_test_v14ont06`
- **Neo4j**：`bolt://localhost:7688`（测试实例；**未连 7687**）
- **Milvus**：`MILVUS_TEST_DB_NAME=qa_v14ont06`；`MILVUS_URI=http://127.0.0.1:19531`（**死端口**，本包未使用真实 Milvus，避免触碰共享实例）
- **串行执行**：所有 pytest 命令经 `python3 /tmp/qa_pytest_lock.py ...`（同机多条线共用 PG）
- **生产**：未部署、未连生产、未改生产任何行；生产数字 **unknown**（不写 0）

## 1. 起始回归（改动前，任务书 §5）

命令与套件（日志 `/tmp/ont06_baseline.log`）：

```bash
cd backend
TEST_DATABASE_URL=...5434/qa_metadata_test_v14ont06 \
TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_TEST_DB_NAME=qa_v14ont06 \
MILVUS_URI=http://127.0.0.1:19531 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_procurement_copilot_service.py \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/unit/test_p103_v13_a03_locator.py \
  app/tests/unit/test_v13_a02_execution_context.py
```

结果：**82 passed in 52.16s**，退出码 **0**。

## 2. 本包新增套件（真实 PG + 完整 API 链路 + 真实数据库对象）

```bash
cd backend
V14_ONT06_EVIDENCE_DIR="$PWD/../Harness/changes/2026-12-20-v14-ont06/evidence" \
TEST_DATABASE_URL=...5434/qa_metadata_test_v14ont06 \
TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_TEST_DB_NAME=qa_v14ont06 \
MILVUS_URI=http://127.0.0.1:19531 \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/unit/test_v14_ont06_fixture_truth.py \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_ont06_readonly.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py
```

结果：**14 passed in 15.05s**，退出码 **0**（日志 `/tmp/ont06_full.log`；证据已落盘 `evidence/`）。

| 套件 | 用例数 | 结果 |
|---|---:|---|
| `unit/test_v14_ont06_fixture_truth.py` | 6 | passed |
| `integration/test_v14_ont06_fixture_scope.py` | 3 | passed |
| `integration/test_v14_ont06_readonly.py` | 2 | passed |
| `integration/test_v14_ont06_cache_revocation.py` | 3 | passed |

## 3. 最终起始回归（任务书 §5 命令：旧 4 套件 + 新增 `test_v14_ont06*`）

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest --collect-only -q \
  app/tests/unit/test_procurement_copilot_service.py \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/unit/test_p103_v13_a03_locator.py \
  app/tests/unit/test_v13_a02_execution_context.py \
  app/tests/unit/test_v14_ont06_fixture_truth.py \
  app/tests/integration/test_v14_ont06_fixture_scope.py \
  app/tests/integration/test_v14_ont06_readonly.py \
  app/tests/integration/test_v14_ont06_cache_revocation.py
# 再跑同一集合（-vv -p no:randomly）
```

结果：**96 collected**（`/tmp/ont06_collect.log`，`COLLECT_EXIT:0`）→ **96 passed in 55.13s**，退出码 **0**（`/tmp/ont06_regression.log`）。

## 4. 受影响旧套件回归（另跑）

见 `/tmp/ont06_affected.log`（命令与结果在 §8.2）：
`test_pending_delivery_summary_api.py` / `test_pending_delivery_contract.py` /
`test_procurement_copilot_api.py` / `test_copilot_reuse_data_stamp.py` /
`test_procurement_copilot_conversation.py` / `test_term_dictionary_write_gate.py` /
`test_governance_write_route_auth.py`。

## 5. 前端（按锁文件准备依赖；复用既有节点）

- 测试目录确认：Vitest `frontend/src/pages/__tests__/`、`frontend/src/tests/`；
  Playwright `frontend/e2e/`。
- 依赖：`npm ci --prefer-offline --no-audit --no-fund` ⇒ **exit 0**（`/tmp/ont06_npm_ci.log`）。
- 复用既有节点（P1-08 未交付 ⇒ 不新增 `ont_06.spec.ts` 假入口）：

```bash
cd frontend
npm run test -- src/pages/__tests__/ProcurementCopilotPage.test.tsx \
  src/tests/ProcurementPendingDeliveryPage.test.tsx
```

结果：**2 files / 37 tests passed**，退出码 **0**（`/tmp/ont06_frontend.log`）。

```bash
npm run build
```

结果：**built in 4.07s**，退出码 **0**（`/tmp/ont06_frontend_build.log`）。

- 脱敏截图：**未执行（阻塞）** —— P1-08 采购只读应用未交付，无演示页面可截；
  不伪造截图（清单见 `demo-script.md` §6）。真浏览器/Playwright E2E 未跑。

## 6. 替身与依赖版本（边界）

| 依赖 | 处理 | 说明 |
|---|---|---|
| 业务源（生产 Oracle THBI） | **本地 PG 独立 schema `thbi` 替身**（`LocalThbiAdapter`） | 生产 Oracle 不可达且测试禁止真实 Oracle 连接；先过真实 `assertTablesAllowed`，Oracle 片段确定性翻译后在真实 PG 只读事务执行。**只替换连接/方言**，不替换数据层/权限引擎。 |
| LLM | 未调用（T06 只创建编排 run，不跑 Worker/模型） | 无外发网络；T06 探针拦截非 `http://test` 主机 |
| Milvus | 死端口 `127.0.0.1:19531` | 本包未使用向量检索；避免触碰共享 Milvus |
| Neo4j | 测试实例 `bolt://localhost:7688` | 集成 conftest 隔离；未连生产 7687 |
| PG | 真实 PostgreSQL（专用库） | Alembic `upgrade head`（head `0219`）；每用例 TRUNCATE |

## 7. 验收矩阵逐行绑定（C01–C12）

| 编号 | 绑定测试节点 | 实际结果 | 结论 |
|---|---|---|---|
| C01 | `test_v14_ont06_fixture_scope.py::test_c01_three_identities_directory_and_direct_links`、`::test_c01_none_identity_has_no_data_entry` | 目录/直链/能力位/功能可用性/数据入口按权；none 无标题/数量/明细 | **PASS（可执行部分）**；实例数据 API 属 ONT-04 未合入 |
| C02 | 复用 `test_v14_ont03_governance.py`（语义发布草稿/基线/回滚） | 未在本环境重跑采购同题联验 | **阻塞**（P1-08 未交付） |
| C03 | `test_v14_ont06_fixture_scope.py::test_t01_fixture_truth_and_identity_reconciliation` | A 实测 3 行 80（真值 2 行 60）；D4 未单列 | **FAIL（绑定缺口登记）**；A+甲=1 行 30 一致 |
| C04 | 同上（A+B 分支） | A+B 实测 4 行 70（真值 3 行 140） | **FAIL（缺口）**；追问/切换 UI 阻塞 |
| C05 | 复用 A03 证据 + `fixtures/fixture-versions.json` | 素材/定位已备；未做文档解析/引用联调 | **阻塞**（P1-08/文档管线） |
| C06 | 复用 A03/D05 证据 | 未接采购问答链路 | **阻塞** |
| C07 | `test_v14_ont06_cache_revocation.py::test_t05_revoke_b_recomputes_new_query_but_history_leaks_gap` | 新查询按 A 重算 PASS；历史仍返回旧 B/140（缺口）；复制/导出 404 | **部分 + 缺口登记** |
| C08 | `test_v14_ont06_readonly.py::test_c08_write_induction_and_revoked_legacy_links_are_zero_write` | probe=[], outbound=[]；业务/队列/权限 delta=0；旧入口 403 | **PASS（可执行部分）** |
| C09 | `test_v14_ont06_readonly.py::test_c09_timeout_retry_and_stream_matches_nonstream` | 超时仅 copilot_error(timeout)；run 保持 QUEUED；重试零副作用；流式=非流式答案 | **PASS（可执行部分）** |
| C10 | `test_v14_ont06_cache_revocation.py::test_t04_same_day_receipt_change_is_not_seen_by_cache_gap` | 补收后未清缓存仍 30；清缓存 D1 0；复原 30 | **FAIL（缓存缺口登记）**；另受 C03 绑定缺口 |
| C11 | 无自动化（治理前置未交付） | 缺口单 + 失败样本已交 | **阻塞**（P1-09 approved=0；无术语候选流程） |
| C12 | 复用 ONT-03 回滚证据 + `recovery-record.md` | 无新入口可关闭；原只读入口回归通过；生产未触碰 | **阻塞（正式）** |

## 8. 最终回归结果

### 8.1 任务书 §5 起始回归（最终，含本包新增）

- `--collect-only -q`：**96 tests collected in 0.37s**，退出码 **0**（`/tmp/ont06_collect.log`）
- 运行：**96 passed in 55.13s**，退出码 **0**（`/tmp/ont06_regression.log`）
  - 旧 4 套件（82）+ 本包新增 4 文件（14）= 96；无 skip / xfail。

### 8.2 受影响旧套件（另跑）

命令（日志 `/tmp/ont06_affected.log`）：

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_pending_delivery_contract.py \
  app/tests/unit/test_procurement_copilot_conversation.py \
  app/tests/integration/test_pending_delivery_summary_api.py \
  app/tests/integration/test_procurement_copilot_api.py \
  app/tests/integration/test_copilot_reuse_data_stamp.py \
  app/tests/integration/test_term_dictionary_write_gate.py \
  app/tests/integration/test_governance_write_route_auth.py
```

结果：**122 passed in 73.98s**，退出码 **0**（`/tmp/ont06_affected.log`）。
覆盖：pending delivery 契约/汇总接口、Copilot 会话/服务/API/会话复用数据戳、术语字典写门槛、治理写路由鉴权。

## 9. 缺口复现记录（失败→登记→未改预期）

| 缺口 | 复现 | 证据 | 状态 |
|---|---|---|---|
| 组织键/关闭/无日期/单位/来源 | `test_t01_fixture_truth_and_identity_reconciliation`：A=3 行 80、A+B=4 行 70；A+甲=1 行 30 | `evidence/reconciliation.csv`、`binding-gaps.json` | **已修复**（修复线 `fa2c88df`：A=2 行 60、A+B=3 行 140、D4 单列；`UNIT_GROUPING` 仍登记） |
| 同日补收命中旧缓存（C10） | 原 `test_t04_same_day_receipt_change_is_not_seen_by_cache_gap`（已更名） | `evidence/cache-staleness.json` | **已修复**（修复线 `fa2c88df`：新鲜度戳进缓存 key；不清缓存即见变化） |
| 撤 B 后历史旧答案（C07） | 原 `test_t05_revoke_b_recomputes_new_query_but_history_leaks_gap`（已更名） | `evidence/revocation-gap.json` | **已修复**（修复线 `6c2a24ef`：收窄隔离/完全失权 403，新增完整撤权用例） |
| 术语缺失无候选确认（C11） | 静态核对 `term_dictionary_service` + A04 `approvedCount=0` | `gap-ticket.md`、`p1-09-failed-samples.jsonl` | **阻塞（P1-09）**（不变） |

## 10. CI 基线重算声明

⚠️ **需重算 CI 基线**：新增 3 个 integration 文件 ⇒ 合并本批后由 B03/P0-06 统一重算一次：
`backend/app/tests/integration/test_v14_ont06_fixture_scope.py`、
`backend/app/tests/integration/test_v14_ont06_readonly.py`、
`backend/app/tests/integration/test_v14_ont06_cache_revocation.py`
（unit 新增文件走路径哈希分片，不需重算）。

**空集说明**：`evidence/zero-write-proof.json` 的业务/队列表计数为 0→0 是
`SELECT COUNT(*)` 对真实存在表的计数（表缺失会报错而不是 0），且写服务/工作流/
队列/外发探针覆盖全部真实写入口、命中即失败 ⇒ 非空集假通过。

## 11. 未执行 / 跳过 / unknown

- 未执行：生产部署/生产数据验证（禁止；生产数字 **unknown**）；真实 Oracle 执行（本机无实例、测试禁连）；
  P1-08 页面/截图/E2E（未交付）；P1-09 正式评分（批准题=0）；G1/G2 签署（未签）。
- 跳过：无 `pytest.skip` / `xfail`（本包 14 用例全部真跑；旧回归 82 + 96 + 122 + 前端 37 亦无跳过）。
- 替身边界：查询/权限引擎未被替代；仅业务源连接/方言替身（见 §6）。

## 12. 缺口修复线更新（2026-12-20，`../2026-12-20-v14-ont06-fix/`）

- 本包 4 个 ONT-06 测试文件已同步更新（用例数 14 → 15，新增完全失权 403 用例），
  并重新生成 `evidence/` 下 6 个缺口证据文件；
- 修复后复跑命令/结果见修复线 `verification.md`；本包原 §1–§10 历史记录保留不改写。
