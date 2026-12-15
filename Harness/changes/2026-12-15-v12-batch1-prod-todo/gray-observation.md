# 灰度观测清单（V1.2 批次 1 部署后）

> 2026-12-15 · 用途：生产部署 V1.2 批次 1（#197–#204）之后的**观测项**与**判读阈值**。
> 全部查询**只读**。在生产机上用：
> `docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "…"'`。
> ⚠️ 输出会含业务内容，**入档前脱敏**。

## 0. 观测窗口

- 部署后 **0–30 分钟**：全部为 0 或与基线同量级即可（此窗口主要是「有没有立刻炸」）。
- 部署后 **24 小时 / 72 小时**：看趋势项（下表标「趋势」的），重点是**新出现的非 0**。
- 任一「**硬红线**」项在 24 小时内非 0 ⇒ **回滚评估**（不是立刻回滚，先看 §3）。

---

## 1. 硬红线（出现即需处理）

| # | 观测项 | 查询 | 期望 | 含义 |
|---|---|---|---|---|
| R1 | 启用调度缺执行身份 | 见 §2.1 | **= 0** | 非 0 ⇒ 该批调度被**静默跳过**（fail-closed），业务以为在跑其实没跑 |
| R2 | 索引批次 FAILED 的失败码分布 | 见 §2.2 | `INDEX_V2_PUBLISH_CHUNK_MISMATCH` / `INDEX_V2_PUBLISH_SURPLUS_ROWS` **= 0** | 非 0 ⇒ 归属核验把**污染候选**拦住了（这是设计中的拦截，但若持续非 0 说明文档/版本数据有问题） |
| R3 | 导出交付被拒 | 后端日志 `grep -c "export_delivery\|recheckExportDelivery"` + 响应码 | 出现 403/503 且**响应体无 PDF 字节** = 正确；出现「403 但仍返回字节」= 缺陷 | P0-09 J05/X02 的核心不变量 |
| R4 | 副本无归属登记 | 见 §2.3 | **= 0** | 非 0 ⇒ 出现「有消息无归属」的孤立副本（原子性回归） |
| R5 | 越权命中（应 0） | 后端日志 `grep -iE "HISTORY_POLICY_NARROWED\|敏感表访问被拒\|data_access_guard"` 计数 | 抽查后**每一条都能对应一次真实撤权/授权变更** | 无法解释的命中 ⇒ 守卫误判或被绕过 |

## 2. 查询（只读）

### 2.1 启用调度缺执行身份（R1）

```sql
SELECT
  count(*) FILTER (WHERE s.user_id IS NULL)                    AS null_identity,
  count(*) FILTER (WHERE s.user_id IS NOT NULL AND u.id IS NULL) AS invalid_user,
  count(*) FILTER (WHERE s.user_id IS NOT NULL AND u.enabled = false) AS disabled_user
FROM agent_schedule s
LEFT JOIN users u ON u.id = s.user_id
WHERE s.is_active = true;
```

- `null_identity` + `invalid_user` + `disabled_user` **必须为 0** ⇒ 否则按 `prod-todo-runbook.md` §1 走核对与补录。
- 口径：`agent_schedule.user_id` 为 NULL ⇒ 调度器跳过该次执行并告警（不放行 system 作用域）。

### 2.2 索引批次状态（R2）

```sql
SELECT state, coalesce(error_code,'-') AS error_code, count(*)
FROM document_index_run
WHERE created_time > now() - interval '24 hours'
GROUP BY 1,2 ORDER BY 1,2;
```

- 关注：`FAILED` 行按 `error_code` 聚合；`INDEX_V2_PUBLISH_CHUNK_MISMATCH` / `INDEX_V2_PUBLISH_SURPLUS_ROWS`
  持续非 0 ⇒ 查对应 `document_version` 的 chunk 归属（文档 ID / 版本 ID 是否被写错）。
- 正常态：`WRITTEN`（待核）→ `VERIFIED`（可发布）→ `RETIRED`（被新批次取代）。
  `WRITING` 长期滞留 ⇒ Worker 租约未回收（清扫有年龄门槛，勿手删）。

### 2.3 副本归属完整性（R4）

```sql
SELECT o.source, count(*) AS owned_sessions
FROM session_ownership o GROUP BY o.source;

-- 孤立副本：有消息但没有归属登记
SELECT m.session_id, count(*)
FROM session_message m
LEFT JOIN session_ownership o ON o.session_id = m.session_id
WHERE o.session_id IS NULL
GROUP BY 1 LIMIT 20;
```

- 第二个查询**恒应为 0 行**。非 0 ⇒ 原子性回归（登记与写入不在同一事务）。
- `source='fork'` 的会话是用户主动复制的个人副本（正常增长）。

### 2.4 历史隔离占位（趋势项）

```sql
SELECT date_trunc('hour', created_time) AS h, count(*)
FROM session_message
WHERE content = '该回答依赖的数据权限已变更，内容已隔离；如需继续，请重新发起查询。'
  AND created_time > now() - interval '24 hours'
GROUP BY 1 ORDER BY 1;
```

- 判读：**与撤权动作对得上**（撤权一次 ⇒ 相关回答被隔离若干条）。
- 突然成百上千 ⇒ 可能是**误判**：策略指纹比对把「策略版本变化」误当成「收窄」。
  对照 `permission_policy_version` 的 `version` 变化时点。

### 2.5 权限策略版本与缓存（趋势项）

```sql
SELECT scope_key, version, updated_time
FROM permission_policy_version ORDER BY updated_time DESC LIMIT 20;
```

- 每次授权/撤权应让对应 `scope_key` 的 `version` **单调递增**。
- 版本不变但权限已改 ⇒ 缓存未失效（P0-07 传播链问题）；此时撤权**不会**即时生效。

### 2.6 资产授权与资产声明（R1 配套）

```sql
SELECT count(*) FROM data_permission_asset_grant;
SELECT count(*) FROM data_permission_asset_claim;
```

- 与部署前基线比较：授权数**只应增不应减**（除非确有撤权）。
- 授权数骤减 ⇒ 有误删/迁移回滚问题。

## 3. 回滚评估触发条件（不是自动回滚）

同时满足以下两条时，走 `Harness/changes/<日期>-release-<标识>/runbook.md` 的回滚流程：

1. §1 的**任一硬红线**在 24 小时窗口内持续非 0；
2. 业务侧出现可归因的功能不可用（聊天不可答 / 调度不执行 / 文档检索不到）。

**只有统计异常、没有业务影响** ⇒ 先定位再决定，不直接回滚。

## 4. 与灰度有关的两个已知坑

1. **worker 必须与 backend 同镜像**：换镜像时若只 recreate backend，`agent-orchestration-worker`
   会跑旧代码 ⇒ 编排类功能「任意查询都超时」（DB、网络、SQL 全正常，极难自查）。
   判据：`docker inspect qa-backend qa-agent-orchestration-worker --format '{{.Image}}'` 两行必须相同。
2. **`.env` 只在 create 时注入**：改开关/口令后 `restart` 无效，必须 `--force-recreate`。
