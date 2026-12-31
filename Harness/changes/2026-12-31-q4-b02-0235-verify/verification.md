# Q4-B02 · verification ｜ 0235 多作用域发布状态验证（实测）

> 全部证据来自**真实执行**（真实 PostgreSQL + 完整 HTTP API 链路），无 mock、无 sqlite。
> 命令与退出码见各节；原始日志见 `logs/`。
> **失败与不确定项如实记录**（§4、§7）。

## 0. 汇总（判据 → 结论）

| 判据 | 结论 | 证据 |
|---|---|---|
| C1 建表契约（复合 PK / 两侧 FK RESTRICT / 索引 / server_default / comment） | **PASS** | §2.2 |
| C2 不自动历史回填 | **PASS** | §2.1 |
| C3 不改 0234 | **PASS** | §2.3 |
| C4 可逆（0235⇄0234 往返表清单 md5 相同） | **PASS** | §2.4 |
| C5 关系表 FK/PK 负例 + `ON CONFLICT DO NOTHING` 幂等 | **PASS** | §2.5 |
| C6 写路径落行 | **PASS** | §3.1 |
| C7 写↔读逐对象一致 | **PASS** | §3.1 |
| C8 单条 UNION ALL（恰好 1 条 SELECT） | **PASS** | §3.5 |
| C9 多作用域交叠派生（最后一个归档后才 ARCHIVED） | **PASS** | §3.2 |
| C10 「未知」不回落成「已发布」 | **PASS** | §3.3 |
| C11 0234 存量单指针回退 | **PASS** | §3.4 |
| C12 回滚副本也写关系行 | **PASS** | §3.4b |
| C13 既有回归 20 例不回归 | **PASS** | §3.6 |
| **C14 0235 与 0233 往返的同库并发干扰（缺口 #21）** | **存在 —— 且比预想严重（硬挂死 + schema 级失步）**；**但根因不是 0235 引入的**，是「同库并发跑测」这一既有属性，0235/0233 往返把它放大 | **§4（详见）** |
| C15 5433 只读核对 | **PASS**（且暴露一项**必须如实说明**的事实：5433 当前全部「未知」） | `baseline.md` §3 |
| **C17 0235 关系表路径不越权** | **PASS**（**且本包起初的「既有负例恒真」假设被实测推翻**） | `verification.md` §3.7 |
| C16 隔离迁移结果与目标部署状态分列 | **PASS** | §6 |

---

## 1. 既有回归重跑（C13）

**命令**（真实 PG + 完整 API 链路）：

```bash
cd backend
TEST_DATABASE_URL='postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_q4b02' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest \
  app/tests/integration/test_b01_publish_responsibility_regression.py \
  app/tests/integration/test_business_object_published_release_migration.py \
  -q -p no:randomly
```

**结果**：`24 passed, 1 warning in 31.39s`（rc=0）

拆开单跑也一致：

| 文件 | 结果 |
|---|---|
| `test_b01_publish_responsibility_regression.py`（20 例） | **20 passed** in 27.75s（rc=0） |
| `test_business_object_published_release_migration.py`（4 例） | **4 passed** in 7.90s（rc=0） |

⚠️ **同库同进程、两种顺序均 24 passed**（见 §4.1）⇒ 顺序无关。

### 1.1 原包 48 / 25 / 73 口径的**完整复现**（任务书 §3.1「保留原 48 项报告与实际重跑差异」）

原包（B01-F1）的口径：**48**（D-B01-01 三文件）+ **25**（`test_b03_pg_reset.py` 守卫）= **73**。

| 集合 | 命令 | 结果 | 库 | rc |
|---|---|---|---|---|
| **48** | `pytest app/tests/integration/test_b01_publish_responsibility_regression.py app/tests/integration/test_business_object_publish_api.py app/tests/unit/test_business_object_publish.py` | **48 passed**（43.66s） | `qa_metadata_test_q4b02` | 0 |
| **25** | `pytest app/tests/integration/test_b03_pg_reset.py`（`QA_TEST_PG_RESET=selective`） | **25 passed**（49.22s） | `qa_metadata_test`（规范库名） | 0 |
| **73** | 上述 4 个文件合并 | **73 passed**（74.34s） | `qa_metadata_test`（规范库名） | 0 |

⇒ **与原包逐字一致（48 / 25 / 73）**，且与原包报告的 **无差异**。

#### 1.1.1 唯一差异：`test_b03_pg_reset.py` 的**库名硬编码前置**（已定位，**非回归**）

在**本包专用库** `qa_metadata_test_q4b02` 上跑该文件 ⇒
`1 failed, 24 passed`，失败用例 `test_pg01_actualDatabaseMismatchAbortsBeforeCleanup`：

