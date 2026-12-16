# D02 · ONT-01 业务对象目录授权 —— verification

## 0. 环境与版本

| 项 | 值 |
|---|---|
| 代码 SHA | `a55ebcd8`（HEAD；含 `f895e1f7` 后端范围过滤 + `a55ebcd8` 详情前端门禁） |
| 基线 SHA | `8234970b` |
| 测试库 | `postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_v13d02` |
| Neo4j / Milvus | `TEST_NEO4J_URI=bolt://localhost:7688` / `MILVUS_DB_NAME=qa_v13d02` |
| 数据版本 | 冻结六对象夹具（PO/PO_LINE/MATERIAL/GR/SUPPLIER/NCR）+ THBI 数据源目录 + D01 三组授权；全部测试数据为演示夹具，无真实业务内容 |

## 1. 实测命令与退出码（最终 SHA `a55ebcd8`）

| 命令 | 结果 | 退出码 | 日志 / 证据 |
|---|---|---|---|
| `uv sync --frozen --extra dev` | 依赖同步完成 | 0 | — |
| `pytest -q --collect-only app/tests/integration/test_ont_01_acceptance.py` | 12 collected | 0 | — |
| `pytest -vv -p no:randomly app/tests/integration/test_ont_01_acceptance.py`（`D02_EVIDENCE_DIR=...`） | **12 passed** (13.26s) | 0 | `evidence/backend-acceptance.log` |
| `pytest -q app/tests/integration/test_business_object_api.py` | 11 passed | 0 | `evidence/backend-regression.log` |
| `pytest -q app/tests/integration/test_business_object_registry.py` | 6 passed | 0 | 同上 |
| `pytest -q app/tests/integration/test_business_object_entity_type_fk.py` | 5 passed | 0 | 同上 |
| `pytest -q app/tests/integration/test_business_object_migration.py` | 1 passed | 0 | 同上 |
| `pytest -q app/tests/integration/test_ont_02_acceptance.py` | 26 passed | 0 | 同上 |
| `pytest -q app/tests/unit/test_p0_01_object_scope_fixtures.py` | 3 passed | 0 | 同上 |
| `pytest -q app/tests/unit/test_p0_01_access_matrix.py` | 8 passed | 0 | 同上 |
| `pytest -q app/tests/unit/test_business_object_service.py` | 5 passed | 0 | 同上 |
| `pytest -q app/tests/unit/test_object_workbench_service.py` | 18 passed（14 既有 warnings） | 0 | 同上 |
| `pytest -q -s ... test_ont_01_acceptance.py -k T05BatchLoad` | `10 objects: returned=10 sql=3 attachedSelects=1`；`30 objects: returned=30 sql=3 attachedSelects=1` | 0 | 本表下方复跑命令 |
| `npm run test -- src/pages/__tests__/ont_01.test.tsx src/tests/BusinessObjectPage.test.tsx src/tests/ObjectWorkbenchListPage.test.tsx` | **40 passed**（3 files；ont_01 16 条） | 0 | `evidence/frontend-tests.log` |
| `npm run build`（`tsc -b && vite build`） | 通过（4.0s） | 0 | `evidence/frontend-build.log` |
| `npx playwright test e2e/v13-d02-directory-scope.spec.ts` | 1 passed（三角色截图） | 0 | `evidence/e2e.log` |
| `git diff --check` | 无输出 | 0 | — |

### 1.1 覆盖率（定向 + 现有 80% 门槛，未放宽配置）

```bash
# 后端：coverage concurrency=greenlet（本仓 SQLAlchemy async 需要，否则 await 后行数漏计）
printf '[run]\nconcurrency = greenlet\nsource = app.services.business_object_scope,app.api.v1.business_object,app.services.business_object_service\n[report]\nshow_missing = true\nfail_under = 80\n' > /tmp/d02covrc
cd backend && coverage run --rcfile=/tmp/d02covrc -m pytest -q -p no:randomly \
  app/tests/integration/test_ont_01_acceptance.py \
  app/tests/integration/test_business_object_api.py \
  app/tests/unit/test_business_object_service.py
coverage report --rcfile=/tmp/d02covrc -m
```

结果（退出码 0，`evidence/coverage-backend.log`）：

| 文件 | Stmts | Miss | Cover |
|---|---:|---:|---:|
| `app/api/v1/business_object.py` | 38 | 1 | 97% |
| `app/services/business_object_scope.py` | 78 | 5 | 94% |
| `app/services/business_object_service.py` | 144 | 22 | 85% |
| **TOTAL** | **260** | **28** | **89%** |

前端：

```bash
cd frontend && npx vitest run --coverage --coverage.include='src/pages/BusinessObjectPage.tsx' \
  src/pages/__tests__/ont_01.test.tsx src/tests/BusinessObjectPage.test.tsx
```

