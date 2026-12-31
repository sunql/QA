# Q4-B02 · design ｜ 0235 多作用域发布状态验证（验证设计）

> 本包**不设计新实现**，只登记「要验证什么、怎么验证、判据是什么」。
> 产品设计在 `Harness/changes/2026-12-30-v11-b01-f1-cross-scope-publish-status/design.md`；
> 本文件是**验证口径**，口径来源 = 该决定书（已签 2/2），不得自创阈值。

## 1. 验证对象与不可变边界

| 对象 | 路径 | 本包动作 |
|---|---|---|
| 迁移 DDL | `backend/alembic/versions/0235_business_object_release_publication.py` | 只读复验（upgrade/downgrade 实跑） |
| 写路径 | `app/services/business_object_publish.py::writePublishPointers` | 只读复验（经 HTTP 激活触发） |
| 读路径 | 同文件 `::resolvePublishInfos` / `::_pickCoverage` / `::derivePublishStatus` | 只读复验（经 HTTP 列表读取） |
| 决定书 | `decision-publish-semantics.md`（2/2 已签） | 判据来源，只读 |

**明确不做**（任务书 §1 + §5）：
- ❌ 不重建表、不另加平行迁移
- ❌ 不改生产代码（本包是「在途复验」，只出证据）
- ❌ 不写 5433（dev/prod 同库，仅 SELECT）
- ❌ 不按 `manifest_json` 回填历史指针（B03-6，需单独授权）
- ❌ 不代签、不自动发布、不合并、不推 main

## 2. 判据表（逐条可核销）

| # | 判据 | 期望 | 验证手段 | 证据落点 |
|---|---|---|---|---|
| C1 | 0235 建表契约 | 复合 PK `(bo_code, release_id)`；两侧 FK **RESTRICT**；索引 `ix_bo_release_publication_release`；`created_time` server_default `now()`；表 comment 与迁移常量逐字一致 | 隔离副本实跑 `alembic upgrade` → `pg_constraint` / `pg_indexes` / `information_schema.columns` / `obj_description` | `verification.md` §2.2 |
| C2 | **不自动历史回填** | 升级前后：关系表 **0 行**；`business_object` 行数不变；存量 `published_release_id` **原样保留** | 副本内造「迁移前」状态（1 条 ACTIVE 发布 + 2 个对象带指针）→ upgrade → 比对 | `verification.md` §2.1 |
| C3 | **不改 0234** | `published_release_id` 列仍在、可空、无 server_default、FK RESTRICT、索引仍在；0234 往返后指针值丢（派生数据） | `information_schema` + `pg_constraint` + 往返前后比对 | `verification.md` §2.3 |
| C4 | **可逆** | 0235 → 0234 → 0235 往返：表清单 md5 回到同一值；行数不丢；关系表摘除 | 副本实跑 + `md5(string_agg(table_name))` | `verification.md` §2.4 |
| C5 | 关系表 FK/PK 负例 | 直删被关系表引用的 `semantic_release` 被拒；直删被引用的 `business_object` 被拒；重复 `(bo, release)` 被 PK 拒；写路径用 `ON CONFLICT DO NOTHING` ⇒ **幂等** | 副本内 4 条负例 SQL | `verification.md` §2.5 |
| C6 | **写路径** | 激活发布 ⇒ 关系表按 `(对象, 发布)` 落行（**每个被覆盖对象一行**）；未覆盖对象不落行；0234 单指针**照写**（后写者赢） | 真实 PG + `POST /api/v1/semantic/releases/{id}/activate` | `verification.md` §3.1 |
| C7 | **读路径与写路径一致** | `GET /api/v1/business-objects` 的 `publishStatus` / `publishedReleaseId` 与关系表行**逐对象对齐**；域优先于全局 | 同上（同一用例内先查 SQL 再查 API） | `verification.md` §3.1 |
| C8 | **单条 UNION ALL** | 列表读发布信息的 SELECT 恰好 **1 条**（与对象数无关），且该条含 `UNION ALL` + 关系表 + `NOT EXISTS` 回退分支 | `before_cursor_execute` 事件计数（与既有回归同款手法） | `verification.md` §3.5 + `logs/b02-union-all-sql.log` |
| C9 | **多作用域交叠派生** | 三作用域（全局 + 两域）同时 ACTIVE 覆盖同一对象 ⇒ PUBLISHED；归档**任意一个**域 ⇒ 仍 PUBLISHED；归档**第二个**域 ⇒ 仍 PUBLISHED（全局还在）；**最后**归档全局 ⇒ ARCHIVED | 真实 PG + HTTP 归档 | `verification.md` §3.2 |
| C10 | **「未知」不回落** | 无任何覆盖行 ⇒ `publishStatus is None`（**不得**为 `PUBLISHED`），`publishedReleaseId` / `publishedReleaseVersion` 均 None | 真实 PG + HTTP 读取 | `verification.md` §3.3 |
| C11 | **0234 存量回退** | 关系表**无行**但单指针有值 ⇒ 仍按单指针派生 PUBLISHED（不得退化成未知） | 真实 PG：清关系表行后读 | `verification.md` §3.4 |
| C12 | **回滚副本** | 回滚产生的副本**也**写关系行；历史行保持 ARCHIVED（不复活）；读侧 PUBLISHED 且指向副本 | 真实 PG + HTTP 回滚 | `verification.md` §3.4b |
| C13 | **既有回归不回归**（并复现原包口径） | B01 回归 20 例全绿；**原包 48 / 25 / 73 三档口径逐字复现且无差异** | 真实 PG + 完整 API 链路；48/25/73 在**规范库名** `qa_metadata_test` 上跑（`test_b03_pg_reset.py` 有库名硬编码前置） | `verification.md` §1、§1.1、§1.1.1、§3.6 |
| C14 | **0235 与 0233 往返的同库干扰（缺口 #21）** | 实测是否存在、影响哪些用例、是否需要隔离库 | 并发双进程同库 + 对照实验（无 alembic 的并发对照） | `verification.md` §4 |
| C15 | 5433 只读核对 | 版本 / 表数 / 行数 / FK / 索引 / 存量指针 / 多作用域覆盖形态 | 只读 SELECT | `baseline.md` §3 |
| C16 | 隔离迁移结果与目标部署状态**分列** | 本包副本演练结果 ≠ 5433 目标库状态，两栏分列 | 文档分节 | `verification.md` §6 |
| C17 | **0235 关系表路径不越权**（任务书 §2.3「关联细节不可越权」） | 无权角色看不到受限对象；列表 / 详情均不泄漏发布元数据；**前置（覆盖行 + 单指针确实存在）写进用例** ⇒ 前置不成立时用例会红而非静默通过 | 真实 PG + HTTP 列表/详情；**先实测既有负例是否恒真** | `verification.md` §3.7 |

