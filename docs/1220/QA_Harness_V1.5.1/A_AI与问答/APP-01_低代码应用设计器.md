# APP-01｜低代码应用设计器 · P1

QA-System · V1.5.1 ｜ A_AI与问答 ｜ 第 3 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 APP-01，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 配置清单和应用页可复用 |
| 立即开始 | 补获准资源选择、预览、发布及回退，沿用原模型 |
| 真实联调所需 | INT-04、INT-02；规则步骤等 RULE-01，无规则分支先验 |
| 交接方向 | INT-05 消费既有发布契约，不新建运行服务 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/AiApplicationsPage.tsx) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/agent_orchestration_tool_executor.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/agent_orchestration_tool_executor.py)
- main · [backend/app/services/ai_application_manifest.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_manifest.py)
- main · [backend/app/services/ai_application_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_service.py)
- main · [backend/app/services/ai_application_transition_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ai_application_transition_service.py)
- main · [frontend/src/pages/AiApplicationsPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/AiApplicationsPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'AiApplicationsPage|ai_application_service|ai_application_transition_service|ai_application_manifest|agent_orchestration_tool_executor|app_01|APP-01' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　以 INT-04 和 P1-08 的应用模型为唯一来源。依赖 INT-02 的已发布资源选择器。规则选择接 RULE-01，未就绪时可先验证无规则只读应用。

**建设顺序**　按基本信息、本体对象、知识及指标、模型提示词、获准工具、角色、试运行评测、发布八步设计。支持暂存、复制为新草稿、返回编辑、显示版本差异及错误定位。禁止自行录入连接串、任意 SQL、脚本及未批准工具。配置变更使旧评测批准失效。

**验收与交付**　业务人员用现有获准资源配置一个隔离的只读测试应用，无需增加应用专属路由或核心分支。重复保存不重复发布，两个管理员同时发布仅一个成功。资源失效、模型缺失或权限不足时无法上线。交付向导用例、配置导出及回退演示，无需新增真实业务系统。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。

### APP-01.Δ　首项差异验证

- [ ] 映射现有清单字段与向导步骤，补资源失效预检，保存与发布分开。
- [ ] 两名维护者基于同一修订号发布不同配置。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### APP-01.T01　建立差异表

- [ ] 对照 应用清单、校验及发布状态机，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### APP-01.T02　以草稿修订号驱动八步向导

- [ ] 以草稿修订号驱动八步向导。先固定“中途退出再进入、复制已发布版”的输入与断言，再补缺口。
- [ ] 完成条件为步骤恢复，复制不覆盖原应用。记录实际测试节点、前后差异和受影响的旧入口。

### APP-01.T03　按权限选择对象、指标、知识和模型

- [ ] 按权限选择对象、指标、知识和模型。先固定“选择后资源退役，再点下一步”的输入与断言，再补缺口。
- [ ] 完成条件为定位失效项，不回退到默认全量资源。记录实际测试节点、前后差异和受影响的旧入口。

### APP-01.T04　限制角色、工具和提示模板的可选范围

- [ ] 限制角色、工具和提示模板的可选范围。先固定“粘贴任意地址、SQL或未批准工具配置”的输入与断言，再补缺口。
- [ ] 完成条件为后端拒绝越界配置，凭据不入清单。记录实际测试节点、前后差异和受影响的旧入口。

### APP-01.T05　将试运行记录与候选摘要关联

- [ ] 将试运行记录与候选摘要关联。先固定“完成评测后修改一个资源版本”的输入与断言，再补缺口。
- [ ] 完成条件为原评测不能直接批准新版本。记录实际测试节点、前后差异和受影响的旧入口。

### APP-01.T06　复用差异、灰度和发布操作

- [ ] 复用差异、灰度和发布操作。先固定“双管理员同修订并发发布”的输入与断言，再补缺口。
- [ ] 完成条件为只成功一次，冲突方收到刷新提示。记录实际测试节点、前后差异和受影响的旧入口。

### APP-01.T07　跨模块联验

- [ ] 用现有资源配置第三个隔离只读样例。验证无需新增核心分支，能试运行、停用和恢复。提供可复查的输入、原始结果与证据路径。INT-05 消费既有发布契约，不新建运行服务。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### APP-01.T08　恢复和交付

- [ ] 关闭向导入口，保留原管理页和已存草稿。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| APP-01.C01 | T02 | 中途退出再进入、复制已发布版 | 步骤恢复，复制不覆盖原应用 | 待验证 |
| APP-01.C02 | T03 | 选择后资源退役，再点下一步 | 定位失效项，不回退到默认全量资源 | 待验证 |
| APP-01.C03 | T04 | 粘贴任意地址、SQL或未批准工具配置 | 后端拒绝越界配置，凭据不入清单 | 待验证 |
| APP-01.C04 | T05 | 完成评测后修改一个资源版本 | 原评测不能直接批准新版本 | 待验证 |
| APP-01.C05 | T06 | 双管理员同修订并发发布 | 只成功一次，冲突方收到刷新提示 | 待验证 |
| APP-01.C06 | T07 | 用现有资源配置第三个隔离只读样例 | 无需新增核心分支，能试运行、停用和恢复 | 待验证 |
| APP-01.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| APP-01.C08 | T08 | 关闭向导入口，保留原管理页和已存草稿 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| APP-01.C09 | Δ | 两名维护者基于同一修订号发布不同配置 | 只允许一次生效，冲突方可重载且无重复发布记录 | 待验证 |

### 复现用例数据

**采购**　固定工厂当地日期 2026-12-14，单位为件。按来源、组织、订单号和行号先汇总净收货，冲销扣减；未交量为订单量减净收货，最低为 0。承诺日早于当天、未关闭且未交大于 0 才算逾期。缺日期单列，不同单位不直接相加。

| 样本 | 组织与订单行 | 供应商 | 承诺日 | 订购与收货 | 正确处理 |
|---|---|---|---|---|---|
| D1 | A / PO01-10 | 甲 | 12-13 | 100，收40和30 | 逾期30 |
| D2 | A / PO01-20 | 甲 | 12-14 | 50，收10 | 今天到期，不逾期 |
| D3 | A / PO02-10 | 乙 | 12-12 | 60，收60 | 已结清 |
| D4 | A / PO03-10 | 乙 | 无 | 20，收0 | 缺日期异常 |
| D5 | B / PO01-10 | 甲 | 12-12 | 100，收20 | 逾期80，A 不可见 |
| D6 | A / PO04-10 | 乙 | 12-11 | 80，收60，冲销10 | 逾期30 |
| D7 | A / PO05-10 | 乙 | 12-10 | 20，收0 | 已关闭，排除 |

验收顺序为 A 共 2 行 60 件，追问甲为 1 行 30 件，重置筛选并扩大至授权 A+B 为 3 行 140 件。同日 D1 再收 30 后，A 只剩 D6 的 30 件。单独恢复夹具后撤 B，重新交付不得泄露旧 140 件。另测等量调整但行级结果改变，防止仅凭总量判定缓存有效。

**生产**　同期间、同工厂、同单位两行计划分别为 100、50，完成 80、30。演练按合计完成量除以合计计划量，110/150 = 73.33%，不能简单平均行比例。零总计划显示无数据，跨期记录排除。该口径为演练假设，正式采用前由生产负责人核定超产、零计划、返工、单位和时区规则。

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_v14_p108_management.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_p108_management.py)
- main · [backend/app/tests/unit/test_v14_p106_contract.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p106_contract.py)
- main · [backend/app/tests/unit/test_v14_p108_manifest.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p108_manifest.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_v14_p106_contract.py)
  pending=(app/tests/integration/test_v14_p108_management.py app/tests/unit/test_v14_p108_manifest.py)
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_app_01*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

前端沿用当前页面与请求封装，分页按现有规范。以下为建议新增测试名，已覆盖时替换为真实路径。验证空态、超时、错误重试、长文本、键盘、窄屏、中英文、失权及旧深链，留脱敏截图与实际响应。先确认依赖与测试服务。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/v15_app_01.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_app_01.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-app-01/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　关闭向导入口，保留原管理页和已存草稿。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　INT-05 消费既有发布契约，不新建运行服务。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
