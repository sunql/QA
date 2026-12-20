# D06 · V1.4 —— 设计与口径决定

- **日期**：2026-12-19
- **包号**：V1.4 · D06（P0-08 · J07、J08）
- **分支**：`feat/v14-d06`（基线 `origin/main` `5f6e6e99`）
- **上游输入**：V1.3 D06（#232，`03c40e2a`）· V1.3/V1.4 D07 决策记录（#238 / #254）· T05 决策书
  （2026-12-16 拍板）· V1.4 D01 角色快照（`926c6a24`）

## 1. 范围与零生产改动

任务书 §3 D06.01–D06.04 **全部落在「核对 / 补测 / 隔离副本演练」**：
管理员只读治理通道与禁止写他人会话（#232）、审计旁路、逐条可见性求值器均已合入
main。本包**不新增角色、不新增授权例外、不扩大正文读取**，
`backend/app` 生产代码**零改动**；唯一代码新增是测试文件
`backend/app/tests/integration/test_v14_d06_history_ownership.py` 与归档工具
`Harness/changes/2026-12-17-v14-d06/tools/d06_sample_drill.py`。

## 2. 决定 D1：D06.01 四类归属统计**复用**既有五类分类器，只补映射与哈希

| 方案 | 做法 | 取舍 |
|---|---|---|
| **A（采纳）** | 复用 `session_ownership_backfill_service.dryRun` 的互斥五类（personal / organization / public / unknown / conflict），派生四类；只读工具额外查「assistant 有数据依赖但 `policy_fingerprint IS NULL`」判旧依赖未知 | ✅ 与生产回填/回退口径同源，不造第二套分类器；✅ 只读预演直接产出样本哈希 |
| B | 另写一套四类 SQL 分类 | ❌ 与回填分类口径漂移（第二份真相源） |

四类映射（**互斥**，优先级自上而下）：

1. **混合** = `conflict` 或 `organization`（多归属者，读/写均拒）
2. **无主** = `unknown`（有记录但无归属）
3. **旧依赖未知** = 单一归属，但存在 assistant 行带数据依赖
   （`sql_generated` / `chart_option` / `table_option` / `steps_snapshot`）且
   `policy_fingerprint IS NULL`
4. **正常** = 其余单归属（公共示例 `public` 不在本批四类样本内；若出现按
       `ownership_classification_5=public` 单列可见）

> 实现注记：模型 JSON 列声明为 `JSON().with_variant(JSONB, "postgresql")`
> （`none_as_null` 默认 False）⇒ Python `None` 落库为 JSON `'null'`（SQL 非 NULL）。
> 旧依赖未知判定在 **Python 侧**判空，不用 SQL `IS NOT NULL`（否则会把普通行误判）。

样本以**完整 SHA-256 样本哈希**登记（`sample_hash`）+ 脱敏 sessionId
（sha256 前 12 位）；生产**不连接、不写入**（无生产授权不得执行存量变更）。

## 3. 决定 D2：J07 角色差异 —— **不造角色**，只登记差异与实现依赖

T05 决策书（2026-12-15 起草，**2026-12-16 拍板**）：

- **D-1**：admin 也要进授权记录体系（保留跨用户排障读取，但须可追到「谁授权、为什么」）；
- **D-2**：governance **不继承** `requireAdmin`；
- 但 **T05 实施未落地**（无 `governance` 角色、无授权记录载体）。

| 方案 | 做法 | 取舍 |
|---|---|---|
| A | 本包新增 `governance` 角色与放行分支 | ❌ 任务书硬约束「缺角色只交差异及实现依赖」；T05 实施属另包；会扩大正文读取 |
| **B（采纳）** | 现状 = `admin` 唯一治理角色 + `SESSION_ACCESS` 审计；补测「库里建同名 `governance` 角色仍不获放行」；在 `audit-proof.md` 列差异与实现依赖 | ✅ 不造角色、不扩大读取；证据可复跑 |

**分别验证元数据与正文**（D06-C02 要求）：

- **元数据面**（`GET /sessions/chat-history` 等列表）：管理员跨用户可见（含预览），
  **当前不写审计**（承 V1.3 已知差异 MEDIUM）；
- **正文面**（`GET /sessions/{id}/messages` 等）：管理员跨用户读取写 1 条
  `SESSION_ACCESS`（独立短会话 commit）；
- **审计失败**：无主正文的唯一授权依据是审计 ⇒ 写失败 **503 fail-closed、不交正文**；
  有主他人会话审计失败仍 200（承 P0-08 既有口径，既有用例锁定）⇒ 若签署人要求
  「所有治理读审计失败均 fail-closed」须另开变更。

## 4. 决定 D3：J08 未决口径 —— 验证现批准规则，**建议保持受限、不补造指纹**

| 方案 | 做法 | 取舍 |
|---|---|---|
| 现批准契约（口径 A） | 缺执行时指纹 ⇒ `policyStatus=unknown`（不可证），可见性按**当前**资产级重判；无法归因 ⇒ 隔离 | 已合入契约与既有用例（`dependency_status.py` / `test_p103_*`）；本包**验证不改** |
| 口径 B（J08 字面） | 缺依赖一律隔离 | 影响全部存量历史，属业务未决项（D07 待决 2）⇒ 本包**不实施**，建议未定期间保持受限/隔离、不把 unknown 当 complete、不为存量回填历史指纹（那等于伪造执行时权限） |

验证要点（D06-C04）：

1. 撤权后直接拒绝（**不清缓存**也 403）—— 不得凭旧缓存 / 旧允许值放行；
2. 恢复授权后按最新策略重判（200），**仍为 `unknown`**，不升级为 `complete`；
3. 读路径**不写回** `policy_fingerprint`（历史指纹保持 NULL）。

## 5. 决定 D4：D06.04 恢复后五面与隔离副本演练

- **恢复后五面**：续问 / 复制 / 图表 / 摘要 / 导出 —— 用 asset 模式真实授权世界
  （复用 `p009_d07_support`）验证「撤权全拒 → 恢复后五面一致恢复」；
  「摘要」取 `chat-history.lastAnswerPreview` + `GET /sessions/{id}/usage` 聚合摘要两处；
  「图表」取 `/messages` 的 `chartOption` / `tableOption` 与恢复后的 `fork` 副本行。
- **隔离副本幂等预演与逆向对账**：在专用测试库 `qa_metadata_test_v14d06` 复用
  `scripts.session_ownership_backfill`（dry-run ×2 → apply ×2 → 人工修订 → rollback
  → 回退后 dry-run 逆向对账）；样本为合成 8 个会话（四类各 2），不含业务正文。

## 6. 测试放置决定（CI 基线义务）

任务书允许 `test_v14_d06_*.py`。本包新增 **1 个** integration 测试文件
`test_v14_d06_history_ownership.py`（5 条用例，全部带前置对照/负例断言）。
按 `Harness/rules/测试规范.md`「目录分片稳定性」第 ④ 条：
⇒ **需重算 CI 基线**（当前台账已累计待重算 +4，加本包 +1 ⇒ **+5**，须与当批一起
统一重算一次，**禁止**分批重算）。