```
app/tests/integration/test_b03_pg_reset.py:231
    assert await conn.scalar(text("SELECT current_database()")) == "qa_metadata_test"
E   AssertionError: assert 'qa_metadata_test_q4b02' == 'qa_metadata_test'
```

- 该断言是**测试环境前置**（要求库名**逐字**为规范名 `qa_metadata_test`），
  **不是**被测行为（被测行为是 `_pg_reset.executeReset` 在实际库名不符时**零清理并抛错**，
  位于同一用例的后半段）。
- **复核证明**：把 `TEST_DATABASE_URL` 换成规范库名 `qa_metadata_test`
  ⇒ 该用例 **1 passed**（1.99s）；整文件 **25 passed**；四文件合并 **73 passed**。
- ⇒ **结论：不是回归，是「本包按派单要求使用专用库 `qa_metadata_test_q4b02`」与该用例硬编码库名之间的环境差异。**
  ⚠️ 登记为一条**给下游的口径提醒**：任何使用**非规范库名**跑 `test_b03_pg_reset.py` 的包，
  都会看到这 1 例红，**不要据此判回归**。

---

## 2. 迁移兼容性（隔离副本实跑）

副本：`qa_metadata_test_q4b02_mig`（`CREATE DATABASE … TEMPLATE qa_metadata_test_q4b02`）。
所有 alembic 命令在 `backend/` 下用 `backend/.venv/bin/python -m alembic`，
`DATABASE_URL` 显式指向副本（**alembic 读 `DATABASE_URL`，不读 `TEST_DATABASE_URL`**）。

### 2.1 C2 ｜ 记录 0234 状态 → 升级 0235 → 核对「无自动历史回填」

**准备（在 0234 状态下造「迁移前」的真实形态）**：

```sql
-- 副本初始：0235 → 先 downgrade 到 0234
INSERT INTO semantic_release (version, status, domain_code, schema_version,
                              manifest_json, manifest_hash, created_time, updated_time)
VALUES ('2026.12.31-b02-pre035','ACTIVE',NULL,'2',
        '{"schemaVersion":"2","businessObjects":[{"code":"SUPPLIER"},{"code":"PO"}]}'::jsonb,
        repeat('c',64), now(), now());          -- → id = 2
UPDATE business_object SET published_release_id = 2
 WHERE code IN ('SUPPLIER','PO');                -- 0234 存量指针
```

| 观测点 | 0234 状态 | 升级到 0235 后 | 判据 |
|---|---|---|---|
| `alembic_version` | `0234` | **`0235`** | — |
| public 表数 | **186** | **187** | 只多 1 张 |
| 表清单 md5（`md5(string_agg(table_name,',' order by table_name))`） | `d4936e482ed6a08609549a94977d9956` | `99aca6089b44e753ab9c8256449ff44c` | 仅 1 表之差 |
| `business_object_release_publication` 存在？ | **否**（0） | **是** | — |
| **关系表行数** | — | **0** | ✅ **无自动回填** |
| `business_object` 行数 | 6 | **6** | 行不丢 |
| `semantic_release` 行数 | 2 | **2** | 行不丢 |
| 存量 `published_release_id` | `PO→2`, `SUPPLIER→2` | **`PO→2`, `SUPPLIER→2`** | ✅ **原样保留**（不因升级被清） |
| `published_release_id` 非空计数 | 2 | **2** | — |

**结论**：0235 **只新增表**，不写任何行、不改 0234 列 ⇒ **无自动历史回填**（与迁移 docstring 的设计声明逐字一致）。

### 2.2 C1 ｜ 约束 / 索引 / 列 / comment

在 0235 状态下直接查系统目录：

```
=== 约束（pg_constraint, conrelid='business_object_release_publication'::regclass）===
fk_bo_release_publication_bo        | f | r | FOREIGN KEY (bo_code) REFERENCES business_object(code) ON DELETE RESTRICT
fk_bo_release_publication_release   | f | r | FOREIGN KEY (release_id) REFERENCES semantic_release(id) ON DELETE RESTRICT
pk_business_object_release_publication | p |   | PRIMARY KEY (bo_code, release_id)

=== 索引（pg_indexes）===
ix_bo_release_publication_release      | btree (release_id)
pk_business_object_release_publication | UNIQUE btree (bo_code, release_id)   ← 复合 PK

=== 列（information_schema.columns）===
bo_code       | character varying   | NO |  (无 default)
release_id    | bigint              | NO |  (无 default)
created_time  | timestamp with time zone | NO | now()

=== 表注释（obj_description）===
业务对象被哪些语义发布覆盖（每作用域一行；空=从未发布/未知）
```

