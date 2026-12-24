# D07 · P0-09 跨线联合验收 G1

QA-System ｜ Harness V1.3 ｜ 本体与模型权限 ｜ W1 建表，W3–5 汇总 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　沿用 J01–08、复制可见性与事务修复、PDF 交付前复核。只修可复现的跨模块缺口。

**依赖与分工**　先发节点给 B03，再收 D01–06、A03、B01 与 B03 结果。A05 可先离线联测，不依赖生产放行。

## 2. 源码与现有测试定位

- [backend/app/services/session_fork_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/session_fork_service.py)
- [backend/app/api/v1/session.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/session.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/history_visibility.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'forkSessionCopy|HistoryVisibility|J01-J08|pdf-recheck' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-09|P009'
```

## 3. 本轮执行清单

- [ ] **D07.01**　对下表 J01–08 和 X 项逐条绑定测试节点、角色、前后状态及证据。J03 验证单步与多步分别收窄行列，旧聚合不得复用。

- [ ] **D07.02**　模拟复制归属登记失败和 PDF 已生成未交付时撤权，验证无孤立副本、无旧字节。独立复核历史消息、直接下载、复制后续问。

- [ ] **D07.03**　复核 J07 显式正文授权和 J08 旧依赖决策，待决必须列责任和限制；调度身份、资产歧义、凭据轮换和多副本灰度逐项记录依据，不执行生产操作。

- [ ] **D07.04**　先将冻结节点清单交 B03，收同版三轮、门禁裁决及恢复数据。分别给出代码、场景、生产三项结论；任一硬条件缺证即不放行并注明复跑条件。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-09.J01 | 同一数据源的两个 Owner 有同名表，初始均授权，之后只保留其一 | 新查询和历史交付均按完整资产键判断 | 复验 |
| P0-09.J02 | 同一会话两条回答分别依赖不同表，只撤销其中一张 | 页面、PDF、引用、续问上下文一致，保留仍有权的内容 | 复验 |
| P0-09.J03 | 表访问仍在，采购员范围缩小或金额列改为不可见 | 旧汇总、图表和附件不得继续展示受限值 | 复验 |
| P0-09.J04 | 撤销制度文档访问，结构化数据权限保留 | 数字可按权限展示，失权条款、摘录和引用不可见，结论标明依据不足 | 复验 |
| P0-09.J05 | 在导出生成与交付间撤权，或权威库不可用 | 不交付文件，明确区分无权与服务异常 | 复验 |
| P0-09.J06 | 普通用户读取、复制、续问、修改和删除公共示例 | 原副本不变，个人副本独立，未授权用户不能访问原件 | 复验 |
| P0-09.J07 | 无主、混合归属、管理员和经授权治理人员分别访问 | 默认隔离，授权例外可审计，未授权不返回正文 | 复验 |
| P0-09.J08 | 旧消息缺少资产依赖，或策略发生变化后恢复授权 | 不确定结果先隔离，恢复后按最新策略重新判定，不复用旧允许缓存 | 复验 |
| P0-09.X01 | 复制登记故障注入与并发 | 无孤立副本，合法并发各自归属正确 | 复验 |
| P0-09.X02 | 构建 PDF 后暂停，撤权再继续 | 无字节交付；权威服务不可用时受控失败 | 复验 |
| P0-09.X03 | 副本生成后再撤权 | 副本仍能按原依赖复核，不泄露图表或旧摘要 | 复验 |
| P0-09.V13-01 | 每一条 J 项均有真实证据或明确阻塞原因 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-09.V13-02 | 越权或恢复失败禁止放行，CI 总结不能覆盖独立检查失败 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p0_09_t01_asset_key_gate.py app/tests/integration/test_p0_09_t02_visible_history.py app/tests/integration/test_p0_09_t03_public_example.py app/tests/integration/test_p103_dependency_contract.py app/tests/integration/test_p0_09_batch1_recheck.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　J01-J08.csv、g1-checklist.md、prod-pending.csv → B03/A05/发布负责人

**回退演练**　停止扩大灰度，恢复上一已验版本，保留原权限限制及审计。

在 Harness/changes/<日期>-v13-d07-p0-09/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
