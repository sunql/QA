# B01 · 回退（rollback）

> 本包**没有生产写入**，也没有改动任何生产代码 ⇒ 回退成本极低。
> 下表逐项给出「怎么退」。

## 1. 本包改了什么（可回退面）

| 改动 | 类型 | 回退命令 / 动作 | 影响面 |
|---|---|---|---|
| `backend/app/tests/integration/test_b01_publish_responsibility_regression.py` | 新增测试文件 | `git rm` / `git revert <commit>` | 无运行时影响 |
| `backend/run_b01_tests.sh` | 新增脚本 | `git rm` | 无运行时影响 |
| `Harness/changes/2026-12-29-v10-b01-publish-responsibility-regression/**` | 新增证据 | `git rm` | 无运行时影响 |
| 隔离库 `qa_metadata_test_b01`（5434） | 测试数据 | `DROP DATABASE qa_metadata_test_b01;`（可随时重建） | **无生产影响** |

**未改动**：`backend/alembic/versions/*`、`backend/app/services/business_object_publish.py`、
`backend/app/services/business_object_responsibility.py`、`backend/app/services/semantic_release_*.py`、
`backend/app/domain/schemas.py`、`backend/app/api/v1/*`、`frontend/**`、任何 i18n 文件
⇒ **本包对生产行为零影响**，回退只需 `git revert`。

## 2. 迁移回退策略（**既有 0234 的策略，本包实测**）

| 场景 | 回退动作 | 已验证 | 备注 |
|---|---|---|---|
| 迁移本身要退 | `alembic downgrade 0233` | ✅ | 指针列 / FK / 索引一并消失（`downgrade()` 顺序与 `upgrade()` 对称） |
| 回退后**数据** | `business_object` **行不丢**；**指针值丢**（它是派生数据，下次发布激活会重写） | ✅ | 迁移文档串已声明；本包实测复核 |
| 回退后**再升级** | `alembic upgrade head` ⇒ 列 / FK / 索引复现，存量行指针恒 NULL（**不回填**） | ✅ | 与迁移 0219 `base_release_id` 同款口径 |

**回退的副作用（已知、刻意）**：指针是**派生数据**，回退迁移会丢失它；
但下次发布激活会按 manifest 重写 ⇒ 不影响业务语义，只影响「已发布」显示。

**回退决策口径**：本包**不修改**迁移 ⇒ 生产回退策略沿用既有 0234 文档串，
本包只做**实测复核**（见 `verification.md` §2）。

## 3. 分支与合并

- 分支：`feat/b01-publish-responsibility-regression`（基于 `origin/main` = `d3d6731a`）
- **只推送分支，不开 PR、不自动合并**（任务书 §5 + 派单口令）
- 最终合并由**项目维护者 / 控制器**执行
- 若控制器决定不采纳：直接 `git branch -D feat/b01-publish-responsibility-regression`，
  **无生产影响**（本包未改生产代码）
