# Q4-B01 · rollback

## 1. 本包无产品改动 ⇒ 回退 = 撤掉本目录

| 项 | 说明 |
|---|---|
| 代码改动 | **无**。本包只在 `Harness/changes/2026-12-31-q4-b01-health-probe-gate/` 下新增 6 个 Markdown 文件 |
| 生产代码 / `.github/workflows/` / `.github/ci-core-test-set.json` / `baseline.csv` | **均未改** |
| 数据 | **未写 5433**；仅在 5434 的本包专用库 `qa_metadata_test_q4b01` 与一次性隔离实例（5435）上做过测试库清理（TRUNCATE 级），**不涉及任何生产数据** |

回退命令：

```
git revert <本包提交 SHA>          # 或
git rm -r Harness/changes/2026-12-31-q4-b01-health-probe-gate
```

## 2. 若结论需要回退（本包结论被推翻时的处置）

本包**不产生任何可执行变更**，因此没有「回退后行为改变」的风险面。
若主控判定本包的结论有误，受影响的是**证据本身**，处置是：

| 被质疑的结论 | 回退/更正动作 |
|---|---|
| 「整轮 CI 9/9 全绿」 | 重跑 `gh run view 52864739358 --json jobs`（run id 永久可查） |
| 「分片 3 执行了该用例」 | 重新下载制品 `qa-perf-integration-52864739358-1-3`，核对 `phases.jsonl` 的 `outcome` |
| 「exit 5 属净丢失，非藏失败」 | 重读 check-run `163684396306` 的 `output.summary` 原文 |
| 「下一 PR 不触发 exit 6」 | 重跑只读复算（§5.2 的两条命令），并以**该 PR 实际派发时**的基线 run 为准 |
| 「baseline.csv 陈旧」 | 重跑 §5.3 的复算命令；若基线包已重算，则以重算后的表为准 |

## 3. 一次性隔离实例的清理

本包为复现 CI 的「规范库名 `qa_metadata_test`」口径，自起了一个**一次性** PostgreSQL 容器：

```
docker run -d --name q4b01-pg-iso -p 5435:5432 \
  -e POSTGRES_USER=… -e POSTGRES_PASSWORD=… -e POSTGRES_DB=qa_metadata_test \
  postgres:16-alpine
```

清理：

```
docker rm -f q4b01-pg-iso
```

⚠️ 该容器**只承载测试数据**（alembic upgrade head 建的空 schema + 用例写入的行），
删掉即彻底消失，**不涉及任何其它包的数据**。
⚠️ **不得**用本容器去清 `qa_metadata_test`（5434 上那个）：那是别的包在用的库。

## 4. 不得回退 / 不得动的项

| 项 | 原因 |
|---|---|
| `.github/workflows/ci.yml` 的 `QA_TEST_PG_RESET: selective` | 本包**没有**改动它，也不建议回退 —— 它是 #403 已合入 main 的成果；回退会重新引入 PG 压测抖动（基线 run `52700568955` 的 9 探针同时超 5s 即其后果） |
| `backend/alembic/versions/0235_business_object_release_publication.py` | 同上；且 5433 已由 B01-F1 应用 0235（该包 `summary.md` §3.1 有应用记录），回退迁移需环境方授权 + 先 downgrade |
| `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` | 本包**未改**；是否重算由批次末基线包决定（缺口 #24） |
| `.github/ci-core-test-set.json` | 判据文件，本包**不得改**（按批次末统一入集） |
| 5433（dev/prod 同库） | 本包**全程未连**，无回退需求 |

## 5. 回退判据（不适用，但登记）

本包无变更 ⇒ 无「行为回归」需要回退。
若出现下列情形，视为**本包的取证有误**而非系统有误，按 §2 更正证据：

- run `52864739358` 的某个 CI job 实际不是 `success`
- 制品 `qa-perf-integration-52864739358-1-3` 中该用例的 `outcome` 不是 `passed`
- check-run `163684396306` 的 `output.summary` 与本包引用的原文不符
