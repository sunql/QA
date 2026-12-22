# ONT-08｜AI 辅助本体建模 · P1

QA-System · V1.5 ｜ C 线 · 知识与本体 ｜ W9–10 ｜ 待执行  
编制日 2026-12-20 ｜ [主线快照 58b3d15c](https://github.com/sunql/QA/commit/58b3d15c2744fbc3330179ffb97a81af02d67098)

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 ONT-08，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 候选审核、提取和模型计量 |
| 立即开始 | 先准备授权元数据和原文真值 |
| 真实联调所需 | INT-02 采纳，ONT-07 可视审阅，ONT-09 批量契约 |
| 交接方向 | 规则候选交 RULE-01，质量反馈交 GOV-01 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以下为起查入口，非强制改动清单。确认实际 HEAD、同主题 PR 和已有 Harness 证据。#269 采购整改、#270 应用管理在编制时尚未合并；若已合并则改用实际 merge SHA。仅分支路径不得假设已在主线，优先续原 PR 或核对替代提交。

- main · [backend/app/services/document_relation_extraction_service.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/document_relation_extraction_service.py)
- main · [backend/app/services/embedding_service.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/embedding_service.py)
- main · [backend/app/services/knowledge/relation_access.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/knowledge/relation_access.py)
- main · [backend/app/services/knowledge/relation_keys.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/services/knowledge/relation_keys.py)
- main · [frontend/src/pages/OntologyDiscoveryPage.tsx](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/frontend/src/pages/OntologyDiscoveryPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'OntologyDiscoveryPage|document_relation_extraction_service|relation_access|relation_keys|embedding_service|ont_08|ONT-08' | head -100
```

### V1.5 原计划约束

**复用与依赖**　复用 OntologyDiscoveryPage、候选审核、文档关系审查、元数据服务和模型网关。候选提取可提前做，正式采纳接 INT-02，批量与可视化审阅分别消费 ONT-09、ONT-07 的契约。

**建设顺序**　按授权选表和文档，推荐对象、属性、主外键关系、术语和别名、指标与文档关联、业务说明及规则候选。每条显示来源、理由、冲突和相似对象。可逐条接受、修改、合并、驳回。重复提取保留拒绝历史，规则候选交 RULE-01 审阅，禁止直接发布或执行生成脚本。

**验收与交付**　固定一套采购表与制度真值，输出各类推荐数、正确数、遗漏、人工采纳率与耗时。无来源不得自动采纳，撤权后不可查看受限依据。重复运行不制造同版重复候选，人工接受只生成草稿，模型失败可重试。交付候选前后对照、误判清单与审批审计。首轮用于建立效果基线，不虚设准确率。

## 3. 分步实施清单

### ONT-08.T01　建立差异表

- [ ] 对照 候选审核、提取和模型计量，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### ONT-08.T02　按授权选表、列与文档片段并记录版本

- [ ] 按授权选表、列与文档片段并记录版本。先固定“混入受限表与过期文档”的输入与断言，再补缺口。
- [ ] 完成条件为不发送无权内容，不泄露名称和数量。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-08.T03　通过现有网关输出结构化候选和依据

- [ ] 通过现有网关输出结构化候选和依据。先固定“缺来源、字段越界、模型返回脚本”的输入与断言，再补缺口。
- [ ] 完成条件为标无效，不执行、不采纳，保留计量。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-08.T04　推荐属性、关系、术语与指标关联并识别相似项

- [ ] 推荐属性、关系、术语与指标关联并识别相似项。先固定“同表同文档重复运行两次”的输入与断言，再补缺口。
- [ ] 完成条件为不产生重复候选，历史拒绝可查。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-08.T05　提供逐项编辑、合并、驳回及批量采纳

- [ ] 提供逐项编辑、合并、驳回及批量采纳。先固定“接受对象与规则候选并查看当前版”的输入与断言，再补缺口。
- [ ] 完成条件为对象只入草稿，规则转审阅，运行版本未变。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-08.T06　重验来源权限和修订

- [ ] 重验来源权限和修订，处理超时及重试。先固定“生成后撤权、模型超时后重试”的输入与断言，再补缺口。
- [ ] 完成条件为不可见失权原文，不重复入库或漏计调用。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-08.T07　跨模块联验

- [ ] 与人工真值逐类比对。验证列出正确、漏项、误判、采纳分母与耗时，不以样例代替正式准确率。提供可复查的输入、原始结果与证据路径。规则候选交 RULE-01，质量反馈交 GOV-01。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### ONT-08.T08　恢复和交付

- [ ] 停生成任务并保留人工决定，未发布候选可按批作废。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| ONT-08.C01 | T02 | 混入受限表与过期文档 | 不发送无权内容，不泄露名称和数量 | 待验证 |
| ONT-08.C02 | T03 | 缺来源、字段越界、模型返回脚本 | 标无效，不执行、不采纳，保留计量 | 待验证 |
| ONT-08.C03 | T04 | 同表同文档重复运行两次 | 不产生重复候选，历史拒绝可查 | 待验证 |
| ONT-08.C04 | T05 | 接受对象与规则候选并查看当前版 | 对象只入草稿，规则转审阅，运行版本未变 | 待验证 |
| ONT-08.C05 | T06 | 生成后撤权、模型超时后重试 | 不可见失权原文，不重复入库或漏计调用 | 待验证 |
| ONT-08.C06 | T07 | 与人工真值逐类比对 | 列出正确、漏项、误判、采纳分母与耗时，不以样例代替正式准确率 | 待验证 |
| ONT-08.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| ONT-08.C08 | T08 | 停生成任务并保留人工决定，未发布候选可按批作废 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。分支测试未合入先记待验，组合后补跑。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/unit/test_v14_d04_usage_gap.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/unit/test_v14_d04_usage_gap.py)
- main · [backend/app/tests/unit/test_v14_p105_relation_fusion.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/unit/test_v14_p105_relation_fusion.py)
- main · [backend/app/tests/unit/test_v14_p105_security.py](https://github.com/sunql/QA/blob/58b3d15c2744fbc3330179ffb97a81af02d67098/backend/app/tests/unit/test_v14_p105_security.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_v14_d04_usage_gap.py app/tests/unit/test_v14_p105_relation_fusion.py app/tests/unit/test_v14_p105_security.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_ont_08*.py; do suites+=("$f"); done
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
  npm run test -- src/pages/__tests__/v15_ont_08.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_ont_08.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-ont-08/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　停生成任务并保留人工决定，未发布候选可按批作废。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　规则候选交 RULE-01，质量反馈交 GOV-01。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
