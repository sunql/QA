# V1.5.2 C3 · ONT-09 导入确认到草稿发布 · 基线（baseline / T01 差异表）

- **日期**：2026-12-27
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-c3`
- **分支**：`feat/v152-c3`（未 rebase / 未 merge / 未 checkout main）
- **基线提交**：`a625768c4a7218edf1218608d3e6e5e6c5c1f316`（= 开工时 `origin/main`）
  - 已含第 1 批 C1 INT-02 合并：`a7791984`（迁移 `0233`、`knowledge-drafts` 统一草稿 / `preflight` / `revoke` / `SEMANTIC_RELATION` / 投影记账）
  - 已含第 1 批其余合并：`2eeb3e91`（B1）、`7c16ff65`（A1）、`c136c622`（A2）、`a625768c`（B5）
- **迁移头**：`0233 (head)`（`alembic heads` 实跑；本包**不新增 / 不修改迁移**）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/C_知识与本体/C3_ONT-09_导入确认到草稿发布.md`
- **同主题旧归档**：`Harness/changes/2026-12-22-v15-ont09/`（V1.5.1 模板预检部分；本包为 V1.5.2 增量收口，不覆盖旧归档）
- **C1 下游契约**：`Harness/changes/2026-12-27-v152-int-02/draft-contract.json`（`v152-int02/1.0`）

## 1. 环境 / 开关 / 角色

| 项 | 值 |
|---|---|
| PostgreSQL | 独立测试库 `qa_metadata_test_v152_c3`（`localhost:5434`，`qa_user`；**不碰 5433 的 `qa_metadata` 生产库**） |
| Neo4j | `bolt://localhost:7688`（测试实例；不碰生产 7687） |
| Milvus | 逻辑库 `MILVUS_TEST_DB_NAME=qa_v152_c3`（本包不依赖 Milvus 断言；本体写 API 后台同步 best-effort） |
| 开关 | `ENABLE_KNOWLEDGE_DRAFT`（默认 **false**；测试显式 true）、`ENABLE_SEMANTIC_RELEASE`（默认 **false**；测试显式 true） |
| 角色（stub 头） | `X-User-Roles: admin`（`ont09-admin`/`ont09-admin-2`）+ `user`（`ont09-user`）；部门 `dept-a`/`dept-b` |
| 串行执行 | 全部 pytest 经 `python3 /tmp/qa_pytest_lock.py ...`（同机同一时刻仅一个 pytest） |
| 真实数据库 | 真实 PostgreSQL + 完整 API 链路（`_pg_support.pgApiClient` + ASGI 传输）；不使用 sqlite、不直调 service 替代 |
| 生产 | 未连接 / 未部署 / 未写任何生产行；生产现状 = `unknown` |

## 2. 基线实跑（开工前）

| 套件 | 命令 / 结果 | 退出码 |
|---|---|---|
| 既有 ONT-09 预检测试 | `pytest -q -p no:randomly app/tests/integration/test_v15_ont_09_template_preview.py` → **12 passed**（18.77s） | 0 |
| 迁移头 | `alembic heads` → `0233 (head)` | 0 |

## 3. 差异表（对照 §4 C01–C09）

| 编号 | 处置 | 基线现状 | 本包处置 / 交接 | 来源 / 责任人 |
|---|---|---|---|---|
| ONT-09.C01 | 复 | **已满足**：未知版本 / 缺必填列 / 重复编码给出 file/sheet/row/column/field/fixHint；预览零写入 | 引用旧证据 + 补 apply 拒绝非法模板（422 `ONT09_TEMPLATE_INVALID`） | 旧归档 `2026-12-22-v15-ont09` / C3 补测 |
| ONT-09.C02 | 复 | **已满足**：乱序父子可解析（父先序）；缺引用 / 循环继承定位原行；预览零写入 | 引用旧证据；apply 复用同一预检并 fail-closed | 旧归档 / C3 |
| ONT-09.C03 | 改 | **缺能力**：`apply` 恒 409 `ONT09_DRAFT_WRITE_PENDING_INT02`，无撤权/修订/基线重验与审计 | 本包补齐：`apply → 统一草稿（openDraft）`；权限（admin）+ 输入/预览摘要 + 基线号 + 修订重验；拒绝写审计；零半成品 | C3（依赖 C1） |
| ONT-09.C04 | 联 | 预览幂等/缺行不删已有；**缺**草稿写入幂等 | 本包补：同文件重复提交幂等（新增 0 行）；缺行仍不删；R4 起 CLASS 发布落治理表（PROPERTY/JOIN 仍单列，见 C1-3） | C3 + C1（R4） |
| ONT-09.C05 | 联 | 旧证据以 admin CRUD 模拟重建；**缺**经统一草稿发布重建 | R4 起 CLASS 草稿发布落 `ontology_class` ⇒ 类空库重建再导出通过；含 PROPERTY/JOIN 完整模板仍受 C1-3 限制（单列） | C3（R4 部分） |
| ONT-09.C06 | 改 | **缺**：无写入路径，中断重试不可判定 | 本包补齐：中断零半成品（异常回滚 + 审计）；重试成功；发布后重放返回 `PUBLISHED` 幂等，不重复发布 | C3 |
| ONT-09.C07 | 联 | 非 admin 403 / 依赖不可用 409 已有；导出权限收窄已有 | 本包：开关关闭 `apply → 409 ONT09_DRAFT_DISABLED`（预览仍可用）；上游异常显式 409 不报成功；导出收窄引用旧证据 | C3 + 旧证据 |
| ONT-09.C08 | 改 | **缺**：无草稿可撤销 | 本包：按 `draftKey` 批次撤销（C1 `revoke`），保留其他操作者草稿与历史；停用后预览仍可用；审计保留 | C3（消费 C1） |
| ONT-09.C09 | 联 | 旧证据仅只读往返；**缺**经导入确认的重复对象与关系往返 | 本包：关系（同一业务样本 `V152PurchaseOrder → V152Supplier SUPPLIES`）经 `apply → 草稿 → 审批 → 发布 → 导出 → 再预览` 全链路通过；R4 起同批新建类+关系单次发布通过；PROPERTY/JOIN 仍单列 | C3 + C1（R4） |

