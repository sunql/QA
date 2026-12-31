# Q4-B02 · summary ｜ 0235 多作用域发布状态验证

**状态：DONE_WITH_CONCERNS**
**候选**：`d9d1ffcdb18101d5ddc3e895636043ad7af8c738`（分支 `feat/q4-b02-0235-verify`，基点 = 派单时 main）
**性质**：**在途复验**（只出证据，不改产品、不重建表、不另加平行迁移）

---

## 1. 核心结论

1. **迁移兼容性：PASS。** 隔离 PG 副本上 0235 ⇄ 0234 往返**对称可逆**（表清单 md5 回到同一值）；
   复合 PK `(bo_code, release_id)`、两侧 FK **RESTRICT**、索引 `ix_bo_release_publication_release`、
   `created_time` server_default `now()`、表 comment 与迁移常量逐字一致 —— **全部实测通过**。
   **无自动历史回填**（升级前后关系表恒 0 行、存量 `published_release_id` 原样保留、遗留行不丢）。

2. **真实路径：PASS。** 写路径（`writePublishPointers`）与读路径（`resolvePublishInfos`）在
   **真实 PostgreSQL + 完整 HTTP API 链路**上**逐对象一致**；读侧**恰好 1 条 SELECT**
   （单条 `UNION ALL`：关系表 ∪ 0234 存量单指针回退，`NOT EXISTS` 判回退），
   **≤1 次批查契约保持**。

3. **多作用域交叠：PASS。** 三作用域（全局 + 两域）同时 ACTIVE 覆盖同一对象 ⇒ `PUBLISHED`；
   归档**任意一个**域仍 `PUBLISHED`；归档**第二个**域仍 `PUBLISHED`；**最后**归档全局才 `ARCHIVED`
   ⇒ 与已签决定书方案甲**逐条吻合**。

4. **「未知」语义：PASS。** 无覆盖行 ⇒ `publishStatus = None`（**不回落成「已发布」**，
   也不伪造成「未发布」）；关系表空但 0234 单指针有值 ⇒ **回退到单指针**（不退化成未知）。

5. **缺口 #21（0235 × 0233 往返同库干扰）：实测存在，且比预想严重 —— 但根因不是 0235。**
   - 同库**同进程串行**：**安全**（两文件两顺序均 **24 passed**）。
   - 同库**跨进程并发**：**不安全** —— 实测**硬挂死（超时）+ schema 级失步**
     （`DuplicateColumnError` / `DROP INDEX … does not exist` / `UndefinedColumnError` / `DeadlockDetectedError`），
     共 **7 个用例**受影响（A 侧 1 + B 侧 6）。
   - **对照实验**（两个**完全不含 alembic** 的文件并发同库）**同样红**
     ⇒ 根因是「**同库并发跑多个 pytest 进程**」这一既有属性（夹具每例 TRUNCATE 全库 + 长事务持锁），
     **0235/0233 往返只是把它放大成架构级失步**。
   - **结论：需要隔离库**（一个并发跑测进程独占一个 `qa_metadata_test*` 库）。
     CI **天然满足**（4 个 shard job 各带独立 PG service 容器；且本包两个文件分落 **shard 1 / shard 3**）。

6. **越权面：PASS。** 0235 关系表**不引入新的越权面** —— 读侧批查的 `bo_code.in_(codes)`
   用的本就是**已被权限过滤过**的行。
   ⚠️ **本包起初假设「既有越权负例在 0235 路径上可能恒真（覆盖为 0）」，
   按「先复现后修改」实测探针后该假设被推翻**（受限对象的覆盖行与单指针**确实存在**）
   ⇒ **既有覆盖有效**，本包**未**把它写成「缺口」；补的是「把前置写进断言」的加固用例（防未来静默失效）。

