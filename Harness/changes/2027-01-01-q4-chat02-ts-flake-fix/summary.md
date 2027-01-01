# CHAT-02 收藏重开测试时间戳假红修复（2027-01-01）

## 现象

main CI `53049165893`（`2d003014`，D04 合入）`Backend / integration shard 0` 失败 1 例：

```
FAILED app/tests/integration/test_v15_chat_02_analysis.py::test_c02_favorite_definition_only_and_reopen_after_revoke
assert '140' not in opened.text
  '140' is contained here: ..."createdAt":"2026-12-31T23:13:27.140109Z"...
```

## 根因

断言 `assert "140" not in opened.text` / `listed.text` 扫**原始响应文本**，
而响应带时间戳；时间戳的微秒小数位偶然含 `140`（本例 `.140109Z`）⇒ **时间相关的假红**
（与产品逻辑无关：`drilldown.summary.overdueQty == 60.0`、`rows` 只有 A 的 2 行，
「撤 B 后不再返回 140」的业务断言本身成立）。

## 修复（只改测试，不改产品）

`backend/app/tests/integration/test_v15_chat_02_analysis.py`：
- 新增 `_stripTimestamps`（递归去掉 `createdAt` / `updatedAt`）+ `_payloadText`；
- 两处 `assert "140" not in opened.text` / `listed.text` → `assert "140" not in _payloadText(...)`。

## 验证

- 本地（5433/qa_metadata_test）跑该用例：**1 passed**。
- `ruff check` 通过。

## 回退

`git revert <本提交>`。
