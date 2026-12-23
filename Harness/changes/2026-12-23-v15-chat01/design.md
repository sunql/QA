# CHAT-01 设计与契约（design）

## 1. 目标与边界

**目标**：让「一条回答」成为**分区可核对的卡片** —— 结论 / 指标 / 数据时点 / 筛选范围 /
数据（图·表）/ 证据 / 反馈，且**图、表、指标与服务端汇总一致，翻页不改变总量**。

**边界（硬约束）**：

| 约束 | 落点 |
|---|---|
| 前端只呈现，**不另写统计口径** | 回答卡片的每个数字都来自服务端负载；`utils/answerCard.ts` 只做**形状收窄**，无任何算术 |
| 图表**由服务端按维度选**，前端不发明图型 | `answer_sample_service._chartFor` 出 `chartType` + `chartOption` + `visualRationale`；前端只渲染 |
| 单位混合 / 非可比数据**回退表格** | 同上（`mixedUnits` ⇒ `chartType=table`） |
| 证据**分制度条款与数据来源**两区 | `AnswerEvidence.kind ∈ {policy, data}`；前端分两块渲染 |
| 撤权后旧引用**不可打开且不泄露摘要** | 卡片只展示引用**标识**；正文须重新向服务端取（403 ⇒ 只显示状态） |
| 流式**中断不显示最终成功** | `interrupted` 横幅（既有）+ 卡片状态机不接受「中断」当成功 |
| 反馈**关联 executionId** 交 OPS-01 | `answer_feedback.execution_id` 非空 + `POST /api/v1/answer-feedback` |
| 新开关默认关 | `ENABLE_ANSWER_SAMPLES` 默认 False |

## 2. 契约（服务端 → 前端）

```
AnswerCardModel
├─ state        READY | EMPTY | UNAVAILABLE      ← 「查不到」与「查不动」分开
├─ reason/detail                                  ← UNAVAILABLE 的稳定原因码 + 人读说明
├─ conclusion    string | null                    ← 结论（服务端文本）
├─ metrics[]     {key,label,value,unit}           ← 指标（值与单位都是服务端的）
├─ asOfDate      string | null                    ← 数据时点
├─ scope         {organizationCodes,supplierKeys,period,siteCode,unit,conditions[]}
├─ unit / mixedUnits                              ← 单位 / 是否多单位
├─ rows[] + columns[] + total/offset/limit        ← 明细 + **服务端总量** + 分页
├─ sortBy / sortOrder                             ← 服务端排序意图回显
├─ chartType/chartOption/tableOption/visualRationale
├─ evidence[]     {kind:policy|data,id,title,detail,versionId,locator,handle}
├─ evidenceState  PRESENT|MISSING|LOADING|TIMEOUT|FORBIDDEN|INTERRUPTED
└─ executionId    string | null                   ← 反馈入口的关联键
```

字段命名**刻意与 INT-04 `ai_application_query` 的结果同形**（`metrics` / `asOfDate` /
`filters` / `rows` / `total` / `overdueByUnit` / `anomaliesNoDate` / `excludedClosed`），
也与 INT-01 `UnifiedQueryOutcome` 的 `state` / `total` / `unit` / `mixedUnits` 同名
⇒ 真实运行接入时**不需要第二个前端模型**。

## 3. 服务端：标准响应样本（`answer_sample_service.py`）

### 3.1 样本与口径

样本 = 总控 §9.1 公布的 D1–D7 采购样本与生产双行样本；口径 = **样本自身的定义**：

- 未交量 = 订购量 − (累计收货 − 冲销)，最低 0；
- 逾期 = 承诺日早于固定日 `2026-12-14` + 未关闭 + 未交量 > 0；
- 缺日期单列（不算逾期）；已关闭排除；今天到期不算逾期；
- 不同单位不直接相加（`mixedUnits` ⇒ 回退表格）。

⚠️ 这是**演练口径**，不是已核定的业务口径（总控 §5.1：超产 / 零计划 / 返工 / 单位 / 时区
规则待生产负责人核定）⇒ 归档与界面上都标注「演练」。

### 3.2 真值锚点（服务端算出来的，不是写死的）

| 场景 | 期望 | 实现结果 |
|---|---|---|
| 组织 A | 2 行 60 件 | ✅ |
| 追问「甲」（A + 供应商甲） | 1 行 30 件 | ✅ |
| 扩大范围 A+B | 3 行 140 件 | ✅ |
| 同日 D1 再收 30（`scenario=adjusted`） | 总量仍 60，**行集合变了** | ✅（防「只凭总量判缓存有效」的假绿） |
| 生产双行 | 110/150 = **73.33%**（合计 ÷ 合计，不是行比例的平均） | ✅ |
| 零总计划（`scenario=zero`） | `state=EMPTY` / `reason=ZERO_TOTAL_PLAN`，**不算 0%** | ✅ |
| 跨期记录 | 排除（`total=2`） | ✅ |

### 3.3 服务端选图（前端不发明图型）

