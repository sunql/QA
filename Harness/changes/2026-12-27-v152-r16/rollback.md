# R16 应用运行时规则实际执行核验 · 回退（rollback.md）

> 本包**零迁移**（head 保持 `0233`）⇒ 无需 downgrade / 数据迁移回滚。
> 隔离环境内已按 T08 恢复：规则版本回退到 V1、应用版本回退到 V1、进程内缓存清理；
> 旧运行与对照证据保留在库中（不删除历史）。

## 1. 回退触发条件

| 条件 | 处置 |
|---|---|
| 规则参与执行后，V1 采购应用结果偏离 60 件 / 甲 30 件 | §3.1 规则与业务代码单点回退（先回退规则/应用版本，再回退代码） |
| 规则退役/过期/定义损坏未按 409 fail closed，输出假正常数 | §2 整包回退代码 |
| 三端（内部/REST/MCP）结果不一致或跨组织泄露 | §2 整包回退；保存证据并暂停相关路径 |
| 开放面开关关闭行为异常 | 关闭 `ENABLE_OPEN_API_DOMAIN_PORT`（默认关）即恢复默认拒绝；必要时 §2 |
| 前端/浏览器异常 | 本包**未改前端** ⇒ 无需前端回退 |

## 2. 整包代码回退

```bash
# 本包未 push / 未合并；在本分支直接回退提交（发布批次按镜像/版本回退）
git revert <r16-feat-commit> <r16-test-commit>   # 或发布负责人按批次回退镜像
```

回退后恢复的行为 = `fe2fe77e` 基线：`runQuery` 不消费 `manifest["rules"]`，
`runContract` 无 `ruleCode/ruleVersion`；规则引用仍可发布与校验（安全性不低于基线）。
回退后必跑（隔离库）：

```bash
cd <worktree>/backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_r16' \
python3 ~/.qa-tools/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/integration/test_v152_app_01_l1_joint.py \
  app/tests/unit/test_v15_int_04_contract.py \
  app/tests/integration/test_v152_app02_entry.py -q -p no:randomly
```

判据：退出码 0（无新增失败）；台账见 `verification.md`。

## 3. 单点回退（只回退某一处）

### 3.1 只回退规则执行（保留 runContract 字段与测试）

- 删除/停用 `backend/app/services/ai_application_rule_execution.py` 的调用：
  `ai_application_runtime.runQuery` 移除 `applyApplicationRules(...)` 两处（基础结果
  缓存分支与统一分支之后）；`result_adapter` 字段可保留（无 rules 时为 null）。
- 回退后：规则仅被引用/校验，不参与执行（回到基线）。

### 3.2 只回退应用版本 / 规则版本（隔离环境 T08 实操）

```bash
# ① 规则版本回退：v2（演练）归档，v1（正式）恢复 PUBLISHED / effective_to=None
POST /api/v1/business-rules/PROCUREMENT_LINE_JUDGEMENT/rollback     (admin, 四眼既有审计)
# ② 应用版本回退：active 回到 v1（引用规则 v1）
GET  /api/v1/ai-applications/procurement-readonly
POST /api/v1/ai-applications/procurement-readonly/rollback
     {"targetVersionNo": 1, "expectedRevision": <当前 revision>}
# ③ 清理隔离进程内缓存（应用/数据集失效已有路径；进程级清理）
clearApplicationResultCache(); clearUnifiedQueryCache(); business_rule_registry.invalidate(None)
```

**必须复查**：`POST /query` 采购 A = 60 件 / 甲 = 30 件；`ruleVersion=1`；
生产 = 73.33%；旧 V1 运行可读且保留 `ruleVersion=1`；演练 V2 运行行仍在库（不删除历史）。

### 3.3 只关闭新增能力（不动代码）

- 规则默认不执行的前提是清单不含 `rules.items`；将应用版本改回无规则清单（既有
  管理面发布新版本 / 回退无规则版本）即可让该应用恢复原逻辑；
- 开放面：关闭 `ENABLE_OPEN_API_DOMAIN_PORT`（默认关）⇒ REST 503 `DOMAIN_PORT_UNBOUND`、
  MCP 外部发现/调用 `MCP_TOOL_NOT_ALLOWED`（与基线一致）；
- 本包**无新增开关**。

## 4. 数据回退与保留

| 对象 | 处置 |
|---|---|
| `business_rule_set`（本包测试发布） | 仅隔离测试库内由测试夹具创建；经 REST 回退 v1；**不触碰生产规则表** |
| `ai_application_version` | 测试库内由 API 创建；回退 active 到 v1；保留历史版本行（不删除） |
| `ai_application_run` / `session` | **保留**旧运行与对照证据（禁止删除历史）；测试库由夹具按测试隔离清理 |
| `audit_outbox` | 保留（委托 ALLOW/DENY 审计，含 reasonCode） |
| 进程内缓存 | 测试 fixture 与 T08 步骤清理 `_RESULT_CACHE` / `_UNIFIED_CACHE` / 规则 registry |

## 5. 回退后必跑 / 验收判据

- 后端：`test_v152_app_01_l1_joint.py` + `test_v15_int_04_contract.py` + 回归套件退出码 0；
- 前端（未改动，仅确认）：`npm run test -- <3 specs>` 退出码 0；`npm run build` 退出码 0；
- 隔离环境恢复后：A=60 / 甲=30 / 生产 73.33% / 旧运行可读 / 无新增业务写入；
- 真实环境复跑条件见 `verification.md` §7（待验清单与责任人）。
