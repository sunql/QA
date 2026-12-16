# ONT-01 本体门户与对象目录｜第一批 Harness 增量任务书 V1.2

QA-System · 2026-12-14 · 派单序号 09/09 · 前端与对象服务牵头 · 待实际执行

**本批目标**　交付授权对象目录、卡片与列表、筛选深链及批量摘要，不改变既有对象维护语义。

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行 ONT-01。本文件可独立使用。读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、对应规则及同主题记录。以工作区实际 HEAD 为准，比对[审查点 d4dfb459](https://github.com/sunql/QA/commit/d4dfb4599fb0df78b41da943a93bf358587c2f7c)。禁止覆盖他人改动或重置分支。先列通过、缺口和阻塞清单，再完成本批所有可执行项，包含实现、测试、回退演练和归档。无需等待其他设计附件。

**已有实现处理**　BusinessObjectPage、DataDomainPage、GET /api/v1/business-objects 和 /{code} 已有。listBusinessObjects 逐行 buildRead，后者逐条 _loadAttachedDomainIds。复用业务对象 code、域和类，不能把现有登录依赖直接当成行级授权证明。

**并行与前置**　T01～04 可以立即用脱敏样本启动。真实 C1 接 P0-01，P0-07 验撤权，P0-06 提供测试环境。ONT-02 可并行拆组件，不等 P1-05。

**执行规则**　复用项找到等价实现及适用证据就记录路径并跳过开发。证据不足先跑原测试，覆盖不足只补测试。只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。序号代表派单顺序，不要求逐包串行。

## 2. 代码定位与改动边界

- [frontend/src/App.tsx](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/frontend/src/App.tsx)
- [frontend/src/pages/BusinessObjectPage.tsx](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/frontend/src/pages/BusinessObjectPage.tsx)
- [frontend/src/pages/DataDomainPage.tsx](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/frontend/src/pages/DataDomainPage.tsx)
- [backend/app/api/v1/business_object.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/api/v1/business_object.py)
- [backend/app/services/business_object_service.py](https://github.com/sunql/QA/blob/d4dfb4599fb0df78b41da943a93bf358587c2f7c/backend/app/services/business_object_service.py)

从仓库根目录定位。如 HEAD 有变化，先确认等价符号与新路径。

```bash
git status --short --branch
git rev-parse HEAD
git log -1 -- frontend/src/App.tsx
git grep -nE 'listBusinessObjects|_loadAttachedDomainIds|buildRead|primaryDomainId|attachedDomainIds|headerClassId' -- backend frontend/src .github Harness/changes
git ls-files backend/app/tests frontend | grep -Ei 'ont_01|listBusinessObjects|_loadAttachedDomainIds|buildRead|primaryDomainId|attachedDomainIds|headerClassId'
```

所有包共用 [CI #602](https://github.com/sunql/QA/actions/runs/49265834633) 的证据索引。总体 success 与[独立差异检查失败](https://github.com/sunql/QA/actions/runs/49265834633/job/151603626245)并存，后者日志读取返回 404。只由 P0-06 追查原因，P0-09 汇总裁决，其他包提供测试节点。业务库仅走原受控只读路径，沿用已有权限、版本、审计与计量逻辑。禁止重复创建公共表、独立授权服务或并行抢占迁移号。

## 3. 可勾选增量任务

### ONT-01.T01　核实目录基线【核对】

抓现有列表、搜索和详情的 HTTP 与 SQL 数，分别以 10/30 条同页预热后复测，记录现有角色校验。

- [ ] **完成判据**　保留旧数组形状及 /{code} 行为；确认重复附域读取位置和范围来源。

### ONT-01.T02　冻结样本与键【冻结 C1】

定义 code、name、description、primaryDomainId、attachedDomainIds、headerClassId、可见状态与可用操作。建采购订单、订单明细、供应商、物料、到货、质量异常六对象，供应商双域，异常无主类，另放孤立类。

- [ ] **完成判据**　全权、仅订单及明细、无权分别 6/2/0，空主类仍可治理。无授权依据时受限入口不可开放。

### ONT-01.T03　构建目录【开发目录】

基于现有 React、Ant Design 与国际化组件提供概览、域导航、卡片和列表。支持关键词、状态、排序、分页、清空筛选和失败重试。

- [ ] **完成判据**　卡片含名称、简述、主域、状态和授权摘要。无来源不假设已发布，服务异常不显示假零。两视图有序 code 一致。

### ONT-01.T04　接入导航【接入导航】

只由本包改 App 路由和菜单，沿用同源相对地址。保存非敏感筛选、页码、焦点和滚动，详情未就绪时定位旧对象入口。

- [ ] **完成判据**　刷新、直达、返回和停用均可用；旧收藏与原维护不退化，菜单 seed 同步核查。

### ONT-01.T05　批量加载【优化读取】

在授权范围内先去重再排序分页，批量查询本页附域与摘要，禁止按卡片逐条拉取。若新增静态路由，防止与 /{code} 冲突。

- [ ] **完成判据**　相同批次限制下 10/30 对象 SQL 和摘要请求均不逐卡增长，旧 API 客户端仍通过。

### ONT-01.T06　保护统计【接入授权】

复用 P0-01 同一范围过滤统计、搜索、联想和详情；切身份或撤权时清理旧结果，忽略过期请求。

- [ ] **完成判据**　直链服务端拒绝，响应不含受限名称、统计、字段或链接；前端隐藏不作为唯一保护。

### ONT-01.T07　联验交互【联合验证】

跑三角色、双域、空绑定、乱序请求、窄屏、中英文、键盘返回及旧入口回归。

- [ ] **完成判据**　逐项提交 C01～08 的 UI 与 API 断言、网络与 SQL 对账。真实权限缺失则仅标示例可用。

### ONT-01.T08　交付入口【交付】

向 ONT-02 提供 C1 类型、返回参数、路由约定和异常样本，向 03 交待办过滤接口。

- [ ] **完成判据**　关闭新入口后旧页可用，重新启用不重复注册菜单，未新增第二套对象表。

## 4. 最小验收矩阵

下表是复验与补测清单。保留原节点，新增 X 项可直接扩展等价测试。状态按本批实测更新。

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| ONT-01.C01 | 全量看主附域和全部 | 总数 6，供应商跨两域仅一个 code | 待复验 |
| ONT-01.C02 | 仅授权订单、明细后搜索供应商 | 目录 2，搜索和联想无供应商 | 待复验 |
| ONT-01.C03 | 孤立类、空主类 | 异常对象待完善，孤立类只进治理清单 | 待复验 |
| ONT-01.C04 | 无权直达并复核响应体 | 拒绝且无受限元数据 | 待复验 |
| ONT-01.C05 | 列表第 2 页进入详情再返回 | 过滤、页码、焦点和滚动恢复 | 待复验 |
| ONT-01.C06 | 连续查询使首请求晚到，关闭入口 | 只见末次结果，旧入口正常 | 待复验 |
| ONT-01.C07 | 同页分别装载 10 和 30 个对象 | 摘要 HTTP 和 SQL 均无逐卡递增 | 待复验 |
| ONT-01.C08 | 摘要超时后重试 | 不显示假零，不重建全页对象 | 待复验 |
| ONT-01.X01 | 无权账号请求目录、统计和直链 | 列表无受限对象，联想及总数不泄露 | 待验证 |
| ONT-01.X02 | 变更身份期间首个请求迟到 | 旧响应不能覆盖当前用户视图 | 待验证 |

## 5. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为独立可销毁的专用 PG，夹具可能清表。隔离对象前缀、向量集合与图测试库，同库串行。无隔离环境仅做静态及不依赖共享环境的单测。不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收。以下为 Bash 命令，从仓库根目录运行。旧路径若已移动则替换为同一测试的实际位置，新增节点优先放现有合适套件。不得用空集、收集成功或模拟结果替代真实验收。

下方文件名为新增测试建议路径，优先扩展已有等价节点并替换命令，不能提前宣称文件已存在。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_ont_01_acceptance.py)
  for suite in "${suites[@]}"; do test -f "$suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

前端按已有锁文件安装依赖后复验，测试路径以实际新增文件及 Playwright 配置为准。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/ont_01.test.tsx
  npm run build
  npm run test:e2e -- e2e/ont_01.spec.ts
)
```

上列命令只覆盖起始回归。将本批新增场景逐项映射到 pytest 或前端节点，另跑新增测试和实际依赖演练；仓库根目录执行 `git diff --check`。记录命令、退出码、通过/失败/跳过、覆盖率、环境别名与原始证据相对路径。遵循仓库 TDD 和覆盖率要求，不降低原有 80% 门槛。关键用例失败、依赖缺失、越权或不可恢复则阻止对应放行。

**专项交付**　catalog-parity.csv、C1.md、UI 截图和脱敏请求计数。前端、API、旧页面回归分别记录。

## 6. 回退、归档与交接

**回退**　关闭目录开关，恢复原菜单路由及缓存，保留旧 API 和权限约束；核对数据未重复或被重写。

沿用同主题 Harness 目录；无对应记录时新建 `Harness/changes/<日期>-ont-01-batch1/`。仅存去敏样本、计数和相对路径，不写凭据或生产正文。

| 文件 | 必须记录 |
|---|---|
| baseline.md | SHA、工作区、原实现位置、复用依据、失败复现 |
| design.md | 唯一改动归属、接口、兼容性、迁移或无需迁移说明 |
| tasks.md | 逐项 T 编号、已复用、仅补测、新增开发、阻塞或后置、证据链接 |
| verification.md | 每个验收编号对应节点、输入与输出、运行结果、未测原因和复跑命令 |
| rollback.md | 恢复前后核对、耗时及遗留风险 |
| summary.md | 本批是否可交接、整包是否可关闭、尚缺的环境或批准、接收方 |

向用户报告实际改动文件、未重写的现有能力、测试结果和未解除阻塞。只做授权范围内的开发与验证，不自行修改远端规则、回填生产、发版、推送或合并。单包通过不能替代 G1、G2 或生产批准。
