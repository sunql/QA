# D07 · V1.4 —— 设计（验收方法与拒绝层模型）

QA-System　｜　Harness V1.4　｜　P0-09　｜　分支 `feat/v14-d07`　｜　基线 `9b375b1f`

## 1. 为什么需要「拒绝层」这个维度

V1.3 的 D07 包对 X02b 与 X03 各有一条用例，但**两条断言落在不同的拒绝层**，
而 V1.3 归档只写了「PASS」，没写「**哪一层拒的**」。这两层在生产代码里是
**两个独立函数**：

| 层 | 入口 | 生产代码 | 拒绝形态 |
|---|---|---|---|
| **会话级** | `GET /api/v1/sessions/{id}/messages` | `api/v1/session.py` → `revalidateSessionReadAccess` → `services/sensitive_access_gate.py` → `_assertAssetModeStillAllowed` | **整会话 403**（`TABLE_ACCESS_DENIED`），响应是**错误体**（无 `messages`）|
| **逐条（消息级）** | 同上，但正文已加载后 | `services/history_visibility.py` → `_evaluateVisible` → `_sqlStillAllowed` / 指纹比对 | **200 + 逐条中性占位**（`ISOLATED_HISTORY_CONTENT`）|
| **逐条（续问面）** | `POST /api/v1/chat` | `services/chat_context.py` → `_loadRecentRounds` → `visibility.isVisible(...)` | 该条回答**不进模型上下文** |

⚠️ **不能把会话级阻断当作逐条指纹已覆盖**：`getSessionMessages` 里
`revalidateSessionReadAccess` 在 `loadFullMessages` **之前**调用 ⇒ 403 一旦抛出，
**逐条指纹比对（`_evaluateVisible` 的 `policy_fingerprint` 比对）根本没被执行**。
把 X03 的 PASS 记成「逐条指纹防线已验」= **假绿**。

⇒ 本包的设计目标：**把三条防线各自钉一条可重放节点 + 证明它们互相独立**。

## 2. 鉴别性用例设计（3 条，1:1 判别）

设计原则：每条用例**只让一层能够拒**，从而「哪层拒的」由**响应形态**唯一确定。

| 用例 | 授权状态 | 会话级闸门 | 逐条闸门 | 预期响应形态 | 唯一可能的拒绝层 |
|---|---|---|---|---|---|
| `test_x03_full_revoke_blocks_at_session_level` | **全量撤权**（资产键不在授权集）| **拒**（该源上零资产）| **不可达** | **403 + 错误体**（无 `messages`）| 会话级 |
| `test_x03_narrow_revoke_isolates_at_per_item_fingerprint` | **列级收窄**（资产键**仍在**授权集）| **放行** | **拒**（执行时指纹 ≠ 当前指纹）| **200 + 中性占位 + `policyStatus=narrowed`** | 逐条（指纹）|
| `test_x02b_exclusion_is_per_message_asset_level` | 同名异 owner **从未授权**（目录有、授权无）| **放行**（该源上另有资产有权）| **拒**（资产键不在授权集）| **200 + 失权回答不进上下文** | 逐条（资产级）|

### 2.1 为什么第二条（列级收窄）是必需的

只有第一条时，逐条指纹**从未被执行**（会话级先拒）⇒ 无法证明逐条指纹有效。
第二条让**会话级放行**（资产键仍在授权集 ⇒ `_assertAssetModeStillAllowed` 的
`elif not assetAccess.assets` 不触发）⇒ 此时只剩逐条指纹能拒 ⇒
**两条防线互相独立**，且逐条指纹这一条**确实有效**。

### 2.2 为什么第三条要断言 `policy_fingerprint IS NULL`

若那条失权回答**记录了**执行时指纹，则「它被排除」可能有两种原因
（资产级 或 指纹级）⇒ **判别力不足**。断言其指纹为 **NULL** ⇒
指纹比对**不适用**（比对需两端都有指纹）⇒ 排除**只可能**来自逐条资产级判定。

