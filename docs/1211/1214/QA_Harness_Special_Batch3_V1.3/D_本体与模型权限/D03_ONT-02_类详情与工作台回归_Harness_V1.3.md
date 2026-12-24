# D03 · ONT-02 类详情与工作台回归

QA-System ｜ Harness V1.3 ｜ 本体与模型权限 ｜ W1–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　f46761a1 已有双维度卡片、维护、0216责任字段和分页。#219 已实现详情抽屉及深链，先取其状态和差异。

**依赖与分工**　D02 管业务对象。治理负责人决策共享读字段；未决按主干限制验证，PR 未合并只补独立回归，禁止复制抽屉。

## 2. 源码与现有测试定位

- [frontend/src/pages/OntologyPage.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/pages/OntologyPage.tsx)
- [frontend/src/pages/OntologyPropertyAdminPage.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/pages/OntologyPropertyAdminPage.tsx)
- [frontend/src/pages/BusinessObjectPage.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/pages/BusinessObjectPage.tsx)
- [frontend/src/components/ontology/PropertyTab.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/components/ontology/PropertyTab.tsx)
- [backend/app/api/v1/ontology.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/ontology.py)
- [backend/app/services/ontology_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/ontology_service.py)
- [backend/app/services/business_object_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/business_object_service.py)
- [frontend/src/components/ontology/ClassTab.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/components/ontology/ClassTab.tsx)
- [frontend/src/components/ontology/ClassCardGrid.tsx](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/frontend/src/components/ontology/ClassCardGrid.tsx)
- [backend/app/services/ontology_class_grouping_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/ontology_class_grouping_service.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'ClassTab|ClassCardGrid|buildGrouping|classId|responsibleDepartment' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'ONT-02|ONT02'
```

## 3. 本轮执行清单

- [ ] **D03.01**　核 #219 是否已合并，比较共享读与按部门读，列源表、字段、责任信息的页面、接口和批准依据。未确认不得扩大范围，不能用前端隐藏代替后端限制。

- [ ] **D03.02**　验证卡片标题、键盘和 classId 可打开详情，属性主外键正确；刷新、关闭、非法链接及切换还原筛选。分组失败不得显示未核权记录。

- [ ] **D03.03**　复测类型3+2、采购部4+缺部门1，待维护3。补到货通知负责人后张敏组3、待维护2，仅看待维护立即更新。检查同名异人、只缺部门、跨12张和保存失败。

- [ ] **D03.04**　更新责任字段不得改 object_owner，普通只读用户不能写。复测工作台范围、冲突保留、旧入口与浏览器返回。U1/U5 留 P1-04，草稿审批留 ONT-03。

### 类卡片回归夹具

| 类 | 对象类型 | 责任部门 | 责任人 | 预期提示 |
|---|---|---|---|---|
| 采购订单 | 交易对象 | 采购部 | 张敏 | 无 |
| 采购订单行 | 交易对象 | 采购部 | 张敏 | 无 |
| 到货通知 | 交易对象 | 采购部 | 未填 | 请维护责任人 |
| 供应商 | 未填 | 采购部 | 李华 | 请维护对象类型 |
| 合同附件 | 未填 | 未填 | 未填 | 请维护对象类型、责任部门及责任人 |

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| ONT-02.C01 | 订单头切明细再切供应商 | 只显示目标类字段 | 复验 |
| ONT-02.C02 | 前一对象请求最后才完成 | 不能覆盖新对象 | 复验 |
| ONT-02.C03 | 旧页和抽屉查看同一字段 | 标识、单位、值域一致 | 复验 |
| ONT-02.C04 | 共享字段与直写生效场景 | 展示影响，缺少隔离时受控禁写 | 复验 |
| ONT-02.C05 | 两个账号同版本同时提交 | 冲突保留后提交者输入，无覆盖 | 复验 |
| ONT-02.C06 | 未保存切换，取消后键盘关抽屉 | 内容保留，焦点返回 | 复验 |
| ONT-02.C07 | 空绑定及未验证关系 | 拒绝查询、发布或非法 Join | 复验 |
| ONT-02.C08 | 切回原五页签并恢复失效类 | 旧功能可用，原权限不变 | 复验 |
| ONT-02.X01 | 直接访问未授权对象与空主类 | 未授权拒绝，空主类不回退全局数据 | 复验 |
| ONT-02.X02 | 保存草稿后查询当前生效版本 | 线上结果不变，隔离不成立时服务端限制新写入口 | 复验 |
| ONT-02.V13-01 | 共享读或收窄读均须有批准范围，详情、属性、列表、搜索计数一致 | 记录输入、期望及实测差异 | 本轮取证 |
| ONT-02.V13-02 | 抽屉关闭后无陈旧 classId，断网及保存失败保留原状态 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_ont_02_acceptance.py app/tests/integration/test_ontology_class_grouping.py app/tests/integration/test_ontology_class_grouping_acceptance.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
( set -e; cd frontend; npm run test -- src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx src/tests/OntologyPage.test.tsx; npm run build )
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　read-policy.md、card-check.csv、补录前后脱敏截图 → D07

**回退演练**　关闭新详情入口回列表，保留责任字段和服务端权限。

在 Harness/changes/<日期>-v13-d03-ont-02/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
