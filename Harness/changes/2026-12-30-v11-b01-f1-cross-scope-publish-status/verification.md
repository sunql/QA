# B01-F1 · verification

## 1. 环境

| 项 | 值 |
|---|---|
| 采集日期 | 2026-12-30 |
| 代码 | worktree `.worktrees/ui15b`，提交 `c19a57d2`（D-B01-01） |
| PG | `qa-pg-a1` `localhost:5434`（**测试实例**；**未连 5433**） |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`，独立测试实例） |
| Milvus | `http://localhost:19530`，`MILVUS_TEST_DB_NAME=qa_ci` |
| MinIO | `127.0.0.1:9000`（凭据只经环境变量） |

## 2. 迁移演练（实跑）

库 `qa_metadata_test_mig0235`（新建）：

| 步骤 | 结果 |
|---|---|
| `alembic upgrade head` | ✅ `Running upgrade 0234 -> 0235` |
| 列 | ✅ `bo_code` varchar / `release_id` bigint / `created_time` timestamptz，均 NOT NULL |
| 主键 | ✅ `pk_business_object_release_publication` |
| FK | ✅ `fk_bo_release_publication_bo` = `r`、`fk_bo_release_publication_release` = `r`（两侧 RESTRICT） |
| `alembic downgrade 0234` | ✅ `Running downgrade 0235 -> 0234` |
| 降级后表数 | ✅ `0`（可逆） |
| 再次 `upgrade head` | ✅ FK 仍为 `r` |

**影响行数：0**。0235 只**新增一张空表**，**不改** `business_object` 的任何列或行，
**不回填**历史指针 ⇒ 存量数据零影响。

## 3. 回归（PASS）

### 3.1 D-B01-01 范围 —— **48 passed**（46.67s）

```
库 qa_metadata_test_mig0235（已 upgrade head），QA_TEST_PG_RESET 未设（默认 full）
pytest app/tests/integration/test_b01_publish_responsibility_regression.py \
       app/tests/integration/test_business_object_publish_api.py \
       app/tests/unit/test_business_object_publish.py
→ 48 passed, 1 warning
```

含交叠用例 `test_domain_and_global_overlap_keeps_last_writer`（已改为修复后口径）：
- 域发布归档后 → `PUBLISHED`（全局仍 ACTIVE）
- 全局也归档后 → `ARCHIVED`

### 3.2 CI 改动守卫 —— **25 passed**（48.00s）

```
库 qa_metadata_test（规范库名），QA_TEST_PG_RESET=selective
pytest app/tests/integration/test_b03_pg_reset.py
→ 25 passed, 1 warning
```

### 3.3 合并验证 —— **73 passed**（79.70s）

```
库 qa_metadata_test，QA_TEST_PG_RESET=selective
pytest <上述 4 个文件>
→ 73 passed, 1 warning
```

**口径统一（缺口 #22）**：48（D-B01-01 三文件）+ 25（pg_reset 守卫）= 73。
两者范围不同、不可互相替代。

## 4. 失败与更正（如实记录）

| 次 | 结果 | 根因 | 处置 |
|---|---|---|---|
| 1 | `test_b03_pg_reset.py` **26 errors / 0 passed** | **库被污染**：该库此前被中断的 shard-3 运行弄脏 | 换干净库重跑；**未据此判定 selective 不安全**（一度误判并撤回 ci.yml 改动） |
| 2 | **1 failed**（`test_pg01_actualDatabaseMismatchAbortsBeforeCleanup`） | **我的库名不符**：测试断言 `current_database() == "qa_metadata_test"`，我用了 `..._clean_sel` | 改用规范库名 `qa_metadata_test` → 25 passed |

⚠️ 两次失败**均与 selective 模式本身无关**；但第一次曾导致我**误撤回** ci.yml 改动，
该误判已在此登记。

## 5. 未验证项

- ❌ **5433 是否已应用 0235 = 未知**（本包未连 5433）
- ❌ C01 卡片契约复核（待 C01/C02）
- ❌ 0235 与 `test_business_object_published_release_migration.py`
  （`_PREV_REVISION="0233"` round-trip）同库跨用例干扰（待复核）
- ✅ **CI 侧实跑**（PR #403，run `52773513243`，head `ea6f8a1d`）：**9/9 job success**
  - 全部 9 个 job：Frontend / unit shard 0–3 / integration shard 0–3 = success
  - `integration shard 3`：`1373 passed, 9 skipped`（基线 main 是 `1 failed, 1372 passed, 9 skipped`）
  - `unit shard 3`：29 分 13 秒（上一轮 `e7b4fdc2` 是 90 分 17 秒 cancelled）
  - merge-gate 判 **exit 5**（净丢失 1 条 = 基线里的 OPS-02 探针超时被 selective 消除）
    ⇒ 已在 PR 评论给出人工裁决（非藏失败）
