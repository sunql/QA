# P0-09 V1.2 验证记录

环境别名：PG `localhost:5433/qa_metadata_test`（head 0212）+ Neo4j `bolt://localhost:7688`
+ Milvus `qa_test`；pytest 串行执行。

```bash
cd backend
BASE=$(grep -E '^DATABASE_URL=' .env | head -1 | cut -d= -f2-)
export TEST_DATABASE_URL="${BASE%/qa_metadata}/qa_metadata_test"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j \
  NEO4J_PASSWORD=$(grep -E '^NEO4J_PASSWORD=' .env | head -1 | cut -d= -f2-) \
  MILVUS_TEST_DB_NAME=qa_test
```

## 1. 基线与 RED

| 阶段 | 命令 / 节点 | 结果 | 退出码 |
|---|---|---|---|
| 改动前基线 | `test_p0_09_t01_asset_key_gate.py test_p0_09_t02_visible_history.py test_p0_09_t03_public_example.py test_session_guard_api.py` | **66 passed** | 0 |
| RED（还原服务文件，仅留新测试） | `test_p0_09_batch1_recheck.py` | **4 failed, 1 passed**：复制带出 `HIDDEN_ANSWER`；全部不可见仍建副本；登记故障后 `fork-%` 消息行残留；导出在窗口内撤权仍返回 200 + `%PDF-` 字节 | 1 |
| 修复后 | 同上 | **5 passed** | 0 |

## 2. 最终套件结果

```bash
uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_session_guard_api.py \
  app/tests/integration/test_p0_09_batch1_recheck.py
→ 72 passed in 89.49s (exit 0)

uv run pytest -q -p no:randomly \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_p0_07_acceptance.py \
  app/tests/integration/test_export_pdf_api.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/unit/test_policy_decision_recorder.py
→ 44 passed in 98.18s (exit 0)
```

### 2.1 验收矩阵（明细见 `J01-J08.csv`）

| 编号 | 用例节点 | 实测 |
|---|---|---|
| J01 同名异 owner | `test_p0_09_t01_asset_key_gate.py`（13 条，既有） | PASS |
| J02 部分撤权四入口一致 | `test_p0_09_t02_visible_history.py`（14 条，既有）+ **新增** `test_t02_fork_copies_only_visible_answers` | PASS |
| J03 行列收窄 | P1-03 V1.2：`test_changed_fingerprint_isolates_old_aggregate` + `test_x01_two_step_narrowed_first_step_isolated_whole_answer` | PASS（P1-03 分支） |
| J04 文档失权 | `test_p0_09_t02_visible_history.py` 引用型用例 + `test_p0_08_c05.py` | PASS（既有） |
| J05 生成与交付间撤权 | **新增** `test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes` | PASS |
| J06 公共示例 | `test_p0_09_t03_public_example.py`（19 条）+ **新增** `test_t03_concurrent_forks_are_isolated_from_source` | PASS |
| J07 无主/混合/管理员 | `test_p0_09_t03_public_example.py::TestAdminUnownedAudit`（9 条） | PASS（治理角色分离待决） |
| J08 缺依赖隔离 + 恢复重判 | P1-03 V1.2 `test_x03_mixed_old_and_new_dependency_status_unknown` | PASS（P1-03 分支） |
| X01 复制登记故障 + 并发 | **新增** `test_x01_fork_registration_failure_leaves_no_orphan` | PASS |
| X02 PDF 生成后撤权 | **新增** 同 J05 | PASS |
| X03 副本生成后再撤权 | `test_t02_fork_copies_only_visible_answers`（副本继承 `policy_fingerprint`）+ P0-08 C05 读时复核 | PASS |

### 2.1b CI 首跑失败与契约修正（诚实记录）

#202 首跑 CI：`Backend / integration shard 1` 红 ——
`test_p103_t02_legacy_baseline.py::test_forked_copy_inherits_execution_snapshot`
（`NoResultFound`）：本包初版的 fork 过滤把不可见 assistant 行**整行丢弃**，
与 **P1-03.T02（已并入 main）**「副本保留 assistant 行 + 继承执行时指纹」的契约冲突。

修正（不改 P1-03 契约、不放宽安全）：
不可见行**仍复制**，正文写中性占位、清空图表/引用/计划/步骤/trace，**保留 SQL +
执行时指纹**作为可复核的依赖证据；「全部不可见」不再返回 404。
修正后复跑：`test_p0_09_batch1_recheck.py` + `test_p103_t02_legacy_baseline.py` +
`test_p0_09_t03_public_example.py` ⇒ **32 passed**（exit 0）。

### 2.2 本批新增节点（5 条）

- `test_t02_fork_copies_only_visible_answers`
- `test_t02_fork_of_all_hidden_session_returns_empty_result`
- `test_x01_fork_registration_failure_leaves_no_orphan`
- `test_t03_concurrent_forks_are_isolated_from_source`
- `test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes`

## 3. 覆盖与检查

| 检查 | 结果 |
|---|---|
| 定向覆盖率（`--cov-fail-under=0`，本批改动文件） | 见 `verification` 附注：新增模块由 5 条集成用例全覆盖；`export_delivery_recheck` 各分支（asset / legacy / 无源 / 身份缺失 / 引用不可解析）由集成用例与既有套件覆盖 |
| `ruff check`（改动文件） | All checks passed（`api/v1/session.py` 的 B008 为**既有**全仓统一写法，未新增） |
| `git diff --check` | exit 0 |

## 4. 未执行 / 待核

| 项 | 原因 | 关联 |
|---|---|---|
| 生产调度身份核对 / 资产歧义盘点 | 禁止在本包执行；需运维只读核对 | T08 / G1 §3 |
| 同 SHA 三轮联合回归（T07） | 最终候选尚未冻结（本包分支未合） | T07 |
| 核心测试集合纳入 | 门禁文件仅 P0-06 维护 | T04 |
| 治理角色与普通管理员分开 | 仓库 RBAC 仅 `admin`；需签署人拍板 | J07 待决 |
| CI 全量分片 / 覆盖率门禁 | 本包未 push | — |
