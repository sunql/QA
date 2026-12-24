# APP-01 低代码应用设计器 · 任务与实施记录

| 编号 | 任务 | 状态 | 落点 |
|---|---|---|---|
| **Δ** | 首项差异验证：两名维护者基于同一修订号发布不同配置 | ✅ | `verification.md` C09；`test_c09_same_revision_two_maintainers_only_one_takes_effect` |
| **T01** | 建立差异表（入口 / 调用链 / 数据读写 / 权限 / 开关 / 测试） | ✅ | `baseline.md` §1–§2 |
| **T02** | 以草稿修订号驱动八步向导（中途退出再进入；复制已发布版不覆盖原应用） | ✅ | `AiAppDesignerWizard.tsx` + `design.step` 过程态分区；`verification.md` C01 |
| **T03** | 按权限选择对象、指标、知识和模型（资源退役后定位失效项，不回退全量） | ✅ | `buildDesignerManifest` + `POST /designer/preview`；`verification.md` C02 |
| **T04** | 限制角色、工具和提示模板的可选范围（后端拒绝越界配置，凭据不入清单） | ✅ | 三道闸（DTO / 白名单 / 文本扫描）；`verification.md` C03 |
| **T05** | 试运行记录与候选摘要关联（改资源版本后原评测不能直接批准新版本） | ✅ | `candidateDigest` 排除 `design` 但含资源版本；`verification.md` C04 |
| **T06** | 复用差异、灰度和发布操作（双管理员同修订并发发布只成功一次） | ✅ | 既有 `publishVersion`；`verification.md` C05 |
| **T07** | 跨模块联验（第三个隔离只读样例：试运行 / 停用 / 恢复；无规则分支） | ✅ | `verification.md` C06（采购样例 + 生产比例样例） |
| **T08** | 恢复和交付（关闭向导入口，保留原管理页和已存草稿） | ✅ | `ENABLE_AI_APP_DESIGNER` 默认关 + 404 闸门；`verification.md` C07 / C08 |

## 建设顺序落点（任务书 §2）

| 任务书要求 | 落点 |
|---|---|
| 基本信息 | 向导第 1 步（`BASIC`）+ 新建应用弹窗（`AiApplicationsPage`） |
| 本体对象 | 第 2 步（`OBJECTS`）→ `catalog.objects` |
| 知识及指标 | 第 3 步（`KNOWLEDGE_METRICS`）→ `catalog.metrics` / `catalog.knowledgeSnapshots` |
| 模型提示词 | 第 4 步（`MODEL_PROMPT`）→ `catalog.modelConfigs` + 提示模板（凭据/SQL 扫描） |
| 获准工具 | 第 5 步（`TOOLS`）→ `catalog.tools`（只读白名单） |
| 角色 | 第 6 步（`ROLES`）→ `catalog.roles` + `catalog.rules`（RULE-01，可选） |
| 试运行评测 | 第 7 步（`TRIAL_EVAL`）→ 查询口径 / 数据集 / 评测报告 ID + 预检 |
| 发布 | 第 8 步（`PUBLISH`）→ 保存 → 校验 → 发布（期望修订号） |
| 暂存 | `POST /designer/drafts`（只落 DRAFT） |
| 复制为新草稿 | `GET /designer/selections`（清单反解）→ 另存为新 DRAFT（原版本不动） |
| 返回编辑 | `GET /designer/selections` + 恢复 `design.step` |
| 显示版本差异 | 既有 `GET /{appKey}/diff`（详情面板「比较版本」） |
| 错误定位 | `ValidationIssueRead`（field / reason / message / fixEntry）逐条渲染 |

## 新增文件

| 文件 | 行数量级 | 说明 |
|---|---|---|
| `backend/app/services/ai_application_designer.py` | ~160 | 核心：常量 / 开关闸门 / 凭据·SQL 扫描 / 配置摘要 / 载荷键 |
| `backend/app/services/ai_application_designer_catalog.py` | ~200 | 获准资源目录 |
| `backend/app/services/ai_application_designer_build.py` | ~600 | 选择键 ⇒ 清单（推导）/ 清单 ⇒ 选择键 |
| `backend/app/services/ai_application_designer_draft.py` | ~215 | 预检（不写库）/ 幂等草稿 / 版本反解 |
| `backend/app/tests/integration/_v15_app01_support.py` | ~200 | 共享夹具（常量 + 辅助函数，**非测试文件**） |
| `backend/app/tests/integration/test_v15_app_01_designer.py` | ~450 | 目录 / C01–C04 / 幂等（6 用例） |
| `backend/app/tests/integration/test_v15_app_01_designer_publish.py` | ~380 | C05–C09（6 用例） |
| `backend/app/tests/unit/test_v15_app_01_designer_unit.py` | ~185 | 凭据/SQL 识别 / 摘要分层 / 互转（21 用例） |
| `frontend/src/components/aiApplications/AiAppDesignerWizard.tsx` | ~690 | 八步向导 |
| `frontend/src/components/aiApplications/__tests__/AiAppDesignerWizard.test.tsx` | ~305 | 前端 6 用例 |

## 修改文件

| 文件 | 改动 |
|---|---|
| `backend/app/config.py` | 新增 `ENABLE_AI_APP_DESIGNER`（默认关） |
| `backend/app/services/ai_application_manifest.py` | `candidateDigest` 排除 `design`；新增**可选** `rules` 分区校验；导出 `makeIssue` |
| `backend/app/domain/ai_application_schemas.py` | 新增设计器 DTO（`extra="forbid"`）与读模型 |
| `backend/app/api/v1/ai_applications.py` | 新增 4 条设计器路由（`requireAdmin` + `requireApplicationAdmin` 双门禁） |
| `backend/app/tests/unit/test_feature_flags_two_state.py` | 两态表登记 `ENABLE_AI_APP_DESIGNER`（服务层闸门） |
| `backend/app/tests/integration/test_governance_write_route_auth.py` | 新增设计器路由**集合相等**守卫 + admin 门禁断言 |
| `frontend/src/{types,api}/aiApplications.ts` | 设计器类型与请求封装 |
| `frontend/src/pages/AiApplicationsPage.tsx` | 「新建应用」入口 + 向导挂载（原管理页行为不变） |
| `frontend/src/i18n/{zh-CN,en-US}.ts` | 设计器文案（双语） |

## ⚠️ 需要下游处理

- **新增 integration 测试文件 2 个**
  （`test_v15_app_01_designer.py` + `test_v15_app_01_designer_publish.py`）
  ⇒ **CI 基线需重算**（交 INT-08 统一核基线，本包**未**改 `baseline.csv`）。
- 新增 unit 测试文件 1 个（`unit/test_v15_app_01_designer_unit.py`）⇒ 同样计入 unit 基线。
- `_v15_app01_support.py` 是**共享夹具模块**（不以 `test_` 开头 ⇒ 不被收集为用例）。
