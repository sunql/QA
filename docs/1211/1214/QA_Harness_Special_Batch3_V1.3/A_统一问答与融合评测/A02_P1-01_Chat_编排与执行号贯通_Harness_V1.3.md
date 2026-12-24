# A02 · P1-01 Chat 编排与执行号贯通

QA-System ｜ Harness V1.3 ｜ 统一问答与融合评测 ｜ W1–5 ｜ 第三批

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　复用 9f2ae687 的同步、流式、多轮、取消、重试基线与 ChatResponse、done.executionId。#221 已有 Agent 编排实现，待合并。

**依赖与分工**　W1 先接直调和守卫。A01 提供检索适配，D04 提供受控路由。W4 先由 A05 冻结旧版和测试候选，W5 切换须 G1/G2 通过。

## 2. 源码与现有测试定位

- [backend/app/api/v1/chat.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/chat.py)
- [backend/app/domain/schemas.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/domain/schemas.py)
- [backend/app/services/chat_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/chat_service.py)
- [docs/1211/1214/P1-01/chat-event-baseline.json](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/docs/1211/1214/P1-01/chat-event-baseline.json)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'executionId|AgentRunCreated|AgentRunRead|multi_step_persist_hooks|buildDocumentContext' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P1-01|P101'
```

## 3. 本轮执行清单

- [ ] **A02.01**　R1 对照 docs/1211/1214/P1-01/chat-event-baseline.json，跑旧事件守卫。先核 #221，若未合并只做独立适配及契约测试，禁止复制分支代码。

- [ ] **A02.02**　R2 沿 L4 将外层执行号传给 Runtime 直调及 API；无父上下文的独立问答只生成一次。编排运行使用 run.id，关联上级与 stepId，存量未知不伪造。

- [ ] **A02.03**　抽取统一执行上下文，携带主体、权限版本、会话、取消信号和证据收集器。将计划、执行、回答分步交给共享逻辑，保留同步与流式适配器，采购特有规则移到场景适配。

- [ ] **A02.04**　接 A01 的两阶段取证和 A03 证据落库。重试幂等键区分逻辑请求与尝试，取消后停止模型和工具，不追加成功事件；实际调用逐次计量。

- [ ] **A02.05**　R3 用相同快照回放旧事件和新候选，屏蔽随机时间但保留顺序、引用、错误和持久化次数。旁路禁止二次写业务。

- [ ] **A02.06**　R4 提交按入口分流、差异和切回演练。先 Chat 同步与流式，再 Agent，最后 API；未批准仅测试环境演练。

### 固定采购样例

以样本12月14日为统计日，交期早于当日、未关闭且净未收大于零。A组织只计 D1、D6，共2行60件，D4 单列。D5 不得进入 A 的答案、引用或统计。另配两版已授权合同与送货表，页码由真值提供，不虚构。

| 编号 | 组织、订单行、供应商 | 交期 | 订量与收货（件） | 结果 |
|---|---|---|---|---|
| D1 | A PO01-10 甲 | 12-13 | 100 收 40+30 | 逾期 30 |
| D2 | A PO01-20 甲 | 12-14 | 50 收 10 | 今日不逾期 |
| D3 | A PO02-10 乙 | 12-12 | 60 收 60 | 结清 |
| D4 | A PO03-10 乙 | 空 | 20 收 0 | 单列异常 |
| D5 | B PO01-10 甲 | 12-12 | 100 收 20 | 逾期 80，A 不可见 |
| D6 | A PO04-10 乙 | 12-11 | 80 收 60 冲销 10 | 逾期 30 |
| D7 | A PO05-10 乙 | 12-10 | 20 收 0 | 已关闭排除 |

四模式按答案增强、计划增强的顺序编码，00 均关、10 仅答案、01 仅计划、11 均开。保持角色、快照与模型一致，记录实际生效开关。每版本每题每模式仅一条主记录，attempt 单列。旧版单独运行，00 不替代旧版。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P1-01.V13-01 | 同步、流式、Agent、直调 API 各自对外执行号与其持久化记录一致 | 记录输入、期望及实测差异 | 本轮取证 |
| P1-01.V13-02 | 断流取消无后续工具调用，重复请求无重复消息与业务写入 | 记录输入、期望及实测差异 | 本轮取证 |
| P1-01.V13-03 | 依赖变更后续问重新核权，旧客户端可以忽略新增字段 | 记录输入、期望及实测差异 | 本轮取证 |
| P1-01.V13-04 | 开关关闭回到旧事件顺序，保留计量和权限检查 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p101_chat_event_baseline.py app/tests/integration/test_p103_dependency_contract.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　event-contract.md、shadow-diff.jsonl、persist-count.csv → A03/A05，后续 P1-04/06

**回退演练**　按入口切旧适配器，保留已写执行号和审计，核对重试幂等。

在 Harness/changes/<日期>-v13-a02-p1-01/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
