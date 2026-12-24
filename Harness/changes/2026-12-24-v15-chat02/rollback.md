# CHAT-02 · 回退与恢复

## 1. 回退开关（首选，秒级、无数据副作用）

```bash
# 生产 / 测试环境：关掉新增的下钻 / 收藏 / 导出 / 分享面
export ENABLE_CHAT_ANALYSIS=false
# 重启后端进程（该开关在 create_app 时读取 Settings）
```

| 关后行为 | 说明 |
|---|---|
| 下钻、收藏写入、收藏重开、生成、下载、分享、分享解析、复制 | **404**（这个面不存在） |
| 收藏列表 / 删除、分析件列表 | **仍可用**（历史按权读取：只归属人可见） |
| 失效链接（`POST /exports/{id}/revoke`） | **仍可用**（回退时仍能作废已发放的链接） |

⚠️ 开关**默认关** ⇒ 未显式开启时本包功能**从未对外暴露**。

## 2. 失效已发放的链接（逐件作废）

```bash
# 归属人自己撤销（下载 / 分享一律 410 / 404）
POST /api/v1/chat-analysis/exports/{exportId}/revoke
```

- 撤销后：下载 ⇒ **410 Gone**；分享令牌同时作废（`share_token` 置空）；
- 撤销**不删**历史行（审计与快照保留，便于追责与复盘）。

## 3. 数据清理（可选；仅在确认无留存的必要时）

本包**零迁移** ⇒ 没有新增表 ⇒ 没有「删表」动作。可选清理：

```sql
-- 只清 CHAT-02 的收藏 / 分析件（不影响 M4 报告台账）
DELETE FROM report_instance WHERE template_code LIKE 'CHAT\_%';
-- 审计留痕（不建议删）
-- SELECT * FROM audit_log WHERE entity_type LIKE 'chat_analysis%';
```

⚠️ 清理前先确认没有人依赖这些行的**历史回看**；清理动作本身属治理写操作，
需按 `Harness/rules/权限安全.md` 的授权流程执行。

## 4. 撤销 / 回退时的正确顺序（总控 §9.4 逆序撤下）

1. **先关开关**（停止新增交付：生成 / 下载 / 分享）；
2. **再逐件失效**已发放的链接（`revoke`）；
3. **保留最新撤权与审计**（`audit_log` 的 `chat_analysis_access` / `chat_analysis_export` 行）；
4. **不要**通过「放宽权限 / 删历史 / 关测试」来规避问题。

## 5. 恢复后的复跑清单（必跑）

```bash
# 后端（本包 + 受影响者）
pytest app/tests/integration/test_v15_chat_02_analysis.py \
       app/tests/unit/test_v15_chat_02_export.py \
       app/tests/unit/test_feature_flags_two_state.py \
       app/tests/integration/test_reports_api.py
# 前端
npm test -- src/pages/__tests__/v15_chat_02.test.tsx && npx tsc -b && npm run build
```

恢复后必须重跑的关键正反例：
① 两套真值（A 2 行 60 件 / A+B 3 行 140 件）；
② 撤权负例（撤 B ⇒ 旧链接按新范围重建，不给 140 件）；
③ 权限不足 / 依赖不可用 ⇒ 拒绝或待验（不扩权、不把未知当成功）；
④ 开关两态（开 ⇒ 可用；关 ⇒ 404；历史仍可读）。

## 6. 不可撤回的部分（如实登记）

- **已交付到用户本地的副本（Excel / 报告文件）不承诺远程撤回** —— 文件一旦离站，
  系统无法回收；本包能保证的是「**不再**发放新的链接 / 新的授权件」。
- 已下载文件里的**旧汇总**（例如撤权前的 140 件）不会被「追溯修改」。

## 7. 本包未做、因而无需回退的动作

- 未改生产环境、未部署、未发版；
- 未新增迁移（无 DDL ⇒ 无 downgrade 演练）；
- 未修改 M4 报告的**数据口径**（只加了 `CHAT_` 前缀的可见性 / 审批隔离）⇒
  M4 台账既有行为逐字不变（`test_reports_api.py` 全绿）。