✅ 与 `0235_business_object_release_publication.py` 的常量 `_COMMENT` **逐字一致**
（不一致会触发 `alembic check` 的「New upgrade operations」）。

### 2.3 C3 ｜ 0234 不受影响

| 观测点 | 值 | 判据 |
|---|---|---|
| `business_object.published_release_id` 列存在？ | **是** | 未被 0235 摘掉 |
| 类型 / 可空 / server_default | `bigint` / `YES` / **无** | 与 0234 契约一致（存量行 = 从未发布 ⇒ 必须可空、无默认） |
| `fk_business_object_published_release` 的 `confdeltype` | `r`（RESTRICT） | 未被 0235 改成 CASCADE |
| `ix_business_object_published_release` | **在** | 未被 0235 摘掉 |

### 2.4 C4 ｜ 可逆演练（0235 → 0234 → 0235）

在**关系表已有 2 行**的状态下降级（测「带数据降级」）：

| 步骤 | 结果 |
|---|---|
| 降级前 | `0235` / 187 表 / 关系表 **2 行** |
| `alembic downgrade 0234` | `Running downgrade 0235 -> 0234` → `0234` / **186 表** / 关系表**不存在**（0） |
| 0234 列与存量指针 | 列**仍在**；`PO→2`, `SUPPLIER→2` **完好** |
| 遗留行 | `business_object` = **6**、`semantic_release` = **2**（不丢） |
| 表清单 md5 | **回到 `d4936e482ed6a08609549a94977d9956`**（= §2.1 的 0234 快照，**逐字相同**） |
| `alembic upgrade head` | `Running upgrade 0234 -> 0235` → `0235` / **187 表** / 关系表 **0 行**（二次升级**仍不回填**） |

**结论**：**0235 ⇄ 0234 往返对称、可逆**；降级会丢掉关系表内容（覆盖关系属**派生数据**，下次激活重写），
与 0234 指针列降级后同样丢失的既有口径一致 ⇒ **降级影响 = 覆盖关系丢失，存量行与 0234 列不受影响**。

### 2.5 C5 ｜ 关系表负例（4 条）+ 幂等

| # | 负例 | 实测结果 |
|---|---|---|
| 1 | 直删**被 0234 列引用**的 `semantic_release` | ❌ 被拒：`violates foreign key constraint "fk_business_object_published_release" on table "business_object"` |
| 2 | 直删**被关系表引用**的 `business_object` | ❌ 被拒：`violates foreign key constraint "fk_bo_release_publication_bo" on table "business_object_release_publication"` |
| 3 | 直删**仅被关系表引用**（无 0234 指针）的 `semantic_release` | ❌ 被拒：`violates foreign key constraint "fk_bo_release_publication_release"` |
| 4 | 写入不存在的对象码 | ❌ 被拒：`Key (code)=(NO_SUCH_BO) is not present in table "business_object"` |
| 5 | 重复 `(bo_code, release_id)` | ❌ 被 PK 拒：`duplicate key value violates unique constraint "pk_business_object_release_publication"` |
| 6 | **`ON CONFLICT DO NOTHING` 重复写同一 `(bo, release)`** | ✅ **`INSERT 0 0`**（无新行，行数不变）⇒ 写路径**幂等**（与 `writePublishPointers` 的 `on_conflict_do_nothing(index_elements=["bo_code","release_id"])` 一致） |

### 2.6 0235 ⇄ 0233 往返（**干扰窗口的实体**）

`alembic downgrade 0233` 的窗口内直接查系统目录：

| 窗口内观测 | 值 | 含义 |
|---|---|---|
| `alembic_version` | `0233` | — |
| `business_object_release_publication` 存在？ | **0（不存在）** | ⚠️ 0235 表**从活库消失** |
| `business_object.published_release_id` 列存在？ | **0（不存在）** | ⚠️ 0234 列**从活库消失** |
| `business_object` 行数 | **6**（行不丢） | — |

`alembic upgrade head` 后：`0235` / 187 表 / `published_release_id` 非空计数 **0**（指针值丢，属派生数据）。

⇒ **这个窗口是 §4 干扰的物理成因**：窗口内任何碰 `business_object` 或关系表的
应用写/读路径都会拿到 `UndefinedColumnError` / `UndefinedObjectError`。

---

## 3. 真实路径（真实 PG + 完整 HTTP API 链路）

### 3.0 补验脚本

`scripts/test_q4_b02_0235_scope_verify.py`（本包产物，**6 例全绿**）。
运行方式见脚本头部注释；本包实测时复制到 `backend/app/tests/integration/` 执行、**跑完即删**
（`git status --short` 复核：工作区只剩本包产物目录）。

**运行命令与结果**：

