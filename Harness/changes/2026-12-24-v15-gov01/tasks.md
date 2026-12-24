# GOV-01 数据 / 本体 / 知识质量联查 · 任务与实施记录

> 任务书：`docs/1220/QA_Harness_V1.5.1/B_数据与语义/GOV-01_数据、本体与知识质量联查.md` §3 分步实施清单。

| 编号 | 任务 | 状态 | 落点（文件 · 用例） |
|---|---|---|---|
| **Δ** | 首项差异验证：把质量问题定位到对象、知识版本及证据，固定去重键和复验入口；同一异常连续扫描两次、修订后再扫 | ✅ | 去重键 = `(object_key, rule_key, version_key)`（DB 唯一约束）；`scanner._applyFindings`；`verification.md` C09 ⇒ `test_c06_复发重开且不新建问题` |
| **T01** | 建立差异表（入口 / 调用链 / 数据读写 / 权限 / 开关 / 测试），冻结样本与比较基线，记录初始失败 | ✅ | `baseline.md` §1–§2；初始状态 = **6 passed / 7 failed**（首轮交接记录，见 `HANDOVER.md`） |
| **T02** | 统一检查器结果键和来源定位；完成条件 = 同一对象同规则同版本扫描两次**只出现一个未解决问题** | ✅ | `checks.Finding`（`ruleKey/objectKey/versionKey`）+ `scanner._dedupKey`；`test_c01_同一对象同规则同版本扫描两次只出现一个未解决问题` |
| **T03** | 增加资产、本体及映射缺口适配；完成条件 = **按类展示并跳回有权维护页** | ✅ | `checks._checkAssetOwner` / `_checkOntologyIsolation`；`rule_catalog.maintenancePath`（**前端页面路由**）；`test_c02_按类展示并跳回有权维护页` |
| **T04** | 核对文档、索引和指标依赖；完成条件 = **问题与未知状态分开，超时不记零** | ✅ | `checks._checkDocumentStale` / `_checkVectorVersion` / `_checkMetricDependency`；`runCategoryCheck` 四态；`test_c03_*`（2 例）+ `test_c03_扫描类出错时该类不记零也不关单` |
| **T05** | 关联回答缺证据和责任人；完成条件 = **不泄露隐藏对象、正文及聚合** | ✅ | `checks._checkAnswerEvidence`（只数绑定数量）；`visibility.visibleIssues`；`test_c04_失权用户不能通过计数反推隐藏对象` + `test_c04_单条问题不可见时返回404不泄露存在性` |
| **T06** | 复用问题状态和复检机制；完成条件 = **关闭有证明，复发保留前序历史** | ✅ | `scanner.recheckIssue`（**含复发重开**）+ `_applyFindings`；`test_c05_修复后复检关闭且再次出现保留前序历史` + `test_c05_批次扫描关单保留旧证据` |
| **T07** | 七类各放正常与异常样本；**≥14 条预期/实际对照**、无重复派发；提供可复查的输入、原始结果与证据路径 | ✅ | `test_c06_七类各放正常与异常样本至少十四条预期实际对照`（10 正 + 7 负逐条对照） |
| **T08** | 暂停新增扫描，保留历史与原报告，不批量改业务数据；对照恢复前后版本、权限、业务结果与审计 | ✅ | `ENABLE_GOV_QUALITY_SCAN`（默认关）⇒ `POST /scan` 404，**读端点照常**；`test_c08_扫描开关关闭时暂停新增扫描且历史保留` + `test_c08_不批量改业务数据且保留历史与原报告` |
| **C07** | 权限不足 / 依赖不可用 ⇒ 拒绝或报告待验，不扩权，未知 ≠ 成功 | ✅ | `test_c07_写接口要求admin且读接口要求登录`（4 个写端点非 admin 全 403） |
| — | 前端：问题列表 / 责任人 / 批次 / 整改 / 复检 / 趋势；**未运行 ≠ 零问题**分开显示；计数不泄露 | ✅ | `frontend/src/pages/quality/GovernanceQualityPanel.tsx` + `api/governanceQuality.ts` + `types/governanceQuality.ts`；6 例单测 |
| — | 交付**规则清单 / 问题对账 / 复检报告** | ✅ | `GET /rules`（七类逐条 + 处置建议 + 维护页路由）；`GET /issues`（问题对账）；`GET /batches` + `GET /issues/{id}/events`（复检报告） |
| — | 归档六件套 | ✅ | 本目录（`baseline/design/tasks/verification/rollback/summary`）+ 保留 `HANDOVER.md` |

