# APP-01 低代码应用设计器 · 设计

## 0. 一句话

**「向导只提交选择键；版本号/摘要/口径全部服务端推导；越界配置后端拒绝；
失效资源按字段定位并阻断推进；同配置重复保存不重复发布。」**

## 1. 架构

```
                    ┌──────────── 设计器（APP-01 · 新增面）────────────┐
 业务人员 ──► AiAppDesignerWizard（前端 · 八步向导）
                    │  ① 基本信息 ② 本体对象 ③ 知识及指标 ④ 模型提示词
                    │  ⑤ 获准工具 ⑥ 角色 ⑦ 试运行评测 ⑧ 发布
                    │  只提交「选择键」，不提交版本号 / 摘要 / 口径
                    ▼
        POST /ai-applications/designer/preview   （不写库）
        POST /ai-applications/designer/drafts    （只落 DRAFT）
        GET  /ai-applications/designer/catalog   （获准资源目录）
        GET  /ai-applications/designer/selections（清单 ⇄ 选择键互转）
                    │
                    ▼
        ai_application_designer.buildDesignerManifest()
          · 逐项从**生效表**推导（发布版本 / 对象版本 / 指标版本 /
            快照摘要 / 模型名 / 工具版本 / 角色码 / 规则 code+version）
          · 任一选择键不在获准集合 ⇒ 字段级问题（不静默丢弃）
          · 自由文本（提示词）过凭据 / 连接串 / SQL 特征扫描
                    │
                    ▼
        ai_application_manifest.validateManifest()（P1-08 既有校验器）
          · 逐项引用 / 状态 / 只读性 / 评测摘要 / 空集 emptyReason
                    │
                    ▼
        ai_application_service（既有版本状态机）
          DRAFT → VALIDATED → GRAY → PUBLISHED（期望修订号 + 行锁）
```

## 2. 候选方案对比（≥ 2 个）

| 方案 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| **A. 前端拼整份清单** | 前端按八步收集字段，直接提交完整 manifest 给既有 `PUT /versions` | 改动最小；但①前端可注入任意字段（版本号/摘要/口径）⇒「获准资源」无法保证；②资源失效只能在保存后才知道 | ❌ 否决（与「禁止自行录入」硬约束冲突） |
| **B. 服务端按步骤推导（选定）** | 前端只提交选择键；服务端从生效表推导全部派生字段并逐项校验 | ①越界配置无处可藏；②失效资源在「下一步」即被字段级定位；③新增面集中在一个服务文件里，回退=关开关 | ✅ **选定** |
| **C. 新建「应用模板」表** | 把八步拆成独立模板/步骤表 | 步骤可独立版本化；但要新增迁移（head 0229 需顺延 0230）且与 P1-08 版本模型双轨 ⇒ 状态同步风险 | ❌ 否决（零迁移优先；模型双轨违背「以 INT-04/P1-08 应用模型为唯一来源」） |

## 3. 关键决定

### 3.1 「过程态」与「内容态」分离（`design` 分区）

清单新增**可选**分区 `design = {step}`，记录向导走到第几步。

- `manifestDigest`（完整清单摘要）**含** `design` ⇒ 步骤推进后必须重新校验（正确的安全姿态）；
- `candidateDigest`（候选内容摘要）**不含** `design` ⇒ 推进步骤**不会**误伤已批准的评测；
- 配置内容（资源版本 / 提示词 / 规则引用）一变 ⇒ 候选摘要必变 ⇒ **旧评测自动失效**。

> ⚠️ 若不分离，「保存草稿换个步骤」就会让已批准评测全部失效（假阻断）；
> 若不排除 `design`，评测批准会被过程态绑架。两者必须同时成立，故单测钉住。

### 3.2 `rules` 是**可选**分区（接 RULE-01）

`_RESOURCE_SECTIONS`（必填分区）**不动**；`rules` 走 `_OPTIONAL_RESOURCE_SECTIONS`
——只有清单里出现该键才校验。

- 规则集归属 B 线，本包只**引用已发布规则**（`code` + `version`），**不改规则契约**；
- RULE-01 未就绪 ⇒ `rules.items = []` + `emptyReason` ⇒ **无规则只读应用**可完整走通全流程；
- 既有清单（无 `rules` 键）**逐字不变** ⇒ 摘要不变 ⇒ P1-08 全部既有断言不受影响。

### 3.3 保存与发布分开 + 幂等

- 设计器只写 `DRAFT`（`ai_application_version.status = 'DRAFT'`）；
- 发布仍是既有 `POST /{appKey}/versions/{versionNo}/publish`（期望修订号 + 行锁 + 服务端重验）；
- 幂等键 = **配置内容摘要** `designerConfigDigest(manifest)`（去掉 `design`）——
  同配置重复保存 ⇒ 复用同一版本行（只更新步骤），**不新建版本、不重复发布**。

### 3.4 越界拒绝的三道闸

| 闸 | 位置 | 拦什么 |
|---|---|---|
| ① DTO `extra="forbid"` | `AiAppDesignerSelections` | `sql` / `connectionString` / `toolUrl` / `datasource` 等字段 ⇒ **422** |
| ② 获准白名单 | `buildDesignerManifest` | 未发布 / 已停用 / 非只读的工具、指标、快照、模型、对象、规则、角色 ⇒ **字段级 422** |
| ③ 自由文本扫描 | `containsCredentialLikeText` / `containsSqlLikeText` | 提示模板里的连接串 / 凭据 / 私钥 / 任意 SQL ⇒ **字段级 422** |

另：**分子/分母字段**必须是该数据集载荷中**真实存在**的键（`collectPayloadKeys`）
⇒ 不能是任意表达式。

## 4. 接口契约

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/v1/ai-applications/designer/catalog` | 获准资源目录（8 类资源 + 查询口径 + 数据集） |
| POST | `/api/v1/ai-applications/designer/preview` | 按选择推导清单并校验（**不写库**） |
| POST | `/api/v1/ai-applications/designer/drafts` | 保存向导草稿（同配置幂等） |
| GET | `/api/v1/ai-applications/designer/selections?appKey=&versionNo=` | 清单 ⇄ 选择键反解（复制已发布版 / 恢复草稿） |

- 全部挂在既有 `ai_applications` router（随 `ENABLE_AI_APPLICATIONS` 整组注册）；
- 再叠 `ENABLE_AI_APP_DESIGNER`（**默认关**）⇒ 关闭时这 4 条对外 **404**；
- 鉴权：`requireAdmin`（依赖声明）+ `requireApplicationAdmin`（DB 级 admin 权威）**双门禁**。

## 5. 数据模型变更

**无**。本包**零迁移**（迁移 head 保持 `0229` 唯一）：

- 未新增/修改任何 ORM 表或列；
- 清单的 `rules` / `design` 是 **JSONB 内容**（`ai_application_version.manifest`），
  不是表结构变更 ⇒ 无需迁移、无 `downgrade` 风险。

## 6. 风险与兜底

| 风险 | 兜底 |
|---|---|
| 目录里出现不该出现的资源 | 目录只读**生效表**且带状态过滤；写工具由 `READ_ONLY_HANDLER_REFS` 白名单排除（集成测试断言写工具**不出现**） |
| 前端绕过目录直接构造请求 | 服务端**重新校验**每个选择键（不信前端目录）；DTO `extra=forbid` |
| 并发发布双写 | 既有 `expectedRevision` + `SELECT FOR UPDATE` ⇒ 集成测试并发断言 `[200, 409]` |
| 资源中途退役 | 预检 + 发布时**服务端重验**双保险；失效项字段级定位，不回退全量 |
