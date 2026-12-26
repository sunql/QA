# CHAT-01 V1.5.2 验证记录（verification）

- **任务包**：V1.5.2 · A 线 · A2 · CHAT-01 真实回答卡片与证据权限
- **分支 / 提交**：`feat/v152-a2`（代码提交 `fb80d81d`；归档文档随后提交；本地，**未 push、未开 PR、未合并**）
- **基线**：`origin/main` = `31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`
- **迁移头**：`0232 (head)`（`python -m alembic heads`，**单 head**；本包零迁移）
- **环境（隔离测试库，非生产）**：
  - PostgreSQL：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a2`（`qa-pg-a1`）
  - Neo4j：`bolt://localhost:7688`（`qa-neo4j-test`）
  - Milvus：`http://127.0.0.1:19531`，`MILVUS_TEST_DB_NAME=qa_v152_a2`
  - 前端：Node v26.7.0 / npm 11.19.0（Vitest jsdom）；**无浏览器**（浏览器走查见 §4）
- **开关**：`ENABLE_ANSWER_SAMPLES` 默认 off（测试内按需 `monkeypatch` on/off）；未新增开关
- **测试身份**：`orch-admin`（admin, 组织 A）、`chat01-ab`（analyst, A+B）、
  `chat01-a`（analyst, A）、`chat01-none`（viewer, 无组织）；身份 seed 在隔离库内完成

## 0. 测试证据总表（命令 / 退出码 / 通过数）

> 以下全部命令运行于代码提交 `fb80d81d`（基线 `31f910ee` + 本包代码；归档文档提交不改被测代码），
> 环境/角色/开关见本节上方及 §1、§3；无重试（全部一次通过；如有重试会在此列出）。

| # | 命令（工作目录） | 退出码 | 结果 | 备注 |
|---|---|---|---|---|
| B1 | `pytest -q -p no:randomly app/tests/unit/test_v15_chat_01_answer_sample.py app/tests/integration/test_v15_chat_01_answer_samples.py`（`backend`，经 `/tmp/qa_pytest_lock.py`） | **0** | **41 passed**（25 unit + 16 integration） | 1 warning = pymilvus `pkg_resources` 弃用（无关） |
| B2 | `pytest -q -p no:randomly app/tests/integration/test_v14_p108_runtime.py`（`backend`，经 lock） | **0** | **9 passed**（15.90s） | 受影响真实查询引擎回归（`_resolveOrganizations` 共享纯函数） |
| B3 | `python -m alembic heads`（`backend`） | **0** | `0232 (head)` 单 head | 本包零迁移 |
| B4 | `python -m ruff check --select F401,I001,E <本包后端 6 文件>`（`backend`） | **0** | All checks passed | — |
| F1 | `npx tsc -b`（`frontend`） | **0** | 无错误 | 类型守卫 |
| F2 | `npm run build`（`frontend`） | **0** | `✓ built in 10.75s`（4550 modules） | 生产构建 |
| F3 | `npx vitest run src/tests/answerRunCard.test.ts src/pages/__tests__/v15_chat_01.test.tsx src/i18n/i18n.test.ts src/tests/listPaginationTemplate.test.ts`（`frontend`） | **0** | **78 passed**（4 文件） | 定向 + i18n + 分页模板守卫 |
| F4 | `npx vitest run --coverage`（`frontend` 全量） | **0** | **349 文件 / 3409 例通过**；All files Funcs **81.71%**（Stmts 87.92 / Branch 82.53 / Lines 87.92）；摘要无 `Errors` 行 | 覆盖率门禁通过（functions ≥ 80%）；未触发已知 flaky |
| G1 | `git diff --check`（worktree 根） | **0** | 无空白错误 | — |

> 未跑后端全量套件（纪律：只跑本包相关 + 直接受影响者）；未调低任何测试/覆盖率阈值。

## 1. 后端

### 1.1 单元 + 集成（真实 PostgreSQL + 完整 API 链路）

```bash
cd backend
export APP_ENV=test
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a2'
export TEST_NEO4J_URI='bolt://localhost:7688'
export MILVUS_TEST_DB_NAME='qa_v152_a2'
export MILVUS_URI='http://127.0.0.1:19531'
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_chat_01_answer_sample.py \
  app/tests/integration/test_v15_chat_01_answer_samples.py
```

**退出码 0 · 41 passed in 89.95s**（1 warning = pymilvus `pkg_resources` 弃用）。

覆盖要点：

- 单元（`test_v15_chat_01_answer_sample.py`，25 例）：既有 C02/C03/C04/C09 样本口径 +
  无授权组织空卡不回落 A、授权范围求交（全授权/子集/越界拒绝/无授权空集）、筛选清洗与上限、
  协议字段 `chat01-card/v2` / `degraded=false`。