7. **5433 只读核对：PASS，且暴露一项必须如实说明的事实。**
   `alembic_version=0235` / 193 表 / `business_object` 10 / `semantic_release` 9 /
   **关系表 0 行** / `published_release_id` 非空 **0** / 两 FK 均 RESTRICT / 索引在。
   ⇒ **5433 上 10 个对象当前的 `publishStatus` 全部是「未知」** ——
   **不是「修好了」，而是「所有指针都空」**；0235 的修复要等**下一次发布激活**才可观测。
   已实测并留档的多作用域 ACTIVE 覆盖形态（复刻原包复现记录）：**6 个对象各被 3 个 ACTIVE 作用域覆盖**
   （`{NULL(全局), ASSET, PROCUREMENT}`）。

---

## 2. 测试与核查摘要

| 范围 | 结果 | 库 | 退出码 |
|---|---|---|---|
| `test_b01_publish_responsibility_regression.py`（20 例） | **20 passed**（27.75s） | `qa_metadata_test_q4b02` | 0 |
| `test_business_object_published_release_migration.py`（4 例） | **4 passed**（7.90s） | 同上 | 0 |
| 两文件同跑（顺序 A→B） | **24 passed**（31.39s） | 同上 | 0 |
| 两文件同跑（顺序 B→A） | **24 passed** | 同上 | 0 |
| **本包补验脚本 7 例**（写读一致 / 三作用域交叠 / 未知不回落 / 存量回退 / 回滚副本 / **越权负例** / 单条 UNION ALL） | **7 passed**（13.11s） | 同上 | 0 |
| **原包 48 项口径**（B01 回归 + publish_api + unit publish） | **48 passed**（43.66s）—— 与原包逐字一致 | `qa_metadata_test_q4b02` | 0 |
| **原包 25 项 CI 守卫**（`test_b03_pg_reset.py`，`QA_TEST_PG_RESET=selective`） | **25 passed**（49.22s） | `qa_metadata_test`（规范库名） | 0 |
| **原包 73 项合并验证**（4 文件） | **73 passed**（74.34s）—— **与原包逐字一致，无差异** | `qa_metadata_test`（规范库名） | 0 |
| 迁移往返演练（0234→0235→0234→0235）+ 4 条 FK/PK 负例 + `ON CONFLICT` 幂等 | 全部符合预期 | `qa_metadata_test_q4b02_mig` | 0 |
| **并发干扰实验 E2**（两文件并发同库） | A：**1 failed, 3 passed**；B：**4 failed, 15 passed, 1 error**（含 1 例 45s 超时挂死） | `qa_metadata_test_q4b02_race` | 1 / 1 |
| **对照实验 E3**（两个无 alembic 文件并发同库） | a：**5 failed, 4 passed**；b：**4 failed, 2 passed, 3 errors** | 同上 | 1 / 1 |
| 5433 只读核对 | 9 项观测全部记录 | `qa_metadata`（5433，**只读**） | 0 |
| 运行态后端 | 三消费者 Image ID 一致 `9e55e022a071`；容器内 `alembic current` = **0235 (head)**；`/api/v1/health` = **200** | — | 0 |
| CI 核销 | run `52788060042` attempt 2，**9/9** success；`dba1b06a` 与本包基点的 5 个关键文件**逐字相同** | — | — |

---

