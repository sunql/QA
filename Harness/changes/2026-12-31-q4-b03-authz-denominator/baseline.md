# Q4-B03 · 基线

任务：Q4-B03 授权快照、真实角色与检索分母对账 ｜ W0 ｜ 准备与核对
日期：2026-12-31 ｜ 执行者：Q4-B03 包 ｜ 状态：**准备与核对已完成，判定受缺失角色码阻断**

## 1　执行基线

| 项 | 值 | 来源 |
|---|---|---|
| 候选 SHA | `84167252` | `git rev-parse HEAD`（worktree `feat/q4-b03-authz-denominator`） |
| 基线 = main | 是（`84167252` 即 W0 Wave 1 四包证据合入后的 main） | `git log --oneline -3` |
| 上游交接件 | `Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/handoff-b03-authz-and-o14.md` | D01 交付 |
| 任务书 | `docs/1230/QA_Harness_第四批开发工作包_V1.3/B线/B03_授权快照、真实角色与检索分母对账.md` | 唯一需求来源 |
| 只读共享库 | `localhost:5433/qa_metadata`（head **0235**） | `tools/q4b03_reconcile.py` 内置护栏强制回环+库名 |
| 本包专用测试库 | `localhost:5434/qa_metadata_test_q4b03`（head 0235，**空库**，未用于本包判定） | `backend/.env` |
| Milvus | `localhost:19530`，逻辑库 `default` | `backend/app/infrastructure/milvus_client.py:163-202` |
| 生产容器 | `qa-backend`（`AUTH_MODE=real`，`ENABLE_SEMANTIC_REGISTRY_RAG=true`，`ENABLE_KNOWLEDGE_FACADE=true`） | `docker exec qa-backend env` |
| 本包改动范围 | **不改生产代码**；只新增本目录下的工具与归档 | 任务书 §6 / 派单硬规则第 2 条 |

## 2　上游 D01 交接件给本包的事实（已复核）

来源：`Harness/changes/2026-12-31-q4-d01-authorization-continuation/`

| # | D01 说法 | 本包复核方法 | 复核结论 |
|---|---|---|---|
| F1 | `roles` 仅 `admin`(1) / `user`(36) 两行 | `SELECT id, code, name FROM roles` | ✅ 一致 |
| F2 | `users` 15 行，4 个无角色（`nouser` / `smoke_p4` / `test_onboard` / `wf_submitter`） | `users` LEFT JOIN `user_roles` | ✅ 一致 |
| F3 | `l3_acl` = 0 行 | `SELECT count(*) FROM l3_acl` | ✅ 一致 |
| F4 | `business_rule_set` = 0 行 | `SELECT count(*) FROM business_rule_set` | ✅ 一致 |
| F5 | `semantic_release` 3 条 ACTIVE、**无批准人字段** | `SELECT count(*) FROM semantic_release WHERE status='ACTIVE'` = **3**；`\d semantic_release` 无 approver 列 | ✅ 一致（另补：全表 9 行） |
| F6 | `approval_task` 24 行是**工作流审批**，不可当规则批准 | 24 行；`subject_type` 全为 `workflow_instance`，`matrix_code` 全为 `po_medium_admin` | ✅ 一致 |
| F7 | 候选覆盖 **10/20 表、9/848 列** | 重算 `modeling_candidate.source_refs` ∩ `modeling_run.table_names` | ✅ 一致（10 表；9 列） |
| F8 | O-14：真值域与授权快照域**表级零重叠 ⇒ 不可相减** | 真值三表 ∩ run#1 scope = **0** | ✅ 一致，**本包沿用该口径** |
| F9 | `business_object` 10 行、`business_object_release_publication` 0 行 | 直查 | ✅ 一致 |
| F10 | `permission_policy_version` 未在 D01 覆盖 | 直查 | ⚠️ **新事实**：1 行，`version = 0` |

## 3　D01 未覆盖、本包新增的事实