- 集成（`test_v15_chat_01_answer_samples.py`，16 例，真实 HTTP + 真实 PG）：
  - 开关默认关 ⇒ capabilities false / 数据端点 404；
  - **服务端派生授权**：`orch-admin`（组织 A）默认 60 件；`chat01-ab` 未传 orgs ⇒ 全授权 140 件；
  - 追问甲 30 件 → 重置并扩大到授权 A+B 140 件（A/PO01-10 ⊂ A+B 行集）；翻页 total 总 3 / 140 不变；
  - 图表选型 line / bar / table（互斥）；生产 73.33% / 零总计划 EMPTY；
  - **越权篡改组织**：仅授权 A 请求 `orgs=A,B` / `orgs=B` ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`，
    响应体无 `PO01` / `140` / `80`；
  - **篡改供应商筛选**：仅授权 A 传 `suppliers=甲` ⇒ 1 行 30 件、仅 A 组织、无 `B/PO01`；
  - **无授权组织**：`chat01-none` ⇒ 200 `EMPTY` / `NO_AUTHORIZED_SCOPE`、`rows=[]`、`metrics=[]`、`total=0`；
  - 反馈：缺执行号 / 非法评分 / 自报 actor ⇒ 422；带 `executionId` ⇒ 201 且真实落库（actor 服务端派生）。

### 1.2 静态检查

```bash
cd backend
.venv/bin/python -m ruff check --select F401,I001,E \
  app/services/answer_scope.py app/api/v1/answer_samples.py \
  app/services/answer_sample_service.py app/services/ai_application_query.py \
  app/tests/unit/test_v15_chat_01_answer_sample.py \
  app/tests/integration/test_v15_chat_01_answer_samples.py
```

**退出码 0 · All checks passed**。

### 1.3 受影响真实查询引擎回归

`backend/app/services/ai_application_query.py::_resolveOrganizations` 改为复用
`intersectRequestedOrganizations`（与样本端点同一口径），运行既有真实查询运行时套件：

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_p108_runtime.py
```

**退出码 0 · 9 passed in 15.90s**（1 warning = pymilvus `pkg_resources` 弃用）。
覆盖：采购 A 60 / 追问甲 30 / A+B 140、组织 B 越权 ⇒ 403 `ORGANIZATION_OUT_OF_SCOPE`、
生产 73.33% / 零总计划、灰度恢复等（INT-04 既有回归；共用纯函数后无行为回归）。

### 1.4 迁移头

```bash
cd backend
.venv/bin/python -m alembic heads
# ⇒ 0232 (head)   单 head
```

测试库 `qa_metadata_test_v152_a2` 由 Alembic `upgrade head` 按真实路径建表（`_pg_support` 默认隔离栈），
非 `create_all`；本包无新迁移、无表结构变更。

## 2. 前端

### 2.1 类型与构建

```bash
cd frontend
npx tsc -b          # 退出码 0
npm run build       # 退出码 0（✓ built in 10.75s，4550 modules）
```

### 2.2 定向测试（契约 + 组件 + i18n + 分页模板守卫）

```bash
cd frontend
npx vitest run src/tests/answerRunCard.test.ts \
  src/pages/__tests__/v15_chat_01.test.tsx \
  src/i18n/i18n.test.ts src/tests/listPaginationTemplate.test.ts
```

**退出码 0 · 4 文件 / 78 例通过**。

- `src/tests/answerRunCard.test.ts`（新增契约测试）：真实运行 `OVERDUE_OPEN_LINES` /
  `RATIO_AGGREGATE` 映射、服务端数字不重算（行集缺失仍用服务端 total）、混合单位强制表格、
  范围缺失 `SCOPE_MISSING` / 越界 `SCOPE_VIOLATION` 全隐藏 / 无组织 `NO_AUTHORIZED_SCOPE`、
  服务端降级原因 + `LLM_UNAVAILABLE`、运行失败 `RUN_FAILED`、旧消息 `REAL_RUN_FIELDS_MISSING`、
  来源优先级 `answerCard` > `applicationRun` > 旧字段、字符串版本 `v1` 保留、协议默认值。
- `src/pages/__tests__/v15_chat_01.test.tsx`（24 例，原 17 + 新 7）：
  - 旧纯文本可读不套卡 / 空结果 `EMPTY` 不写 0 / 中断不显示最终成功；
  - A=2 行 60、追问甲 30、重置 60、A+B 140 → **切回 A 60 且旧 B 范围标签清除**；
  - 翻页 total 不变；分类条图 / 时间序列 line / 混合单位回退表格（不混加）；图与表切换；
  - 引用失权 403 ⇒ `answer-evidence-forbidden` 且无 `answer-evidence-content`；
    **新增：附件不可用时保留已获准正文**；
  - 反馈关联执行号（无执行号无入口）；
  - 口径不可用 ≠ 空态；样本失败不伪造卡；样本未启用不渲染；**样本 403 ⇒ 失权横幅且不渲染卡**；
  - 保留 #305 抽屉默认收起、点入口才展开；
  - **样本面板关闭时真实消息仍展示回答卡片**；真实运行降级显式横幅；
    真实运行越界 `SCOPE_VIOLATION` 不渲染行/合计/引用；
  - 旧流后到不覆盖新卡片；**错误后重试一次只 1 张卡/1 助手消息/旧流迟到不覆盖**；
    失败消息重试入口回调一次。
