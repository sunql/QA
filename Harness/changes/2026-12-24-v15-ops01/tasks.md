# OPS-01 任务与验收矩阵（tasks）

- **包**：OPS-01 · AI 运营、评测与反馈（V1.5.1 · D 线 · 第 3 批）
- **分支**：`feat/v15-ops01`（worktree `.worktrees/v153-e`），**未 push、未开 PR、未合并**

## 1. 分步清单与状态

| 编号 | 任务 | 状态 | 实现位置 |
|---|---|---|---|
| Δ | 首项差异验证（重复导入同一反馈 + 新模型复测） | ✅ 完成 | `services/ops_feedback/service.py::ingestFeedback` / `registerReplay`；用例 `test_重复导入不重复建案且未批准不进正式分母`、`test_批准后进入正式分母且重放不重复入题` |
| T01 | 建立差异表（入口 / 调用链 / 数据读写 / 权限 / 开关 / 测试） | ✅ 完成 | `baseline.md` §3 |
| T02 | 定义请求 / 执行 / 尝试 / 模型调用粒度 | ✅ 完成 | `services/ops_metrics/vocabulary.py` §1；`facts.py` |
| T03 | 按应用 / 模型 / 期间扩展指标及分母 | ✅ 完成 | `services/ops_metrics/aggregate.py`；`domain/ops_metrics_schemas.py` |
| T04 | 复核创建默认值和降级、重试对账 | ⚠️ 部分 | 见 §3「本包未覆盖项」 |
| T05 | 关联反馈、问题归因和批准流程 | ✅ 完成 | `services/ops_feedback/service.py` |
| T06 | 展示同样本版本差异与整改重放 | ✅ 完成 | `services/ops_feedback/comparison.py` + `api/v1/ops_feedback.py::compareOpsFeedbackCase` |
| T07 | 跨模块联验（受限账号 / 导出同权限） | ⚠️ 部分 | 见 §3 |
| T08 | 恢复和交付 | ✅ 完成（本包内） | `rollback.md` + 本目录六件套 |

## 2. 验收矩阵（逐行回填）

> 判定口径：**通过** = 有真实测试节点且断言命中；**阻塞** = 依赖外部条件，
> 已登记责任人与复跑条件；**部分通过** = 可执行部分通过，剩余部分列明原因。

| 编号 | 输入与操作 | 必须断言 | 结果 | 证据 |
|---|---|---|---|---|
| C01 | 同一次回答多次实际调用及一次取消 | 问答量去重，真实 Token 逐次计量，取消独立统计 | ✅ **通过** | `test_v15_ops_01_ai_ops.py::test_多次模型调用只计一次问答量且取消独立统计`（执行 2 条：1 条 3 次调用 + 1 条取消；questionCount=2、modelCallCount=4、totalTokens=400、cancelledCount=1、answeredCount=1）；单测 `test_同一次回答多次模型调用只计一次问答量` |
| C02 | 空期间、拒绝、无答案、检索未命中 | 零分母无数据，分类与明细可复算 | ✅ **通过** | `test_空期间零分母显示无数据`（空窗口 ⇒ state=NO_DATA，retrievalHitRate / sqlSuccessRate / responseTimeP50Ms 三项 value=null + state=NO_DATA）；`test_拒绝与无答案分类并可复算`（REJECTED=1、NO_ANSWER=1、明细分类集合 = [NO_ANSWER, REJECTED]）；单测 `test_零分母时比率为无数据而不是零` |
| C03 | 已有管理员值及新建模型对照 | 既有值不被覆盖，新建遵循后端，实际成本一致 | ⚠️ **部分通过** | 成本一致性有覆盖（`test_同一次回答多次模型调用只计一次问答量` 断言 totalTokens 与逐次求和一致）；**「模型默认值不被覆盖」属 A 线模型配置面（V14-D04）**，本包只读消费 `llm_config`/`session_token_usage`，未改动模型创建路径 ⇒ 引用既有 `test_v14_d04_model_defaults.py` 证据，**本包未新增该断言**（见 §3） |
| C04 | 同反馈重复提交，未审批时尝试正式回放 | 不重复入题，未批样本不计正式得分 | ✅ **通过** | `test_重复导入不重复建案且未批准不进正式分母`（二次导入 created=0 / scanned=0，案件总数 1，officialSampleCount=0）；`test_未审批时尝试正式重放被拒绝`（409 CASE_NOT_APPROVED，officialSampleCount 仍为 0） |
| C05 | 注入错误口径并修复后重放 | 首个失败保留，能追溯题、责任包和复测 | ✅ **通过** | `test_批准后进入正式分母且重放不重复入题`：归因写 `ownerPackage="B-语义线"` + `firstFailureNote="首个失败：达成率算成行比例平均"`；重放后原案件 `firstFailureNote` **仍在**、`ownerPackage` 仍在、`replayExecutionId` 已登记；事件流含 ATTRIBUTED / APPROVED / REPLAY_REGISTERED。版本对比：`test_版本对比给出重放前后逐字段差异`（modelCallCount -2 / latencyMs -150 / totalTokens -200） |
| C06 | 受限运营账号打开跨组织明细 | 无未授权正文或聚合，导出沿用同等权限 | ⚠️ **部分通过** | 越权面已覆盖：`test_受限运营账号看不到跨组织明细`（非 admin 只看到自己的 1 条，明细 userId 集合 = 自己；admin 看到的更多）；`test_反馈闭环读入口拒绝非管理员`（403）；`test_执行明细不含正文` / `test_反馈案件不含用户备注原文`（脱敏）。**「导出沿用同等权限」本包未实现导出端点**（见 §3） |
| C07 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | ✅ **通过** | `test_反馈闭环写入口拒绝非管理员`（403）、`test_反馈闭环读入口拒绝非管理员`（403）；开关关闭时 404（`test_ops_endpoints_404_when_disabled`）⇒ 不把「未启用」当成功 |
| C08 | 关新聚合和反馈入口，保留原调用明细与审批历史 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | ✅ **通过**（本包内） | `test_关闭入口后数据与审批历史保留`：关开关后 summary / cases 均 404；重新开开关后案件仍在、state 仍为 APPROVED、officialSampleCount 仍为 1（**回退不删数据**） |
| C09 | 重复导入同一反馈，再用新模型复测 | 反馈和用量不重复累计，新旧结果可对比且未批准题不进正式分母 | ✅ **通过** | `test_重复导入不重复建案且未批准不进正式分母` + `test_批准后进入正式分母且重放不重复入题` + `test_正式分母按唯一题数而非案件数`（两个案件同一题 ⇒ approvedCaseCount=2 但 officialSampleCount=**1** ⇒ 重放不重复入题）；新旧结果可对比由 `compareExecutions` 提供（`GET /ops-feedback/cases/{id}/comparison`） |