结果（退出码 0，`evidence/coverage-frontend.log`）：`BusinessObjectPage.tsx` Stmts 93.57% / Branch 82.7% / Funcs 81.57% / Lines 93.57%（达标 80%）。`ObjectWorkbenchListPage.tsx` 变更行由新增身份切换用例覆盖；该文件既有 wizard 内联回调函数未计入本次定向阈值（全仓覆盖率仍由 CI 全量门禁给出）。

## 2. 验收矩阵（输入 / 期望 / 实测）

| 编号 | 输入与动作 | 期望 | 实测节点与结果 |
|---|---|---|---|
| ONT-01.C01 | admin 看全量主附域 | 总数 6；SUPPLIER 跨两域仅一个 code | `test_d02_list_matches_d01_directory_handoff_three_groups[full]` PASS：codes=`GR,MATERIAL,NCR,PO,PO_LINE,SUPPLIER`、count=6、唯一 code；SUPPLIER primary=PROCUREMENT attached=[QUALITY]；`ont_01.test.tsx` 域导航质量域=2（NCR,SUPPLIER） |
| ONT-01.C02 | 仅授权 PO/PO_LINE 后搜索供应商 | 目录 2，搜索与联想无供应商 | 后端 PASS：two codes=`PO,PO_LINE`、SUPPLIER 不在集合；前端 `ont_01.test.tsx C02` PASS：共 2 个，搜索「供应商」⇒空、卡片无供应商；证据 `responses/role-analyst.json` |
| ONT-01.C03 | 孤立类、空主类 | 异常对象待完善；孤立类只进治理清单 | `test_d02_maintenance_only_unbound_object` PASS：NCR headerClassId=null，admin 可见（200）且不可查询（无资产键）；two/readonly 403；孤立类 Ont01OrphanClass 未被任何 BO 绑定（T02 回归仍绿） |
| ONT-01.C04 | 无权直达并复核响应体 | 拒绝且无受限元数据 | `test_d02_unauthorized_direct_access_denied_without_metadata` PASS：two→SUPPLIER 403、none→PO 403；响应体不含 供应商/SUPPLIER/QUALITY/PURCHASE/Supplier/采购订单；`responses/role-analyst.json`/`role-readonly.json` `leakedRestrictedMetadata=false`；前端 V13-01 越权详情页面门禁测试 PASS（通用拒绝，不渲染名称/字段） |
| ONT-01.C05 | 列表第 2 页进入详情再返回 | 过滤、页码、焦点和滚动恢复 | `ont_01.test.tsx C05` PASS：25 条对象 `?page=2` 显示 D02O21..25；进详情返回后 URL 保留 `page=2`、行恢复、`scrollTo(0,180)` 被调用、焦点回到 `data-ont01-code=D02O21`（修复原 `restoredRef` 提前置位缺陷） |
| ONT-01.C06 | 连续查询使首请求晚到，关闭入口 | 只见末次结果，旧入口正常 | `ont_01.test.tsx X02/C06` PASS：首请求手动晚到 resolve 后仍显示当前身份 2 条；回退演练见 `rollback.md`（停用新前端改动后旧入口 `BusinessObjectPage.test.tsx` 18 passed，后端范围校验保持） |
| ONT-01.C07 | 同页 10 / 30 个对象 | 摘要 HTTP 和 SQL 无逐卡递增 | 后端 T05 PASS：10/30 对象 `sql=3` 恒定、`attachedSelects=1`；前端 `C07` PASS：10/30 均只调用 `listBusinessObjects` 1 次（30 条总数正确，UI 当前页 20 条），无逐卡请求 |
| ONT-01.C08 | 摘要超时后重试 | 不显示假零，不重建全页对象 | `ont_01.test.tsx C08` PASS：超时后显示错误 Alert，无「共 0 个」/空态；重试成功显示 6 条；`listBusinessObjects` 2 次、`listClasses`/`listDataDomains` 各 1 次（不重建整页依赖）；已有已授权行在失败时保留（catch 不清 rows） |
| ONT-01.X01 | 无权账号请求目录、统计和直链 | 列表无受限对象，联想及总数不泄露 | 后端 `test_d02_list_matches...none` PASS：list=[]、count=0、直链 3 个对象均 403 且无元数据；`test_d02_unresolved_admin_claim_fails_closed` PASS：伪造 admin 头查无 DB 账号 ⇒ []；前端 readonly 卡片/列表 0 条、共 0 个、无采购订单/供应商 |
| ONT-01.X02 | 变更身份期间首个请求迟到 | 旧响应不能覆盖当前用户视图 | `ont_01.test.tsx X02/C06` PASS；`ObjectWorkbenchListPage.test.tsx` 身份切换迟到响应丢弃 PASS；前端身份 effect 先清空旧行并递增请求序号；后端无跨请求缓存 |
| ONT-01.V13-01 | 6/2/0 三组在列表、卡片和计数一致，越权直达不返回名称或字段 | 记录输入、期望及实测差异 | 后端矩阵 `directory-matrix.csv` 三行 PASS（无缺失/多余 code）；D01 `directoryHandoff.expectationGroups` 逐字一致；前端 `V13-01` 三组切换 PASS；后端 403 与前端详情门禁均无名称/字段；卡片并集=列表 code 集（`cardDiff` 空） |
| ONT-01.V13-02 | 撤权后刷新与缓存命中均无旧记录，摘要超时无越权 | 记录输入、期望及实测差异 | `test_d02_revocation_takes_effect_immediately` PASS：删授权行后 list=[]、PO 详情 403；响应 `Cache-Control: no-store`（矩阵/断言钉住）；无服务端跨请求缓存；`directory-matrix.csv` V13-02 行 PASS；前端超时不显示假零且不保留未授权数据（身份变化清空） |

