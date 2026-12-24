# APP-01 低代码应用设计器 · 验收证据

> 环境：`backend/`（worktree `.worktrees/v153-b`，分支 `feat/v15-app01`）；
> 基线 `origin/main` = `b7a10eda`；
> `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v153b`
> （**专用库**，5434）；
> `TEST_NEO4J_URI=bolt://localhost:7688`；`MILVUS_TEST_DB_NAME=qa_v153b`；
> `MILVUS_URI=http://127.0.0.1:19531`。
> **未连接任何业务源 / 生产库**；**未部署**；**未代签 G1–G5**。

## 0. 迁移状态

| 项 | 值 |
|---|---|
| 本包迁移 | **无（零迁移）** —— 未新增/修改任何 ORM 表或列 |
| 迁移 head | `0229`（唯一，`alembic heads` 输出 `0229 (head)`） |
| 数据副作用 | 无（清单内容写在既有 `ai_application_version.manifest` JSONB 内） |

## 1. 本包测试（后端）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v153b"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v153b"
export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_app_01_designer.py \
  app/tests/integration/test_v15_app_01_designer_publish.py \
  app/tests/unit/test_v15_app_01_designer_unit.py \
  app/tests/unit/test_feature_flags_two_state.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/integration/test_v14_p108_management.py \
  app/tests/unit/test_v14_p108_manifest.py \
  app/tests/unit/test_v14_p106_contract.py \
  app/tests/integration/test_v14_p108_runtime.py \
  app/tests/integration/test_v14_p108_procurement_migration.py \
  app/tests/unit/test_v15_int_04_contract.py
