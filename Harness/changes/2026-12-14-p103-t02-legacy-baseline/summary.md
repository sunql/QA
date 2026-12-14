# P1-03.T02 复现旧链路 — 汇总

任务书（P1-03 T02）：

> 用一条含查询数字和制度解释的回答，记录同步、流式、重试及多步下引用何时丢失。
> 明确不可恢复的历史数据范围。
>
> **完成判据**　旧消息不得将当前规则伪造为当时指纹。未知范围标记不可证。

## 结论先行

1. **证据丢失地图（任务书第一句）**：四条生成链路里，**查询数字有结构化落点，
   制度解释没有**。chat 渠道的 ``citations`` 列**从不写**（只有 doc_qa / wiki_qa
   两个引用型渠道写）⇒ 制度解释的 chunk / document id **从未进过库**，答案里
   只剩 LLM 可能复述的正文片段（非结构化、不可按 ref 检索）。
   多步更甚：答案阶段**根本不注入**制度解释（``StepAggregator.aggregate`` 没有
   文档上下文参数）⇒ 这条回答的「制度解释半边」**从未存在**。
2. **判据 A 的真缺陷（已修）**：导出 / 单条导出 / 会话列表三处把执行时指纹
   **取到却丢弃** ⇒ 策略收窄后的旧聚合值在导出与列表预览里照出 —— 这正是
   「把当前规则当成当时的指纹」。/messages 一条路径本来就是对的 ⇒ 交付面
   不一致。三处已改为携带指纹，走同一条收窄判定；fork 副本亦继承快照（第 5 条）。
3. **判据 B（已做）**：``ChatMessageRead.policy_status`` 落三态
   （``complete`` / ``narrowed`` / ``unknown``），``unknown`` = **不可证**；
   **放行行为不变**（沿用 T01 的既定决策，不因 unknown 隔离）。
4. **不可恢复范围（任务书第二句）**：见下表 —— 其中「用当前策略给存量行补指纹」
   被判据 A **明令禁止**，故存量行的不可证**永久存在**，只能靠标记而非回填。