## 3. 专项交付物

| 文件 | 内容 |
|---|---|
| `directory-matrix.csv` | 4 行：admin/analyst/readonly 三组（expected/actual/diff/search/cardUnion/detailChecks）+ V13-02 撤权行，全部 PASS |
| `responses/role-admin.json` / `role-analyst.json` / `role-readonly.json` | 三角色脱敏响应：仅保留目录字段（code/name/description/primaryDomainId/attachedDomainIds/headerClassId/graphLabel），去掉时间戳/用户名/内部 id；含 list/搜索/直链结果 |
| `responses/revoked.json` | 撤权后 list=[]、PO 直链 403 的脱敏响应 |
| `evidence/01-admin-list.png` | admin 列表（6 个对象） |
| `evidence/02-admin-card.png` | admin 卡片（6 张，含待完善 NCR） |
| `evidence/03-analyst-list.png` | analyst 列表（仅 PO/PO_LINE，2 个） |
| `evidence/04-analyst-search-supplier-empty.png` | analyst 搜索「供应商」为空（无供应商） |
| `evidence/05-readonly-list.png` | readonly 空目录（共 0 个） |
| `d01-scope-proof.json` / `d01-asset-check.csv` / `d01-identity-audit.csv` | 复用 D01 三份交接夹具副本（来源 `.worktrees/v13-d01/...`，未移植分支代码） |
| `evidence/*.log` | 实测日志：backend-acceptance / backend-regression / frontend-tests / frontend-build / e2e / coverage-* / rollback-drill |

> 截图数据均为脱敏演示数据（「示例」前缀），由 `frontend/e2e/v13-d02-directory-scope.spec.ts` 自包含 mock 生成；不含真实业务内容或凭据。

## 4. 未执行 / 外部待验（不得当作已验收）

| 编号 | 事项 | 原因 | 复跑命令 |
|---|---|---|---|
| N-1 | 生产/同构 `AUTH_MODE=real` 未登录与真实 JWT 吊销 | 本地 stub；仅能用无头/伪冒用例覆盖 fail-closed 分支 | 生产同构：无 Authorization `curl -i <host>/api/v1/business-objects` ⇒ 401/403；吊销 token 复跑同命令 |
| N-2 | 真实浏览器 + 真实后端端到端 | 当前浏览器 e2e 为自包含 mock（同 D03 模式）；真栈联验需发布/测试环境 | 起 Vite + 后端指向 `qa_metadata_test_v13d02` 后跑 `npx playwright test e2e/v13-d02-directory-scope.spec.ts`（或先补共享登录态 mock 再跑 `e2e/ontology.spec.ts` 类真实栈） |
| N-3 | 工作台 API `/object-workbench/{code}` 无权读 403 | D03 既有契约要求 200 + 能力位 false；不在 D02 边界 | 由 D03/D07 决策后改对应包（当前 D02 页面详情门禁已先经 `/business-objects/{code}` 403） |
| N-4 | 生产部署/灰度/放行 | 未获批准；规则禁止 | 待 G1/发布负责人批准 |

## 5. 复跑命令（可直接复制，密码从主检出 `.env` 读取）

```bash
# 后端验收（含落盘专项矩阵/响应）
cd backend
PW=$(grep '^DATABASE_URL=' ../../../backend/.env | sed -E 's#.*://[^:]+:([^@]+)@.*#\1#')
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PW}@localhost:5433/qa_metadata_test_v13d02"
export DATABASE_URL="$TEST_DATABASE_URL" TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_DB_NAME=qa_v13d02
export D02_EVIDENCE_DIR="$(pwd)/../Harness/changes/2026-12-16-v13-d02-ont-01"
.venv/bin/python -m pytest -vv -p no:randomly app/tests/integration/test_ont_01_acceptance.py

# 前端测试 / 构建 / 截图
cd ../frontend
npm run test -- src/pages/__tests__/ont_01.test.tsx src/tests/BusinessObjectPage.test.tsx src/tests/ObjectWorkbenchListPage.test.tsx
npm run build
npx playwright test e2e/v13-d02-directory-scope.spec.ts

# 空白检查
cd .. && git diff --check
```