## 3. 逐项验收登记（任务书 §6 模板）

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| §2.1 隔离副本 0234→0235 | `d9d1ffcd` / `qa-system-backend:nav-1231-0235` | 规则版本 = 决定书方案甲（2026-12-30 已签 2/2） | `alembic upgrade head`（`DATABASE_URL` 指副本）⇒ 期望 187 表 / 关系表 0 行 / 存量指针保留 | 全部符合，rc=0 | `verification.md` §2.1 | **PASS** ｜ 复核人：本包执行者；复验条件：换任一 `qa_metadata_test*` 副本重跑同命令 |
| §2.1 约束 / 索引 / 可逆 | 同上 | 同上 | `pg_constraint` / `pg_indexes` / 表清单 md5 ⇒ 期望 RESTRICT ×2 + 复合 PK + 索引；往返 md5 相同 | 全部符合，rc=0 | `verification.md` §2.2–§2.5 | **PASS** |
| §2.2 既有回归 48 项口径 | 同上 | 同上 | 原包 3 文件 ⇒ 期望 48 passed | **48 passed**，rc=0 | `verification.md` §1.1 | **PASS**（**与原包逐字一致**；另 25 + 73 亦逐字复现） |
| §3.1 保留原 48 项报告与实际重跑差异 | 同上 | 同上 | 复跑 48 / 25 / 73 ⇒ 期望与原包无差异 | **48 / 25 / 73 passed**，与原包**无差异** | `verification.md` §1.1 | **PASS**；**唯一差异** = `test_b03_pg_reset.py` 有一条**库名硬编码**前置（专用库名 ≠ `qa_metadata_test` ⇒ 该例红）；换规范库名即 **25 passed** ⇒ **非回归**（`verification.md` §1.1.1） |
| §2.2 三作用域交叠 / 回滚复制 / 空关系回退 | 同上 | 同上 | 补验脚本 6 例 ⇒ 期望交叠派生正确、未知不回落、回退生效 | **6 passed**，rc=0 | `verification.md` §3 | **PASS** |
| §2.2 **并发** | 同上 | 同上 | 两文件并发同库 ⇒ 期望「可判定」 | **实测：硬挂死 + schema 失步**（A 1 failed / B 4 failed + 1 error + 1 超时） | `verification.md` §4、`logs/race-run*.log` | **⚠️ 干扰存在** ｜ 根因 = 同库并发（**非 0235 引入**）｜ **需隔离库** ｜ 责任：Q4-B04 / 平台侧（`lock_timeout` 加固未实施） |
| §2.3 写路径 vs 读路径 | 同上 | 同上 | 激活 → 查关系表 → 查列表 ⇒ 期望逐对象一致 | 一致，rc=0 | `verification.md` §3.1 | **PASS** |
| §2.3 权限越权项 | 同上 | 同上 | 0235 关系表路径不得越权；**先实测既有负例是否恒真** | **既有负例前置成立**（覆盖行 + 指针都在）⇒ **覆盖有效、非恒真**；本包补 1 例把**前置写进断言** ⇒ **PASS** | `verification.md` §3.7、`logs/probe-existing-negative-precondition.log` | **PASS**（⚠️ 本包**未**把「既有覆盖有缺口」写成结论 —— 实测否定了该假设） |
| §3.1 批量查询不逐对象访问 | 同上 | 同上 | `before_cursor_execute` 计数 ⇒ 期望恰好 1 条 | **1 条**（含 UNION ALL + NOT EXISTS） | `verification.md` §3.5、`logs/b02-union-all-sql.log` | **PASS** |
| §3.2 历史未知值不伪造 | 同上 | 同上 | 无覆盖行 ⇒ 期望 `None` | `None`，rc=0 | `verification.md` §3.3 | **PASS** |
| §3.2 隔离迁移与目标部署状态分列 | 同上 | 同上 | 四栏分列 | 已分列 | `verification.md` §6 | **PASS** |
| §5 降级影响 + 关系数据快照 | 同上 | 同上 | 副本上降级 ⇒ 期望关系表丢、0234 列与存量指针完好、行不丢 | 符合，rc=0 | `verification.md` §2.4、`rollback.md` §2 | **PASS**（5433 未演练降级 —— 只读授权） |
| §6 5433 只读核对 | 同上 | 5433 数据版本 = 2026-12-31 应用 0235 后 | 9 项 SELECT | 全部记录 | `baseline.md` §3 | **PASS**；但**须注意**：5433 当前全部「未知」（B03-6 缺口） |

---

## 4. 交 Q4-C01 的内容（真实对象编号 / 状态矩阵 / 迁移日志）

### 4.1 真实对象编号（本包补验脚本专用，与生产码不冲突）

| 编号 | 主域 | 附域 | 说明 |
|---|---|---|---|
| `B02OBJ01` | PROCUREMENT | **QUALITY** | 三作用域交叠用例的承载对象（附域 QUALITY 是为了让 QUALITY 域切片非空） |
| `B02OBJ02` | PROCUREMENT | — | 只被全局发布覆盖 |
| `B02OBJ03` | QUALITY | — | **不被任何发布覆盖** ⇒ 「未知」用例的承载对象 |

### 4.2 状态矩阵（本包实测结果）

