# ONT-08 · AI 辅助本体建模（V1.5.1 C 线）

- **任务书**：`docs/1220/QA_Harness_V1.5.1/C_知识与本体/ONT-08_AI辅助本体建模.md`
- **分支**：`feat/v15-ont08`　**基线**：`origin/main` = `05bd638d`
- **开关**：`ENABLE_ONTOLOGY_MODELING`（**默认关**）
- **迁移**：**0230**（`revision="0230"` / `down_revision="0229"`）⇒ 链 `0230 → 0229 → 0228 → 0227 → 0226`，单 head
- **状态**：代码 + 测试 + 六件套齐备；**未 push / 未开 PR / 未合并 / 未部署**；**未代签 G1–G5**

## 一句话

按授权选表与文档，让模型推荐**对象 / 属性 / 主外键关系 / 术语与别名 / 指标与文档关联 / 业务说明 / 规则候选**；每条候选带**来源 · 理由 · 冲突 · 相似对象**；人工可逐条**接受 / 修改 / 合并 / 驳回**；**接受只生成草稿**（接 INT-02 单一草稿写入口），**不直接发布、不执行生成脚本**。

## 交付

### 域模型与迁移（0230）

| 表 | 说明 |
|---|---|
| `modeling_run` | 一次提取运行（按授权范围 + 源） |
| `modeling_candidate` | 一条候选（`scope_key` + `candidate_type` + `target_key` + payload + 理由 + 来源 + 冲突 + 相似对象 + 状态） |
| `modeling_candidate_event` | 候选的每次处置留痕（**保留拒绝历史**） |

- 唯一约束 `uq_modeling_candidate_scope_type_target` ⇒ **重复运行不制造同版重复候选**；
- CHECK：`ck_modeling_run_status` / `ck_modeling_candidate_status` / `ck_modeling_candidate_type` / `ck_modeling_candidate_event_action`；
- **ORM ⇄ 迁移逐字对称**（`test_orm_check_constraints.py` 4 passed 验证）。

### 服务层（`backend/app/services/ontology_modeling/`，7 模块 2644 行）

| 模块 | 行 | 职责 |
|---|---|---|
| `modeling_service.py` | 566 | 提取主流程、候选落库、重复抑制 |
| `modeling_prompt.py` | 530 | **提示契约**：payload 白名单 + targetKey 写法（⇒ 真实模型不再全判越界） |
| `modeling_review.py` | 496 | 逐条处置（接受 / 修改 / 合并 / 驳回）+ 留痕 |
| `modeling_scope.py` | 391 | 授权范围（选表 / 选文档） |
| `modeling_redaction.py` | 230 | 脱敏（只存必要标识，不复制受限原文） |
| `modeling_evaluation.py` | 211 | 效果基线（推荐 / 正确 / 遗漏 / 误判 / 采纳率 / 耗时，**全部可复算**） |
| `modeling_truth.py` | 84 | **采购三表真值集**（`proc-truth-v1`；含逐条 note，**模型不得改写本清单**） |

### API（`backend/app/api/v1/ontology_modeling.py`）

`POST /runs` · `GET /runs` · `GET /runs/{id}` · `GET /candidates` · `GET /candidates/{id}` ·
`GET /candidates/{id}/events` · `POST /candidates/{id}/accept|modify|merge|reject` · `GET /baseline`

### 前端

OntologyDiscoveryPage 扩展：候选溯源（来源 / 理由 / 冲突 / 相似对象）+ 逐条处置 + 效果基线展示。

**2026-12-26 界面中文化（前端-only，无后端改动 / 无迁移）**（用户实测「英文太多，一般用户看不懂」⇒ 界面优化 + 使用说明书）：

| 项 | 内容 |
|---|---|
| 枚举中文化 | 候选类型 / 候选状态 / 运行状态 / 处置动作 / 来源类别 / 目标键前缀 **全部走 i18n**（zh-CN + en-US 同步加键）；**未知值回退原值**（不显示 undefined） |
| 标识符旁注 | 目标键 / 相似对象 **保留原键**（可反查）+ **中文解释在前**（`class:PurOrder` ⇒「本体类 PurOrder」；`relation:A#B#C` ⇒「关系 A → C」） |
| 内部键不示人 | 适用范围下拉 ⇒「#3 · 2 张表 · 1 个文档 · 已完成」（表/文档数取自运行记录；**`scope-xxx` 不再显示**） |
| 每列可解释 | 八列表头各带「这一列是什么」提示（antd Tooltip + 问号图标） |
| 每个动作有代价 | 接受 / 修改 / 合并 / 驳回 各带一句「这一步会做什么」（悬停 + 弹窗内各一处） |
| 页面可导 | 顶部说明块：这页是干什么的 + **三步工作流**（发起提取 → 逐条处置 → 草稿去画布发布）+「处置只生成草稿，不改生效本体」 |
| 输入有归属 | 适用范围 / 发现源 / 指定表 / 备注 / 载荷补丁 / 并入目标键 各标「归哪一块管」 |
| 错误可操作 | 后端错误码**原样保留** + **追加中文「你该怎么办」**（未知错误不编造原因） |
| 使用说明书 | `Harness/changes/2026-12-23-v15-batch-handover/AI-MODELING-MANUAL.md`（面向非专家，含中英对照表 + 术语小词典 + 常见问题） |