### 关口对照

| 关口 | 本包交付 | 未覆盖 |
|---|---|---|
| G3 | 运营侧证据：执行量与用量对账（`questionCount` vs `modelCallCount`/`totalTokens`）、失败分类、退化归因 | 三库对照属 B 线；工具停用属 INT-05 |
| G5 | 正式评分**分母**口径（唯一题数）+ 反馈闭环样例 + 重放不重复入题证据 | 500 道题回放与四线签署**不在本包**（A 线持有题库与评分） |

## 3. 本包未覆盖项（**如实登记，不代签**）

| 项 | 原因 | 责任人 | 复跑条件 |
|---|---|---|---|
| C03「既有管理员值不被覆盖 / 新建模型默认值」 | 属**模型配置面**（V14-D04 / A 线），本包只读消费计量表，未改模型创建路径 | A 线（模型默认值） | 引用 `test_v14_d04_model_defaults.py`；若模型面本轮有改动需重跑 |
| C06「导出沿用同等权限」 | 本包**未实现导出端点**（避免在配额紧张期扩大攻击面）；导出应复用同一 scope 解析 | 本包（下一轮）/ 主控 | 导出端点落地后必须复用 `OpsScope.forUser` 并补同权限用例 |
| 降级（`DEGRADED`）的**精确**判定 | 仓库无逐执行降级标记列，当前用 `semantic_release_id IS NULL` 作代理口径（**会高估**） | **A 线（接口需求，见 §4）** | A 线在执行侧落显式降级标记后，本包改判定并重跑 C02/C05 |
| 生产环境验证 | 本包**不触碰生产** | 发布负责人 | 灰度窗口 |
| 真浏览器 E2E | 本环境无浏览器 | 前端负责人 | `npm run test:e2e -- e2e/v15_ops_01.spec.ts`（**spec 尚未编写**，见 §5） |
| CI 基线重算 | 本包新增 2 个后端测试文件 ⇒ CI 报 `CI_SURFACE_CHANGED`（exit 6），属预期；**本包未改 `baseline.csv`** | INT-08 | 按 P0-06 流程重算 |

## 4. 接口需求（交主控 / A 线）

1. **执行侧显式降级标记**（A 线）：
   需要在 `session_message`（或新的执行事件表）落一个**显式**的降级标志，
   取代本包的代理口径 `semantic_release_id IS NULL`。
   *理由*：代理口径把「存量行 / 没走快照」也计成降级 ⇒ 运营数字高估，
   拿去做 G3 退化裁决会误判。
2. **评分器接入正式分母**（A 线）：
   `GET /api/v1/ops-feedback/official-samples` 已给出唯一题数口径
   （DISTINCT `sample_key`，仅 APPROVED）。评分器取分母时**应引用此口径**，
   不要自建另一套（否则会出现「两个分母」）。
3. **迁移头改接**（主控）：主线合入 ONT-08（0230）/ GOV-01（0231）后，
   把 `backend/alembic/versions/0232_ops_feedback_case.py` 的 `down_revision`
   由 `"0229"` 改为 `"0231"`。

## 5. 尚待补的用例（本包未写）

- `frontend/e2e/v15_ops_01.spec.ts`（Playwright）：真浏览器下的
  空态 / 超时 / 错误重试 / 窄屏 / 中英文 / 失权 / 旧深链验证
  ⇒ **未编写**（本环境无浏览器），已在 `verification.md` §未执行项 单列。
