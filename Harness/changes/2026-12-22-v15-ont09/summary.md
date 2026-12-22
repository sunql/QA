# 变更：v15-ont-09

- **日期**：2026-12-22
- **作者**：Claude（V1.5.1 C 线 · ONT-09 模板预检部分）
- **Phase**：V1.5.1 C 知识与本体 · ONT-09
- **状态**：in-review
- **关联变更**：[ONT-09 任务书](../../../docs/1220/QA_Harness_V1.5.1/C_知识与本体/ONT-09_行业模板与批量导入导出.md)（INT-02 草稿写入为未合入前置）
- **迁移版本**：无（不在本包新增迁移；head 保持 0225，不占 0226/0227）
- **MEMORY**：[MEMORY.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/MEMORY.md)（本包未改用户记忆索引）

## 1. 需求

V1.5.1 要求 C 线 ONT-09「已有解析和映射 ⇒ 补模板版本、导入预检、冲突与幂等回读」，且「可提前做 ONT-09 模板预检」。
验收（用户视角可测量）：
1. 交付采购、供应商、物料三套**版本化 JSON 模板**（稳定编码、父子关系、属性类型、约束、映射与责任归属）；
2. 导入**先只读预览**新增 / 修改 / 冲突 / 无变化项，提供文件、行列、字段错误与依赖原因；默认不因缺行删除既有对象；
3. 同一文件重复导入新增为 0（按稳定编码幂等回读）；缺引用、重复编码、循环继承、权限不足与中断均不污染生效版；
4. Excel 与 JSON 各完成一次导出 → 空环境重建 → 再导出，业务结构等价；
5. 导出排除密钥与无权资源；批量确认只生成草稿（依赖 INT-02 草稿写入，本包登记为阻塞）。

## 2. 设计评审

| 维度 | 方案 A（采用） | 方案 B（未采用） |
|---|---|---|
| 模板载体 | **版本化 JSON**（`ont-template/v1`）为规范模型；Excel 为同一模型的 5 表投影 | 仅 Excel；或复用 `scripts/import_ontology.py` 的无版本 JSON（缺约束/责任/行级错误） |
| 校验位置 | 无 IO 共享校验器（`common/rules/json/validation`），JSON/Excel 共用，供 ONT-07/08 复用 | 路由内零散校验（无法共享、行列定位不统一） |
| 写入策略 | 只读预检 + 差异模型；`apply` 恒 409 待 INT-02（不造第二写入口） | 复用既有 CRUD 直接写生效版（违反「批量确认只生成草稿」且绕过 INT-02 单一写入口） |
| 权限/脱敏 | 字段白名单 + `redactSecrets` + 非 admin owner 收窄 + 排除墓碑/无权依赖 | 全量导出（可能带出他部门对象/ACL 元数据/文本内嵌凭据） |

**决定**：采用方案 A。与 INT-02 解耦（不 import PR #285 代码、不占迁移号），复用 `makeJoinKey`、`redactSecrets`、`requireAdmin` 与既有本体模型/CRUD。

## 3. 数据模型变更

**无**：不新增/修改表、列、索引、CheckConstraint；无迁移文件（`alembic head` 保持 `0225_relation_validity_window.py` 单 head）。

## 4. 接口契约变更

新增路由（`backend/app/api/v1/ontology_templates.py`，挂载 `/api/v1`，继承登录态 + 既有中间件依赖链）：

| 方法 | 路径 | 鉴权 | 契约 |
|---|---|---|---|
| GET | `/ontology/templates` | 登录 | `list[OntologyTemplateSummary]{templateCode,templateName,templateVersion,schemaVersion,classCount,propertyCount,joinCount,relationCount,description}` |
| GET | `/ontology/templates/{templateCode}?format=json\|xlsx` | 登录 | 版本化模板 JSON / xlsx；未知编码 404 |
| GET | `/ontology/export?format=json\|xlsx` | 登录 | 当前生效版导出（脱敏 + 非 admin 按 owner 部门收窄） |
| POST | `/ontology/import/preview` | 登录 | JSON 模板 → `TemplatePreviewResult`（只读、零写入） |
| POST | `/ontology/import/preview-xlsx` | 登录 | multipart `file`（5MB 上限）→ `TemplatePreviewResult` |
| POST | `/ontology/import/apply` | **admin** | 非 admin 403；admin 恒 409 `ConflictError`，`details={code:"ONT09_DRAFT_WRITE_PENDING_INT02", blocker:"INT-02", target:"draft", writesPerformed:0}` |