| 场景 | 覆盖行 | `publishStatus` | `publishedReleaseId` |
|---|---|---|---|
| 全局 ACTIVE 覆盖 A | (A, G) | `PUBLISHED` | G |
| 全局 + 域 ACTIVE 覆盖 A | (A, G), (A, D) | `PUBLISHED` | **D**（域优先） |
| 三作用域 ACTIVE 覆盖 A | (A, G), (A, D1), (A, D2) | `PUBLISHED` | **D2**（两域取 releaseId 大者） |
| 归档 D2（D1、G 仍 ACTIVE） | 同上 | `PUBLISHED` | D1 |
| 归档 D1（G 仍 ACTIVE） | 同上 | `PUBLISHED` | G |
| 归档 G（三者全 ARCHIVED） | 同上 | `ARCHIVED` | G（指针所指已归档） |
| 关系表空 + 0234 单指针有值 | （无行） | `PUBLISHED` | 单指针所指 |
| 关系表空 + 单指针空 | （无行） | **`None`** | `None` |
| 回滚副本 | (A, 原), (A, 副本) | `PUBLISHED` | 副本（原保持 ARCHIVED） |

### 4.3 迁移日志（本包实跑摘录）

```
Running downgrade 0235 -> 0234, 0235：业务对象**多作用域发布指针**（B01-F1 · 修 D-B01-01）。
Running downgrade 0234 -> 0233, 0234：business_object**发布指针**（UI-B03 · V1.3 NAV）。
Running upgrade  0234 -> 0235, 0235：业务对象**多作用域发布指针**（B01-F1 · 修 D-B01-01）。
```

### 4.4 C01 需要复拍的交互

- 对象卡片在「全局发布 + 域发布同时覆盖」时的 `publishStatus`（应恒为「已发布」）；
- 归档域发布后卡片**不应**翻成「已归档」（这是 D-B01-01 的原症状）；
- 「未知」态的卡片回退文案（`nav05.objectCard.pending`）。

---

## 5. 交 Q4-B04 的版本兼容结论

| 项 | 结论 |
|---|---|
| **版本兼容** | 0235 与 0234 / 0233 **可逆**（隔离副本实跑）：0235 ⇄ 0234 表清单 md5 回到同值；0235 → 0233 → 0235 行不丢、指针值丢（派生数据，下次激活重写）。**未发现不可逆点**。 |
| **对 CI 的影响** | **无**。本包**未新增** `backend/app/tests/` 文件 ⇒ integration 分片归属（排序后下标 mod 4）**不变** ⇒ CI 面无位移。 |
| **CI 证据** | run `52788060042` attempt 2：backend/frontend **9/9 success**。⚠️ `merge-gate / failure-set-diff` = **failure**（**不在本包裁决范围**）。 |
| **血缘注意** | CI head `dba1b06a` **不是 main 祖先**（#403 squash 合入为 `79c0e598`）；但它与本包基点 `d9d1ffcd` 的 5 个关键文件**逐字相同** ⇒ **按内容可核销**。 |
| **缺口 #21 结论** | 干扰**存在**（并发同库 ⇒ 死锁 + schema 失步，7 个用例受影响）；**根因非 0235**（无 alembic 对照实验同样红）；**需隔离库**；CI 天然满足（每 shard 独立 PG 容器 + 两文件分落 shard 1 / shard 3）。**通用加固（`lock_timeout`）未实施** —— 超出本包授权，建议另开包。 |
| **本包对锁版的影响** | **无阻塞项**。0235 已合并、5433 已应用、运行态镜像一致。唯一「待验」是 B03-6（5433 存量指针缺失 ⇒ 全部「未知」），属**数据治理**而非**版本兼容**。 |

---

## 6. concerns（**如实登记，不代签**）