5. **fork 副本继承执行时快照**：`session_fork_service` 原先只复制正文 / SQL /
   引用 / 快照，**不复制**执行时指纹 ⇒ 副本悄悄丢掉范围证据。
   副本没有重新执行过 ⇒ 快照说的仍是同一批结果当初的范围 ⇒ 改为继承三列。
   **这是真实闭合，不只是语义正确性**：fork 副本不复制 `session_query_state`
   ⇒ 副本一开始无数据源归因 ⇒ 数据回答整条隔离；**但这份降级不是永久的** ——
   fork 主人一旦续问，副本会话就有了 `session_query_state` ⇒ 复制来的消息
   变得可归因 ⇒ 修复前收窄判定被跳过 ⇒ **在更宽范围下算出的旧聚合值会被
   放给 fork 主人**。继承快照 ⇒ 收窄判定在「fork + 续问」链路上同样生效。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/app/services/dependency_status.py`（新） | 状态词汇表**唯一来源**（complete / unknown / narrowed）+ 纯派生函数；与 T01 契约夹具同源 |
| `backend/app/services/history_visibility.py` | `evaluate()` 返回 `{visible, policyStatus}`；`isVisible` 只判可见性（不付状态标记的代价）；指纹按 **(数据源 id, SQL)** 请求内缓存；新增 `VisibilityCaches`（按数据源归键，可跨会话共享） |
| `backend/app/domain/schemas.py` | `ChatMessageRead.policy_status`（服务端判据，前端不消费）；状态词用 `Literal[...]` **钉在 DTO 边界**（拼错在构造时报错，而非静默序列化） |
| `backend/app/services/session_history_service.py` | **三处补指纹**：会话列表预览、导出（整会话 / 单条）；单条导出的 SELECT 补 ``policy_fingerprint`` 列 |
| `backend/app/services/session_fork_service.py` | fork 副本**继承执行时快照三列**（副本没重新执行过 ⇒ 说的是同一批结果当初的范围） |
| `backend/app/tests/unit/test_dependency_status.py`（新） | 11 条：与契约夹具**同源**校验（状态词 / 三样例）+ 派生表 |
| `backend/app/tests/unit/test_policy_fingerprint_write_guard.py`（新） | 12 条：**来源感知**的写入点守卫（AST）——来源必须说得清（执行时快照 / 复制既有行），禁「按当前策略重算」；覆盖 ORM 行构造、`update/insert().values()`、`setattr`、下标赋值、原始 SQL；含**守卫自测**（7 种伪造写法必须被抓到）与「DTO 读不算写入」的反例 |
| `backend/app/tests/unit/test_p103_t02_reference_loss_baseline.py`（新） | 11 条：把「引用在哪一步丢失」钉成断言（L1–L4 + 四条生成链路各自的丢失点） |
| `backend/app/tests/integration/test_p103_t02_legacy_baseline.py`（新） | 8 条：判据 A（五路一致性：/messages / 导出 / 单条导出 / 会话列表 / fork 副本）+ 判据 B（三态标记） |

## 证据丢失地图（四条生成链路）

同一条回答 = **查询数字**（来自 NL2SQL 结果）+ **制度解释**（来自检索到的
制度文档）。下表记「引用何时丢失」：

| 路径 | 查询数字落点 | 制度解释来源落点 | **引用何时丢** |
|---|---|---|---|
| 同步 `chat_service` | `session_message.sql_generated` / `chart_option` / `table_option`；`evidence` 行（**仅 session 级**） | **无** —— `buildDocumentContext` 的结果只进 prompt 文本 | 答案生成后即丢：库里只剩正文里 LLM 可能复述的片段 |
| 流式 `chat_stream_query` | 同上 + `query_plan` / `steps_snapshot` | **无** —— 同上 | 同上 |
| 重试 `_runQueryWithRetry` | 只留**最终**执行的那条 SQL（`sql_generated` = 重试后那条） | **无** —— 文档上下文显式透传给重试，但本来就不落库 | **失败尝试的 SQL / 错误不留痕**；`evidence` 只在成功后写一条 |
| 多步 `chat_multistep` | 每步 `multi_step_step.sql/data` + 消息级 `steps_snapshot[]`；**顶层 `sql_generated=NULL`** | **无，且答案阶段根本不注入** | 两处：① 制度解释半边**从未存在**；② 顶层无 SQL ⇒ 行级指纹只覆盖最后一个数据步 ⇒ 范围**不可证**（unknown） |

补充事实（均已独立复核，非转述）：

- `session_message.citations` 全仓**只有引用型渠道写**：`rag_qa_service`（doc_qa）、
  `wiki_qa_service`（wiki_qa）+ 两个复制既有行的路径（公共示例 / fork）。
  **chat 编排模块一个都不写** ⇒ chat 渠道的文档引用结构上恒为空。
- `evidence` 与 `nl2sql_wiki_trace` **都没有指向 `session_message` 的外键**，
  只有 `session_id` ⇒ 答案 ↔ SQL 证据只能靠「同会话 + 时间邻近」间接推断。
- `nl2sql_wiki_trace` 只覆盖 **NL2SQL 计划阶段**的 wiki 规则注入，
  **不覆盖答案阶段**，且与「制度解释」（`searchProcurementDocuments`）不是同一来源。
- 指纹载体是**覆盖式** ContextVar（`recordPolicyDecision` 用 `.set()`）⇒
  多步消息行上只剩**最后一个数据步**的指纹，前序步骤无留痕。

## 不可恢复的历史数据范围

| 历史数据 | 为什么不可恢复 | 能否回填 |
|---|---|---|
| 0209 之前的存量消息（指纹三列 NULL） | 执行时策略已无从得知 | **不可**。用当前策略重算补一个指纹 = 把当前规则伪装成当时的指纹，**判据 A 明令禁止**；只能**标记**为不可证 |
| legacy 授权模式的消息 | 无结构化判定可记 | **不可**（同上没有执行时快照） |
| chat 渠道回答里的制度解释来源 | 从未落库；源文档此后可能改版 / 删除 | **不可**（重新检索拿到的是**当前**版本 ≠ 当时版本） |
| `evidence` ↔ 回答 的对应关系 | 无 message 外键，一个会话内多条 SQL 回答无法区分 | **不可**（历史行补外键会造假） |
| 重试失败尝试的 SQL | 未落库 | **不可** |
| 多步前序步骤的指纹 | 覆盖式写入，行上只留最后一个 | **不可** |

⇒ 结论：**不可恢复的部分只能标记为「不可证」（unknown），不能靠回填补救。**

## 状态口径（三态）

| 状态 | 判定 | 含义 | 放行行为 |
|---|---|---|---|
| `complete` | 执行时指纹已记录，且与**当前**重算值相等 | 范围可证，规则未变 | 照常展示 |
| `narrowed` | 执行时指纹已记录，与当前重算值不等 | 与当时不一致 ⇒ 旧聚合值隔离 | **隔离**（J03 既有语义） |
| `unknown` | 未记录指纹（存量 / 无身份 / 无数据执行 / legacy）**或**当前范围重算不出（无法归因到唯一数据源 / 引用解析不出） | **不可证** | **不变**（沿用 T01 决策，不因 unknown 隔离） |

⚠️ **`narrowed` 的方向性是契约继承的，不是本批证出来的**：指纹是**不透明哈希**，
比较只能得出「相等 / 不等」，**判不出「变宽还是变窄」**——授权**变宽**
（新增可见列）同样会让指纹不等 ⇒ 也会落进 `narrowed`。T01 契约夹具
`statusSemantics.narrowed` 本身就是这么定义的（"recorded != current ⇒
行列/脱敏已收窄"），本批**逐字沿用**该口径以保证与契约一致。
⇒ 使用方须知：`narrowed` = 「与当时不一致」，**不等于**「已证明变窄」。
方向判定需要两侧策略的**结构化差分**（随 T03 的存储设计）。
隔离侧是 fail-safe（宁可多隔离），受影响的只是「标记」这一层的措辞。

⚠️ `policy_status` 描述**数据范围状态**，**不是可见性**：因文档引用失权
而被隔离的消息，同样可能带 `complete`。两者不可混读。

与 T01 契约夹具（`dependency-v1.json`）的一处**刻意细化**：夹具把 `complete`
描述为「三列齐备」，本批改用**指纹列**作可证判据 —— `policy_assets` 在
「整体放行 / 无逐资产约束」时本就为空 ⇒ 落库为 NULL，此时三列不齐备但范围
**完全可证**。指纹才是 J03 比对的决定性列。状态**词汇表**与夹具逐字一致
（`test_dependency_status.py` 用同一份夹具断言）。

## 评审处置（安全评审 + 代码评审，各两轮）

| 评审发现 | 级别 | 处置 |
|---|---|---|
| 写入点守卫按**位置**白名单 ⇒ fork 继承快照这种合法写入会逼着放宽白名单，恰好毁掉守卫要区分的两件事 | HIGH | **已改**：守卫改为按**来源**判定（执行时快照 / 复制既有行），并禁「按当前策略重算」；扫描范围扩到 `alembic/` 与 `backend/*.py`；加**守卫自测**（7 种伪造写法必须被抓到 + DTO 读不算写入） |
| 守卫漏检 `update()/insert().values()`、`setattr`、下标赋值、原始 SQL | HIGH | **已改**：四类写入形态全部纳入检测；`setattr` 的漏洞是**守卫自测当场抓出来的** |
| `narrowed` 把「变宽」也判成「变窄」 | MEDIUM | **不改正文**（T01 契约如此定义，逐字沿用以保契约一致），但已在代码与本记录**明写该词的边界**；方向判定随 T03 的结构化差分 |
| 状态词未在 DTO 边界强制（裸 `str` ⇒ 拼错静默序列化） | MEDIUM | **已改**：`Literal[...]` 钉住三个词 + 两条用例（词汇表一致 / 非法词构造报错） |
| `isVerifiableStatus` 是死代码 | LOW | **已删**（YAGNI） |
| `MessageVisibilityVerdict.policyStatus` 与兄弟投影命名不一致 | LOW | **已改**：与 `MessageVisibilityInput` / DTO 一律 snake_case |
| `policy_status` 可能被误读成「可见性」 | LOW | **已改**：DTO 描述明写「≠ 可见性」 |
| 续问 `recent_rounds` / 证据哈希 / 公共示例仍跳过收窄判定 | MEDIUM | **登记**（见「残余面」），随 T03 收口 |
| 会话列表路径 N+1（每会话一次 `_distinctDatasourceIds`） | LOW | **登记**：本批已把目录/授权/指纹快照改为跨会话共享，剩余的每会话一次 SELECT 是既有形态 |

## 残余面（本批**未**闭合，安全评审指出，登记在此随后续批次收口）

安全评审（2026-12-14）在本分支上确认「本批关闭的是导出 / 列表 / fork 三条
交付面」，同时指出三个**仍然跳过收窄判定**的面。它们不是本批引入的，
但同属「旧消息不得把当前规则当成当时的指纹」这条判据的覆盖面：

| 残余面 | 现状 | 缺什么 | 归属 |
|---|---|---|---|
| 续问上下文 `stateForPrompt` | `recent_rounds` 与 `last_sql` 兜底分支构造 `MessageVisibilityInput` 时**没有指纹** ⇒ 收窄判定被跳过 ⇒ **SQL 文本**（表名 / 列名，元数据级）仍进模型 prompt；**消息正文**那条路径（`fromSessionMessage`）是带指纹的 | `session_query_state` / `recent_rounds` 上没有执行时指纹列 | **T03**（存储设计） |
| 证据列表 `/evidences` | `filterVisibleEvidences` 只做资产级核对 ⇒ 被收窄查询的 `row_count` / `result_hash` 仍可见（仅哈希与行数） | 证据行没有指向消息 / 执行的外键 ⇒ 无从取当时的指纹 | **T03**（证据与执行的关联） |
| 公共示例 `createPublicExample` | 逐字复制正文、丢掉 SQL 与指纹、注册为 `is_public` ⇒ **任何登录用户**可读；因为 SQL 被丢，收窄判定**结构上无法生效** | 同上 | 当前**无生产调用点**（只有测试）⇒ 暂不可达；一旦启用必须先补来源可核性 |

另有一条**过度隔离**风险（fail-closed，不漏数据但影响面大）：执行时指纹
覆盖的是**该资产的全部** 列 / 脱敏 / 行谓词（`computePolicyVersion` 的输入），
因此哪怕给该资产**新增**一列可见权限，历史回答也会被判成「范围已收窄」⇒
批量隔离。本批把该判定扩展到三条交付面 ⇒ 授权churn 的影响面同步放大。
「指纹只覆盖 SQL 实际用到的列」属契约层改动，随 **T03** 一并裁决。

## 未做（决策项 / 后续批次）

- **unknown 的放行行为未改**：沿用 T01 决策（推开会隔离全部存量历史，需业务
  确认追溯强度）。本批只把 unknown **标记出来**。
- **残余的三个交付面**（续问元数据 / 证据哈希 / 公共示例）与「指纹只覆盖
  实到列」的契约改动：见上节「残余面」，随 T03 收口。
- **制度解释的结构化落库**：属 T03（存储设计）/ T04（记录事实）/ T05（定位原文）
  的范围 —— 本批只把「它从未落库」钉成断言，不提前设计新表。
- **`evidence` ↔ 消息的关联**：属 T03 的存储设计（新增外键 / 执行号），本批不动。
- **多步的逐步指纹**：行级单指纹覆盖不了全部步骤 ⇒ 现状即 unknown；
  逐步指纹需要执行号（契约里已预留 `execution_id`，随 T03 落地）。
- **前端不消费** `policyStatus`（与 `policyFingerprint` 同款，纯服务端判据）。

## 工作包信息

```
工作包  P1-03.T02 复现旧链路
基线     main d4dfb459（PR #191 已合）；分支 feat/p103-t02-legacy-baseline
验证     11 + 3 + 7 单测，7 集成；T01/P0-09/C05/chat/历史/文档问答回归全绿
迁移     无（0209 已在 main）
```
