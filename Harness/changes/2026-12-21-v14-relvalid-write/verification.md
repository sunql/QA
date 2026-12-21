# verification · 关联有效期写入口

## 环境

- PG：`localhost:5434/qa_metadata_test_v14relwrite`（真实 PostgreSQL + 完整 API 链路 + 真实对象）
- Neo4j：`bolt://localhost:7688`　｜　Milvus：死端口 `127.0.0.1:19531`（未使用，已如实登记）
- pytest：**串行**（`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...`）

## 命令与结果

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | `pytest -q -p no:randomly app/tests/integration/test_v14_relvalid_write.py app/tests/unit/test_v14_relvalid_write.py` | 0 | **16 passed**（13.81s） |
| 2 | `pytest -q -p no:randomly`（关系有效期包 + ONT-04 三套件 + ORM/CHECK/schema 漂移三守卫 + 两态表 + 路由守卫/装配） | 0 | **132 passed**（111.20s） |
| 3 | `ruff check`（本包 7 文件） | 0 | **无新增告警**（`documents.py` 66 = 基线 66；其余 0） |
| 4 | `git diff --check` | 0 | 无输出 |
| 5 | `alembic heads` | 0 | **0225 (head)**（未新增迁移） |

## 过程中的一处测试缺陷（已修）

`test_pending_candidate_blocks_formal_judgement` 首跑报 `MissingGreenlet`：在 async session 里
用 `inspect(dbSession.get_bind())` 做**同步 IO**（检查候选表列）⇒ 改为直接查
`information_schema.columns`（纯异步、无版本差异）⇒ 转绿。
**产品代码未因此改动**。

## 未执行 / 外部待验

- 生产 THBI / 真实语料下的依据状态：**unknown**（未连生产，未写 0）；
- G1/G2/G3 未签署；未部署生产 / 未放行流量；
- 有效期终点边界差一瞬间（常量 `VALIDITY_END_IS_INCLUSIVE`），待 D02/D03 确认后对齐。