```bash
cd backend
TEST_DATABASE_URL='postgresql+asyncpg://<user>:<pw>@localhost:5434/qa_metadata_test_q4b02' \
TEST_NEO4J_URI='bolt://localhost:7688' \
.venv/bin/python -m pytest app/tests/integration/test_q4_b02_0235_scope_verify.py \
  -v -p no:randomly --tb=short -s
```

```
test_write_path_relation_rows_match_read_path                PASSED
test_three_scope_overlap_archives_in_any_order                PASSED
test_unknown_is_not_promoted_to_published                     PASSED
test_legacy_single_pointer_fallback_when_relation_table_empty PASSED
test_rollback_copy_also_writes_relation_rows                  PASSED
test_relation_table_path_does_not_leak_to_unprivileged_role   PASSED
test_list_read_publish_info_is_single_union_all_query         PASSED
========================= 7 passed, 1 warning in 13.11s =========================
```

> 首次运行有 1 例红（`test_three_scope_overlap_archives_in_any_order`）——
> **原因在脚本自身**：QUALITY 域发布需要「该域切片非空」，而域切片的类由
> **切片内业务对象的 `headerClassName`** 播种（`app/services/semantic_domain_slice.py::sliceManifestByDomain`）。
> 修法 = 给对象加 `attachedDomainCodes: ["QUALITY"]`（挂附域），**不是产品缺陷**。
> 该过程已如实留档（本文档 §3.2 引用的最终脚本含该修正）。

### 3.1 C6 + C7 ｜ 写路径落行 ↔ 读路径逐对象一致

场景：全局发布 G 覆盖 `{A, B}`；域发布 D（PROCUREMENT）覆盖 `{A}`。

**写路径（关系表真实行）**：

```
bo_code | release_id
--------+-----------
B02OBJ01| <G>      ← 被全局 + 域两个发布覆盖 ⇒ 两行
B02OBJ01| <D>
B02OBJ02| <G>      ← 只被全局覆盖 ⇒ 一行
（无 B02OBJ03 行）  ← 未被任何发布覆盖 ⇒ 不落行
```

**写路径（0234 单指针照写，后写者赢）**：`B02OBJ01 → D`（域发布后激活）、`B02OBJ02 → G`、`B02OBJ03 → NULL`。

**读路径（`GET /api/v1/business-objects`）**：

| 对象 | `publishStatus` | `publishedReleaseId` | 与关系表一致？ |
|---|---|---|---|
| `B02OBJ01` | `PUBLISHED` | `<D>`（**域优先于全局**） | ✅ |
| `B02OBJ02` | `PUBLISHED` | `<G>` | ✅ |
| `B02OBJ03` | **`None`** | `None` | ✅（无覆盖行 ⇒ 未知） |

### 3.2 C9 ｜ 三作用域交叠（复刻 5433 真实形态）

场景：**全局（`domain_code=NULL`）+ PROCUREMENT 域 + QUALITY 域** 同时 ACTIVE 覆盖同一对象。

| 步骤 | `publishStatus` | `publishedReleaseId` | 判据 |
|---|---|---|---|
| 三作用域全部 ACTIVE | `PUBLISHED` | `<QUALITY 域>`（域优先；两域间取 releaseId 大者） | ✅ |
| 归档 QUALITY 域 | **`PUBLISHED`** | `<PROCUREMENT 域>` | ✅ 其余两个作用域仍 ACTIVE 覆盖 ⇒ **不得误报已归档** |
| 再归档 PROCUREMENT 域 | **`PUBLISHED`** | `<全局>` | ✅ 全局仍 ACTIVE 覆盖 ⇒ **不得误报已归档** |
| 最后归档全局 | **`ARCHIVED`** | — | ✅ 无任何 ACTIVE 覆盖 ⇒ 才派生「已归档」 |

⇒ 与决定书方案甲（**任一 ACTIVE 覆盖 ⇒ PUBLISHED；否则域优先于全局**）**逐条吻合**。

### 3.3 C10 ｜ 「未知」不回落成「已发布」

- 被发布覆盖的对象 ⇒ `PUBLISHED`。
- **未被任何发布覆盖**的对象 ⇒ `publishStatus = None`、`publishedReleaseId = None`、`publishedReleaseVersion = None`。
  ⇒ **不回落成「已发布」**，也不伪造成「未发布」（卡片按既有「待维护」回退）。

（既有回归 `test_legacy_row_is_not_inferred_from_manifest` 另证：**即使**对象的
主域已启用、**且**它确实在某条 ACTIVE 发布的 manifest 里，只要没有覆盖行 ⇒ 仍是「未知」，
**绝不从 manifest 成员关系推导**。）

### 3.4 C11 ｜ 0234 存量单指针回退（关系表空）

