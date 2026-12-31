# Q4-B02 · rollback ｜ 0235 多作用域发布状态验证

## 1. 本包自身的回退

**本包不产生产品变更** ⇒ 无代码/迁移需要回退。

| 项 | 回退方式 |
|---|---|
| 产物 | `Harness/changes/2026-12-31-q4-b02-0235-verify/`（**仅文档 + 补验脚本 + 原始日志**） |
| 回退 | `git revert <本包提交 SHA>`（或 `git rm -r Harness/changes/2026-12-31-q4-b02-0235-verify/`） |
| 副作用 | **无**。未改 `backend/`、未改 `frontend/`、未改迁移、未改 CI 配置 |
| 临时件 | 补验脚本曾复制到 `backend/app/tests/integration/`，**跑完即删**（`git status --short` 复核：工作区只剩本包产物目录） |
| 本地库 | `qa_metadata_test_q4b02` / `_mig` / `_race` 三个**测试库**（可随时 `DROP DATABASE` 重建，无生产价值） |
| 5433 | **未做任何写入** ⇒ 无需回退 |

## 2. 0235 迁移的回退（**既有能力，本包只做验证**）

### 2.1 已实测的回退路径（隔离副本 `qa_metadata_test_q4b02_mig`）

```bash
# ⚠️ alembic 读 DATABASE_URL（不读 TEST_DATABASE_URL）⇒ 必须显式指定目标库
cd backend
DATABASE_URL='postgresql+asyncpg://<user>:<pw>@localhost:5434/<目标库>' \
  .venv/bin/python -m alembic downgrade 0234
```

**实测影响（§2.4）**：

| 项 | downgrade 0235 → 0234 的影响 |
|---|---|
| `business_object_release_publication` 表 | **被摘除 ⇒ 其内行全部丢失**（覆盖关系属**派生数据**，下次发布激活重写） |
| `business_object.published_release_id` 列（0234） | **不受影响**（列仍在、存量指针值原样保留） |
| `business_object` 行 | **不丢**（6 行恒 6 行） |
| `semantic_release` 行 | **不丢** |
| 表清单 | 回到 0234 快照（md5 `d4936e482ed6a08609549a94977d9956`，**逐字相同**） |
| `alembic upgrade head` 复原 | 回 `0235` / 187 表 / **关系表 0 行**（**二次升级仍不回填**） |

### 2.2 降级前的关系数据快照（**必做**）

降级会**丢覆盖关系**，降级前必须留快照：

```sql
-- 覆盖关系快照（降级前跑）
SELECT bo_code, release_id, created_time
  FROM business_object_release_publication
 ORDER BY bo_code, release_id;
```

本包副本实测：降级前关系表 **2 行** ⇒ 快照即上表内容（**已在 `verification.md` §2.4 留档**）。

⚠️ **恢复方式**：快照**不可**直接回灌（0235 不回填是**设计**）。
唯一恢复途径 = **重跑一次发布激活**（写路径 `writePublishPointers` 会补写覆盖行）。
⇒ 因此**降级 0235 的真实代价 = 该对象的多作用域「已发布」状态退化为「未知」**，
直到下一次发布激活。⚠️ 这在 5433 上尤其要注意（见 §2.4）。

### 2.3 5433 的回退锚点（**不在本包执行**）

| 项 | 值 | 取证 |
|---|---|---|
| DB 备份锚点 | `backups/pg/qa_metadata_pre0235_2026-12-31_0849.dump`（19.8MB，已 gitignore） | 由 B01-F1 原包 #19 闭合时产出；**本包未复现该备份** |
| 旧镜像锚点 | `qa-system-backend:pre-1231-0235`（Image ID `8b979e5f209f`）—— **本地存在** | `docker images` |
| 当前镜像 | `qa-system-backend:nav-1231-0235`（Image ID `9e55e022a071`） | `docker images`；三个消费者 Image ID 一致 |
| 容器内 alembic head | `0235 (head)` | `docker exec qa-backend python -m alembic current` |

**回退顺序（不可颠倒）**：

```bash
# ① 先降 DB（**只在授权副本演练；共享库不得直接降级**）
DATABASE_URL='…/qa_metadata' .venv/bin/python -m alembic downgrade 0234
# ② 再换回旧镜像
#    docker compose up -d --force-recreate qa-backend \
#      qa-agent-orchestration-worker qa-document-worker
```

⚠️ **顺序不可颠倒**：旧镜像的 alembic head 是 **0234**；DB 在 0235 时跑 `alembic upgrade head`
会报 `Can't locate revision '0235'` ⇒ **容器起不来**。
⚠️ **三个消费者必须一起 recreate**（backend / 编排 worker / document worker），
否则会出现「一个镜像 0235、一个镜像 0234」的混跑。

### 2.4 5433 当前状态下的回退代价（**必须如实说明**）

5433 实测：`business_object_release_publication` **0 行**、`published_release_id` **非空 0**。

⇒ **在 5433 当前数据上执行 `downgrade 0234` 的数据代价 = 0**（表是空的）。
⇒ 但**运行态回退**（换回旧镜像）会让 5433 的 `alembic_version` 从 0235 回到 0234
⇒ 需要**同步**执行 `alembic downgrade 0234`（否则旧镜像起不来，见 §2.3）。
⇒ ⚠️ 本包**未在 5433 上演练过降级**（只读授权）⇒ 5433 的降级路径属
**「已在隔离副本实测等价」**，**不等于在 5433 实跑过**。

## 3. 补验脚本的回退

脚本是**只读验证器**（只写测试库），无回退需求。若需清理：

```bash
rm -f backend/app/tests/integration/test_q4_b02_0235_scope_verify.py
```

⚠️ **保留**本包 `scripts/` 下的副本作为可复核证据源（复核者按脚本头部注释复制到
`backend/app/tests/integration/` 即可原样复跑）。

## 4. 本地测试库的清理（可选）

```sql
DROP DATABASE IF EXISTS qa_metadata_test_q4b02_mig;   -- 迁移演练副本
DROP DATABASE IF EXISTS qa_metadata_test_q4b02_race;  -- 并发实验副本
-- qa_metadata_test_q4b02：本包专用主库，保留以便复核者复跑
```

⚠️ 清理前确认没有进程仍在用这些库（同库并发 ⇒ 死锁，见 `verification.md` §4）。