```

| 轮次 | 退出码 | 通过数 | 失败 | 备注 |
|---|---|---|---|---|
| 本包 + 回归（合并跑） | **0** | **188** | 0 | 含 P1-08 管理/清单/运行时/迁移回归 + INT-04 契约 |
| 本包单独（拆分后复跑） | **0** | **33** | 0 | 12 integration（7 + 5 publish）+ 21 unit |

| 文件 | 用例数 | 覆盖 |
|---|---|---|
| `app/tests/integration/test_v15_app_01_designer.py` | 6 | 目录、C01、C02、C03、C04、幂等保存 |
| `app/tests/integration/test_v15_app_01_designer_publish.py` | 6 | C05、C06（×2）、C07、C08、C09 |
| `app/tests/unit/test_v15_app_01_designer_unit.py` | 21 | 凭据/SQL 识别、摘要分层、清单⇄选择互转、DTO 越界字段 |
| `app/tests/integration/_v15_app01_support.py` | — | 共享夹具（常量 + 辅助函数，**非测试文件**） |

## 2. 本包测试（前端）

```bash
cd frontend
npm ci
npx tsc -b                 # 退出码 0
npm run build              # 退出码 0（tsc -b && vite build）
npx vitest run src/components/aiApplications/__tests__/AiAppDesignerWizard.test.tsx   # 退出码 0 · 6 passed
npx vitest run             # 退出码 0 · 333 files / 3270 tests passed
```

## 3. 验收矩阵（任务书 §4）

| 编号 | 输入与操作 | 必须断言 | 结果 | 证据（测试节点） |
|---|---|---|---|---|
| **C01** | 中途退出再进入、复制已发布版 | 步骤恢复，复制不覆盖原应用 | ✅ 通过 | `test_c01_draft_resume_restores_step_and_copy_keeps_original`：反解 `step=OBJECTS` 复原；保存 2 次仍为同一 `versionNo`；复制后原版本 `status=PUBLISHED` 且 `published_time` 非空，新行为 `DRAFT` |
| **C02** | 选择后资源退役，再点下一步 | 定位失效项，不回退到默认全量资源 | ✅ 通过 | `test_c02_retired_resource_is_located_not_silently_dropped`：停用工具 + 指标置 `DEPRECATED` ⇒ 422 且 errors 含 `("tools.toolNames","TOOL_DISABLED")` 与 `("metrics.metrics","METRIC_NOT_PUBLISHED")`；**草稿表零行**（预检失败不落库） |
| **C03** | 粘贴任意地址、SQL 或未批准工具配置 | 后端拒绝越界配置，凭据不入清单 | ✅ 通过 | `test_c03_out_of_scope_configuration_is_rejected`：`sql` / `connectionString` / `toolUrl` / `datasource` 四类字段 ⇒ **422**；写工具 ⇒ `TOOL_NOT_READONLY`；提示词含 `jdbc:...password=` ⇒ `CREDENTIAL_IN_TEXT`；提示词含 `SELECT ... FROM` ⇒ `SQL_IN_TEXT`；**版本表零行** |
| **C04** | 完成评测后修改一个资源版本 | 原评测不能直接批准新版本 | ✅ 通过 | `test_c04_eval_report_does_not_approve_changed_resource_version`：工具版本 +1 ⇒ `candidateDigest` 变化 ⇒ errors 含 `("evaluationReports.items[0].reportId","EVAL_REPORT_CANDIDATE_MISMATCH")`，`valid=false` |
| **C05** | 双管理员同修订并发发布 | 只成功一次，冲突方收到刷新提示 | ✅ 通过 | `test_c05_concurrent_publish_only_one_succeeds`：`asyncio.gather` 双发布 ⇒ 状态码 **[200, 409]**；409 的 `details.code=REVISION_CONFLICT`、`currentRevision=revision+1`；PUBLISHED 版本数 = 1；`published` 审计条数 = 1 |
| **C06** | 用现有资源配置第三个隔离只读样例 | 无需新增核心分支，能试运行、停用和恢复 | ✅ 通过 | `test_c06_third_isolated_readonly_sample_runs_disables_restores`：`app01-iso-readonly` 用**既有**语义发布/对象/指标/快照/模型/工具/角色 ⇒ 试运行 `overdueQty=60`（A 组织 D1+D6 = 30+30）；停用 ⇒ `DISABLED`；恢复 ⇒ `ACTIVE`（恢复时服务端重验活动版本资源）<br>`test_c06_production_sample_without_rules_is_readonly`：**无规则分支**（`rules.items=[]`）⇒ 生产比例样例 `value=73.33`（110/150 合计口径） |
| **C07** | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | ✅ 通过 | `test_c07_designer_rejects_non_admin`：非 admin 调目录 / 预览 / 保存草稿 ⇒ 全部 **403**；**版本表零行**（无扩权写入） |
| **C08** | 关闭向导入口，保留原管理页和已存草稿 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | ✅ 通过 | `test_c08_disabling_designer_keeps_management_page_and_drafts`：`ENABLE_AI_APP_DESIGNER=false` ⇒ 设计器两条端点 **404**；`GET /ai-applications` 与 `GET /ai-applications/{appKey}` 仍 **200**；**已存草稿仍在**（1 行 `DRAFT`） |
| **C09** | 两名维护者基于同一修订号发布不同配置 | 只允许一次生效，冲突方可重载且无重复发布记录 | ✅ 通过 | `test_c09_same_revision_two_maintainers_only_one_takes_effect`：两名管理员各建**不同配置**草稿（v1 / v2），同一 `revision` 并发发布 ⇒ **[200, 409]**；PUBLISHED 版本数 = 1；`published` 审计条数 = 1；活动版本 = 胜方；冲突方 `GET` 详情拿到最新 `revision` |

## 4. 三类负例（资源失效 / 模型缺失 / 权限不足）

| 负例 | 触发方式 | 实际结果 | 证据 |
|---|---|---|---|
| **资源失效** | 获准工具 `enabled=False`；指标 `status=DEPRECATED` | 预览 **422** + 字段级定位（`tools.toolNames` / `metrics.metrics`）；**不生成草稿**；发布路径另有服务端重验 | C02 |
| **模型缺失 / 停用** | `LlmConfig.is_active=False` 或能力非 chat/vision | `buildDesignerManifest` 产出 `MODEL_DISABLED` / `MODEL_NOT_CHAT` 字段级问题 ⇒ **422**，清单**不含**该模型 | `ai_application_designer_build.py`（`_validateModels` 同源校验器 + 设计器推导双查）；清单校验器既有断言 `test_v14_p108_manifest.py` 覆盖 `MODEL_DISABLED` / `MODEL_NOT_CHAT` |
| **权限不足** | 非 admin（DB 角色 `viewer`） | 设计器三端点全 **403**；**零写入**；不扩权 | C07 |

## 5. 守卫证据（集合相等型）

| 守卫 | 文件 | 断言 |
|---|---|---|
| 两态表 | `app/tests/unit/test_feature_flags_two_state.py` | `ENABLE_AI_APP_DESIGNER` 登记为**服务层闸门**（关 ⇒ 端点 404；开 ⇒ 可用）；`test_开关清单与config一致` 断言 `config.py` 的 `ENABLE_*` 与两态表**集合相等** |
| 路由门禁 | `app/tests/integration/test_governance_write_route_auth.py` | 新增 `test_designer_route_set_equals_expected`：**生产 app 的设计器路由集合与期望集合逐条相等**（多一条 / 少一条都红）；写路由（`POST /drafts`）与 admin-only 读路由（`catalog` / `selections` / `preview`）必须声明 `requireAdmin` + `getCurrentUser` |

> ⚠️ 生产 app 构造时**显式打开** `ENABLE_AI_APPLICATIONS`（默认关 ⇒ 枚举为空 ⇒ 空集假绿）。

## 6. 关键口径（不可让步）

1. **不新增应用专属路由或核心分支** —— 业务人员用**既有获准资源**（语义发布 / 业务对象 / KPI 指标 / 知识快照 / 模型 / 只读工具 / 角色 / 决策表 / 数据集）配置出应用；本包**未向业务面新增任何路由**，未新建运行服务（INT-05 消费既有发布契约）。
2. **禁止自行录入连接串 / 任意 SQL / 脚本 / 未批准工具** —— 三道闸（DTO `extra=forbid` / 服务端白名单 / 自由文本扫描）；写工具**不出现在目录**且**被服务端拒绝**。
3. **重复保存不重复发布** —— 同配置（去过程态摘要）复用同一 DRAFT 版本行；重复保存 3 次后版本表仍只有 1 行、`published` 审计 0 条。
4. **两个管理员同时发布仅一个成功** —— 期望修订号 + 行锁；实测状态码 **[200, 409]**。
5. **配置变更使旧评测批准失效** —— 候选摘要含资源版本、排除向导过程态；单测双向钉住（步骤推进不改摘要、资源版本变更必改摘要）。
6. **空集永不代表全量** —— 任一资源分区为空时必须带 `emptyReason`（既有 P1-08 校验器强制）。

## 7. 未覆盖 / 待验（**不代签**）

| 项 | 状态 | 责任人 / 复跑条件 |
|---|---|---|
| 生产环境部署与冒烟 | **未做**（本包不触碰生产） | 发版批次；开关 `ENABLE_AI_APPLICATIONS` + `ENABLE_AI_APP_DESIGNER` 同时打开 |
| G1–G5 签署 | **未代签** | 业务/安全负责人 |
| 业务人员真机操作（浏览器端到端） | **未做**（本包只有前端组件级用例） | 需要部署后的隔离环境 + 真实只读数据集 |
| RULE-01 规则**选中**分支（`rules.items` 非空） | **未跑通真实数据**：目录与校验已实现（可选分区），但本次联调用的规则集是测试夹具，**未在真实已发布规则上验证** | RULE-01 在目标环境有 `PUBLISHED` 规则集时复跑 `POST /designer/preview` |
| E2E（Playwright） | **未写** | 任务书建议的 `e2e/v15_app_01.spec.ts` 未实现；本包以 API 链路 + 组件级用例覆盖 |
| CI 基线重算 | **未做**（本包**未**改 `baseline.csv`） | **INT-08**：新增 2 个 integration 文件 + 1 个 unit 文件 ⇒ 需重算 |

## 8. 归档声明：需重算 CI 基线

本包新增测试文件（**未**修改 `baseline.csv`）：

| 类型 | 文件 | 数量 |
|---|---|---|
| integration | `backend/app/tests/integration/test_v15_app_01_designer.py` | 1 |
| integration | `backend/app/tests/integration/test_v15_app_01_designer_publish.py` | 1 |
| unit | `backend/app/tests/unit/test_v15_app_01_designer_unit.py` | 1 |
| 前端 vitest | `frontend/src/components/aiApplications/__tests__/AiAppDesignerWizard.test.tsx` | 1 |

⇒ **交 INT-08 统一重算基线**（本包不自行调分片、不改分母）。