- `i18n.test.ts`：zh-CN / en-US 双语键集对齐（新增 `answerCard.degraded` / `conclusion` /
  `metrics.*` / `sample.forbidden` / `messageItem.retry` 均双语）。
- `listPaginationTemplate.test.ts`：分页模板守卫（未新增硬编码分页列表，白名单未新增条目）。

### 2.3 全量覆盖率门禁

```bash
cd frontend
npx vitest run --coverage > /tmp/a2_cov.log 2>&1; code=$?; echo $?
```

**结果：退出码 0 · Test Files 349 passed (349) · Tests 3409 passed (3409)**；
覆盖率 All files：Stmts **87.92%** / Branch **82.53%** / Funcs **81.71%** / Lines **87.92%**
（Funcs ≥ 80% 达标）；摘要**无 `Errors` 行**；未触发既有 flaky
`ProcurementPendingDeliveryPage.test.tsx`（如触发则单独重跑确认，不改它）。

## 3. 实际请求 / 失败响应记录（样本端点，隔离库）

> 真实 A1 响应尚未取得（A1 并行未交付）⇒ 按任务书要求保留**待验说明**（见 §4），
> 不以模拟成功替代外部证据。以下为样本端点在隔离库真实 HTTP 链路的实际响应摘要（脱敏）；
> 原始请求/响应 JSON 见 `deliverables/sample-auth-evidence.json`
> （生成脚本：`.venv/bin/python /tmp/a2_sample_evidence.py`，退出码 0，ASGI 完整 HTTP 链路 + 真实 PG）。

| 场景 | 请求（身份） | 实际结果 | 断言 |
|---|---|---|---|
| 越权组织 | `GET /api/v1/answer-samples/procurement?orgs=A,B`（`chat01-a` 仅授权 A） | `403`，`details.code=ORGANIZATION_OUT_OF_SCOPE`；响应体不含 `PO01`/`140`/`80` | 集成 `test_tampered_org_filter_cannot_expand_scope` |
| 篡改供应商 | `GET .../procurement?suppliers=甲`（`chat01-a`） | `200`；`total=1`，`overdueQty=30`；`rows[].orgCode=["A"]`；无 `B/PO01` | 集成 `test_supplier_filter_only_narrows_within_derived_scope` |
| 无授权组织 | `GET .../procurement`（`chat01-none`） | `200`；`state=EMPTY`，`reason=NO_AUTHORIZED_SCOPE`，`metrics=[]`，`rows=[]`，`total=0` | 集成 `test_no_authorized_org_returns_empty_without_leak` |
| A 默认范围 | `GET .../procurement`（`orch-admin` 组织 A） | `200`；`state=READY`，`overdueLines=2`，`overdueQty=60`，`protocolVersion=chat01-card/v2` | 集成 `test_procurement_sample_over_http` |
| A+B 默认全授权 | `GET .../procurement`（`chat01-ab` 组织 A+B） | `200`；`total=3`，`overdueQty=140`，`scope.organizationCodes=["A","B"]` | 集成 `test_server_derived_scope_grants_all_authorized_orgs_by_default` |

## 4. 未跑 / 待验（单列，不降级标准）

| 项 | 状态 | 责任方 | 复跑条件 |
|---|---|---|---|
| A1 真实响应字段（`answerCard` / `applicationRun`）联调（含历史回放落库） | **待验** | A1（INT-04） | A1 交付 `run-contract.json` 并在同步/SSE/历史返回字段后，用同一业务样本与运行号重跑 C03/C04/C05/C09 |
| 真实撤权身份 / J04 撤权样本（C05/C09 端到端） | **待验** | D1（INT-07）+ A1 | 取得真实受限身份与撤权样本后重跑 |
| 真实 PDF / Excel 换版与失权定位（C05） | **待验** | C1（INT-02） | 版本契约与真实文档到位后重跑 |
| 真实浏览器走查（/chat 菜单进入、普通→采购→打开证据→撤权→刷新回看、窄屏、键盘） | **待验** | 本包 / 发布负责人 | 起隔离前后端栈 + A1 字段后按 T05 执行；组件测试不替代浏览器证据 |
| 生产业务口径（超产/零计划/返工/单位/时区） | **unknown** | 生产负责人 | 正式签署；当前演练口径不得引用为已核定 |
| 下游回执（A3/A5/D3） | **待接收** | A3/A5/D3 | 各包启动后接收 `deliverables/card-fixtures.json` / `scope-redaction.md` 并回执 |
| 真实外部源 / 生产数据 | **未触碰** | — | 本包未连接任何生产系统、未写业务源、未外发 |

## 5. 未代签声明

本包**不代签** G1–G5：所有通过项均为**隔离环境**下的代码级 / 真实 PG HTTP 验证；业务口径待签；
真实 A1 字段、D1 撤权身份、C1 版本契约、浏览器走查均未取得 ⇒ 相应场景如实登记为**待验**；
未修改任何测试阈值或分片基线；未 push / 未开 PR / 未合并 / 未触碰生产。
