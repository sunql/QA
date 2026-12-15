# P0-04 批次 2 — 回退（rollback）

## 触发条件

出现下列任一情况 ⇒ **回退本包代码**（本包零迁移 ⇒ 回退不涉及 DDL）：

| # | 触发条件 | 判据 |
|---|---|---|
| R1 | 既有 Excel 解析产物的**渲染**发生变化 | `table_data.rows` / `header` 与改动前**逐字不同**（本包承诺「缓存存在的格子渲染口径不动」） |
| R2 | 解析链因本包**炸掉**（坏包导致解析异常外溢） | `_parseXlsx` / `_parseXls` 抛异常而不再降级 |
| R3 | `table_data` 加性字段导致下游**反序列化失败** | 下游按固定字段集校验 `table_data` ⇒ 报未知字段 |
| R4 | 解析**吞吐**明显退化 | 直读 OOXML 使单文件解析耗时显著上升（每文件多一次 zip 遍历） |
| R5 | 公式原式与网格值**不一致** | `formulaCells` 记的 `formula` 与网格同格显示的文本对不上（⇒ 定位错位） |

## 恢复顺序

本包改动**集中在一个提交**（`1d2cf699`）⇒ 回退是**单步**的：

```bash
# 1) 回退代码（保留归档记录，不删 Harness/changes）
git revert --no-edit 1d2cf699
# 或：若尚未推送且要求干净树
git reset --hard 6bbbcb82   # ⚠️ 会丢弃本包全部改动，仅在确认无其他依赖时使用

# 2) 重跑受影响套件确认回到改动前行为
cd backend
.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_office_adapters.py \
  app/tests/unit/test_document_parser_excel_truncation.py
```

**无需**数据库回滚：本包**零迁移、零 DDL、零表/列改动**
（`design.md` §3.2）⇒ 没有要 down 的 revision。

## 恢复后的权限与数据核对

| 项 | 核对内容 | 预期 |
|---|---|---|
| 权限 | 本包**不触碰任何授权面** | 无变化；解析层无用户身份、无数据源连接 |
| 数据 | 本包**只读**输入字节（上传的原文件），**不写**任何表 | `document_*` 表内容**逐字不变** |
| 派生索引 | 本包**不写** Milvus / Neo4j | 无需重建索引 |
| 引用可溯 | 回退后证据回到「改动前」口径（公式原式不可见） | 与 `baseline.md` 的现状一致，**不是**数据损坏 |
| 在途任务 | 回退时若有 Worker 正在按新字段解析 | 需**冻结受影响任务**（任务书 §6「冻结受影响任务」），重跑后按旧口径重建派生物 |

## 回退后的残留

- `excel_cell_semantics.py` 与其单测随 revert 一并移除（revert 会一并删除）；
- `Harness/changes/2026-12-15-p0-04-batch2/` **保留**（变更记录是事实，不随代码回退而删）；
- 回退后解析层回到「公式原式不可见、缓存缺失与空单元格不可区分」的现状
  ⇒ 即 `baseline.md` 记录的改动前行为。
