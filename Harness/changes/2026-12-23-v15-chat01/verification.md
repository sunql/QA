# CHAT-01 验证记录（verification）

- **任务包**：V1.5.1 · A 线 · CHAT-01
- **分支 / 提交**：`feat/v15-chat01`（本地提交，**未 push、未开 PR、未合并**）
- **基线**：`origin/main` = `8d4cd0bd`
- **迁移头**：基线 `0226` → 本包 `0227`（`alembic heads` 实测 `0227 (head)`，**单 head**）
- **环境（隔离测试库，非生产）**：
  - PostgreSQL：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152a`（`qa-pg-a1` 容器）
  - Neo4j：`bolt://localhost:7688`（`qa-neo4j-test` 容器，**非** 7687）
  - Milvus：`http://127.0.0.1:19531`，`MILVUS_TEST_DB_NAME=qa_v152a`
  - 前端：Node + Vitest（jsdom），无浏览器（**未跑 Playwright E2E**，见 §4）
- **角色**：测试身份 `ADMIN_HEADERS`（`X-User-Id: orch-admin` / `X-User-Roles: admin`）；
  撤权身份（INT-07 的 J04 样本）**未取得** ⇒ C05 / C09 的真实撤权联调**待验**（§4）。

## 0. 复核记录（2026-12-23 · 二次接手）

前一代理的实现与归档六件套已在工作区（未提交）。本次**未重写实现**，只做：

1. `git status` 核对工作区实际内容（11 个已改文件 + 15 个新增路径 + 归档目录）；
2. **独立复跑**本文件记录的全部命令 ⇒ 退出码与通过数**逐条复现**（见 §1、§2 的「复核」列）；
3. 补跑 **lint**（§1.5）并修掉新增文件里的 `F401` / `I001`（未改行为，复跑后仍全绿）；
4. 补记**权限面缺口**（§3 末行：样本端点的范围参数是客户端给的，未按调用方组织范围收窄）；
5. 补记**自查结论**（§3.1 四项）。

复核命令与首次执行**完全相同**（同库 `qa_metadata_test_v152a`、同 Milvus 库 `qa_v152a`）⇒
可复现。首次记录由前一代理写入，本次复核确认其**无夸大**（无「未跑却写成跑了」的项）。

### 0.1 测试证据总表（命令 / 退出码 / 通过数）

| # | 命令（工作目录） | 退出码 | 通过数 | 首次 / 复核 |
|---|---|---|---|---|
| B1 | `pytest -q -p no:randomly app/tests/unit/test_v15_chat_01_answer_sample.py`（`backend`） | **0** | **18 passed** | 一致 ✓ |
| B2 | `pytest -q -p no:randomly app/tests/integration/test_v15_chat_01_answer_samples.py`（`backend`） | **0** | **12 passed** | 一致 ✓ |
| B3 | `pytest -q -p no:randomly app/tests/unit/test_procurement_copilot_service.py`（`backend`） | **0** | 17 passed | 一致 ✓ |
| B4 | `pytest -q -p no:randomly app/tests/integration/test_v14_a03_binding_pipeline.py`（`backend`） | **0** | 16 passed | 一致 ✓ |
| B5 | `pytest -q -p no:randomly app/tests/integration/test_route_auth_guard.py app/tests/integration/test_app_wiring.py`（`backend`） | **0** | 4 + 7 passed | 一致 ✓ |
| B6 | 上述 6 个套件**合并复跑**（`rollback.md` §3 清单） | **0** | **74 passed** | 复核新增 ✓ |
| B7 | `python -m alembic heads`（`backend`） | **0** | `0227 (head)`（**单 head**） | 一致 ✓ |
| B8 | `ruff check --select F401,I001,E <本包 7 个后端文件>`（`backend`） | **0** | All checks passed | **复核修掉 10 条后** ✓ |
| F1 | `npx tsc -b`（`frontend`） | **0** | — | 一致 ✓ |
| F2 | `npm run build`（`frontend`） | **0** | `✓ built in 4.27s`（4528 modules） | 一致 ✓ |
| F3 | `npx vitest run src/pages/__tests__/v15_chat_01.test.tsx`（`frontend`） | **0** | **17 passed**（1 文件） | 一致 ✓ |
| F4 | `npx vitest run src/pages/__tests__/v15_chat_01.test.tsx src/tests/listPaginationTemplate.test.ts src/i18n/i18n.test.ts src/tests/MessageItem.test.tsx`（`frontend`） | **0** | **110 passed**（4 文件） | 复核新增 ✓ |
| F5 | `npm test`（`frontend` 全量） | **0** | **328 文件 / 3243 例 passed** | 一致 ✓ |