同时断言「失权回答的 SQL **仍保留在副本行里**（复制不抹 SQL，它是依赖证据），
却**没有**进 prompt」⇒ 排除确实发生在**续问面**（不是复制时就没了）。

## 3. 变异验证（防假绿）

每条用例必须**能红**。三条用例各配一个变异，**1:1 精确对应**（互不串扰）：

| 变异 | 改坏的生产判定 | 必须变红的用例 | 必须**不**红的用例 |
|---|---|---|---|
| **M1** | `api/v1/session.py`：删掉 `getSessionMessages` 里的 `revalidateSessionReadAccess` | `test_x03_full_revoke_blocks_at_session_level` | 另两条（逐条层仍生效）|
| **M2** | `services/history_visibility.py`：`_evaluateVisible` 的 `policy_fingerprint` 比对分支置 `False` | `test_x03_narrow_revoke_isolates_at_per_item_fingerprint` | 另两条 |
| **M3** | `services/chat_context.py`：`_loadRecentRounds` 的逐条可见性过滤置 `False` | `test_x02b_exclusion_is_per_message_asset_level` | 另两条 |

**1:1 是本设计的核心判据**：若一个变异同时红两条 ⇒ 两条用例没分开判别；
若变异谁都不红 ⇒ 用例是假绿。

## 4. 受改动影响的场景选取（D07.02）

本批 13 个已合并包对 `backend/app` 的**非测试**改动面（`29e189eb..9b375b1f`）：

```
app/api/v1/agent_tools.py                    app/services/agent_catalog.py
app/api/v1/business_object.py                app/services/agent_runtime_service.py
app/api/v1/feature_rules.py                  app/services/agent_tool_config_registry.py
app/api/v1/features.py                       app/services/agent_tool_types.py
app/api/v1/procurement_knowledge_documents.py app/services/agent_tools.py
app/domain/schemas.py                        app/services/agent_tools_procurement.py
app/main.py                                  app/services/business_object_scope.py
app/services/chat_document_context.py        app/services/business_object_service.py
app/services/data_permission_asset_service.py app/services/document_region_service.py
app/services/document_parser_routing.py      app/services/feature_definition_service.py
app/services/document_region_service.py      app/services/feature_rule_cache_monitor.py
app/services/feature_rule_registry.py        app/services/knowledge/entity_search.py
app/services/knowledge/entry_adapter.py       app/services/knowledge/entry_adapter.py
app/services/knowledge/entry_retrieval_port.py app/services/pdf_table_recovery.py
app/services/supplier_risk_service.py        app/services/wiki_import_service.py
```

⇒ **受影响面判定**（与 J/X 验收面的交集）：

| 改动 | 触及的验收面 | 本包动作 |
|---|---|---|
| `data_permission_asset_service.py`（`grantSources` 新增 ⇒ 资产键解析路径）| **J01 / J03**（资产键与收窄指纹）| 复跑 `test_p0_09_t01_asset_key_gate.py` + `test_p0_09_v13_d07_scope.py` |
| `main.py`（启动校验去重 ⇒ 路由表变动）| **J06 / J07**（公共示例与管理面路由）| 复跑 `test_p0_09_t03_public_example.py` + `test_session_guard_api.py` |
| `chat_document_context.py`（`incomplete` 标记 ⇒ 上下文块变动）| **X02b**（续问上下文可见集合）| 复跑 `test_p0_09_v13_d07_doc.py` + 新增层归属用例 |
| `feature_rule_registry.py` / `feature_rule_cache_monitor.py` | 平台类（规则误降级）| 复跑 `test_v14_b04_feature_rule_cache.py` + `test_v14_b04_registry_invalidation.py` |
| `agent_tools*.py` / `agent_runtime_service.py` | 平台类（工具停用）| 复跑 `test_v14_d08_tool_disable_matrix.py` |
| `business_object.py` / `business_object_scope.py` | 平台类（对象维护）| 复跑 `test_v14_d02_maintenance_scope.py` |
| `procurement_knowledge_documents.py` / `knowledge/*` | 平台类（检索入口状态头）| 复跑 `test_v14_a05_runner.py` + `test_v14_d01_role_snapshot.py` |
| `document_region_service.py` / `pdf_table_recovery.py` / `wiki_import_service.py` | 平台类（文档生命周期）| 复跑 `test_v14_c02_*` |
| `app/utils/ci_surface.py` | CI 汇总口径 | 引用 B05/B03 结论（不改分片算法）|