`TemplatePreviewResult`：`schemaVersion/templateCode/templateVersion`、`dryRun=true`、`writesPerformed=0`、
`hasErrors`、`diffSkipped`、`issues[TemplateIssue]`、`errorCount`、`warningCount`、
`summary{classes,properties,joins,relations:{added,modified,conflict,unchanged,total}}`、
`changes[TemplateChangeItem{entityType,code,status,sheet,row,fields[{field,before,after}],reason,fixHint,dependsOn}]`、
`resolvedOrder[]`、`deletion{policy:"none",wouldDelete:0,existingNotInTemplate:{...}}`、
`apply{available:false,target:"draft",blocker:"INT-02",message}`。

`TemplateIssue`：`severity/code/message/fixHint/file/sheet/row/column/field/path/value`。

## 5. 实现要点

- `backend/app/services/ontology_template_common.py`：版本常量、`SourceLocation/RawTemplate/ParsedTemplate`、`makeIssue`（Excel 行列表头 ↔ JSON path 统一）。
- `backend/app/services/ontology_template_rules.py`：字段级校验（必填/编码格式/类型/长度/约束：正则编译、枚举去单引号 ≤50、数值 min≤max）。
- `backend/app/services/ontology_template_json.py`：JSON 逐项容错解析 → `finalizeTemplate`。
- `backend/app/services/ontology_template_validation.py`：元数据版本、稳定编码去重、引用校验（含「依赖原因」）、循环继承（拼接既有父类边）、拓扑排序、模型构造。
- `backend/app/services/ontology_template_catalog.py`：三套自包含内置模板（`procurement` 6 类 / `supplier` 4 类 / `material` 4 类；含父子、约束、join、relation、责任归属）。
- `backend/app/services/ontology_template_excel.py`：openpyxl 读写（Meta/Classes/Properties/Joins/Relations；缺必填列 sheet 级阻断；分块上传 5MB 上限由路由层）。
- `backend/app/services/ontology_template_service.py`：现行版快照（仅 SELECT）、差异对比（null=不覆盖；墓碑=冲突；新增类依赖原因）、缺行不删策略（`existingNotInTemplate` 仅计数）。
- `backend/app/services/ontology_template_export.py`：白名单字段构造、`redactSecrets` 脱敏、非 admin 按 `object_owner ∈ departments` 收窄（父类不可见则子类一并排除）、墓碑排除、确定性排序。
- `backend/app/schemas/ontology_template.py`：camelCase DTO 契约。
- 注册：`backend/app/main.py` 与 `backend/app/tests/_testapp.py` 各加一行 router 引入 + 同依赖 include。
- 依赖注入：`Depends(getCurrentUser)`（router 级）、`Depends(requireAdmin)`（仅 apply）、`Depends(getDb)`；无 LLM/Milvus/Neo4j 依赖。

## 6. 测试