## 本轮（2026-12-24 接手轮）修掉的 7 个失败

| # | 用例 | 性质 | 修法 |
|---|---|---|---|
| 1 | `test_c01_…只出现一个未解决问题` | **夹具缺陷** | `DataSource` 真实列名是 `type/host/port/database_name/username/password_encrypted/created_by`（**没有** `datasource_type/connection_url/owner`）⇒ 改夹具 |
| 2 | `test_c06_七类各放正常与异常样本…` | **夹具缺陷** | 同上 + `KnowledgeClaim.page_id` 有 FK ⇒ 先落 `wiki_page` 行；顺带补「结论有证据」的正常样本 |
| 3 | `test_c02_按类展示并跳回有权维护页` | **夹具/断言口径** | 本体类是「读开放」的共享资产（夹具种子会补种 header 类）⇒ 不能断言「唯一一条孤立问题」⇒ 改为「本用例造的那条在列表里」 |
| 4 | `test_c03_检查未运行与零问题分开显示且超时不记零` | **夹具缺陷** | 同 #1（首轮交接把它记成「API 缺 `total_visible`」，实为夹具先炸） |
| 5 | `test_c04_失权用户不能通过计数反推隐藏对象` | **断言口径 + 加固** | 响应是 camelCase（`totalVisible` / `byCategory`）⇒ 改断言；并补「隐藏对象**确实**有台账行」「可见对象**确实**在明细里」两侧断言（原先是空集断言恒真）+ 逐类逐条对账 |
| 6 | `test_c05_修复后复检关闭且再次出现保留前序历史` | **实现缺陷** | `scanner.recheckIssue` 的「仍命中」分支**不重开** ⇒ 关单后永远停在 CLOSED ⇒ 改为与批次口径一致：回 `OPEN` + 清关闭时间/证据 + `occurrence_count + 1` + 写 `REOPENED` |
| 7 | `test_c06_复发重开且不新建问题` | **断言口径**（+ #6 的实现缺陷） | 去重粒度是 **(对象, 规则, 版本)** ⇒ 一个对象可命中多条规则 ⇒ 取目标必须带 `ruleKey`；并给 `REGRESS_CLASS` 补属性（只命中一条规则） |

## 本轮**顺带发现并修掉的实现缺陷**（原交接清单未列，因为用例没跑到那一步）

| 缺陷 | 现象 | 影响 |
|---|---|---|
| 三列 select 直接喂 `dict()` | `dictionary update sequence element #0 has length 3` | **文档类与向量类整类 ERROR**（被「不记零」掩盖成「未知」） |
| 单列 select 用 `.all()` 建 `set` | 得到 1 元组集合 ⇒ `classId in liveClassIds` **恒为假** | **每个 join 都被误报成失效映射**、**每个已发布指标都被误报成依赖失效** |
| `maintenancePath` 填的是 **REST 接口路径** | `/ontology/properties` 是本体的**属性 REST 接口**，不是前端路由 | 前端跳过去落到 `*` 兜底路由 ⇒ **「跳回有权维护页」形同虚设** |
| C08「暂停新增扫描」**无机制** | 扫描端点一旦上线就恒开 | 新增 `ENABLE_GOV_QUALITY_SCAN`（默认关）|
