# Q4-B02 · baseline ｜ 0235 多作用域发布状态验证

> 在途复验包。**不新增产品能力、不重建表、不另加平行迁移**。
> 唯一需求来源：`docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B02_0235多作用域发布状态验证.md`。
> 上游交付物：`Harness/changes/2026-12-30-v11-b01-f1-cross-scope-publish-status/`（B01-F1 原包，本包**补验 + 补总结**，不重做）。

## 1. 执行基线（任务书 §6 要求的前置核对）

| 项 | 值 | 取证方式 |
|---|---|---|
| 分支 | `feat/q4-b02-0235-verify` | `git rev-parse --abbrev-ref HEAD` |
| 基点 HEAD | `d9d1ffcdb18101d5ddc3e895636043ad7af8c738` | `git rev-parse HEAD` |
| 基点标题 | `docs(b01-f1): 闭合缺口 #19 —— 5433 已应用 0235 并复核` | `git log -1` |
| 工作区 | 干净（仅本包产物目录未跟踪） | `git status --short` → `?? Harness/changes/2026-12-31-q4-b02-0235-verify/` |
| `git diff --check` | 通过（rc=0） | 提交前执行 |
| 采集日期 | 2026-12-31 | — |

### 1.1 与 main 的关系（**不因 squash 合并而误判**）

| 项 | 值 |
|---|---|
| 派单时 main | `d9d1ffcd`（= 本包基点） |
| 采集时 main | `3ad8f4cc`（`docs(nav): G1 签认两栏落签 + 主表 4 处 WAIT_USER 追加当前结论`） |
| `d9d1ffcd..3ad8f4cc` 变更文件 | **仅 3 个文档**：`decision-publish-semantics.md`（+1/-1）、`docs/nav/evidence/UI-V15-G1-签认单.md`（+25/-2）、`docs/nav/evidence/UI-V15.md`（+5） |
| **关键代码差异** | **零**。`business_object_publish.py` / `alembic/versions/` / `test_b01_publish_responsibility_regression.py` / `test_business_object_published_release_migration.py` / `domain/models.py` / `semantic_release_service.py` 在 `d9d1ffcd` 与 `3ad8f4cc` 之间 **无任何差异**（`git diff --stat` 输出为空） |

⇒ 本包结论对**当前 main 同样成立**（代码面无位移）。

### 1.2 CI 证据的血缘核对（**按内容核对，不按 SHA 祖先关系**）

| 项 | 值 | 取证 |
|---|---|---|
| CI run | `52788060042` **attempt 2** | `gh run view 52788060042 --json attempt,conclusion,headSha` → `attempt=2, conclusion=success` |
| 该 run 的 head SHA | `dba1b06a9a221f6fe771768c50ad8a3cad2c5d5a`（分支 `docs/ui-v15-b_after`/PR #403 头） | `git log --oneline -1 dba1b06a` |
| job 结果 | `Backend / integration shard 0..3` = success ×4；`Backend / unit shard 0..3` = success ×4；`Frontend / typecheck + coverage` = success；**`merge-gate / failure-set-diff` = failure** | `gh run view --json jobs` |
| **`dba1b06a` 是否 main 祖先** | **否** —— #403 被 **squash 合入**（`79c0e598`）⇒ PR 头提交不在 main 历史里 | `git merge-base --is-ancestor dba1b06a main` → NO |
| **关键文件逐字比对** | `dba1b06a` 与本包基点 `d9d1ffcd` 之间，`business_object_publish.py` / `0235_business_object_release_publication.py` / `test_b01_publish_responsibility_regression.py` / `test_business_object_published_release_migration.py` / `domain/models.py` **逐字相同**（`git diff --stat` 输出为空） | 本节第 1 行命令 |

⇒ **CI 证据按内容可核销到本包基点**（与仓内教训「#381 被 #397 squash 合入 ⇒ git log 里看不到不代表内容缺失，要按内容核对」一致）。
⚠️ `merge-gate / failure-set-diff = failure` 属**闸门 job**，不在本包授权范围内 ⇒ 见 `summary.md` §5 交接。

## 2. 环境基线

| 用途 | 库 | 主机:端口 | 授权 |
|---|---|---|---|
| 本包专用测试库 | `qa_metadata_test_q4b02` | `localhost:5434` | 写（TRUNCATE + DDL 演练） |
| 迁移演练副本 | `qa_metadata_test_q4b02_mig` | `localhost:5434` | 写（由 `qa_metadata_test_q4b02` TEMPLATE 克隆） |
| 并发干扰实验库 | `qa_metadata_test_q4b02_race` | `localhost:5434` | 写（由 `qa_metadata_test_q4b02` TEMPLATE 克隆） |
| 5433（dev/prod 同库） | `qa_metadata` | `localhost:5433` | **只读（仅 SELECT）** |
| Neo4j（测试实例） | — | `localhost:7688` | 写（测试夹具会清 Class/Property/Metric 标签） |
| Milvus / MinIO | — | `localhost:19530` / `localhost:9000` | 测试夹具用 |

- Python：`backend/.venv`（软链到主仓库 venv）→ `backend/.venv/bin/python` = **CPython 3.12.16**。
  ⚠️ **不用 `uv run`**（venv 是软链，`uv run` 会另建环境）。
- 后端镜像：`qa-system-backend:nav-1231-0235`（Image ID `9e55e022a071`）；
  回退锚点 `qa-system-backend:pre-1231-0235`（Image ID `8b979e5f209f`）—— 两个 tag 均在本地存在（`docker images`）。