## 3. 验证环境拓扑（避免串扰）

```
localhost:5434 (PostgreSQL 16)
├── qa_metadata_test_q4b02      ← 本包专用：API 链路 + 回归（写）
├── qa_metadata_test_q4b02_mig  ← 迁移演练副本（TEMPLATE 克隆）：upgrade/downgrade + 负例（写）
└── qa_metadata_test_q4b02_race ← 并发干扰实验副本（TEMPLATE 克隆）：双进程同库（写）

localhost:5433 (PostgreSQL)
└── qa_metadata                 ← 5433 dev/prod 同库：只读 SELECT
```

⚠️ **同一时刻一个库只允许一个 pytest 进程**（本包实测：同库并发 ⇒ 死锁 / schema 失步，见 `verification.md` §4）。

## 4. 补验脚本的存放决策

- 本包**不落**新文件到 `backend/app/tests/`：CI 的 integration 分片按「排序后下标 mod 4」分配
  （`.github/workflows/ci.yml`），新增文件会**移动后续所有文件的分片归属** ⇒ 属 CI 面变更，超出本包授权。
- 因此补验脚本存于本包 `scripts/test_q4_b02_0235_scope_verify.py`，
  **运行时复制到** `backend/app/tests/integration/` 执行、**跑完即删**（工作区已确认干净，见 `baseline.md` §1）。
- 脚本头部注释写明完整运行命令，读者可原样复跑。

## 5. 已知不确定项（**不预判通过**）

| 项 | 状态 | 说明 |
|---|---|---|
| 5433 上「修复生效后的真实读回」 | **待验** | 关系表 0 行 ⇒ 5433 当前全部「未知」；要等下一次激活才可观测。本包**不代为触发生产发布**。 |
| C01 卡片契约复核（历史缺口 #20） | **不在本包** | 归 Q4-C01 / C02 |
| B03-6 历史指针回填 | **不在本包** | 需单独授权；**禁止**按 manifest 自动回填 |
| `merge-gate / failure-set-diff` = failure | **不在本包** | 闸门 job，归 Q4-B04 裁决 |
| 生产库 5433 的并发跑测 | **不适用** | 5433 只读；且夹具会 TRUNCATE 全库 ⇒ 生产库绝不可用于跑测 |
