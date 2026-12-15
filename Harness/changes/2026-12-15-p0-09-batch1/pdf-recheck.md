# P0-09 PDF 导出交付前复核（J05 / X02）

> 覆盖任务书 T02「PDF 在 build 后、响应交付前重验确切依赖，权限变化放弃旧字节」
> 与 J05 / X02。

## 1. 问题（RED 实证）

导出是「生成即返回」的一次请求，但 **build 与交付之间存在窗口**：

```
revalidateSessionDataAccess (生成前)  →  buildExportPayload  →  builder.build (可能耗时)  →  返回字节
```

此前**只在生成前复核一次**。窗口内发生撤权时，那次复核的结论已经过期 ⇒
仍会把**按旧授权算出的 PDF 字节**交付给用户。

RED（修复前）：`test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes`
失败 —— payload 构造后撤权，响应仍是 **200** 且**含 PDF 字节**（`%PDF-` 开头）。

## 2. 修复

新增 `backend/app/services/export_delivery_recheck.py`：

- `recheckExportDelivery(session, sessionId=..., userId=..., sqls=[...])`
  —— 用**本次交付实际依赖的资产**（payload 里每条回答的 SQL）逐个核对：
  - **asset 模式**：SQL → 完整资产键（`canonicalAssetKey`，含库/owner/类型/名）
    → 与有效授权集逐字段比对（`resolveEffectiveAssets`）；
  - **legacy 模式**：裸表名集合比对（`extractReferencedTables`）；
  - **引用无法唯一解析**（同名歧义 / 目录缺失）⇒ **fail-closed**（503，不交付）；
  - 数据源未启用表级 ACL ⇒ 不收紧（与执行层同序）；
  - 会话未绑定数据源 / 身份不可解析 ⇒ 只做权威版本健康检查（与**生成前**那次
    复核同口径，避免同一请求两处标准不一致）。
- 路由（`api/v1/session.py::exportSessionPdf`）在 `builder.build(payload)` **之后**、
  返回 `Response` **之前**调用它：
  - 复核不通过 ⇒ 抛 `TableAccessDenied`（403 失权）或 `TableAclUnavailable`
    （503 权威不可用）⇒ **响应体不含任何 PDF 字节**；
  - 复核通过后才取文件名流水（`pdf_export_seq`）——避免被拒的导出消耗流水号。

## 3. 复跑结果

| 用例 | 结果 |
|---|---|
| `test_x02_export_revoked_between_build_and_delivery_delivers_no_bytes` | PASS（403 且无 `%PDF-` 字节） |
| `test_p0_09_t02_visible_history.py`（导出与其他三入口一致性，14 条） | PASS |
| `test_session_guard_api.py`（导出归属矩阵，25 条） | PASS |
| `test_export_pdf_api.py` | PASS |

## 4. 边界

- 本复核是**交付时刻**的第二道闸；生成前那次复核（`revalidateSessionDataAccess`）
  保留 —— 两道闸都必要：前者防「生成前就失权」，后者防「生成窗口内失权」。
- 复核粒度 = 本次 payload 实际携带的 SQL（不含空 SQL 的占位轮次）⇒ 不误伤
  「无可核对依赖」的会话。
- 「已生成未领取」的**两段式**交付（`SensitiveArtifactRegistry.register/claim`）
  仍由 P0-07 的交付台账负责，本包不重复实现。
