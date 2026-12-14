# P0-08 V1.2 设计（增量 · 唯一改动归属）

## 1. 改动归属

本批唯一代码改动：**列表预览按调用者归属过滤**（修复 T03/C03 混合归属预览泄露）。

### 修复前（缺陷）

- `SessionHistoryService._buildLastMessageContentMap` 以 `MAX(id)` 取
  「每会话最后一条 user/assistant 消息」回填 `lastQuestion` / `lastAnswerPreview`；
  `agg` 已按 `user_id=viewer` 过滤会话，但预览查询没有 owner 条件 ⇒
  混合归属会话（如甲、乙都写入过）下，甲能看到乙最后写入的问题/回答。
- `TokenUsageService.listSessions` 的 `lastQuestion` 预览同理：`max(id)` 子查询
  跨 owner 取最后一条 user 消息。
- `SessionHistoryService._hiddenLastAnswerSessions` 也以跨 owner 的最大 assistant id
  做可见性判定；改为非 admin 只看本人最后一条 assistant，与预览同口径。

### 修复后（最小改动）

- `backend/app/services/session_history_service.py`
  - `_buildLastMessageContentMap(..., viewerUserId, viewerIsAdmin)`：
    非 admin 在 `max(id)` 子查询内加 `SessionMessage.user_id == viewerUserId`；
    `viewerUserId is None` 直接返回 `{}`（与列表空集一致）。
  - `listChatSessions` 调用点传入 `viewerUserId` / `viewerIsAdmin`。
  - `_hiddenLastAnswerSessions`：非 admin 在 `max(id)` 子查询内加
    `SessionMessage.user_id == user.userId`。
- `backend/app/services/token_usage_service.py`
  - `listSessions`：非 admin 在 `max(id)` 子查询内加
    `SessionMessage.user_id == viewerUserId`（**必须在子查询内**；先取他人 max id
    再在外层过滤会得到 null）。

### 兼容性

- 本人会话、无主会话、他人会话、公共示例、管理员视图：行为不变（原有测试全绿）。
- 无接口契约变化、无迁移、无数据写入。
- 概览/看板（`GET /sessions`）在混合归属会话上 `lastQuestion` 改为只显示本人提问；
  `total_*` 统计仍为会话级聚合（既有口径，不在本批改动）。

## 2. 本批未改（复用/既有实现）

- 归属守卫、原子认领、公共示例只读、管理员 SESSION_ACCESS 审计（P0-09 T03 已交付）。
- 回填/回退服务与 CLI：本批仅在隔离库执行 dry-run / apply ×2 / 人工修订 /
  rollback 演练并产出 `ownership-dry-run.csv` 与 `batch-restore.md`，未改代码。
- 搜索面（`/chat/suggest`）与列表面（`/chat-history`、`/sessions`、首页 recentQuestions）
  归属过滤沿用既有实现；本批补分页与预览测试。

## 3. 已知边界 / 待决

| 项 | 状态 | 说明 |
|---|---|---|
| 治理授权与普通管理员分开（T05） | 后置/待决 | 仓库 RBAC 只有 `admin`；公共示例创建 `createPublicExample` 无 HTTP 入口（仅服务层）。如需独立治理角色/授权记录，属 RBAC 与公共示例入口设计，另包决策 |
| 组织归属自动分配 | 沿用既有待决 | `organization` 分类只登记、默认不落库；需成员授权指定归属者 |
| 生产存量回填 | 未执行（禁止） | 仅隔离测试库演练；生产回填/回退由运维按批准流程执行 |
| 管理员读取无主/混合/他人会话的授权依据 | 沿用既有 | `admin` + `SESSION_ACCESS` 审计；无主会话审计写失败 ⇒ fail-closed 503（已有测试） |
