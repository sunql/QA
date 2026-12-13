# P0-09 B5（= T02）历史内容一致性 — 四个入口共用一份「当前可见消息集合」

任务书 T02：

> 从 api/v1/session.py 的消息读取和 PDF 导出反查 buildExportPayload，再跟踪
> chat.py、evidences.py 与普通、流式续问。评估统一生成当前可见消息集合，
> 覆盖图表、引用、附件和多步结果。
>
> 必须交付的验证依据：同一会话部分撤权后四入口对照，导出生成与交付之间
> 撤权的时序测试。

## 结论先行

P0-08 的逐条隔离原先只接在 `GET /messages` 一个入口上 ⇒ 同一会话出现
「页面看不到、导出/续问/证据却看得到」：

| 入口 | 修复前 |
|---|---|
| 历史回放 `/messages` | 已隔离（P0-08 C05） |
| PDF 导出 | **直出** SQL / 图表 / 多步快照 |
| 续问上下文 | **直出**服务端历史 + `session_query_state` 的上一轮 SQL / 计划 / 历史轮次 |
| 证据列表 | 仅会话级复核（部分撤权照出 SQL 原文 + 结果哈希） |

修复后四个入口都由 `history_visibility.HistoryVisibility` 求值，J02 场景
（只授权 PURCHASE、会话里还有 FINANCE 同名表的回答）四入口一致隐藏。

## 变更清单

| 文件 | 内容 |
|---|---|
| `backend/app/services/history_visibility.py`（新） | 统一求值器：`HistoryVisibility.build/isVisible`、`MessageVisibilityInput`、`isolateUnverifiableHistory`、`stateForPrompt`（续问状态）、`filterVisibleEvidences`（证据行） |
| `backend/app/services/session_access_revalidation.py` | 逐条隔离逻辑搬走，保留会话级 `revalidateSessionReadAccess` 与兼容再导出 |
| `backend/app/services/session_history_service.py` | `buildExportPayload(..., user=)`：失权回答整轮替换为中性占位并清空 SQL/图/分节/用量；单条导出失权回答 ⇒ ValueError（404） |
| `backend/app/services/chat_context.py` / `chat_service.py` | `_loadRecentRounds(user=)` 过滤失权 assistant；`stateForPrompt` 摘掉失权的上一轮问题/计划/SQL/结果列/历史轮次 |
| `backend/app/services/rag_qa_service.py` / `wiki_qa_service.py` | `load_history(user=)` 按引用可见性过滤 |
| `backend/app/api/v1/evidences.py` | 两个列表端点 + **详情端点**按 SQL 逐行复核隐藏失权证据（详情隐藏 ⇒ 404；`total` 扣掉本页隐藏数） |
| `backend/app/services/recall_datasource_filter.py` | **B5 发现的阻塞缺陷**：asset 模式只读 legacy 授权集 ⇒ 候选类被全滤掉、chat 不可用；新增 `filterClassesByAssetKeys`（召回层收窄，非安全边界）；`currentScope()` 空值保护 |
| `backend/app/services/session_history_service.py`（追加） | 历史面板 `last_answer_preview`：最后一条 assistant 失权 ⇒ 预览替换为占位（审查 H-2） |
| `backend/app/services/pdf_export_service.py` / `chart_image_validation.py` | `ChatExportTurn.hidden`；被隔离轮次拒绝前端回传位图（审查 LOW-1） |
| `backend/app/services/history_visibility.py`（追加） | legacy 模式证据/多步同样逐行复核；请求级授权快照（每数据源一次权威读，避免逐条新开会话）；`stateForPrompt` 以最后一条 assistant 消息为准 |
| `backend/app/tests/integration/test_p0_09_t02_visible_history.py`（新） | 四入口对照 + 证据详情 + 历史面板预览 + legacy 部分撤权/多步 + 单条导出 404 + 全部撤权 403（**10 条**） |
| `backend/app/tests/unit/test_history_visibility_state.py`（新） | 续问状态：失权 `last_sql` 整块摘除、`recent_rounds` 逐条剔除、无身份原样、多步（`last_sql=NULL`）以最后一条 assistant 为准（**5 条**） |
| `backend/app/tests/unit/test_recall_table_acl.py` / `test_pdf_export_charts.py` | +3 条 asset 召回过滤；+1 条隐藏轮拒绝位图 |

## 语义边界（有意保留）

- **无身份 / admin**：与原 C05 同口径，不做逐条过滤（`dbUserId` 为空无法重算；
  admin 保持跨用户视角）。
- **legacy 模式**：召回路径逐字不变；消息/证据的逐行复核在 legacy 下同样生效
  （默认模式也必须挡部分撤权 —— 安全审查 H-3）。
- **行列收窄后的回放**：仍需执行期策略指纹（`policy_fingerprint`）→ B6；本批
  只保证「资产是否仍然授权」这一维度四入口一致。
- **导出生成与交付之间撤权**：导出是单请求「生成即返回」，复核发生在生成前；
  测试覆盖「撤权后导出 403 且不产出 PDF」。两段式交付闸（`SensitiveArtifactRegistry`）
  仍无生产调用方。