| # | 新事实 | 影响 |
|---|---|---|
| N1 | `permission_policy_version.version = 0` | 授权写路径（`commitGrantWrite` → `bumpPolicyVersion`）在当前库**从未被调用** ⇒ 版本绑定缓存的失效路径在本库**不可复现**；撤权即时性只能靠执行层 `authoritative=True` 每次读权威行保证 |
| N2 | `data_permission_asset_grant` = **0 行**、`data_permission_asset_claim` = **0 行** | 结构化（资产键）口径**完全未启用**；legacy 裸名口径是唯一生效口径 |
| N3 | `data_source.table_acl_enabled`：**仅 ds=1 = true**，其余 7 个源 = false | 授权面只覆盖一个数据源；其余源**只做 L0，不校验表** |
| N4 | `data_source.table_acl_asset_mode` 全部 = `legacy` | 与 N2 一致 |
| N5 | `data_source.visible_roles` 全部 **NULL** | L0 对所有用户**恒放行** ⇒ L0 层不构成任何实际约束（矩阵 L0 已授权 = 136 格，全部因「visible_roles 为空 ⇒ 全员可见」） |
| N6 | **Milvus v2 metric 集合治理维度全空**（12 物理行 / 0 带维度） | 生产 metric 类型向量召回**恒空**（fail-closed），且生产启动日志已实测报错 |
| N7 | `ROLE user` 授权 36 张表，其中 **3 张在 `schema_cache` 中查不到物理表**（`ADS_SUPPLIER_360` / `ADS_SUPPLIER_ORDER_DETAIL` / `DWS_ITEM_PRICE_MONTHLY`） | 授权行与数据源目录**不一致**（授权了不存在的表）⇒ 该 3 张表既不可见也不可执行 |
| N8 | `schema_cache`（ds=1）**只有 THBI / OUTLN / ZJTH 三个 schema**，1900 张物理表 | 跨源过滤的分母是 1900，不是 228（快照 #7 的 `table_count`） |
| N9 | `document_catalog.security_level` CHECK 约束只允许 `L1/L2/L3` | `document_clearance` 常量里的 **`L0` 是死档位**，永远不命中任何文档行 |
| N10 | `business_object_domain` 仅 1 行（`PR` → `PRODUCT`） | 其余 9 个业务对象只有主域；`deriveEntityTypes` 的「主域+附域」口径与实际数据规模差距大 |

## 4　复用与不重做

| 复用来源 | 复用了什么 | 本包**未**重做的部分 |
|---|---|---|
| D01 `authz-snapshot.json` / `real-roles.csv` / `authz-table-grants.csv` | 角色/用户/授权表清单的**采集口径**（同一套 SQL、同一个共享库） | 本包重新采集并**逐条复核**，同时补 N1–N10 |
| D01 `o14-granularity.json` / `o14-truth-vs-snapshot.csv` | O-14 **六维度拆分口径**与「不可相减」结论 | 本包只做同粒度覆盖读数的独立重算（`artifacts/o14-granularity-recheck.json`） |
| D01 `approval-checklist.csv` 的 B3 行 | 缺口清单 B3/B03-ROLE / B03-L2 / B03-GRANT / B03-CAND-VIS / B03-O14 的**责任人与解除条件** | 本包把这些缺口**量化成矩阵里的具体格子数**，并给出失败清单 |

## 5　环境与纪律自查

| 纪律项 | 状态 | 说明 |
|---|---|---|
| 只读 5433 | ✅ | 工具内置护栏：非回环/非 5433/非 `qa_metadata` 一律 `SystemExit`；全程仅 `SELECT` |
| 不写 5433 | ✅ | 无 INSERT/UPDATE/DELETE/DDL；`ALTER`、`CREATE` 均未出现 |
| 专用测试库 5434 | ✅ 存在但**未使用** | `qa_metadata_test_q4b03` head 0235、空库；本包判定不需要写库 |
| 不改生产代码 | ✅ | `git status` 仅本目录新增文件 |
| 不代签 / 不发布 / 不合并 / 不推 main / 不开 PR | ✅ | 本包只提交自身产物目录 |
| 密钥脱敏 | ✅ | 授权快照与全部产物**不含**口令/token/api_key/secret 字段；工具只读 `visible_roles` / `table_name` 等非敏感列 |
| 并行纪律 | ✅ | **未跑 pytest**（本包以只读 SQL 核对为主）；未触碰 Milvus 写路径 |
| 证据可复核 | ✅ | 每格附判定函数 + 表名 + 判定条件；命令与退出码记录在 `verification.md` |
| 「记录存在」≠「已批准」 | ✅ | `semantic_release` 3 条 ACTIVE、`approval_task` 8 条 APPROVED 全部**明确标注无规则批准语义** |
| 「待批」不写成「已批」 | ✅ | 矩阵中 165 格「无法判定（缺角色码）」保持原状，未用任何推断值填充 |

## 6　本包的结论边界

- 本包是**准备与核对**，交付**矩阵 / 策略摘要 / 失败清单**，**不产出最终签认**。
- 「应见已见 / 应见未见 / 不应见却可见」四分类中：
  - **「不应见却可见」**：本包在**执行层口径下实测 0 例**（L1 授权集与 L2 可见集口径自洽，矩阵中
    145 格「未授权」全部有对应的拒绝路径）；
  - **「应见已见 / 应见未见」**：因 165 格缺角色码 + 20 格缺 `source_table` 绑定，
    **无法闭合**，按任务书 §3「缺样本或凭据不交正式通过」记为**待验**。
