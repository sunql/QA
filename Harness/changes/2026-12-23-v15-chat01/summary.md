# CHAT-01 总结（summary）

- **任务包**：V1.5.1 · A 线 · CHAT-01 回答卡片、图表与证据展示（第 2 批）
- **分支**：`feat/v15-chat01`（worktree `.worktrees/v152-a`）—— **本地提交，未 push / 未开 PR / 未合并**
- **基线**：`origin/main` = `8d4cd0bd`
- **迁移**：`0227`（`answer_feedback`），基线 `0226` ⇒ **单 head**
- **开关**：`ENABLE_ANSWER_SAMPLES` 默认 **关**

## 1. 一句话结论

新增「**回答卡片**」展示层：结论 / 指标 / 数据时点 / 筛选范围 / 数据（图·表）/ 证据（制度条款与数据来源分开）/ 反馈，
全部数字**逐字来自服务端**，前端不重算；并补上仓库此前缺失的**标准响应样本**（D1–D7 + 生产双行）
与**反馈落点**（`answer_feedback` + `POST /api/v1/answer-feedback`）。

## 2. 交付物

### 2.1 后端

| 文件 | 作用 |
|---|---|
| `app/services/answer_sample_service.py` | 标准响应样本：服务端聚合 / 排序 / 分页 / 按维度选图 |
| `app/api/v1/answer_samples.py` | `GET /api/v1/answer-samples/{capabilities,procurement,production}` |
| `app/domain/answer_feedback_models.py` + `alembic/versions/0227_answer_feedback.py` | 反馈表 + 迁移 |
| `app/api/v1/answer_feedback.py` | `POST /api/v1/answer-feedback`（执行号必填；身份服务端派生） |
| `app/config.py` / `app/main.py` / `app/tests/_testapp.py` / `app/domain/models.py` | 开关、路由装配、ORM 注册 |

### 2.2 前端

| 文件 | 作用 |
|---|---|
| `src/types/answerCard.ts` | 回答卡片契约（与 INT-04 / INT-01 的结果同形） |
| `src/utils/answerCard.ts` | 系统边界收窄 + 对话消息 → 卡片映射（**无算术**） |
| `src/api/answerSamples.ts` / `src/api/answerFeedback.ts` | 客户端 |
| `src/components/chat/answer/*`（8 个组件） | 卡片容器 / 指标 / 范围 / 图·表 / 证据 / 状态 / 反馈 / 样本面板 |
| `src/tests/fixtures/v15Chat01AnswerSamples.ts` | **真实后端响应快照**（逐字导出） |
| `src/pages/__tests__/v15_chat_01.test.tsx` | 组件测试（17 例） |
| `src/types/chat.ts` / `src/api/chat.ts` / `src/stores/chatStore.ts` | `executionId` 前端全链路接通（此前**从未接过**） |
| `src/components/chat/MessageItem.tsx` / `src/pages/ChatPage.tsx` | 接线 |
| `src/i18n/zh-CN.ts` / `en-US.ts` | `answerCard.*`（双语同步，各 87 行） |

### 2.3 归档

`Harness/changes/2026-12-23-v15-chat01/` —— baseline / design / tasks / verification / rollback / summary（六件套）。

## 3. 关键结论

1. **图 / 表 / 指标与服务端汇总一致，翻页不改变总量** —— 已验：
   A = 2 行 60 件、追问甲 = 1 行 30 件、A+B = 3 行 140 件、第 2 页 total 仍 3、
   图表分组合计 = 指标合计（140 = 140）。
2. **生产双行**：110/150 = **73.33%**（合计 ÷ 合计，**不是**行比例的平均）；
   零总计划 ⇒ `EMPTY`（不是 0%）；跨期记录排除。
3. **图型由服务端按维度选**：时间序列 ⇒ `line`、分类 ⇒ `bar`、单位混合 ⇒ `table`（回退），
   前端只渲染，不发明图型（复用既有 `ChartSpec` / `renderChartOption` / `ChartRenderer`）。
