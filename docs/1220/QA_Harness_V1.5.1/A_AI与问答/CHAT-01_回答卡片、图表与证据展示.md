# CHAT-01｜回答卡片、图表与证据展示 · P1

QA-System · V1.5.1 ｜ A_AI与问答 ｜ 第 2 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 CHAT-01，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | ChatPage、MessageList 和引用已有 |
| 立即开始 | 接统一响应，补指标、权限提示、图表与证据联动 |
| 真实联调所需 | INT-04 真实运行、INT-01 事实与 A03 引用 |
| 交接方向 | CHAT-02 获取筛选快照；OPS-01 获取反馈 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/ChatPage.tsx) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/chat_stream_multistep.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/chat_stream_multistep.py)
- main · [backend/app/services/claim_evidence_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/claim_evidence_service.py)
- main · [backend/app/services/document_citation_evidence.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/document_citation_evidence.py)
- main · [frontend/src/pages/ChatPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/ChatPage.tsx)
- main · [frontend/src/pages/ProcurementCopilotPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/ProcurementCopilotPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'ChatPage|ProcurementCopilotPage|claim_evidence_service|document_citation_evidence|chat_stream_multistep|chat_01|CHAT-01' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　扩展 ChatPage、采购 Copilot 及 A03 证据组件。先用标准响应样本做展示，联调接 INT-04。数据计算由 B 负责，前端只呈现授权结果。

**建设顺序**　① 分区展示结论、指标、数据时点、筛选范围和证据。② 时间序列用趋势图、分类比较用条形图，单位混合或非可比数据回退表格。③ 支持排序、分页、追问修改范围和重置。④ 分离制度条款与数据来源，显示证据缺失、加载中、超时、失权及中断。⑤ 反馈入口关联 executionId 交 OPS-01。

**验收与交付**　D1～D7 和生产双行样例中，图、表、指标与服务端汇总一致，翻页不改变总量。失权后旧引用不可打开，流式中断不显示最终成功。用桌面和窄屏、键盘与中英文验证现有入口，交付组件测试、页面截图和真实网络响应。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。已确认 C1 关闭，C2 保持限制。采购正例使用具备状态字段的隔离数据。生产缺状态应保持 422 BINDING_MISSING_STATUS 或 ONT-04 的 503 UNAVAILABLE，禁止以假状态放行。

### CHAT-01.Δ　首项差异验证

- [ ] 追踪消息流结束到证据抽屉的数据绑定，统一图表、数字和无权限提示。
- [ ] 先展示完整答复，再撤权并重新打开引用。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### CHAT-01.T01　建立差异表

- [ ] 对照 已有聊天与引文渲染，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### CHAT-01.T02　适配旧消息与结构化响应

- [ ] 适配旧消息与结构化响应，区分结果和未完成流。先固定“旧纯文本、空结果和中断流”的输入与断言，再补缺口。
- [ ] 完成条件为可读、明确无数据、中断未完成三种状态分开。记录实际测试节点、前后差异和受影响的旧入口。

### CHAT-01.T03　实现结论卡

- [ ] 实现结论卡，显示单位、统计日期、组织和筛选。先固定“A+B 切回A”的输入与断言，再补缺口。
- [ ] 完成条件为140变60，旧范围与缓存明细清除。记录实际测试节点、前后差异和受影响的旧入口。

### CHAT-01.T04　复用 ECharts 按维度选图

- [ ] 复用 ECharts 按维度选图，提供表格切换。先固定“时间序列、分类、混合单位三组”的输入与断言，再补缺口。
- [ ] 完成条件为趋势、条形、表格分别命中，不能混加。记录实际测试节点、前后差异和受影响的旧入口。

### CHAT-01.T05　统一分页排序与追问状态

- [ ] 统一分页排序与追问状态。先固定“换页后追问甲，再重置”的输入与断言，再补缺口。
- [ ] 完成条件为总量不随页变，筛选30件，重置60件。记录实际测试节点、前后差异和受影响的旧入口。

### CHAT-01.T06　绑定结论、数据行、文档引用和反馈执行号

- [ ] 绑定结论、数据行、文档引用和反馈执行号。先固定“PDF、Excel 换版或失权后点击”的输入与断言，再补缺口。
- [ ] 完成条件为授权版本定位正确，失权无摘要泄露，反馈关联原执行。记录实际测试节点、前后差异和受影响的旧入口。

### CHAT-01.T07　跨模块联验

- [ ] 新问题先返回，旧流随后结束。验证旧结果不覆盖新卡片，错误重试不重复展示。提供可复查的输入、原始结果与证据路径。CHAT-02 获取筛选快照；OPS-01 获取反馈。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### CHAT-01.T08　恢复和交付

- [ ] 关闭新展示，保留原文字与授权证据路径。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| CHAT-01.C01 | T02 | 旧纯文本、空结果和中断流 | 可读、明确无数据、中断未完成三种状态分开 | 待验证 |
| CHAT-01.C02 | T03 | A+B 切回A | 140变60，旧范围与缓存明细清除 | 待验证 |
| CHAT-01.C03 | T04 | 时间序列、分类、混合单位三组 | 趋势、条形、表格分别命中，不能混加 | 待验证 |
| CHAT-01.C04 | T05 | 换页后追问甲，再重置 | 总量不随页变，筛选30件，重置60件 | 待验证 |
| CHAT-01.C05 | T06 | PDF、Excel 换版或失权后点击 | 授权版本定位正确，失权无摘要泄露，反馈关联原执行 | 待验证 |
| CHAT-01.C06 | T07 | 新问题先返回，旧流随后结束 | 旧结果不覆盖新卡片，错误重试不重复展示 | 待验证 |
| CHAT-01.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| CHAT-01.C08 | T08 | 关闭新展示，保留原文字与授权证据路径 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| CHAT-01.C09 | Δ | 先展示完整答复，再撤权并重新打开引用 | 卡片不自行重算，图表及抽屉不暴露已撤内容 | 待验证 |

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

- main · [backend/app/tests/integration/test_v14_a03_binding_pipeline.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_a03_binding_pipeline.py)
- main · [backend/app/tests/unit/test_procurement_copilot_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_procurement_copilot_service.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_a03_binding_pipeline.py app/tests/unit/test_procurement_copilot_service.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_chat_01*.py; do suites+=("$f"); done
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
  npm run test -- src/pages/__tests__/v15_chat_01.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_chat_01.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-chat-01/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　关闭新展示，保留原文字与授权证据路径。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　CHAT-02 获取筛选快照；OPS-01 获取反馈。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
