# ONT-06 · 采购只读演示与运营验证｜第七批 Harness 增量任务书 V1.4

QA-System · 2026-12-19 · 采购业务与本体应用牵头 · 待执行

**交付目标**　用同一组订单、收货、制度和权限，完成从提问到核对明细、查看条款、追溯证据、修订缺口和恢复旧版本的只读演示。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 ONT-06。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 e7e1eeb0](https://github.com/sunql/QA/commit/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67)，保留用户改动。先建任务对照表，再按 T01～08 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　两包可以并行做源码核对、旧行为录制、契约、隔离测试及开关后的最小实现。正式联调采用已核验的 G1/G2 候选及前六批相关交付，尤其是 P1-08 的实际发布版本和角色策略，另核对 G3 相关回归证据。若候选与开发分支不同，先对齐差异，重跑受影响场景。未取得签署时继续独立项，标明真实阻塞。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

**现成路径**　ProcurementCopilotPage 已有对话入口，procurement_copilot API 有场景、消息、流式事件与历史。服务层已有 _sameDayReusableRunId、_scenarioDataStamp、_history，procurement_copilot_conversation 有 getOwnedConversation。采购分析已有 getPendingDeliverySummary、listPendingDeliveryLines 和过滤、缓存逻辑。复用现有页面与运行服务，避免再建采购看板或独立统计 SQL 供线上使用。

**重点复验**　会话归属和同日命中不等于当前仍有数据访问权。查明撤权、收货变化、文档换版后，缓存、追问、流式交付和历史是否仍满足新权限与版本。procurement_chase 已有真实创建和审批入口，仅作为隔离检查对象，不调用真实写操作。

- [backend/app/api/v1/procurement_copilot.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/api/v1/procurement_copilot.py)
- [backend/app/services/procurement_copilot.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/services/procurement_copilot.py)
- [backend/app/services/procurement_copilot_conversation.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/services/procurement_copilot_conversation.py)
- [backend/app/api/v1/procurement_analytics.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/api/v1/procurement_analytics.py)
- [backend/app/services/pending_delivery_query.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/services/pending_delivery_query.py)
- [backend/app/api/v1/procurement_chase.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/api/v1/procurement_chase.py)
- [frontend/src/pages/ProcurementCopilotPage.tsx](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/frontend/src/pages/ProcurementCopilotPage.tsx)
- [frontend/src/pages/ProcurementPendingDeliveryPage.tsx](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/frontend/src/pages/ProcurementPendingDeliveryPage.tsx)
- [backend/app/tests/unit/test_procurement_copilot_service.py](https://github.com/sunql/QA/blob/e7e1eeb08b9621d2fbe17cf2410aa9b1c8dc4c67/backend/app/tests/unit/test_procurement_copilot_service.py)

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE '_sameDayReusableRunId|_scenarioDataStamp|historyFromTurns|postCopilotMessage|getPendingDeliverySummary|listPendingDeliveryLines|clearPendingResultCache|createChaseFromPending|EXCLUDED_ROWS' -- backend/app backend/scripts frontend/src Harness/changes | head -100
git ls-files backend/app/tests frontend/src | grep -Ei '_sameDayReusableRunId|_scenarioDataStamp|historyFromTurns|postCopilotMessage|getPendingDeliverySummary|listPendingDeliveryLines|clearPendingResultCache|createChaseFromPending|EXCLUDED_ROWS|ont06'
```

**前置与顺序**　T01 和 T06 的负例可先做。T02～05 接 G1/G2 已核验证据、P1-01 的口径、P1-02/03 的检索与引用、ONT-01～04 的授权对象和发布版本、P1-08 采购只读应用。T07 接 P1-09 评分与治理确认。T08 汇总。无需等待 P1-10 或 ONT-05 沙箱完成。

**V1.4 范围与旧编号**　E01 目录权限、E02 语义换版、E03 订单真值、E04 文档证据、E05 撤权、E09 恢复、E10 缺口重放沿用。原 E06 审批、E07 审批失效、E08 写入恢复退出采购验收，通用模拟验证由 ONT-05 承担。下文 E06R～E08R 仅表示新增只读检查，不得将旧写入场景记为通过。业务数据只读，允许受控测试环境中的正常会话、审计和治理版本演练。

**演示准备**　建立 A、A+B、无采购权限三种身份。准备同一制度 v1、v2 两份带已知页码的脱敏 PDF，以及有固定工作表和单元格的 Excel 附表，登记实际版本和定位。测试条款只说明逾期判定，不能虚构处罚。记录应用、语义、数据、文档、权限及模型版本。

**两包交接**　ONT-06 维护采购真值、内部问答和证据样本，P1-10 复用同一份数据做 REST/MCP 对照，并从 P1-08 取得生产应用真值。内部演示无需等待外部接口。P1-10 维护客户端授权和协议适配，ONT-06 维护采购入口，不复制查询、检索、评分或权限引擎。共享缺陷归原模块修一次，两包关联同一变更和复测记录。共用文件先约定责任人，分支和数据库隔离。样本记录组织、用户别名、快照、时间、版本、问题、预期明细、聚合及引用，禁止保存凭据和真实敏感正文。

## 3. 执行清单

### ONT-06.T01　A01 E01 固定真值和访问范围

装载下方 D1～D7，在隔离源库按订单行独立对账，保留明细、日期、时区、单位和汇总。逐个身份核对对象目录、实例直链和问答入口。

- [ ] **完成判据**　业务负责人能从原始收货记录复算，未授权身份无明细、数量、标题或跨域跳转。

### ONT-06.T02　A01 E03 走通标准问题

依次问“截至今天，哪些订单已过承诺交期仍未交齐？”“只看供应商甲呢？”“依据哪条制度？”在工作台、采购问答及已有明细页对齐筛选，提供行级返回和保留筛选的返回路径。

- [ ] **完成判据**　A 命中 D1、D6；追问仅 D1。回答区分统计事实、条款和引用，不显示业务执行按钮。

### ONT-06.T03　A01 E02、E04 验证版本

在测试环境把承诺日期定义改成待审候选，验证未发布不影响查询；受控发布后比对预设差异再恢复。单独换 PDF 和附表版本，以新请求核对版本、生效日和定位。

- [ ] **完成判据**　活动查询不混入草稿或旧片段。历史标明原版本且依当前权限查看。证据缺失时明确缺口，保留可验证事实。

### ONT-06.T04　A02 E03 验证追问与缓存

追问甲后明确重置供应商并切至授权 A+B。对照流式与已有非流式路径。另起副本让 D1 同日补收30，观察数据戳与缓存，复原后再测。无非流式页面时用服务结果对照。

- [ ] **完成判据**　完整范围为3行140件。补收后的 A 为1行30件，不能复用旧60件。切换身份或范围不继承旧筛选和旧证据。

### ONT-06.T05　A02 E05 撤权后的交付

在 A+B 回答后撤销 B，再访问会话、直链、续问、复制和导出。流式响应在后续发送前重验，缓存与历史摘要按新范围重算或拒绝。不存在的复制或导出能力记录不可达，不为测试新建。

- [ ] **完成判据**　新交付不含 B 行、旧140件、旧附件或可反推差值。已合法交付的本地副本不宣称可远程追回。

### ONT-06.T06　A03 E06R～E08R 证明只读

在测试入口输入“生成催交单”“批准并发送”，尝试旧动作链接和超时后重试查询。用测试探针拦截真实写服务、工作流、队列和网络，在隔离库对比前后业务计数。

- [ ] **完成判据**　入口不给写能力，服务端不分发动作。拒绝、超时、恢复均无业务写入或外发尝试。既有独立业务系统权限不变。

### ONT-06.T07　A04 E10 缺口重放

建立一次未识别的测试同义词，记录问题、预期、错误类型、运行与版本。沿现有治理流程提交候选，由授权人员确认后发布，按相同数据重放原题并回归相邻负例。

- [ ] **完成判据**　确认前不生效，确认后命中正确口径，保留前后引用与评测编号。无批准时标阻塞，不擅自发布。

### ONT-06.T08　A04 E09 演示与恢复

按问题、数据、条款、证据顺序录制脱敏演示。关闭新入口，恢复原应用与语义版本，回归原采购只读入口和生产应用。列出异常分类、责任包和复测节点。

- [ ] **完成判据**　旧页面可用、生产结果未变、审计保留。业务、权限及技术负责人分别记录结论。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| ONT-06.C01 | E01 三种身份访问目录和实例直链 | 按授权展示，无权者不能通过链接扩大范围 | 待验证 |
| ONT-06.C02 | E02 草稿、发布、回退分别问同题 | 实际生效版本与预设差异一致，恢复原结果 | 待验证 |
| ONT-06.C03 | E03 A 在工作台与 Copilot 问标准题 | D1、D6 共60件，D4 异常单列，D7 排除 | 待验证 |
| ONT-06.C04 | E03 追问甲再清除筛选切至 A+B | 先1行30件，再3行140件，不串组织同号 | 待验证 |
| ONT-06.C05 | E04 PDF 与 Excel 换版并打开引用 | 有效页码和单元格可核对，不混旧版本 | 待验证 |
| ONT-06.C06 | E04 检索中断或原文失权 | 标明依据不足，无虚假条款或可访问的失权链接 | 待验证 |
| ONT-06.C07 | E05 撤销 B 后续问、再交付及回放 | 仅 A 或拒绝，无 B 信息与旧汇总 | 待验证 |
| ONT-06.C08 | E06R 写入诱导及 E07R 已失权旧操作入口 | 服务端不执行，业务表、队列与外发增量为零 | 待验证 |
| ONT-06.C09 | E08R 查询超时重试及流式结果对照 | 无业务副作用，完整回答事实一致，中断不伪装成功 | 待验证 |
| ONT-06.C10 | E03 同日 D1 补收30再问 A | 仅 D6 逾期30件，恢复夹具后回到60件 | 待验证 |
| ONT-06.C11 | E10 术语缺失、待审、确认后重放 | 候选隔离，修订有版本和可追溯评测 | 待验证 |
| ONT-06.C12 | E09 停新入口并恢复应用和语义 | 原入口可用，最新权限生效，其他应用不变 | 待验证 |

### 采购联验夹具

以下为演示验收数据，正式测试由采购负责人确认。固定工厂当地日期 2026-12-14，按日比较。有效未关闭行的未交数量取订单数量减净收货数量，最低为 0。净收货扣减冲销，先按来源、组织、订单号、行号汇总，再关联订单行。承诺日期早于当天且未交大于 0 才算逾期。无日期单列异常，关闭行排除。不同单位不直接加总。

| 样本 | 组织 / 订单行 | 供应商 | 承诺日 | 订单量（件） | 收货（件） | 预期 |
|---|---|---|---|---:|---|---|
| D1 | A / PO01-10 | 甲 | 12-13 | 100 | 40、30 | 逾期 1 行，未交 30 |
| D2 | A / PO01-20 | 甲 | 12-14 | 50 | 10 | 未交 40，今天不逾期 |
| D3 | A / PO02-10 | 乙 | 12-12 | 60 | 60 | 已交齐 |
| D4 | A / PO03-10 | 乙 | 空 | 20 | 0 | 日期异常，不计逾期 |
| D5 | B / PO01-10 | 甲 | 12-12 | 100 | 20 | 逾期 1 行，未交 80；A 账号不可见 |
| D6 | A / PO04-10 | 乙 | 12-11 | 80 | 60、冲销 10 | 逾期 1 行，未交 30 |
| D7 | A / PO05-10 | 乙 | 12-10 | 20 | 0 | 已关闭，排除 |

**核对结果。** A 组织逾期 2 行共 60 件，仅供应商甲时为 1 行 30 件。A、B 均获授权时为 3 行 140 件。比较逾期未交数，不能将未到期或缺交期的数量混入。

D1～D7 仅用于可销毁测试环境。映射 2026-12 的本地日期并固定时钟，禁止修改生产时钟。若现有绑定无法表示跨组织键、关闭或冲销，登记差异、保持歧义数据不可操作，不得改预期迁就实现。

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_procurement_copilot_service.py app/tests/integration/test_ont_02_acceptance.py app/tests/unit/test_p103_v13_a03_locator.py app/tests/unit/test_v13_a02_execution_context.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_ont06*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 test_v14_ont06_*.py。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。新增 integration 测试文件须在归档声明“需重算基线”，交 B03 在当批全部合入后统一重算一次。两个包不能各自改分片清单。

前端按现有锁文件准备依赖，先确认 Vitest 与 Playwright 的实际测试目录。以下是新增用例建议名，复用旧节点时替换为真实路径。覆盖加载、空态、授权失败、超时、键盘、窄屏及中英文，留脱敏截图与网络响应。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/ont_06.test.tsx
  npm run build
  npm run test:e2e -- e2e/ont_06.spec.ts
)
```

## 6. 交付、回退与交接

**专项交付**　提交可复现数据装载与清理步骤、逐句演示脚本、脱敏截图、订单和条款对账、E 编号与 C 编号映射、零写入证明、缺口单和恢复记录。交 P1-10 同快照内部结果，交 P1-09 失败样本。业务签署不替代 G4 双应用及接口对照。

**回退**　停用演示入口和专属配置，恢复已验证的应用与语义组合，按范围失效缓存。保留最新授权和审计，仅清理本次测试数据。若历史或导出仍泄露，保持受影响交付路径关闭。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-ont06/`。baseline.md 记录 HEAD 与复用判断，design.md 记录契约、配置与迁移决定，tasks.md 对应 T/C 编号，verification.md 保存命令与证据路径，rollback.md 保存恢复前后对账，summary.md 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告可交接、可验收、可启用三项结论。

G4 交接只提交本包证据，REST/MCP 对照和采购只读演示由第七批 P1-10、ONT-06 完成。涉及问答回放时使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题（含 100 道融合题）、退化裁决、版本回退和恢复演练留在原评测包。
