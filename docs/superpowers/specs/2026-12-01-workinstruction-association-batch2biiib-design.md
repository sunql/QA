# 批 2b-iii-b：模板关联 + 图文关联 + 复核 —— 设计

## 背景

批 2b-iii-a 落地了 Excel 作业指导书的基础设施（四契约表 + 绘图提取 + 图片 OCR 端点 + XLS 转换端点），
但三版式模板关联、图文关联算法、复核问题代码与复核 UI 均未实现。本批实现 V0.2 §4 的**模板关联**
（按声明式配置而非整表切分）、**图文关联**（候选多对多）、**复核最小闭环**（API + 最小复核页），
并修两个 2b-iii-a 遗留前置（worker BIFF8 转换接线 + offline-profile）。

**金标准**：五份真实样本已入仓 `backend/scripts/eval/samples/`（V0.2 §1 哈希精确匹配；
001 冲压 740 合并区/33 图；002-004 注塑精确匹配；005 装配包装 BIFF8 9 表/转换件 239 对象）。

## 目标

1. 前置两项：worker BIFF8 转换接线（.xls 生产可用）+ offline-profile 收编
2. 声明式模板配置 `workbook_template` 表（三版式种子随迁移入）
3. Worker 自动关联管线（parseProfile=WORK_INSTRUCTION ⇒ 网格/绘图落表后自动跑）
4. 问题代码评估（V0.2 §4.4 五类）
5. 复核 API（CAS 状态机）+ 最小复核页（左右对照逐条确认）

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| 模板机制 | **声明式模板配置**（`workbook_template` 表：定位词组列表/列映射/行带规则/图号正则 JSONB 声明式；匹配 = 表头词组命中打分；新车间版式 = 加配置不改代码；表头漂移按实际表头调整——V0.2 §4.1） |
| 运行时机 | **Worker 自动**：parseProfile=WORK_INSTRUCTION 的 xlsx/xls 在网格/绘图落表后自动跑关联 → CANDIDATE 候选 → 问题代码写入 run；复核是人后面的环节不阻塞管线（V0.2 §2） |
| 复核 UI | **最小复核页**：左右对照（左绘图对象/位置/匹配依据，右工步/检验项）逐条确认/拒绝 + 问题代码高亮；走批 1「解析块」抽屉模式，非全量工作台 |
| 低置信处置 | 识别失败/低置信 ⇒ relation 仍落 CANDIDATE + 问题代码标注（不阻塞管线，批 0 语义）；UNKNOWN 版式等待人工在复核页指定模板重跑 |

## 前置两项（本批开局必修）

| 项 | 内容 |
|---|---|
| BIFF8 接线 | worker spreadsheet 管线：.xls 先调 sidecar `/convert-xls` → 转换件走提取（`source_type=converted_xls`）→ 原件 .xls 另存 MinIO；修正 `graphic_persistence.py:194` 误导注释；解除 `.xls 生产可用` 阻塞门 |
| offline-profile | `backend/scripts/build_offline_images.py` 按 `--profile parse-engine` 收编 `qa-parse-engine:latest`；修正 compose 误导注释 |

## 数据模型（迁移 0185/0186）

### `workbook_template`（声明式模板配置）

| 字段 | 说明 |
|---|---|
| `id` / `template_key` | BigIntPk / `stamping`·`injection`·`assembly_packaging`（UNIQUE） |
| `template_name` | 显示名（冲压/注塑/装配包装） |
| `locate_phrases` JSONB | 定位词组列表（`["作业顺序","图片说明","控制重点"]` 等） |
| `column_map` JSONB | 列名 → 契约字段映射（含容量/频次拆分规则） |
| `step_band_rule` JSONB | 行带定义（步骤编号列 + 合并范围 → 父工步行带） |
| `figure_pattern` | 图号正则（默认 `图\d+`） |
| `enabled` | 亲和度打分参与开关 |

种子数据（随迁移 INSERT，insert-if-absent）：三版式规格按 V0.2 §4.1-4.3 的定位词组与字段映射落。

### `workbook_issue`（问题代码，新表）

| 字段 | 说明 |
|---|---|
| `id` / `version_id` / `parse_run_id` | BigIntPk / BigIntFk |
| `block_id`（可空） | 关联的问题块 |
| `issue_code` | `MISSING_FIELD` / `IMAGE_MISMATCH` / `PARAM_CONFLICT` / `POSSIBLE_MISSING_PAGE` / `DUPLICATE_PAGE`（CHECK） |
| `detail` JSONB | 问题描述/位置/冲突值 |
| `review_status` | `OPEN` / `RESOLVED`（CHECK） |

### 已有表扩展（迁移 0185/0186 内）

- `document_parse_run` 加 `workbook_issues` JSONB（run 级问题代码汇总，可空）或
  `workbook_issue` 表按 run 查询（二选一，实现时定并报告——推荐独立表，可逐条 RESOLVED）
- `graphic_relation` 无需迁移（`role/match_basis/review_status=CANDIDATE` 已在 0183）
- `graphic_evidence.confirmation_status` CHECK 已含 `CONFIRMED|REJECTED`（0182 已钉全量）

## Worker 自动关联管线

