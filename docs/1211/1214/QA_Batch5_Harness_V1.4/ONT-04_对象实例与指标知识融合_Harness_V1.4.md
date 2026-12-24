# ONT-04 · 对象实例与指标知识融合｜第五批 Harness 增量任务书 V1.4

QA-System · 2026-12-19 · 对象工作台与数据集成牵头 · 待执行

**交付目标**　在对象详情中按权限查看实例和指标，并从事实、制度引用回到准确的订单行、PDF 区域或 Excel 单元格。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 ONT-04。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 9b375b1f](https://github.com/sunql/QA/commit/9b375b1f8084818996299b09e1622c22a997cd3b)，保留用户改动。先建任务对照表，再按 T01～08 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　三包可以并行做源码核对、旧行为录制、契约、隔离测试及开关后的最小实现。正式联调采用已核验的 G1/G2 候选及第四批 P1-04 的实际交付，另核对 G3 相关回归证据。若候选与开发分支不同，先对齐差异，重跑受影响场景。未取得签署时继续独立项，标明真实阻塞。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

已有 /object-workbench 目录与 /business-objects/:code 详情，ObjectWorkbenchService 已有类、字段与 KPI 绑定，采购页已有摘要和待到货明细。pending_delivery_query 按订单号、行号汇总收货，需验证组织键。A03 已有 claim map、文档位置封装与 getEvidenceTarget，禁止另建证据库。

- [backend/app/services/object_workbench_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/object_workbench_service.py)
- [backend/app/services/pending_delivery_query.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/pending_delivery_query.py)
- [backend/app/services/knowledge/facade.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/knowledge/facade.py)
- [backend/app/services/claim_evidence_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/claim_evidence_service.py)
- [backend/app/services/document_evidence_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/document_evidence_service.py)
- [backend/app/api/v1/object_workbench.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/object_workbench.py)
- [backend/app/api/v1/procurement_analytics.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/procurement_analytics.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/documents.py)
- [backend/app/api/v1/evidences.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/evidences.py)
- [frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/pages/object-workbench/ObjectWorkbenchListPage.tsx)
- [frontend/src/App.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/App.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'buildWorkbench|listPendingDeliveryLines|resolvePendingDeliveryBindings|buildClaimMap|getEvidenceTarget|resolveEvidenceTarget|object_workbench|locator' -- backend/app backend/scripts frontend/src Harness/changes | head -100
git ls-files backend/app/tests frontend/src | grep -Ei 'buildWorkbench|listPendingDeliveryLines|resolvePendingDeliveryBindings|buildClaimMap|getEvidenceTarget|resolveEvidenceTarget|object_workbench|locator|ont04'
```

**前置**　D03 的 C2、P1-05 的有效关联、P1-04 的 C4 受控查询、P1-02 与 P1-03 的 C5 证据，B01/B02/C01 提供真实版本、PDF 和 Excel，D05/D06 提供撤权与历史验证。与 ONT-03 并行开发，最终合用其真实版本夹具。

**接口与交互**　C4 请求包含对象 code、受控条件、粒度、时间、分页与实例引用。服务端确定主体、组织和允许来源。C5 保留执行、步骤、结论、证据、文档、版本、片段和原文位置。对象关联与会话证据分开，无会话时走授权对象关联，不伪造会话或绕开会话归属。界面按“实例列表 → 指标解释 → 依据 → 原件”渐进加载，不暴露 SQL、密钥或直接存储地址。

**三包交接**　P1-05 维护关联、授权关联查询与 C3 影响数据，先交稳定样例。ONT-03 维护发布前重验与治理界面；ONT-04 维护实例、指标和知识界面，消费 P1-04 的 C4 与 P1-02/03 的 C5。ONT-03 统一提交工作台公共页签注册，ONT-04 提供独立面板和接入测试。共用契约由提供方维护，消费方不得自建第二份权威表。先约定共享文件、迁移头和集成顺序。外部业务源只读，身份与授权由服务端确定。证据只保留脱敏标识和定位，不写凭据、敏感正文或完整连接串。

**公共夹具**　隔离环境准备采购订单明细、承诺交期字段、逾期行数指标、催交清单与采购助手三个下游项，以及同一制度的旧版、新版和一个待审关联。设全权管理员、受限业务用户、已撤权用户。提交版本、关联、权限和预期结果清单，各包在各自隔离环境复现相同逻辑数据，不共享可写库。

## 3. 执行清单

### ONT-04.T01　R1 固定业务真值

按下方 D1～D7 在隔离源冻结组织、日期、主键、收货冲销、空值和关闭状态。检查订单头行、供应商与收货的基数。

- [ ] **完成判据**　提供同权人工对账，特别核对 D1/D5 同号。若现有绑定缺组织键，拒绝歧义并交查询服务修复，不能改预期或用前端去重。

### ONT-04.T02　R1 定义权限边界

对齐对象、实例、列、聚合、指标、关联文档与预览权限。缓存按身份、范围、语义与知识版本隔离；切换用户清空旧结果。

- [ ] **完成判据**　目录可见不代表可读实例。拒绝时不泄露总数或金额。只读采购工具保持原 THBI 绑定，不能由浏览器覆盖数据源。

### ONT-04.T03　R2 实例列表

复用现有详情与原采购只读服务。按对象能力加载筛选、稳定分页、行详情与授权供应商跳转，返回恢复位置。分开无绑定、无权、无结果及服务不可用。

- [ ] **完成判据**　范围为空不得回退为全库。翻页无重行，合计独立于当前页。切换对象后的迟到响应不覆盖新视图。

### ONT-04.T04　R2 指标解释

消费 C4 的结果、粒度、单位、过滤、时间与语义版本，支持从逾期指标下钻对应行。复用现有异常量规则并分别标出普通未交与逾期。

- [ ] **完成判据**　A 组织 2 行 60 件，甲 1 行 30 件。OPEN_QTY ≥1e6 的单独异常样本按既有统计规则排除并记录 EXCLUDED_ROWS，不能隐去异常。

### ONT-04.T05　R2 关联知识

接 P1-05 的审核和有效期过滤，支持查看制度版本、适用对象、依据状态与候选审核跳转。检索不可用时只显示仍可核实事实。

- [ ] **完成判据**　候选不参与正式判断。过期、冲突、缺依据、服务失败不混同；禁止凭空补写条款。

### ONT-04.T06　R2 证据定位

复用 claim map 及 locator，按来源版本定位 PDF 页和框、Excel Sheet、范围和图片锚点。取原件、缩略图或副本前重验。

- [ ] **完成判据**　历史有权限时定位原版；失权或定位失效时受控提示，不能跳到新版同坐标，也不能伪造区域。

### ONT-04.T07　R3 联验

与 03 演练换版，按 E01～05 复核范围、版本、同号行、换版、历史复制和交付前撤权。对照 Chat 与工作台同权同版本结果，引用已有 A05 题号。

- [ ] **完成判据**　实际源库结果、API、页面与获准引用一致；原件失权时链接、历史及可反推聚合不泄露。原有 160 条记录不能替代本页验收。

### ONT-04.T08　R4 交付

向 ONT-05 提供脱敏实例引用和授权重查协议，向 ONT-06 交问题、数据、条款、证据演示链。生产缺口按归属交原服务。

- [ ] **完成判据**　关闭面板后原工作台和采购页面可用，演示不生成业务任务，不向供应商发送信息。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| ONT-04.C01 | D1 与 D5 跨组织同号 | 分开查询，歧义时拒绝且正确性保持待验 | 待验证 |
| ONT-04.C02 | D1～D7 翻页并另加异常行 | A 组织 2 行 60 件，异常单列，汇总不随页数变 | 待验证 |
| ONT-04.C03 | PDF 和 Excel 换版 | 当前引用正确的页框及工作表区域 | 待验证 |
| ONT-04.C04 | 访问旧引用后撤权 | 先定位原版，后拒绝原件及缓存 | 待验证 |
| ONT-04.C05 | 隐藏金额列后回放、复制和导出 | 无受限明细与可反推汇总 | 待验证 |
| ONT-04.C06 | 撤销制度后重开链接 | 原文、缩略图、摘录均不可读 | 待验证 |
| ONT-04.C07 | 知识超时，业务查询成功 | 保留可核实数字并提示依据不可用 | 待验证 |
| ONT-04.C08 | 数据撤权但制度仍可读 | 不返回实例值，文档不成为旁路 | 待验证 |
| ONT-04.C09 | 只选 A 组织供应商甲后扩大至授权 A+B 全部 | 分别为 1 行 30 件和 3 行 140 件 | 待验证 |
| ONT-04.C10 | 对象有权但会话属其他用户 | 拒绝会话证据，独立对象授权仍按本身判断 | 待验证 |
| ONT-04.C11 | 无绑定、空列表及上一请求迟到 | 状态可区分，不显示前一对象记录 | 待验证 |
| ONT-04.C12 | 关闭新面板并重放旧入口 | 旧查询与导航正常，零外部副作用 | 待验证 |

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
  suites=(app/tests/integration/test_ont_02_acceptance.py app/tests/integration/test_p103_v13_a03_claim_map.py app/tests/unit/test_p103_v13_a03_locator.py app/tests/unit/test_knowledge_document_search.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_ont04*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 test_v14_ont04_*.py。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。新增 integration 测试文件须在归档声明“需重算基线”，交 B03 在当批全部合入后统一重算一次。三个包不能各自改分片清单。

前端按现有锁文件准备依赖，先确认 Vitest 与 Playwright 的实际测试目录。以下是新增用例建议名，复用旧节点时替换为真实路径。覆盖加载、空态、授权失败、超时、键盘、窄屏及中英文，留脱敏截图与网络响应。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/ont_04.test.tsx
  npm run build
  npm run test:e2e -- e2e/ont_04.spec.ts
)
```

## 6. 交付、回退与交接

**专项交付**　instance-evidence.csv、C4-C5-map.md、同权源查询摘要、脱敏定位截图及失权复测。原 T01～08 保留，C01～08 两两对应 A01～04，新增 C09～12。

**回退**　停用新增实例与证据面板，清理对应缓存，恢复旧只读入口；保留历史版本与审计，知识和语义回退分别交原发布方。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-ont04/`。baseline.md 记录 HEAD 与复用判断，design.md 记录契约、配置与迁移决定，tasks.md 对应 T/C 编号，verification.md 保存命令与证据路径，rollback.md 保存恢复前后对账，summary.md 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告可交接、可验收、可启用三项结论。

G3 联合回放使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题扩容留在原评测包。
