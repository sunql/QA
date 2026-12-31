# Q4-D03 · tasks ｜ L2 真实建模与规则联验准备

**候选**：`84167252` ｜ **分支**：`feat/q4-d03-l2-modeling-prep` ｜ **日期**：2026-12-31
**工作类型**：准备与核对（**不改产品**）

---

## 0　纪律（本包自缚）

| # | 纪律 | 执行方式 |
|---|---|---|
| D1 | 先按 01 核查主线与在途提交 | `git status --short` / `git rev-parse HEAD` / `git log -1`（见 `baseline.md` §1） |
| D2 | **不写 5433**（dev/prod 同库） | 探针只 `SELECT`；共享库无 INSERT/UPDATE/DELETE |
| D3 | 只用本包专用库 | `5434 / qa_metadata_test_q4d03`（未写任何行） |
| D4 | **不改生产代码 / CI / 迁移** | `git diff --stat` 仅本包产物目录 |
| D5 | **不代签、不自动发布、不合并、不 push、不开 PR** | 见 `summary.md` §5 |
| D6 | **不得用 mock 替代真实验收** | 本包不跑 mock 测试；只做真实库只读核对 + 契约出处定位 |
| D7 | 密钥 / 口令脱敏 | 探针口令走环境变量（`Q4D03_DB_PASSWORD`），**不入库、不入文档**；本包文档内**不出现任何口令** |
| D8 | 证据可复核 | 每条事实标注 SQL / 表名 / `文件:行号` / 探针 JSON 键 |
| D9 | 缺证写「待验」 | 17 行 `result` 全保持「待验」；本包**不写业务 PASS** |
| D10 | 并行纪律 | **不跑全量 pytest**（同机并行会假红）；本包为只读核对，**未跑任何 pytest** |
| D11 | 先提交代码再写归档 | 先写产物 → `git diff --check` → 提交（见 `verification.md` §6） |

## 1　任务分解

### T1　读任务书与总控文件（只读）
- [x] 读 `D线/D03_L2真实建模与规则联验准备.md`（**唯一需求来源**）
- [x] 读 `00_总控与派单顺序.md`（W0 顺序、依赖表、派单规则）
- [x] 读 `01_代码基线与第三批移交.md`（基线事实、免开发项、防止重复工作检查点）
- [x] 读 `05_验收规则与证据模板.md`（R18 口径、result 枚举、每包提交记录表）
- [x] 读 `04_R18逐行派单映射.csv`（17 行归属：D05 14 行 / A05 3 行）
- [x] 读 `02_四线派单与交付台账.csv`（Q4-D03 行：承接 D03-P、交付「准备清单与阻断」、下游 D05）

### T2　消费 Q4-D01 交接件（**不重做**）
- [x] 读 `Harness/changes/2026-12-31-q4-d01-authorization-continuation/deliverables/handoff-d03-approval-rules.md`
- [x] 读 `approval-checklist.csv`（26 条）
- [x] 读 `r18-hooks-readiness-q4d01.csv`（54 行）
- [x] 读 `artifacts/real-roles.csv`、`artifacts/authz-table-grants.csv`、`artifacts/o14-truth-vs-snapshot.csv`

### T3　自复核关键事实（5433 只读 + 5434 隔离库）
- [x] 写可复核探针 `tools/q4d03_probe.py`（只读）
- [x] 跑探针 → `artifacts/db-facts-probe.json`
- [x] 复核：规则链 4 载体行数与批准字段
- [x] 复核：角色码、账号绑定、`l3_acl`、`restricted_access`
- [x] 复核：`modeling_run` / `modeling_candidate` / snapshot #7 / scope 20 表 / 授权缺口
- [x] 复核：`business_object` 发布指针、0235 关系表、`document_catalog` 密级、`ai_application`

### T4　定位代码契约（负例与期望状态码的出处）
- [x] `business_rules.py`：读 / 写权限分档、`from-candidate` 201、`/approved` 只返 PUBLISHED
- [x] `rule_catalog_service.py`：四眼（`:296`）、审批后改定义 409（`:344-348`）、发布闸门、有效期区间不重叠（`:391-434`）、`_currentPublished`（`:513`）
- [x] `rule_review.py`：422 常量 `RULE_REVIEW_DEFINITION_MISSING`（`:64`）
- [x] `modeling_review.py`：RULE 不走普通接受 → 409（`:458-466`）
- [x] `ontology_modeling.py`：建模与候选写面全挂 `requireAdmin`
- [x] `document_clearance.py`：clearance 三档（`:7-11` / `:70-72` / `:83-86`）
- [x] `semantic_releases.py`：草稿 / 校验 / 激活 / 归档 / 回滚路由

### T5　L2 用例集（17 行）
- [x] 逐行写：角色 / 真实来源 / 前置对象 / 批准范围 / 预期状态码 / 读回方式 / 证据位置
- [x] 逐行写：**当前能否执行**（四档口径）+ **缺什么** + **阻断项**
- [x] 标明第 15~17 行归属 **Q4-A05**（不生成假 chainId / runId）
- [x] 产物 `deliverables/l2-case-set.csv`（15 列 × 17 行，CSV 校验通过）

