# APP-01 低代码应用设计器 · 结论

- **包**：APP-01（V1.5.1 · A 线 · AI 与问答 · 第 3 批）
- **日期**：2026-12-24
- **分支 / 工作区**：`feat/v15-app01` / `.worktrees/v153-b`
- **基线 HEAD**：`origin/main` = `b7a10eda`
- **状态**：**已实现 + 已本地提交**；**未 push / 未开 PR / 未合并 / 未部署**；
  **未放行生产**；**未代签 G1～G5**；**零迁移**（head 仍 `0229`）。

## 1. 做了什么（一句话）

**给 AI 应用装了一个「业务人员可用」的八步向导**：
基本信息 → 本体对象 → 知识及指标 → 模型提示词 → 获准工具 → 角色 → 试运行评测 → 发布；
向导**只提交选择键**，版本号 / 摘要 / 口径**全部服务端推导**；
**越界配置（连接串 / SQL / 未批准工具 / 凭据）后端直接拒**；
**资源退役时按字段定位并阻断推进**；
**同配置重复保存不重复发布**；
**两个管理员同时发布只有一个成功**。

## 2. 五条不可让步的口径（均已用测试钉住）

1. **业务方不录连接串 / 任意 SQL / 脚本 / 未批准工具**
   ⇒ 三道闸：DTO `extra="forbid"`（422）/ 服务端获准白名单（字段级 422）/
   自由文本凭据与 SQL 特征扫描（字段级 422）；
   **写工具不出现在目录**（`catalog.tools` 只含只读白名单）。
2. **获准资源来自已发布清单**
   ⇒ 目录只读**生效表**且带状态过滤（语义发布 ACTIVE/ARCHIVED、KPI PUBLISHED、
   快照 VALID、模型 is_active+chat/vision、工具 enabled+只读白名单、
   决策表 PUBLISHED/ARCHIVED）；**INT-02 的草稿层不参与**（只选已发布）。
3. **空集永不代表全量**
   ⇒ 任一资源分区为空必须带 `emptyReason`；选择键未命中 ⇒ 报错而非静默丢弃或扩成全量。
4. **配置变更使旧评测批准失效**
   ⇒ 候选摘要含资源版本、**排除向导过程态**；步骤推进不改摘要、改资源版本必改摘要。
5. **保存与发布分开；重复保存不重复发布**
   ⇒ 设计器只落 DRAFT；发布走既有 `publish`（期望修订号 + 行锁 + 服务端重验）；
   幂等键 = 去过程态的配置内容摘要 ⇒ 同配置复用同一版本行。

## 3. 关键设计决定

| 决定 | 理由 | 落点 |
|---|---|---|
| 选 **B 方案**（服务端按步骤推导）而不是「前端拼整份清单」 | 前端拼清单 ⇒ 版本号/摘要/口径可被注入 ⇒ 「获准资源」无法保证 | `design.md` §2 |
| 新增**可选** `rules` 分区（接 RULE-01），**不动**必填分区 | 既有清单逐字不变 ⇒ 摘要不变 ⇒ P1-08 全绿；RULE-01 未就绪可走**无规则分支** | `ai_application_manifest.py` |
| 向导步骤写入 `design` 分区，`candidateDigest` 排除它 | 「保存草稿换个步骤」若改摘要 ⇒ 已批准评测被误伤（假阻断） | `ai_application_manifest.py::candidateDigest` |
| 设计器端点**双门禁**（`requireAdmin` 依赖声明 + `requireApplicationAdmin` DB 权威） | 既满足「路由守卫」集合相等断言，又保住 DB 级 admin 权威 | `ai_applications.py` |
| 拆成 4 个服务文件（每个 < 600 行） | 遵守「小文件」约束 | `ai_application_designer{,_catalog,_build,_draft}.py` |

## 4. 交付物

