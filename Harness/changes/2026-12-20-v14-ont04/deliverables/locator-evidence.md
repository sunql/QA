# ONT-04 · 脱敏定位截图与失权复测

## 1. 脱敏定位截图

- 文件：`Harness/changes/2026-12-20-v14-ont04/deliverables/object-knowledge-panel.png`
- 生成方式：`frontend/e2e/ont_04.spec.ts`（Playwright，浏览器层自包含 mock；
  使用**脱敏演示夹具**：示例采购订单明细 / 示例甲供应商 / 示例逾期口径制度，
  不含真实业务数据、凭据或连接串）。
- 截图内容：工作台「实例与知识」页签 → 实例汇总（逾期 2 行 60 件、异常行单列）
  → 行详情 → 指标解释（C4 未交付提示）→ 制度依据（正式 vs 候选）→ 证据定位
  （PDF 第 3 页 + bbox + 坐标系）。
- 运行：`npx playwright test e2e/ont_04.spec.ts`（1 passed；本机 5173 被共享容器
  占用，e2e 改用临时配置 5174 隔离端口运行，未触碰共享服务）。

## 2. 定位符核验（真实 PG + A03 夹具）

| 用例 | 样例 | 断言 | 结果 |
|---|---|---|---|
| C03 PDF | v1 合同块（`document_block.locator.pdfRegion`） | `kind=pdf, page=3, bbox=[0.1,0.2,0.5,0.4], coordSystem=normalized-0-1-top-left`；`versionId=v1`；不跳最新 | PASS |
| C03 Excel | v2 送货表块 + `graphic_evidence` | `kind=excel, sheet=送货表, cellRange=A1:D3`；graphics：`excelImage` + `mediaSha256` + `anchor.objectId=7` | PASS |
| C03 换版 | 发布指针切回 v1 | Excel 旧证据仍指 v2（`versionId=v2`，sheet 不变） | PASS |
| C04 旧引用先定位 | userA（非 admin，L1） | 撤权前 200 resolved，带 v1 页框 | PASS |
| C04 撤权后 | `ai_context_enabled=false` + `security_level=L3` | 证据端点 403；响应无 `s3://` / pointer / bbox / sourcePath / contentHash；`/source?versionId=v1` 403 | PASS |
| C06 撤销制度 | 密级 L3 + AI 上下文关 | admin/userA 证据端点均 403；`/source`、`/preview` 均 403；无摘录/页框 | PASS |
| C10 会话归属 | 他人会话证据 | userA 403（即使对象实例 200）；会话所有者 userAB 200 | PASS |
| 脱敏 | 响应白名单 | 不返回 `originalPointer` / `s3://` / SQL / 凭据 / 完整连接串 | PASS |

> 说明：本机无法获取真实业务文档语料；上述定位符来自 A03 的合成两版合同/送货表
> 夹具（`app/tests/_p103_v13_a03_support.py`），真实语料上的覆盖率需授权脱敏语料。
