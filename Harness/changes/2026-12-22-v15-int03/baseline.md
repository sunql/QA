# INT-03 · V1.5 基线与差异表（真实模型融合与评测收口）

```
工作包    INT-03 · V1.5 A 线 · AI与问答（W1–4）
分支      feat/v15-int03（基线 origin/main 00fd8735 = #282 B03 CI 性能方案包）
代码提交  见 summary.md §「提交列表」（本目录为增量，未 push、未开 PR）
执行日期  2026-12-22
测试库    qa_metadata_test_v15a @ localhost:5434（**测试套件**用；专用、可销毁；alembic head = 0225，**本包无迁移**）
评测证据库 qa_metadata_test_v15a_gen @ localhost:5434（**本轮实测证据**用；独立建库 ⇒ 与其它会话的 pytest 并行**不争用**同一库；alembic head = 0225）
模型      本地 Qwen3.8-27B-4bit @ 127.0.0.1:8888（受控名单内；**数据不出内网**）
真实模型档 V15_INT03_MODEL_NAME / V15_INT03_MODEL_ENDPOINT / V15_INT03_MODEL_API_KEY（**环境变量，不进仓库**；测试库 llm_config 会被清库流程清掉 ⇒ 用例自播种）
```

## 1. 任务书与总控

| 项 | 内容 |
|---|---|
| 任务书 | `docs/1220/QA_Harness_V1.5_18/A_AI与问答/INT-03_真实模型融合与评测收口.md` |
| 总计划 | `docs/1220/QA_Development_Plan_V1.5.md`（§4 A 线 / §8 遗留归属 / §9 验收与真值） |
| 总控 | `docs/1220/QA_Harness_V1.5_18/00_总控与派单顺序.md` |
| 前序归档 | [2026-12-17-v14-a04](../2026-12-17-v14-a04/summary.md)（题库缺件与批准快照）· [2026-12-17-v14-a05-g2](../2026-12-17-v14-a05-g2/summary.md)（四模式运行器）· [2026-12-16-v13-a04-p1-09](../2026-12-16-v13-a04-p1-09/summary.md)（A04 首版） |

⚠️ **总控里的基线 `58b3d15c` 已过期**：实际 main 已推进到 `00fd8735`
（#269 采购整改 / #270 P1-08 / #274 关系有效期 / #277 绑定补键 / #278 派生列提示 /
#279 Milvus 依赖对齐 / #282 B03 方案包 均已合并）。**本包一切以实际 HEAD 为准**。

## 2. 上游状态核对（**续 #270 改为核对已合并版本**）

| 项 | 实际状态（HEAD `00fd8735`） | 本包动作 |
|---|---|---|
| #270（P1-08 应用管理） | **已合并** `081c25c8` | **不新建同名实现**；仅核对清单/灰度/解析/双应用配置与迁移头 ⇒ 见 §4 |
| #269（采购口径整改） | **已合并** `7ef00c4c` | 采购只读边界不变；本包**不写**采购链 |
| 迁移 head | **0225**（唯一） | 本包**无 DDL** ⇒ head 仍为 0225，**未新增迁移** |
| CI 基线 | 第 6 次重算 `cde0237b` | 本包**不改** `baseline.csv`；新增 integration 文件 ⇒ **需重算基线**（文件清单见 §5） |

## 3. 复用（**不重造**）

