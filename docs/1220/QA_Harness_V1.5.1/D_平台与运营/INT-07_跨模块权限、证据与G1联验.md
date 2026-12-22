# INT-07｜跨模块权限、证据与 G1 联验 · P0

QA-System · V1.5.1 ｜ D_平台与运营 ｜ 第 1 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 INT-07，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | #269 已合并，#280 有生产核对脚本。B6 仍为高风险 |
| 立即开始 | 先交删除授权负例和处置证据，再汇总 11 项联验 |
| 真实联调所需 | J04等INT-03技术样本，历史复用 #269，冻结三轮等INT-08 |
| 交接方向 | 提交G1签署材料；CHAT-02、INT-05复用交付检查 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/document_service.py) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/agent_orchestration_store.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/agent_orchestration_store.py)
- main · [backend/app/services/agent_run_visibility.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/agent_run_visibility.py)
- main · [backend/app/services/agent_tool_guard.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/agent_tool_guard.py)
- main · [backend/app/services/data_access_guard.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/data_access_guard.py)
- main · [backend/app/services/export_citation_lines.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/export_citation_lines.py)
- main · [backend/app/services/session_history_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/session_history_service.py)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'agent_run_visibility|data_access_guard|session_history_service|agent_tool_guard|agent_orchestration_store|export_citation_lines|int_07|INT-07' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　续 D01～07、D08～10、P0-07/08/09 和 ONT-06。首批即可复核历史证据。J04 等 A 的真实引用样本，冻结三轮等 B 的 INT-08，#269 组合版复核历史与缓存。 首先核对 B6 的服务层删除授权，覆盖本人、他人、跨组织、撤权后访问与后台入口。在隔离环境使用可丢弃夹具，拒绝后原件、索引及元数据不变。修复前若采用隔离，须证明所有入口均不可达并取得风险签核。

| 原场景 | 本次必查 |
|---|---|
| J01、J03 | 同名不同归属、行列权限收窄及多步聚合不能泄露 |
| J02、J04 | 部分数据或仅文档撤权后重新判权。现有整条隔离可作保守保护，若要求保留获准事实，须确认政策并验证重算，不能直接认定等价 |
| J05、X02 | 生成后、交付前撤权，旧文件禁止再次交付 |
| J06、X01、X03 | 公共示例、复制回滚、并发副本和再次撤权 |
| J07、J08 | 无主会话、未知依赖、正文治理、恢复时重验 |

**建设顺序**　按 11 项原号复核，通过项引用同版证据。补角色与调度身份、同名资产、密钥轮换、多副本传播、工具停用、后台租约、恢复与导出。检查流式后续片段、缓存命中和存量无依赖历史，无法证明权限时保守隔离。核查 Wiki 写工具审计和操作归属，不向外部开放写入。

**验收与交付**　每项具备角色、操作、预期、实际、版本和证据，阻断性越权为 0。生产待查项独立列出。交付 J01-J08.csv、X01-X03.csv、prod-pending.csv 和 g1-checklist.md，新增用例另表。D 负责整个 G1 结论，不重复开发各模块权限引擎。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。已确认 C1 关闭，C2 保持限制。采购正例使用具备状态字段的隔离数据。生产缺状态应保持 422 BINDING_MISSING_STATUS 或 ONT-04 的 503 UNAVAILABLE，禁止以假状态放行。

### INT-07.Δ　首项差异验证

- [ ] 优先处理 B6，追踪 DELETE 到 deleteDocument 的身份传递，在服务层核验操作权限、组织与密级，记录拒绝审计。
- [ ] 隔离夹具依次测试有权、他人无权、跨组织、撤权和无身份服务调用。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### INT-07.T01　建立差异表

- [ ] 对照 联合矩阵、历史可见性及原工具守卫，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### INT-07.T02　按原11项更新证据

- [ ] 按原11项更新证据，核身份、归属及调度。先固定“J01/J03同名资产和多步聚合”的输入与断言，再补缺口。
- [ ] 完成条件为行列受限，不能从汇总反推其他组织。记录实际测试节点、前后差异和受影响的旧入口。

### INT-07.T03　分离仅文档撤权与部分数据失权