## 4. 缺陷 / 契约缺口登记（R4 后状态）

| 编号 | 现象 / 复现 | 状态（R4 后） | 责任人 / 复跑条件 |
|---|---|---|---|
| C1-1 | `PROPERTY` CREATE 走 `openDraft` 抛 `DBAPIError`（`session.get(OntologyClass, className)` 把类名当整数主键） | **已修复**（R4 接管 C1 批次事务）：按类名解析活类/同批新建类；`test_属性新增已修复为可建草稿且不直写生效表` | 复跑 R4/C3 测试 |
| C1-2 | `CLASS`/`PROPERTY` 草稿发布只更新 `semantic_release.manifest_json`，不写 `ontology_class` / `ontology_property` | **部分修复**：R4 起 `CLASS` 落 `ontology_class`（含同批类+关系单次发布）；`PROPERTY` 仍只进 manifest（单列） | 剩余 PROPERTY 投影待主控/后续批次裁决 |
| C1-3 | INT-02 草稿类型不含 `JOIN`；`CLASS` 载荷白名单不含 `responsibleDepartment/responsibleUser` | **保留**（显式 `ONT09_DRAFT_NOT_SUPPORTED`，不静默丢弃）；同批新建类作属性/关系端点已由 R4 支持 | 主控/C1 契约裁决；复跑 `test_join与不支持字段显式拒绝不静默丢弃` |

## 4.1 R4 专项差异表（第二批 APP-02 增补）

| 项 | 基线现状 | R4 处置 | 证据 |
|---|---|---|---|
| 同批新建类作关系端点（两类一边） | 不可（预检 `UNKNOWN_CLASS` / 关系表 FK 需类行） | 共享草稿服务批内稳定键解析 + 发布按依赖（先类后关系）原子写入 | `test_v152_r4_batch_recovery.py::TestR4SameBatchPublish::test_同批两类一边成功发布与重开` / `test_导入模板同批两类一边可确认发布` |
| 批内校验：重复/缺失/跨域/歧义 | 缺 | `draft_batch_context.py`：`DUPLICATE_CODE` / `UNKNOWN_CLASS` / `CROSS_DOMAIN_REFERENCE` / `AMBIGUOUS_KEY`，失败零写入 | `::test_批内校验_重复缺失跨域歧义零写入` |
| 失败整体回滚 | 无（草稿写入前无治理对象） | 草稿/审批失败零写入；投影失败事务回滚（类+关系一起）并可重放补齐 | `::test_发布失败整体回滚与投影失败重放补齐` |
| 关系变化纳入可逆差异 | 不在 manifest；回滚不撤销关系 | `audit_log` `RELEASE_GOVERNANCE_DIFF` 记录 class/relation 可逆差异；回滚求逆并校验当前版本 | `::test_草稿撤销与发布后恢复分开留证` |
| 发布后恢复前版：权威关系/有效期/缓存/投影/重放 | 回滚仅复制 manifest | 恢复 `ontology_relation`/`ontology_class`、缓存失效、4 投影记账、重放两次不重复 | `::test_草稿撤销与发布后恢复分开留证` + `batch-recovery.json` |
| 禁止覆盖他批后续变更 / 外部直写 | 无校验 | `ROLLBACK_BLOCKED_BY_NEWER_RELEASE` / `RELATION_RECOVERY_CONFLICT` | `::test_回滚拒绝覆盖他批后续变更` / `::test_回滚拒绝外部直写冲突` |
| 同摘要并发确认幂等 | 无并发保护 | 唯一索引冲突后按既有批次幂等返回 | `::TestR4Concurrency::test_同摘要并发确认幂等不重复` |
| 两次发布拆分 | 只能先类后关系 | **未拆分**：单次发布完成两类一边（不标未完成） | 首项测试 `releases == 2`（base + 单次发布） |

## 5. 已复用（不改写已有功能）

- ONT-09 旧能力：三套内置模板、JSON/Excel 解析与共享校验器、预检差异/冲突/缺行策略、脱敏导出与权限收窄、apply 路由骨架。
- INT-02 统一草稿：`draftChangeService.openDraft / approveDraft / revokeDraft / publishDraft`、`preflightItems`（协议 `v152-int02/1.0`）、`SEMANTIC_RELATION`、投影记账与重放。
- 既有语义发布：`semanticRegistry.getActive`、`semanticReleaseService`、`compileManifest`（仅测试基线夹具）。
