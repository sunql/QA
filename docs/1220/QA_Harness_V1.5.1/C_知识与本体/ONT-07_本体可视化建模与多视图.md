# ONT-07｜本体可视化建模与多视图 · P1

QA-System · V1.5.1 ｜ C_知识与本体 ｜ 第 2 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 ONT-07，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 已有本体页、图谱浏览和遍历 |
| 立即开始 | 先做只读画布与差异预览，再接草稿编辑 |
| 真实联调所需 | INT-02 草稿和维护权限，预览可先行 |
| 交接方向 | ONT-08 共用画布定位，ONT-09 共用校验 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/OntologyPage.tsx) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/ontology_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ontology_service.py)
- main · [frontend/src/pages/Neo4jGraphPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/Neo4jGraphPage.tsx)
- main · [frontend/src/pages/OntologyPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/OntologyPage.tsx)
- main · [frontend/src/pages/object-workbench/ObjectGovernancePanel.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/object-workbench/ObjectGovernancePanel.tsx)
- main · [frontend/src/pages/object-workbench/ObjectWorkbenchPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/object-workbench/ObjectWorkbenchPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'OntologyPage|Neo4jGraphPage|ObjectWorkbenchPage|ontology_service|ObjectGovernancePanel|ont_07|ONT-07' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　复用 OntologyPage、对象卡片、业务域、属性页、关系图及对象工作台。先核对现有图组件能否承载编辑。预览可先做，写入等 INT-02 草稿与 D 的维护权限。

**建设顺序**　① 统一列表、卡片、层级树、画布中的对象标识、搜索和筛选。支持按对象类型、责任部门、责任人分组，缺属性或责任信息标“待维护”。② 拖入对象、连线、编辑关系方向及基数，右侧查看属性、物理映射及关联知识。③ 支持自动布局、局部展开、撤销重做、返回保留位置和影响预览。④ 布局偏好与本体定义分开保存。

**验收与交付**　供应商→订单→明细→收货、供应商→合同→条款两条路径可建立、保存和重新打开。非法继承环、失效父类、重复边或过期修订被拦截，合法业务环按模型规则处理。只读者无写权限，看不到受限节点或边。交付多视图录屏、权限测试和大图加载实测，记录规模、首屏时间及内存。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。

### ONT-07.Δ　首项差异验证

- [ ] 统一卡片、列表与画布的对象键，联动责任分组、待维护标记及差异预览。
- [ ] 同名不同编码的对象跨视图选择并撤销连线。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### ONT-07.T01　建立差异表

- [ ] 对照 卡片、工作台和现有图组件，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### ONT-07.T02　统一主题域、对象标识、搜索和分组

- [ ] 统一主题域、对象标识、搜索和分组。先固定“按类型、责任部门、责任人切换”的输入与断言，再补缺口。
- [ ] 完成条件为同对象可定位，缺属性或责任信息显示待维护。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-07.T03　用同一对象源实现树、列表、卡片与画布跳转

- [ ] 用同一对象源实现树、列表、卡片与画布跳转。先固定“带筛选打开对象后返回”的输入与断言，再补缺口。
- [ ] 完成条件为保留位置，无权节点和相关边均不可见。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-07.T04　把拖放、连线、方向与基数写入草稿

- [ ] 把拖放、连线、方向与基数写入草稿。先固定“建立供应商到订单、合同两条路径并重开”的输入与断言，再补缺口。
- [ ] 完成条件为结构一致，发布前不影响运行。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-07.T05　增加自动布局、局部展开和撤销重做

- [ ] 增加自动布局、局部展开和撤销重做。先固定“移动节点、撤销关系、刷新布局”的输入与断言，再补缺口。
- [ ] 完成条件为移动不修改本体定义，撤销不误删其他对象。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-07.T06　接映射、知识和影响面板

- [ ] 接映射、知识和影响面板，校验并发修订。先固定“过期父类、继承环、重复边、合法业务环”的输入与断言，再补缺口。
- [ ] 完成条件为前三项拒绝，合法关系按规则保留。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-07.T07　跨模块联验

- [ ] 只读身份直调保存并测大图局部展开。验证服务端拒写，记录节点边数、首屏耗时与内存基线。提供可复查的输入、原始结果与证据路径。ONT-08 共用画布定位，ONT-09 共用校验。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### ONT-07.T08　恢复和交付

- [ ] 关闭画布编辑，保留列表及独立的布局偏好。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| ONT-07.C01 | T02 | 按类型、责任部门、责任人切换 | 同对象可定位，缺属性或责任信息显示待维护 | 待验证 |
| ONT-07.C02 | T03 | 带筛选打开对象后返回 | 保留位置，无权节点和相关边均不可见 | 待验证 |
| ONT-07.C03 | T04 | 建立供应商到订单、合同两条路径并重开 | 结构一致，发布前不影响运行 | 待验证 |
| ONT-07.C04 | T05 | 移动节点、撤销关系、刷新布局 | 移动不修改本体定义，撤销不误删其他对象 | 待验证 |
| ONT-07.C05 | T06 | 过期父类、继承环、重复边、合法业务环 | 前三项拒绝，合法关系按规则保留 | 待验证 |
| ONT-07.C06 | T07 | 只读身份直调保存并测大图局部展开 | 服务端拒写，记录节点边数、首屏耗时与内存基线 | 待验证 |
| ONT-07.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| ONT-07.C08 | T08 | 关闭画布编辑，保留列表及独立的布局偏好 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| ONT-07.C09 | Δ | 同名不同编码的对象跨视图选择并撤销连线 | 定位同一编码，撤销仅作用于草稿，生效版无变化 | 待验证 |

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_ont_02_acceptance.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_ont_02_acceptance.py)
- main · [backend/app/tests/integration/test_v14_d03_cards.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_d03_cards.py)
- main · [backend/app/tests/integration/test_v14_d03_inheritance.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_d03_inheritance.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_ont_02_acceptance.py app/tests/integration/test_v14_d03_cards.py app/tests/integration/test_v14_d03_inheritance.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_ont_07*.py; do suites+=("$f"); done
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
  npm run test -- src/pages/__tests__/v15_ont_07.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_ont_07.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-ont-07/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　关闭画布编辑，保留列表及独立的布局偏好。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　ONT-08 共用画布定位，ONT-09 共用校验。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