| 复用物 | 位置 | 本包用法 |
|---|---|---|
| 题库契约与校验 | `backend/scripts/eval/fusion/schema.py`（`fusion-case-v1`） | 样本与题库共用契约 |
| 缺件/批准/争议/来源/真值/签核 | `fusion/{approval,disputes,sources,truth_status,signing,models}.py` | 名册校验**直接消费**，不另立判定 |
| 预跑集 / 正式集分离 | `fusion/sets.py` | C01「候选题混入正式集」的拦截点 |
| 评分器（负例拦截 + 门禁） | `fusion/scoring.py`（`fusion-scorer-v1.4.0`） | 三类退化的**判定复用**（不新造原因码） |
| 四模式 ↔ 开关 | `fusion/mode_flags.py` | 四模式开关 + 会话隔离 + 缓存键 |
| D1～D7 真实 PG 夹具 | `fusion/procurement_db_fixture.py` | 取数 SQL 与期望（**新增可选行覆盖参数**，默认行为逐字不变） |
| 采购夹具聚合（真值 SSOT） | `fusion/procurement_fixture.py` | 运行样本的期望值**全部由聚合推导**，不手写数字 |
| 模型网关 / 受控名单闸 | `app/services/model_gateway/sensitivity.py` + `app/infrastructure/llm/factory.py` | **生产接缝**，未替换 |
| 文档依据注入 | `app/services/chat_document_context.py` | **生产接缝**（`answerPromptSection` / `buildDocumentContextResult`） |
| Token 计量 | `app/services/token_usage_service.py` | **生产接缝** |
| A05 CLI | `scripts/eval/run_fusion.py` | 复用 `resolveDbUrl`（回环 + `qa_metadata_test*` + 非生产） |

## 4. 差异表（INT-03.T01：逐行登记「已有证据 / 仅补测 / 需修改 / 外部阻塞」）

| 任务 | 入口 / 调用链 | 数据读写 | 权限 / 开关 | 已有证据 | 本包判定 | 动作 |
|---|---|---|---|---|---|---|
| **T01** 差异表 | — | — | — | A04/A05 归档 | **需修改** | 本文件 |
| **T02** 名册校验 | `p1_09_review precheck` / `sets` | 只读题库 | 不代签 | A04 `approval-gap.csv`（433→473 行） | **需修改** | 新增 `fusion/roster_check.py`（**正向绑定表**，A04 只有负向缺件表）+ CLI `roster` |
| **T02** 12 项争议 | `fusion/disputes.py` | 只读 | 登记不裁定 | `disputes.py`（Q1～Q12） | **仅补测** | 新增逐条处置表（责任人 / 影响题号 / 阻塞题数 / 关闭条件） |
| **T03** 旧版 vs 00 | `run_fusion smoke` | 真实 PG 只读 | 只读守卫 | A05 `runs.jsonl` 35 条 / `mode-diff.csv` | **仅补测** | 旧版（开关未设）与 00（开关显式 0）**逐项对照**；C02 断言（A 2 行 60 件 / D4 单列 / 无 D5）落测试 |
| **T04** 真实 LLM 的 10 | — | — | — | **无**（A05 明确「LLM 答案阶段未执行」） | **需修改（新建）** | 新增 `fusion/generation.py`（模型解析 + prompt + 调用 + 引用解析）+ `fusion/policy_fixture.py`（可撤销制度原件）+ `fusion/revocation.py`（J04 撤权探针） |
| **T04** 可撤销文档 | `document_catalog.ai_context_enabled` | 撤权写元数据库（**测试库**） | 生产目录闸 | A03 `test_v14_a03_citation_export_and_revoke.py` | **需修改（接线）** | 撤权 → 目录闸 → **不进答案 prompt**（生产码判定，非替身判定） |
| **T05** 01 / 11 对照 | `run_fusion diff` | — | — | A05 `mode-diff.csv` 21 行全 SAME | **需修改** | 新增 `diff` 子命令：**无获准规则 ⇒ 01 不得改计划**；01 若有差异 ⇒ `UNTRACEABLE`（**不判通过**） |
| **T06** 去重 / 重试 | `fusion/main_record.py` | — | — | A05 主记录唯一性 | **需修改** | 新增 `fusion/dedupe.py`：去重键 = **题号 × 模式 × 候选版本**；重试另存；超时**不计成功** |
| **T07** 退化注入 | `fusion/scoring.py` | 只读 | — | 评分器负例拦截 | **仅补测（复用）** | 新增 `fusion/degradation.py`：注入三类退化 ⇒ **复用评分器**的原因码判定；原报告 SHA-256 前后比对 |
| **T08** 恢复与交付 | — | — | 开关回滚 | — | **需修改** | 运行器**进程内**写开关并在结束时恢复；结果目录隔离；`rollback.md` |