⇒ **未受影响**（不在本批改动面 ⇒ 沿用 V1.3 证据，不重跑）：
`test_p0_07_v13_d05.py`（D05 屏障）、`test_p103_t02_legacy_baseline.py`、
`test_p103_dependency_contract.py` 的 J08 半段。

## 5. 三栏判定口径（D07.05）

沿用总控 §5 与 V1.3 已建立的三栏结构（`v13-d07-p0-09/verification.md` §D07.04）：

| 栏 | 判据 | 本包口径 |
|---|---|---|
| **代码** | 同候选三轮 + 核心检查独立核对 + 恢复对账 | **PASS**（引用 `2026-12-17-v13-three-round-g1`：三轮全 success / 失败 0-0-0 / headSha 逐字节一致；`check_core_test_set.py --run 50034312600` exit 0；恢复 57/57 + 负例 NC-1..NC-4 全检出）|
| **场景** | J01–J08 + X01–03 逐行有证据 | **PASS（含 3 项口径待决）**：J07 治理角色未落地 / J08 缺依赖口径未决 / J04 混合依赖整条隔离 |
| **生产** | 生产四项状态 | **UNKNOWN（不放行）**：调度身份 / 资产歧义 / 凭据轮换 / 多副本传播 —— **计数未知不写 0** |

⚠️ **独立门禁单列**：#749 返回**九项常规作业成功**、**独立 failure-set-diff 失败**
（main push run 无 PR 语境，属预期口径）⇒ **不计入 pytest 失败集合**，但
**状态原样保留**（不因上下文原因改判）。

## 6. 平台类回归单列（D07.04）

四类**各自独立**记录，**不混进 J/X 表**（`platform-extra.csv`）：

| 类别 | 来源包 | 本包动作 |
|---|---|---|
| **规则误降级** | B04（V1.4）/ D04（V1.3）| 引用 B04 变更前后判定表 + **本包复跑** B04 套件；D04 沿用 V1.3 归档 |
| **工具停用** | D08 | 引用 D08 三层次复现矩阵 + **本包复跑** D08 套件 |
| **对象维护** | D02 | 引用 D02 摘要 + **本包复跑** D02 套件 |
| **活跃任务回收** | C03（PR #253 **已于本包执行期间合并** ⇒ merge `e7e1eeb0`）| **已并入 main** ⇒ 本包**首次复跑其判据用例**（27 passed，exit 0）并纳入代码栏；仍保留 P1-06 多副本阻塞 |

## 7. 生产条件（只查批准证据）

**只查批准证据，不自行轮换凭据**（**SECRET_KEY 绝不轮换** —— Fernet 主密钥无轮换机制，
存量密文永久不可解）。生产四项 **UNKNOWN ⇒ 不写 0**；每项登记**责任人 + 补证方式**。
详见 `prod-pending.csv`。

## 8. 回退设计

本包**零生产代码改动** ⇒ 无需灰度回退动作。回退对象是**本包新增的 1 个测试文件**
与**归档目录**：

- 撤销方式 Owning（发布负责人）另行确认；本包**不 push、不开 PR** ⇒ 未进入主干，
  撤销 = 本地分支删除（`git branch -D feat/v14-d07`）+ 删除 worktree。
- **受影响入口关闭**：无（本包未改任何路由）。
- **旧路由与受限访问保留**：本包未动路由；`Harness/rules/` 与上游包归档**只读引用**。
- **复验恢复**：删除后重跑 §5 起始套件（64 passed 基线）确认绿。
