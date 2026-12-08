# 变更：frontend-test-baseline —— 修前端既有红（默认首页断言 + 菜单 i18n 键集漂移）

- **日期**：2026-12-08
- **作者**：Claude
- **Phase**：Phase 9.x 前端（App 路由 / i18n 字典）
- **状态**：in-review
- **关联变更**：无（独立小批，与 ZJTH 事故修复 PR #188 无交集）
- **迁移版本**：无（零 DDL、零生产写）
- **MEMORY**：[qa-system-frontend-family-links](../../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-family-links.md)

---

## 1. 需求

**背景**：CI `Frontend / typecheck + coverage` 长期红（**3 条**），阻塞所有 PR 的绿灯判定：

```
FAIL src/tests/App.test.tsx > 默认重定向到 /chat (AIChatService)
     AssertionError: expected '/home' to be '/chat'
FAIL src/tests/App.test.tsx > 未知路径兜底重定向到 /（已登录最终落 /chat）
     AssertionError: expected '/home' to be '/chat'
FAIL src/tests/menuI18n.test.ts > zh-CN 与 en-US 的 menu.item 键集完全一致
     zh 侧比 en 侧多一个 "home"
```

**验收标准**：① 前端全量测试**零红**（306 files / 2976 tests 全绿）；② **不改产品行为**（默认首页仍是 `/home`，菜单文案不变）；③ i18n 双语键集重新对等。

## 2. 根因 + 修复方案

| # | 根因 | 修复 |
|---|---|---|
| ① | **默认首页从 `/chat` 改成 `/home`**（`App.tsx:122` 的 index 路由 `<Navigate to="/home" replace />`，用户 2026-12-08 明确要求）⇒ 两条路由断言仍期望 `/chat` | **改测试不改代码**：断言与用例名同步到 `/home` |
| ② | zh-CN 的 `menu.item` 段有 `home: "首页"`，**en-US 段缺 `home` 键** ⇒ `menuI18n.test.ts` 的双语键集对等断言红 | en-US 的 `item:` 段补 `home: "Home"` |
| ③ | `test_seed_menu_config.py` 的**前端路由清单**没同步 `/home`（seed 侧 `item.home` 早就有该 path）⇒ 守卫报 `Mismatch: extra={'/home'}` | 守卫清单补 `"/home"` |
| ④ | `DatasourcePage.test.tsx` 轮询用例与**真实 1.5s 计时器竞速**：Once mock 链对「恰好 2 次轮询」脆弱（CI 时序下错位 ⇒ succeeded 永不到达）+ antd toast 3s 自动卸载 ⇒ CI 3 个 run 连红（1s/10s timeout 都救不了） | 改**确定性**：mock 链尾用 `mockImplementation` 兜底返回 succeeded（多余轮询无害）+ 断言改 `vi.waitFor` 等 `message.success` spy 调用（同文件 message.error 范式），不再追 toast DOM |

③④ 是首页改动（①②）的**同源遗留**（CI 实测暴露），一并修净 ⇒ 本 PR 是「首页 /home 改动的遗留收口」。

**取舍**：候选方案是「把默认首页改回 `/chat`」—— ❌ 否决：改回首页是**用户明确要求的产品变更**，为了让测试绿而回退产品行为是本末倒置。另一候选是「跳过/删除这两条断言」—— ❌ 否决：断言仍有价值（默认落点是需要被守住的契约），只是期望值过时。

## 3. 数据模型变更

无。

## 4. 接口契约变更

无 API 变更。**前端路由契约同步**：`/` → `/home`（既有产品行为，本批只是让断言与之一致）。

## 5. 实现要点

| 文件 | 改动 |
|---|---|
| `frontend/src/tests/App.test.tsx` | 两条用例的期望值 `/chat` → `/home`；用例名与注释同步（注明「默认首页改为 /home」是有意变更） |
| `frontend/src/i18n/en-US.ts` | `item:` 段补 `home: "Home"`（补在 `chat` 之前，与 zh 侧顺序一致） |
| `backend/app/tests/integration/test_seed_menu_config.py` | 前端路由清单补 `"/home"` |
| `frontend/src/tests/DatasourcePage.test.tsx` | 轮询 mock 改确定性兜底 + 断言改 `vi.waitFor`(message.success spy)，不再与真实计时器竞速 |

⚠️ 注意区分：`menu.item.home`（菜单项文案，本次补的键）与 `menu.home`（对象段，en-US 早已存在）**是两个不同位置**，不要补错段。

## 6. 测试

```
npx vitest run src/tests/App.test.tsx src/tests/menuI18n.test.ts   →  2 files / 78 tests passed
npx vitest run src/tests/DatasourcePage.test.tsx                   →  1 file / 22 tests passed
npx vitest run（全量）                                              →  306 files / 2976 tests passed
uv run pytest app/tests/integration/test_seed_menu_config.py       →  7 passed
npx tsc -b                                                          →  无错误
```

（改前：前端全量 3 failed / 2973 passed；后端 `test_seed_menu_config` 在 CI 报 `Mismatch: extra={'/home'}`）

## 7. 安全审查

**不触发** `security-reviewer`：本批只改测试断言/期望值（前端路由断言、轮询 timeout、后端守卫的路由清单）+ 1 处 i18n 文案，无认证/密钥/用户输入/外部 API/文件操作面，不改任何生产代码路径。

## 8. 部署验证

**不部署**（纯测试与文案，无运行时行为变化）。前端全量测试绿即为本批的验收依据。

## 9. 关联

- **设计稿**：无
- **Wiki**：[Harness/wiki/frontend.md](../../wiki/frontend.md) —— 「坑」段补「菜单 i18n 双语键集必须对等」与「默认首页是 /home，改默认落点要同步两条路由断言」
- **Rules**：[Harness/rules/变更记录强制规范.md](../../rules/变更记录强制规范.md)
- **Memory**：`~/.claude/projects/.../memory/qa-system-family-links.md`（前端地雷家族）
- **关联变更**：[2026-12-08 ZJTH 锁号事故修复](../2026-12-08-zjth-lock-incident-fix/summary.md)（同期但无交集；本 PR 刻意独立，避免污染那个 PR 的 CI 归因）
