# CHAT-02 · 设计（契约与关键决定）

## 1. 组件全景

```
frontend/src/api/chatAnalysis.ts            API 客户端（只转请求，不算）
frontend/src/components/chat/answer/
    AnswerDrilldownPanel.tsx                下钻 / 收藏 / 导出面板（只呈现）
    AnswerCard.tsx                          新增可选 drilldownTarget（缺省整块不渲染）
backend/app/api/v1/chat_analysis.py         端点（生成/下载/复制/分享/回看逐点判权）
backend/app/schemas/chat_analysis.py        DTO（snake_case 字段 + camelCase 别名）
backend/app/services/chat_analysis_service.py   下钻 + 快照（取数走 INT-01）
backend/app/services/chat_analysis_store.py     收藏 / 分析件持久化（零迁移）
backend/app/services/chat_analysis_export.py    Excel / 报告渲染
backend/app/services/report_template_service.py  M4 台账隔离（CHAT_ 前缀）
```

## 2. 取数纪律（不另写口径）

下钻**只**经 `object_instance_service.listInstances` ⇒ INT-01 的统一语义查询服务
（`unified_semantic_query.runUnifiedQuery`，`workbench_drilldown` 入口）。
本包**没有**任何 SQL、没有任何统计口径副本。需要新口径时**写接口需求交主控**。

指标键绑定：`objectCode` 可省略 ⇒ 服务端由 `metricCode` 反查挂载对象
（`business_object_kpi`）；指标不存在 ⇒ 404；指标未挂到该对象 ⇒ 422（**不**静默忽略）。

## 3. 存储：零迁移（复用 `report_instance`）

| 用途 | `template_code` | `params` | `sections` | `summary` |
|---|---|---|---|---|
| 收藏 | `CHAT_QUERY_FAVORITE` | 题 / 对象 / 指标 / 筛选 | `[]` | — |
| 分析件 | `CHAT_ANALYSIS_EXPORT` | 问题 / 对象 / 指标 / 筛选 / 格式 / 下载令牌 / 分享令牌 / 失效位 | 生成时快照（口径 / 版本 / 来源 / 缺口） | 生成时报告正文样本 |

**为什么复用**：迁移 head 0229，0230 / 0231 已被 ONT-08 / GOV-01 占用 ⇒ 本包
若占号会与并行包冲突；且本包**必须**在本地跑真实 PG 全链路（迁移不可用即无法验收）。

**隔离代价与处置**：`report_template_service` 三处加了 `CHAT_` 前缀守卫 ——
列表不混进 M4 台账、详情只归属人可见（admin 也看不到别人的查询定义）、
审批流拒绝（收藏不会被批成 APPROVED ⇒ 不会变全员可见）。

**不变量**：收藏行**不含任何结果值** ⇒ 旧汇总（140 件）无处可取。

## 4. 判权：五处逐点重验

| 点 | 行为 |
|---|---|
| 生成 | 按当前权限跑一次查询；无权 ⇒ 403；口径不可用 ⇒ 409（**不**出半成品） |
| 下载 | **按定义重新取数并重新生成字节**；链接已失效 ⇒ 410；令牌不匹配 ⇒ 404 |
| 复制 | 先重判权（无权 ⇒ 拒绝，不产生新件），再写新行（新令牌） |
| 分享 | 发令牌前重判权；**分享链接不是公开地址** —— 接收人须带自己的身份，系统按**接收人**的权限重新取数 |
| 历史回看 | 归属人可见；当前权限下的实时视图随行返回 |

**已交付到用户本地的副本不承诺远程撤回**（交付即离站；本包不做也无法做）。

## 5. 状态分离（禁止把「查不到」与「查不动」混同）

- `READY`：有行且口径可用；
- `EMPTY`：口径可用但范围内无行（**不是**零值降级）；
- `UNAVAILABLE`：口径不可用 ⇒ 稳定原因码 + `total=null` + `rows=[]`；
- 无权 ⇒ HTTP 403（**响应里不含**任何行 / 合计）。

## 6. 快照诚实

版本 = 语义发布号（来自 ONT-03 的已激活发布）；取不到 ⇒ `null` / `unknown`
（**不编造版本号**）。缺口逐条列出：缺承诺日行、已排除行、多单位、
未接入制度条款（**不补造**）、导出截断。

## 7. Excel 安全与诚实

- 公式注入防护：以 `= + - @` 开头的普通文本写前加 `'` 前缀 ⇒ **不被解释为公式**；
- 长文本截断到 32000 字符并标注（Excel 硬上限 32767）；
- 全量明细**逐页取数**（每页 200 行）⇒ 导出行数 == 授权集合行数；
- 三个 sheet：明细 / 口径与版本 / 证据缺口（含排除行）。

## 8. 审计

访问事件（下载 / 分享 / 复制 / 撤销）落 `audit_log`，`entity_type="chat_analysis_access"`
（**独立 entity_type** ⇒ 不放宽 `audit_log.action` 的 DB CHECK ⇒ **零迁移**），
`after_json` 含 `event` / `decision`（ALLOWED / DENIED） / `reason`。
创建事件落 `chat_query_favorite` / `chat_analysis_export`（action=CREATE）。

## 9. 开关与回退

`ENABLE_CHAT_ANALYSIS`（**默认关**）：

- **受闸门**（关 ⇒ 404）：下钻、收藏写入、收藏重开、生成、下载、分享、分享解析、复制；
- **不受闸门**（关时仍可用）：收藏列表 / 删除、分析件列表、**失效链接**
  ⇒ 「关闭新增下载与分享」的同时「历史仍按权读取」且回退时**仍能作废**已发放的链接。

开关已登记进 `test_feature_flags_two_state.py` 的**服务闸门**两态表
（集合相等型守卫：`config.py` 的 `ENABLE_*` 必须与两态表一致）。

## 10. 已知边界（写进归档，不藏）

1. **回答卡片的入口未接通**：后端问答负载尚未发布「业务对象码 / 指标键」⇒
   `analysisTarget` 恒缺省 ⇒ 面板默认**不渲染**。组件与 API 已就绪，
   缺的是**问答负载字段**（见 `summary.md` 的接口需求）。
2. **生产计划行未接入**：统一服务当前只覆盖采购受控实例查询 ⇒ 生产侧
   110/150 = 73.33% 的口径**未**在本包实现（演练假设，需生产负责人核定）。
3. **存储复用 M4 表**：收藏 / 分析件在 `report_instance` 里，靠模板码前缀隔离；
   若后续要独立表，需另开迁移（0232+）。
