# ONT-03 · 本体治理与发布影响｜第五批 Harness 增量任务书 V1.4

QA-System · 2026-12-19 · 本体治理与发布研发牵头 · 待执行

**交付目标**　在已有工作台中查看候选、差异、影响与校验结果，保证未经批准的变化不进入正式查询，并可安全恢复。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中独立执行 ONT-03。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、测试规范及同主题变更。核对实际 HEAD 与 [本次基线 9b375b1f](https://github.com/sunql/QA/commit/9b375b1f8084818996299b09e1622c22a997cd3b)，保留用户改动。先建任务对照表，再按 T01～08 完成可执行部分。已有等价实现及有效证据直接复用，证据不足先复验，覆盖不足仅补测试。只有已复现的功能缺口才最小修改。逐项留存失败、修复、回归与恢复结果。

**开工顺序**　三包可以并行做源码核对、旧行为录制、契约、隔离测试及开关后的最小实现。正式联调采用已核验的 G1/G2 候选及第四批 P1-04 的实际交付，另核对 G3 相关回归证据。若候选与开发分支不同，先对齐差异，重跑受影响场景。未取得签署时继续独立项，标明真实阻塞。不得替代 G1/G2 签署或将模拟结果计入 G3。采购只做脱敏只读演示，禁止实际催交、发送、ERP 写回、生产变更、擅自推送及合并。

## 2. 代码定位与边界

现有对象工作台按 code 装配一跳关联，字段 revision 加行锁防并发覆盖，共享类禁写。现有治理表字段并未因此获得独立草稿。SemanticReleaseService 已提供草稿、校验、激活、归档及副本式回滚。main.py 以 enableSemanticRelease 控制挂载，整组需管理员。保留此边界和原有发布检查。

- [backend/app/services/object_workbench_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/object_workbench_service.py)
- [backend/app/services/semantic_release_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/semantic_release_service.py)
- [backend/app/services/semantic_release_check_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/semantic_release_check_service.py)
- [backend/app/services/semantic_registry_service.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/services/semantic_registry_service.py)
- [backend/app/api/v1/object_workbench.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/object_workbench.py)
- [backend/app/api/v1/semantic_releases.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/semantic_releases.py)
- [backend/app/api/v1/ontology_discovery.py](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/backend/app/api/v1/ontology_discovery.py)
- [frontend/src/pages/SemanticReleasePage.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/pages/SemanticReleasePage.tsx)
- [frontend/src/App.tsx](https://github.com/sunql/QA/blob/9b375b1f8084818996299b09e1622c22a997cd3b/frontend/src/App.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git grep -nE 'enableSemanticRelease|publishProposal|markValidated|activateSemanticRelease|rollbackSemanticRelease|_activateCopy|object_workbench|semantic_release' -- backend/app backend/scripts frontend/src Harness/changes | head -100
git ls-files backend/app/tests frontend/src | grep -Ei 'enableSemanticRelease|publishProposal|markValidated|activateSemanticRelease|rollbackSemanticRelease|_activateCopy|object_workbench|semantic_release|ont03'
```

**前置**　复用 D02/D03 或 ONT-02 的 C2 对象定义、P1-05 的 C3 影响数据、P0-02 生效文档和 P1-04 实际查询版本。依赖未就绪时可做界面、差异组件和拒绝路径，不能激活未知影响的候选。

**职责**　在 /business-objects/:code 的工作台增加治理入口，复用发现和语义发布页面。明确分列治理数据修订、评审状态和生效语义快照。变更指向候选 ID、基线版本、修订、审批记录与依赖摘要。原发布服务拥有状态转换，P1-05 计算路径，本包负责将重验接入真实发布操作。服务端存储的批准依据不可由浏览器传入值替代。

**三包交接**　P1-05 维护关联、授权关联查询与 C3 影响数据，先交稳定样例。ONT-03 维护发布前重验与治理界面；ONT-04 维护实例、指标和知识界面，消费 P1-04 的 C4 与 P1-02/03 的 C5。ONT-03 统一提交工作台公共页签注册，ONT-04 提供独立面板和接入测试。共用契约由提供方维护，消费方不得自建第二份权威表。先约定共享文件、迁移头和集成顺序。外部业务源只读，身份与授权由服务端确定。证据只保留脱敏标识和定位，不写凭据、敏感正文或完整连接串。

**公共夹具**　隔离环境准备采购订单明细、承诺交期字段、逾期行数指标、催交清单与采购助手三个下游项，以及同一制度的旧版、新版和一个待审关联。设全权管理员、受限业务用户、已撤权用户。提交版本、关联、权限和预期结果清单，各包在各自隔离环境复现相同逻辑数据，不共享可写库。

## 3. 执行清单

### ONT-03.T01　R1 还原写链

追踪字段编辑、共享类保护、proposal 审核、手工发布、提案发布、回滚和实际查询。用隔离数据对比保存前、待审、驳回和激活后的值。

- [ ] **完成判据**　state-map.md 标明权威状态与事务边界。发现直写污染时先限制对应新增入口，不能仅用 revision 代表草稿隔离。

### ONT-03.T02　R1 接入待办

按对象聚合发现候选、关联复审和待校验记录。按来源和稳定键去重，跳回原审批页；缺责任人时展示待维护。

- [ ] **完成判据**　不复制审批表。非管理员不获取草稿备注、提交人和内部检查详情，开关关闭可返回原工作台。

### ONT-03.T03　R2 版本差异

基于稳定字段键比较生效快照和候选，区分新增、移除、类型、单位、来源、关系与口径变化。延迟响应必须核对当前对象与版本。

- [ ] **完成判据**　待审 V2 不改变 V1 的正式查询。撤回或驳回后仍可核查原变更，字段换序不产生假差异。

### ONT-03.T04　R2 展示 C3

显示受影响对象、指标、清单、应用、文档和可访问路径。分开呈现已验证无影响、未完成、已裁剪、超时与阻断。

- [ ] **完成判据**　承诺交期三项命中。隐藏内容服务端裁剪，影响未知或不完整时禁用激活；不能只靠前端按钮。

### ONT-03.T05　R2 服务端重验

复用已有检查与锁。批准绑定候选摘要和依赖版本；激活前在权威侧比较当前生效基线及依赖。对所有可激活路径验证，提交窗口发生变化则拒绝并提示重审。

- [ ] **完成判据**　带阻断项允许按旧规则保存草稿；直调不能激活。两个候选引用同一旧基线时只有一个切换有效，旧批准不能覆盖新基线。

### ONT-03.T06　R2 切换与副本回滚

执行 V1→V2，再以 V1 为源恢复。检查实际 Active、Registry 缓存、查询结果、历史引用和操作者。回滚目标失效或无权时拒绝。

- [ ] **完成判据**　回滚产生新的发布标识，业务语义恢复至 V1，历史行保持归档。不得将旧行改为 ACTIVE 或要求版本号倒退。

### ONT-03.T07　R3 影响回归

与 ONT-04 运行 E02 版本切换、E09 入口回退、E10 术语缺口修订。向 P1-09 提交受影响题号，验证未授权发布及规则退化。

- [ ] **完成判据**　每项关联到真实审批、版本、查询和测试证据；缺业务确认的候选不得写成已通过。

### ONT-03.T08　R4 交接

交出 C3 依赖快照、阻断项定位、前端路由参数及工作台页签注册点。交 ONT-04 已生效测试版本和失效样本。

- [ ] **完成判据**　关新入口后原发布管理可用，服务端授权与已加固的校验仍生效。

## 4. 验收矩阵

| 编号 | 输入与操作 | 预期与断言 | 状态 |
|---|---|---|---|
| ONT-03.C01 | 修改承诺交期 | 逾期行数、催交清单、采购助手全部可定位 | 待验证 |
| ONT-03.C02 | 影响接口超时或部分返回 | 显示未知，服务端拒绝激活 | 待验证 |
| ONT-03.C03 | V1 生效，撤回或驳回 V2 | 查询仍用 V1 | 待验证 |
| ONT-03.C04 | 带 blocker 的草稿直接激活 | 不切换，保留校验结果 | 待验证 |
| ONT-03.C05 | 开关关闭或非管理员调用 | 关闭时无路由，越权无敏感内容 | 待验证 |
| ONT-03.C06 | 审核后关联或知识版本变化 | 原批准失效，重审前不能激活 | 待验证 |
| ONT-03.C07 | V2 生效后恢复 V1 内容 | 新标识生效，旧版本历史不变 | 待验证 |
| ONT-03.C08 | 同基线并发激活或回退目标失权 | 无双成功，无越权回退 | 待验证 |
| ONT-03.C09 | 共享类编辑及过期 revision | 保持禁写或冲突保护，用户输入保留 | 待验证 |
| ONT-03.C10 | 切换对象后上一份差异迟到 | 不得覆盖当前对象 | 待验证 |
| ONT-03.C11 | 手工、提案、回滚入口分别绕过界面提交 | 全部复核角色、阻断和依赖 | 待验证 |
| ONT-03.C12 | 关闭工作台新入口后复验旧页 | 旧页面可用，已批准语义与审计不丢 | 待验证 |

## 5. 起始回归与补测

从仓库根目录运行。先核对测试、应用和 Alembic 的实际目标为独立可销毁的 PostgreSQL，使用脱敏夹具，同库串行。不能用 SQLite 或模拟服务替代真实集成。若环境未就绪，继续静态分析和隔离单测，并提供缺失依赖与复跑入口。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_semantic_release_service.py app/tests/unit/test_semantic_compiler.py app/tests/integration/test_ont_02_acceptance.py)
  shopt -s nullglob
  for x in app/tests/{unit,integration}/test_v14_ont03*.py; do
    suites+=("$x")
  done
  for x in "${suites[@]}"; do test -f "$x"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

以上仅是起始回归。若已有套件移动则改成实际路径。补测优先扩展已有测试，新增可用 test_v14_ont03_*.py。每个 C 编号都要绑定真实测试节点，另跑受影响旧套件。记录退出码、收集及通过数、跳过原因、替身、依赖版本与报告。保持项目原覆盖率门槛，不用空集、重试覆盖失败或调低标准。新增 integration 测试文件须在归档声明“需重算基线”，交 B03 在当批全部合入后统一重算一次。三个包不能各自改分片清单。

前端按现有锁文件准备依赖，先确认 Vitest 与 Playwright 的实际测试目录。以下是新增用例建议名，复用旧节点时替换为真实路径。覆盖加载、空态、授权失败、超时、键盘、窄屏及中英文，留脱敏截图与网络响应。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/ont_03.test.tsx
  npm run build
  npm run test:e2e -- e2e/ont_03.spec.ts
)
```

## 6. 交付、回退与交接

**专项交付**　state-map.md、impact.csv、release-audit.csv、版本切换前后截图及实际查询结果。保留原 T01～08，C01/02 对应 A01，C03/04 对应 A02，C05/06 对应 A03，C07/08 对应 A04，C09～12 为补充。

**回退**　先停异常激活，关闭新入口。由原服务复核目标后按副本式流程恢复；不可核验时保持受限。不得直接改库指针或恢复已经失效的批准。

同主题优先续写，否则归档至 `Harness/changes/<日期>-v14-ont03/`。baseline.md 记录 HEAD 与复用判断，design.md 记录契约、配置与迁移决定，tasks.md 对应 T/C 编号，verification.md 保存命令与证据路径，rollback.md 保存恢复前后对账，summary.md 分列已复用、仅补测、实际修改、真实阻塞与后续负责包。涉及迁移须核实唯一 head、旧数据兼容、升级和恢复。最终分别报告可交接、可验收、可启用三项结论。

G3 联合回放使用 P1-09 的同一批 300 道已确认样本，记录模型、提示词、权限、数据、知识及语义版本。按适用子集计分，报告样本 ID、分母、失败和未覆盖范围。注入错误口径、过时引用、权限失败验证退化检测与阻断。任何越权或重复业务副作用均阻断相关放行。G5 的 500 题扩容留在原评测包。