- 三个消费者 Image ID **一致**（`docker inspect -f '{{.Image}}'`）：`qa-backend` / `qa-agent-orchestration-worker` / `qa-document-worker` = `sha256:9e55e022a071…`。
- 容器内 `alembic current` = **`0235 (head)`**（`docker exec qa-backend python -m alembic current`）；
  `Application startup complete.` 出现 1 次；`GET /api/v1/health` → **HTTP 200**。

## 3. 5433 只读核对（**不写**）

| 项 | 值 | SQL |
|---|---|---|
| `alembic_version` | **0235** | `SELECT version_num FROM alembic_version;` |
| public 表数 | **193** | `information_schema.tables` |
| `business_object` 行数 | **10** | `SELECT count(*) FROM business_object;` |
| `semantic_release` 行数 | **9** | `SELECT count(*) FROM semantic_release;` |
| `business_object_release_publication` 行数 | **0** | `SELECT count(*) FROM business_object_release_publication;` |
| `published_release_id` 非空数 | **0** | `SELECT count(published_release_id) FROM business_object;` |
| FK | `fk_bo_release_publication_bo` = **r**(RESTRICT)、`fk_bo_release_publication_release` = **r**、PK | `pg_constraint.confdeltype` |
| 索引 | `ix_bo_release_publication_release` + `pk_business_object_release_publication` 均在 | `pg_indexes` |

### 3.1 多作用域交叠的**真实数据形态**（5433 只读）

`semantic_release` 的 9 条（只读）：

| id | version | domain_code | status |
|---|---|---|---|
| 1 | `v-p2-d12` | （NULL = 全局） | **ACTIVE** |
| 2 | `v-p6-drill-1` | ASSET | **ACTIVE** |
| 16 | `v-m1b-confirm-1` | PROCUREMENT | DRAFT |
| 17 | `v-m1b-confirm-1-2` | PROCUREMENT | ARCHIVED |
| 18 | `v-m1b-drill-1` | PROCUREMENT | ARCHIVED |
| 19 | `v-m2p1-compiled-1` | PROCUREMENT | ARCHIVED |
| 21 | `v-m2p2-defect-rate-1` | PROCUREMENT | **ACTIVE** |
| 22 | `self-test-2026-11-22-a` | PROCUREMENT | DRAFT |
| 23 | `2026.11.22-1` | （NULL = 全局） | VALIDATED |

**同时被 3 个 ACTIVE 作用域覆盖的对象**（5433 只读 SQL）：

```
AR / GR / INVOICE / MATERIAL / PO / SUPPLIER
  → active_scopes = 3，scopes = {NULL(全局), ASSET, PROCUREMENT}
PAY / POL / PR / QUOT → 1（仅 PROCUREMENT）
ASSET_MGMT           → 1（仅 ASSET，在 manifest 里但不在 business_object 表）
```

⇒ 与 B01-F1 原包 `baseline.md` §3 的复现记录**逐字吻合**（六个对象 × 三作用域）。

### 3.2 5433 当前发布状态的**真实含义**（重要，不得误读为「修复已生效」）

- 关系表 **0 行** + `published_release_id` **全 NULL** ⇒ 读侧按「无覆盖行 + 无存量指针」处理
  ⇒ **5433 上 10 个对象的 `publishStatus` 目前全部为「未知」（`null`）**。
- 也就是说：**D-B01-01 的误报投影在 5433 当前数据上「看不出来」** —— 不是因为修好了，
  而是因为**所有指针都空**，读侧一律报未知。
- 0235 的修复要等到**下一次发布激活**（写路径补写关系行）才在 5433 上变得可观测。
- 这正是已登记的 **B03-6 历史指针缺失** 数据治理缺口（补录需单独授权，且**禁止**按 manifest 成员关系自动回填）。

## 4. 既有交付物（本包复用，不重做）

| 交付物 | 位置 | 本包关系 |
|---|---|---|
| 迁移 0235 | `backend/alembic/versions/0235_business_object_release_publication.py` | **只读复验**（升级/降级/约束/索引/不回填） |
| 写路径 | `backend/app/services/business_object_publish.py::writePublishPointers` | **只读复验** |
| 读路径 | 同文件 `::resolvePublishInfos` / `::_pickCoverage` | **只读复验** |
| ORM | `backend/app/domain/models.py::BusinessObjectReleasePublication` | 只读 |
| 发布语义决定书 | `Harness/changes/2026-12-30-v11-b01-f1-cross-scope-publish-status/decision-publish-semantics.md` | **已签 2/2**（发布负责人 + 业务负责人 孙启琳，2026-12-30）；方案甲 =「任一 ACTIVE 覆盖 ⇒ PUBLISHED；否则域优先于全局；未知 ⇒ None（不回落成已发布）」。本包**按此口径断言**，不改口径 |
| 既有回归 | `backend/app/tests/integration/test_b01_publish_responsibility_regression.py`（20 例） | 本包**重跑 + 补验**（并新增 6 例补验脚本） |

## 5. 本包基线小结（写给下游的一句话）

> 0235 的 **DDL 契约**（复合 PK / 两侧 FK RESTRICT / 索引 / 不回填 / 不改 0234）在隔离 PG 副本上**实测成立且可逆**；
> **写路径与读路径在真实 PG + 完整 API 链路上逐对象一致**；
> **多作用域交叠派生正确**（最后一个作用域归档后才 ARCHIVED）；
> **「未知」不回落成「已发布」**。
> **但「同库并发跑多个 pytest 进程」在 0235 之前就存在，在 0235/0233 往返场景下被放大为 schema 级失步**（见 `verification.md` §4）。