场景：激活一次发布后**手工清空关系表行**（模拟「迁移前已发布、迁移不回填」的存量形态），保留 0234 单指针。

⇒ 读侧 **`PUBLISHED`**，`publishedReleaseId = <该发布>`。
✅ **未因「关系表空」而把已知状态退化成未知** —— `UNION ALL` 的回退分支生效。

### 3.4b C12 ｜ 回滚副本也写关系行

| 观测点 | 值 |
|---|---|
| 关系表行 | `{(B02OBJ01, 原发布), (B02OBJ01, 副本)}` —— **副本也落行** |
| 原发布状态 | `ARCHIVED`（**不复活**） |
| 副本状态 | `ACTIVE` |
| 读侧 | `PUBLISHED`，`publishedReleaseId = <副本>` |

### 3.5 C8 ｜ 单条 UNION ALL（恰好 1 条 SELECT）

`before_cursor_execute` 事件计数（与既有回归同款手法）：
**读 `semantic_release` 的 SELECT 次数 = 1**（对象数 2 时；同一用例在对象数增加时仍为 1）。

实际发出的 SQL（`logs/b02-union-all-sql.log` 全文）：

```sql
SELECT business_object_release_publication.bo_code AS bo_code,
       semantic_release.id AS release_id, semantic_release.version AS version,
       semantic_release.status AS status, semantic_release.domain_code AS domain_code
  FROM business_object_release_publication
  JOIN semantic_release ON semantic_release.id = business_object_release_publication.release_id
 WHERE business_object_release_publication.bo_code IN ($1..$7)
UNION ALL
SELECT business_object.code AS bo_code,
       semantic_release.id AS release_id, semantic_release.version AS version,
       semantic_release.status AS status, semantic_release.domain_code AS domain_code
  FROM business_object
  JOIN semantic_release ON semantic_release.id = business_object.published_release_id
 WHERE business_object.code IN ($8..$14)
   AND NOT (EXISTS (SELECT business_object_release_publication.bo_code
                       FROM business_object_release_publication
                      WHERE business_object_release_publication.bo_code = business_object.code))
```

✅ **恰好 1 条**；含 `UNION ALL`；含关系表分支与 `NOT EXISTS` 存量回退分支
⇒ **「≤1 次批查」契约保持**（未退化成 2 条 SQL）。

### 3.6 C13 ｜ 既有回归不回归

见 §1：**20 passed** / **24 passed**（两文件同跑）/ 两种顺序均通过。

### 3.7 越权负例 ｜ 0235 关系表路径（任务书 §2.3「关联细节不可越权」）

#### 3.7.1 先复现「既有负例是否恒真」——**假设被推翻**

本包起初假设：既有 `test_business_object_publish_api.py::test_invisible_object_does_not_leak_publish_info`
在 0235 关系表路径上可能是**恒真断言**（若受限对象根本没有发布指针 / 覆盖行，
「不泄漏」就自动成立 ⇒ 覆盖为 0）。**按「先复现后修改」的纪律实测探针**（`logs/probe-existing-negative-precondition.log`）：

```
[探针] draft.manifest_json.businessObjects = ['B03PUBRESTRICTED', 'GR', 'IQC', 'MATERIAL', 'PO', 'SUPPLIER']
[探针] manifest 含受限对象？ True
[探针] 0235 关系表行 = [('B03PUBRESTRICTED', 1)]      ← 覆盖行**确实存在**
[探针] 0234 单指针 = 1 （draft.id = 1 ）                ← 指针**确实存在**
[探针] 无权角色可见对象数 = 0
[探针] 泄漏检查：版本号在响应中？ False
[探针] 泄漏检查：发布 id 在响应中？ False
```

⇒ **假设不成立**：既有用例的前置**确实成立**（`createDraft` 编译活库治理表 ⇒ 受限对象在 manifest 里
⇒ 激活时 0234 单指针与 **0235 关系行都写了**）⇒ **既有覆盖是实的，不存在恒真**。
⚠️ **本包不把「既有覆盖有缺口」写成结论** —— 实测否定了该假设。

#### 3.7.2 本包补的用例（价值在**防未来静默失效**，不是补空白）

补验脚本新增 `test_relation_table_path_does_not_leak_to_unprivileged_role`：

| 断言 | 内容 |
|---|---|
| **前置（写在用例内）** | 受限对象在 **0235 关系表里确有覆盖行** **且** **0234 单指针确有值** ⇒ 前置不成立时**本用例会红**，而不是静默通过 |
| 列表 | 无权角色（无任何数据源授权）看到的对象**不含**受限对象；响应体**不含**发布版本号 / 发布 id |
| 详情 | `GET /api/v1/business-objects/{code}` → **403**，且响应体**不含**对象码 / 版本号 / 发布 id |