> B1–B5 / F1–F3 / F5 的首次记录见 §1、§2；B6 / B8 / F4 为本次复核新增。
> ⚠️ 未跑全量后端套件（纪律要求，只跑本包相关 + 直接受影响者）。

## 1. 后端

### 1.1 新增单测（标准响应样本）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152a"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v152a"
export MILVUS_URI="http://127.0.0.1:19531"
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v15_chat_01_answer_sample.py
```

**退出码 0 · 18 passed**（1 warning = pymilvus 的 `pkg_resources` 弃用提示，与本包无关）。

覆盖：C02（60 / 30 / 140 + 旧范围清除）、C03（line / bar / table 三组互斥 + 图表合计 = 指标合计）、
C04（翻页总量不变、排序在服务端、等量调整但行级改变）、生产 73.33%、零总计划 EMPTY、跨期排除、
不可变（返回新对象）。

### 1.2 新增集成测试（真实 PostgreSQL + 完整 API 链路）

```bash
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_chat_01_answer_samples.py
```

**退出码 0 · 12 passed**。

覆盖：开关关 ⇒ 样本端点 404（`capabilities` 仍可探测）、真实 HTTP 响应里的 60/30/140、
翻页总量不变、图型三组、生产 73.33%、零总计划 EMPTY、反馈 422（缺执行号 / 非法评分 /
自报 actor）、反馈**真的落库**（`answer_feedback` 行 + 执行号 + actor）。

### 1.3 既有相邻套件（回归）

```bash
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_procurement_copilot_service.py
```

**退出码 0 · 17 passed**（任务书 §5 指定）。

```bash
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_a03_binding_pipeline.py
```

**退出码 0 · 16 passed**（A03 绑定链；本包未改其代码，复跑确认无回归）。

```bash
python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_route_auth_guard.py app/tests/integration/test_app_wiring.py
```

**退出码 0 · 4 + 7 passed**（新路由的鉴权依赖链 + `main.py` 与 `_testapp.py` 的装配对账）。

### 1.4 迁移

```bash
<venv>/bin/python -m alembic heads    # ⇒ 0227 (head)   单 head
```

测试库实测表结构（`\d answer_feedback`）：列 / 主键 / 索引
`ix_answer_feedback_execution(execution_id, actor, created_at)` /
CHECK `ck_answer_feedback_rating` / `ck_answer_feedback_reason_code` —— 与 ORM 逐字一致。

### 1.5 静态检查（lint）

```bash
cd backend
<venv>/bin/python -m ruff check --select F401,I001,E \
  app/services/answer_sample_service.py app/api/v1/answer_samples.py \
  app/api/v1/answer_feedback.py app/domain/answer_feedback_models.py \
  alembic/versions/0227_answer_feedback.py \
  app/tests/unit/test_v15_chat_01_answer_sample.py \
  app/tests/integration/test_v15_chat_01_answer_samples.py