- 新增单测 `backend/app/tests/unit/test_v15_ont_09_templates.py`（**21 passed**）：三套模板自包含与 Excel⇄JSON 等价、未知版本、缺必填字段/列、重复编码（JSON/Excel 定位）、约束/长度/自环、乱序父子（JSON/Excel）、缺引用、循环继承（模板内与既有边拼接）、warning 列未声明、坏 xlsx。
- 新增集成 `backend/app/tests/integration/test_v15_ont_09_template_preview.py`（**12 passed**，真实 PG + 完整 API 链路）：模板目录与下载、空环境预检新增计数与零写入、错误输入定位与零写入、导出→既有 admin API 重建→再导出等价、重复预检新增 0、缺行不删、墓碑冲突、脱敏与权限收窄、`apply` 403/409、坏文件中断零污染。
- 回归：`test_v14_d03_inheritance.py`、`test_v14_ont03_governance.py`、`test_v14_p105_relation_keys.py`、`test_route_auth_guard.py`、`test_v14_d09_route_dedup.py` 全通过；**合并串行总跑 73 passed，退出码 0**；`git diff --check` 退出码 0。
- 覆盖率：未本地跑全量 `--cov=app`（测试规范禁止 AI 执行体全量覆盖率）；交 CI 分片门禁。
- ⚠️ **新增 1 个 integration 文件 ⇒ 需重算 CI 基线**。

## 7. 安全审查

人工按安全清单核对（配额受限未调用独立 security-reviewer agent）：

- 鉴权：全部新路由带 `getCurrentUser`（`test_route_auth_guard.py` 通过）；`apply` 额外 `requireAdmin`，非 admin 403。
- 输入校验：版本/必填/类型/长度/约束/引用/环全部结构化拒绝；上传分块 + 5MB 硬上限；坏 xlsx 不 500。
- 越权/泄漏：导出字段白名单不含 `object_owner`/凭据/数据源；非 admin 仅本部门 owner 资源（含父类闭包与端点过滤）；墓碑不导出。
- 密钥：文本字段经既有 `redactSecrets`（URL userinfo / query 凭据 / 裸 `sk-` → `***`），集成测试断言明文不出现。
- 写入面：预检仅 SELECT，`writesPerformed=0` 并由 DB 行数（含 audit）前后相等断言；`apply` 恒 409 无写入。
- 结论：无 CRITICAL / HIGH 发现；LOW：无速率单独配置（沿用全局 rateLimitDep）。

## 8. 部署验证

- **未部署、未连生产、未推送/未开 PR/未合并**（按任务纪律）。
- 未做 docker compose 冒烟（本包只读 API，无镜像/迁移/配置变更）；端点冒烟由集成测试经 ASGI 完整链路覆盖（6 条新路由均被调用断言）。
- 真实数据验证脚本：**不适用**（无 SQL Guard / 写 SQL / 迁移改动；全部为只读 SELECT 查询既有 ORM）。
- 生产侧模板与批量导入现状：**unknown**。

## 9. 关联

- 任务书：`docs/1220/QA_Harness_V1.5.1/C_知识与本体/ONT-09_行业模板与批量导入导出.md`
- 总控：`docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md`（§1 C 线首批指令、§2 表 C ONT-09 行）
- 计划：`docs/1220/QA_Development_Plan_V1.5.1.md` §6 ONT-09
- 归档：`Harness/changes/2026-12-22-v15-ont09/{baseline,design,tasks,verification,rollback,summary}.md`
  + `templates/{procurement,supplier,material}.{json,xlsx}`、`field-guide.md`、`error-samples.json`、`rollback.md`（批次恢复记录）
- Rules：`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`、`Harness/rules/权限与安全规范.md`
- 回退：`Harness/changes/2026-12-22-v15-ont09/rollback.md`
- 交接：ONT-07 共用校验器（`ontology_template_json.parseJsonTemplate` + `ontology_template_validation.finalizeTemplate` + `TemplateIssue`）；ONT-08 复用预览与错误模型（`TemplatePreviewResult` / `TemplateChangeItem`）；INT-02 接入 `apply` 草稿写入

## 明确没有做的事（不代签）

- 未合入 INT-02（PR #285/迁移 0226）相关代码；未新增迁移；未创建/未发布任何草稿；未实现批次撤销与重试落库。
- 未改前端（无模板/预检 UI）；未跑前端构建/测试。
- 未改 `baseline.csv` 与 CI 分片；**已在归档声明新增 integration 文件需重算基线**。
- 未触碰生产、未代签 G1–G5、未改他线契约；生产未知一律写 `unknown`。
- 未推送、未开 PR、未合并（仅本地 commit）。