**实测**：**PASSED**（7/7 全绿，13.11s）。

⇒ 结论：**0235 关系表不引入新的越权面**；读侧批查的 `bo_code.in_(codes)` 用的
本就是**已被权限过滤过的**行 ⇒ 关系表 join 不会放宽可见性（与实测一致）。

---

---

## 4. C14 ｜ 缺口 #21：0235 与 0233 往返的同库跨用例干扰（**实测**）

### 4.1 结论先行

| 问 | 答 |
|---|---|
| **干扰存在吗？** | **存在。**且形态比预想严重：**硬挂死（超时）+ schema 级失步**，不是单纯的断言假红。 |
| **是 0235 引入的吗？** | **不是。**对照实验 C1（**完全不含 alembic** 的两个文件并发同库）同样失败 ⇒ 根因是**「同库并发跑多个 pytest 进程」这一既有属性**（夹具每例 TRUNCATE 全库 + 长事务持锁）。0235/0233 往返只是把它**放大成架构级失步**。 |
| **影响哪些用例？** | 见 §4.3 清单（A 侧 1 个 + B 侧 6 个，共 **7 个用例**在并发下不可信）。 |
| **需要隔离库吗？** | **需要。**同库**同进程串行**安全（24 passed）；**同库跨进程并发**不安全 ⇒ **每个并发跑测的进程必须独占一个库**。CI 天然满足（每个 shard job 独立 PG 容器）。 |

### 4.2 实验设计

| 实验 | 内容 | 库 |
|---|---|---|
| **E1（顺序）** | 两文件**同进程串行**（A→B / B→A 两种顺序） | `qa_metadata_test_q4b02` |
| **E2（并发 · 0235 对照）** | 两文件**两进程并发**（`test_business_object_published_release_migration.py` ∥ `test_b01_publish_responsibility_regression.py`） | `qa_metadata_test_q4b02_race` |
| **E3（并发 · 无 alembic 对照 C1）** | `test_business_object_publish_api.py` ∥ **自身**（该文件**不含任何 alembic 调用**，`grep -c "_alembic"` = 0） | `qa_metadata_test_q4b02_race` |

**E2 原始日志**：`logs/race-run1-thread-timeout_{A,B}.log`（60s 线程超时）、`logs/race-run2-signal-timeout_{A,B}.log`（45s 信号超时，含完整 traceback）。
**E3 原始日志**：`logs/control-C1-no-alembic_{a,b}.log`。

### 4.3 E2 实测结果（并发 · 0235 对照）

**run 1（`--timeout=60 --timeout-method=thread`）**：两个进程**全部挂死**，人工终止后 DB 自愈回 `0235` / 187 表 / 关系表在。

**run 2（`--timeout=45 --timeout-method=signal`，可拿到完整失败原因）**：

| 侧 | 汇总 | 明细 |
|---|---|---|
| A（`test_business_object_published_release_migration.py`） | **1 failed, 3 passed**（53.04s，rc=1） | `test_0234_round_trip_keeps_business_object_rows` → `AssertionError: round-trip 丢了业务对象行`（`assert 0 == 1`）—— 另一进程的 TRUNCATE 在往返窗口内清了 `business_object` 行 |
| B（`test_b01_publish_responsibility_regression.py`） | **4 failed, 15 passed, 1 error**（68.48s，rc=1） | 见下表 |

B 侧 6 个受影响用例及其**根因**（原始 traceback 见 `logs/race-run2-signal-timeout_B.log`）：

| # | 用例 | 症状（原文） | 根因 |
|---|---|---|---|
| B1 | `TestB01Migration::test_head_is_0234_with_restrict_fk_and_index` | **setup ERROR**：`RuntimeError: Alembic upgrade head 失败: DuplicateColumnError: column "published_release_id" of relation "business_object" already exists` | A 的 downgrade 与 B 的 `_ensureSchema()` upgrade head 交叉 ⇒ **alembic_version 与实际 schema 失步** |
| B2 | `TestB01Migration::test_downgrade_to_0233_then_upgrade_is_lossless` | **Timeout（>45s，硬挂死）**；栈顶停在 `test_business_object_published_release_migration.py:38 _roundTripTo → _alembic downgrade` | alembic 子进程等 `ACCESS EXCLUSIVE` 永不释放 |
| B3 | `TestB01Migration::test_migration_writes_no_rows` | `RuntimeError: alembic downgrade 0233 失败（rc=1）: UndefinedObjectError: index "ix_bo_release_publication_release" does not exist [SQL: DROP INDEX ix_bo_release_publication_release]` | **0235 表已被另一进程摘掉**，但本进程 `alembic_version` 仍记 0235 ⇒ 迁移脚本与库状态失步 |
| B4 | `TestB01PublishStatusMatrix::test_active_release_derives_published` | `UndefinedColumnError: column "published_release_id" of relation "business_object" does not exist`（`INSERT INTO business_object …`） | **0233 窗口内**（0234 列被摘）写 `business_object` 失败 |
| B5 | `TestB01PublishStatusMatrix::test_archived_release_derives_archived` | `DeadlockDetectedError: deadlock detected`（`INSERT INTO audit_log …`） | 应用写路径（`RowExclusiveLock`）与 alembic 的 `AccessExclusiveLock` 互等 |
| B6 | （同 B5 的另一处） | `DeadlockDetectedError: Process 67766 waits for RowExclusiveLock … blocked by process 67767` | 同上 |