### 4.1 外部阻塞（**不在本包能力范围内**）

| 阻塞 | 责任方 | 影响 | 复跑条件 |
|---|---|---|---|
| **业务批准 = 0**（40 题全 `candidate`） | 业务负责人（采购/法务/数据/安全/会话） | 正式集合为空 ⇒ G2 **不可签**；正式正确率/引用准确率分母为空 ⇒ **unknown（不写 0）** | 逐题签核 + 补 `model_ref`/凭据/样本指纹 ⇒ 重跑 `roster` → `sets` 出非空正式集 ⇒ 重跑 `generate` + `score` |
| **12 项口径争议未裁定** | 各争议责任人（见 `roster-disputes.csv`） | 相关题期望值不可定稿 | 裁定回写审批册 ⇒ 缺件码消解 |
| **无获准规则登记册** | B 线 RULE-01 | 01 模式「计划变化有据」**无法验证** ⇒ 记 `UNTRACEABLE` | RULE-01 交付获准规则清单 ⇒ `diff --approved-rules` |
| **向量召回未实测** | B/C 线（B01/B03） | 本包只替换**召回**这一步；目录闸/密级闸/证据装配是生产码 | B/C 线交付真实召回对照 |
| **跨组织撤权（D 线）** | D 线 | 本包的组织隔离由 SQL 谓词体现（A05 已登记的边界） | D 线提供受限身份与撤权样本 |
| **文档换版（版本锚点）** | C 线 INT-02 | v1 检索无版本维度 ⇒ 引用「版本未知」（A03 既有诚实口径） | 切 v2 检索后重测 |

## 5. 本包新增测试文件（⇒ **CI 基线需重算**，交 B 线 INT-08）

| 文件 | 类型 | 备注 |
|---|---|---|
| `backend/app/tests/unit/test_v15_int03_roster.py` | unit | 名册校验 + C01 |
| `backend/app/tests/unit/test_v15_int03_generation.py` | unit | prompt / 解析 / 样本契约 |
| `backend/app/tests/unit/test_v15_int03_dedupe.py` | unit | 去重 / 重试 / 超时 |
| `backend/app/tests/unit/test_v15_int03_degradation.py` | unit | 退化注入 + 撤权判定 |
| `backend/app/tests/integration/test_v15_int03_fusion.py` | **integration** | 真实 PG + 生产闸门 + 真实模型档 |

⇒ **integration 分片新增 1 个文件** ⇒ 由 INT-08 统一重算基线；**本包不自行调分片、不改 `baseline.csv`**。

## 6. 冻结口径（**本包不改**）

| 项 | 值 |
|---|---|
| 题库文件 | `scripts/eval/fixtures/fusion/cases.jsonl` sha256 `0e4dcf1cee537973…`（**未改动**） |
| 名册文件 | `scripts/eval/fixtures/fusion/roster.jsonl` sha256 `287282b80175bf5a…`（**未改动**） |
| 四模式计划 | `scripts/eval/fixtures/fusion/plans.jsonl` sha256 `f49d308d5f9e2c76…`（**未改动**） |
| 夹具指纹 | `e004c8193b4f1ce4…a410`（与 A05 主记录 `fixture_hash` 同源同值） |
| 业务时点 | 2026-12-14（工厂当地日）；单位：件 |
| 逾期三条件 | 未关闭 ∧ 承诺交期早于当日 ∧ 净未交量 > 0（`ordered − (received − reversed)`） |

⚠️ **40 题题库未改动** ⇒ A04 的批次身份与缺件表哈希**继续有效**；
V1.5 的运行样本**另立** `fusion/v15_samples.py`（D1～D7 派生），
不污染签核对象。
