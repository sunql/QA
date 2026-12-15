# P0-09 V1.2 设计（增量 · 唯一改动归属）

## 1. 改动清单

| 文件 | 改动 | 对应 |
|---|---|---|
| `backend/app/services/session_fork_service.py` | 复制前按 `HistoryVisibility` 逐条过滤（不可见 ⇒ 中性占位 + 清空 SQL/图/引用/计划/步骤/trace）；全部不可见 ⇒ 受控无结果；副本写入与归属登记**同一事务** | T02 / T03 / X01 |
| `backend/app/services/session_ownership_service.py` | 新增 `claimSessionOwnershipInSession(session, ...)`：同并发语义、**不自行 commit** ⇒ 调用方把「写内容 + 登记归属」放进一个事务 | T03 / X01 |
| `backend/app/services/export_delivery_recheck.py`（新） | `recheckExportDelivery`：交付前用本次交付**实际依赖的资产**逐个复核（asset ⇒ 完整资产键；legacy ⇒ 裸表名；解析不出 ⇒ fail-closed） | T02 / J05 / X02 |
| `backend/app/api/v1/session.py` | 导出路由在 `builder.build` 之后、返回之前调用复核；fork 路由传入 `user=_user`（逐条过滤需要主体） | T02 / J05 / X02 |
| `backend/app/tests/integration/test_p0_09_batch1_recheck.py`（新） | 5 条验收（复制可见性 ×2、复制原子性、并发隔离、PDF 交付前复核） | T02/T03/X01/X02 |

**无迁移、无数据写入、无接口契约变化。**

## 2. 关键口径

### 2.1 复制（fork）

- **可见性求值器复用**：`HistoryVisibility`（`/messages`、PDF 导出、续问上下文、
  证据过滤共用）⇒ 复制与页面所见**同一份可见集合**；`user` 缺省 ⇒ 不判。
- **不可见的 assistant 行**：副本写 `ISOLATED_HISTORY_CONTENT` 占位，并清空
  `sql_generated` / `citations` / `chart_type` / `chart_option` / `table_option` /
  `visual_rationale` / `query_plan` / `steps_snapshot` / `agent_trace`。
- **源会话零改动**（只 SELECT）。
- **全部不可见** ⇒ `copiedMessages=0` ⇒ 路由 404（不建空副本、不写归属）。
- **原子性**：消息行 + 归属登记在**同一事务**，一次 commit；失败整体回滚。

### 2.2 PDF 交付前复核

- 复核对象 = **payload 实际携带的 SQL**（空 SQL 的占位轮次不参与）⇒ 不误伤
  无可核对依赖的会话。
- asset 模式用**完整资产键**（`canonicalAssetKey`：库/owner/类型/名）逐字段比对；
  legacy 模式用裸表名集合。
- **引用无法唯一解析**（同名歧义 / 目录缺失）⇒ 503 fail-closed，不交付字节。
- 身份不可解析（stub / anonymous）⇒ 与**生成前**复核同口径（只做版本健康检查），
  避免同一请求两处标准不一致。
- 复核通过后才取文件名流水 ⇒ 被拒的导出不消耗 `pdf_export_seq`。

## 3. 兼容与边界

- `claimSessionOwnership`（独立短会话 + 自行 commit）保留给既有写入口
  （chat / doc_qa / wiki_qa / 公共示例），行为**不变**；新函数只服务复制。
- 复制仍**不带** `session_token_usage` / `session_query_state` / 模型遥测（既有口径）。
- 本批**不**实现「治理角色与普通管理员分开」（仓库 RBAC 仅 `admin`）—— 见
  `summary.md` 待决 1。
- 本批**不**修改 `.github/ci-core-test-set.json`（仅 P0-06 维护）。


---

## 5. 与 P1-03.T02 的契约对齐（合并期发现并修正）

CI 在 #202 上跑出 `test_p103_t02_legacy_baseline.py::test_forked_copy_inherits_execution_snapshot`
失败（`NoResultFound`）—— 本包的 fork 过滤与 **P1-03（已并入 main）** 的契约冲突：

| 契约 | 要求 |
|---|---|
| P1-03.T02 | fork 副本**保留** assistant 行，继承执行时指纹；副本不复制 `session_query_state` ⇒ 读时无数据源归因 ⇒ 隔离 + `policy_status=unknown` |
| 本包初版 | 不可见的 assistant 行**整行不复制** ⇒ 副本里没有 assistant 行 ⇒ 读端点无法表达「已隔离」，且丢掉了依赖证据 |

**修正后的口径**（两条契约同时满足）：

- 不可见的 assistant 行**仍被复制**，但正文写中性占位 `ISOLATED_HISTORY_CONTENT`；
- **清空**图表 / 明细表 / 引用 / 计划 / 步骤快照 / 执行轨迹（不泄露图表与旧摘要）；
- **保留** `sql_generated` 与执行时指纹（`policy_fingerprint` / `policy_version` /
  `policy_assets`）—— 它们是让「已隔离」**可复核**的依赖证据，也是 P1-03 用例
  断言的对象；
- 「全部回答当前不可见」**不再**返回 404（副本仍建，只是全部为占位）—— 与 P1-03
  契约一致；404 只保留给「源会话没有消息」的既有口径。
