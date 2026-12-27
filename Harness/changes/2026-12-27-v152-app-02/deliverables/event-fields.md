# APP-02 运行关联键与事件字段（交接 D3 · OPS-01）

APP-02 只**透传/展示**以下服务端字段，不自建用量聚合、不在首页重复采集用量；重复渲染与恢复不增计运行。

## 1. 应用入口事件字段（建议 D3 统计消费）

| 字段 | 来源 | 说明 |
|---|---|---|
| `appKey` | resolve / session / run / directory item | 稳定应用键（路径参数按 `encodeURIComponent` 编码） |
| `versionNo` | resolve / session / run / directory item | 服务端裁决的版本号（灰度命中为灰度版本号） |
| `manifestDigest` | resolve / session / run | 版本摘要；`resolve == session == run` 同一快照；变更以服务端实际结果为准 |
| `hitType` | resolve / session | `STABLE` / `GRAY`（灰度受众命中） |
| `sessionId` | `POST /sessions` / `GET /sessions/{id}` / query | 会话快照标识；沿用既有 `ai_application_session` |
| `runId` | `POST /query` / `GET /runs/{runId}` | 每次真实查询一条运行；恢复不新增 |
| `executionId` | `run` / `evidence` | 运行执行号；重试/恢复须保留原关联 |
| `status` | run | `SUCCEEDED`（以及后端既有状态） |
| `answerStatus` | `run.result.answer.answerStatus` | `OK` / `LLM_UNAVAILABLE` / `LLM_CALL_FAILED` / `MODEL_NOT_FOUND` / `SKIPPED`（显式降级） |
| `degradation` | `run.result.runContract.degradation` | `{degraded, reasons, known}`；例：`UNIFIED_QUERY_NOT_BOUND`、`STATIC_DATASET_NO_REFRESH`、`ANSWER_LLM_UNAVAILABLE`、`SEMANTIC_RELEASE_UNBOUND` |
| `createdTime` / `finishedTime` | run / session index | ISO 时间（GET 索引只返回必要标识与时间；问题原文由 `RunRead.question` 返回，可为空不伪造） |

## 2. 运行不增计约束（APP-02 已验证）

- 应用模式只在用户实际发送时 `POST /sessions`（仅当无当前会话）→ `POST /query`（一条运行）。
- 双击/并发发送由 store `loading` 同步置位拦截：只建一次会话、只发一次 query（前端测试）。
- 恢复路径：`GET session` → `GET sessions/{id}/runs` → `GET runs/{runId}` → `GET runs/{runId}/evidence`
  全部只读；后端集成测试断言恢复前后 `ai_application_run` 行数相等（`newRunOnRestore=false`）。
- 查询结果不明（网络/超时）：按会话运行索引读取新出现的运行（`GET runs/{runId}`），**不重复 POST**。
- 版本快照：旧会话/旧运行读取沿用原版本与 `manifestDigest`；版本退役 409 显式失效。
- 显式降级不记统一成功：`run.result.runContract.degradation.degraded=true` 且 `reasons` 非空（A3 统一映射继续消费）；
  `answerStatus` 非 `OK` 时前端显示明确状态，不伪造回答。

## 3. 交接样例

- 完整关联键样例：`deliverables/run-links.csv`
- RunRead 正常/缺目标/降级/拒绝样例：`deliverables/run-samples.json`
- 访问与拒绝轨迹：`deliverables/access-trace.csv`
