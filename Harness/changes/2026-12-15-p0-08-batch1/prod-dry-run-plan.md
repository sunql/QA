# P0-08 生产只读 dry-run 排期方案（未执行）

> 状态：**待排期 / 未执行**。生产命令由运维/用户在维护窗口执行；本包不执行生产
> 回填、不修改生产数据。`dry-run` 只读（CLI 仅 `SELECT`，不写任何表）。

## 1. 目的

拿到生产存量会话的归属分类真实计数（`personal / organization / public /
unknown / conflict`，互斥且之和 = 总数），作为后续是否批准 `apply` 的依据。
**只做 dry-run，不执行 apply / rollback。**

## 2. 前置（只读核对）

1. 确认当前后台容器是 `qa-backend` 且镜像包含
   `scripts/session_ownership_backfill.py`（镜像构建 `COPY backend/ ./` 已含 `scripts/`）。
2. 记录当前入库版本（只读）：

   ```bash
   docker exec qa-backend alembic current
   ```

   期望含 `0205` 及以上（`session_ownership` 等表存在）。
3. 查三层表的会话规模（只读，估算 dry-run 耗时；dry-run 按会话有 N+1 查询）：

   ```bash
   docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
     SELECT (SELECT count(DISTINCT session_id) FROM session_message) AS msg_sessions,
            (SELECT count(DISTINCT session_id) FROM session_token_usage) AS usage_sessions,
            (SELECT count(DISTINCT session_id) FROM session_query_state) AS state_sessions,
            (SELECT count(*) FROM session_ownership) AS ownership_rows;"'
   ```

   若会话量很大（如 > 数万），优先改为在生产副本/只读恢复库上跑（避免影响在线）。

## 3. 执行（维护窗口，只读）

```bash
# 输出文件落在容器 /tmp，随后 docker cp 到宿主机备份目录（复用 prod 备份目录）
docker exec qa-backend python -m scripts.session_ownership_backfill dry-run \
  --output /tmp/p008_dry_run.json

docker cp qa-backend:/tmp/p008_dry_run.json \
  "/opt/qa-system/backups/p008_dry_run_$(date +%Y%m%d_%H%M).json"

# 回显核对（JSON 只含脱敏 sessionId 与计数，不含正文/用户名/凭据）
cat "/opt/qa-system/backups/p008_dry_run_$(date +%Y%m%d_%H%M).json"
```

若生产环境 `qa_compose` 包装函数可用，也可在宿主机直接运行同命令（等价）：

```bash
qa_compose exec -T backend python -m scripts.session_ownership_backfill dry-run \
  --output /tmp/p008_dry_run.json
```

### 停止条件

- 命令非 0 退出 / 连接失败 / JSON 缺 `counts` 或 `sessions` ⇒ 停止并保留日志；
- 发现 `total != sum(counts)` ⇒ 停止并回报（本批脚本按互斥分类累加，正常应相等）；
- 出现连接串/正文/用户名泄露到输出 ⇒ 停止并脱敏后回报。

## 4. 期望输出与决策口径

输出 JSON 结构（见隔离库样本 `evidence/dry-run.json`）：

```json
{
  "counts": {"personal": 0, "organization": 0, "public": 0, "unknown": 0, "conflict": 0},
  "total": 0,
  "sessions": [{"sessionId": "<sha256前12位>", "classification": "personal"}]
}
```

决策口径（不在本次窗口执行）：

| 分类 | 建议处置 |
|---|---|
| `personal` | 唯一可信归属；可作为后续单独的 `apply` 候选（需另开审批窗口 + 先备份） |
| `organization` | 维持隔离；不自动分配（需组织 ACL 决策归属者） |
| `public` | 公共示例副本，保持只读现状 |
| `unknown` | 保留隔离；列出待治理清单（人工确认后才可处理） |
| `conflict` | 保留隔离；列入待治理/复核清单 |

**本窗口结束即止：不跑 `apply`、不跑 `rollback`、不改任何表。**

## 5. 留档

- 将 dry-run JSON 复制到 `Harness/changes/2026-12-15-p0-08-batch1/evidence/prod-dry-run-<日期>.json`
  （脱敏样本，仅计数与脱敏 id）。
- 在本记录追加执行时间、执行人、退出码、计数与环境别名。
- 若后续批准回填：单独建窗口，先 `pg_dump` 备份，再 `apply --operator ... --i-understand --allow-non-test`，
  记录 batchId 并按 `batch-restore.md` 准备回退。