| 维度 / 条件 | 图型 | rationale code |
|---|---|---|
| `groupBy=promiseDate`（时间序列） | `line`（趋势图） | `CHAT01_TIME_SERIES_TREND` |
| `groupBy=supplier`（分类比较） | `bar`（条形图） | `CHAT01_CATEGORY_BAR` |
| 单位混合（`includeOtherUnits=true`） | `table`（**回退**） | `CHAT01_MIXED_UNITS_TABLE` |
| 未分组 | `table` | `CHAT01_DETAIL_TABLE` |

图负载用**既有** `ChartSpec` + `renderChartOption`（不含颜色 ⇒ 主题与数字格式仍由前端
`chartTheme` / `chartFormat` 负责，与全仓其它图一致）。

## 4. 前端：组件族

```
components/chat/answer/
├─ AnswerCard.tsx        容器：按「服务端有没有给」分区出现
├─ AnswerMetrics.tsx     指标区（值/单位逐字来自服务端；空值显示「—」且不挂单位）
├─ AnswerScopeBar.tsx    数据时点 + 筛选范围 + 追问 / 重置入口
├─ AnswerDataView.tsx    图 / 表切换 + 服务端排序 + 服务端分页（模板 hook）
├─ AnswerEvidencePanel.tsx 制度条款 / 数据来源两区 + 逐条打开状态（失权不泄露）
├─ AnswerStatusBanner.tsx  empty / loading / timeout / forbidden / interrupted / unavailable
├─ AnswerFeedbackBar.tsx  反馈入口（executionId 缺失 ⇒ 不显示入口）
└─ AnswerSamplePanel.tsx  标准响应样本演示（追问 / 重置 / 切维度 / 排序 / 翻页 全往返）
```

### 4.1 三个「不」

1. **不重算**：总量来自 `card.total`；不由 `rows.length` 推算，不由当前页求和。
2. **不补零**：服务端给 `null` 的指标显示「—」；「范围内无行」是 `EMPTY` 状态，不是 0。
3. **不内联正文**：引用只展示标识（文档名 / 版本 / 位置）；正文须「打开」时重新鉴权。

### 4.2 状态机（互斥）

| 状态 | 触发 | 呈现 |
|---|---|---|
| READY | 有行且口径可用 | 全部分区 |
| EMPTY | 口径可用但范围内无行 | 「当前范围内没有数据」+ 指标仍可见（口径本身是好的） |
| UNAVAILABLE | 口径不可用（缺键 / 数据源不可用 / 语义版本不可用） | 「口径不可用」+ 原因码与说明 |
| LOADING / TIMEOUT / FORBIDDEN / INTERRUPTED | 传输层 | 独立横幅，**不得**落回「没有数据」 |

## 5. 反馈（交 OPS-01）

- `answer_feedback`：`execution_id` 非空 + `rating ∈ {up,down}` + 可空 `reason_code` +
  可空 `comment` + 服务端派生的 `actor`。
- 只增不改（反馈是对**当时那次执行**的评价，改它等于伪造历史）⇒ 无 update / delete。
- 身份服务端派生（`CurrentUser`）⇒ 客户端自报 actor ⇒ 422（`extra="forbid"`）。
- 备注是**用户输入** ⇒ 前端提示不要粘贴敏感内容；本表不复制回答正文。

## 6. 迁移（0227）

- `down_revision = "0226"` ⇒ 迁移后链为 `0227 → 0226 → …`，**单 head**（`alembic heads` 实测）。
- **存量行零改写**：只建表。
- downgrade 删表 ⇒ **反馈行会一并删除** ⇒ 回退前须先导出反馈（迁移 docstring 已注明）。

## 7. 与其它线的边界

| 共享内容 | 维护方 | 本包的处理 |
|---|---|---|
| C4 查询结果 / 指标定义 / 快照 | B | **只消费**；本包不写任何业务统计口径，样本口径显式标注为演练 |
| 应用版本 / 执行号 / 题库 / 运行结果 | A（本包） | 反馈入口只引用执行号，不改应用模型 |
| 身份 / 授权 / 审计 / 外部协议 | D | 走既有 `getCurrentUser` + 路由级门禁；不自造鉴权 |
| 文档版本 / 原文定位 | C | 引用定位复用既有 `versionId` / `blockIds` 锚点，不另造 |

### 7.1 样本端点的范围参数（**已知缺口**）

`GET /api/v1/answer-samples/{procurement,production}` 的 `orgs` / `suppliers` /
`offset` / `limit` **由客户端提供**，**未**按调用方组织范围（`RequestScope.organization_ids`）
收窄。

- 当前**不构成泄露**：返回的是**固定的合成演练样本**（D1–D7 / 生产双行），不是业务库数据；
  路由级门禁齐备（`getCurrentUser` + `mustChangePasswordGuard` + `rateLimitDep` +
  `getDataAccessScope`），且开关默认关 ⇒ 生产不存在这个面。
- **真实联调时必须改**：INT-04 接入真实运行后，范围改**服务端派生**（从 `RequestScope`
  取组织范围并与服务端查询条件取交集），不得再信任客户端参数。
- 详见 `verification.md` §3.2。