**锁等待图（实测抓取，run 1 期间）**：

```
blocked_pid | blocker_pids | blocked_query
       67332 | {67325}      | TRUNCATE TABLE public."agent_access_policy", …      ← B 的夹具清库
       67339 | {67332}      | SELECT business_object.code, …                       ← B 的读路径（排在 TRUNCATE 之后）
（67325 = A 侧 SQLAlchemy 会话，idle in transaction，持 business_object 的 ACCESS SHARE）
```

⇒ A 的 alembic 子进程需要 `ACCESS EXCLUSIVE`，被 B 的 `TRUNCATE` 排在队尾 ⇒ **互相等待 ⇒ 死等**
（与 `test_b01_publish_responsibility_regression.py::_alembicSafe` 的注释「本包首次跑测就撞了这个：迁移用例挂死」**同型**）。

**竞态结束后的库状态**：**自愈**（两侧 `finally: alembic upgrade head` 均执行）⇒ `0235` / 187 表 / 0234 列在 / 关系表在 / `business_object` 6 行。
⇒ 失步是**窗口内**的，窗口过后可恢复；但**窗口内的失败是真失败**（不可当作 flaky 忽略）。

### 4.4 E3 实测结果（并发 · 无 alembic 对照 C1）

`test_business_object_publish_api.py`（**无任何 alembic 调用**）∥ 自身，同一库：

| 进程 | 汇总 | 代表性失败 |
|---|---|---|
| C1a | **5 failed, 4 passed**（72.47s，rc=1） | `UniqueViolationError: duplicate key value violates unique constraint "uq_ontology_class_name_version"`；`KeyError: 'B03PUBARCH'`；`Timeout (>60s)` |
| C1b | **4 failed, 2 passed, 3 errors**（69.94s，rc=1） | `DeadlockDetectedError`；`UniqueViolationError: … "uq_feature_rule_scope_code"`；`AssertionError: {"success":false,"error":"业务对象「B03PUBDETAIL」不存在"}` |

⇒ **即使完全不涉及 alembic / 0235 / 0233，并发同库也一样红。**

### 4.5 归因结论（**这才是可行动的结论**）

| 层面 | 结论 |
|---|---|
| **触发条件** | **同一个库上同时跑 ≥2 个 pytest 进程**（不论是否含迁移往返）。 |
| **既有根因** | 集成夹具**每例 TRUNCATE 全库**（`app/tests/_pg_support.py::_truncateAll`）⇒ 跨进程互相清数据；加上会话长事务持 `ACCESS SHARE` ⇒ `TRUNCATE`（`ACCESS EXCLUSIVE`）与 DDL 互等。 |
| **0235/0233 往返的额外放大** | 迁移窗口内 `business_object_release_publication` 表与 `business_object.published_release_id` 列**从活库消失**（§2.6）⇒ ① 应用写/读路径直接 `UndefinedColumnError`；② 两个进程的 alembic 相互把 `alembic_version` 写成与实际 schema 不一致 ⇒ `DuplicateColumnError` / `DROP INDEX … does not exist`。 |
| **是否需要隔离库** | **需要。**每个并发跑测的进程必须**独占一个 `qa_metadata_test*` 库**。这与仓内既有结论一致（「同机只允许一个包跑 pytest」）。 |
| **CI 是否受影响** | **不受影响**：CI 的 integration 分片是 **matrix 4 个独立 job，各自带独立 `postgres:16-alpine` service 容器**（`.github/workflows/ci.yml` 的 `backend-integration.services.postgres`）⇒ 不同 shard 不同库。<br>且本包两个文件按「排序后下标 mod 4」分别落在**不同 shard**（`test_b01_publish_responsibility_regression.py` = 排序第 74 位 → 0-based 73 → **shard 1**；`test_business_object_published_release_migration.py` = 第 88 位 → 0-based 87 → **shard 3**）⇒ **同一 job 内也不会同库并发**。 |
| **对 5433 的影响** | **无**（5433 只读；且集成夹具会 TRUNCATE 全库 ⇒ 生产库**绝不可**用于跑测）。 |

