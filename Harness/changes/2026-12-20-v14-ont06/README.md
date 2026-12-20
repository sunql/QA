# ONT-06 · 采购只读演示与运营验证（V1.4 第七批）归档索引

- 分支：`feat/v14-ont-06`（**未 push / 未开 PR / 未合并**）
- 基线 HEAD：`e8a82983`（任务书旧基线 `e7e1eeb0` 已过期，按实际 HEAD）
- 生产代码改动：**无**（仅测试 + 归档 + 脱敏素材）
- 迁移：**无**（alembic head 保持 `0219`）

## 六件套

| 文件 | 内容 |
|---|---|
| `baseline.md` | HEAD、复用判断、上游状态、起始回归（82 passed） |
| `design.md` | 复用边界、固定时钟、三身份权限表达、源库替身边界、绑定缺口、探针设计、迁移决定 |
| `tasks.md` | T01–T08 / C01–C12 对照表 + 新增文件与 **CI 基线重算声明** |
| `verification.md` | 命令、退出码、收集/通过数、替身边界、证据索引、缺口复现记录 |
| `rollback.md` | 可回退面、回退步骤、异常分类/责任包/复测节点 |
| `summary.md` | 已复用 / 仅补测 / 实际修改 / 真实阻塞；可交接 / 可验收 / 可启用结论 |

## 任务书 §6 专项交付

| 交付 | 文件 |
|---|---|
| 数据装载与清理步骤 | `fixture-load-cleanup.md` |
| 逐句演示脚本 | `demo-script.md` |
| 脱敏截图 | **阻塞**（P1-08 未交付，不伪造；清单见 `demo-script.md` §6） |
| 订单和条款对账 | `order-clause-reconciliation.md` + `evidence/reconciliation.csv` + `fixtures/fixture-versions.json` |
| E 编号与 C 编号映射 | `e-c-mapping.csv`（另有 `tasks.md`） |
| 零写入证明 | `evidence/zero-write-proof.json` + `evidence/timeout-proof.json` |
| 缺口单 | `gap-ticket.md` |
| 恢复记录 | `recovery-record.md` + `rollback.md` |
| 交 P1-10 同快照内部结果 | `p1-10-handoff.md` + `evidence/fixture-truth.json` |
| 交 P1-09 失败样本 | `p1-09-failed-samples.jsonl` |

## 证据（`evidence/`）

- `fixture-truth.json`：D1–D7 独立复算真值 + 身份实测
- `reconciliation.csv`：真值 vs 现测（A / A+甲 / A+B）
- `binding-gaps.json`：绑定缺口登记
- `identity-matrix.csv`：三身份目录/直链/能力/功能矩阵
- `scope-switch-cache.json`：筛选切换 / 身份缓存隔离 / 撤权版本失效
- `cache-staleness.json`：同日补收缓存陈旧缺口复现
- `revocation-gap.json`：撤权后新查询重算 PASS + 历史未重验缺口复现
- `zero-write-proof.json`：E06R/E07R 探针与前后计数
- `timeout-proof.json`：E08R 超时/重试/流式对照

## 脱敏素材（`fixtures/`）

`ont06_policy_v1.pdf` / `ont06_policy_v2.pdf` / `ont06_appendix_v1.xlsx` /
`ont06_appendix_v2.xlsx` / `fixture-versions.json`（生成器：
`tools/build_ont06_fixtures.py`）。

## ⚠️ CI 基线

新增 3 个 integration 测试文件 ⇒ **需重算 CI 基线**（合并本批后由 B03/P0-06 统一重算一次）：

- `backend/app/tests/integration/test_v14_ont06_fixture_scope.py`
- `backend/app/tests/integration/test_v14_ont06_readonly.py`
- `backend/app/tests/integration/test_v14_ont06_cache_revocation.py`

（另有 unit 新增 `backend/app/tests/unit/test_v14_ont06_fixture_truth.py` —— unit 为路径哈希分片，不需重算。）