```
PARSE 段（parseProfile=WORK_INSTRUCTION 的 xlsx/xls）：
  网格落块（批 2b-ii）→ 绘图提取落证据（批 2b-iii-a）
  → BIFF8 .xls：先 sidecar /convert-xls → 转换件走全部既有路径
  → 模板识别（表头词组打分）→ 逐 sheet 按版式规则提取：
      行带（步骤编号列 + 合并范围）→ process_step（步骤原文/设备/物料/参数/控制点/警示，
      原始+规范化双列）
      检验要求 → inspection_item（父工步 FK；容量/频次按 column_map 拆字段）
      图号识别（步骤文字 ∪ 绘图层 extracted_text，figure_pattern 匹配）
        → graphic_relation（CANDIDATE；E245 重复图5 = 多行共存不覆盖）
  → 问题代码评估 → workbook_issue 落行（MISSING_FIELD/IMAGE_MISMATCH/
    PARAM_CONFLICT/POSSIBLE_MISSING_PAGE/DUPLICATE_PAGE）
  → 失败/低置信：relation 仍落 CANDIDATE + 问题代码标注（不阻塞管线）
```

- 关联跑在 `workbook_association.py`（新，纯函数化：`identifyTemplate(grid) -> (template, score)`、
  `associateLayout(grid, template) -> steps/inspections/relations/issues`）——可独立单测
- 复核确认链（批 2a 状态机语义）：relation CONFIRMED ⇒ 对应 evidence `confirmation_status=CONFIRMED`；
  relation REJECTED ⇒ evidence REJECTED；**候选（CANDIDATE）不参与 2b-iii-c 的 Milvus 片段生成**（2b-iii-c 边界）

## 复核 API（新 `workbook_review.py` 路由，双注册）

```
GET  /documents/{id}/workbook/review
       → {template: {...}|null, issues: [...], relations: [...], evidence: [...]}
       ACL = 密级权限（service.getDocument）
POST /documents/{id}/workbook/review/relations/{relationId}/decision
       {action: CONFIRM|REJECT, expectedRevision?} → CAS；确认链同步 evidence 状态
POST /documents/{id}/workbook/review/issues/{issueId}/resolve
       → RESOLVED（人工核对后关闭问题代码）
POST /documents/{id}/workbook/reassign-template {templateKey}
       → 未知版式人工指定后重跑关联（清旧 CANDIDATE 关系重生成；CONFIRMED 不动）
       ACL = admin
```

## 前端最小复核页

- 文档详情新增「作业指导书复核」入口（有 WORK_INSTRUCTION parse run 的文档显示）
- 左右对照：左 = 绘图对象列表（缩略图经授权预览/单元格区间/匹配依据）；右 = 工步/检验项列表
- 逐条确认/拒绝（admin），问题代码高亮（红/黄），OPEN 问题可标记 RESOLVED
- 版式 UNKNOWN/低置信 ⇒ 顶部提示 + 模板重选下拉（POST reassign）
- 走批 1「解析块」抽屉模式；页面 ≤400 行；i18n 双语

## 图片 OCR 文本接线（补 2b-iii-a 尾巴）

- graphic_evidence 的媒体（照片）→ sidecar `/ocr-image` → 文本写入 `extracted_text`
  （`source_type` 标 `ocr` 或在 extracted_text 前缀 `[OCR]` 区分）——管线内每媒体一次（预算内），
  供关联匹配（注解 NG 标签/图号常在照片标注里）与 2b-iii-b 证据链

## 测试与验收

- 模板识别纯函数单测：三版式定位命中/低置信/UNKNOWN/多版式并列边界
- 关联管线单测：合成网格 fixture 逐版式断言 process_step/inspection_item/graphic_relation 落表形状
- 五真实样本逐样本验收（金标准，真实栈）：
  - 001 冲压：识别 stamping；工步行带对照 §4.1；前后对照图区归工序级证据
  - 002-004 注塑：识别 injection；图号↔步骤候选（E245 重复图5 = 两行共存）
  - 005 装配包装（BIFF8 双轨）：识别 assembly_packaging；父工步+多条检验项；
    OP30/OP35 重复页码 ⇒ DUPLICATE_PAGE 问题代码
  - 问题代码：P145 称重频次冲突 ⇒ PARAM_CONFLICT（V0.2 §1 点名）
- 复核 API：CAS 409/确认链 evidence 同步/批量/ACL（admin 决策，查看密级权限）
- 前端：复核页 5 用例（列表渲染/确认/拒绝/问题代码高亮/UNKNOWN 提示）
- A5 回归不退步；parse/worker/versions 全绿
- 明确不做：Milvus 工步/缺陷片段与问答闭环（2b-iii-c）、LLM 辅助、OFD/印章、
  完整复核工作台（批量队列/权限分级——后续）、BIFF8 原生绘图提取器

## 影响面与部署

- 迁移 0185（workbook_template + 种子）/0186（workbook_issue）——或合并实现时定
- worker BIFF8 接线 + `build_offline_images.py` profile 收编
- sidecar `/ocr-image` 接线进管线（Task 2b-iii-a 已有端点）
- 新路由 `workbook_review.py` + 双注册；前端复核页 + 菜单/入口
- 部署顺序：迁移先于镜像；`PARSE_ENGINE_URL` 语义不变（灰度不变）

## 非目标（2b-iii-c 及后续）

Milvus 工步/缺陷/检验项片段与问答闭环、发布确认与业务生效日期校验、
LLM 辅助版式/字段识别、OFD/印章/邮件、完整复核工作台（批量队列/多文档/权限分级）、
BIFF8 原生绘图提取器（转换+预览双轨已覆盖）、大表行段切块。

## 关联

- V0.2 专项方案：`docs/1125/QA-System_Excel作业指导书统一解析方案_V0.2.md` §4（模板关联全文）、§5（填充语义）、§4.4（问题代码）
- 批 2b-iii-a：`docs/superpowers/specs/2026-11-30-excel-workinstruction-batch2biii-design.md`
- 批 2a 复核机制：`docs/superpowers/specs/2026-11-30-document-parse-batch2a-design.md`（CAS 修订链同构）
- 五样本金标准：`backend/scripts/eval/samples/`（已入仓）
