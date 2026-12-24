# A01 · P1-02 统一知识检索接入

QA-System ｜ Harness V1.3 ｜ 统一问答与融合评测 ｜ W1–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　复用 UnifiedRetrievalService.retrieve、预算、秩融合和授权交集。原编排单测不等于入口已接通。

**依赖与分工**　先交 A02 输入与错误契约，真实联测等 B01 有效版本、D01 授权、D04 路由。与 A02 分次合入，A02 独占 chat_service.py。

## 2. 源码与现有测试定位

- [backend/app/services/knowledge/facade.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/knowledge/facade.py)
- [backend/app/services/knowledge/document_search.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/knowledge/document_search.py)
- [backend/app/services/chat_document_context.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/chat_document_context.py)
- [backend/app/api/v1/knowledge_facade.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/knowledge_facade.py)
- [backend/app/services/knowledge/unified_retrieval.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/knowledge/unified_retrieval.py)
- [backend/app/services/agent_tools_procurement.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/agent_tools_procurement.py)
- [backend/app/api/v1/procurement_knowledge_documents.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/procurement_knowledge_documents.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'UnifiedRetrievalService|buildDocumentContext|searchProcurementDocuments|ENABLE_KNOWLEDGE_FACADE' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P1-02|P102'
```

## 3. 本轮执行清单

- [ ] **A01.01**　读取 Harness/changes/2026-12-15-p1-02-batch2/entry-map.csv，核真实调用。给第四条才相关的文档、旧版高分命中和空授权各写一个入口级失败用例。

- [ ] **A01.02**　在 chat_document_context.py 适配 UnifiedRequest，分别传答案与 forSql 开关、身份、时间、对象键、文档类型和预算。保留关闭行为，旁路不改变旧响应，chat_usage.py 使用实际证据，禁止为了统计再查一次。

- [ ] **A01.03**　替换 agent_tools_procurement.py 中合规、制度和合同三路的直接调用。保留合同类型限制与各自上限，缺主体不得搜索。procurement_knowledge_documents.py 保留原 404 开关和参数约束。

- [ ] **A01.04**　区分超时、零命中、预算耗尽与拒绝。重复候选无进展时停止。文档片段和本体语义结果各自保留版本与来源，多路命中同证据合并。

- [ ] **A01.05**　以相同用户、版本和时点对照三入口，记录扩召前后排名、延迟与真实命中。采用入口级旁路或白名单，禁止全局打开。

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
| P1-02.C01 | 前三条不匹配第四条相关 | 扩召后正确入选 | 复验 |
| P1-02.C02 | 旧版更相似或已过期 | 不得进入授权结果 | 复验 |
| P1-02.C03 | 跨组织和不明密级 | 不可见，提示不泄露对象 | 复验 |
| P1-02.C04 | 向量超时与无命中 | 内部分路状态不同 | 复验 |
| P1-02.C05 | 关键词与向量重复 | 同版本同片段只保留一次 | 复验 |
| P1-02.C06 | 冲突条款与预算不足 | 冲突保留，明确返回局限 | 复验 |
| P1-02.C07 | 同一主体经三个入口并在中途撤权 | 交付前重新核权，结果一致 | 复验 |
| P1-02.X01 | 向量分页反复返回相同候选 | 无进展停止并标明不完整 | 复验 |
| P1-02.X02 | 传入未经授权的对象键 | 交集为空不得退回无约束全库查询 | 复验 |
| P1-02.X03 | 权限服务在重排前失败 | 受限片段不送模型或外部重排 | 复验 |
| P1-02.V13-01 | 只命中第4条时扩召可达，真实 Recall@10≥90%，@5≥95%为优化目标 | 记录输入、期望及实测差异 | 本轮取证 |
| P1-02.V13-02 | 撤权后候选、模型输入和最终响应均无受限文本，三入口不扩大授权 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_knowledge_document_search.py app/tests/unit/test_chat_document_context.py app/tests/unit/test_knowledge_unified_service.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　entry-map.csv、recall.jsonl、route-diff.csv → A02/A03/A05

**回退演练**　逐入口关闭新适配，复验旧路径同一主体及权限。

在 Harness/changes/<日期>-v13-a01-p1-02/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