| # | concern | 性质 | 状态 / 责任 |
|---|---|---|---|
| **C1** | **同库跨进程并发跑测 ⇒ 死锁 + schema 级失步**（7 个用例受影响，含 1 例硬挂死） | 实测存在的失败模式 | 已定位根因 + 已给隔离库口径；**通用加固未实施** ｜ Q4-B04 / 平台侧 |
| **C2** | **5433 上 10 个对象的 `publishStatus` 目前全部为「未知」**（关系表 0 行 + 指针全空） | **不是缺陷，是 B03-6 数据治理缺口**；但**必须防止被误读为「修复已在 5433 生效」** | **待验**（等下一次发布激活）｜ B03-6 / 数据治理；补录需单独授权，**禁止**按 manifest 自动回填 |
| **C3** | 5433 上 0235 的**写路径从未被真实触发**（关系表 0 行 ⇒ 写路径在生产态未被验证过） | 只读授权下的必然结果 | **待验**（需发布动作授权；本包不代为触发）｜ 发布负责人 |
| **C4** | `merge-gate / failure-set-diff` = failure | 闸门 job | **不在本包范围** ｜ Q4-B04 |
| **C5** | C01 卡片契约复核（历史缺口 #20） | UI 证据 | **不在本包** ｜ Q4-C01 / C02 |
| **C6** | 补验脚本未进 `backend/app/tests/`（避免改动 CI 分片面） | 有意的取舍 | 脚本存于本包 `scripts/`，头部写明复跑命令；**复核者需复制到 `backend/app/tests/integration/` 再跑** |
| **C7** | 5433 的**降级路径未实跑**（只读授权） | 授权边界 | 已在**等价隔离副本**实测；5433 上的等价性**未 100% 实跑** ｜ 需降级授权时再验 |
| **C9** | 曾假设「既有越权负例在 0235 路径上可能恒真（覆盖为 0）」 | **假设已被实测推翻**（前置成立：覆盖行 + 单指针都存在） | 已按「先复现后修改」处理：先跑探针推翻假设，**未**据此写「缺口」结论 ｜ 本包补的是「前置写进断言」的加固用例（7/7 绿） |
| **C8** | `test_b03_pg_reset.py` 有 1 例**库名硬编码**前置（要求 `current_database() == "qa_metadata_test"`）⇒ 用**专用库名**跑会红 | **测试环境前置，非回归**（换规范库名即 25 passed） | 已定位并留档 ｜ 提醒下游：凡用**非规范库名**跑该文件者，**不要据此判回归**（`verification.md` §1.1.1） |

---

## 7. 交付物清单

```
Harness/changes/2026-12-31-q4-b02-0235-verify/
├── baseline.md      基线：git/环境/5433 只读/多作用域覆盖形态/CI 血缘
├── design.md        验证设计：判据表 C1–C16、拓扑、存放决策、已知不确定项
├── tasks.md         任务书步骤逐条落地 + 原包遗留项闭合情况 + 纪律边界
├── verification.md  实测：迁移兼容性 / 真实路径 / 交叠 / 未知 / **并发干扰实测**
├── rollback.md      本包回退（无）+ 0235 降级实测影响 + 5433 锚点与顺序
├── summary.md       本文件
├── scripts/
│   └── test_q4_b02_0235_scope_verify.py   补验脚本（7 例，头部含复跑命令）
└── logs/
    ├── b02-union-all-sql.log                       单条 UNION ALL 全文
    ├── probe-existing-negative-precondition.log     探针：既有越权负例的前置是否恒真
    ├── race-run1-thread-timeout_{A,B}.log          并发实验 run1（60s 线程超时）
    ├── race-run2-signal-timeout_{A,B}.log          并发实验 run2（45s 信号超时，含完整 traceback）
    └── control-C1-no-alembic_{a,b}.log             对照实验（无 alembic 并发）
```

**提交**：仅本目录（`git add Harness/changes/2026-12-31-q4-b02-0235-verify/`）。
**不推 main、不开 PR、不代签任何签署栏。**

⚠️ **`git diff --check` 会对 `logs/` 下的 2 处尾随空格报 warning —— 这是**刻意保留**的**：
`logs/` 是**原始日志**（pytest 原样输出），改写即破坏证据完整性。
仓内已有 **14 个**已提交 log 存在同样的尾随空格（例：`Harness/changes/2026-12-16-v13-d02-ont-01/evidence/coverage-frontend.log`）⇒ 沿用既有惯例。
六个 `.md` 与 `scripts/` 下**无**尾随空格。