> 测试：新增 `frontend/src/tests/ontologyModelingLabels.test.tsx`（36 例）⇒ 全量 `vitest --coverage` 退出码 0、349 文件 / 3424 例全绿、全局 functions 81.74%。
>
> 收尾（评审项）：全部端点带 `silentErrors`（同一次失败不再弹两条 toast）；载荷形状不对（非数组）退化成空列表不白屏；面板按自解释拆出 `modelingCandidateDetail` / `modelingActionModal` / `modelingStartModal` / `modelingFieldLabel`（`ModelingPanel` 390 行 ⇒ 约 300 行、逻辑函数均 < 50 行）。

## 关键不变量

| 不变量 | 实现位置 |
|---|---|
| **无来源不得自动采纳** | 候选须带 `sourceRefs`；缺来源不进可采纳集合 |
| **人工接受只生成草稿** | 接 INT-02 单一草稿写入口（`draft_change_service` / `draft_manifest` 增补） |
| **重复运行不制造同版重复候选** | `(scope_key, candidate_type, target_key)` 唯一约束 |
| **保留拒绝历史** | `modeling_candidate_event` 逐次留痕 |
| **规则候选交 RULE-01 审阅** | 不在本包发布规则 |
| **只存必要标识** | `modeling_redaction` 脱敏；**不复制受限原文** |

## 效果基线（首轮建立基线，**不虚设准确率**）

- 真值版本 `proc-truth-v1`（采购三表 T_PO / T_PO_ITEM / T_SUPPLIER；对象 / 属性 / 术语三类候选）；
- 端点 `GET /baseline` 返回：推荐数 / 正确数 / 遗漏数 / 误判数 / 已决数 / 采纳数 / 采纳率 / 耗时；
- 全部数字**可复算**：`totalCorrect = len(truthKeys & candidateKeys)`、`totalMissed = len(truthKeys - candidateKeys)`、`totalFalsePositive = len(candidateKeys - truthKeys)`。

## 测试证据

| 范围 | 退出码 | 结果 |
|---|---|---|
| 本包 unit `test_v15_ont08_modeling.py` | 0 | **14 passed** |
| 本包 integration `test_v15_ont08_modeling.py` | 0 | **16 passed**（含效果基线用例） |
| 两态表 + ORM CHECK 对称 | 0 | **49 passed**（合并跑） |

> **主控复核修正**：效果基线用例原用候选键 `class:PurOrder` / `class:PurOrderItem`，
> 而**真值集**（权威）用 `class:PurchaseOrder` / `class:PurchaseOrderItem`
> （其注释明确「类名取英文惯用写法」且「模型不得改写本清单」）⇒ 交集为空、`totalCorrect = 0`。
> ⇒ 已把测试候选键对齐真值集（**不改真值**）⇒ 16 passed。

## 迁移演练（`tools/migration_drill.sh`，隔离库 `qa_metadata_test_v153d_drill`，7 步全绿）

1. 单 head 校验 ⇒ `0230 (head)`；
2. 空库先升 head（RULE-01 踩过：直接 downgrade 报非法目标）；
3. `upgrade 0230 → downgrade 0229 → upgrade 0230` 往返；
4. **存量行零改写 + 对称可逆**：表数 178 → **181 = 基线 + 3 张新表** ✓；
5. 三张新表 + 4 个 CHECK + 1 个唯一约束**全部在位**；
6. **不静默删数据**：候选非空时 `downgrade` **退出码 1 响亮失败**，错误含导出与人工确认指引；
7. 清理演练数据并恢复 head ⇒ `0230 (head)`。

> ⚠️ 脚本用 `PYTHON_BIN` 覆盖解释器（worktree 内无独立 venv 时须显式传入主仓 venv）。

## 真实阻塞（未代签）

| # | 阻塞 | 责任人 / 复跑条件 |
|---|---|---|
| 1 | **关系类草稿类型缺口** —— INT-02 草稿类型只覆盖类 / 属性 ⇒ 语义关系连线无法落草稿（ONT-07 同样登记 `ONT07_EDIT_NOT_DRAFTABLE`） | 主控裁决（是否扩展 INT-02 草稿类型）⇒ 扩展后重跑 ONT-07 与本包的采纳链路用例 |
| 2 | **规则候选审阅**需 RULE-01 侧接入 | B 线 RULE-01（已合并）⇒ 接线后复跑候选→审阅链路 |
| 3 | **真实模型档**的效果基线（当前用替身模型 ⇒ 只验证口径与可复算性） | 模型管理员提供受控模型端点 ⇒ 重跑 `baseline_run.py` 取真实数字 |
| 4 | 生产环境 / 真实本体规模下的召回与耗时 | 发布批次 |
| 5 | **CI 基线需重算**（新增 1 个 integration 文件） | INT-08 / 合并负责人统一重算；**本包未改 `baseline.csv`** |

## 纪律自查

未改 `baseline.csv`；未触碰生产；**未代签 G1–G5**；数字未知写 `unknown`；
新增开关默认关且已登记 `test_feature_flags_two_state`；写路由已登记 `test_governance_write_route_auth`；
迁移可逆且**有数据时响亮失败**。
