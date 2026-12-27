# APP-01 应用设计器带规则发布 · 回退（rollback.md）

> ⚠️ 本包**零迁移**（head 保持 `0233`）⇒ **无需 downgrade**，也**无需**数据回滚。

## 1. 回退触发条件

| 条件 | 处置 |
|---|---|
| 收紧规则引用后，**生产已有应用**被误拦（发布 422 或运行面 409 `VERSION_RESOURCES_UNAVAILABLE`） | 走 §3.1 **单点回退** |
| 界面下拉的禁用 / 中文标记有缺陷（用户看不到原因） | 走 §3.2 **仅回退前端** |
| 判定闸有误判（有效规则被拦 / 无效规则被放行） | 走 §3.1 **单点回退** |
| 整体不可用 | 走 §2 **整包回退** |

## 2. 整包回退（回到 `origin/main` = `e3729816`）

```bash
# ① 关闭设计器入口（**首选**：不动代码、保留已存草稿与原管理页）
#    两个开关默认关 ⇒ 生产本就未启用；确认生产配置：
#      ENABLE_AI_APPLICATIONS / ENABLE_AI_APP_DESIGNER
#    关闭后：设计器端点 404；GET /ai-applications 与 GET /ai-applications/{appKey} 仍 200；
#            已存 DRAFT 仍在库（1 行不改）

# ② 若已合入主线 ⇒ 回退该提交（本包尚未合并，暂不适用）
git revert <commit>            # 或按发布批次回退镜像 / 版本
```

**回退后必须复查**（同 C08 判据）：

```bash
# 设计器端点 404
curl -s -o /dev/null -w '%{http_code}\n' -H "X-User-Id: <admin>" \
  "$BASE/api/v1/ai-applications/designer/catalog"
# 原管理页仍 200
curl -s -o /dev/null -w '%{http_code}\n' -H "X-User-Id: <admin>" \
  "$BASE/api/v1/ai-applications"
```

## 3. 单点回退（推荐：只回退一处，不动其余）

### 3.1 只回退**判定收紧**（保留目录字段与前端禁用）

回退两个调用点即可让「退役 / 过期规则」重新可选（**回到本包之前的行为**）：

| 文件 | 回退内容 |
|---|---|
| `backend/app/services/ai_application_manifest.py` | `_validateRules` 改回 `if row.status not in ("PUBLISHED", "ARCHIVED"):` 分支 |
| `backend/app/services/ai_application_designer_build.py` | 规则推导改回 `elif rule.status not in ("PUBLISHED", "ARCHIVED"):` 分支 |

> ⚠️ 回退后**必须**同时在目录侧把 `retired` / `expired` / `notYetEffective` 标成可选，
> 否则会出现「界面禁用、服务端放行」的不一致（界面比后端严 ⇒ 用户以为选不了）。
> **首选做法**：直接整包回退（§2），不要手工拆。

### 3.2 只回退**前端**（保留后端收紧）

```bash
git checkout <base> -- \
  frontend/src/components/aiApplications/aiAppCatalogOptions.ts \
  frontend/src/components/aiApplications/aiAppLabels.ts \
  frontend/src/types/aiApplications.ts \
  frontend/src/i18n/zh-CN.ts frontend/src/i18n/en-US.ts
```

⚠️ 回退后界面**不再**提示 / 禁用不可选规则 ⇒ 用户会填完才看到 422
（违反《界面可用性与可理解性规范》的「前端禁用覆盖后端拒绝前提」）⇒ **只作临时止血**。

## 4. 数据回退

| 对象 | 是否需要回退 | 说明 |
|---|---|---|
| `business_rule_set` | **否** | 本包**只读**规则表，从不写规则表 |
| `ai_application_version.manifest` | **否** | 本包只经既有设计器端点写 DRAFT；清单分区形状未变（`rules` 仍是既有可选分区） |
| `ai_application_version`（新增行） | 可选 | 本包测试与走查产生的草稿行；按既有「草稿按前缀回收」惯例清理，**不得**删历史发布行 |
| 审计 outbox | **否** | 既有审计机制，不清理 |

## 5. 回退后必跑

```bash
cd <worktree>/backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a4' \
.venv/bin/python -m pytest \
  app/tests/integration/test_v15_app_01_designer.py \
  app/tests/integration/test_v15_app_01_designer_publish.py \
  app/tests/unit/test_v15_app_01_designer_unit.py \
  app/tests/integration/test_governance_write_route_auth.py -q -p no:randomly

cd <worktree>/frontend
./node_modules/.bin/vitest run --coverage    # 看退出码；functions ≥ 80%
```

判据：退出码 0、摘要**无 `Errors` 行**、functions ≥ 80%。

## 6. 恢复（正向）

- 规则侧：**重新发布**当前版本（`POST /api/v1/business-rules/{code}/publish`）⇒
  应用重新指向 `PUBLISHED` 版本 ⇒ 运行面恢复（`GET /{appKey}/resolve` 回到 200）。
- 规则侧：**回退**（`POST /api/v1/business-rules/{code}/rollback`）⇒ 恢复前版为 `PUBLISHED`
  ⇒ 引用前版的草稿可再次发布。
- 应用侧：改选当前已发布版本 ⇒ 重新保存草稿 ⇒ 校验 ⇒ 发布（期望修订号）。

> ⚠️ **回退不恢复已撤权限**：规则被下线 / 撤权后，应用回退到旧版本**不会**让规则重新生效
> （符合 T08「退回旧版本不恢复已撤权限」）。