| 类别 | 路径 |
|---|---|
| 后端服务 | `backend/app/services/ai_application_designer.py`（核心）、`…_catalog.py`（目录）、`…_build.py`（推导）、`…_draft.py`（草稿） |
| 后端接口 | `backend/app/api/v1/ai_applications.py`（4 条设计器路由） |
| 后端 DTO | `backend/app/domain/ai_application_schemas.py` |
| 前端 | `frontend/src/components/aiApplications/AiAppDesignerWizard.tsx`、`frontend/src/pages/AiApplicationsPage.tsx`、`frontend/src/{api,types}/aiApplications.ts`、`frontend/src/i18n/{zh-CN,en-US}.ts` |
| 测试 | `backend/app/tests/integration/test_v15_app_01_designer.py`、`…_designer_publish.py`、`backend/app/tests/unit/test_v15_app_01_designer_unit.py`、`frontend/src/components/aiApplications/__tests__/AiAppDesignerWizard.test.tsx` |
| 归档 | `Harness/changes/2026-12-24-v15-app01/`（六件套 + `deliverables/`） |

## 5. 测试结果（退出码 / 通过数）

| 命令 | 退出码 | 通过数 |
|---|---|---|
| 后端（本包 + 守卫 + P1-08/INT-04 回归，合并跑） | **0** | **188** |
| 后端（本包单独，拆分后复跑） | **0** | **33** |
| 前端 `npx tsc -b` | **0** | — |
| 前端 `npm run build` | **0** | — |
| 前端 `npx vitest run`（全量） | **0** | **3270**（333 文件） |

## 6. 验收矩阵

C01–C09 **全部通过**，逐条证据见 `verification.md §3`；
三类负例（资源失效 / 模型缺失 / 权限不足）见 `verification.md §4`。

## 7. 交接给下游

| 下游 | 交接物 | 状态 |
|---|---|---|
| **INT-08**（CI 基线） | 新增 **2 个 integration + 1 个 unit** 测试文件 ⇒ **需重算基线**；本包**未**改 `baseline.csv` | **待处理** |
| **RULE-01**（B 线） | 清单新增**可选** `rules` 分区（`code` + `version`，只读引用已发布规则）；**未就绪时走无规则分支**（已验证） | **待联调**：真实已发布规则集上尚未跑通 |
| **INT-05**（D 线） | 消费**既有**发布契约（`POST /{appKey}/versions/{versionNo}/publish` + `GET /{appKey}/resolve`）⇒ **本包不新建运行服务** | **可交接** |
| **发版批次** | `ENABLE_AI_APPLICATIONS` + `ENABLE_AI_APP_DESIGNER` 双开关（均默认关） | **未放行生产** |

## 8. 真实阻塞（**不代签**）

| 项 | 责任人 | 复跑条件 |
|---|---|---|
| 生产部署与冒烟 | 发版批次 | 双开关打开 + 隔离环境 |
| G1–G5 签署 | 业务 / 安全负责人 | — |
| 业务人员真机操作（浏览器端到端） | 业务方 | 部署后隔离环境 + 真实只读数据集 |
| RULE-01 **选中**分支的真实数据联调 | RULE-01 + 本包 | 目标环境存在 `PUBLISHED` 规则集 |
| E2E（Playwright `e2e/v15_app_01.spec.ts`） | 前端批次 | 本包只交付组件级用例 |
| CI 基线重算 | INT-08 | 本包已登记文件清单 |

## 9. 关联

- 任务书：`docs/1220/QA_Harness_V1.5.1/A_AI与问答/APP-01_低代码应用设计器.md`
- 总控：`docs/1220/QA_Harness_V1.5.1/00_总控与派单顺序.md`
- 计划：`docs/1220/QA_Development_Plan_V1.5.1.md`
- 前置：**P1-08 / INT-04**（应用模型唯一来源）、**INT-02**（已发布资源选择）、
  **RULE-01**（决策表）、**ONT-05**（沙箱授权）
- 规则：`Harness/rules/测试规范.md`、`Harness/rules/开发流程规范.md`、
  `Harness/rules/权限与安全.md`
- 归档：`Harness/changes/2026-12-24-v15-app01/{baseline,design,tasks,verification,rollback,summary}.md`
  + `deliverables/wizard-usecases.md`
- 相邻归档：`Harness/changes/2026-12-23-v15-rule01/`（RULE-01）、
  `Harness/changes/2026-12-23-v15-int05/`（INT-05）
