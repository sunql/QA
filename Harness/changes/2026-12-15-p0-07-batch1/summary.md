# P0-07 权限撤销与缓存 — V1.2 批次汇总

## 工作包信息

```
工作包  P0-07 权限撤销与缓存（派单序号 04/09，V1.2 增量）
基线    origin/main 6edf8468（计划审查基线 d4dfb459）
分支    feat/p0-07-revocation（未 push、未合并；任务书限制）
结论    代码可交接；V1.2 交付物齐全；生产观测与 P0-09 导出窗口验证另行进行
```

## 实际改动文件

| 文件 | 改动 |
|---|---|
| `backend/app/services/pending_delivery_query.py` | 业务结果缓存 key 增补身份指纹（user/roles/orgs/username）；`clearPendingResultCache()` |
| `backend/app/services/permission_cache_monitor.py` | 默认失效回调同时清空已加载的待结果缓存 |
| `backend/app/tests/integration/test_p0_07_acceptance.py` | + X01（慢读中途撤权）、X02（跨身份不共用缓存） |
| `backend/app/tests/integration/p007_barrier_fixture.py`（新） | 可复用撤权屏障测试夹具（交 P0-09） |

无迁移、无数据写入、无接口契约变化。

## 未重写的现有能力（复用）

统一版本表/事务 bump+notify、LISTEN+1s 周期核对、表级授权 2s 版本绑定缓存、
敏感交付复核与 artifact 台账、跨进程 worker 与延迟量化、phase-a 全部 T01–T08/C01–C06。

## 测试结果

| 集合 | 结果 |
|---|---|
| P0-07 验收（13 条，含 X01/X02）+ 相关单测 51 条 | **64 passed**（exit 0） |
| 任务书起始回归（table_acl_e2e + p0_08_c05） | **16 passed**（exit 0） |
| pending delivery summary API | **15 passed**（exit 0） |
| 定向覆盖率（pending_delivery_query，单测子集） | 51 passed；**96%** |
| `git diff --check` | exit 0 |

## 专项交付物

| 文件 | 内容 |
|---|---|
| `propagation.csv` | T06 三场景 90 样本（normal / lost_notification / reconnect；含 a_pid/b_pid、版本、延迟、监听状态） |
| `cache-scope.md` | 缓存/状态清单、key 维度、失效条件、退出清理、版本粒度与指纹边界 |
| `delivery-timeline.md` | 交付屏障时间线、故障样本、无缓存回退与 P0-09 夹具交接 |
| `evidence/propagation-summary.json` | T06 汇总（max/P95/mean/timeouts） |
| `backend/app/tests/integration/p007_barrier_fixture.py` | P0-09 可复用撤权屏障夹具 |

## 向 P0-09 交接

- 导出生成与领取之间撤权请直接使用 `p007_barrier_fixture.py`：
  `revokeSubjectGrants` → `assertSensitiveCheckBlocked` / `assertArtifactClaimBlocked`；
  不重复实现会话导出或另建台账。
- 撤权传播 ≤5s（实测 max 1037.60ms）；权威库不可用返回 503；监听不健康自动走权威读。

## 未解除阻塞 / 待决

1. **会话 PDF 生成窗口内撤权**（P0-09 J05/X02/X03）：实现属 P0-09，本包仅提供夹具与锚点。
2. **生产观测**：真实环境监听健康率与传播延迟待上线后采集。
3. **CI 全量门禁**：本包未 push；合并后由 CI 运行。
