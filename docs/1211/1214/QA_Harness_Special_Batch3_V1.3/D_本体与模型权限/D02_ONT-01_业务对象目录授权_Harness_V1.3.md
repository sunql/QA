# D02 · ONT-01 业务对象目录授权

QA-System ｜ Harness V1.3 ｜ 本体与模型权限 ｜ W1–2 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　复用业务对象卡片、列表、摘要与返回定位。区分类定义和业务对象数据。

**依赖与分工**　复用 D01 三份夹具；D03 负责类页，此包只改业务对象读路径。

## 2. 源码与现有测试定位

- [frontend/src/App.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/App.tsx)
- [frontend/src/pages/BusinessObjectPage.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/pages/BusinessObjectPage.tsx)
- [frontend/src/pages/DataDomainPage.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/pages/DataDomainPage.tsx)
- [backend/app/api/v1/business_object.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/business_object.py)
- [backend/app/services/business_object_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/business_object_service.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'deriveObjectScope|business_object_service|BusinessObjectPage|scope-fixtures' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'ONT-01|ONT01'
```

## 3. 本轮执行清单

- [ ] **D02.01**　沿 list、search、count、summary、详情直达追踪用户与资产，先测部分授权翻页出现隐形对象的风险。

- [ ] **D02.02**　后端在统计、搜索、排序及分页之前应用可见 code 集，主附域重复去重。空交集返回空，未绑定对象沿维护策略。

- [ ] **D02.03**　直接访问详情、字段、摘要和关联导航均复核同一范围，缓存按身份与权限版本隔离；权限失败不得回退全量，摘要超时可保留已授权基础项。

- [ ] **D02.04**　复跑 C02/C04/C08、快速切换身份、深链返回与搜索计数。比较相同筛选条件下列表与卡片并集。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| ONT-01.C01 | 全量看主附域和全部 | 总数 6，供应商跨两域仅一个 code | 复验 |
| ONT-01.C02 | 仅授权订单、明细后搜索供应商 | 目录 2，搜索和联想无供应商 | 复验 |
| ONT-01.C03 | 孤立类、空主类 | 异常对象待完善，孤立类只进治理清单 | 复验 |
| ONT-01.C04 | 无权直达并复核响应体 | 拒绝且无受限元数据 | 复验 |
| ONT-01.C05 | 列表第 2 页进入详情再返回 | 过滤、页码、焦点和滚动恢复 | 复验 |
| ONT-01.C06 | 连续查询使首请求晚到，关闭入口 | 只见末次结果，旧入口正常 | 复验 |
| ONT-01.C07 | 同页分别装载 10 和 30 个对象 | 摘要 HTTP 和 SQL 均无逐卡递增 | 复验 |
| ONT-01.C08 | 摘要超时后重试 | 不显示假零，不重建全页对象 | 复验 |
| ONT-01.X01 | 无权账号请求目录、统计和直链 | 列表无受限对象，联想及总数不泄露 | 复验 |
| ONT-01.X02 | 变更身份期间首个请求迟到 | 旧响应不能覆盖当前用户视图 | 复验 |
| ONT-01.V13-01 | 6/2/0 三组在列表、卡片和计数一致，越权直达不返回名称或字段 | 记录输入、期望及实测差异 | 本轮取证 |
| ONT-01.V13-02 | 撤权后刷新与缓存命中均无旧记录，摘要超时无越权 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_ont_01_acceptance.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
( set -e; cd frontend; npm run test -- src/pages/__tests__/ont_01.test.tsx src/tests/BusinessObjectPage.test.tsx; npm run build )
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　directory-matrix.csv、三角色脱敏响应及界面截图 → D03/D07

**回退演练**　停用受影响新入口，保留服务端范围校验，禁止恢复未过滤列表。

在 Harness/changes/<日期>-v13-d02-ont-01/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
