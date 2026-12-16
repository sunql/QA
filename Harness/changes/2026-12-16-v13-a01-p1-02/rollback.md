# A01 · P1-02 统一知识检索接入 —— 回退（rollback）

> 分支 `feat/v13-a01-p1-02`（基点 `12699c55`，本次提交 `375798ee`）

## 1. 回退分级（**从轻到重**）

| 级别 | 动作 | 影响面 | 生效时间 | 演练 |
|---|---|---|---|---|
| **L0（首选）** | 关掉**入口旁路开关** ⇒ 入口回到旧检索路径 | 只影响该入口 | **立即**（改环境变量 + 重启进程） | ✅ 本轮已演练（§2） |
| **L1** | 关掉**本体路开关** `UNIFIED_RETRIEVAL_ONTOLOGY` | 只影响统一编排里的本体路 | 立即 | 未演练（默认关 ⇒ 等价于已关） |
| **L2** | 关掉**白名单** `UNIFIED_RETRIEVAL_USER_WHITELIST`（置空 ⇒ 恢复全量）或反之（填名单 ⇒ 收敛到人） | 全局灰度面 | 立即 | 白名单生效已在用例覆盖 |
| **L3** | `git revert 375798ee` | 回到批次 2 状态（统一编排层仍在，但**无调用方** ⇒ 等价于改造前） | 需发版 | 见 §4 |

⚠️ **L0 之所以是首选**：旁路关时，旧路径的**调用形态逐字不变**
（只传调用方本来就传的参数）⇒ 回退**不需要改代码、不需要发版**，
也**不会**改变任何权限判定（过滤仍在既有闸里）。

## 2. 回退演练（**已实测**）

演练用例：`backend/app/tests/unit/test_v13_a01_entry_cases.py::test_rollbackDrillKeepsSubjectAndPermissionOutcome`

```bash
cd backend
export TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<密码>@localhost:5433/qa_metadata_test_v13a01
export DATABASE_URL="$TEST_DATABASE_URL"
.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_v13_a01_entry_cases.py
# → 9 passed（exit 0）
```

演练内容（**同一主体、同一权限口径**）：

| 步骤 | 旁路 | 走的路径 | 结果 |
|---|---|---|---|
| 1 | `CHAT_DOC_CONTEXT_UNIFIED=1` | `unified` | 统一编排；点名了**不可见**对象 `OTHER_ENTITY:X999` ⇒ **空** |
| 2 | `CHAT_DOC_CONTEXT_UNIFIED=0` | `legacy` | 旧检索路径；**同一**点名 ⇒ **空** |

⇒ **回退不放权**：两条路径的权限结果一致（都为空），
「回退」只回退**取数口径**，不回退**授权判定**。

⚠️ **review M3 之后的加强**：统一路径里**权限口径解析失败 ⇒ fail-closed**
（空 + 降级，**不回落旧口径**）⇒ 「回退到旧路径」只在**编排层非授权类异常**时发生；
授权类异常**永远不回落**（回落 = fail-open = 越权面）。

三个入口的开关（逐入口关）：

```bash
# Chat
CHAT_DOC_CONTEXT_UNIFIED=0
# Agent 工具
AGENT_PROCUREMENT_UNIFIED=0
# API
PROCUREMENT_DOCUMENTS_UNIFIED=0
```

## 3. 回退时**要一起确认**的事项（清单）

1. `ENABLE_KNOWLEDGE_FACADE` **仍为默认关**（本包从未打开）⇒ API 组仍是 404；
2. `CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL`（既有主开关）**保持原值**
   —— 旁路开关与主开关是**两个**开关，回退只动旁路；
3. 回退后**重跑**本包的入口级用例（命令见 §2）确认旧路径口径未变；
4. 若回退发生在**统一编排已经产出证据**之后：证据只进本轮 prompt/响应，
   不落「长期口径」⇒ 回退后下一轮即恢复旧行为（无需数据修复）。

## 4. `git revert` 级回退的冲突项（**只列单**）

| 冲突项 | 说明 | 处理 |
|---|---|---|
| `backend/app/services/knowledge/unified_retrieval.py` | 批次 2 已在 main ⇒ revert 本次提交**不**影响批次 2 的 19 条用例（本次只**加**能力） | 无冲突 |
| `backend/app/services/knowledge/budget.py` / `fusion.py` | 批次 2 的既有语义被**扩展**（预算=窗口上限、稳定键加发布号） | revert 后批次 2 用例**仍绿**（本轮实测：批次 2 的 19 条 + budget + fusion 共 48 条在改造前后都绿） |
| `backend/app/services/chat_document_context.py` | 批次 2 **未动**该文件 ⇒ 无三方冲突 | 无冲突 |
| `backend/app/services/agent_tools_procurement.py` | 批次 2 未动 ⇒ 无冲突 | 无冲突 |
| `backend/app/services/chat_usage.py` | 批次 2 未动 ⇒ 无冲突 | 无冲突 |
| A02 线（`chat_service.py` / `chat_stream_query.py`） | 本包**未改** ⇒ 与 A02 **零冲突** | 无冲突 |

⇒ **本包与 A02 无同文件改动**（共享边界见总控 §4），可**分次合入**。

## 5. 数据修复

**不需要**：本包零迁移、零 DDL、零数据写入；回退只回退**代码路径**。