### T6　规则链准备
- [x] 画 7 环节：来源 → 批 → 落 → 读回 → 六字段/有效期 → 可执行 → 绑应用
- [x] 每环节标断点、阻断等级、状态、谁能解
- [x] 标出「四眼技术可满足 vs 业务批准人未指定」与「审批人≠发布人无技术落点」
- [x] 标出已签决定书的**授权范围边界**（不含业务规则 A-12）
- [x] 产物 `deliverables/rule-chain-gap.csv`（11 列 × 7 行，由 `tools/gen_rule_chain_gap.py` 生成）

### T7　L2 授权身份准备
- [x] 列出 7 个身份（I1~I7）及各自用途与对应 L2 行
- [x] 每个身份写：**能不能新建**（多数不用新建）/ **谁能建** / **谁能批** / **权限效果** / **有效期** / **缺什么**
- [x] I5 给 ≥L2 身份的四条路径（a 免新增角色码 / b 新角色码 / c `l3_acl` / d admin），标推荐与代价
- [x] I7 给评测身份两口径（甲 admin / 乙 普通身份+补授权 6 表），标「不可比」风险
- [x] 产物 `deliverables/l2-identity-checklist.csv`（11 列 × 7 行，CSV 校验通过）

### T8　013 / 014 同值异义（**待裁定，不裁定**）
- [x] 复核原文（`contract_001.pdf` 第六条 6.1 = 0.3%；第三条 = 30%）
- [x] 复核题库（两题 `value=0.3`）
- [x] 写清「裁定要写明哪 6 项」（存储单位 / 展示单位 / 互斥关系 / 依据条款 / 有效期 / 署名日期）
- [x] 写清「谁能裁」（法务 / 合同负责人 ＋ A04 ＋ C 线）
- [x] 写清「裁定后怎么复测」（按同题号，不改题号、不移出分母）
- [x] 产物 `deliverables/contract-013-014-pending-ruling.md`

### T9　015 ~ 020（**只登记缺什么**）
- [x] 复核原件（7 条、无「总监」「3000」、无第九 / 十一条）
- [x] 逐题写核对结论与缺什么 + 责任角色
- [x] 写 5 项共性缺口（条款级锚点 / ≥L2 身份 / 真值 / 题库未签 / Q9 未裁定）
- [x] 写边界声明（不补真值、不补页码、不移出分母、不写 PASS）
- [x] 产物 `deliverables/contract-015-020-missing.md`

### T10　原校验器核对台账结构
- [x] 跑 `Harness/changes/2026-12-27-v152-r18/tools/validate_ledger.py`
- [x] 结果 EXIT=0（台账校验通过），日志 `evidence/01-r18-ledger-validator.log`
- [x] **未修改**原台账任何一行

### T11　六件套归档与提交
- [x] `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`
- [x] `git diff --check`
- [x] 只 `git add` 本包产物目录（**不用 `git add -A`**）
- [x] 提交（**不 push、不开 PR**）

## 2　未做（**明确不做**，留给 D05 / 业务侧）

| # | 不做的事 | 原因 |
|---|---|---|
| N1 | 跑任何业务执行（建模、审批、发布、投影、激活、回滚） | 本包无执行授权；D05 才有 |
| N2 | 跑全量 pytest | 同机 8 包并行 ⇒ 假红；本包为只读核对，无需 |
| N3 | 给 013~020 补真值 / 驳回 / 锚点 | 无裁定权；且明令不补造 |
| N4 | 选 I5 路径、选 I7 口径 | 属业务/安全书面决定 |
| N5 | 建角色 / 改 `restricted_access` / 补表授权 | 本包**只读**；执行属平台管理员 |
| N6 | 回填 `approved-rules.json` `rules[]` | 无已发布规则可回填 |
| N7 | 改 R18 原台账 / 填 `actual` / `result` / 运行号 | 准备完成 ≠ 业务 PASS |
| N8 | 改 `02_四线派单与交付台账.csv`（D03 行状态） | 02 由 D10 / 总控维护；本包只交产物 |

## 3　关键缺口 → 责任人 → 下游影响（摘要）

| 缺口 | 责任人 | 阻断的下游 |
|---|---|---|
| 业务侧「规则批准人 / 发布人」未书面指定 | 业务负责人 + 独立授权人 | D05 第 12 行 → A05 / D06 的规则版本 |
| ≥L2 密级身份不存在 | 平台管理员（执行）＋ 法务（范围） | D05 第 13 行 → A05 第 15/16 行 |
| 评测身份口径未书面定（admin vs 普通身份） | 业务建模人员 + C4 | D05 / A05 建模覆盖率可比性 |
| 已批准发现源未登记 | 业务建模人员 | D05 第 1/3/4/5/6 行 |
| 获准模型端点与凭据未登记 | 环境方 + A 线 | D05 第 1/5 行 |
| 40 题 0/40 签核、12 项争议 0/12、Q9 未裁定 | 五类签核角色 + 法务 + D 总控 | A05 第 15~17 行 → G2 |
| 013/014 量纲口径未裁定 | 法务 / 合同负责人 + A04 | A05 融合题判分 |
| 条款级锚点 + 015~020 真值未给 | C 线 + 法务 | A05 第 15/16 行 |
| 隔离应用授权缺失（`ai_application_grant` 0 行） | 业务负责人 + 平台管理员 | D05 第 12 行 |
| 恢复窗口 / 回滚授权未取得 | 发布负责人 + 运维 | D05 第 14 行 → B07 |