### 4.6 建议（**不在本包实施**，登记给下游）

1. **短期（无需改代码）**：本地并发跑测 ⇒ **一个库一个进程**；本包已按此执行（`q4b02` / `q4b02_mig` / `q4b02_race` 三库分开）。
2. **中期（可选，需另开包）**：给 `_alembic` 加 **`lock_timeout`**（如 `SET lock_timeout = '10s'`），
   让「拿不到锁」变成**快速失败**而非无限挂死；这是**通用加固**，与 0235 无关。
3. **长期（可选）**：把「迁移往返」类用例迁到**专用的一次性库**（每次跑新建/销毁），
   消除「窗口内活库 schema 不完整」这一类失败源。
4. ⚠️ **不建议**为绕开本发现而改 `test_business_object_published_release_migration.py` 的 `_PREV_REVISION`
   或 0235 的迁移脚本 —— **那是给产品让路换测试**，方向相反。

---

## 5. CI 证据核销

| 项 | 值 |
|---|---|
| run | `52788060042` attempt 2，`conclusion=success`（`gh run view`） |
| backend/frontend job | `integration shard 0..3` = success ×4；`unit shard 0..3` = success ×4；`Frontend / typecheck + coverage` = success ⇒ **9/9** |
| `merge-gate / failure-set-diff` | **failure** ⇒ **不在本包裁决范围**（归 Q4-B04；且 workflow_dispatch 类 run 本身不触发 merge-gate 判定） |
| 该 run 的 head SHA | `dba1b06a`（PR #403 头；**非 main 祖先** —— #403 被 squash 合入为 `79c0e598`） |
| **可核销性** | `dba1b06a` 与本包基点 `d9d1ffcd` 之间，**5 个关键文件逐字相同**（`git diff --stat` 空）⇒ CI 证据**按内容**适用于本包 |

---

## 6. C16 ｜ 隔离迁移结果 vs 目标部署状态（**分列**）

| 栏 | 环境 | 状态 | 证据 |
|---|---|---|---|
| **A. 隔离演练** | `qa_metadata_test_q4b02_mig`（5434 副本） | 0235 ⇄ 0234 往返**对称可逆**；表清单 md5 回到 `d4936e48…`；**无自动回填**；关系表降级后为 0 行 | §2.1–§2.6 |
| **B. 本包测试库** | `qa_metadata_test_q4b02`（5434） | `alembic_version=0235` / 187 表 / `business_object_release_publication` 存在（用例跑完被夹具清空） | §1、§3 |
| **C. 目标部署（5433）** | `qa_metadata`（5433，dev/prod 同库） | `alembic_version=0235` / **193 表** / `business_object` 10 / `semantic_release` 9 / **关系表 0 行** / `published_release_id` 非空 0 / 两 FK 均 RESTRICT / 索引在 | `baseline.md` §3 |
| **D. 运行中的后端** | `qa-backend` + 两个 worker | 三者 Image ID 一致 `9e55e022a071`；容器内 `alembic current` = **0235 (head)**；`/api/v1/health` = **200** | `baseline.md` §2 |

⚠️ A/B 与 C/D **不可互相替代**：C 是**目标库的真实状态**，D 是**运行态**；
A 是**迁移可逆性的演练**，B 是**功能验证的载体**。

---

## 7. 失败 / 不确定项（如实登记）

| # | 项 | 性质 | 状态 | 责任 |
|---|---|---|---|---|
| F1 | 并发同库 ⇒ 死锁 + schema 失步（§4） | **实测存在的失败模式** | **已定位根因 + 已给隔离库口径**；通用加固（`lock_timeout`）**未实施**（超出本包授权） | Q4-B04 / 平台侧 |
| F2 | 补验脚本首跑 1 例红（QUALITY 域切片为空 409） | **脚本自身造数缺陷**，非产品缺陷 | **已修并复跑通过** | 本包 |
| F3 | 5433 上「修复生效后的真实读回」不可观测 | **数据治理缺口（B03-6）** | **待验**（等下一次发布激活；补录需单独授权，**禁止**按 manifest 自动回填） | B03-6 / 数据治理 |
| F4 | `merge-gate / failure-set-diff` = failure | 闸门 job | **不在本包范围** | Q4-B04 |
| F5 | C01 卡片契约复核 | 历史缺口 #20 | **不在本包** | Q4-C01 / C02 |
| F6 | 生产环境（5433）上 0235 的**写路径**从未被真实触发（关系表 0 行） | **只读授权下的必然结果** | **待验**（需发布动作授权，本包不代为触发） | 发布负责人 |