```

**退出码 0 · All checks passed**（复核后）。

首次实现时本组文件有 10 条 `F401`（未用 `postgresql` / `AsyncSession` / `typing.Any`）
与 `I001`（import 块未排序）⇒ **复核时修掉**（只删未用 import + 排序，**未改任何行为**），
修完复跑 §1.1–§1.3 仍全绿。

⚠️ `B008`（`Depends` 出现在参数默认值）**全仓既有文件同样命中**（如 `ontology_discovery.py`
46 条）⇒ 是 FastAPI 既有范式，**不在本包处理范围**，不作为门禁。

### 1.6 「与服务端汇总一致」的直接证据

| 断言 | 期望 | 实测 |
|---|---|---|
| 组织 A | 2 行 / 60 件 | 2 / 60 |
| 追问甲 | 1 行 / 30 件 | 1 / 30 |
| A+B | 3 行 / 140 件 | 3 / 140 |
| 生产双行 | 110/150 = 73.33% | 73.33 |
| 零总计划 | `EMPTY` + `ZERO_TOTAL_PLAN` | 一致 |
| 图表分组合计 = 指标合计 | 140 = 140 | 一致 |
| 第 2 页 | total 仍 3，指标仍 140 | 一致 |

### 1.7 样本快照再生成（可复现）

```bash
cd backend
<venv>/bin/python - <<'PY' > /tmp/chat01_fixtures.json
import json
from app.services.answer_sample_service import sampleProcurementCard, sampleProductionCard
out = {
  "procurementA": sampleProcurementCard(orgs=("A",), groupBy="supplier"),
  "procurementAJa": sampleProcurementCard(orgs=("A",), suppliers=("甲",), groupBy="supplier"),
  "procurementAB": sampleProcurementCard(orgs=("A","B"), groupBy="supplier"),
  "procurementABPage2": sampleProcurementCard(orgs=("A","B"), groupBy="supplier", offset=2, limit=2),
  "procurementTrend": sampleProcurementCard(orgs=("A","B"), groupBy="promiseDate"),
  "procurementMixed": sampleProcurementCard(orgs=("A","B"), groupBy="supplier", includeOtherUnits=True),
  "production": sampleProductionCard(),
  "productionZero": sampleProductionCard(scenario="zero"),
}
print(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
PY
# ⇒ 覆盖 frontend/src/tests/fixtures/v15Chat01AnswerSamples.ts
```

## 2. 前端

### 2.1 类型与构建

```bash
cd frontend && npx tsc -b        # 退出码 0
cd frontend && npm run build     # 退出码 0（tsc -b && vite build）
```

### 2.2 CHAT-01 组件测试

```bash
cd frontend && npx vitest run src/pages/__tests__/v15_chat_01.test.tsx
```

**退出码 0 · 17 passed**（另 `npm test` 全量：**退出码 0 · 328 文件 / 3243 例全绿**）。

逐条对应：

| 用例 | 断言要点 |
|---|---|
| 旧纯文本消息保持可读，且不套空卡 | 旧消息有正文，无 `answer-card` |
| 空结果显示「没有数据」而不是零值 | `answer-status-empty`；达成率显示 `—` 且**不含** `%` / `0` |
| 中断流不显示最终成功 | 出现「中断」提示；**不出现**「已完成」 |
| A 共 2 行 60 件 | 指标与服务端一致；结论文案一致 |
| 追问甲 → 30 件；重置 → 60 件 | 两次往返后回到 2 行 60 件 |
| 扩大到 A+B → 140 件 | 指标 + 总量文案 |
| 翻页不改变总量 | 第 2 页只有 1 行，`answer-total` 仍是 3，指标仍是 140 |
| 分类比较 → 条形图 | `echarts-mock` 载荷含「未交量」 |
| 时间序列 → 趋势图 | option 里 `"type":"line"` |
| 单位混合 → 回退表格 | `answer-mixed-units` 提示；**无** `answer-chart`；有 `answer-table` |
| 图与表可切换 | 切到「表格」后出现 `answer-table` |
| 引用失权后点击 | 点「打开」⇒ 403 ⇒ `answer-evidence-forbidden`；**无** `answer-evidence-content` |
| 反馈入口关联执行号 | 无执行号 ⇒ 只有提示；有执行号 ⇒ 提交带 `executionId` |
| 口径不可用 | `answer-status-unavailable`；**无** `answer-status-empty` |
| 样本请求失败 | `answer-status-timeout`；**不**伪造卡片 |
| 样本未启用 | 面板完全不渲染 |
| 旧流后到的结果不覆盖新卡片 | 切数据源后迟到帧被丢弃（`streamGen` 代次锁） |

### 2.3 分页守卫与 i18n 对账

```bash
cd frontend && npx vitest run src/pages/__tests__/v15_chat_01.test.tsx \
  src/tests/listPaginationTemplate.test.ts src/i18n/i18n.test.ts
```

**退出码 0 · 51 passed**（3 文件：17 + 9 + 25；回答卡片的明细表走 `useTablePagination`
模板，白名单**未新增条目**）。

> ⚠️ **复核修正（原记录的命令块与数字对不上）**：原文写的命令只列了 2 个文件，却注
> 「三文件合计 51」。复核实测：2 文件 = **34 passed**（9 + 25）；补上第 3 个文件
> （`v15_chat_01.test.tsx`）= **51 passed**（17 + 9 + 25）⇒
> **数字本身正确，命令块漏列第 3 个文件**，现已补全（不夸大、不改数字）。
> 另：`src/tests/MessageItem.test.tsx`（既有卡片用例，59 例）单独复跑亦 exit 0
> ⇒ 四文件合计 **110 passed**（§0.1 F4）。

## 3. 负例与失权

| 负例 | 实现 | 证据 |
|---|---|---|
| 失权后旧引用不可打开且不泄露摘要 | 卡片只展示标识；正文须重新鉴权 | 前端组件测试（403 桩）+ `AnswerEvidencePanel.classifyEvidenceError` |
| 服务端 `execution_id` 缺失的反馈 | 后端 422 | 集成测试 `test_feedback_requires_execution_id` |
| 客户端自报 `actor` | 后端 422（`extra="forbid"`） | 集成测试 `test_feedback_does_not_accept_client_supplied_actor` |
| 非法 `rating` / `reason_code` | 后端 422 | 集成测试 2 例 |
| 旧流迟到覆盖新卡片 | store 代次锁 | 前端组件测试 C06 |
| 样本未启用 | 端点 404、面板不渲染 | 集成测试 + 前端组件测试 |

### 3.1 复核自查（四项，2026-12-23）

按收尾要求**不派子代理**，由复核方逐条自查（结论 + 落点）：

| 自查项 | 结论 | 落点（代码证据） |
|---|---|---|
| **权限面：前端不得展示无权数据** | **通过（含一处已登记缺口，见下）** | ① 卡片只展示引用**标识**（文档名 / 版本 / 位置），**不内联正文**；正文只在「打开」时经 `fetchDocumentSource` **重新鉴权**（`MessageItem.openCitationEvidence`），403 ⇒ `AnswerEvidencePanel` 只渲染「已失权」，`answer-evidence-content` **不存在**。② 数字与明细逐字来自服务端负载；`utils/answerCard.ts` **无任何算术**（不重算总量 / 比率，不由当前页行数推总量）。③ 反馈 `actor` **服务端派生**，客户端自报 ⇒ 422（`extra="forbid"`）。④ 样本端点只读、不落库，开关默认关。 |
| **空态 / 错误态** | **通过** | `state` 三态互斥：`READY` / `EMPTY`（范围内无行，**不是 0**）/ `UNAVAILABLE`（口径不可用）；传输层 `LOADING` / `TIMEOUT` / `FORBIDDEN` / `INTERRUPTED` 各有独立横幅，**不落回「没有数据」**（`AnswerStatusBanner`）。组件测试逐条断言（空态不含 `%` / `0`；口径不可用**不出现**空态文案；样本请求失败**不伪造卡片**）。 |
| **翻页不改变总量** | **通过** | `total` 由服务端下发（`sampleProcurementCard` 先算全量再切片），前端 `answerTotal(card)` **直接返回** `card.total`，不由 `rows.length` 推算。后端单测 + 集成测试 + 前端组件测试三方同证（第 2 页 `total=3`、指标仍 140）。 |
| **单位混合回退表格** | **通过** | 服务端判定：`mixedUnits` ⇒ `chartType=table`（`CHAT01_MIXED_UNITS_TABLE`），并置 `otherUnitRows`；前端 `hasAnswerChart()` 对 `table` 返回 false ⇒ **不渲染图区**，只渲染表 + `answer-mixed-units` 告警。组件测试断言 `answer-chart` **不存在**、`answer-table` **存在**。 |

### 3.2 已登记的权限面缺口（**不是**越权，但必须写明）

`GET /api/v1/answer-samples/{procurement,production}` 的 `orgs` / `suppliers` /
`offset` / `limit` 等参数**由客户端提供**，本包**未**按调用方的组织范围
（`RequestScope.organization_ids`）收窄。

- **为何不构成泄露**：该端点返回的是**固定的合成演练样本**（D1–D7 / 生产双行），
  **不是业务库数据**；任何已登录用户拿到的都是同一批常量。且路由已挂
  `getCurrentUser` + `mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`
  （路由级门禁齐备），开关 `ENABLE_ANSWER_SAMPLES` **默认关** ⇒ 生产不存在这个面。
- **真实联调时必须改**：INT-04 接入真实运行后，范围**必须服务端派生**
  （从 `RequestScope` 取组织范围并与服务端查询条件取交集），不得再信任客户端参数。
- **责任人**：A 线（INT-04 接入）+ D 线（INT-07 撤权复验）。

## 4. 未跑 / 待验（**单列**）

| 项 | 状态 | 责任人 | 复跑条件 |
|---|---|---|---|
| 真实撤权样本（J04）下的 C05 / C09 端到端 | **待验** | D 线（INT-07）+ A 线（INT-03 出 J04） | 拿到 J04 撤权引用样本与撤权身份后重跑 C05 / C09 |
| 真实 PDF / Excel 换版定位 | **待验** | C 线（INT-02 版本契约） | C 线发布号可用后，用真实文档重跑引用定位断言 |
| INT-04 真实运行的卡片接入 | **待验** | A 线（INT-04） | `AiApplicationRun.result` 到位后按同一归一化器接入并复跑 |
| Playwright E2E / 页面截图 | **未跑** | 本包 | 需起前端 dev server + 后端；本包在隔离库无浏览器环境 |
| 桌面 / 窄屏 / 键盘 / 中英文的人工验证 | **未跑** | 本包 | 同上（组件层已覆盖 i18n 双语与键盘可达的 antd 控件） |
| 「错误重试不重复展示」专项断言 | **待补** | 本包 | 本包未新增重试交互；既有 `chatStore` error 用例未覆盖「重试后不重复」 |
| 生产双行口径（超产 / 零计划 / 返工 / 单位 / 时区） | **unknown** | 生产负责人 | 业务核定后替换演练口径 |
| CI 基线重算（新增 1 个 integration 文件） | **待办** | INT-08 | 见 `summary.md` §4 文件清单 |
| **样本端点的组织范围收窄**（`orgs` / `suppliers` 目前由客户端给） | **待改（真实联调时）** | A 线（INT-04）+ D 线（INT-07） | 真实运行接入时范围改服务端派生（见 §3.2） |
| 后端**全量**套件 | **未跑**（纪律：只跑本包相关 + 直接受影响者） | — | 合并到 main 前由 CI 统一跑 |

## 5. 未代签声明

本包**不代签** G1～G5：所有验收均为**隔离环境**下的代码级验证；业务口径待签；
真实撤权样本、真实文档、INT-04 真实运行均未取得 ⇒ 相应场景**如实登记为待验**。

2026-12-23 二次接手复核同样**不代签** G1～G5，且：

- **未改** `baseline.csv`、**未**自行调分片（新增 1 个 integration 文件 ⇒ 交 INT-08 重算）；
- **未**改其它线契约（B 查询 / 规则、C 本体发布、D 认证）—— 本包只新增
  `answer-samples` / `answer-feedback` 两个路由与 `answer_feedback` 一张表；
- **未**触碰生产（全部命令指向 `qa_metadata_test_v152a` 隔离库与 `qa_v152a` Milvus 库）；
- **未** push / **未**开 PR / **未**合并；数字未知一律写 `unknown`（生产口径见 §4）。

## CI 修复（2026-12-23 · PR #295 unit shard 0 红）

- `test_feature_flags_two_state.py::test_开关清单与config一致`：新增开关 `ENABLE_ANSWER_SAMPLES`
  未登记两态表 ⇒ 加入 `_SERVICE_GATES`（`answer_samples._samplesEnabled`）。
  该开关是**服务级**：路由**始终注册**（`/capabilities` 供前端探测），**数据端点**由闸门关闭 ⇒ 404。
- 复跑：`test_feature_flags_two_state.py` ⇒ **25 passed**。