- [ ] 分离仅文档撤权与部分数据失权。先固定“J02/J04先问后撤权再续问”的输入与断言，再补缺口。
- [ ] 完成条件为失权引用不可见；整条隔离和保留授权事实分别裁决。记录实际测试节点、前后差异和受影响的旧入口。

### INT-07.T04　验证流式、复制和文件交付时权限

- [ ] 验证流式、复制和文件交付时权限。先固定“J05/X02生成后取件前撤权”的输入与断言，再补缺口。
- [ ] 完成条件为旧件拒绝，后续片段无新泄露。记录实际测试节点、前后差异和受影响的旧入口。

### INT-07.T05　检查跨副本、旧会话与治理读取

- [ ] 检查跨副本、旧会话与治理读取。先固定“J06/X01/X03并发复制；J07/J08无主、未知依赖”的输入与断言，再补缺口。
- [ ] 完成条件为复制失败无残留，旧内容保守隔离，恢复重验。记录实际测试节点、前后差异和受影响的旧入口。

### INT-07.T06　增量复核路由、工具停用、租约、凭据轮换与Wiki审计

- [ ] 增量复核路由、工具停用、租约、凭据轮换与Wiki审计。先固定“缓存命中后禁用工具、活跃任务跨实例恢复”的输入与断言，再补缺口。
- [ ] 完成条件为禁用立即生效，活跃任务不被接管，操作可追溯。记录实际测试节点、前后差异和受影响的旧入口。

### INT-07.T07　跨模块联验

- [ ] 逐行核对原表、三轮记录和生产待查项。验证11个原编号各一条，新增项独立，未知和阻塞不转通过。提供可复查的输入、原始结果与证据路径。提交G1签署材料；CHAT-02、INT-05复用交付检查。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### INT-07.T08　恢复和交付

- [ ] 关闭受影响交付入口，失效缓存及下载句柄，保留当前撤权与审计。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| INT-07.C01 | T02 | J01/J03同名资产和多步聚合 | 行列受限，不能从汇总反推其他组织 | 待验证 |
| INT-07.C02 | T03 | J02/J04先问后撤权再续问 | 失权引用不可见；整条隔离和保留授权事实分别裁决 | 待验证 |
| INT-07.C03 | T04 | J05/X02生成后取件前撤权 | 旧件拒绝，后续片段无新泄露 | 待验证 |
| INT-07.C04 | T05 | J06/X01/X03并发复制；J07/J08无主、未知依赖 | 复制失败无残留，旧内容保守隔离，恢复重验 | 待验证 |
| INT-07.C05 | T06 | 缓存命中后禁用工具、活跃任务跨实例恢复 | 禁用立即生效，活跃任务不被接管，操作可追溯 | 待验证 |
| INT-07.C06 | T07 | 逐行核对原表、三轮记录和生产待查项 | 11个原编号各一条，新增项独立，未知和阻塞不转通过 | 待验证 |
| INT-07.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| INT-07.C08 | T08 | 关闭受影响交付入口，失效缓存及下载句柄，保留当前撤权与审计 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| INT-07.C09 | Δ | 隔离夹具依次测试有权、他人无权、跨组织、撤权和无身份服务调用 | 只允许获准操作，拒绝时原件、元数据、图和向量索引不变。隔离方案只能记已隔离，不计修复通过 | 待验证 |

**关口对照**　仅交付本包责任范围内的证据，总控统一判定。

| 关口 | 牵头与必须提交的证据 | 通过条件 |
|---|---|---|
| G1 联合验收 | D 主责，B 提供冻结记录，A/C 提供撤权与原文样本 | 11 项逐项可查，权限与数据阻断项清零；独立门禁、三轮完整结果、迁移和恢复对账完成，生产未知项不得代签 |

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

- main · [backend/app/tests/integration/test_v14_a03_citation_export_and_revoke.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_a03_citation_export_and_revoke.py)
- main · [backend/app/tests/integration/test_v14_d07_layers.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_d07_layers.py)
- main · [backend/app/tests/integration/test_v14_ont06_cache_revocation.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_ont06_cache_revocation.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_a03_citation_export_and_revoke.py app/tests/integration/test_v14_d07_layers.py app/tests/integration/test_v14_ont06_cache_revocation.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_int_07*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-int-07/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　关闭受影响交付入口，失效缓存及下载句柄，保留当前撤权与审计。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　提交G1签署材料；CHAT-02、INT-05复用交付检查。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