4. **撤权后旧引用不可打开且不泄露摘要**：卡片只展示引用标识，正文须重新鉴权；
   403 ⇒ 只显示「已失权」，**正文不出现**。
5. **流式中断不显示最终成功**：既有 `interrupted` 横幅保留；卡片状态机把
   `EMPTY`（查不到）与 `UNAVAILABLE`（查不动）分开。
6. **反馈关联原执行**：`executionId` 前端首次接通（此前后端有、前端没有），
   反馈落 `answer_feedback`（执行号非空 + 评分白名单 + 原因码白名单 + 服务端派生 actor）。
7. **标准响应样本是「演练口径」**，不是已核定的业务口径（总控 §5.1）⇒ 全程标注，不代签。

## 4. 需要下游处理的事项

| 事项 | 责任方 | 说明 |
|---|---|---|
| **CI 基线重算**（新增 1 个 integration 文件） | INT-08 | `backend/app/tests/integration/test_v15_chat_01_answer_samples.py`（12 例）。本包**未改** `baseline.csv`、**未**自行调分片 |
| **筛选快照契约** | CHAT-02 | 形状：`scope`（organizationCodes / supplierKeys / period / siteCode / unit / conditions）+ `rows` + `columns` + `total` + `offset` + `limit` + `sortBy` / `sortOrder`（`design.md` §2） |
| **反馈消费** | OPS-01 | 落点：`answer_feedback` 表 + `POST /api/v1/answer-feedback`。本包只负责「入口 + 关联执行号」，运营视图与重测由 OPS-01 做 |
| **撤权样本（J04）** | INT-03（出样本）/ INT-07（复验） | C05 / C09 的真实撤权端到端**待验**（本包已验前端行为，缺真实样本） |
| **真实运行接入** | INT-04 | `AiApplicationRun.result` 与本包的卡片契约**同形** ⇒ 同一个归一化器可吃；接入后复跑 C02～C04 |
| **业务口径核定** | 生产负责人 | 超产 / 零计划 / 返工 / 单位 / 时区规则（总控 §5.1）⇒ 现为 **unknown** |

## 5. 本包**未做**的（如实登记）

- Playwright E2E 与**页面截图**：隔离环境无浏览器（`verification.md` §4）。
- 桌面 / 窄屏 / 键盘 / 中英文的**人工**验证（组件层已覆盖双语与 antd 键盘可达性）。
- 「错误重试不重复展示」的**专项断言**（本包未新增重试交互）。
- 真实 PDF / Excel 换版定位、真实撤权样本、INT-04 真实运行（依赖外部条件）。
- **未代签** G1～G5；**未触碰生产**；**未 push / 未开 PR / 未合并**。

## 6. 复跑入口

见 `verification.md` §1～§2 的完整命令与退出码，以及 `rollback.md` §3 的恢复复跑清单。

### 6.1 二次接手复核（2026-12-23）

实现未重写；复核方独立复跑全部命令（退出码与通过数**逐条复现**，见 `verification.md` §0.1），
并做了三件**新增**的事：

1. **lint**：修掉本包新增后端文件里的 10 条 `F401` / `I001`（只删未用 import + 排序，
   **未改行为**），修完复跑仍全绿；
2. **修正一处归档笔误**：`verification.md` §2.3 原写「2 个文件 / 三文件合计 51」——
   命令块漏列第 3 个文件（数字本身正确）。已补全命令并注明复核实测（2 文件 = 34、
   3 文件 = 51、4 文件 = 110）；
3. **登记一处权限面缺口**：样本端点的 `orgs` / `suppliers` 由客户端给、未按调用方
   组织范围收窄 ⇒ 合成演练数据不构成泄露，但**真实联调时必须改服务端派生**
   （`verification.md` §3.2，责任：INT-04 + INT-07）。
